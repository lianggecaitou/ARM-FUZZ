"""tests/test_gen_chain.py —— gen/gen_chain.py（多指令依赖链生成器，任务七 M2-a）的回归测试：离线，只读模板库、sidecar、骨架池和特性档案。

    python3 -I tests/test_gen_chain.py                  # 全部（含 2,000 条链的足量生成与本机 QEMU 真跑，约 1 分钟）
    GEN_CHAIN_FAST=1 python3 -I tests/test_gen_chain.py  # 跳过足量生成那两项

  · 分桶配额、STLF 部分重叠的 delta 集合；
  · 小规模生成（--scale 0.02）：文件结构、编号规则、8 组环境的 FPCR / 锚点规则、锚点约束、双池归属、两类的排除、
    每条用例都能由元数据原样重建出 seq_ir 并通过 check_seq、重新打包与 cases.bin 逐字节相同；同种子两次生成逐字节相同；
    生成过程不起任何子进程（热路径没有 llvm-mc）；多指令序列的回放通路（本机 QEMU、--mem sparse、replay_report.md）；
  · 足量生成（任务书 4.1 的配额）：6 个桶 2,000 条链 16,000 条用例，多指令有效活跃池覆盖率（红线 99%）、每条链都含桶锚点，
    本机 QEMU 真跑一遍，完整执行率（红线 99.5%）。

有检查没通过时退出码为 1。
"""
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gc = load_mod("gen_chain", os.path.join(EL0, "gen", "gen_chain.py"))
iu, tc = gc.iu, gc.tc
FAST = os.environ.get("GEN_CHAIN_FAST") == "1"
passed = failed = 0
skipped = []


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def skip(name):
    skipped.append(name)
    print("跳过 %s" % name)


def run_gen(out_dir, extra=()):
    args = gc.make_args(["--emit", out_dir, "--stats", "-"] + list(extra))
    return gc.generate(args)


def load_bucket(bdir):
    metas = [json.loads(line, object_pairs_hook=OrderedDict) for line in open(os.path.join(bdir, "cases_meta.jsonl"), "r", encoding="utf-8")]
    cases = list(tc.iter_testcases(os.path.join(bdir, "cases.bin")))
    with open(os.path.join(bdir, "bucket.json"), "r", encoding="utf-8") as f:
        desc = json.load(f, object_pairs_hook=OrderedDict)
    with open(os.path.join(bdir, "cases.bin"), "rb") as f:
        return metas, cases, desc, f.read()


# ---------------- G1：配额与 delta 集合
want = {"b_c3deb2a3": (800, (400, 200, 100, 100)), "b_ea0a20ce": (500, (250, 125, 63, 62)), "b_e7d9a61e": (100, (50, 25, 13, 12)),
        "b_d1f70ac4": (120, (60, 30, 15, 15)), "b_01a18228": (180, (90, 45, 23, 22)), "b_e7526744": (300, (150, 75, 38, 37))}
ok = all(gc.mode_quotas(n, q) == list(q) for n, q in want.values()) and all(sum(gc.mode_quotas(n, q)) == n for n in range(0, 60) for _, q in want.values())
check("G1 mode_quotas：任务书 4.1 的六个桶按配额原样分到四种模式，任意链数下四种模式之和等于链数", ok,
      [(n, q, gc.mode_quotas(n, q)) for n, q in want.values() if gc.mode_quotas(n, q) != list(q)])
check("G2 overlap_deltas（delta 是读相对写的偏移，只有互不包含的相交才算部分重叠）：4 字节写对 8 字节读只能是读在前方错开 [1,2,3]；"
      "8 字节写对 4 字节读只能是读伸出到前方 [−2,−1]；同宽 4 对 4 是 [−2,−1,1,2,3]；4 字节写对 2 字节读是 [−1,3]；"
      "2 字节写对 8 字节读只剩 [1]；1 字节对 1 字节做不成部分重叠",
      gc.overlap_deltas(4, 8) == [1, 2, 3] and gc.overlap_deltas(8, 4) == [-2, -1] and gc.overlap_deltas(4, 4) == [-2, -1, 1, 2, 3]
      and gc.overlap_deltas(1, 1) == [] and gc.overlap_deltas(4, 2) == [-1, 3] and gc.overlap_deltas(2, 8) == [1],
      tuple(gc.overlap_deltas(a, b) for a, b in ((4, 8), (8, 4), (4, 4), (1, 1), (4, 2), (2, 8))))

# ---------------- G3：小规模生成的结构核对
tmp = tempfile.mkdtemp(prefix="chain_test_")
try:
    out = os.path.join(tmp, "small")
    real_run, real_popen = subprocess.run, subprocess.Popen

    def _no_sub(*a, **k):
        raise AssertionError("生成过程起了子进程：%r" % (a[0][:3],))
    subprocess.run = subprocess.Popen = _no_sub
    try:
        st = run_gen(out, ["--scale", "0.02", "--no-llvm"])
        no_subprocess = True
    except AssertionError as ex:
        no_subprocess, st = False, None
        print("     %s" % ex)
    finally:
        subprocess.run, subprocess.Popen = real_run, real_popen
    check("G3 小规模生成（--scale 0.02 --no-llvm）全程不起子进程：热路径没有 llvm-mc", no_subprocess and st is not None and st["totals"]["chains"] > 0,
          None if st is None else st["totals"])
    profiles = json.load(open(os.path.join(EL0, "machines", "hardware_profiles.json"), "r", encoding="utf-8"))
    w = gc.World(gc.make_args(["--emit", out, "--stats", "-", "--no-llvm"])).setup()
    by_uid, sem = w.templates_by_uid, w.semantics_by_uid
    excl_of = {w.bid_of[s]: set(us) for s, us in w.excl.items()}
    common_of = {w.bid_of[s]: set(us) for s, us in w.common.items()}
    problems, n_cases, n_chains, modes, envs, fpcr_env = [], 0, 0, Counter(), Counter(), Counter()
    for bid in sorted(os.listdir(out)):
        metas, cases, desc, blob = load_bucket(os.path.join(out, bid))
        chains = OrderedDict()
        for i, (m, c) in enumerate(zip(metas, cases)):
            L = m["insn_count"]
            if not (m["case_id"] == c["case_id"] == i and int(m["encoding"], 16) == c["code"][0] and L == c["insn_count"]
                    and ["0x%08X" % x for x in c["code"][:L]] == m["words"] and c["code"][L] == iu.BRK0):
                problems.append((bid, i, "编号 / 编码没有对齐"))
            if not (m["case_id"] == m["seq_id"] * 8 + m["env_idx"] and m["env_profile"] == gc.ENV_NAMES[m["env_idx"]]):
                problems.append((bid, i, "case_id = seq_id × 8 + env_idx 或环境名不对"))
            if m["mode"] != chains.get(m["seq_id"], m["mode"]):
                problems.append((bid, i, "同一条链的模式不一致"))
            chains[m["seq_id"]] = m["mode"]
            if m["bucket_id"] != bid or m["campaign_id"] != gc.CAMPAIGN:
                problems.append((bid, i, "桶名或 campaign_id 不对"))
            # 寄存器角色硬规则：SP 只读且落在 [0x1000, 0xF000]；基址 / 变址 / 回写寄存器互不相交；长度 1–16
            r = m["reg_roles"]
            if not (c["init_sp"] == tc.SANDBOX_ADDR + 0xC000 and 1 <= L <= 16 and len(set(r["base_regs"])) == 2 and len(r["wb_regs"]) <= 2
                    and not (set(r["base_regs"]) & {r["idx_reg"]}) and not (set(r["wb_regs"]) & (set(r["base_regs"]) | {r["idx_reg"]}))
                    and not (set(r["hot_x"]) & (set(r["base_regs"]) | {r["idx_reg"]} | set(r["wb_regs"])))):
                problems.append((bid, i, "寄存器角色分区不合规"))
            # 8 组环境的 FPCR / 锚点规则
            seq_id, e, f = m["seq_id"], m["env_idx"], int(m["fpcr"], 16)
            fp16_all = all("FEAT_FP16" in profiles[k]["feats"] for k in desc["machines"] if k != gc.QEMU)
            want_f = (gc.FPCR_DEFAULT if e in (0, 1, 4, 5, 6, 7) else (gc.FPCR_RP, gc.FPCR_RM, gc.FPCR_RZ)[seq_id % 3] if e == 2
                      else (0x03000000 if not fp16_all else (0x03080000 if seq_id % 2 == 0 else 0x02080000)))
            if f != want_f:
                problems.append((bid, i, "FPCR 不符合环境规则（env %d）" % e))
            if e == 4 and (c["init_nzcv"] >> 28) != seq_id % 16:
                problems.append((bid, i, "Env 4 的 NZCV 不是 seq_id %% 16"))
            anchors = m["anchor_indices"]
            need = 2 if m["mode"] == "general_dep" else 1
            if len(anchors) < need or any(not m["steps"][k]["anchor"] for k in anchors) or any(m["steps"][k]["anchor"] for k in range(L) if k not in anchors):
                problems.append((bid, i, "锚点个数或 anchor_indices 不对"))
            if any(m["steps"][k]["uid"] not in excl_of[bid] for k in anchors):
                problems.append((bid, i, "锚点不在 exclusive_pool 里"))
            if any(s["uid"] not in common_of[bid] for s in m["steps"]):
                problems.append((bid, i, "有一步不在 common_pool 里"))
            if any(by_uid[s["uid"]]["mnemonic"] == "UDF" or sem[s["uid"]].get("mem_class") == "exclusive" or sem[s["uid"]].get("suspend_group")
                   for s in m["steps"]):
                problems.append((bid, i, "序列里有 UDF / 独占访问族 / 暂存队列里的模板"))
            if m["contains_kp920_watch"] != any(s["uid"] in gc.KP920_WATCH_UIDS for s in m["steps"]):
                problems.append((bid, i, "contains_kp920_watch 标注不对"))
            if any(s["uid"] in gc.KP920_WATCH_UIDS for s in m["steps"]) and not all("FEAT_JSCVT" in profiles[k]["feats"] for k in desc["machines"] if k != gc.QEMU):
                problems.append((bid, i, "FJCVTZS 出现在不支持 FEAT_JSCVT 的成员桶里"))
            # 由元数据原样重建 seq_ir：check_seq 通过，重新打包与 cases.bin 里的记录逐字节相同
            env = iu.make_env_profile(m["env_profile"], c["init_x"], c["init_v"], c["init_sp"], c["init_nzcv"], c["mem_seed"], c["init_fpcr"], c["init_fpsr"])
            specs = [OrderedDict([("uid", s["uid"]), ("skeleton_word", int(s["skeleton_word"], 16)), ("reg_map", s["reg_map"]), ("slot_type", s["slot_type"]),
                                  ("access_bytes", s["access_bytes"]), ("anchor", s["anchor"])]) for s in m["steps"]]
            ir = iu.build_seq_ir(specs, m["reg_roles"], env, i, by_uid, sem, code_base_offset=8)
            ok_ir = not ir["problems"] and ir["words"] == c["code"][:L]
            if ok_ir:
                ok_ir = iu.pack_seq_ir(ir, tc.pack_testcase, code_base_offset=8) == blob[i * tc.TESTCASE_SIZE:(i + 1) * tc.TESTCASE_SIZE]
            if not ok_ir:
                problems.append((bid, i, "由元数据重建的 seq_ir 过不了 check_seq 或打包结果不同", ir["problems"][:2]))
            n_cases += 1
            modes[m["mode"]] += 1
            envs[e] += 1
        n_chains += len(chains)
        # 桶内 seq_id 从 0 连续编号，模式顺序 general_dep → stlf_chain → flag_chain → cross_domain_chain
        order = [chains[k] for k in sorted(chains)]
        ranks = [gc.MODES.index(x) for x in order]
        if not n_cases or ranks != sorted(ranks) or sorted(chains) != list(range(len(chains))) or desc["cases"] != len(metas):
            problems.append((bid, "seq_id 编号或模式顺序不对"))
    check("G4 小规模生成的 %d 条用例（%d 条链）：编号、编码、锚点、双池、两类排除、寄存器角色、8 组环境的 FPCR / NZCV 规则全部合规，"
          "每条用例都能由元数据重建 seq_ir 并通过 check_seq、重新打包逐字节相同" % (n_cases, n_chains), not problems, problems[:6])
    check("G5 KP920_WATCH_UIDS 固定为 FJCVTZS_32D_float2int；两类的排除：UDF 1 条、独占访问族 24 条，多指令有效活跃池 1088 条",
          gc.KP920_WATCH_UIDS == {"A64/simd_dp/float2int/FJCVTZS_32D_float2int"} and len(w.excluded["UDF"]) == 1 and len(w.excluded["exclusive"]) == 24
          and sum(1 for v in w.valid.values() if v) == 1088 and len(w.pool) == 1113, (len(w.excluded["UDF"]), len(w.excluded["exclusive"]), sum(1 for v in w.valid.values() if v)))
    # 同种子两次生成逐字节相同；换了种子就不同
    a1 = run_gen(os.path.join(tmp, "d1"), ["--buckets", "b_d1f70ac4", "--scale", "0.1", "--no-llvm"])
    a2 = run_gen(os.path.join(tmp, "d2"), ["--buckets", "b_d1f70ac4", "--scale", "0.1", "--no-llvm"])
    a3 = run_gen(os.path.join(tmp, "d3"), ["--buckets", "b_d1f70ac4", "--scale", "0.1", "--no-llvm", "--seed", "7"])
    h = lambda d: hashlib.sha256(open(os.path.join(d, "b_d1f70ac4", "cases.bin"), "rb").read()).hexdigest()
    check("G6 确定性：同一种子两次生成 cases.bin 的 SHA-256 相同，换种子后不同", h(os.path.join(tmp, "d1")) == h(os.path.join(tmp, "d2")) != h(os.path.join(tmp, "d3")),
          (h(os.path.join(tmp, "d1"))[:16], h(os.path.join(tmp, "d2"))[:16], h(os.path.join(tmp, "d3"))[:16]))
    # derive_asm（没有 llvm-mc 时用的推算文本）与 llvm-mc 的反汇编核对
    if shutil.which("llvm-mc"):
        bp = load_mod("build_skeleton_pool", os.path.join(EL0, "gen", "build_skeleton_pool.py"))
        mc = bp.Mc(shutil.which("llvm-mc"))
        metas = [json.loads(l) for b in sorted(os.listdir(out)) for l in open(os.path.join(out, b, "cases_meta.jsonl"), "r", encoding="utf-8")]
        pairs = OrderedDict()
        for m in metas:
            for s in m["steps"]:
                pairs[(s["uid"], s["encoding"], json.dumps(s["reg_map"], sort_keys=True), s["slot_type"], s["skeleton_idx"])] = s["asm"]
        words = sorted({int(k[1], 16) for k in pairs})
        texts = dict(zip(words, mc.disassemble(words)))
        total = same = 0
        for k, asm in pairs.items():
            total += 1
            same += texts[int(k[1], 16)] is not None and gc.norm_asm(texts[int(k[1], 16)]) == gc.norm_asm(asm)
        check("G7 --no-llvm 时按骨架文本推算出来的 asm，与 llvm-mc 对实际编码的反汇编是同一个写法的占 %.1f%%（别名写法随寄存器号变的除外）"
              % (100.0 * same / max(1, total)), total >= 100 and same >= 0.97 * total, (same, total))
    else:
        skip("G7 推算的 asm 与 llvm-mc 反汇编核对（本机没有 llvm-mc）")
    # 多指令序列的回放通路：抽用例 → 本机 QEMU 多遍（--mem sparse）→ 核对 → replay_report.md（用 show_case 渲染带内存记录的序列视图）
    if shutil.which("qemu-aarch64-static"):
        rp = load_mod("replay_diffs", os.path.join(EL0, "gen", "replay_diffs.py"))
        bdir = os.path.join(out, "b_e7d9a61e")
        info = rp.run_local_qemu(bdir, 1, "none", "max", "cases.bin", "", True)
        ids = [json.loads(l)["case_id"] for l in open(os.path.join(bdir, "cases_meta.jsonl"), "r", encoding="utf-8")
               if json.loads(l)["sem"]["is_store"]][:3]
        summ = rp.replay(bdir, ids, ["qemu-aarch64"], os.path.join(tmp, "replay"), reps=2, mem="sparse")
        text = open(os.path.join(tmp, "replay", "replay_report.md"), "r", encoding="utf-8").read()
        check("G12 多指令序列的回放通路：本机 QEMU 抽 %d 条含写内存的序列回放 2 遍（--mem sparse）→ replay_report.md 生成，用例视图带每步反汇编与内存改动；"
              "各遍结果与原始结果逐字节相同" % len(ids),
              info["status"] == "ok" and len(ids) == 3 and summ["verdicts"] == {"NOT_REPRODUCED": 3}
              and all(v["same_as_original"] and v["stable"] for x in summ["cases"] for v in x["per_machine"].values())
              and text.count("← 第") >= 3 and "内存改动" in text,
              (info["problems"], summ["verdicts"], [v["same_as_original"] for x in summ["cases"] for v in x["per_machine"].values()],
               text.count("← 第"), "内存改动" in text))
    else:
        skip("G12 多指令序列的回放通路（本机没有 qemu-aarch64-static）")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------- G8：足量生成（任务书 4.1 的配额）与本机 QEMU 真跑
if not FAST:
    tmp = tempfile.mkdtemp(prefix="chain_full_")
    try:
        st = run_gen(os.path.join(tmp, "full"))
        t = st["totals"]
        quotas_ok = all(st["buckets"][b]["chains"] == n and [st["buckets"][b]["modes"][m] for m in gc.MODES] == list(q) for b, (n, q) in want.items())
        check("G8 足量生成：6 个桶 2,000 条链、16,000 条用例，各桶与四种模式的条数与任务书 4.1 的表一致；生成 %.1f 秒（热路径没有 llvm-mc），"
              "llvm-mc 只在事后反汇编 %.3f 秒（%d 批）；没有解码不出的编码" % (t["generation_seconds"], t["llvm_seconds"], t["llvm_calls"]),
              quotas_ok and t["chains"] == 2000 and t["cases"] == 16000 and t["undecodable"] == 0 and t["generation_seconds"] < 300 and t["llvm_calls"] <= 4,
              (dict((b, (st["buckets"][b]["chains"], dict(st["buckets"][b]["modes"]))) for b in st["buckets"]), dict(t)))
        cov = st["coverage"]
        # 每条链的锚点数（按模式）：general_dep 至少 2 条，其余至少 1 条，且都在独占池里
        anchor_bad, anchors_by_mode = [], {}
        for bid in sorted(st["buckets"]):
            chains = OrderedDict()
            for line in open(os.path.join(tmp, "full", bid, "cases_meta.jsonl"), "r", encoding="utf-8"):
                mm = json.loads(line)
                chains[mm["seq_id"]] = (mm["mode"], mm["anchor_indices"], [mm["steps"][k]["uid"] for k in mm["anchor_indices"]])
            for sid, (mode, idxs, uids) in chains.items():
                anchors_by_mode.setdefault(mode, []).append(len(idxs))
                if len(idxs) < (2 if mode == "general_dep" else 1) or any(u not in excl_of[bid] for u in uids):
                    anchor_bad.append((bid, sid, mode, idxs))
        check("G9 多指令有效活跃池覆盖率 %.2f%%（%d / %d，红线 99%%）：每条独占模板都当过锚点；每条链都含桶锚点（general_dep 至少 2 条，其余至少 1 条，"
              "按模式每条链的锚点数下限 %s）"
              % (100 * cov["ratio"], cov["covered"], cov["valid_active_pool"], dict((mo, min(v)) for mo, v in anchors_by_mode.items())),
              cov["ratio"] >= 0.99 and cov["valid_active_pool"] == 1088 and not cov["uncovered_active_templates"]
              and all(st["buckets"][b]["anchor_templates_used"] == st["buckets"][b]["exclusive_pool"]
                      and all(n > 0 for n in st["anchor_uses"][b].values()) for b in st["buckets"]) and not anchor_bad,
              (cov["ratio"], cov["uncovered_active_templates"][:5],
               dict((b, (st["buckets"][b]["anchor_templates_used"], st["buckets"][b]["exclusive_pool"])) for b in st["buckets"]), anchor_bad[:4]))
        dens = dict((b, st["buckets"][b]["dep_density"]) for b in st["buckets"])
        extra = dict((b, st["buckets"][b]["extra"]) for b in st["buckets"])
        same_ratio = dict((b, extra[b]["stlf"]["base_mode"].get("same", 0) / sum(extra[b]["stlf"]["base_mode"].values()))
                          for b in extra if "stlf" in extra[b])
        stlf_total = sum(sum(extra[b]["stlf"]["overlap"].values()) for b in extra if "stlf" in extra[b])
        cls_share = {c: sum(extra[b]["stlf"]["overlap"].get(c, 0) for b in extra if "stlf" in extra[b]) / stlf_total for c in ("exact", "sub", "partial")}
        same_all = sum(extra[b]["stlf"]["base_mode"].get("same", 0) for b in extra if "stlf" in extra[b]) / stlf_total
        check("G10 依赖密度：各桶平均每条链 raw_near %.2f–%.2f、raw_far %.2f–%.2f、waw %.2f–%.2f、war %.2f–%.2f；"
              "STLF 链按序号分层后三类重叠占 exact %.0f%% / sub %.0f%% / partial %.0f%%、同基址直连 %.1f%%（任务书 40 / 30 / 30、30 %%），"
              "各桶同基址“想要 = 实现”；flag 链每条至少 2 条 flag_set → flag_use 边；cross 链每条至少 2 次跨域" % (
                  min(d["raw_near"] for d in dens.values()), max(d["raw_near"] for d in dens.values()), min(d["raw_far"] for d in dens.values()),
                  max(d["raw_far"] for d in dens.values()), min(d["waw"] for d in dens.values()), max(d["waw"] for d in dens.values()),
                  min(d["war"] for d in dens.values()), max(d["war"] for d in dens.values()),
                  100 * cls_share["exact"], 100 * cls_share["sub"], 100 * cls_share["partial"], 100 * same_all),
              all(d["raw_near"] >= 2 and d["raw_far"] >= 0.5 and d["waw"] >= 0.3 and d["war"] >= 0.5 for d in dens.values())
              and all(set(extra[b]["stlf"]["overlap"]) == {"exact", "sub", "partial"} for b in extra if "stlf" in extra[b])
              and 0.38 <= cls_share["exact"] <= 0.42 and 0.28 <= cls_share["sub"] <= 0.32 and 0.28 <= cls_share["partial"] <= 0.32
              and 0.28 <= same_all <= 0.32
              and all(extra[b]["stlf"]["base_mode"].get("same", 0) == extra[b]["stlf"]["same_base_wanted"] for b in extra if "stlf" in extra[b])
              and all(extra[b]["flag_edges_min"] >= 2 for b in extra if "flag_edges_min" in extra[b])
              and all(extra[b]["cross_edges_per_chain"] >= 2 for b in extra if "cross_edges_per_chain" in extra[b]),
              (dens, dict((b, extra[b].get("stlf")) for b in extra if "stlf" in extra[b])))
        qemu, runner = shutil.which("qemu-aarch64-static"), os.path.join(EL0, "cross", "qemu", "runner_el0.static")
        if qemu and os.access(runner, os.X_OK):
            ir_mod = load_mod("inspect_results", os.path.join(EL0, "gen", "inspect_results.py"))
            cats, bad, total_cases, per_mode = Counter(), [], 0, Counter()
            for bid in sorted(st["buckets"]):
                bdir = os.path.join(tmp, "full", bid)
                metas = [json.loads(l) for l in open(os.path.join(bdir, "cases_meta.jsonl"), "r", encoding="utf-8")]
                p = subprocess.run([qemu, "-cpu", "max", runner, "--in", os.path.join(bdir, "cases.bin"), "--out", os.path.join(tmp, "r.bin"),
                                    "--machine", "qemu-aarch64", "--mem", "none"], capture_output=True, text=True)
                header, data = tc.load_result_file(os.path.join(tmp, "r.bin"))
                if p.returncode or header is None:
                    bad.append((bid, "QEMU 退出码 %d" % p.returncode, p.stderr[-200:]))
                    continue
                for i, m in enumerate(metas):
                    r = tc.unpack_result(data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE])
                    cat = ir_mod.outcome({"m": m, "c": {"insn_count": m["insn_count"]}, "r": r})
                    cats[cat] += 1
                    per_mode[(m["mode"], cat)] += 1
                    total_cases += 1
                    if cat != "ok":
                        bad.append((bid, i, m["mode"], ir_mod.SIGNAL_NAMES.get(r["signo"]), r["pc_offset"], m["insn_count"], m["asm"][:120]))
            rate = cats["ok"] / max(1, total_cases)
            print("     本机 QEMU：%d 条用例，%s；按模式：%s" % (total_cases, dict(cats), dict(per_mode)))
            check("G11 本机 QEMU（-cpu max）真跑 16,000 条用例：完整执行率（SIGTRAP 且 pc_offset == 4 × insn_count）%.2f%%，红线 99.5%%" % (100 * rate),
                  rate >= 0.995 and total_cases == 16000, bad[:5])
        else:
            skip("G11 本机 QEMU 真跑足量生成的用例（没有 qemu-aarch64-static 或 cross/qemu/runner_el0.static）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
else:
    skip("G8–G11 足量生成与本机 QEMU 真跑（GEN_CHAIN_FAST=1）")

print("\n合计 %d 项：通过 %d，跳过 %d，没通过 %d" % (passed + failed + len(skipped), passed, len(skipped), failed))
sys.exit(1 if failed else 0)
