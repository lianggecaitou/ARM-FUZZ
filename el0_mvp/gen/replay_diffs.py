"""replay_diffs.py —— 差异按需回放与重复复核（任务五）。

    python3 -I gen/replay_diffs.py --cases <用例目录> --diff <diff.json>                  # 回放 diff.json 里全部未解释的分歧
    python3 -I gen/replay_diffs.py --cases <用例目录> --case-ids 17,42 --machines zgc-9079,qemu-aarch64
    python3 -I gen/replay_diffs.py --cases <用例目录> --diff <diff.json> --include-explained --include-non-ok
    python3 -I gen/replay_diffs.py --cases <用例目录> --diff <diff.json> --reps 5 --mem sparse --out <目录>

做什么：把对拍里出现分歧的用例（或指定的用例编号）从 cases.bin 里抽出来做成一份迷你用例集，在参与对拍的每台机器上各独立地
重新执行 --reps 次（默认 5 次、每次一个新进程；执行器没有 --reps 参数，这里是跑 5 遍），本地 qemu-aarch64@max 也一样跑；
然后逐条核对：

  · 每台机器 5 次的结果是不是逐字节相同——相同标 DETERMINISTIC（这台机器上稳定），不同标 FLAKY；
  · 各机器之间的分组是不是每次都一样、是不是都分成两组以上——每次都一样且仍有分歧，这条分歧就是确定性的（DETERMINISTIC）；
    回放时各机一致的记 NOT_REPRODUCED；
  · 回放结果与原始对拍时的结果是不是逐字节相同（原始结果还在 <用例目录>/results/ 下时才比）——不同的逐项列出：寄存器、
    结束方式等字段，以及沙箱内存逐字节不同的地方（--mem sparse 的内存记录）；
  · 报告里每条都带反汇编、编码、模板、风险标签、环境元数据（env_profile、fpcr、mem_base、target_ea、slot_type、seed）。

回放一律用 --mem sparse（可以改），这样有内存记录，能逐字节比。真机走与 gen/run_buckets.py 相同的通道：连接表
machines/ssh_targets.txt、tar 经 ssh 推送与取回、pin_cpu 绑核、结果先写 .part/ 再挪到 results/、取回后核对文件头
（机器代号、用例条数、用例集哈希）。目标机上的回放文件取回核对完就删（--keep-remote 可以留着）。

产物都放在 --out 目录（默认 <用例目录>/replay/）：
    mini_cases.bin、mini_cases_meta.jsonl（原 case_id 记在 orig_case_id 里，case_id 重新从 0 编号）
    results/<机器>.r<次>.bin、results/<机器>.r<次>_mem.bin、results/<机器>.log
    replay_report.md、replay.json

gen/run_s2_stages.py 不经命令行，直接调 replay()；run_remote() / run_local_qemu() / load_results() 也是给它用的。

退出码：所有参与的机器都跑完了是 0，有机器没跑成是 1；回放结论本身不影响退出码。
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
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))
QEMU_ID = "qemu-aarch64"


def load_mod(name, filename):
    """按路径载入同目录的脚本（用 -I 运行时脚本目录不在 sys.path 里）。"""
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dr = load_mod("diff_results", "diff_results.py")
ir = load_mod("inspect_results", "inspect_results.py")
sc = load_mod("show_case", "show_case.py")
rb = load_mod("run_buckets", "run_buckets.py")
mt = load_mod("meta_tables", "meta_tables.py")
tc = ir.load_testcase()

# 目标机上的执行脚本，经 ssh 的标准输入送过去（sh -s）。与 gen/run_buckets.py 的约定相同（先 cd 到目标机上的 el0_mvp 目录，
# 用例在 <相对路径>/cases.bin，结果先写 results/.part/ 再挪到 results/），只是把执行器跑 reps 遍：每遍一个新进程、
# 一个结果文件，并记下执行器总的纳秒耗时。
RUN_SCRIPT = """\
cd {dir} || exit 90
test -x runner/runner_el0 || {{ echo "没有编译好的 runner/runner_el0（README 第 5 节的一键流程会编译）"; exit 91; }}
mkdir -p {part} || exit 92
LOG={rr}/{m}.log
if [ -n "{pin}" ]; then
    echo "pin_cpu: {pin}（连接表里配置的；执行时用 taskset -c {pin}）" > "$LOG"
    RUN() {{ taskset -c {pin} "$@"; }}
else
    echo "pin_cpu: 没有配置（这台机器不绑核）" > "$LOG"
    RUN() {{ "$@"; }}
fi
RUN sh -c 'echo "affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 $(sed -n "s/^Cpus_allowed_list:[[:space:]]*//p" /proc/self/status)"' >> "$LOG" 2>&1
T0=$(date +%s%N)
for k in {reps_list}; do
    RUN ./runner/runner_el0 --in {rel}/cases.bin --out {part}/{m}.r$k.bin --machine {m} --mem {mem} >> "$LOG" 2>&1 \\
        || {{ rc=$?; echo "执行器退出码 $rc"; tail -5 "$LOG"; exit "$rc"; }}
done
T1=$(date +%s%N)
echo "elapsed_ns: $((T1 - T0))" >> "$LOG"
mv {part}/*.bin {rr}/ && rmdir {part} || exit 93
"""


def part_dir(bdir, mid):
    """这台机器的结果先落在这里（核对之前），每台机器一个子目录。"""
    return os.path.join(bdir, "results", ".part", mid)


def close_part(part):
    """删掉这台机器的 .part 子目录；上一层的 .part 空了也一起删。"""
    os.rmdir(part)
    try:
        os.rmdir(os.path.dirname(part))
    except OSError:
        pass                                   # 别的机器还在用


def result_names(mid, reps, mem):
    """一台机器 reps 次运行的产物文件名。"""
    names = ["%s.r%d.bin" % (mid, k) for k in range(1, reps + 1)]
    if mem != "none":
        names += [tc.mem_path(n) for n in names]
    return names + ["%s.log" % mid]


def clean_lines(log_path):
    """执行器 .log 里要留到报告里的行（去掉逐条进度与结果文件说明）。"""
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith(("已执行", "结果文件", "内存记录"))]


def run_remote(mid, t, bdir, rel, remote_dir, reps, mem, cases_name="mini_cases.bin", extra_files=(), cleanup=True, flat=False,
               levels=1):
    """在一台真机上把 bdir/cases_name（推到目标机上叫 cases.bin）跑 reps 遍并把结果取回 bdir/results/。
    extra_files 是随用例一起推过去的文件（元数据等），推过去时名字里的 mini_ 前缀去掉。
    flat 为真时只跑 1 遍，取回的结果文件叫 results/<机器>.bin（gen/diff_results.py 的默认找法），否则是 results/<机器>.r<次>.bin。
    cleanup 为假时目标机上的文件先留着，事后用 cleanup_remote() 删。返回这台机器的运行情况。"""
    info = OrderedDict([("machine", mid), ("kind", "machine"), ("status", "failed"), ("problems", []), ("seconds", None), ("log", [])])
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-p", t["port"]]
    # 目标机上每台机器一个子目录（<el0_mvp>/<相对路径>/<机器代号>/）：同一块板上的两个档案（如 cortex-a720 与 cortex-a520）
    # 文件系统是共享的，共用一个目录的话，先跑完的一方清理时会删掉另一方还要用的 cases.bin，.part 里的结果也会被互相搬走
    rel = "%s/%s" % (rel, mid)
    rdir = "%s/%s" % (remote_dir, rel)
    names = result_names(mid, reps, mem)
    rc, tail = rb.pipe(["tar", "-czf", "-", "--transform=s/mini_cases/cases/", "-C", bdir, cases_name] + list(extra_files),
                       ssh + [t["userhost"], "mkdir -p '%s/results/.part' && tar -xzf - -C '%s'" % (rdir, rdir)])
    if rc:
        info["problems"].append("同步用例失败：" + tail)
        return info
    P = {"dir": remote_dir, "rel": rel, "rr": "%s/results" % rel, "part": "%s/results/.part" % rel, "m": mid,
         "pin": t["pin_cpu"] or "", "reps_list": " ".join(str(k) for k in range(1, reps + 1)), "mem": mem}
    t0 = time.time()
    rc, tail = rb.run(ssh + [t["userhost"], "sh -s"], stdin_text=RUN_SCRIPT.format(**P))
    if rc:
        info["problems"].append(("连不上" if rc == 255 else "目标机执行失败") + "：" + tail)
        return info
    # 取回全部产物；取回成功才清理目标机上的回放文件（只删这次推送与生成的文件，目录空了才删目录）。
    # 落盘目录按机器分开（results/.part/<机器>/）：几台机器和本机 QEMU 是同时跑的，不能共用一个 .part
    part = part_dir(bdir, mid)
    if os.path.isdir(part):
        for stale in os.listdir(part):
            os.remove(os.path.join(part, stale))
    os.makedirs(part, exist_ok=True)
    pushed = ["cases.bin"] + [n.replace("mini_", "", 1) for n in extra_files]
    parts = rdir.strip("/").split("/")
    # 清理接着取回做。这条命令开头已经 cd 进了 <rdir>/results，所以要按相对家目录的全路径再 cd 回去（$HOME 要用双引号才会展开）。
    # 删文件的成败记在 rc 里、作为这条命令的退出码返回；往上几层目录空了才顺手删掉，删不掉不算错
    clean = ""
    if cleanup:
        base = rdir if os.path.isabs(rdir) else "$HOME/" + rdir
        clean = ' && cd "%s" && rm -f %s %s && rmdir results; rc=$?; cd "%s" 2>/dev/null' % (
            base, " ".join(pushed), " ".join("results/%s" % n for n in names), os.path.dirname(base))
        parts = rdir.strip("/").split("/")
        for _ in range(max(1, levels)):
            clean += " && rmdir '%s' 2>/dev/null; cd .. 2>/dev/null" % parts.pop()
        clean += "; exit $rc"
    rc, tail = rb.pipe(ssh + [t["userhost"], "cd '%s/results' && tar -czf - %s%s" % (rdir, " ".join(names), clean)],
                       ["tar", "-xzf", "-", "-C", part])
    pl = [os.path.join(part, n) for n in names]
    if not all(os.path.exists(p) for p in pl):
        info["problems"].append("取回结果失败：" + tail)
        return info
    if rc:                                                      # 结果取回来了，但命令的退出码不是 0：只能是后面清理目标机那一步没删掉文件
        info["cleanup_failed"] = tail
    os.makedirs(os.path.join(bdir, "results"), exist_ok=True)
    for n in pl:
        os.replace(n, os.path.join(bdir, "results", os.path.basename(n)))
    close_part(part)
    if flat:                                                     # <机器>.r1.bin → <机器>.bin（目标机上仍叫 .r1.bin）
        os.replace(os.path.join(bdir, "results", "%s.r1.bin" % mid), os.path.join(bdir, "results", "%s.bin" % mid))
        if mem != "none":
            os.replace(tc.mem_path(os.path.join(bdir, "results", "%s.r1.bin" % mid)),
                       tc.mem_path(os.path.join(bdir, "results", "%s.bin" % mid)))
    info["wall_seconds"] = round(time.time() - t0, 3)
    info["log"] = clean_lines(os.path.join(bdir, "results", mid + ".log"))
    m = re.search(r"elapsed_ns: (\d+)", "\n".join(info["log"]))
    if m:
        info["seconds"] = int(m.group(1)) / 1e9
    info["status"] = "ok"
    return info


def cleanup_remote(mid, t, rdir, names, pushed, levels=1):
    """删掉目标机 rdir 下的回放 / 批次文件：推上去的 pushed 与 results/ 里的 names；然后自下而上试删 levels 层目录
    （目录空了才删得了，别的批次还在用的目录不会被删，删不掉也不算错）。返回 (退出码, 输出末尾)，退出码非 0 表示文件没删掉。"""
    ssh = ["ssh", "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-p", t["port"], t["userhost"]]
    parts = rdir.strip("/").split("/")
    script = 'cd "%s" && rm -f %s %s && rmdir results; rc=$?; cd .. 2>/dev/null' % (
        rdir if os.path.isabs(rdir) else "$HOME/" + rdir, " ".join(pushed), " ".join("results/%s" % n for n in names))
    for _ in range(max(1, levels)):
        script += " && rmdir '%s' 2>/dev/null; cd .. 2>/dev/null" % parts.pop()
    return rb.run(ssh + [script + "; exit $rc"])


def run_local_qemu(bdir, reps, mem, cpu="max", cases_name="mini_cases.bin", out_prefix="", flat=False):
    """在本机的 qemu-aarch64 里把 bdir/cases_name 跑 reps 遍（与 cross/qemu/run_qemu.sh 相同的调用与 .log 头三行）。
    结果写到 bdir/results/qemu-aarch64.r<次>.bin（out_prefix 非空时是 qemu-aarch64<out_prefix>.r<次>.bin）。"""
    mid = QEMU_ID + out_prefix
    info = OrderedDict([("machine", mid), ("kind", "emulator"), ("cpu", cpu), ("status", "failed"), ("problems", []), ("seconds", None), ("log", [])])
    qemu, runner = "qemu-aarch64-static", os.path.join(EL0_MVP_DIR, "cross", "qemu", "runner_el0.static")
    if not shutil.which(qemu):
        info["problems"].append("本机没有 %s" % qemu)
        return info
    if not os.access(runner, os.X_OK):
        info["problems"].append("没有可执行的 %s" % os.path.relpath(runner, EL0_MVP_DIR))
        return info
    rr, part = os.path.join(bdir, "results"), part_dir(bdir, mid)
    os.makedirs(part, exist_ok=True)
    rel = lambda p: os.path.relpath(os.path.abspath(p), EL0_MVP_DIR)
    cases = os.path.join(bdir, cases_name)
    try:
        ver = subprocess.run([qemu, "--version"], capture_output=True, text=True).stdout.splitlines()[0].strip()
    except (OSError, IndexError):
        ver = "版本未知"
    with open(os.path.join(rr, mid + ".log"), "w", encoding="utf-8") as log:
        log.write("cpu: %s\nqemu: %s\ncmdline: %s -cpu %s %s --in %s --out %s/results/.part/%s/%s.r1.bin --machine %s --mem %s\n"
                  % (cpu, ver, qemu, cpu, rel(runner), rel(cases), rel(bdir), mid, mid, QEMU_ID, mem))
        log.flush()
        t0 = time.time()
        for k in range(1, reps + 1):
            p = subprocess.run([qemu, "-cpu", cpu, runner, "--in", cases, "--out", os.path.join(part, "%s.r%d.bin" % (mid, k)),
                                "--machine", QEMU_ID, "--mem", mem], stdout=log, stderr=subprocess.STDOUT)
            if p.returncode:
                info["problems"].append("第 %d 遍退出码 %d" % (k, p.returncode))
                return info
        info["seconds"] = round(time.time() - t0, 3)
    for name in os.listdir(part):
        os.replace(os.path.join(part, name), os.path.join(rr, name))
    close_part(part)
    if flat:                                                     # <机器>.r1.bin → <机器>.bin
        os.replace(os.path.join(rr, "%s.r1.bin" % mid), os.path.join(rr, "%s.bin" % mid))
        if mem != "none" and os.path.exists(os.path.join(rr, tc.mem_path("%s.r1.bin" % mid))):
            os.replace(os.path.join(rr, tc.mem_path("%s.r1.bin" % mid)), os.path.join(rr, tc.mem_path("%s.bin" % mid)))
    info["log"] = clean_lines(os.path.join(rr, mid + ".log"))
    info["status"] = "ok"
    return info


def load_results(bdir, mid, reps, n, cases_fnv):
    """读一台机器 reps 遍的结果：核对文件头（机器代号、条数、用例集哈希）与每条记录的 magic、case_id。
    返回 [每一遍的记录字节列表]（第 k 遍的第 i 条是 out[k][i]）；有问题抛 ValueError。"""
    out = []
    for k in range(1, reps + 1):
        path = os.path.join(bdir, "results", "%s.r%d.bin" % (mid, k))
        header, data = tc.load_result_file(path)
        if header is None:
            raise ValueError("%s 没有文件头" % os.path.basename(path))
        if header["machine_id"] != QEMU_ID and header["machine_id"] != mid:
            raise ValueError("%s 文件头里的机器代号是 %s" % (os.path.basename(path), header["machine_id"]))
        if header["cases_fnv1a64"] != cases_fnv or header["case_count"] != n or len(data) != n * tc.TESTRESULT_SIZE:
            raise ValueError("%s 的文件头与迷你用例集对不上（%d 条，哈希 0x%016X）" % (os.path.basename(path), header["case_count"],
                                                                                       header["cases_fnv1a64"]))
        for i in range(n):
            rec = data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE]
            if rec[:4] != tc.TESTRESULT_MAGIC or struct.unpack_from("<I", rec, 8)[0] != i:
                raise ValueError("%s 第 %d 条记录的 magic 或 case_id 不对" % (os.path.basename(path), i))
        out.append([data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE] for i in range(n)])
    return out


def load_mems(bdir, mid, n):
    """一台机器第 1 遍的内存记录（results/<mid>.r1_mem.bin），按 case_id 索引；没有这个文件就是空表。"""
    path = os.path.join(bdir, "results", "%s.r1_mem.bin" % mid)
    if not os.path.exists(path):
        return {}
    mm = tc.memdiffs_by_case(path)
    if len(mm) != n or any(i not in mm for i in range(n)):
        raise ValueError("%s 有 %d 条记录，与结果文件的 %d 条对不上" % (os.path.basename(path), len(mm), n))
    return mm


CASE_ID_OFF = struct.calcsize("<" + "".join(f for n, f in tc.TESTCASE_FIELDS[:[n for n, _ in tc.TESTCASE_FIELDS].index("case_id")]))


def annotate_disassembly(rows):
    """双表元数据不带反汇编：回放阶段按 words 现场反汇编并补出 steps / asm。
    旧单文件元数据已有 steps / asm，保持原样。"""
    need = [m for m in rows if m.get("kind") == "chain" and not m.get("steps")]
    if not need:
        return rows
    exe = shutil.which("llvm-mc")
    if not exe:
        return rows
    words = sorted({int(w, 16) for m in need for w in (m.get("words") or [])})
    if not words:
        return rows
    bsp = load_mod("build_skeleton_pool", "build_skeleton_pool.py")
    mc = bsp.Mc(exe)
    texts = dict(zip(words, mc.disassemble(words)))
    for m in need:
        asms, steps = [], []
        anchors = set(m.get("anchor_indices") or [])
        uids = m.get("uids") or []
        for k, w in enumerate(int(x, 16) for x in (m.get("words") or [])):
            a = texts.get(w) or "<llvm-mc 解码不出>"
            asms.append(a)
            steps.append(OrderedDict([("index", k), ("uid", uids[k] if k < len(uids) else None),
                                      ("asm", a), ("anchor", k in anchors)]))
        m["steps"] = steps
        m["asm"] = " ; ".join(asms)
        m["mnemonic"] = "chain"
    return rows


def extract(cases_dir, case_ids, out_dir):
    """把指定编号的用例从 cases_dir 抽出来，重新从 0 编号，写成迷你用例集 mini_cases.bin 与 mini_cases_meta.jsonl。
    返回迷你集的元数据行（case_id 是新编号，orig_case_id 是原来的编号）。"""
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(cases_dir, "cases.bin"), "rb") as f:
        data = f.read()
    metas = mt.load_case_metas(cases_dir)
    if len(data) != len(metas) * tc.TESTCASE_SIZE:
        raise ValueError("%s 的 cases.bin 与 cases_meta.jsonl 条数不一致" % cases_dir)
    ids = sorted(set(case_ids))
    blobs, rows = [], []
    for new_id, orig in enumerate(ids):
        if not 0 <= orig < len(metas):
            raise ValueError("没有编号为 %d 的用例（共 %d 条）" % (orig, len(metas)))
        buf = bytearray(data[orig * tc.TESTCASE_SIZE:(orig + 1) * tc.TESTCASE_SIZE])
        if buf[:4] != tc.TESTCASE_MAGIC or struct.unpack_from("<I", buf, CASE_ID_OFF)[0] != orig:
            raise ValueError("cases.bin 第 %d 条记录的 magic 或 case_id 不对" % orig)
        struct.pack_into("<I", buf, CASE_ID_OFF, new_id)               # 只改编号，其余 884 字节原样保留
        blobs.append(bytes(buf))
        m = OrderedDict(metas[orig])
        m["case_id"], m["orig_case_id"] = new_id, orig
        rows.append(m)
    annotate_disassembly(rows)
    with open(os.path.join(out_dir, "mini_cases.bin"), "wb") as f:
        f.write(b"".join(blobs))
    with open(os.path.join(out_dir, "mini_cases_meta.jsonl"), "w", encoding="utf-8") as f:
        for m in rows:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    seqs = mt.load_seq_metas(cases_dir)
    if seqs:
        want = {m["seq_id"] for m in rows}
        with open(os.path.join(out_dir, "mini_seqs_meta.jsonl"), "w", encoding="utf-8") as f:
            for s in seqs:
                if s.get("seq_id") in want:
                    x = OrderedDict(s)
                    x["orig_seq_id"] = s.get("seq_id")
                    f.write(json.dumps(x, ensure_ascii=False) + "\n")
    return rows


def same_record(a, b):
    """两条结果记录是不是逐字节相同——不算记录里的 case_id（迷你用例集是重新编号的，跨批次比较时编号也不同）。"""
    return a[:8] == b[:8] and a[12:] == b[12:]


def sig(rec):
    """一条结果记录的短签名（SHA-256 前 8 位）；不算记录里的 case_id，跨批次、跨迷你用例集都能直接比。"""
    return hashlib.sha256(rec[:8] + b"\0\0\0\0" + rec[12:]).hexdigest()[:8]


def select_cases(diff_path, case_ids, include_explained, include_non_ok):
    """要回放的用例编号。--case-ids 优先；否则取 diff.json 里未解释的分歧（可加上已解释的与非正常结束的）。"""
    if case_ids:
        return sorted({int(x) for x in case_ids.split(",") if x.strip()})
    if not diff_path:
        raise ValueError("要用 --diff 给出 diff.json，或者用 --case-ids 指定用例编号")
    with open(diff_path, "r", encoding="utf-8") as f:
        d = json.load(f, object_pairs_hook=OrderedDict)
    ids = [x["case"] for x in d["divergences"] if x["status"] == "unexplained"]
    if include_explained:
        ids += [x["case"] for x in d["divergences"] if x["status"] == "explained"]
    if include_non_ok:
        ids += [x["case"] for x in d["non_ok"]]
    return sorted(set(ids))


def replay(cases_dir, case_ids, machines, out_dir, reps=5, mem="sparse", targets=None, remote_dir="el0_mvp", cpu="max",
           cleanup=True, parallel=None):
    """回放的全程：抽用例 → 各机器独立跑 reps 遍 → 逐条核对 → 写 replay_report.md 与 replay.json。返回汇总字典。
    cases_dir 里要有 cases.bin、cases_meta.jsonl，以及（要比对原始结果时的）results/。machines 是参与机器的代号列表，
    其中的 qemu-aarch64 在本机跑，其余按连接表 targets 走 ssh。"""
    t_all = time.time()
    targets = targets if targets is not None else rb.load_targets(os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"))
    case_ids = sorted(set(case_ids))
    if not case_ids:
        raise ValueError("没有要回放的用例")
    rdir_results = os.path.join(out_dir, "results")
    if os.path.isdir(rdir_results):                                # 只清自己上一次的回放产物
        shutil.rmtree(rdir_results)
    rows = extract(cases_dir, case_ids, out_dir)
    cases = list(tc.iter_testcases(os.path.join(out_dir, "mini_cases.bin")))
    with open(os.path.join(out_dir, "mini_cases.bin"), "rb") as f:
        cases_fnv = tc.fnv1a64(f.read())
    rel = os.path.relpath(os.path.abspath(out_dir), EL0_MVP_DIR)
    machines = list(machines)
    real = [m for m in machines if m != QEMU_ID]
    if real and rel.startswith(".."):                             # 目标机上按同样的相对路径存放
        raise ValueError("有真机参与时，回放目录要在 el0_mvp/ 里面：%s" % out_dir)
    rel = rel.replace(os.pardir + os.sep, "")
    missing = [m for m in real if m not in targets]
    if missing:
        raise ValueError("连接表 machines/ssh_targets.txt 里没有 %s" % "、".join(missing))
    runs = OrderedDict()
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel or max(1, len(machines))) as ex:
        levels = len(rel.split("/")) + 1                      # 回放目录再加每台机器一层：清理时自下而上把空目录一起收掉
        futs = {ex.submit(run_remote, m, targets[m], out_dir, rel, remote_dir, reps, mem, "mini_cases.bin",
                          ("mini_cases_meta.jsonl",), cleanup, False, levels): m for m in real}
        if QEMU_ID in machines:
            futs[ex.submit(run_local_qemu, out_dir, reps, mem, cpu)] = QEMU_ID
        for fut in concurrent.futures.as_completed(futs):
            runs[futs[fut]] = fut.result()
    runs = OrderedDict((m, runs[m]) for m in machines)
    failed = [m for m, r in runs.items() if r["status"] != "ok"]
    # 读回各机的 reps 遍结果与第 1 遍的内存记录；读不出来的记成没跑成
    recs, mems = {}, {}
    for mid in machines:
        if mid in failed:
            continue
        try:
            recs[mid] = load_results(out_dir, mid, reps, len(cases), cases_fnv)
            mems[mid] = load_mems(out_dir, mid, len(cases))
        except (ValueError, OSError) as ex:
            runs[mid]["status"], runs[mid]["problems"] = "failed", [str(ex)]
            failed.append(mid)
    ok_machines = [m for m in machines if m not in failed]
    # 原始对拍的结果（还在 cases_dir/results/ 下时才拿来比）
    orig, orig_mem = {}, {}
    for mid in ok_machines:
        p = os.path.join(cases_dir, "results", mid + ".bin")
        if not os.path.exists(p):
            continue
        header, data = tc.load_result_file(p)
        if header is not None and header["machine_id"] == mid and len(data) % tc.TESTRESULT_SIZE == 0 \
                and max(case_ids) < len(data) // tc.TESTRESULT_SIZE:
            orig[mid] = {r["orig_case_id"]: data[r["orig_case_id"] * tc.TESTRESULT_SIZE:(r["orig_case_id"] + 1) * tc.TESTRESULT_SIZE]
                         for r in rows}
            pm = tc.mem_path(p)
            if os.path.exists(pm):
                mm = tc.memdiffs_by_case(pm)
                orig_mem[mid] = {o: mm.get(o) for o in orig[mid]}
    results = []
    for i, (m, c, row) in enumerate(zip(rows, cases, rows)):
        o = row["orig_case_id"]
        per = OrderedDict()
        for mid in ok_machines:
            rs = recs[mid]
            per[mid] = OrderedDict([
                ("sigs", [sig(rs[k][i]) for k in range(reps)]),
                ("stable", all(same_record(rs[k][i], rs[0][i]) for k in range(reps))),
                ("same_as_original", same_record(orig[mid][o], rs[0][i]) if mid in orig and o in orig[mid] else None),
                ("cat", ir.outcome({"m": m, "c": c, "r": tc.unpack_result(rs[0][i])}))])
        groups = []
        for k in range(reps):
            g = OrderedDict()
            for mid in ok_machines:
                g.setdefault(sig(recs[mid][k][i]), []).append(mid)            # 按“不算 case_id 的签名”分组
            groups.append([[h] + members for h, members in g.items()])
        flaky = [mid for mid, v in per.items() if not v["stable"]]
        same_groups = all([g[1:] for g in x] == [g[1:] for g in groups[0]] for x in groups)
        if not ok_machines:
            verdict = "NOT_RUN"
        elif flaky:
            verdict = "FLAKY"
        elif same_groups and len(groups[0]) >= 2:
            verdict = "DETERMINISTIC"
        else:
            verdict = "NOT_REPRODUCED"
        results.append(OrderedDict([
            ("case", o), ("mini_case", i), ("asm", ir.asm_text(m)), ("mnemonic", m.get("mnemonic")), ("uid", m.get("uid")),
            ("encoding", m.get("encoding")), ("verdict", verdict), ("flaky", flaky),
            ("orig_mismatch", [mid for mid, v in per.items() if v["same_as_original"] is False]),
            ("groups", [g[1:] for g in groups[0]]), ("per_machine", per),
            ("risk", OrderedDict((k, m.get(k)) for k in dr.RISK_KEYS if m.get(k) is not None)),
            ("meta", m), ("case_data", c),
        ]))
    text = report(cases_dir, out_dir, results, runs, machines, reps, mem, orig, orig_mem, recs, mems)
    with open(os.path.join(out_dir, "replay_report.md"), "w", encoding="utf-8") as f:
        f.write(text)
    summ = OrderedDict([
        ("cases_dir", os.path.relpath(os.path.abspath(cases_dir), EL0_MVP_DIR)), ("out_dir", rel), ("reps", reps), ("mem", mem),
        ("machines", OrderedDict((m, OrderedDict((k, v) for k, v in r.items() if k in ("status", "seconds", "wall_seconds", "problems",
                                                                                       "kind", "cpu"))) for m, r in runs.items())),
        ("verdicts", OrderedDict(Counter(x["verdict"] for x in results))),
        ("cases", [OrderedDict(list((k, x[k]) for k in ("case", "asm", "uid", "verdict", "flaky", "orig_mismatch", "groups"))
                              + [("per_machine", OrderedDict((mid, OrderedDict((k, v[k]) for k in ("sigs", "stable", "same_as_original", "cat")))
                                                              for mid, v in x["per_machine"].items()))]) for x in results]),
        ("elapsed_seconds", round(time.time() - t_all, 3)),
    ])
    with open(os.path.join(out_dir, "replay.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return summ


# 报告里列出来的环境元数据
ENV_KEYS = ("batch_id", "phase", "bucket_id", "skeleton_word", "slot_type", "skeleton_cursor", "seed", "class", "recipe", "env_profile",
            "env_idx", "env_g", "data_kind", "subtype", "fpcr", "mem_base", "target_ea", "target_off", "span", "access_bytes", "align",
            "eff_offset", "index_value", "writeback", "sp_base", "init_nzcv", "mem_seed",
            "campaign_id", "seq_id", "mode", "insn_count", "anchor_indices", "contains_kp920_watch")     # 后 6 个是任务七多指令序列的字段
VERDICT_TEXT = {
    "DETERMINISTIC": "DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）",
    "FLAKY": "FLAKY（{who} 上各遍结果不完全相同）",
    "NOT_REPRODUCED": "NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）",
    "NOT_RUN": "没有机器跑成",
}


def report(cases_dir, out_dir, results, runs, machines, reps, mem, orig, orig_mem, recs, mems):
    """replay_report.md 的正文。"""
    L = ["# 差异回放报告：%s" % os.path.basename(os.path.abspath(cases_dir)), "",
         "- 用例目录：`%s`；回放目录：`%s`" % (os.path.relpath(os.path.abspath(cases_dir), EL0_MVP_DIR),
                                          os.path.relpath(os.path.abspath(out_dir), EL0_MVP_DIR)),
         "- 每台机器独立执行 %d 遍（每次一个新进程），`--mem %s`；参与机器 %d 台：%s"
         % (reps, mem, len(machines), "、".join(machines)), ""]
    n = len(results)
    L += dr.table(["机器", "运行", "执行耗时（秒）", "吞吐（条/秒）", "问题"],
                  [(m, r["status"], "%.3f" % r["seconds"] if r.get("seconds") is not None else "-",
                    "%.0f" % (n * reps / r["seconds"]) if r.get("seconds") else "-", "；".join(r["problems"]) or "-")
                   for m, r in runs.items()])
    counts = Counter(x["verdict"] for x in results)
    L += ["", "## 结论", "", "回放 %d 条用例：%s。" % (n, "、".join("%s %d 条" % kv for kv in counts.items()) or "无"), ""]
    flaky = [x for x in results if x["verdict"] == "FLAKY"]
    mism = [x for x in results if x["orig_mismatch"]]
    if flaky:
        L += ["**FLAKY（同一台机器上 %d 遍结果不完全相同）：%s。**" % (
            reps, "、".join("case %d（%s）" % (x["case"], "、".join(x["flaky"])) for x in flaky)), ""]
    if mism:
        L += ["回放结果与原始对拍结果不同的：%s（下面逐条列出具体差异）。"
              % "、".join("case %d（%s）" % (x["case"], "、".join(x["orig_mismatch"])) for x in mism), ""]
    if not flaky and not mism and n:
        L += ["所有机器 %d 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。" % reps, ""]
    for x in results:
        m, c = x["meta"], x["case_data"]
        L += ["---", "", "## case %d：`%s`" % (x["case"], x["asm"].replace("\t", " ")), ""]
        L.append("编码 `%s`，模板 `%s`，所需特性：%s。风险标签：%s。" % (
            x["encoding"], x["uid"], "、".join(m.get("required_features") or []) or "无",
            "、".join(k for k, v in x["risk"].items() if v) or "无"))
        env = OrderedDict((k, m[k]) for k in ENV_KEYS if k in m)
        if env:
            L.append("环境：" + "；".join("%s = %s" % kv for kv in env.items()) + "。")
        L += ["", "**结论：%s。**" % (VERDICT_TEXT[x["verdict"]].format(who="、".join(x["flaky"]) or "有机器") if x["verdict"] == "FLAKY"
                                  else VERDICT_TEXT[x["verdict"]]), ""]
        if not x["per_machine"]:
            continue
        L += dr.table(["机器", "原始结果", "各遍结果的签名", "%d 遍相同" % reps, "与原始相同", "回放分组", "结束方式"],
                      [(mid, sig(orig[mid][x["case"]]) if mid in orig and x["case"] in orig[mid] else "-",
                        " ".join(v["sigs"]), "是" if v["stable"] else "**否**",
                        {True: "是", False: "**否**", None: "-"}[v["same_as_original"]],
                        next((gi + 1 for gi, g in enumerate(x["groups"]) if mid in g), "-"), ir.CATS.get(v["cat"], v["cat"]))
                       for mid, v in x["per_machine"].items()])
        L.append("")
        i = x["mini_case"]
        image = tc.sandbox_image(c["mem_seed"])
        # 各组之间不同的字段与内存字节（第 1 遍；组 1 与其余每组各比一次）
        for gi in range(1, len(x["groups"])):
            a_mid, b_mid = x["groups"][0][0], x["groups"][gi][0]
            a, b = tc.unpack_result(recs[a_mid][0][i]), tc.unpack_result(recs[b_mid][0][i])
            L += ["组 1（%s）与组 %d（%s）第 1 遍结果不同的字段：" % (a_mid, gi + 1, b_mid), ""]
            L += dr.table(["字段", a_mid, b_mid], dr.field_diffs(a, b, c, ir))
            L.append("")
            if mems.get(a_mid) and mems.get(b_mid):
                rows = dr.mem_rows(mems[a_mid][i], mems[b_mid][i], image)
                L += ["执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 %d 处%s）：" % (
                    len(rows), "，下面列出前 64 处" if len(rows) > 64 else ""), ""]
                L += dr.table(["沙箱内偏移", "%s 执行后" % a_mid, "%s 执行后" % b_mid],
                              [("沙箱 + %#x" % off, "%02X" % p, "%02X" % q) for off, p, q in rows[:64]])
                L.append("")
        # 回放与原始结果不同的机器：逐项列出
        for mid in x["orig_mismatch"]:
            a0, b0 = tc.unpack_result(orig[mid][x["case"]]), tc.unpack_result(recs[mid][0][i])
            L += ["`%s` 的回放结果与原始对拍结果不同：" % mid, ""]
            L += dr.table(["字段", "原始", "回放"], dr.field_diffs(a0, b0, c, ir))
            L.append("")
            if orig_mem.get(mid, {}).get(x["case"]) is not None and mems.get(mid):
                rows = dr.mem_rows(orig_mem[mid][x["case"]], mems[mid][i], image)
                L += ["沙箱内存逐字节不同的地方（原始对拍与回放；偏移相对沙箱起点；共 %d 处%s）：" % (
                    len(rows), "，下面列出前 64 处" if len(rows) > 64 else ""), ""]
                L += dr.table(["沙箱内偏移", "原始", "回放"], [("沙箱 + %#x" % off, "%02X" % p, "%02X" % q) for off, p, q in rows[:64]])
                L.append("")
        # 用例完整视图：每组的第 1 台机器、第 1 遍
        for gi, g in enumerate(x["groups"][:3]):
            mid = g[0]
            L += ["用例视图（组 %d 的 %s，第 1 遍）：" % (gi + 1, mid), ""]
            L += ["    " + line for line in sc.render({"m": m, "c": c, "r": tc.unpack_result(recs[mid][0][i]),
                                                       "mem": mems.get(mid, {}).get(i)}, ir, tc, False)]
            L.append("")
    L += ["", "## 各机器运行记录", ""]
    for mid, r in runs.items():
        L.append("- `%s`：%s" % (mid, "；".join(r["log"]) or "；".join(r["problems"]) or "无记录"))
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="差异按需回放与重复复核：把对拍里分歧的用例在各台机器上各跑若干遍，逐字节核对。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--cases", required=True, help="用例目录，里面要有 cases.bin 与 cases_meta.jsonl")
    ap.add_argument("--diff", default=None, help="gen/diff_results.py --json-out 写的 diff.json；默认回放其中未解释的分歧")
    ap.add_argument("--case-ids", default=None, help="直接指定要回放的用例编号（逗号分隔）；给了就不看 --diff")
    ap.add_argument("--include-explained", action="store_true", help="白名单已解释的分歧也回放")
    ap.add_argument("--include-non-ok", action="store_true", help="有机器非正常结束的用例也回放（哪怕各机一致）")
    ap.add_argument("--machines", default=None, help="参与的机器代号（逗号分隔，qemu-aarch64 是本机 QEMU）；默认取 diff.json 里的全部机器")
    ap.add_argument("--reps", type=int, default=5, help="每台机器独立执行几遍（默认 5）")
    ap.add_argument("--mem", choices=("none", "sparse", "full"), default="sparse", help="执行器的内存记录模式（默认 sparse）")
    ap.add_argument("--out", default=None, help="回放产物目录；默认 <用例目录>/replay/")
    ap.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"), help="连接表")
    ap.add_argument("--remote-dir", default="el0_mvp", help="目标机上 el0_mvp 目录的位置（相对家目录）")
    ap.add_argument("--cpu", default="max", help="本机 QEMU 的 -cpu 型号（默认 max）")
    ap.add_argument("--keep-remote", action="store_true", help="目标机上的回放文件取回后不删")
    ap.add_argument("--parallel", type=int, default=None, help="同时跑几台真机（默认全部同时）")
    args = ap.parse_args()
    if args.reps < 1:
        sys.exit("--reps 至少是 1")
    cases_dir = args.cases
    if not os.path.exists(os.path.join(cases_dir, "cases.bin")):
        sys.exit("%s 下没有 cases.bin" % cases_dir)
    try:
        ids = select_cases(args.diff, args.case_ids, args.include_explained, args.include_non_ok)
        machines = [x for x in args.machines.split(",") if x] if args.machines else \
            (list(json.load(open(args.diff, "r", encoding="utf-8"), object_pairs_hook=OrderedDict)["machines"]) if args.diff else None)
        if machines is None:
            raise ValueError("要用 --machines 给出参与的机器，或者用 --diff 让它取 diff.json 里的机器列表")
        out_dir = args.out or os.path.join(cases_dir, "replay")
        summ = replay(cases_dir, ids, machines, out_dir, reps=args.reps, mem=args.mem, targets=rb.load_targets(args.targets),
                      remote_dir=args.remote_dir, cpu=args.cpu, cleanup=not args.keep_remote, parallel=args.parallel)
    except ValueError as ex:
        sys.exit(str(ex))
    v = summ["verdicts"]
    bad = [m for m, r in summ["machines"].items() if r["status"] != "ok"]
    rep_rel = os.path.relpath(os.path.abspath(os.path.join(out_dir, "replay_report.md")), EL0_MVP_DIR)
    print("%s：回放 %d 条用例，%d 台机器 × %d 遍%s%s → %s"
          % (os.path.basename(os.path.abspath(cases_dir)), len(ids), len(machines), args.reps,
             "，".join(" %s %d" % kv for kv in v.items()) if v else "", "；没跑成的机器：" + "、".join(bad) if bad else "",
             rep_rel if not rep_rel.startswith("..") else os.path.abspath(os.path.join(out_dir, "replay_report.md"))))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
