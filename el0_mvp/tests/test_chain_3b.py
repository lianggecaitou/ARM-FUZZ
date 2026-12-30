"""tests/test_chain_3b.py —— M2-b1 长跑编排器的离线 / 故障注入自证。

    python3 -I -B tests/test_chain_3b.py

全部使用 --mock-transport（或直接注入 MockBackend），不连接任何 SSH 目标；QEMU 用本机
qemu-aarch64-static。覆盖任务书第 3 节要求的 4 大类、至少 12 个场景：
  R1-R5 断点续跑与生成一致性、W=2 背压、单机重试、按机补跑、同板路径隔离、清理补救、
  QEMU 失败重试、FJCVTZS 三级分流、BATCH_LIMIT / TOTAL_LIMIT 硬熔断。
有检查没通过时退出码为 1。
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(EL0, "gen", "run_chain_3b.py")
TARGETS = os.path.join(EL0, "machines", "ssh_targets.txt")
AUTO_COUNTS = [("b_c3deb2a3", 683), ("b_ea0a20ce", 338), ("b_e7526744", 37),
               ("b_01a18228", 17), ("b_d1f70ac4", 9), ("b_e7d9a61e", 4)]


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


r3b = load_mod("run_chain_3b", RUNNER)
gc, mt = r3b.gc, r3b.mt
passed = failed = 0
skipped = []


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def skip(name, why):
    skipped.append((name, why))
    print("跳过 %s（%s）" % (name, why))


def read_state(out):
    with open(os.path.join(out, "state.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def log_rows(out):
    p = os.path.join(out, "batch_log.jsonl")
    if not os.path.exists(p):
        return []
    return [json.loads(line) for line in open(p, encoding="utf-8") if line.strip()]


def events(out):
    p = os.path.join(out, "events.jsonl")
    return [json.loads(line) for line in open(p, encoding="utf-8") if line.strip()] if os.path.exists(p) else []


def cli(out, extra):
    cmd = [sys.executable, "-I", "-B", RUNNER, "--out-dir", out, "--mock-transport", "--retry-delay", "0",
           "--min-local-free-gib", "0"] + list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def make_args(out, profile, extra=()):
    return r3b.build_parser().parse_args(
        ["--out-dir", out, "--profile", profile, "--mock-transport", "--retry-delay", "0",
         "--min-local-free-gib", "0"] + list(extra))


def make_backend(out, real_delay=0.0):
    return r3b.MockBackend(out, r3b.rb.load_targets(TARGETS), real_delay=real_delay)


def run_inproc(out, profile, extra=(), backend=None, configure=None):
    r = r3b.Runner(make_args(out, profile, extra), backend=backend or make_backend(out))
    if configure:
        configure(r)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = r.run()
    r.close()
    return r, rc


def install_fake_diff(runner):
    """把一个批次的全部独立链都模拟成 Tier 3：第三台机器参与、字段为 x0。
    只替换对拍步骤；真机/QEMU/生成/清理仍走真实状态机。"""
    def fake(self, b):
        metas = mt.load_case_metas(self._batch_dir(b["batch_id"]))
        seen, div = set(), []
        groups = [["cortex-a720-9247"], ["kunpeng920", "firefly-9078", "cortex-a520-9247"]]
        for m in metas:
            if m["seq_id"] in seen:
                continue
            seen.add(m["seq_id"])
            div.append({"case": m["case_id"], "status": "unexplained", "fields": ["x0"],
                        "groups": groups, "tie": False})
        members = [x for x in self.bucket_members[b["bucket_id"]] if x != r3b.QEMU_MEMBER] + [r3b.QEMU]
        obm = {mid: {"ok": b["cases"]} for mid in members}
        p = os.path.join(self._batch_dir(b["batch_id"]), "diff_3b.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"divergences": div, "outcome_by_machine": obm, "compared": b["cases"] * len(members),
                       "agree": 0, "diverge": len(div), "unexplained": len(div)}, f)
        return {"divergences": div, "outcome_by_machine": obm, "compared": b["cases"] * len(members),
                "agree": 0, "diverge": len(div), "unexplained": len(div)}
    runner._run_diff = types.MethodType(fake, runner)


def scenario_r1(root):
    out = os.path.join(root, "r1")
    b0 = "r0000_b_d1f70ac4"
    p = cli(out, ["--profile", "mock_small", "--buckets", "b_d1f70ac4", "--rounds", "1",
                  "--stop-after", b0 + ":partial_real:2"])
    check("R1 第一次运行退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    mids = list(b["real_machines"])
    sts = [b["real_machines"][m]["status"] for m in mids]
    check("R1 中断时仅前 2 台为 REMOTE_CLEANED", sts[:2] == ["REMOTE_CLEANED", "REMOTE_CLEANED"], sts)
    check("R1 中断时其余机器仍为 PENDING", all(x == "PENDING" for x in sts[2:]), sts)
    check("R1 中断时批次未完成、未进 CLEANED", b["phase"] == "REAL_RUNNING" and not s["finished"], b["phase"])
    p = cli(out, ["--resume"])
    check("R1 --resume 退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    check("R1 续跑后前 2 台执行次数仍为 1", [b["real_machines"][m]["attempts"] for m in mids[:2]] == [1, 1],
          [b["real_machines"][m]["attempts"] for m in mids])
    check("R1 续跑后全批 CLEANED", b["phase"] == "CLEANED" and s["finished"], b["phase"])


def scenario_r2(root):
    out = os.path.join(root, "r2")
    b0 = "r0000_b_d1f70ac4"
    p = cli(out, ["--profile", "mock_small", "--buckets", "b_d1f70ac4", "--rounds", "1",
                  "--stop-after", b0 + ":before_diff"])
    check("R2 before_diff 第一次退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    check("R2 中断在 QEMU_DONE、真机和 QEMU 都已完成", b["phase"] == "QEMU_DONE" and b["qemu_attempts"] == 1, b["phase"])
    check("R2 中断时没有对拍日志", not os.path.exists(os.path.join(out, "batch_log.jsonl")))
    real_attempts = {m: b["real_machines"][m]["attempts"] for m in b["real_machines"]}
    qa = b["qemu_attempts"]
    p = cli(out, ["--resume"])
    check("R2 --resume 退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    check("R2 续跑后真机与 QEMU 都没有重跑", {m: b["real_machines"][m]["attempts"] for m in b["real_machines"]} == real_attempts
          and b["qemu_attempts"] == qa, (b["qemu_attempts"], qa))
    check("R2 batch_log 恰好 1 行", len(log_rows(out)) == 1, len(log_rows(out)))
    check("R2 最终 CLEANED", b["phase"] == "CLEANED" and s["finished"], b["phase"])


def scenario_r3(root):
    out = os.path.join(root, "r3")
    b0 = "r0000_b_d1f70ac4"
    p = cli(out, ["--profile", "mock_small", "--buckets", "b_d1f70ac4", "--rounds", "1",
                  "--stop-after", b0 + ":before_cleanup"])
    check("R3 before_cleanup 第一次退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    before_diffed = b.get("diffed_at")
    before_qemu = b["qemu_attempts"]
    check("R3 中断在 DIFFED 且日志已写", b["phase"] == "DIFFED" and len(log_rows(out)) == 1, b["phase"])
    check("R3 中断时本地批次目录仍在", os.path.isdir(os.path.join(out, "batches", b0)))
    p = cli(out, ["--resume"])
    check("R3 --resume 退出码 0", p.returncode == 0, p.stderr[-500:])
    s = read_state(out)
    b = s["batches"][b0]
    check("R3 续跑不重跑 QEMU、不重对拍", b["qemu_attempts"] == before_qemu and b.get("diffed_at") == before_diffed,
          (b["qemu_attempts"], before_qemu, b.get("diffed_at"), before_diffed))
    check("R3 batch_log 仍只有 1 行", len(log_rows(out)) == 1, len(log_rows(out)))
    check("R3 仅补完本地清理并 CLEANED", b["phase"] == "CLEANED" and s["finished"], b["phase"])


def scenario_r4(root):
    def run_two(out, stop_round):
        args = ["--profile", "mock_small", "--rounds", "2"]
        if stop_round is not None:
            args += ["--stop-after-round", str(stop_round)]
        p = cli(out, args)
        if p.returncode:
            raise RuntimeError(p.stderr + p.stdout)
        if stop_round is not None:
            p = cli(out, ["--resume"])
            if p.returncode:
                raise RuntimeError(p.stderr + p.stdout)
    out_i, out_c = os.path.join(root, "r4_int"), os.path.join(root, "r4_cont")
    run_two(out_i, 0)
    run_two(out_c, None)
    a, b = read_state(out_i), read_state(out_c)
    check("R4 两组都 finished", a["finished"] and b["finished"], (a["finished"], b["finished"]))
    same_hashes = all(a["batches"][k]["cases_sha256"] == b["batches"][k]["cases_sha256"] for k in b["batches"])
    check("R4 Round 1 全部 6 桶 cases.bin SHA-256 与连续跑一致", same_hashes)
    check("R4 最终 anchor_uses 完全一致", all(a["buckets"][bid]["anchor_uses"] == b["buckets"][bid]["anchor_uses"] for bid in b["buckets"]))
    check("R4 最终 stlf_ordinal 完全一致", all(a["buckets"][bid]["stlf_ordinal"] == b["buckets"][bid]["stlf_ordinal"] for bid in b["buckets"]))


def scenario_r5(root):
    tmp = os.path.join(root, "r5")
    wa = gc.make_args(["--emit", tmp, "--seed", "20261229", "--no-llvm", "--stats", "-"])
    w = gc.World(wa).setup()
    first = gc.generate_batch(w, "b_d1f70ac4", os.path.join(tmp, "b0"), "r0000_b_d1f70ac4", 0, 0, [2, 1, 1, 1], {}, 0)
    second = gc.generate_batch(w, "b_d1f70ac4", os.path.join(tmp, "b1"), "r0000_b_d1f70ac4", 0, first["end_seq_id"],
                               [3, 2, 1, 1], first["end_anchor_uses"], first["end_stlf_ordinal"])
    again = gc.generate_batch(w, "b_d1f70ac4", os.path.join(tmp, "b1s"), "r0000_b_d1f70ac4", 0, first["end_seq_id"],
                              [3, 2, 1, 1], first["end_anchor_uses"], first["end_stlf_ordinal"])
    same = all(open(os.path.join(tmp, "b1", fn), "rb").read() == open(os.path.join(tmp, "b1s", fn), "rb").read()
               for fn in ("cases.bin", "seqs_meta.jsonl", "cases_meta.jsonl"))
    check("R5 单独生成切片与连续流逐字节一致", same)
    check("R5 STLF 分层序号不因批次边界重置", first["end_stlf_ordinal"] == 1 and second["end_stlf_ordinal"] == 3
          and again["end_stlf_ordinal"] == 3, (first["end_stlf_ordinal"], second["end_stlf_ordinal"]))
    check("R5 锚点状态一致", second["end_anchor_uses"] == again["end_anchor_uses"])
    check("R5 模式配额严格等于显式整数", second["mode_counts"] == {"general_dep": 3, "stlf_chain": 2, "flag_chain": 1,
                                                              "cross_domain_chain": 1}, second["mode_counts"])
    expected = {
        "b_c3deb2a3": [675, 338, 169, 168], "b_ea0a20ce": [450, 225, 113, 112],
        "b_e7526744": [150, 75, 38, 37], "b_01a18228": [105, 53, 26, 26],
        "b_d1f70ac4": [60, 30, 15, 15], "b_e7d9a61e": [60, 30, 15, 15],
    }
    check("R5 4.1 表里的显式配额写入 profile",
          all(r3b.PROFILES["provisional_3b1"]["buckets"][b]["mode_quotas"] == q for b, q in expected.items()))
    lines = [json.loads(x) for x in open(os.path.join(tmp, "b1", "cases_meta.jsonl"), encoding="utf-8")]
    raw = [len(line.rstrip("\n").encode("utf-8")) for line in open(os.path.join(tmp, "b1", "cases_meta.jsonl"), encoding="utf-8")]
    check("R5 薄 cases_meta 每行 < 180 字节且无 asm / steps", max(raw) < 180 and not any("asm" in m or "steps" in m for m in lines),
          max(raw))
    seqs = [json.loads(x) for x in open(os.path.join(tmp, "b1", "seqs_meta.jsonl"), encoding="utf-8")]
    check("R5 seqs_meta 不写反汇编且字段齐", all("asm" not in s and "words" in s and "has_nzcv_reader_after_kp920" in s for s in seqs))
    cases = list(gc.tc.iter_testcases(os.path.join(tmp, "b1", "cases.bin")))
    check("R5 tc_key 可从 cases.bin 100% 重算", all(gc.tc_key_from_testcase(c, "b_d1f70ac4") == m["tc_key"]
                                                  for c, m in zip(cases, lines)))


def scenario_w2(root):
    out = os.path.join(root, "w2")
    p = cli(out, ["--profile", "mock_small", "--rounds", "1",
                  "--buckets", "b_c3deb2a3,b_ea0a20ce,b_e7526744,b_01a18228",
                  "--qemu-delay-sec", "0.6", "--mock-real-delay", "0.05"])
    check("W2 四个小批次退出码 0", p.returncode == 0, p.stderr[-500:])
    ev = events(out)
    check("W2 出现 BACKPRESSURE_PAUSE 和 BACKPRESSURE_RESUME",
          any(x["kind"] == "BACKPRESSURE_PAUSE" for x in ev) and any(x["kind"] == "BACKPRESSURE_RESUME" for x in ev))
    s = read_state(out)
    check("W2 全程 max in_flight <= 2", int(s.get("max_in_flight") or 0) <= 2, s.get("max_in_flight"))
    check("W2 四批全部 CLEANED", len(s["batches"]) == 4 and all(b["phase"] == "CLEANED" for b in s["batches"].values()))
    check("W2 每批 tc_key 校验标志为真", all(b.get("tc_keys_verified") for b in s["batches"].values()))
    check("W2 batch_log 四行", len(log_rows(out)) == 4, len(log_rows(out)))


def scenario_retry_repair(root):
    # 单机第 1 次失败，第 2 次成功
    out = os.path.join(root, "retry")
    b = make_backend(out)
    b.real_failures["kunpeng920"] = 1
    r, rc = run_inproc(out, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"], backend=b)
    s = read_state(out)
    st = s["batches"]["r0000_b_d1f70ac4"]["real_machines"]["kunpeng920"]
    check("单机重试：第一次失败第二次成功，attempts == 2", st["attempts"] == 2 and st["status"] == "REMOTE_CLEANED", st)
    check("单机重试：整批仍 CLEANED", s["batches"]["r0000_b_d1f70ac4"]["phase"] == "CLEANED" and rc == 0)
    # 连续 3 次失败 -> 其余机器已远端清理、故障机保留；再按机补跑
    out2 = os.path.join(root, "repair")
    b2 = make_backend(out2)
    b2.real_failures["kunpeng920"] = 3
    r, rc = run_inproc(out2, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"], backend=b2)
    s = read_state(out2)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    others = {m: x["attempts"] for m, x in bb["real_machines"].items() if m != "kunpeng920"}
    check("按机补跑前：仅故障机 FAILED，其余已 REMOTE_CLEANED",
          bb["real_machines"]["kunpeng920"]["status"] == "FAILED" and
          all(x["status"] == "REMOTE_CLEANED" for m, x in bb["real_machines"].items() if m != "kunpeng920"),
          [(m, x["status"]) for m, x in bb["real_machines"].items()])
    b3 = make_backend(out2)
    a = make_args(out2, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"])
    a.repair_batch = "r0000_b_d1f70ac4"
    r3 = r3b.Runner(a, backend=b3)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc3 = r3.run()
    r3.close()
    s = read_state(out2)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    check("按机补跑只重跑故障机（其余 attempts 不变）",
          all(bb["real_machines"][m]["attempts"] == others[m] for m in others) and
          bb["real_machines"]["kunpeng920"]["status"] == "REMOTE_CLEANED",
          {m: (bb["real_machines"][m]["status"], bb["real_machines"][m]["attempts"]) for m in bb["real_machines"]})
    check("按机补跑后整批闭环", rc3 == 0 and bb["phase"] == "CLEANED", (rc3, bb["phase"]))


def scenario_isolation_cleanup(root):
    out = os.path.join(root, "iso")
    backend = make_backend(out)
    bid = "r0000_b_d1f70ac4"
    a720 = backend.remote_batch_dir("cortex-a720-9247", bid)
    a520 = backend.remote_batch_dir("cortex-a520-9247", bid)
    check("同板 A720/A520 远端路径不同", a720 != a520 and a720.endswith("/cortex-a720-9247/" + bid)
          and a520.endswith("/cortex-a520-9247/" + bid), (a720, a520))
    os.makedirs(a720); os.makedirs(a520)
    open(os.path.join(a720, "cases.bin"), "w").write("a720")
    open(os.path.join(a520, "cases.bin"), "w").write("a520")
    ok, tail = backend.cleanup_remote("cortex-a720-9247", bid)
    check("清理 A720 不改 A520 路径", ok and not os.path.exists(a720) and os.path.exists(a520), (ok, tail))
    # 清理失败写入 pending，下一批开始前自动补清
    out2 = os.path.join(root, "cleanup")
    b2 = make_backend(out2)
    b2.cleanup_failures["kunpeng920"] = 1
    r, rc = run_inproc(out2, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "2"], backend=b2)
    s = read_state(out2)
    ev = events(out2)
    check("清理失败不阻塞对拍且记录 pending，随后自动补清",
          s["pending_remote_cleanups"] == [] and
          any(x["kind"] == "REMOTE_CLEANUP_PENDING" for x in ev) and
          any(x["kind"] == "REMOTE_CLEANUP_RETRY_OK" for x in ev))
    check("清理补救后全部机器为 REMOTE_CLEANED",
          all(x["status"] == "REMOTE_CLEANED" for b in s["batches"].values() for x in b["real_machines"].values()))


def scenario_qemu_retry(root):
    out = os.path.join(root, "q1")
    b = make_backend(out)
    b.qemu_failures = 1
    r, rc = run_inproc(out, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"], backend=b)
    s = read_state(out)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    check("QEMU 首次失败后重试成功，qemu_attempts == 2", rc == 0 and bb["phase"] == "CLEANED" and bb["qemu_attempts"] == 2,
          (rc, bb["phase"], bb["qemu_attempts"]))
    out2 = os.path.join(root, "q3")
    b2 = make_backend(out2)
    b2.qemu_failures = 3
    r, rc = run_inproc(out2, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"], backend=b2)
    s = read_state(out2)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    check("QEMU 连续 3 次失败进入 QEMU_FAILED、不对拍、无日志",
          rc != 0 and bb["phase"] == "QEMU_FAILED" and bb["qemu_attempts"] == 3 and
          not os.path.exists(os.path.join(out2, "batch_log.jsonl")) and
          not os.path.exists(os.path.join(out2, "batches", "r0000_b_d1f70ac4", "diff_3b.json")),
          (rc, bb["phase"], bb["qemu_attempts"]))
    b3 = make_backend(out2)
    a = make_args(out2, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "1"])
    a.resume = True
    r3 = r3b.Runner(a, backend=b3)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc3 = r3.run()
    r3.close()
    s = read_state(out2)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    check("QEMU_FAILED 可由 --resume 继续并闭环", rc3 == 0 and bb["phase"] == "CLEANED" and bb["qemu_attempts"] == 1,
          (rc3, bb["phase"], bb["qemu_attempts"]))


def scenario_tiers(root):
    diff, metas = {"divergences": []}, {}
    groups_kp = [["zgc-9079", "pi-4b-4", "cortex-a720-9247"], ["kunpeng920", "firefly-9078"]]
    groups_third = [["zgc-9079"], ["kunpeng920", "firefly-9078", "cortex-a720-9247"]]
    case = seq = 0
    # 25 Tier1
    for _ in range(25):
        metas[case] = {"seq_id": seq, "contains_kp920_watch": True, "has_nzcv_reader_after_kp920": False}
        diff["divergences"].append({"case": case, "status": "unexplained", "fields": ["out_nzcv"],
                                    "groups": groups_kp, "tie": False})
        case += 1; seq += 1
    # 5 Tier2：有下游 flag_use，扩散到 x0
    for _ in range(5):
        metas[case] = {"seq_id": seq, "contains_kp920_watch": True, "has_nzcv_reader_after_kp920": True}
        diff["divergences"].append({"case": case, "status": "unexplained", "fields": ["out_nzcv", "x0"],
                                    "groups": groups_kp, "tie": False})
        case += 1; seq += 1
    # 20 Tier3：无 FJCVTZS / 第三机 / 无下游 flag_use 却 x0 不同
    for i in range(20):
        if i < 7:
            metas[case] = {"seq_id": seq, "contains_kp920_watch": False, "has_nzcv_reader_after_kp920": False}
            g, f = groups_kp, ["out_nzcv"]
        elif i < 14:
            metas[case] = {"seq_id": seq, "contains_kp920_watch": True, "has_nzcv_reader_after_kp920": False}
            g, f = groups_third, ["x0"]
        else:
            metas[case] = {"seq_id": seq, "contains_kp920_watch": True, "has_nzcv_reader_after_kp920": False}
            g, f = groups_kp, ["x0"]
        diff["divergences"].append({"case": case, "status": "unexplained", "fields": f, "groups": g, "tie": False})
        case += 1; seq += 1
    members = ["zgc-9079", "pi-4b-4", "kunpeng920", "firefly-9078", "cortex-a720-9247", "cortex-a520-9247", "qemu-aarch64"]
    c = r3b.classify_batch("b", "b_c3deb2a3", diff, metas, members)
    check("三级分流：25 Tier1 / 5 Tier2 / 20 Tier3 独立链全对",
          (c["tier1_chains"], c["tier2_chains"], c["tier3_chains"]) == (25, 5, 20),
          (c["tier1_chains"], c["tier2_chains"], c["tier3_chains"]))
    check("Tier2 每批最多抽 2 条独立链回放", len(c["tier2_sample_chains"]) <= 2 and len(c["tier2_sample_ids"]) <= 2)
    # 同一条链的 8 个环境不能计成 8 次发现
    one = {"divergences": []}
    m1 = {}
    for env in range(8):
        m1[env] = {"seq_id": 0, "contains_kp920_watch": True, "has_nzcv_reader_after_kp920": False}
        one["divergences"].append({"case": env, "status": "unexplained", "fields": ["out_nzcv"],
                                   "groups": groups_kp, "tie": False})
    c1 = r3b.classify_batch("b", "b_c3deb2a3", one, m1, members)
    check("同链 8 环境只计 1 条独立链", c1["tier1_chains"] == 1 and c1["tier1_cases"] == 8,
          (c1["tier1_chains"], c1["tier1_cases"]))
    check("25/5/20 在 20 条/50 条阈值下不熔断", r3b.fuse_decision(20, 20, 5, 20, 50) is None)
    # BATCH_LIMIT：实际走状态机，保留现场，返回非 0
    out = os.path.join(root, "fuse_batch")
    r = r3b.Runner(make_args(out, "mock_fuse", ["--rounds", "1"]), backend=make_backend(out))
    install_fake_diff(r)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = r.run()
    r.close()
    s = read_state(out)
    bb = s["batches"]["r0000_b_d1f70ac4"]
    check("单批 21 条 Tier3 触发 BATCH_LIMIT 且返回非 0",
          rc != 0 and bb["fuse_reason"] == "BATCH_LIMIT" and s["total_tier3_chains"] == 21,
          (rc, bb.get("fuse_reason"), s.get("total_tier3_chains")))
    check("BATCH_LIMIT 保留本地现场、证据和 1 行日志",
          os.path.isdir(os.path.join(out, "batches", "r0000_b_d1f70ac4")) and
          os.path.exists(os.path.join(out, "diffs", "r0000_b_d1f70ac4", "diff.json")) and
          len(log_rows(out)) == 1)
    # TOTAL_LIMIT：3 批各 10 条 Tier3，累计 30 超 25
    out2 = os.path.join(root, "fuse_total")
    r2 = r3b.Runner(make_args(out2, "mock_total", ["--rounds", "3", "--fuse-total-limit", "25"]), backend=make_backend(out2))
    install_fake_diff(r2)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc2 = r2.run()
    r2.close()
    s2 = read_state(out2)
    third = s2["batches"]["r0002_b_d1f70ac4"]
    check("TOTAL_LIMIT：前两批 CLEANED，第三批保留现场并触发",
          rc2 != 0 and s2["total_tier3_chains"] == 30 and third["fuse_reason"] == "TOTAL_LIMIT" and
          s2["batches"]["r0000_b_d1f70ac4"]["phase"] == "CLEANED" and
          s2["batches"]["r0001_b_d1f70ac4"]["phase"] == "CLEANED" and third["phase"] == "DIFFED",
          (rc2, s2.get("total_tier3_chains"), third.get("fuse_reason"), third["phase"]))


def scenario_auto_quota(root):
    """M2-b2 1.1：sqrt 自动配额、保底、取整、模式配额、6500 链切子批和跨子批连续性。"""
    expected = {"b_c3deb2a3": 4376, "b_ea0a20ce": 3078, "b_e7526744": 1019,
                "b_01a18228": 690, "b_d1f70ac4": 502, "b_e7d9a61e": 335}
    shares, alloc = r3b.compute_auto_sqrt_quotas(AUTO_COUNTS, 10000, 0.02)
    check("auto_sqrt_v1 精确命中任务书 10000 链配额", alloc == expected, alloc)
    check("auto_sqrt_v1 占比合计精确为 1", abs(sum(shares.values()) - 1.0) < 1e-12, shares)
    snapshot = r3b.build_auto_quota_snapshot(AUTO_COUNTS, 10000, 40000, 0.02)
    check("auto 桶顺序按 (-chains, bucket_id)", list(snapshot) ==
          ["b_c3deb2a3", "b_ea0a20ce", "b_e7526744", "b_01a18228", "b_d1f70ac4", "b_e7d9a61e"], list(snapshot))
    modes_ok = True
    for bid, info in snapshot.items():
        if info["mode_quotas"] != r3b.compute_mode_quotas(expected[bid]):
            modes_ok = False
        if len(info["sub_batches"]) != 1 or info["sub_batches"][0]["chains"] != expected[bid]:
            modes_ok = False
    check("auto 6 桶 63 轮模式配额/单子批正确", modes_ok and sum(v["cases"] for v in snapshot.values()) == 80000,
          {k: v["mode_quotas"] for k, v in snapshot.items()})

    # 极端微桶与 25 个均等小桶：占比不得低于 eff_min，总和仍精确。
    for name, counts in (("micro", [("a", 900), ("b", 200), ("c", 1)]),
                         ("equal25", [("b%02d" % i, 1) for i in range(25)])):
        sh, al = r3b.compute_auto_sqrt_quotas(counts, 10000, 0.02)
        eff = min(0.02, 0.40 / len(counts))
        check("auto 保底 %s：占比 >= eff_min 且总和 10000" % name,
              sum(al.values()) == 10000 and all(v >= eff - 1e-12 for v in sh.values()),
              (min(sh.values()), eff, sum(al.values())))
    # 真正触发 Water-filling 冻结的分布：30 个 1 链微桶 + 1 个巨大桶。
    frozen_counts = [("big", 1000000)] + [("t%02d" % i, 1) for i in range(30)]
    sh, al = r3b.compute_auto_sqrt_quotas(frozen_counts, 10000, 0.02)
    eff = 0.40 / 31
    check("auto 保底冻结：30 个微桶全部抬到 eff_min", all(abs(sh["t%02d" % i] - eff) < 1e-12 for i in range(30))
          and abs(sum(sh.values()) - 1.0) < 1e-12 and sum(al.values()) == 10000,
          (sh["t00"], eff, sum(al.values())))

    # 6,500 链单桶：应自动切 3,250 + 3,250，每子批独立模式取整。
    snap6500 = r3b.build_auto_quota_snapshot([("solo", 1)], 6500, 40000, 0.02)
    subs = snap6500["solo"]["sub_batches"]
    specs6500 = r3b.build_auto_round_batch_specs(0, snap6500)
    check("auto 单桶 6,500 链切成 _p00/_p01 各 3,250",
          len(subs) == 2 and [x["chains"] for x in subs] == [3250, 3250] and
          [x["mode_quotas"] for x in subs] == [[1625, 813, 406, 406], [1625, 813, 406, 406]] and
          [x["batch_id"] for x in specs6500] == ["r0000_solo_p00", "r0000_solo_p01"], subs)
    check("auto 6,500 链子批案例数 26,000 < 40,000",
          [x["cases"] for x in specs6500] == [26000, 26000] and
          all(x["chains"] * 8 == x["cases"] for x in specs6500))

    # 小规模单桶跨子批：seq_id / anchor_uses / stlf_ordinal 必须续接，不重置。
    out = os.path.join(root, "auto_sub")
    args = r3b.build_parser().parse_args(["--out-dir", out, "--quota-profile", "auto_sqrt_v1",
                                          "--round-chains", "10", "--max-batch-cases", "40",
                                          "--target-rounds", "1", "--buckets", "b_d1f70ac4",
                                          "--mock-transport", "--min-local-free-gib", "0"])
    r = r3b.Runner(args)
    try:
        b0spec, b1spec = r.round_specs[0]
        check("auto 小规模一桶 10 链按 5+5 切子批",
              [x["batch_id"] for x in (b0spec, b1spec)] == ["r0000_b_d1f70ac4_p00", "r0000_b_d1f70ac4_p01"]
              and [x["chains"] for x in (b0spec, b1spec)] == [5, 5],
              [(x["batch_id"], x["chains"]) for x in (b0spec, b1spec)])
        b0 = r._new_batch(b0spec)
        r._generate(b0)
        b1 = r._new_batch(b1spec)
        check("auto 子批 seq_id 连续", b1["seq_id_start"] == b0["seq_id_start"] + b0["chains"] == 5,
              (b0["seq_id_start"], b0["chains"], b1["seq_id_start"]))
        check("auto 子批 anchor_uses 连续不重置", b1["start_anchor_uses"] == b0["end_anchor_uses"],
              (len(b0["end_anchor_uses"]), len(b1["start_anchor_uses"])))
        check("auto 子批 stlf_ordinal 连续不重置",
              b1["start_stlf_ordinal"] == b0["end_stlf_ordinal"] and b1["start_stlf_ordinal"] == 1,
              (b0["end_stlf_ordinal"], b1["start_stlf_ordinal"]))
    finally:
        r.close()


def scenario_coverage_bitmap(root):
    """M2-b2 1.2：200 条链 set 口径对比位图、幂等、文件大小和 resume 不重复计数。"""
    wa = gc.make_args(["--emit", os.path.join(root, "cov_world"), "--no-llvm", "--stats", "-"])
    wa.targets = TARGETS
    world = gc.World(wa).setup()
    active = sorted(u for u, ok in world.valid.items() if ok)
    bdir = os.path.join(root, "cov200_batch")
    gc.generate_batch(world, "b_d1f70ac4", bdir, "cov200", 0, 0, [100, 50, 25, 25], {}, 0)
    seqs = [json.loads(line) for line in open(os.path.join(bdir, "seqs_meta.jsonl"), encoding="utf-8") if line.strip()]
    expected_pairs, expected_templates, expected_hits = set(), set(), {}
    for seq in seqs:
        us = seq["uids"]
        for u in us:
            expected_templates.add(u)
            expected_hits[u] = expected_hits.get(u, 0) + 1
        for a, b in zip(us, us[1:]):
            expected_pairs.add((a, b))
    covout = os.path.join(root, "cov_out")
    tracker = r3b.CoverageTracker(covout, active)
    M = tracker.M
    check("coverage_uids 固化全部活跃模板 M=1088", M == 1088 and tracker.uid_list == active, M)
    check("coverage_pairs.bin 严格 ceil(M*M/8)=147968 B",
          os.path.getsize(os.path.join(covout, "coverage_pairs.bin")) == (M * M + 7) // 8 == 147968,
          os.path.getsize(os.path.join(covout, "coverage_pairs.bin")))
    uid_before = open(os.path.join(covout, "coverage_uids.json"), "rb").read()
    delta = tracker.apply_batch("cov200", seqs)
    check("coverage 位图与 200 链 Python set 唯一模板对数 100% 相等",
          tracker.unique_pairs_total == len(expected_pairs) and
          sum(x.bit_count() for x in tracker.bits) == len(expected_pairs) and
          all(tracker.bits[(tracker.uid_index[a] * M + tracker.uid_index[b]) >> 3] &
              (1 << ((tracker.uid_index[a] * M + tracker.uid_index[b]) & 7)) for a, b in expected_pairs),
          (tracker.unique_pairs_total, len(expected_pairs)))
    check("coverage 唯一模板集合与 set 口径相等",
          tracker.unique_templates_total == len(expected_templates) and
          {tracker.uid_list[i] for i, c in enumerate(tracker.state["template_hit_counts"]) if c > 0} == expected_templates,
          (tracker.unique_templates_total, len(expected_templates)))
    check("coverage 模板命中次数逐 UID 一致",
          all(tracker.state["template_hit_counts"][tracker.uid_index[u]] == expected_hits[u] for u in expected_templates))
    check("coverage 新对/新模板增量正确且 applied_batches 记账",
          delta["new_pairs"] == len(expected_pairs) and delta["new_templates"] == len(expected_templates) and
          tracker.state["applied_batches"] == ["cov200"], delta)
    check("coverage mode_counts 合计 200", sum(tracker.state["mode_counts"].values()) == 200, tracker.state["mode_counts"])
    state_size = os.path.getsize(os.path.join(covout, "coverage_state.json"))
    check("coverage_state.json 轻量（<50 KB，且无旧 templates/pairs 大列表）",
          state_size < 50 * 1024 and "templates" not in tracker.state and "pairs" not in tracker.state, state_size)
    uid_after = open(os.path.join(covout, "coverage_uids.json"), "rb").read()
    check("coverage_uids.json 只写一次（内容不变）", uid_before == uid_after)
    before = bytes(tracker.bits)
    again = tracker.apply_batch("cov200", seqs)
    check("同一 batch_id 重复 apply 幂等，不重复加对",
          again.get("already_applied") and tracker.unique_pairs_total == len(expected_pairs) and bytes(tracker.bits) == before and
          tracker.state["applied_batches"] == ["cov200"], again)

    # before_cleanup 续跑：coverage 已应用，resume 后不得重复加。
    resout = os.path.join(root, "cov_resume")
    b0 = "r0000_b_d1f70ac4"
    p1 = cli(resout, ["--profile", "mock_small", "--buckets", "b_d1f70ac4", "--rounds", "1",
                      "--stop-after", b0 + ":before_cleanup"])
    import json as _json
    c1 = _json.load(open(os.path.join(resout, "coverage_state.json"), encoding="utf-8"))
    uid1 = open(os.path.join(resout, "coverage_uids.json"), "rb").read()
    p2 = cli(resout, ["--profile", "mock_small", "--buckets", "b_d1f70ac4", "--rounds", "1", "--resume"])
    c2 = _json.load(open(os.path.join(resout, "coverage_state.json"), encoding="utf-8"))
    uid2 = open(os.path.join(resout, "coverage_uids.json"), "rb").read()
    check("before_cleanup 续跑后 coverage 只应用一次",
          p1.returncode == 0 and p2.returncode == 0 and c1["applied_batches"] == c2["applied_batches"] == [b0] and
          c1["unique_pairs_total"] == c2["unique_pairs_total"] and len(log_rows(resout)) == 1 and uid1 == uid2,
          (p1.returncode, p2.returncode, c1["applied_batches"], c2["applied_batches"]))


def scenario_state_slim(root):
    """M2-b2 1.2：378 批合成 state 紧凑化后 <1 MB；锚点快照已删。"""
    base_path = os.path.join(EL0, "m2_chain_3b", "evidence", "final_state_3b1.json")
    base = json.load(open(base_path, encoding="utf-8"), object_pairs_hook=r3b.OrderedDict)
    templates = {}
    for b in base["batches"].values():
        templates.setdefault(b["bucket_id"], b)
    snapshot = r3b.build_auto_quota_snapshot(AUTO_COUNTS, 10000, 40000, 0.02)
    state = copy.deepcopy(base)
    state["rounds"] = 63
    state["quota_profile"] = "auto_sqrt_v1"
    state["round_chains"] = 10000
    state["max_batch_cases"] = 40000
    state["min_bucket_share"] = 0.02
    state["tier2_batch_replay_cap"] = 1
    state["tier2_global_replay_cap"] = 20
    state["tier2_replayed_chains_total"] = 0
    state["tier2_global_replay_cap_reached"] = False
    state["min_remote_free_gib"] = 1.0
    state["min_local_free_gib"] = 10.0
    state["disk_check_interval_rounds"] = 5
    state["last_min_remote_free_gib_host"] = "cyl@cpufuzz.ddns.net:9206"
    state["last_min_remote_free_gib"] = 5.4
    state["bucket_ids"] = list(snapshot)
    state["bucket_plan"] = r3b.OrderedDict((b, r3b.OrderedDict([
        ("chains", snapshot[b]["chains"]), ("mode_quotas", list(snapshot[b]["mode_quotas"]))])) for b in snapshot)
    state["computed_round_quotas"] = snapshot
    state["transport"] = "mock"
    state["finished"] = True
    state["stop_reason"] = None
    state["max_in_flight"] = 2
    batches = r3b.OrderedDict()
    for r in range(63):
        for spec in r3b.build_auto_round_batch_specs(r, snapshot):
            b = copy.deepcopy(templates[spec["bucket_id"]])
            b["batch_id"] = spec["batch_id"]
            b["round_id"] = r
            b["bucket_id"] = spec["bucket_id"]
            b["part_idx"] = spec["part_idx"]
            b["phase"] = "CLEANED"
            b["seq_id_start"] = r * 10000
            b["seq_count"] = spec["chains"]
            b["chains"] = spec["chains"]
            b["cases"] = spec["cases"]
            b["mode_quotas"] = list(spec["mode_quotas"])
            r3b.Runner._compact_batch(None, b)
            batches[spec["batch_id"]] = b
    state["batches"] = batches
    out = os.path.join(root, "slim_state")
    os.makedirs(out, exist_ok=True)
    sp = os.path.join(out, "state.json")
    r3b.write_json_atomic(sp, state, compact=True)
    size = os.path.getsize(sp)
    check("378 批合成 state 紧凑化后严格 <1 MB", len(batches) == 378 and size < 1024 * 1024, (len(batches), size))
    check("CLEANED 批次已删 start/end_anchor_uses 并标记 compacted",
          all(b.get("compacted") and "start_anchor_uses" not in b and "end_anchor_uses" not in b for b in batches.values()))
    need = ("phase", "round_id", "bucket_id", "seq_id_start", "seq_count", "cases_sha256", "real_machines",
            "qemu_attempts", "diffed_at", "cleaned_at", "tier1_chains", "tier2_chains", "tier3_chains", "tc_keys_verified")
    check("CLEANED 批次保留任务书要求的审计/续跑字段",
          all(all(k in b for k in need) for b in batches.values()))
    cov_state = {"schema_version": 2, "uid_count": 1088, "unique_templates_total": 1088,
                 "unique_pairs_total": 79518, "template_hit_counts": [12345] * 1088,
                 "mode_counts": {"general_dep": 315000, "stlf_chain": 157500, "flag_chain": 78750,
                                 "cross_domain_chain": 78750},
                 "stlf_overlap": {"exact": 30000, "sub": 2000, "partial": 1000}, "stlf_base_mode": {"same": 1000, "diff": 1000},
                 "applied_batches": list(batches), "pairs_bitmap_sha256": "0" * 64, "updated": "2026-12-30T00:00:00"}
    csp = os.path.join(out, "coverage_state.json")
    r3b.write_json_atomic(csp, cov_state, compact=True)
    csize = os.path.getsize(csp)
    check("378 批 coverage_state 轻量（<50 KB）", csize < 50 * 1024, csize)


def scenario_tier2_caps(root):
    """M2-b2 1.3：每批 cap 1、全局 cap 3；15 条 Tier2 入账，只有 3 条回放。"""
    out = os.path.join(root, "tier2_caps")
    orig = mt.load_case_metas

    def patched_meta(cdir):
        rows = orig(cdir)
        for m in rows:
            m["contains_kp920_watch"] = True
            m["has_nzcv_reader_after_kp920"] = True
        return rows

    mt.load_case_metas = patched_meta

    def fake_tier2(self, b):
        metas = mt.load_case_metas(self._batch_dir(b["batch_id"]))
        seen, div = set(), []
        groups = [["cortex-a720-9247", "cortex-a520-9247", "qemu-aarch64"], ["kunpeng920", "firefly-9078"]]
        for m in metas:
            if m["seq_id"] in seen:
                continue
            seen.add(m["seq_id"])
            if len(seen) <= 3:
                div.append({"case": m["case_id"], "status": "unexplained", "fields": ["out_nzcv", "x0"],
                            "groups": groups, "tie": False})
        members = [x for x in self.bucket_members[b["bucket_id"]] if x != r3b.QEMU_MEMBER] + [r3b.QEMU]
        obm = {mid: {"ok": b["cases"]} for mid in members}
        payload = {"divergences": div, "outcome_by_machine": obm, "compared": b["cases"] * len(members),
                   "agree": 0, "diverge": len(div), "unexplained": len(div)}
        with open(os.path.join(self._batch_dir(b["batch_id"]), "diff_3b.json"), "w", encoding="utf-8") as f:
            json.dump(payload, f)
        return payload

    def configure(r):
        r._run_diff = types.MethodType(fake_tier2, r)

    try:
        backend = make_backend(out)
        r, rc = run_inproc(out, "mock_small", ["--buckets", "b_d1f70ac4", "--rounds", "5",
                                               "--tier2-batch-replay-cap", "1", "--tier2-global-replay-cap", "3"],
                            backend=backend, configure=configure)
        s = read_state(out)
        rows = [json.loads(x) for x in open(os.path.join(out, "tier2_ledger.jsonl"), encoding="utf-8") if x.strip()]
        ev = events(out)
        cap_ev = [x for x in ev if x["kind"] == "TIER2_REPLAY_CAP_REACHED"]
        dirs = sorted(os.listdir(os.path.join(out, "diffs"))) if os.path.isdir(os.path.join(out, "diffs")) else []
        logs = log_rows(out)
        check("Tier2 cap：5 批各 3 条独立链全部计数", rc == 0 and s["finished"] and
              all(b["tier2_chains"] == 3 for b in s["batches"].values()) and
              sum(x["tier2_chains"] for x in logs) == 15, (rc, [(k, v["tier2_chains"]) for k, v in s["batches"].items()]))
        check("Tier2 ledger 15 行、键唯一、15 条独立链全覆盖",
              len(rows) == 15 and len({(x["batch_id"], x["seq_id"]) for x in rows}) == 15 and
              len({x["seq_id"] for x in rows}) == 15)
        check("Tier2 实际回放且落盘 diffs/ 的链数严格 = 3",
              s["tier2_replayed_chains_total"] == 3 and sum(1 for x in rows if x["replayed"]) == 3 and
              sum(x["tier2_replayed"] for x in logs) == 3 and len(dirs) == 3, (s["tier2_replayed_chains_total"], len(dirs)))
        check("Tier2 全局上限事件只写一次、cap=3、不熔断",
              len(cap_ev) == 1 and cap_ev[0]["cap"] == 3 and cap_ev[0]["total"] == 3 and
              s["tier2_global_replay_cap_reached"] and not s.get("fuse_reason"), cap_ev)
        check("Tier2 ledger 字段齐全",
              all(all(k in x for k in ("batch_id", "round_id", "bucket_id", "seq_id", "case_id", "tc_key",
                                        "diff_fields", "minority_machines", "replayed")) for x in rows))
        prog = os.path.join(out, "progress_milestones.jsonl")
        check("Tier2 5 轮长跑写入最终里程碑且含 Tier2 计数",
              os.path.exists(prog) and len(open(prog, encoding="utf-8").read().splitlines()) == 1 and
              json.loads(open(prog, encoding="utf-8").read().splitlines()[0])["tier2_chains_total"] == 15)
    finally:
        mt.load_case_metas = orig


def scenario_low_disk_guard(root):
    """M2-b2 1.3：Round0 5.0、Round1 不查、Round2 0.8 -> 退出 2 并等 in-flight 清空；resume 再检查并续跑。"""
    out = os.path.join(root, "low_disk")
    backend = make_backend(out)
    backend.remote_free_gib_by_round = {2: {"pi-4b-4": 0.8}}
    extra = ["--buckets", "b_d1f70ac4", "--rounds", "3", "--disk-check-interval-rounds", "2",
             "--qemu-delay-sec", "0.3"]
    r, rc = run_inproc(out, "mock_small", extra, backend=backend)
    s = read_state(out)
    ev = events(out)
    disk_ev = [x for x in ev if x["kind"] == "DISK_CHECK"]
    low_ev = [x for x in ev if x["kind"] == "LOW_DISK_PAUSE"]
    check("低盘：Round2 触发保护，退出码严格为 2",
          rc == 2 and s["stop_reason"] == "LOW_DISK_GUARD" and not s["finished"], (rc, s.get("stop_reason")))
    check("低盘：Round0 启动查一次、Round1 不查、Round2 查一次",
          [(x["round"], x["reason"]) for x in disk_ev] == [(0, "startup"), (2, "interval")],
          [(x["round"], x["reason"]) for x in disk_ev])
    pi = [x for x in disk_ev if x["round"] == 2][0]["remote"]
    pi_row = [x for x in pi if "pi-4b-4" in x["machines"]]
    check("低盘：仅 pi-4b-4 模拟 0.8 GiB 被识别为低盘",
          len(pi_row) == 1 and pi_row[0]["free_gib"] == 0.8 and pi_row[0]["ok"] is False and
          len(low_ev) == 1 and any("9206" in h for h in low_ev[0]["low_hosts"]),
          (pi_row, low_ev))
    check("低盘：触发前在途批次全部推进到 CLEANED，Round2 未开新批",
          set(s["batches"]) == {"r0000_b_d1f70ac4", "r0001_b_d1f70ac4"} and
          all(b["phase"] == "CLEANED" for b in s["batches"].values()),
          [(k, b["phase"]) for k, b in s["batches"].items()])

    backend2 = make_backend(out)
    r2, rc2 = run_inproc(out, "mock_small", extra + ["--resume"], backend=backend2)
    s2 = read_state(out)
    ev2 = events(out)
    disk_ev2 = [x for x in ev2 if x["kind"] == "DISK_CHECK"]
    check("低盘续跑：resume 入口重新检查磁盘（Round2 startup），随后正常完成",
          rc2 == 0 and s2["finished"] and s2.get("stop_reason") is None and
          [(x["round"], x["reason"]) for x in disk_ev2] == [(0, "startup"), (2, "interval"), (2, "startup")] and
          len(s2["batches"]) == 3 and all(b["phase"] == "CLEANED" for b in s2["batches"].values()),
          (rc2, [(x["round"], x["reason"]) for x in disk_ev2], s2.get("stop_reason")))
    prog = os.path.join(out, "progress_milestones.jsonl")
    check("低盘恢复后最终里程碑落盘", os.path.exists(prog) and len(open(prog, encoding="utf-8").read().splitlines()) == 1)


def main():
    root = tempfile.mkdtemp(prefix="el0_chain3b_test_")
    try:
        for fn in (scenario_r1, scenario_r2, scenario_r3, scenario_r4, scenario_r5,
                   scenario_w2, scenario_retry_repair, scenario_isolation_cleanup,
                   scenario_qemu_retry, scenario_tiers, scenario_auto_quota,
                   scenario_coverage_bitmap, scenario_state_slim, scenario_tier2_caps,
                   scenario_low_disk_guard):
            print("\n== %s ==" % fn.__name__)
            fn(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("\n合计 %d 项：通过 %d，跳过 %d，没通过 %d" % (passed + len(skipped), passed, len(skipped), failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
