"""run_s2_stages.py —— 两阶段单指令边界压测的调度（任务六），产物都在 cross_campaigns/s2_boundary/。

    python3 -I gen/run_s2_stages.py --stage 2a                          # Stage 2A：排噪试跑（8 台真机 + QEMU）
    python3 -I gen/run_s2_stages.py --stage 2b                          # Stage 2B：Phase 1 + Phase 2（真机互拍），QEMU 浓缩子集在后台
    python3 -I gen/run_s2_stages.py --stage qemu-subset                 # 只跑 2B 的 QEMU 异步浓缩子集，与 Stage 2A 的真机结果比
    python3 -I gen/run_s2_stages.py --stage 2a --emit-only <目录>       # 只生成用例（cases.bin + cases_meta.jsonl + bucket.json），不跑
    python3 -I gen/run_s2_stages.py --stage 2a --qemu-only --limit 2000 # 预跑：只跑本机 QEMU，每个桶最多 2000 条

用例从骨架池（s2_boundary/skeleton_pool/）与环境画像（gen/env_profiles.py）现生成，全部是确定性函数：
同一阶段、同一种子、同一骨架游标生成出来的 TestCase 逐字节相同，批次跑完删掉的大文件事后都能原样再生。

抽样（每个桶只跑自己的成员机器，成员按定义全都支持桶里的每条用例）。骨架还要过规范解码段的条件（sidecar 的 decode_undef，
gen/decode_gates.py 解析与求值）：在这个桶任何一个成员的特性集下是未定义编码的骨架不发——模板的 required_features 只管整条模板，
管不到“按位域取值才要求某个特性”的形式（FCVTZS 的半精度形式要 FEAT_FP16，模板只写了 FEAT_AdvSIMD；2026-12-25 Stage 2B 因此在
没有 FEAT_FP16 的 pi-4b-4 上出了一批 SIGILL 并熔断）。模板库 reserved/ 组的未定义对照（UDF）各机一致，不过滤。
过滤的明细记在 campaign.json 的 decode_gates 与 buckets.md 里；生成每条用例时再按实际编码复核一次，不为 0 就不发这一批。
  Stage 2A   每条模板 min(2, boundary) 条 boundary 骨架（不少于 2 条时取第 0 条和最后一条）+ min(1, random) 条（第 0 条）
             × 配方 I 的 12 组环境；上限 1113 × 3 × 12 = 40068 条。8 台真机 + qemu-aarch64@max，--mem none、每条跑 1 遍。
  Stage 2B   只有真机（|S_real| >= 2 的 6 个桶），总墙钟 45 分钟或累计 400 万条先到即停：
             Phase 1   每条模板的全部 boundary 骨架（≤ 64 条）× 配方 I 的 12 组；
             Phase 2   按轮推进，每轮每个桶：每条模板从 random 骨架（没有就 boundary）按游标取 K = 5 条 × 配方 II 的 10 组 = 50 条；
                       游标 cursor[uid] 跨轮单调递增（用完回绕），种子 = sha256_u64(基础种子, "phase2", 轮次, uid, 游标, 环境序号)；
             QEMU 浓缩子集   min(2, boundary) 条 boundary × 配方 I 的 12 组（上限 26712 条），在后台线程里独立跑，不占真机的时间，
                       跑完与 Stage 2A 里同一批用例的真机结果逐条比（编号不同，按去掉编号后的哈希 tc_key 对号）。
预算在每批开始前查（拿这个桶上一批的实际耗时估下一批），到点就在当前批次结束处平稳停止，记下 stopped_in_phase 与游标
（s2_boundary/state.json，每批之后都存盘；--resume 接着跑，已用的时间接着算）。

每批（单文件 ≤ 50000 条）的流程：生成 cases.bin 与 cases_meta.jsonl（第 i 行就是 case_id == i）→ 推到各成员机器
（tar 经 ssh、pin_cpu 绑核、结果先写 .part/ 再挪到 results/，取回后核对文件头里的机器代号、条数、用例集哈希）→ 本机 QEMU →
gen/diff_results.py --json-out → 有未解释分歧的，先把这几条抽到 s2_boundary/diffs/<批次>/，立刻回放 5 遍
（gen/replay_diffs.py，--mem sparse）出 replay_report.md → 追加一行 s2_boundary/batch_log.jsonl →
删掉本地和全部远端目标机上这一批的 cases.bin、cases_meta.jsonl、bucket.json、结果文件（熔断或 --no-cleanup 时保留现场）。
熔断：任何一批的未解释分歧超过 20 条（--breaker），立即停掉后续批次，保留该批文件与 replay_report.md。

s2_boundary/whitelist_proposals.jsonl 存在且非空时，对拍把它当追加的白名单（--more-whitelist）一起用；冻结的 cross/whitelist.jsonl 不动。
"""
import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))
QEMU, EMU = "qemu-aarch64", "qemu-aarch64@max"
BASE_SEED, K_SKELETONS, BREAKER = 20261225, 5, 20


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rp = load_mod("replay_diffs", "replay_diffs.py")
bp = load_mod("build_skeleton_pool", "build_skeleton_pool.py")
ep = load_mod("env_profiles", "env_profiles.py")
gs = load_mod("gen_single", "gen_single.py")
gb = load_mod("gen_buckets", "gen_buckets.py")
dgl = load_mod("decode_gates", "decode_gates.py")
rb, tc, iu, dr, ir = rp.rb, rp.tc, ep.iu, rp.dr, rp.ir

# 反汇编文本里的寄存器记号：通用寄存器（含 sp / zr）与向量 / 浮点寄存器
REG_RE = re.compile(r"(?<![a-z0-9_.#])(?:([xw]\d+|sp|[xw]zr)|([bhsdqv]\d+))(?![a-z0-9_])")


def norm_asm(text):
    """把反汇编文本里的寄存器号抹掉、空白压成一个空格之后的样子：比较“实际编码”与“骨架”是不是同一个写法
    （别名写法会随寄存器号变；llvm-mc 会按操作数宽度对齐注释列，寄存器号多一位，空格就少一个）。"""
    return REG_RE.sub(lambda m: "V" if m.group(2) else "R", text.split("//")[0].replace("\t", " ").strip())


def sha256_u64(*parts):
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16], 16)


def tc_key(blob):
    """一条 TestCase 把编号（case_id）清零之后的短哈希（SHA-256 前 16 位）。
    编号是这条用例在批里的序号；同一条用例（同一种子、模板、骨架、环境）在不同批次里编号不同，别处逐字节相同。
    跨批次找“同一条用例”要按这个键：按整条的哈希找，编号一错位就对不上（2026-12-25 QEMU 浓缩子集因此漏比了 78% 的用例）。"""
    buf = bytearray(blob)
    struct.pack_into("<I", buf, rp.CASE_ID_OFF, 0)
    return hashlib.sha256(buf).hexdigest()[:16]


def now_text():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def rel_text(path):
    r = os.path.relpath(os.path.abspath(path), EL0_MVP_DIR)
    return r if not r.startswith("..") else os.path.abspath(path)


class Stop(Exception):
    """按预算或熔断停下来。"""


class S2:
    def __init__(self, args):
        self.args = args
        self.out = os.path.abspath(args.out_dir)
        self.real_total = Counter()                 # 各机器累计执行的条数
        self.est = {}                               # 各桶上一批的耗时（秒），给预算检查估下一批用
        self.lock = threading.Lock()
        self.qemu_subset_result = None

    # ---------------------------------------------------------------- 准备
    def setup(self):
        a = self.args
        with open(a.profiles, "r", encoding="utf-8") as f:
            self.profiles = json.load(f, object_pairs_hook=OrderedDict)
        self.targets = rb.load_targets(a.targets)
        self.real_ids = [m.strip() for m in a.machines.split(",") if m.strip()] if a.machines else \
            [m for m in self.targets if isinstance(self.profiles.get(m), dict) and self.profiles[m].get("kind") != "emulator"]
        bad = [m for m in self.real_ids if m not in self.profiles]
        if bad:
            sys.exit("特性档案 %s 里没有这些机器：%s" % (a.profiles, "、".join(bad)))
        keys = self.real_ids + [EMU]
        self.feats = {k: set(self.profiles[k]["feats"]) for k in keys}
        self.rows = gs.load_templates(a.templates)
        self.sem = gs.load_semantics(a.semantics)
        self.pool = {}
        with open(os.path.join(a.pool_dir, "skeletons.jsonl"), "r", encoding="utf-8") as f:
            for line in f:
                x = json.loads(line, object_pairs_hook=OrderedDict)
                self.pool.setdefault(x["uid"], OrderedDict([("boundary", []), ("random", [])]))[x["slot_type"]].append(x)
        with open(os.path.join(a.pool_dir, "manifest.json"), "r", encoding="utf-8") as f:
            self.manifest = json.load(f, object_pairs_hook=OrderedDict)
        # 桶：与骨架池同一套算法（各机的指令池 → 支持它的成员集合；成员按定义全都支持桶里的每条用例）
        support = {}
        for k in keys:
            for r in gs.select_pool(self.rows, self.feats[k], self.sem)[0]:
                support.setdefault(r["uid"], []).append(k)
        self.buckets = OrderedDict()
        for r in self.rows:
            if r["uid"] not in self.pool:
                continue
            s = tuple(k for k in keys if k in support.get(r["uid"], []))
            if len(s) >= a.min_machines:
                self.buckets.setdefault(s, []).append(r)
        self.bid_of = {s: gb.bucket_hash(s) for s in self.buckets}
        have = Counter(self.bid_of[s] for s, rs in self.buckets.items() for _ in rs)
        want = Counter({k: v["templates"] for k, v in self.manifest["buckets"].items()})
        if a.machines:
            self.log("注意：只让 %s 参与，桶的划分可能与骨架池的 6 个桶不同（骨架池按全部 8 台真机划分）" % "、".join(self.real_ids))
        elif have != want:
            sys.exit("按现在的特性档案分出来的桶与骨架池 manifest.json 对不上：现在 %s，骨架池 %s" % (dict(have), dict(want)))
        self.fp16 = {s: all("FEAT_FP16" in self.feats[k] for k in s) for s in self.buckets}
        # 规范解码段的条件（sidecar 的 decode_undef）：骨架必须在这个桶每个成员的特性集下都不是未定义的编码。
        # 模板级的 required_features 挡不住“按位域取值才要求某个特性”的形式（FCVTZS 的半精度形式要 FEAT_FP16，而它只有 FEAT_AdvSIMD），
        # llvm-mc 又是按全特性解码的；2026-12-25 Stage 2B 因此把 fcvtzs h, h, #16 发给了没有 FEAT_FP16 的 pi-4b-4。
        # 模板库 reserved/ 组里故意留着的未定义对照（UDF）不在此列：它在每台机器上都是未定义的，各机一致。
        blind = sorted(uid for uid in self.pool if uid in (self.sem.header.get("decode_undef_unparsed_with_feats") or []))
        if blind:
            sys.exit("这些模板的解码段里有带特性项却解析不了的条件（见 data/instruction_semantics_v1.md），不能发：\n  %s"
                     % "\n  ".join(blind[:20]))
        self.gates = {uid: dgl.Gates((self.sem.of(uid) or {}).get("decode_undef")) for uid in self.pool}
        self.row_of = OrderedDict((r["uid"], r) for rs in self.buckets.values() for r in rs)
        self.bpool, self.gate_stats = OrderedDict(), OrderedDict()
        for s in self.buckets:
            keep, stats = OrderedDict(), OrderedDict()
            for r in self.buckets[s]:
                uid = r["uid"]
                g = self.gates[uid]
                if not g.stmts or r["group_path"][0] == "reserved":
                    keep[uid] = self.pool[uid]
                    continue
                def bad(x):
                    return any(g.undefined(int(x["word"], 16), self.feats[m]) for m in s)
                left = OrderedDict((w, [x for x in self.pool[uid][w] if not bad(x)]) for w in ("boundary", "random"))
                dropped = {w: len(self.pool[uid][w]) - len(left[w]) for w in left if len(self.pool[uid][w]) != len(left[w])}
                if dropped:
                    stats[uid] = OrderedDict([("feats", g.feats), ("members", sorted(m for m in s if any(
                        g.undefined(int(x["word"], 16), self.feats[m]) for w in dropped for x in self.pool[uid][w]))),
                                              ("dropped", OrderedDict([("boundary", dropped.get("boundary", 0)), ("random", dropped.get("random", 0))])),
                                              ("left", OrderedDict((w, len(left[w])) for w in left))])
                if any(left.values()):
                    keep[uid] = left
            self.bpool[s], self.gate_stats[self.bid_of[s]] = keep, stats
            lost = [uid for r in self.buckets[s] if (uid := r["uid"]) not in keep]
            if stats or lost:
                self.log("桶 %s：按规范解码段的条件过滤掉 %d 条骨架（%d 条模板）%s" % (
                    self.bid_of[s], sum(v["dropped"]["boundary"] + v["dropped"]["random"] for v in stats.values()), len(stats),
                    "；没有可用骨架的模板 %d 条" % len(lost) if lost else ""))
        exe = shutil.which("llvm-mc")
        if not exe:
            sys.exit("找不到 llvm-mc")
        self.mc = bp.Mc(exe)
        out_rel = os.path.relpath(self.out, EL0_MVP_DIR)
        if out_rel.startswith("..") and not (a.qemu_only or a.emit_only or a.stage == "qemu-subset"):
            sys.exit("--out-dir 要在 el0_mvp/ 里面（目标机上按同样的相对路径存放）：%s" % self.out)
        self.rel_of = {s: os.path.join(out_rel, self.bid_of[s]) for s in self.buckets}
        self.proposals = os.path.join(self.out, "whitelist_proposals.jsonl")
        self.more_wl = [self.proposals] if os.path.exists(self.proposals) and os.path.getsize(self.proposals) > 0 else []
        os.makedirs(self.out, exist_ok=True)

    def log(self, msg):
        with self.lock:
            print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)

    # ---------------------------------------------------------------- 抽样
    def item(self, members, row, skel, env_idx, recipe, cursor, seed):
        return OrderedDict([("bucket", members), ("row", row), ("skel", skel), ("env_idx", env_idx), ("recipe", recipe),
                            ("cursor", cursor), ("seed", seed)])

    def pick(self, uid, what, members):
        """这个桶能用的骨架（setup 里按成员的特性集过滤过的）。"""
        return self.bpool[members].get(uid, {}).get(what, [])

    def two_boundary(self, uid, members):
        b = self.pick(uid, "boundary", members)
        return [b[0], b[-1]] if len(b) >= 2 else list(b)

    def items_2a(self, members):
        out = []
        for uid, skels in self.bpool[members].items():
            for skel in self.two_boundary(uid, members) + self.pick(uid, "random", members)[:1]:
                out += [self.item(members, self.row_of[uid], skel, e, "I", skel["idx"], BASE_SEED) for e in range(12)]
        return out

    def items_phase1(self, members):
        out = []
        for uid in self.bpool[members]:
            for skel in self.pick(uid, "boundary", members):
                out += [self.item(members, self.row_of[uid], skel, e, "I", skel["idx"], BASE_SEED) for e in range(12)]
        return out

    def items_phase2(self, members, round_id, cursor):
        """一轮里这个桶的用例。cursor 是 {uid: 游标} 的一份副本，在这里往前推；调用方在批次跑成之后才把它记进 state。"""
        out = []
        for uid in self.bpool[members]:
            pool = self.pick(uid, "random", members) or self.pick(uid, "boundary", members)
            for _ in range(K_SKELETONS):
                cur = cursor[uid]
                skel = pool[cur % len(pool)]
                for e in range(10):
                    out.append(self.item(members, self.row_of[uid], skel, e, "II", cur, sha256_u64(BASE_SEED, "phase2", round_id, uid, cur, e)))
                cursor[uid] = cur + 1
        return out

    def items_qemu_subset(self, members):
        out = []
        for uid in self.bpool[members]:
            for skel in self.two_boundary(uid, members):
                out += [self.item(members, self.row_of[uid], skel, e, "I", skel["idx"], BASE_SEED) for e in range(12)]
        return out

    def limited(self, items):
        return items[:self.args.limit] if self.args.limit else items

    # ---------------------------------------------------------------- 生成
    def generate(self, items, batch):
        """一批用例：TestCase 的字节、cases_meta.jsonl 的各行、生成时的统计。case_id 就是它在批里的序号。"""
        blobs, irs, stats = [], [], Counter()
        for it in items:
            ir_, _info = ep.instantiate(it["row"], self.sem.of(it["row"]["uid"]) or {}, it["skel"], it["env_idx"], it["recipe"],
                                        it["seed"], len(blobs), fp16_all=self.fp16[it["bucket"]], cursor=it["cursor"])
            blobs.append(iu.pack_ir(ir_, tc.pack_testcase))
            irs.append(ir_)
            # 复核：实际编码（填好了寄存器号）在这个桶的每个成员上都得是规范定义的编码。骨架一级已经过滤过，这里应该恒为 0
            g = self.gates[it["row"]["uid"]]
            if g.stmts and it["row"]["group_path"][0] != "reserved" and any(g.undefined(ir_["insn_word"], self.feats[m]) for m in it["bucket"]):
                stats["decode_undef_on_member"] += 1
        texts = self.mc.disassemble([x["insn_word"] for x in irs]) if irs else []
        metas = []
        for it, ir_, text in zip(items, irs, texts):
            if text is None:                                        # 实际编码 llvm-mc 解码不出：留档计数，文本退回骨架的那份
                stats["undecodable"] += 1
                text = it["skel"]["asm"] + "  // 实际编码 llvm-mc 解码不出"
            shape = norm_asm(text) == norm_asm(it["skel"]["asm"])
            stats["asm_mismatch"] += not shape
            metas.append(ep.case_meta(ir_, it["row"], it["skel"], text, shape, batch))
        return blobs, metas, stats

    def write_batch(self, members, blobs, metas, batch):
        """写 cases.bin、cases_meta.jsonl、bucket.json（gen/diff_results.py 认的桶目录）。返回目录。"""
        bdir = os.path.join(self.out, self.bid_of[members])
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "cases.bin"), "wb") as f:
            f.write(b"".join(blobs))
        with open(os.path.join(bdir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
            for m in metas:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        real, qemu = self.machines_of(members)
        desc = OrderedDict([
            ("kind", "pool"), ("id", self.bid_of[members]), ("created", now_text()), ("hash_key", ",".join(members)),
            ("machines", real + ([QEMU] if qemu else [])), ("emulators", {QEMU: {"profile": EMU, "cpu_model": "max"}}),
            ("features", sorted(set().union(*[self.feats[k] for k in members]))), ("seed", BASE_SEED), ("batch", dict(batch)),
            ("templates", self.args.templates), ("templates_sha256", self.manifest["pool"]["templates_sha256"]),
            ("pool_templates", len({m["uid"] for m in metas})), ("cases", len(blobs)),
            ("templates_uids", list(OrderedDict.fromkeys(m["uid"] for m in metas))),
        ])
        with open(os.path.join(bdir, "bucket.json"), "w", encoding="utf-8") as f:
            json.dump(desc, f, ensure_ascii=False, indent=1)
        return bdir

    def machines_of(self, members):
        """这个桶参与运行的机器：(真机列表, 要不要跑本机 QEMU)。"""
        real = [m for m in members if m != EMU and (not self.args.machines or m in self.real_ids)]
        if self.args.stage == "qemu-subset":
            return [], True
        if self.args.qemu_only:
            return [], True
        return real, self.args.stage == "2a"

    # ---------------------------------------------------------------- 执行
    def run_on_machines(self, members, bdir, rel):
        """把 bdir 里的用例集推到各成员真机跑一遍、本机 QEMU 也跑一遍，结果取回 bdir/results/<机器>.bin。返回各机的运行情况。"""
        real, qemu = self.machines_of(members)
        runs, futs = OrderedDict(), {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(real) + int(qemu))) as ex:
            for m in real:
                futs[ex.submit(rp.run_remote, m, self.targets[m], bdir, rel, self.args.remote_dir, 1, self.args.mem,
                               "cases.bin", ("cases_meta.jsonl", "bucket.json"), True, True)] = m   # 取回后就删目标机上的批次文件
            if qemu:
                futs[ex.submit(rp.run_local_qemu, bdir, 1, self.args.mem, self.args.cpu, "cases.bin", "", True)] = QEMU
            for fut in concurrent.futures.as_completed(futs):
                runs[futs[fut]] = fut.result()
        return OrderedDict((m, runs[m]) for m in real + ([QEMU] if qemu else []))

    def verify(self, bdir, mid, n, fnv):
        """取回的结果文件：文件头里的机器代号、条数、用例集哈希，每条记录的 magic 与 case_id。返回内核版本。"""
        header, data = tc.load_result_file(os.path.join(bdir, "results", mid + ".bin"))
        if header is None:
            raise ValueError("%s.bin 没有文件头" % mid)
        if header["machine_id"] != mid or header["case_count"] != n or header["cases_fnv1a64"] != fnv \
                or len(data) != n * tc.TESTRESULT_SIZE:
            raise ValueError("%s.bin 的文件头与这一批对不上（机器 %s，%d 条，哈希 0x%016X）"
                             % (mid, header["machine_id"], header["case_count"], header["cases_fnv1a64"]))
        for i in range(n):
            rec = data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE]
            if rec[:4] != tc.TESTRESULT_MAGIC or int.from_bytes(rec[8:12], "little") != i:
                raise ValueError("%s.bin 第 %d 条记录的 magic 或 case_id 不对" % (mid, i))
        return header["kernel"]

    def outcomes_only(self, bdir, machines, metas):
        """只有一台机器、没法对拍时：各机结束方式类别的计数。"""
        cases = list(tc.iter_testcases(os.path.join(bdir, "cases.bin")))
        out = OrderedDict()
        for mid in machines:
            _, data = tc.load_result_file(os.path.join(bdir, "results", mid + ".bin"))
            out[mid] = OrderedDict(Counter(ir.outcome({"m": m, "c": c, "r": tc.unpack_result(data[k * tc.TESTRESULT_SIZE:(k + 1) * tc.TESTRESULT_SIZE])})
                                           for k, (m, c) in enumerate(zip(metas, cases))).most_common())
        return out

    def diff(self, bdir, batch_id):
        md, js = os.path.join(bdir, "diff_%s.md" % batch_id), os.path.join(bdir, "diff_%s.json" % batch_id)
        cmd = [sys.executable, "-I", "-B", os.path.join(GEN_DIR, "diff_results.py"), "--cases", bdir, "--out", md, "--json-out", js]
        for p in self.more_wl:
            cmd += ["--more-whitelist", p]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if not os.path.exists(js):
            raise RuntimeError("diff_results.py 没有写出 diff.json（退出码 %d）：%s%s" % (p.returncode, p.stdout[-400:], p.stderr[-400:]))
        with open(js, "r", encoding="utf-8") as f:
            return json.load(f, object_pairs_hook=OrderedDict)

    def cleanup(self, members, bdir, rel, remote=()):
        """删掉本地这一批的 cases.bin、cases_meta.jsonl、bucket.json、结果文件；remote 里列出的真机再单独去删一遍
        （正常情况下目标机上的文件在取回结果那一步就删了，这里只补没取回成的）。返回清理失败的真机。"""
        real = [m for m in remote if not self.args.qemu_only]
        for name in ("cases.bin", "cases_meta.jsonl", "bucket.json"):
            if os.path.exists(os.path.join(bdir, name)):
                os.remove(os.path.join(bdir, name))
        if os.path.isdir(os.path.join(bdir, "results")):
            shutil.rmtree(os.path.join(bdir, "results"))
        if not real:
            return []
        bad = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(real)) as ex:
            futs = {ex.submit(rp.cleanup_remote, m, self.targets[m], "%s/%s/%s" % (self.args.remote_dir, rel, m),
                              rp.result_names(m, 1, self.args.mem), ["cases.bin", "cases_meta.jsonl", "bucket.json"],
                              len(rel.split("/")) + 1): m for m in real}      # 目标机上每台机器一个子目录（见 replay_diffs.run_remote）
            for fut in concurrent.futures.as_completed(futs):
                if fut.result()[0]:
                    bad.append(futs[fut])
        return bad

    def replay_unexplained(self, bdir, machines, ids, batch_id):
        """未解释的分歧：抽出来永久存到 diffs/<批次>/，并立刻回放若干遍。"""
        summ = rp.replay(bdir, ids, machines, os.path.join(self.out, "diffs", batch_id), reps=self.args.reps_replay, mem="sparse",
                         targets=self.targets, remote_dir=self.args.remote_dir)
        return OrderedDict([("verdicts", summ["verdicts"]), ("out_dir", summ["out_dir"]),
                            ("failed_machines", [m for m, r in summ["machines"].items() if r["status"] != "ok"]),
                            ("cases", [OrderedDict((k, x[k]) for k in ("case", "asm", "uid", "verdict", "flaky", "orig_mismatch"))
                                       for x in summ["cases"]])])

    # ---------------------------------------------------------------- 一批
    def batch(self, members, items, batch):
        """生成、执行、对拍、（必要时）回放、记日志、清理。返回这一批的汇总。"""
        bid, rel = self.bid_of[members], self.rel_of[members]
        t0 = time.time()
        blobs, metas, gstats = self.generate(items, batch)
        t_gen = time.time() - t0
        if gstats.get("decode_undef_on_member"):
            raise Stop("%s：%d 条用例的编码在这个桶的部分成员上是规范定义的未定义编码（解码段条件），不发" % (batch["batch_id"], gstats["decode_undef_on_member"]))
        bdir = self.write_batch(members, blobs, metas, batch)
        n = len(blobs)
        fnv = tc.fnv1a64(b"".join(blobs))
        t0 = time.time()
        runs = self.run_on_machines(members, bdir, rel)
        t_run = time.time() - t0
        kernels, bad = {}, []
        for m, r in runs.items():
            if r["status"] != "ok":
                bad.append(m)
                continue
            try:
                kernels[m] = self.verify(bdir, m, n, fnv)
            except (ValueError, OSError) as ex:
                r["status"], r["problems"] = "failed", [str(ex)]
                bad.append(m)
        machines = [m for m in runs if runs[m]["status"] == "ok"]
        summary = OrderedDict([
            ("batch_id", batch["batch_id"]), ("stage", batch["stage"]), ("phase", batch["phase"]), ("round_id", batch["round_id"]),
            ("bucket", bid), ("members", list(members)), ("cases", n), ("gen_seconds", round(t_gen, 3)), ("run_seconds", round(t_run, 3)),
            ("failed_machines", OrderedDict((m, runs[m]["problems"]) for m in bad)),
            ("remote_cleanup_failed", OrderedDict((m, runs[m]["cleanup_failed"]) for m in runs if runs[m].get("cleanup_failed"))),
            ("machines", OrderedDict()), ("kernel", kernels),
        ])
        for m, r in runs.items():
            summary["machines"][m] = OrderedDict([("status", r["status"]), ("seconds", r.get("seconds")),
                                                   ("cases_per_s", round(n / r["seconds"]) if r.get("seconds") else None),
                                                   ("log", [l for l in (r.get("log") or []) if not l.startswith("elapsed_ns")])])
            if r["status"] == "ok" and m != QEMU:
                self.real_total[m] += n
        self.log("%s %s：%d 条，生成 %.1fs，执行 %.1fs%s" % (
            batch["batch_id"], bid, n, t_gen, t_run,
            "".join("；%s 没跑成：%s" % (m, "；".join(runs[m]["problems"])[:160]) for m in bad)))
        dj, breaker = None, False
        if len(machines) >= 2:
            t0 = time.time()
            dj = self.diff(bdir, batch["batch_id"])
            summary["diff_seconds"] = round(time.time() - t0, 3)
            unexplained = [x["case"] for x in dj["divergences"] if x["status"] == "unexplained"]
            summary["diff"] = OrderedDict(
                [(k, dj[k]) for k in ("compared", "agree", "diverge", "explained", "unexplained", "no_peer", "anomalies", "mem_bad",
                                      "overlap", "unsupported", "outcome_by_machine", "whitelist_hits", "whitelist_files")]
                + [("unexplained_cases", unexplained), ("non_ok", len(dj["non_ok"])),
                   ("non_ok_by_cat", OrderedDict(Counter(v["cat"] for x in dj["non_ok"] for v in x["outcomes"].values()).most_common())),
                   ("non_ok_consistent", sum(1 for x in dj["non_ok"] if x["consistent"])),
                   ("divergences", [OrderedDict((k, x[k]) for k in ("case", "asm", "uid", "status", "majority", "groups", "fields", "whitelist",
                                                                    "risk", "env")) for x in dj["divergences"]]),
                   ("non_ok_cases", [OrderedDict((k, x[k]) for k in ("case", "asm", "uid", "outcomes", "consistent", "env", "risk"))
                                     for x in dj["non_ok"]])])
            self.log("    对拍：有效 %d，一致 %d，分歧 %d（已解释 %d，未解释 %d）；非正常结束 %d 条 %s" % (
                dj["compared"], dj["agree"], dj["diverge"], dj["explained"], dj["unexplained"], len(dj["non_ok"]),
                json.dumps(summary["diff"]["non_ok_by_cat"], ensure_ascii=False)))
            breaker = len(unexplained) > self.args.breaker
            if unexplained and not self.args.no_replay:
                t0 = time.time()
                try:
                    summary["replay"] = self.replay_unexplained(bdir, machines, unexplained, batch["batch_id"])
                except ValueError as ex:
                    summary["replay"] = OrderedDict([("error", str(ex))])
                summary["replay_seconds"] = round(time.time() - t0, 3)
                self.log("    回放 %d 条：%s" % (len(unexplained), json.dumps(summary["replay"], ensure_ascii=False)[:400]))
        else:
            self.log("    只有 %d 台机器跑成，没法对拍，只统计结束方式" % len(machines))
            summary["outcomes_only"] = self.outcomes_only(bdir, machines, metas)
        if batch["stage"] == "2a" and dj is not None:
            self.write_sigs(bdir, machines, blobs, metas, dj)
        summary["gen_stats"] = OrderedDict(sorted(gstats.items()))
        summary["trigger"] = self.trigger_stats(metas)
        summary["breaker"] = breaker
        summary["finished"] = now_text()
        summary["wall_seconds"] = round(summary["gen_seconds"] + summary["run_seconds"] + summary.get("diff_seconds", 0)
                                        + summary.get("replay_seconds", 0), 3)
        if breaker or self.args.no_cleanup:
            self.log("    熔断 / --no-cleanup：保留现场 %s" % rel_text(bdir))
        else:
            t0 = time.time()
            try:
                summary["cleanup_failed"] = self.cleanup(members, bdir, rel, bad)   # 没取回成结果的机器，目标机上的文件要单独删
            except OSError as ex:                              # 本地删除出错：记下来，不能让一批的结论丢了
                summary["cleanup_failed"] = ["本地：" + str(ex)]
            summary["cleanup_seconds"] = round(time.time() - t0, 3)
            if summary["cleanup_failed"] or summary["remote_cleanup_failed"]:
                self.log("    清理没成功的机器：%s%s" % ("、".join(summary["cleanup_failed"]),
                                                     "".join("；%s：%s" % kv for kv in summary["remote_cleanup_failed"].items())))
        self.append_log(summary)
        return summary

    def trigger_stats(self, metas):
        """按路由、画像、FPCR 各档、数据极值、骨架槽位统计这一批触发了什么。"""
        c = Counter()
        for m in metas:
            c["class:" + str(m.get("class"))] += 1
            c["env:" + str(m.get("env_profile"))] += 1
            c["fpcr:" + str(m.get("fpcr"))] += 1
            c["kind:" + str(m.get("data_kind"))] += 1
            c["slot:" + str(m.get("slot_type"))] += 1
            for k in ("envelope", "sp_base", "unaligned_only", "fallback"):
                c[k] += bool(m.get(k))
            c["fp_atomic"] += (m.get("class") == "A" and m.get("data_kind") == "fp_edge")
        return OrderedDict(sorted(c.items()))

    def write_sigs(self, bdir, machines, blobs, metas, dj):
        """Stage 2A 的每条用例在各机上的结果签名（SHA-256 前 8 位）与当时的对拍结论，给 2B 的 QEMU 浓缩子集拿同一批用例来比。
        tc_sha 是整条 TestCase 的哈希（含编号），tc_key 是去掉编号之后的（跨批次对号用，见 tc_key）。"""
        status = ["agree"] * len(blobs)
        for x in dj["divergences"]:
            status[x["case"]] = x["status"] + (":" + x["whitelist"] if x["whitelist"] else "")
        sigs = OrderedDict()
        for m in machines:
            _, data = tc.load_result_file(os.path.join(bdir, "results", m + ".bin"))
            sigs[m] = [rp.sig(data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE]) for i in range(len(blobs))]
        obj = OrderedDict([("cases", len(blobs)), ("machines", machines), ("cases_fnv1a64", dj["cases_fnv1a64"]),
                           ("tc_sha", [hashlib.sha256(b).hexdigest()[:16] for b in blobs]), ("tc_key", [tc_key(b) for b in blobs]),
                           ("uid", [m.get("uid") for m in metas]), ("status", status), ("sigs", sigs)])
        with open(os.path.join(bdir, "s2a_sigs.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)

    def append_log(self, summary):
        with self.lock:
            with open(os.path.join(self.out, "batch_log.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(summary, ensure_ascii=False) + "\n")

    # ---------------------------------------------------------------- 阶段说明文件
    def gate_summary(self):
        """各桶按规范解码段条件过滤掉多少骨架（setup 里算的）。"""
        out = OrderedDict()
        for s in self.buckets:
            st = self.gate_stats[self.bid_of[s]]
            out[self.bid_of[s]] = OrderedDict([
                ("templates_with_no_usable_skeleton", [uid for uid in (r["uid"] for r in self.buckets[s]) if uid not in self.bpool[s]]),
                ("templates_filtered", len(st)),
                ("skeletons_dropped", sum(v["dropped"]["boundary"] + v["dropped"]["random"] for v in st.values())),
                ("detail", st)])
        return out

    def campaign_files(self):
        info = OrderedDict([
            ("stage", self.args.stage), ("created", now_text()), ("seed", BASE_SEED), ("qemu_only", self.args.qemu_only),
            ("machines_arg", self.args.machines), ("limit", self.args.limit), ("batch_max", self.args.batch_max), ("mem", self.args.mem),
            ("breaker", self.args.breaker), ("reps_replay", self.args.reps_replay), ("minutes", self.args.minutes),
            ("max_cases", self.args.max_cases), ("pool", rel_text(self.args.pool_dir)),
            ("pool_skeletons", self.manifest["skeletons_total"]), ("templates", self.args.templates),
            ("templates_sha256", self.manifest["pool"]["templates_sha256"]), ("semantics_sha256", self.manifest["pool"]["semantics_sha256"]),
            ("profiles", rel_text(self.args.profiles)), ("members", list(self.real_ids) + [EMU]),
            ("buckets", OrderedDict((self.bid_of[s], OrderedDict([("members", list(s)), ("templates", len(rs)), ("fp16_all", self.fp16[s]),
                                                                  ("templates_usable", len(self.bpool[s]))]))
                                     for s, rs in self.buckets.items())),
            ("decode_gates", OrderedDict([
                ("rule", "骨架必须在这个桶每个成员的特性集下都不是规范解码段条件下的未定义编码（sidecar 的 decode_undef，"
                         "gen/decode_gates.py）；模板库 reserved/ 组的未定义对照（UDF）不过滤"),
                ("buckets", self.gate_summary())])),
        ])
        p = os.path.join(self.out, "campaign.json")
        runs = OrderedDict()
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                runs = json.load(f, object_pairs_hook=OrderedDict).get("runs") or OrderedDict()
        runs["%s@%s" % (self.args.stage, info["created"])] = info
        with open(p, "w", encoding="utf-8") as f:
            json.dump(OrderedDict([("kind", "s2_boundary"), ("runs", runs)]), f, ensure_ascii=False, indent=1)
        L = ["# s2_boundary 的桶", "", "桶的划分与骨架池相同：成员按定义全都支持桶里的每条用例。", "",
             "| 桶 | 模板数 | 可用骨架的模板数 | 真机成员 | QEMU | 全员支持 FP16 | 按解码段条件过滤掉的骨架 |", "|---|---|---|---|---|---|---|"]
        for s, rs in self.buckets.items():
            g = self.gate_summary()[self.bid_of[s]]
            L.append("| `%s` | %d | %d | %s | %s | %s | %d 条（%d 条模板） |" % (
                self.bid_of[s], len(rs), len(self.bpool[s]), "、".join(m for m in s if m != EMU) or "无", EMU if EMU in s else "无",
                "是" if self.fp16[s] else "否", g["skeletons_dropped"], g["templates_filtered"]))
        L += ["", "“按解码段条件过滤掉的骨架”：规范解码段里有按位域取值才要求某个特性的条件（如 FCVTZS 的半精度形式要 FEAT_FP16），"
                  "模板的 required_features 里没有这个特性，分桶避不开；发给桶之前逐条按成员的特性集判断，未定义的不发。明细在 campaign.json 的 decode_gates 里。", ""]
        with open(os.path.join(self.out, "buckets.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")

    # ---------------------------------------------------------------- Stage 2A
    def chunks(self, items):
        return [items[i:i + self.args.batch_max] for i in range(0, len(items), self.args.batch_max)]

    def stage_2a(self):
        breaker = False
        total = 0
        for s in self.buckets:
            items = self.limited(self.items_2a(s))
            for k, chunk in enumerate(self.chunks(items)):
                batch = OrderedDict([("batch_id", "2a-%s-%02d" % (self.bid_of[s], k)), ("stage", "2a"), ("phase", "2a"),
                                     ("round_id", None), ("bucket_id", self.bid_of[s])])
                total += len(chunk)
                breaker = self.batch(s, chunk, batch)["breaker"]
                if breaker:
                    self.log("熔断：未解释分歧超过 %d 条，Stage 2A 停在这里" % self.args.breaker)
                    return total, True
        return total, breaker

    # ---------------------------------------------------------------- QEMU 浓缩子集
    def stage_qemu_subset(self):
        """2B 的 QEMU 浓缩子集：只有本机 QEMU 跑，与 Stage 2A 里同一批用例的真机结果逐条比。
        浓缩子集是 Stage 2A 的一部分（少了 random 那部分），用例在两个批次里编号不同，按去掉编号后的哈希（tc_key）对号；
        有一条对不上就没法比，整体判失败——不能悄悄跳过。"""
        res = OrderedDict([("status", "failed"), ("error", None), ("buckets", OrderedDict())])
        try:
            for s in self.buckets:
                bid = self.bid_of[s]
                ref_path = os.path.join(self.out, bid, "s2a_sigs.json")
                if not os.path.exists(ref_path):
                    raise ValueError("找不到 %s：QEMU 浓缩子集要与 Stage 2A 的真机结果比，先跑 --stage 2a" % rel_text(ref_path))
                with open(ref_path, "r", encoding="utf-8") as f:
                    ref = json.load(f, object_pairs_hook=OrderedDict)
                if "tc_key" not in ref:
                    raise ValueError("%s 是旧版 Stage 2A 留下的（没有 tc_key，当时按整条 TestCase 的哈希对号、编号一错位就漏比）："
                                     "先重跑 --stage 2a" % rel_text(ref_path))
                index = OrderedDict()
                for i, h in enumerate(ref["tc_key"]):
                    index.setdefault(h, i)                                  # Stage 2A 里若有内容相同的两条，对上第一条（记下有几条）
                real = [m for m in ref["machines"] if m != QEMU]
                items = self.limited(self.items_qemu_subset(s))
                batch = OrderedDict([("batch_id", "qemu-subset-%s-00" % bid), ("stage", "qemu-subset"), ("phase", "qemu-subset"),
                                     ("round_id", None), ("bucket_id", bid)])
                t0 = time.time()
                blobs, metas, gstats = self.generate(items, batch)
                t_gen = time.time() - t0
                bdir = os.path.join(self.out, "qemu_subset", bid)
                os.makedirs(bdir, exist_ok=True)
                bdir = self.write_subset(bdir, blobs, metas, batch, bid)
                run = rp.run_local_qemu(bdir, 1, self.args.mem, self.args.cpu, "cases.bin", "", True)
                if run["status"] != "ok":
                    raise ValueError("%s 的 QEMU 没跑成：%s" % (bid, "；".join(run["problems"])))
                _, data = tc.load_result_file(os.path.join(bdir, "results", QEMU + ".bin"))
                row = OrderedDict([("cases", len(blobs)), ("gen_seconds", round(t_gen, 3)), ("qemu_seconds", run["seconds"]),
                                   ("qemu_cases_per_s", round(len(blobs) / run["seconds"]) if run["seconds"] else None),
                                   ("not_in_2a", 0), ("dup_in_2a", len(ref["tc_key"]) - len(index)), ("qemu_changed", []), ("differs_from_real", [])])
                for i, (b, m) in enumerate(zip(blobs, metas)):
                    j = index.get(tc_key(b))
                    if j is None:
                        row["not_in_2a"] += 1
                        continue
                    mine = rp.sig(data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE])
                    if mine != ref["sigs"][QEMU][j]:
                        row["qemu_changed"].append(m["uid"])
                    if mine not in {ref["sigs"][m2][j] for m2 in real}:
                        row["differs_from_real"].append(OrderedDict([("case", j), ("uid", m["uid"]), ("asm", m["asm"]),
                                                                     ("env_profile", m["env_profile"]), ("s2a_status", ref["status"][j])]))
                row["matched"] = len(blobs) - row["not_in_2a"]
                res["buckets"][bid] = row
                for name in ("cases.bin", "cases_meta.jsonl", "bucket.json"):
                    os.remove(os.path.join(bdir, name))
                shutil.rmtree(os.path.join(bdir, "results"))
                if row["not_in_2a"]:
                    raise ValueError("%s 有 %d 条用例对不上 Stage 2A（共 %d 条；按去掉编号后的 TestCase 哈希找）：浓缩子集是 Stage 2A 的一部分，"
                                     "对不上就没有可比的真机结果" % (bid, row["not_in_2a"], row["cases"]))
                self.log("QEMU 浓缩子集 %s：%d 条（都对上了 Stage 2A），QEMU %.1fs；与 Stage 2A 的 QEMU 结果不同 %d 条，与 Stage 2A 的真机结果不同 %d 条"
                         % (bid, row["cases"], run["seconds"] or 0, len(row["qemu_changed"]), len(row["differs_from_real"])))
            res["status"] = "ok"
        except (ValueError, OSError, RuntimeError) as ex:
            res["error"] = str(ex)
            self.log("QEMU 浓缩子集出错：%s" % ex)
        self.write_subset_report(res)
        self.qemu_subset_result = res
        return res

    def write_subset(self, bdir, blobs, metas, batch, bid):
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "cases.bin"), "wb") as f:
            f.write(b"".join(blobs))
        with open(os.path.join(bdir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
            for m in metas:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        with open(os.path.join(bdir, "bucket.json"), "w", encoding="utf-8") as f:
            json.dump(OrderedDict([("kind", "pool"), ("id", bid), ("created", now_text()), ("machines", [QEMU]), ("batch", dict(batch)),
                                   ("cases", len(blobs))]), f, ensure_ascii=False, indent=1)
        return bdir

    def write_subset_report(self, res):
        L = ["# QEMU 异步浓缩子集（Stage 2B）", "",
             "- 每条模板 min(2, boundary) 条 boundary 骨架 × 配方 I 的 12 组环境，只有本机 `qemu-aarch64@max` 跑，`--mem %s`。"
             % self.args.mem,
             "- 浓缩子集是 Stage 2A 的一部分（少了 random 那部分）：用例与 Stage 2A 里的同一种子、模板、骨架、环境，只有编号（case_id）不同，"
             "按去掉编号后的 TestCase 哈希（tc_key）对号，再拿 Stage 2A 存下来的各机结果签名逐条比；有一条对不上就整体判失败，不跳过。", "",
             "状态：**%s**%s" % (res["status"], "（%s）" % res["error"] if res["error"] else ""), ""]
        if res["buckets"]:
            L += dr.table(["桶", "用例数", "生成（秒）", "QEMU 耗时（秒）", "QEMU 吞吐（条/秒）", "对上 Stage 2A 的用例", "QEMU 两次结果不同",
                           "QEMU 与 Stage 2A 的真机结果不同"],
                          [(b, r["cases"], r["gen_seconds"], r["qemu_seconds"], r["qemu_cases_per_s"], r["cases"] - r["not_in_2a"],
                            len(r["qemu_changed"]), len(r["differs_from_real"])) for b, r in res["buckets"].items()])
            L.append("")
            for b, r in res["buckets"].items():
                if r["qemu_changed"]:
                    L += ["## `%s`：QEMU 两次结果不同的用例 %d 条" % (b, len(r["qemu_changed"])), "",
                          "、".join("`%s`" % u for u in OrderedDict.fromkeys(r["qemu_changed"])) or "无", ""]
                if r["differs_from_real"]:
                    L += ["## `%s`：QEMU 与 Stage 2A 真机结果不同的用例 %d 条" % (b, len(r["differs_from_real"])), ""]
                    L += dr.table(["Stage 2A 的 case", "模板", "指令", "环境组", "Stage 2A 里的结论"],
                                  [(x["case"], x["uid"], x["asm"].replace("\t", " "), x["env_profile"], x["s2a_status"] or "一致")
                                   for x in r["differs_from_real"][:200]])
                    L.append("")
        L.append("")
        os.makedirs(os.path.join(self.out, "qemu_subset"), exist_ok=True)
        with open(os.path.join(self.out, "qemu_subset", "qemu_subset_report.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(L))
        with open(os.path.join(self.out, "qemu_subset", "qemu_subset.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)

    # ---------------------------------------------------------------- Stage 2B
    def state_path(self):
        return os.path.join(self.out, "state.json")

    def save_state(self, st):
        st["updated"] = now_text()
        tmp = self.state_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_path())

    def stage_2b(self):
        a = self.args
        st = None
        if os.path.exists(self.state_path()):
            with open(self.state_path(), "r", encoding="utf-8") as f:
                st = json.load(f, object_pairs_hook=OrderedDict)
        if st and not st.get("finished") and not a.resume:
            sys.exit("state.json 里有一次没跑完的 Stage 2B（%s）：接着跑加 --resume；要从头跑先把它改名" % st.get("stop_reason"))
        now0 = time.time()
        if a.resume and st and not st.get("finished"):
            state = st
            # 上次没跑完：从上次开跑到现在都算进墙钟（中间停了多久分不出来，宁可少给不超时）
            base = st["elapsed_before_run"] + (now0 - st["run_started_unix"])
            self.log("接着上次的 Stage 2B 跑：已用 %.0f 秒，累计 %d 条，轮次 %d" % (base, state["total_real_cases"], state["round_id"]))
        else:
            base = 0.0
            state = OrderedDict([
                ("stage", "2b"), ("started", now_text()), ("finished", False), ("total_real_cases", 0),
                ("batches", 0), ("phase1_done", OrderedDict((self.bid_of[s], 0) for s in self.buckets)), ("phase1_done_all", False),
                ("phase1_cases", 0), ("phase2_cases", 0), ("round_id", 0), ("rounds_completed", 0),
                ("cursor", OrderedDict((r["uid"], 0) for s in self.buckets for r in self.buckets[s])),
                ("stopped_in_phase", None), ("stop_reason", None), ("budget_minutes", a.minutes), ("max_cases", a.max_cases),
            ])
        budget = a.minutes * 60
        # 墙钟怎么记：elapsed_before_run 是这次开跑之前已经用掉的秒数，run_started_unix 是这次开跑的时刻；
        # 已用时 = elapsed_before_run + (现在 − run_started_unix)。每次存盘只记这两个量，不把“已用时”再叠加进去
        state.update(finished=False, stop_reason=None, elapsed_before_run=round(base, 3), run_started_unix=now0, elapsed_now=0.0)
        self.save_state(state)

        def elapsed():
            return base + time.time() - now0

        def allowed(bid):
            """预算检查（每批开始前）：到点、到量，或者剩下的时间不够再跑一批，就不开新批。"""
            if elapsed() >= budget:
                return "墙钟预算 %.0f 分钟已到" % a.minutes
            if state["total_real_cases"] >= a.max_cases:
                return "累计用例数已到 %d 条的上限" % a.max_cases
            if a.max_batches and state["batches"] >= a.max_batches:
                return "--max-batches %d" % a.max_batches
            est = self.est.get(bid)
            if est is not None and elapsed() + est > budget:
                return "剩下的时间不够再跑一批（这个桶上一批用了 %.0f 秒）" % est
            return None

        # QEMU 浓缩子集在后台线程里跑，不占真机的时间
        subset = None if a.qemu_only or a.no_qemu_subset else threading.Thread(target=self.stage_qemu_subset, daemon=True)
        if subset:
            subset.start()
        stop = None
        try:
            # ---- Phase 1：全部 boundary 骨架 × 配方 I
            if not state["phase1_done_all"]:
                state["stopped_in_phase"] = "phase1"
                for s in self.buckets:
                    bid = self.bid_of[s]
                    for k, chunk in enumerate(self.chunks(self.items_phase1(s))):
                        if k < state["phase1_done"][bid]:
                            continue
                        why = allowed(bid)
                        if why:
                            raise Stop(why)
                        summary = self.batch(s, chunk, OrderedDict([
                            ("batch_id", "2b-p1-%s-%02d" % (bid, k)), ("stage", "2b"), ("phase", "phase1"), ("round_id", None),
                            ("bucket_id", bid)]))
                        self.est[bid] = summary["wall_seconds"] + summary.get("cleanup_seconds", 0)
                        state["phase1_done"][bid] = k + 1
                        state["phase1_cases"] += len(chunk)
                        state["total_real_cases"] += len(chunk)
                        state["batches"] += 1
                        state["elapsed_now"] = round(elapsed(), 3)
                        self.save_state(state)
                        if summary["breaker"]:
                            raise Stop("熔断：这一批的未解释分歧超过 %d 条" % a.breaker)
                state["phase1_done_all"] = True
                state["elapsed_now"] = round(elapsed(), 3)
                self.save_state(state)
                self.log("Phase 1 跑完：累计 %d 条，已用 %.0f 秒" % (state["total_real_cases"], elapsed()))
            # ---- Phase 2：按轮推进
            while True:
                state["stopped_in_phase"] = "phase2"
                for s in self.buckets:
                    bid = self.bid_of[s]
                    why = allowed(bid)
                    if why:
                        raise Stop(why)
                    cursor = OrderedDict(state["cursor"])
                    items = self.items_phase2(s, state["round_id"], cursor)
                    summary = self.batch(s, items, OrderedDict([
                        ("batch_id", "2b-p2-r%02d-%s" % (state["round_id"], bid)), ("stage", "2b"), ("phase", "phase2"),
                        ("round_id", state["round_id"]), ("bucket_id", bid)]))
                    self.est[bid] = summary["wall_seconds"] + summary.get("cleanup_seconds", 0)
                    state["cursor"] = cursor                           # 批次跑成了才把游标记下来
                    state["phase2_cases"] += len(items)
                    state["total_real_cases"] += len(items)
                    state["batches"] += 1
                    state["elapsed_now"] = round(elapsed(), 3)
                    self.save_state(state)
                    if summary["breaker"]:
                        raise Stop("熔断：这一批的未解释分歧超过 %d 条" % a.breaker)
                state["rounds_completed"] = state["round_id"] + 1
                state["round_id"] += 1
                state["elapsed_now"] = round(elapsed(), 3)
                self.save_state(state)
                self.log("第 %d 轮跑完：累计 %d 条，已用 %.0f 秒" % (state["round_id"], state["total_real_cases"], elapsed()))
        except Stop as e:
            stop = str(e)
        finally:
            # 到点、到量、熔断都算这次 Stage 2B 跑完了；只有 --max-batches（调试）或出了异常才是“没跑完”，可以 --resume
            state["stop_reason"] = stop
            if subset:
                subset.join()
            state["qemu_subset"] = OrderedDict((k, v) for k, v in (self.qemu_subset_result or {}).items() if k in ("status", "error"))
            state["finished"] = stop is not None and not stop.startswith("--max-batches")
            if state["finished"]:
                # 跑完了：把这次用掉的时间并进“开跑之前已用掉”的数里，之后 --resume 不会再被计时
                state["elapsed_before_run"], state["run_started_unix"] = round(elapsed(), 3), time.time()
            state["elapsed_now"] = round(elapsed(), 3)
            self.save_state(state)
        self.log("Stage 2B 结束：%s；Phase 1 %d 条、Phase 2 %d 条（跑完 %d 轮，停在第 %d 轮的 %s），共 %d 批，用时 %.0f 秒"
                 % (stop or "预算内全部跑完", state["phase1_cases"], state["phase2_cases"], state["rounds_completed"],
                    state["round_id"], state["stopped_in_phase"], state["batches"], elapsed()))
        return 0

    # ---------------------------------------------------------------- 只生成
    def emit(self, out):
        n = 0
        for s in self.buckets:
            items = self.limited(self.items_2a(s) if self.args.stage == "2a" else self.items_phase1(s))
            t0 = time.time()
            blobs, metas, stats = self.generate(items, OrderedDict([
                ("batch_id", "emit"), ("stage", self.args.stage), ("phase", "emit"), ("round_id", None), ("bucket_id", self.bid_of[s])]))
            bdir = os.path.join(out, self.bid_of[s])
            os.makedirs(bdir, exist_ok=True)
            with open(os.path.join(bdir, "cases.bin"), "wb") as f:
                f.write(b"".join(blobs))
            with open(os.path.join(bdir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
                for m in metas:
                    f.write(json.dumps(m, ensure_ascii=False) + "\n")
            with open(os.path.join(bdir, "bucket.json"), "w", encoding="utf-8") as f:
                json.dump(OrderedDict([("kind", "pool"), ("id", self.bid_of[s]), ("members", list(s)), ("cases", len(blobs))]), f,
                          ensure_ascii=False, indent=1)
            n += len(blobs)
            self.log("%s：%d 条，生成 %.1fs，%s" % (self.bid_of[s], len(blobs), time.time() - t0, json.dumps(OrderedDict(stats), ensure_ascii=False)))
        self.log("已生成 %d 条用例到 %s" % (n, out))
        return 0

    # ---------------------------------------------------------------- 入口
    def run(self):
        a = self.args
        if a.emit_only:
            return self.emit(a.emit_only)
        self.campaign_files()
        if a.stage == "2a":
            total, breaker = self.stage_2a()
            self.log("Stage 2A 结束：%d 条用例%s" % (total, "（熔断）" if breaker else ""))
            return 0
        if a.stage == "qemu-subset":
            res = self.stage_qemu_subset()
            return 0 if res["status"] == "ok" else 1
        return self.stage_2b()


def main():
    ap = argparse.ArgumentParser(description="两阶段单指令边界压测的调度：生成、分发、对拍、回放、删盘。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--stage", required=True, choices=("2a", "2b", "qemu-subset"), help="跑哪个阶段")
    ap.add_argument("--out-dir", default=os.path.join(EL0_MVP_DIR, "cross_campaigns", "s2_boundary"))
    ap.add_argument("--pool-dir", default=os.path.join(EL0_MVP_DIR, "s2_boundary", "skeleton_pool"))
    ap.add_argument("--templates", default=bp.DEFAULT_TEMPLATES)
    ap.add_argument("--profiles", default=bp.DEFAULT_PROFILES)
    ap.add_argument("--semantics", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl"))
    ap.add_argument("--targets", default=bp.DEFAULT_TARGETS)
    ap.add_argument("--remote-dir", default="el0_mvp", help="目标机上 el0_mvp 目录的位置（相对家目录）")
    ap.add_argument("--cpu", default="max", help="本机 QEMU 的 -cpu 型号")
    ap.add_argument("--machines", help="只让这些真机参与（逗号分隔）；默认连接表里的全部")
    ap.add_argument("--min-machines", type=int, default=2, help="成员数（含 QEMU）少于这个值的模板不跑")
    ap.add_argument("--batch-max", type=int, default=50000, help="单批用例数上限")
    ap.add_argument("--mem", choices=("none", "sparse", "full"), default="none")
    ap.add_argument("--qemu-only", action="store_true", help="只跑本机 QEMU，不连真机（预跑用）")
    ap.add_argument("--limit", type=int, default=None, help="每个桶只取前这么多条用例（预跑用）")
    ap.add_argument("--emit-only", default=None, metavar="目录", help="只生成用例到这个目录，不跑")
    ap.add_argument("--breaker", type=int, default=BREAKER, help="单批未解释分歧超过多少条就熔断")
    ap.add_argument("--reps-replay", type=int, default=5, help="未解释分歧回放几遍")
    ap.add_argument("--no-replay", action="store_true")
    ap.add_argument("--no-cleanup", action="store_true", help="批次文件不删（调试用）")
    ap.add_argument("--no-qemu-subset", action="store_true", help="Stage 2B 不在后台跑 QEMU 浓缩子集")
    ap.add_argument("--minutes", type=float, default=45.0, help="Stage 2B 的墙钟预算")
    ap.add_argument("--max-cases", type=int, default=4000000, help="Stage 2B 累计用例数上限")
    ap.add_argument("--max-batches", type=int, default=None, help="最多跑多少批就停（调试用）")
    ap.add_argument("--resume", action="store_true", help="接着 state.json 里没跑完的 Stage 2B 继续")
    args = ap.parse_args()
    s2 = S2(args)
    s2.setup()
    return s2.run()


if __name__ == "__main__":
    sys.exit(main())
