#!/usr/bin/env python3
"""gen/run_chain_3a.py —— 任务七 Stage 3A 的编排：把 cross_campaigns/m2_chain_3a/ 里的 6 个桶在 8 台真机 + 本机 QEMU（-cpu max）上
各跑 1 遍（--mem none，n_reps = 1），不带白名单对拍，分歧两分类并回放，写 m2_chain/run_3a.json 与 run_3a.md。

    python3 -I -B gen/run_chain_3a.py                      # 全部：真机 + QEMU → 对拍 → 分类 → 回放
    python3 -I -B gen/run_chain_3a.py --qemu-only          # 只跑本机 QEMU（先把流程走通）；汇总写到 m2_chain/qemu_only/，不动正式的 run_3a.json
    python3 -I -B gen/run_chain_3a.py --diff-only          # 结果都已在 results/ 里：只对拍、分类、回放
    python3 -I -B gen/run_chain_3a.py --machines kunpeng920,zgc-9079 --no-reuse

流程（逐桶）：
  1. 执行：桶成员真机并行 + 本机 QEMU，走 gen/replay_diffs.py 的 run_remote / run_local_qemu（gen/run_buckets.py 与
     cross/qemu/run_qemu.sh 把 --mem sparse 写死了，任务书不让改）。目标机上只推 cases.bin 与 bucket.json（执行器不需要元数据），
     路径 ~/el0_mvp/cross_campaigns/m2_chain_3a/<桶>/<机器代号>/，结果取回后就删，空目录一路收到 m2_chain_3a/ 为止。结果核对文件头（机器代号、条数、用例集哈希）
     与每条记录的 magic / case_id。results/ 里已经有且核对无误的结果默认复用（--no-reuse 重跑）；每台机器的运行情况
     （用时、吞吐、内核）另存 results/<机器>.run.json，复用时读回来。
  2. 对拍：gen/diff_results.py --whitelist m2_chain/empty_whitelist.jsonl（空文件 = 不带白名单；cross/whitelist.jsonl 一个字节不动），
     写 <桶>/diff_3a.md 与 diff_3a.json。
  3. 分类：未解释的分歧分两类——
     (a) contains_kp920_watch == True 且少数派恰好是桶里全部的鲲鹏 920（kunpeng920、firefly-9078）：每桶按 seq_id 均匀抽样回放
         （默认 5 条）到 m2_chain/replay_3a_kp920/<桶>/；
     (b) 其余全部回放 5 遍（--mem sparse）到 m2_chain/replay_3a/<桶>/replay_report.md。
     各机非正常结束（信号不是 SIGTRAP，或 pc_offset ≠ 4 × insn_count）的用例单独列出：信号、停在第几步、是哪条模板；
     出现 SIGSEGV / SIGBUS / SIGILL 就是生成器 / check_seq 的问题（闭环红线），脚本在最后醒目提示，并把这些用例也回放一遍。
  4. 汇总：m2_chain/run_3a.json（逐桶逐机：条数、用时、吞吐、内核、完整执行率、结束方式类别、一致 / 分歧数、分类与回放结论）
     与 m2_chain/run_3a.md（表格）。报告 m2_chain/report_3a.md 由人据此来写。
"""
import argparse
import concurrent.futures
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))
QEMU = "qemu-aarch64"
KP920 = ("kunpeng920", "firefly-9078")           # 两台鲲鹏 920 的机器代号（FJCVTZS 那一处偏离规范的机器）
BAD_SIGNALS = ("SIGSEGV", "SIGBUS", "SIGILL")     # 这些信号出现一条就是生成器 / check_seq 的问题


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rp = load_mod("replay_diffs", "replay_diffs.py")
ir = rp.ir
rb, tc = rp.rb, rp.tc


def table(header, rows):
    """Markdown 表：右对齐纯数字的列。"""
    def cell(x):
        return str(x).replace("|", "\\|").replace("\n", " ")
    numeric = [all(re.fullmatch(r"[-+]?[\d.]+%?", str(r[k])) for r in rows) for k in range(len(header))] if rows else [False] * len(header)
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---:" if n else "---" for n in numeric) + "|"]
    out += ["| " + " | ".join(cell(x) for x in r) + " |" for r in rows]
    return out


def now_text():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class Run3A(object):
    def __init__(self, args):
        self.args = args
        self.campaign = os.path.abspath(args.campaign)
        self.out_dir = os.path.abspath(args.out_dir)
        os.makedirs(self.out_dir, exist_ok=True)
        self.targets = rb.load_targets(args.targets)
        self.wl = os.path.abspath(args.whitelist)
        if os.path.getsize(self.wl):
            sys.exit("3A 的对拍不能带白名单：--whitelist 要指向一个空文件（%s 不是空的）" % self.wl)
        self.log = []

    def say(self, text):
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), text)
        print(line, flush=True)
        self.log.append(line)

    # ---------------------------------------------------------------- 材料
    def buckets(self):
        """campaign 目录下的桶（按 bucket.json 的 kind == pool 认），顺序按任务书 4.1 的表。"""
        order = ["b_c3deb2a3", "b_ea0a20ce", "b_e7d9a61e", "b_d1f70ac4", "b_01a18228", "b_e7526744"]
        found = []
        for bid in sorted(os.listdir(self.campaign)):
            p = os.path.join(self.campaign, bid, "bucket.json")
            if os.path.isdir(os.path.join(self.campaign, bid)) and os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    desc = json.load(f, object_pairs_hook=OrderedDict)
                if desc.get("kind") == "pool":
                    found.append((bid, os.path.join(self.campaign, bid), desc))
        return sorted(found, key=lambda x: (order.index(x[0]) if x[0] in order else len(order), x[0]))

    def machines_of(self, desc):
        """这个桶参与运行的 (真机列表, 要不要跑本机 QEMU)。"""
        real = [m for m in desc["machines"] if m != QEMU and (not self.args.machines or m in self.args.machines)]
        if self.args.qemu_only:
            return [], True
        return real, not self.args.no_qemu

    def verify(self, path, mid, n, fnv):
        """结果文件：文件头的机器代号、条数、用例集哈希，每条记录的 magic 与 case_id。返回内核版本。"""
        header, data = tc.load_result_file(path)
        if header is None:
            raise ValueError("没有文件头")
        if header["machine_id"] != mid or header["case_count"] != n or header["cases_fnv1a64"] != fnv or len(data) != n * tc.TESTRESULT_SIZE:
            raise ValueError("文件头与这一桶对不上（机器 %s，%d 条，哈希 0x%016X；应为 %s，%d 条，0x%016X）"
                             % (header["machine_id"], header["case_count"], header["cases_fnv1a64"], mid, n, fnv))
        for i in range(n):
            rec = data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE]
            if rec[:4] != tc.TESTRESULT_MAGIC or int.from_bytes(rec[8:12], "little") != i:
                raise ValueError("第 %d 条记录的 magic 或 case_id 不对" % i)
        return header["kernel"]

    # ---------------------------------------------------------------- 执行
    def run_bucket(self, bid, bdir, desc):
        """真机 + QEMU 各跑一遍（或复用核对无误的已有结果），返回 {机器: 运行情况}。"""
        real, qemu = self.machines_of(desc)
        n = desc["cases"]
        with open(os.path.join(bdir, "cases.bin"), "rb") as f:
            fnv = tc.fnv1a64(f.read())
        machines = real + ([QEMU] if qemu else [])
        runs, todo = OrderedDict(), []
        for mid in machines:
            p = os.path.join(bdir, "results", mid + ".bin")
            if self.args.reuse and os.path.exists(p):
                try:
                    kernel = self.verify(p, mid, n, fnv)
                except ValueError as ex:
                    self.say("%s：%s 的已有结果不能用（%s），重跑" % (bid, mid, ex))
                else:
                    runs[mid] = self.read_run_info(bdir, mid, kernel)
                    continue
            todo.append(mid)
        if todo:
            self.say("%s：%s 开始执行（%d 条）" % (bid, "、".join(todo), n))
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(todo))) as ex:
            futs = OrderedDict()
            for m in real:
                if m in todo:
                    futs[ex.submit(rp.run_remote, m, self.targets[m], bdir, "cross_campaigns/m2_chain_3a/%s" % bid, self.args.remote_dir, 1, "none",
                                   "cases.bin", ("bucket.json",), True, True, 3)] = m      # 取回后就删目标机上的批次文件；往上收 3 层空目录到 m2_chain_3a/
            if qemu and QEMU in todo:
                futs[ex.submit(rp.run_local_qemu, bdir, 1, "none", self.args.cpu, "cases.bin", "", True)] = QEMU
            for fut in concurrent.futures.as_completed(futs):
                runs[futs[fut]] = fut.result()
        wall = round(time.time() - t0, 3)
        for mid in machines:
            info = runs.get(mid) or OrderedDict([("machine", mid), ("status", "failed"), ("problems", ["没有排上"]), ("seconds", None)])
            info["reused"] = info.get("reused", False)
            if info["status"] == "ok" and not info.get("kernel"):
                try:
                    info["kernel"] = self.verify(os.path.join(bdir, "results", mid + ".bin"), mid, n, fnv)
                except ValueError as ex:
                    info["status"], info["problems"] = "failed", [str(ex)]
            if info["status"] == "ok" and info.get("seconds"):
                info["cases_per_sec"] = round(n / info["seconds"], 1)
            if info["status"] == "ok" and not info.get("reused"):
                with open(os.path.join(bdir, "results", mid + ".run.json"), "w", encoding="utf-8") as f:
                    json.dump(info, f, ensure_ascii=False, indent=1)
                    f.write("\n")
            runs[mid] = info
            if info["status"] != "ok":
                self.say("%s：%s 没跑成：%s" % (bid, mid, "；".join(info["problems"])[:300]))
        return OrderedDict([("machines", runs), ("wall_seconds", wall), ("failed", [m for m, r in runs.items() if r["status"] != "ok"])])

    def read_run_info(self, bdir, mid, kernel):
        """复用已有结果时，从 results/<机器>.run.json 读回这台机器的运行情况。"""
        info = OrderedDict([("machine", mid), ("status", "ok"), ("problems", []), ("seconds", None), ("kernel", kernel), ("reused", True)])
        p = os.path.join(bdir, "results", mid + ".run.json")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                x = json.load(f, object_pairs_hook=OrderedDict)
            info.update((k, x[k]) for k in ("kind", "cpu", "seconds", "wall_seconds", "cases_per_sec", "log") if k in x)
        return info

    def load_runs(self, bdir, desc):
        """--diff-only：按 results/ 里核对无误的结果与 .run.json 读回各机的运行情况（吞吐表用）。"""
        n = desc["cases"]
        with open(os.path.join(bdir, "cases.bin"), "rb") as f:
            fnv = tc.fnv1a64(f.read())
        runs = OrderedDict()
        for mid in desc["machines"]:
            p = os.path.join(bdir, "results", mid + ".bin")
            if not os.path.exists(p):
                continue
            try:
                kernel = self.verify(p, mid, n, fnv)
            except ValueError:
                continue
            info = self.read_run_info(bdir, mid, kernel)
            if info.get("seconds"):
                info["cases_per_sec"] = round(n / info["seconds"], 1)
            runs[mid] = info
        return OrderedDict([("machines", runs), ("wall_seconds", None), ("failed", [m for m in desc["machines"] if m not in runs])])

    # ---------------------------------------------------------------- 结束方式
    def outcomes(self, bdir, machines):
        """各机的结束方式：类别计数（按机器、按桶 × 模式）、完整执行率、没有走完的用例明细。"""
        metas = [json.loads(line, object_pairs_hook=OrderedDict) for line in open(os.path.join(bdir, "cases_meta.jsonl"), "r", encoding="utf-8")]
        cases = list(tc.iter_testcases(os.path.join(bdir, "cases.bin")))
        out = OrderedDict([("by_machine", OrderedDict()), ("by_mode", OrderedDict()), ("complete_rate", OrderedDict()),
                           ("complete_rate_by_mode", OrderedDict()), ("incomplete", [])])
        for mid in machines:
            p = os.path.join(bdir, "results", mid + ".bin")
            if not os.path.exists(p):
                continue
            header, data = tc.load_result_file(p)
            if header is None:
                continue
            cats, by_mode, tot = Counter(), OrderedDict(), Counter()
            for i, (m, c) in enumerate(zip(metas, cases)):
                r = tc.unpack_result(data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE])
                cat = ir.outcome({"m": m, "c": c, "r": r})
                cats[cat] += 1
                by_mode.setdefault(m["mode"], Counter())[cat] += 1
                tot[m["mode"]] += 1
                if cat != "ok":
                    step = r["pc_offset"] // 4
                    st = m["steps"][step] if 0 <= step < m["insn_count"] else None
                    out["incomplete"].append(OrderedDict([
                        ("machine", mid), ("case", i), ("seq_id", m["seq_id"]), ("env_idx", m["env_idx"]), ("mode", m["mode"]),
                        ("insn_count", m["insn_count"]), ("signal", ir.SIGNAL_NAMES.get(r["signo"], str(r["signo"]))), ("si_code", r["si_code"]),
                        ("pc_offset", r["pc_offset"]), ("fault_addr", "0x%016X" % r["fault_addr"]),
                        ("stop_step", step), ("step_uid", st["uid"] if st else None), ("step_mnemonic", st["mnemonic"] if st else None),
                        ("step_asm", st["asm"] if st else None), ("step_anchor", st["anchor"] if st else None),
                        ("uids", m["uids"]), ("asm", " ; ".join(s["asm"] for s in m["steps"]))]))
            out["by_machine"][mid] = OrderedDict(cats.most_common())
            out["by_mode"][mid] = OrderedDict((mo, OrderedDict(by_mode[mo].most_common())) for mo in by_mode)
            out["complete_rate"][mid] = round(cats["ok"] / max(1, len(metas)), 5)
            out["complete_rate_by_mode"][mid] = OrderedDict((mo, round(by_mode[mo]["ok"] / tot[mo], 5)) for mo in by_mode)
        out["incomplete"] = sorted(out["incomplete"], key=lambda x: (x["case"], x["machine"]))
        return out

    # ---------------------------------------------------------------- 对拍与分类
    def diff(self, bdir):
        """不带白名单对拍，写 diff_3a.md / diff_3a.json，返回 JSON。"""
        md, js = os.path.join(bdir, "diff_3a.md"), os.path.join(bdir, "diff_3a.json")
        cmd = [sys.executable, "-I", "-B", os.path.join(GEN_DIR, "diff_results.py"), "--cases", bdir, "--out", md, "--json-out", js,
               "--whitelist", self.wl]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if not os.path.exists(js):
            raise RuntimeError("diff_results.py 没有写出 diff_3a.json（退出码 %d）：%s%s" % (p.returncode, p.stdout[-400:], p.stderr[-400:]))
        with open(js, "r", encoding="utf-8") as f:
            return json.load(f, object_pairs_hook=OrderedDict)

    def classify(self, d, members):
        """未解释的分歧分两类（见模块说明）。返回 (a 类编号, b 类编号, 逐条分类记录)。"""
        kp = [m for m in KP920 if m in members]
        a_ids, b_ids, recs = [], [], []
        for rec in d["divergences"]:
            if rec["status"] != "unexplained":
                continue
            minority = [m for g in rec["groups"][1:] for m in g]
            env = rec["env"]
            is_a = bool(env.get("contains_kp920_watch")) and bool(kp) and sorted(minority) == sorted(kp)
            (a_ids if is_a else b_ids).append(rec["case"])
            recs.append(OrderedDict([("case", rec["case"]), ("seq_id", env.get("seq_id")), ("env_idx", env.get("env_idx")), ("mode", env.get("mode")),
                                     ("contains_kp920_watch", bool(env.get("contains_kp920_watch"))), ("category", "kp920_watch" if is_a else "other"),
                                     ("majority", rec["majority"]), ("tie", rec["tie"]), ("groups", rec["groups"]), ("fields", rec["fields"]),
                                     ("asm", rec["asm"])]))
        return sorted(a_ids), sorted(b_ids), recs

    @staticmethod
    def sample(ids, k):
        """按编号均匀抽 k 条（编号就是 seq_id × 8 + env，均匀抽样 = 各条链都有机会）。"""
        return ids[::max(1, len(ids) // max(1, k))][:k] if ids else []

    def replay(self, bdir, ids, machines, out_dir):
        summ = rp.replay(bdir, ids, machines, out_dir, reps=self.args.reps, mem="sparse", targets=self.targets, remote_dir=self.args.remote_dir)
        metas = {}
        with open(os.path.join(bdir, "cases_meta.jsonl"), "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    m = json.loads(line, object_pairs_hook=OrderedDict)
                    if m["case_id"] in set(ids):
                        metas[m["case_id"]] = m
        return OrderedDict([("out_dir", summ["out_dir"]), ("reps", summ["reps"]), ("verdicts", summ["verdicts"]),
                            ("failed_machines", [m for m, r in summ["machines"].items() if r["status"] != "ok"]),
                            ("elapsed_seconds", summ["elapsed_seconds"]),
                            ("cases", [OrderedDict(list((k, x[k]) for k in ("case", "verdict", "flaky", "orig_mismatch", "groups"))
                                                   + [("contains_kp920_watch", bool(metas.get(x["case"], {}).get("contains_kp920_watch"))),
                                                      ("mode", metas.get(x["case"], {}).get("mode")),
                                                      ("seq_id", metas.get(x["case"], {}).get("seq_id")),
                                                      ("env_idx", metas.get(x["case"], {}).get("env_idx")), ("asm", x["asm"])])
                                              for x in summ["cases"]])])

    # ---------------------------------------------------------------- 一个桶
    def do_bucket(self, bid, bdir, desc):
        res = OrderedDict([("bucket_id", bid), ("members", desc["machines"]), ("cases", desc["cases"]), ("chains", desc["chains"]),
                           ("mode_quotas", desc.get("mode_quotas")), ("cases_sha256_16", None)])
        if not self.args.diff_only:
            run = self.run_bucket(bid, bdir, desc)
            res["run"] = run
            self.say("%s：执行完成，%d 台没跑成" % (bid, len(run["failed"])))
        else:
            res["run"] = self.load_runs(bdir, desc)
        machines = [m for m in desc["machines"] if os.path.exists(os.path.join(bdir, "results", m + ".bin"))]
        if len(machines) < 2:
            self.say("%s：只有 %d 台的结果，没法对拍，跳过" % (bid, len(machines)))
            res["skipped"] = "结果不足两台"
            return res
        res["outcomes"] = self.outcomes(bdir, machines)
        d = self.diff(bdir)
        res["diff"] = OrderedDict((k, d[k]) for k in ("machines", "compared", "agree", "diverge", "explained", "unexplained", "no_peer", "anomalies",
                                                      "mem_bad", "overlap", "unchecked", "chains", "unsupported", "outcome_by_machine", "kernel", "whitelist_files"))
        a_ids, b_ids, recs = self.classify(d, machines)
        # 回放只用本轮参与的机器（--qemu-only 只有 QEMU；--machines 限定的只有那几台 + QEMU），对拍仍用 results/ 里全部机器的结果
        replay_machines = [m for m in machines if (m == QEMU or not self.args.qemu_only) and (m == QEMU or not self.args.machines or m in self.args.machines)]
        res["replay_machines"] = replay_machines
        if len(replay_machines) < len(machines):
            self.say("%s：回放只在 %s 上做（本轮只跑了这些；对拍用了 results/ 里全部 %d 台）" % (bid, "、".join(replay_machines), len(machines)))
        res["classify"] = OrderedDict([("kp920_watch", a_ids), ("other", b_ids),
                                       ("fields_other", OrderedDict(Counter(f for r in recs if r["category"] == "other" for f in r["fields"]).most_common())),
                                       ("modes_other", OrderedDict(Counter(r["mode"] for r in recs if r["category"] == "other").most_common())),
                                       ("with_watch_other", sum(1 for r in recs if r["category"] == "other" and r["contains_kp920_watch"])),
                                       ("records", recs)])
        self.say("%s：对拍 %d 条，一致 %d、分歧 %d（未解释 %d：(a) 鲲鹏 FJCVTZS 级联 %d，(b) 其余 %d）；没走完 %d 条"
                 % (bid, d["compared"], d["agree"], d["diverge"], d["unexplained"], len(a_ids), len(b_ids), len(res["outcomes"]["incomplete"])))
        if self.args.replay:
            t0 = time.time()
            if a_ids:
                ids = self.sample(a_ids, self.args.kp920_sample)
                res["replay_kp920"] = self.replay(bdir, ids, replay_machines, os.path.join(self.out_dir, "replay_3a_kp920", bid))
                res["replay_kp920"]["sampled"] = ids
                self.say("%s：(a) 类抽样回放 %d 条 → %s" % (bid, len(ids), json.dumps(res["replay_kp920"]["verdicts"], ensure_ascii=False)))
            if b_ids:
                res["replay_other"] = self.replay(bdir, b_ids, replay_machines, os.path.join(self.out_dir, "replay_3a", bid))
                self.say("%s：(b) 类全部回放 %d 条 → %s" % (bid, len(b_ids), json.dumps(res["replay_other"]["verdicts"], ensure_ascii=False)))
            bad = [x for x in res["outcomes"]["incomplete"] if x["signal"] in BAD_SIGNALS]
            if bad:
                ids = sorted({x["case"] for x in bad})
                res["replay_incomplete"] = self.replay(bdir, ids, replay_machines, os.path.join(self.out_dir, "replay_3a_signals", bid))
                res["replay_incomplete"]["signal"] = "SIGSEGV / SIGBUS / SIGILL"
                self.say("%s：**出现 SIGSEGV / SIGBUS / SIGILL %d 条**，已回放" % (bid, len(ids)))
            res["replay_seconds"] = round(time.time() - t0, 3)
        return res

    def summarize(self, results):
        bad_runs = [(b, m) for b, r in results.items() if "run" in r for m in r["run"]["failed"]]
        incomplete = [(b, x) for b, r in results.items() if "outcomes" in r for x in r["outcomes"]["incomplete"]]
        bad_sig = [(b, x) for b, x in incomplete if x["signal"] in BAD_SIGNALS]
        summary = OrderedDict([
            ("campaign", self.args.campaign), ("created", now_text()), ("mem", "none"), ("n_reps", 1), ("replay_reps", self.args.reps),
            ("whitelist", os.path.relpath(self.wl, EL0_MVP_DIR)), ("whitelist_entries", 0),
            ("buckets", OrderedDict((b, OrderedDict((k, r[k]) for k in r if k not in ("classify", "outcomes", "run"))) for b, r in results.items())),
            ("totals", OrderedDict([
                ("buckets", len(results)), ("cases", sum(r["cases"] for r in results.values())),
                ("machines_failed", ["%s/%s" % x for x in bad_runs]),
                ("compared", sum(r["diff"]["compared"] for r in results.values() if "diff" in r)),
                ("agree", sum(r["diff"]["agree"] for r in results.values() if "diff" in r)),
                ("diverge", sum(r["diff"]["diverge"] for r in results.values() if "diff" in r)),
                ("unexplained", sum(r["diff"]["unexplained"] for r in results.values() if "diff" in r)),
                ("kp920_watch", sum(len(r["classify"]["kp920_watch"]) for r in results.values() if "classify" in r)),
                ("other", sum(len(r["classify"]["other"]) for r in results.values() if "classify" in r)),
                ("incomplete_cases", len(incomplete)), ("incomplete_bad_signal", len(bad_sig)),
                ("min_complete_rate", min((v for r in results.values() if "outcomes" in r for v in r["outcomes"]["complete_rate"].values()), default=None)),
            ])),
            ("log", list(self.log)),
        ])
        with open(os.path.join(self.out_dir, "run_3a.json"), "w", encoding="utf-8") as f:
            json.dump(OrderedDict([("summary", summary), ("buckets_detail", results)]), f, ensure_ascii=False, indent=1)
            f.write("\n")
        self.write_md(summary, results)
        print("\n==== 汇总 ====")
        print("桶 %d 个、用例 %d 条；没跑成的机器 %s" % (summary["totals"]["buckets"], summary["totals"]["cases"], summary["totals"]["machines_failed"] or "无"))
        print("对拍 %d 条：一致 %d、分歧 %d（未解释 %d：(a) 鲲鹏 FJCVTZS 级联 %d，(b) 其余 %d）"
              % (summary["totals"]["compared"], summary["totals"]["agree"], summary["totals"]["diverge"], summary["totals"]["unexplained"],
                 summary["totals"]["kp920_watch"], summary["totals"]["other"]))
        print("没有走完的用例 %d 条，其中 SIGSEGV / SIGBUS / SIGILL %d 条；各机完整执行率下限 %s"
              % (len(incomplete), len(bad_sig), summary["totals"]["min_complete_rate"]))
        if bad_sig:
            print("\n*** 闭环红线：出现了 SIGSEGV / SIGBUS / SIGILL ——生成器 / check_seq 的问题，先修再重跑 ***")
            for b, x in bad_sig[:10]:
                print("    %s case %d（%s，env %d）%s 在第 %d 步 %s：%s" % (b, x["case"], x["mode"], x["env_idx"], x["signal"], x["stop_step"],
                                                                      x["step_uid"], x["step_asm"]))
        print("→ %s" % os.path.join(self.out_dir, "run_3a.md"))

    def write_md(self, s, results):
        L = ["# Stage 3A 运行汇总（自动生成：gen/run_chain_3a.py）", "", "生成时间 %s；`--mem none`，每台 1 遍；对拍不带白名单（`%s` 为空文件）。" % (s["created"], s["whitelist"]), ""]
        L += ["## 吞吐", ""] + table(["桶", "机器", "条数", "用时 s", "条/s", "墙钟 s", "内核"], [
            (b, m, r["cases"], ("%.3f" % x["seconds"]) if x.get("seconds") else "—", x.get("cases_per_sec", "—"),
             x.get("wall_seconds", "—"), (x.get("kernel") or "")[:40])
            for b, r in results.items() if "run" in r for m, x in r["run"]["machines"].items()])
        L += ["", "## 完整执行率（SIGTRAP 且 pc_offset == 4 × insn_count）", ""] + table(
            ["桶", "机器", "完整率", "按模式的完整率", "结束方式"], [
                (b, m, "%.2f%%" % (100 * r["outcomes"]["complete_rate"][m]),
                 "；".join("%s %.2f%%" % (mo, 100 * v) for mo, v in r["outcomes"]["complete_rate_by_mode"][m].items()),
                 "；".join("%s %d" % kv for kv in r["outcomes"]["by_machine"][m].items()))
                for b, r in results.items() if "outcomes" in r for m in r["outcomes"]["complete_rate"]])
        L += ["", "## 一致 / 分歧", ""] + table(["桶", "参与机器", "对拍", "一致", "分歧", "未解释", "(a) 鲲鹏 FJCVTZS 级联", "(b) 其余", "已解释", "无法对拍"], [
            (b, len(r["diff"]["machines"]), r["diff"]["compared"], r["diff"]["agree"], r["diff"]["diverge"], r["diff"]["unexplained"],
             len(r["classify"]["kp920_watch"]), len(r["classify"]["other"]), r["diff"]["explained"], r["diff"]["no_peer"])
            for b, r in results.items() if "diff" in r])
        L += ["", "## 回放结论", ""]
        for b, r in results.items():
            for key, title in (("replay_kp920", "(a) 类抽样"), ("replay_other", "(b) 类全部"), ("replay_incomplete", "非正常信号")):
                if key in r:
                    L += ["- %s %s：%d 条 → %s（%d 遍，`--mem sparse`）" % (b, title, len(r[key]["cases"]),
                                                                    "、".join("%s %d" % kv for kv in r[key]["verdicts"].items()), r[key]["reps"])]
        inc = [(b, x) for b, r in results.items() if "outcomes" in r for x in r["outcomes"]["incomplete"]]
        L += ["", "## 没有走完的用例（%d 条）" % len(inc), ""]
        if inc:
            L += table(["桶", "case", "机器", "模式", "信号", "停在第几步", "该步模板", "pc_offset"], [
                (b, x["case"], x["machine"], x["mode"], x["signal"], x["stop_step"], x["step_uid"], x["pc_offset"]) for b, x in inc[:200]])
        else:
            L.append("无。")
        L.append("")
        with open(os.path.join(self.out_dir, "run_3a.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(L))

    # ---------------------------------------------------------------- 全程
    def run(self):
        results = OrderedDict()
        for bid, bdir, desc in self.buckets():
            if self.args.buckets and bid not in self.args.buckets:
                continue
            results[bid] = self.do_bucket(bid, bdir, desc)
        self.summarize(results)
        return results


def build_parser():
    p = argparse.ArgumentParser(prog="run_chain_3a.py", description="任务七 Stage 3A：8 台真机 + 本机 QEMU 跑多指令依赖链，不带白名单对拍，分歧两分类与回放")
    p.add_argument("--campaign", default="cross_campaigns/m2_chain_3a", help="用例目录（gen/gen_chain.py --emit 的产物）")
    p.add_argument("--out-dir", default=None, help="汇总与回放的输出目录（run_3a.json / run_3a.md / replay_3a*/）；默认 m2_chain，"
                                                  "--qemu-only 时默认 m2_chain/qemu_only（免得把正式的 run_3a.json 覆盖成只有 QEMU 的）")
    p.add_argument("--buckets", default="", help="只处理这些桶（逗号分隔）；默认全部")
    p.add_argument("--machines", default="", help="只跑这些真机（逗号分隔）；默认桶的全部成员")
    p.add_argument("--qemu-only", action="store_true", help="只跑本机 QEMU")
    p.add_argument("--no-qemu", action="store_true", help="不跑本机 QEMU")
    p.add_argument("--cpu", default="max", help="本机 QEMU 的 CPU 型号（默认 max）")
    p.add_argument("--reuse", dest="reuse", action="store_true", default=True, help="results/ 里核对无误的已有结果直接复用（默认）")
    p.add_argument("--no-reuse", dest="reuse", action="store_false", help="全部重跑")
    p.add_argument("--diff-only", action="store_true", help="不执行，只对拍、分类、回放")
    p.add_argument("--whitelist", default="m2_chain/empty_whitelist.jsonl", help="对拍用的白名单文件，必须是空文件")
    p.add_argument("--reps", type=int, default=5, help="回放遍数（默认 5）")
    p.add_argument("--kp920-sample", type=int, default=5, help="(a) 类每桶抽样回放的条数（默认 5）")
    p.add_argument("--no-replay", dest="replay", action="store_false", default=True, help="不回放")
    p.add_argument("--remote-dir", default="el0_mvp", help="目标机上放批次的目录（相对家目录）")
    p.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"), help="SSH 连接表")
    return p


def parse_args(argv=None):
    a = build_parser().parse_args(argv)
    if a.out_dir is None:
        a.out_dir = "m2_chain/qemu_only" if a.qemu_only else "m2_chain"
    for key in ("campaign", "out_dir", "whitelist"):
        if not os.path.isabs(getattr(a, key)):
            setattr(a, key, os.path.join(EL0_MVP_DIR, getattr(a, key)))
    a.machines = [m.strip() for m in a.machines.split(",") if m.strip()]
    a.buckets = [b.strip() for b in a.buckets.split(",") if b.strip()]
    return a


def main(argv=None):
    args = parse_args(argv)
    if not os.path.isdir(args.campaign):
        sys.exit("没有用例目录 %s（先跑 gen/gen_chain.py --emit cross_campaigns/m2_chain_3a）" % args.campaign)
    if not os.path.exists(args.whitelist):
        sys.exit("没有白名单占位文件 %s（3A 不带白名单对拍：建一个空文件）" % args.whitelist)
    return Run3A(args).run()


if __name__ == "__main__":
    main()
