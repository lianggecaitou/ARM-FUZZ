"""tests/test_replay_selfproof.py —— 差异回放工具的 1-bit 篡改自证（任务五第 3 点）。

    python3 -I tests/test_replay_selfproof.py                                   # 离线：只有本机 QEMU 参与回放
    python3 -I tests/test_replay_selfproof.py --machines zgc-9079,firefly-9057    # 再加上真机（要先有 ssh-agent 提供密钥）

做法：把冻结的 cross/b01 复制到临时目录（原目录只读、不动），在副本里篡改 qemu-aarch64 的结果——
  · 寄存器 1 条：挑一条各机一致、正常结束、有通用寄存器被改写的用例，把 QEMU 结果里这个寄存器翻转 1 位；
  · 沙箱内存 1 字节：挑另一条各机一致、正常结束、写了内存的用例，把 QEMU 内存记录里 1 个被改写过的字节翻转 1 位，
    并按“执行器真的写出了这个字节”重算结果里的沙箱哈希（哈希是 FNV-1a 64，与 common/testcase.py 的 replay_image 对得上）；
然后核对：
  T1 篡改之前：未解释分歧 0 条；
  T2 篡改之后：gen/diff_results.py --json-out 恰好多出这 2 条未解释分歧，case_id、少数派（只有 QEMU）、不同的字段
     （寄存器那条只有 x<k>，内存那条只有 out_mem_hash）、风险标签都对；
  T3 gen/replay_diffs.py 回放 5 遍：每台机器 5/5 逐字节相同（DETERMINISTIC）；QEMU 的回放结果与被篡改的原始结果不同，
     其余机器与原始结果相同；回放报告里打印出精确差异——寄存器那条两个值只差 1 位，内存那条恰好 1 个字节、只差 1 位；
  T4 命令行方式跑一遍（--diff 取用例、--json-out 写文件），退出码与结论相同；
  T5 临时文件全部清理，/tmp 下不留前缀 el0_selfproof_ 的目录。

有检查没通过时退出码为 1。
"""
import argparse
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(EL0, "cross", "b01")
QEMU = "qemu-aarch64"


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rp = load_mod("replay_diffs", os.path.join(EL0, "gen", "replay_diffs.py"))
tc = rp.tc
RS = tc.TESTRESULT_SIZE
HASH_OFF = struct.calcsize("<" + "".join(f for n, f in tc.TESTRESULT_FIELDS[:[n for n, _ in tc.TESTRESULT_FIELDS].index("out_mem_hash")]))
X_OFF = struct.calcsize("<" + "".join(f for n, f in tc.TESTRESULT_FIELDS[:[n for n, _ in tc.TESTRESULT_FIELDS].index("out_x")]))


ap = argparse.ArgumentParser(description="差异回放工具的 1-bit 篡改自证", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
ap.add_argument("--machines", default=None, help="除本机 QEMU 外再让这些真机参与回放（逗号分隔；需要 ssh-agent）")
args = ap.parse_args()
extra = [x for x in (args.machines or "").split(",") if x]

passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


W = tempfile.mkdtemp(prefix="el0_selfproof_")
B = os.path.join(W, "b01")
# 有真机参与时回放目录要在 el0_mvp/ 里面（目标机上按同样的相对路径存放）：放一个临时的 cross_campaigns/_selfproof_*，跑完删
R = tempfile.mkdtemp(prefix="_selfproof_", dir=os.path.join(EL0, "cross_campaigns")) if extra else None
try:
    shutil.copytree(SRC, B)
    mids = sorted(n[:-4] for n in os.listdir(os.path.join(B, "results")) if n.endswith(".bin") and not n.endswith("_mem.bin"))
    cases = list(tc.iter_testcases(os.path.join(B, "cases.bin")))
    raw = {m: bytearray(tc.load_result_file(os.path.join(B, "results", m + ".bin"))[1]) for m in mids}
    header_q = bytearray(open(os.path.join(B, "results", QEMU + ".bin"), "rb").read()[:tc.RESULTHEADER_SIZE])
    mem_raw = open(os.path.join(B, "results", QEMU + "_mem.bin"), "rb").read()
    mems = tc.memdiffs_by_case(os.path.join(B, "results", QEMU + "_mem.bin"))

    def run_diff(out_json):
        p = subprocess.run([sys.executable, "-I", "-B", os.path.join(EL0, "gen", "diff_results.py"), "--cases", B, "--out", "-",
                            "--json-out", out_json], capture_output=True, text=True)
        with open(out_json, "r", encoding="utf-8") as f:
            return p.returncode, json.load(f, object_pairs_hook=OrderedDict), p.stdout + p.stderr

    j0 = os.path.join(W, "diff0.json")
    rc0, d0, _ = run_diff(j0)
    check("T1 篡改之前：b01 副本的未解释分歧 0 条（已解释 %d 条），退出码 0" % d0["explained"], d0["unexplained"] == 0 and rc0 == 0,
          (d0["unexplained"], rc0))

    # ---- 挑用例并篡改
    def all_agree_ok(i):
        recs = [bytes(raw[m][i * RS:(i + 1) * RS]) for m in mids]
        r = tc.unpack_result(recs[0])
        return len(set(recs)) == 1 and r["signo"] == 5 and r["pc_offset"] == 4

    reg_case = reg = None
    for i, c in enumerate(cases):
        if not all_agree_ok(i):
            continue
        r = tc.unpack_result(bytes(raw[QEMU][i * RS:(i + 1) * RS]))
        ch = [k for k in range(31) if r["out_x"][k] != c["init_x"][k]]
        if ch:
            reg_case, reg = i, ch[0]
            break
    mem_case = None
    for i, c in enumerate(cases):
        if i == reg_case or not all_agree_ok(i) or not mems[i]["chunks"]:
            continue
        if tc.unpack_result(bytes(raw[QEMU][i * RS:(i + 1) * RS]))["mem_changed_bytes"] > 0:
            mem_case = i
            break
    check("T0 挑得出篡改用的两条用例：寄存器用 case %d（x%d 被改写），内存用 case %d（写了内存）" % (reg_case, reg, mem_case),
          reg_case is not None and mem_case is not None)
    before = tc.unpack_result(bytes(raw[QEMU][reg_case * RS:(reg_case + 1) * RS]))["out_x"][reg]
    struct.pack_into("<Q", raw[QEMU], reg_case * RS + X_OFF + 8 * reg, before ^ 1)         # 寄存器翻转 1 位
    # 内存：在 QEMU 的内存记录里找到这条用例第一个被改写过的字节，原地翻转 1 位
    image = tc.sandbox_image(cases[mem_case]["mem_seed"])
    pos, hit = 0, None
    while pos < len(mem_raw) and hit is None:
        cid, n_chunks, payload, flags = struct.unpack_from("<IIII", mem_raw, pos)
        pos += tc.MEMDIFF_HEAD_SIZE
        for _ in range(n_chunks):
            off, length = struct.unpack_from("<II", mem_raw, pos)
            pos += tc.MEMCHUNK_SIZE
            if cid == mem_case:
                for b in range(length):
                    if mem_raw[pos + b] != image[off + b]:
                        hit = (pos + b, off + b)
                        break
            pos += length
    orig_byte = mem_raw[hit[0]]
    mem_raw = bytearray(mem_raw)
    mem_raw[hit[0]] = orig_byte ^ 1
    with open(os.path.join(B, "results", QEMU + "_mem.bin"), "wb") as f:
        f.write(mem_raw)
    new_mems = tc.memdiffs_by_case(os.path.join(B, "results", QEMU + "_mem.bin"))
    new_hash = tc.fnv1a64(bytes(tc.replay_image(cases[mem_case]["mem_seed"], new_mems[mem_case]["chunks"])))
    struct.pack_into("<Q", raw[QEMU], mem_case * RS + HASH_OFF, new_hash)                  # 按“真的写出了这个字节”重算哈希
    with open(os.path.join(B, "results", QEMU + ".bin"), "wb") as f:                        # 文件头原样保留，只换记录部分
        f.write(bytes(header_q) + raw[QEMU])
    old_hash = tc.unpack_result(bytes(bytearray(tc.load_result_file(os.path.join(SRC, "results", QEMU + ".bin"))[1])
                                           [mem_case * RS:(mem_case + 1) * RS]))["out_mem_hash"]
    check("T0b 篡改前后恰好各差 1 位：x%d 的值 0x%X → 0x%X；沙箱偏移 %#x 的字节 0x%02X → 0x%02X；哈希 0x%016X → 0x%016X"
          % (reg, before, before ^ 1, hit[1], orig_byte, orig_byte ^ 1, old_hash, new_hash),
          struct.unpack_from("<Q", raw[QEMU], reg_case * RS + X_OFF + 8 * reg)[0] == before ^ 1
          and mem_raw[hit[0]] == orig_byte ^ 1 and new_hash != old_hash
          and sum(a != b for (o1, d1), (o2, d2) in zip(mems[mem_case]["chunks"], new_mems[mem_case]["chunks"]) for a, b in zip(d1, d2)) == 1
          and [(o, len(d)) for o, d in mems[mem_case]["chunks"]] == [(o, len(d)) for o, d in new_mems[mem_case]["chunks"]])

    # ---- 篡改之后对拍
    j1 = os.path.join(W, "diff1.json")
    rc1, d1, out1 = run_diff(j1)
    un = [x for x in d1["divergences"] if x["status"] == "unexplained"]
    by = {x["case"]: x for x in un}
    check("T2a 篡改之后：未解释分歧恰好 2 条（case %d、%d），退出码 1；已解释的仍是 %d 条；内存记录与结果文件对不上的 0 处"
          % (reg_case, mem_case, d1["explained"]),
          rc1 == 1 and d1["unexplained"] == 2 and set(by) == {reg_case, mem_case} and d1["explained"] == d0["explained"]
          and d1["mem_bad"] == 0 and d1["anomalies"] == 0, (rc1, d1["unexplained"], sorted(by), d1["mem_bad"]))
    check("T2b 两条都是 QEMU 一台少数派、其余机器多数派；不同的字段分别是 x%d 与 mem；带模板、编码、风险标签"
          % reg,
          all(x["majority"] == [m for m in mids if m != QEMU] and [g for g in x["groups"] if g != x["majority"]] == [[QEMU]]
              for x in un) and by[reg_case]["fields"] == ["x%d" % reg] and by[mem_case]["fields"] == ["mem"]
          and all(x["uid"] and x["encoding"] and set(x["risk"]) == set(rp.dr.RISK_KEYS) for x in un),
          [(x["case"], x["fields"], x["majority"], x["groups"]) for x in un])

    # ---- 回放
    machines = [QEMU] + extra
    out_dir = os.path.join(R, "replay") if R else os.path.join(W, "replay")
    summ = rp.replay(B, [reg_case, mem_case], machines, out_dir, reps=5, mem="sparse",
                     targets=rp.rb.load_targets(os.path.join(EL0, "machines", "ssh_targets.txt")))
    res = {x["case"]: x for x in summ["cases"]}
    check("T3a 回放跑成：%d 台机器（%s）各 5 遍，状态都是 ok" % (len(machines), "、".join(machines)),
          all(r["status"] == "ok" for r in summ["machines"].values()), summ["machines"])
    check("T3b 每台机器 5/5 逐字节相同（没有 FLAKY）；回放时各机一致（分歧没有再现）→ 两条都是 NOT_REPRODUCED",
          summ["verdicts"] == {"NOT_REPRODUCED": 2} and all(not x["flaky"] for x in res.values()), summ["verdicts"])
    # b01 里原本就有结果的真机（冻结桶的六个成员）回放出来要与原始结果逐字节相同；不在 b01 里的机器没有原始结果可比，记“-”
    have = set(mids) - {QEMU}
    with_orig = [(c, m, v["same_as_original"]) for c, x in res.items() for m, v in x["per_machine"].items() if m in have]
    no_orig = sorted({m for x in res.values() for m in x["per_machine"] if m not in mids})
    check("T3c 与原始（被篡改的）结果不同的只有 QEMU；b01 里本来有结果的 %d 台真机回放出来与原始结果逐字节相同；没有原始结果的记“-”（%s）"
          % (len(have), "、".join(no_orig) or "无"),
          all(x["orig_mismatch"] == [QEMU] for x in res.values())
          and all(okv is True for _, _, okv in with_orig) and len(with_orig) == (len(have) if extra else 0) * len(res)
          and all(v["same_as_original"] is None for x in res.values() for m, v in x["per_machine"].items() if m in no_orig),
          [(c, x["orig_mismatch"], {m: v["same_as_original"] for m, v in x["per_machine"].items()}) for c, x in res.items()])
    text = open(os.path.join(out_dir, "replay_report.md"), encoding="utf-8").read()
    rows = [l for l in text.splitlines() if l.startswith("| x%d（" % reg)]
    vals = [v.strip() for v in rows[0].strip("|").split("|")[1:3]] if rows else []
    check("T3d 回放报告打印出寄存器那条的精确差异：x%d 原始 0x… 与回放 0x… 恰好差 1 位" % reg,
          len(rows) == 1 and int(vals[0], 16) ^ int(vals[1], 16) == 1 and int(vals[0], 16) == before ^ 1
          and int(vals[1], 16) == before, rows)
    mrows = [l for l in text.splitlines() if l.startswith("| 沙箱 + ") and l.count("|") == 4]
    cells = [c.strip() for c in mrows[-1].strip("|").split("|")] if mrows else []
    hrows = [l for l in text.splitlines() if l.startswith("| out_mem_hash |")]
    check("T3e 回放报告打印出内存那条的精确差异：沙箱 + %#x 一个字节，原始 %s 与回放 %s 恰好差 1 位；字段表里有 out_mem_hash"
          % (hit[1], orig_byte ^ 1, orig_byte),
          len(mrows) == 1 and len(cells) == 3 and cells[0] == "沙箱 + %#x" % hit[1]
          and int(cells[1], 16) ^ int(cells[2], 16) == 1 and int(cells[1], 16) == orig_byte ^ 1
          and int(cells[2], 16) == orig_byte
          and len(hrows) == 1 and "1 处" in text, (mrows, hrows))
    check("T3f 回放报告带着环境与标签两条用例的反汇编、模板、风险标签",
          all(("## case %d：" % c) in text and res[c]["uid"] in text and "风险标签" in text for c in (reg_case, mem_case)))

    # ---- 命令行方式
    p = subprocess.run([sys.executable, "-I", "-B", os.path.join(EL0, "gen", "replay_diffs.py"), "--cases", B, "--diff", j1,
                        "--machines", ",".join(machines), "--reps", "5", "--out", os.path.join(R or W, "replay_cli")],
                       capture_output=True, text=True)
    with open(os.path.join(R or W, "replay_cli", "replay.json"), encoding="utf-8") as f:
        s2 = json.load(f, object_pairs_hook=OrderedDict)
    check("T4 命令行方式（--diff 取未解释的分歧）回放的是同样两条，结论相同，退出码 0：%s"
          % (p.stdout.strip().splitlines()[-1] if p.stdout.strip() else p.stderr[-200:]),
          p.returncode == 0 and [x["case"] for x in s2["cases"]] == sorted([reg_case, mem_case])
          and all(x["orig_mismatch"] == [QEMU] for x in s2["cases"]), (p.returncode, [x["case"] for x in s2["cases"]]))
finally:
    shutil.rmtree(W, ignore_errors=True)
    if R:
        shutil.rmtree(R, ignore_errors=True)
left = [d for d in os.listdir("/tmp") if d.startswith("el0_selfproof_")]
left += [os.path.join("cross_campaigns", d) for d in os.listdir(os.path.join(EL0, "cross_campaigns")) if d.startswith("_selfproof_")]
check("T5 临时文件已清理（/tmp 下没有 el0_selfproof_ 前缀的目录，cross_campaigns/ 下没有 _selfproof_ 目录）", not left and not os.path.exists(W), left)

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
