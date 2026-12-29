"""tests/test_chain_3b.py —— M2-b1 长跑编排器的离线 / 故障注入自证。

    python3 -I -B tests/test_chain_3b.py

全部使用 --mock-transport（或直接注入 MockBackend），不连接任何 SSH 目标；QEMU 用本机
qemu-aarch64-static。覆盖任务书第 3 节要求的 4 大类、至少 12 个场景：
  R1-R5 断点续跑与生成一致性、W=2 背压、单机重试、按机补跑、同板路径隔离、清理补救、
  QEMU 失败重试、FJCVTZS 三级分流、BATCH_LIMIT / TOTAL_LIMIT 硬熔断。
有检查没通过时退出码为 1。
"""
import contextlib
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
    cmd = [sys.executable, "-I", "-B", RUNNER, "--out-dir", out, "--mock-transport", "--retry-delay", "0"] + list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def make_args(out, profile, extra=()):
    return r3b.build_parser().parse_args(
        ["--out-dir", out, "--profile", profile, "--mock-transport", "--retry-delay", "0"] + list(extra))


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


def main():
    root = tempfile.mkdtemp(prefix="el0_chain3b_test_")
    try:
        for fn in (scenario_r1, scenario_r2, scenario_r3, scenario_r4, scenario_r5,
                   scenario_w2, scenario_retry_repair, scenario_isolation_cleanup,
                   scenario_qemu_retry, scenario_tiers):
            print("\n== %s ==" % fn.__name__)
            fn(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("\n合计 %d 项：通过 %d，跳过 %d，没通过 %d" % (passed + len(skipped), passed, len(skipped), failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
