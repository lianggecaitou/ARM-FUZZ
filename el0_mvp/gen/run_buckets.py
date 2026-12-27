"""run_buckets.py —— 把一次对拍（cross_campaigns/<名字>/）下的桶分发到成员真机执行，并把结果取回来。

    python3 -I gen/run_buckets.py --buckets-dir cross_campaigns/<名字>                       # 全部桶
    python3 -I gen/run_buckets.py --buckets-dir cross_campaigns/<名字> --buckets b_xxxxxxxx,faults
    python3 -I gen/run_buckets.py --buckets-dir <目录> --force                                # 已经取回的结果也重跑
    python3 -I gen/run_buckets.py --buckets-dir <目录> --skip-unreachable                     # 连不上的成员记为“跳过”，不算失败
    python3 -I gen/run_buckets.py --buckets-dir <目录> --transport rsync                      # 传输改用 rsync（默认 tar）

每台成员真机上要已经有编译好的 runner/runner_el0（README 第 5 节的一键流程会编译）。
桶里的模拟器成员（bucket.json 的 emulators）不在这里跑：用 cross/qemu/run_qemu.sh --dir <目录> 在本机跑。

对每个桶、每台成员真机：把 cases.bin、cases_meta.jsonl、bucket.json 推到目标机的 <远端目录>/<桶相对 el0_mvp 的路径>/ 下，
在目标机上执行；结果先写进目标机的 results/.part/ 子目录，执行成功才挪到 results/ 下，再取回到本地同名位置，
目标机上执行器的标准输出存为 results/<机器代号>.log。执行没跑完时本地 results/ 下不会出现看起来完整的东西。
传输一律走 ssh，不依赖目标机上装了 rsync：推送是本地 `tar -czf -` 的输出接到远端的 `mkdir -p … && tar -xzf - -C …`，
取回是远端 `tar -czf -` 的输出接到本地 `tar -xzf -`（--transport rsync 时退回原来的 rsync 写法）。
远端目录按名字拼：<远端目录>/<桶的相对路径>，两头都不带斜杠，不会拼出 el0_mvp/el0_mvp 这样的嵌套目录。

绑核：连接表 machines/ssh_targets.txt 里这台机器写了 pin_cpu=<CPU 列表> 时，执行器用 `taskset -c <CPU 列表>` 包起来跑；
没写就不绑。两种情况都在 results/<机器代号>.log 的头两行记下来：pin_cpu 是配置（连接表里的值），affinity 是执行器
那个进程实际允许运行的 CPU 列表（从 /proc/self/status 读，taskset 没生效时一眼能看出来）。

执行器以 --machine <机器代号> --mem sparse 运行，所以取回的是三个文件：results/<机器代号>.bin（带文件头）、
results/<机器代号>_mem.bin（改动过的内存字节）、results/<机器代号>.log。取回后核对文件头里的机器代号、用例条数、
用例集哈希，内存记录能不能完整解析，以及与目标机上文件的校验和是否一致；本地已有“带文件头的完整结果”时默认跳过。
连接方式来自 machines/ssh_targets.txt；登录方式与一键流程相同（密钥认证，由 ssh-agent 提供密钥）。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PUSH_FILES = ("cases.bin", "cases_meta.jsonl", "bucket.json")


def load_targets(path):
    """读 machines/ssh_targets.txt：机器代号 → {userhost, port, pin_cpu}。一行是

        机器代号  登录名@主机  端口  [key=value …]  说明

    可选项写在端口之后（可以不写，只有前三项的旧写法照样认）：pin_cpu=<CPU 列表>。以 # 开头的行是注释；
    # 之后、以及可选项之后的文字只是说明。"""
    targets = OrderedDict()
    if not os.path.exists(path):
        return targets
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.split("#", 1)[0].split()
            if len(parts) < 3:
                continue
            t = OrderedDict([("userhost", parts[1]), ("port", parts[2]), ("pin_cpu", None)])
            for tok in parts[3:]:
                if "=" not in tok:
                    break                                   # 说明文字从这儿开始
                k, _, v = tok.partition("=")
                if k != "pin_cpu" or not v.strip():
                    sys.exit("%s：%s 那一行不认识可选项 %s（现在只认 pin_cpu=<CPU 列表>）" % (path, parts[0], tok))
                t["pin_cpu"] = v.strip()
            targets[parts[0]] = t
    return targets


def load_testcase():
    spec = importlib.util.spec_from_file_location("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(cmd, stdin_text=None):
    """跑一个外部命令，返回 (退出码, 标准输出与标准错误的末尾几行)。stdin_text 不为空时经标准输入送过去。"""
    p = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True)
    text = (p.stdout + p.stderr).strip().splitlines()
    return p.returncode, " / ".join(text[-4:])


def pipe(a, b):
    """a 的标准输出接到 b 的标准输入（两个都是参数列表）。返回 (退出码, 两边输出的末尾几行)，任一个失败退出码就不是 0。"""
    pa = subprocess.Popen(a, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pb = subprocess.Popen(b, stdin=pa.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pa.stdout.close()                                      # pb 是这段管道的另一个持有者：pa 先退出时 pb 会读到 EOF 而不是挂住
    out_b, err_b = pb.communicate()
    out_a, err_a = pa.communicate()
    text = (out_a + err_a + out_b + err_b).decode("utf-8", "replace").strip().splitlines()
    return (pa.returncode or pb.returncode), " / ".join(text[-4:])


# 目标机上的执行脚本，经 ssh 的标准输入送过去（sh -s）。花括号处在控制机上填好；
# 绑核时在 taskset 里面再起一层 sh：它先把自己的 CPU 允许列表记下来，再 exec 成执行器，所以记下的就是执行器实际的。
# 执行器的标准输出和标准错误都进 .log；它以非 0 退出时 .part/ 里的东西不挪到 results/ 下。
RUN_SCRIPT = """\
cd {dir} || exit 90
test -x runner/runner_el0 || {{ echo "没有编译好的 runner/runner_el0（README 第 5 节的一键流程会编译）"; exit 91; }}
mkdir -p {part} || exit 92
LOG={rr}/{m}.log
if [ -n "{pin}" ]; then
    echo "pin_cpu: {pin}（连接表里配置的；执行时用 taskset -c {pin}）" > "$LOG"
    exec_in_runner() {{ exec taskset -c {pin} sh -c "$REPORT_AND_RUN"; }}
else
    echo "pin_cpu: 没有配置（这台机器不绑核）" > "$LOG"
    exec_in_runner() {{ exec sh -c "$REPORT_AND_RUN"; }}
fi
REPORT_AND_RUN='echo "affinity: 执行器进程允许运行的 CPU 是 $(sed -n "s/^Cpus_allowed_list:[[:space:]]*//p" /proc/self/status)（进程号 $$）"; exec ./runner/runner_el0 --in {rel}/cases.bin --out {part}/{m}.bin --machine {m} --mem sparse'
(exec_in_runner) >> "$LOG" 2>&1
rc=$?
[ "$rc" = 0 ] || {{ echo "执行器退出码 $rc"; tail -5 "$LOG"; exit "$rc"; }}
mv {part}/{m}.bin {rr}/{m}.bin && mv {part}/{m}_mem.bin {rr}/{m}_mem.bin && rmdir {part} || exit 93
tail -4 "$LOG"
"""


def main():
    ap = argparse.ArgumentParser(description="把一次对拍下的桶分发到成员真机执行并取回结果。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--buckets-dir", "--cross", dest="buckets_dir", default=os.path.join(EL0_MVP_DIR, "cross"),
                    help="桶所在的目录（gen_buckets.py 的 --out-dir）；默认 cross/（冻结的旧基线）")
    ap.add_argument("--buckets", help="只跑这些桶，逗号分隔的桶名（例如 b_xxxxxxxx,faults）；默认全部")
    ap.add_argument("--machines", help="只跑这些机器（仍然必须是桶的成员），逗号分隔；默认全部成员")
    ap.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"))
    ap.add_argument("--remote-dir", default="el0_mvp", help="目标机上 el0_mvp 目录的位置（相对家目录，如 el0_mvp）")
    ap.add_argument("--transport", choices=("tar", "rsync"), default="tar",
                    help="传输方式：tar（默认，只要目标机有 ssh 和 tar）或 rsync（目标机上要装了 rsync）")
    ap.add_argument("--force", action="store_true", help="已经取回的结果也重跑")
    ap.add_argument("--skip-unreachable", action="store_true",
                    help="连不上的成员机器（ssh 失败）记为“连不上，跳过”，不算失败；默认算失败")
    args = ap.parse_args()

    tc = load_testcase()
    targets = load_targets(args.targets)
    base = os.path.realpath(args.buckets_dir)
    rel_base = os.path.relpath(base, EL0_MVP_DIR)
    if rel_base.startswith(".."):
        sys.exit("桶目录要在 el0_mvp/ 里面（或者就是 el0_mvp/cross），目标机上才好按同样的相对路径存放；现在是 %s" % args.buckets_dir)
    remote_dir = args.remote_dir if os.path.isabs(args.remote_dir) else args.remote_dir.strip("/")
    if not remote_dir:
        sys.exit("--remote-dir 不能是空的")
    wanted = set(args.buckets.split(",")) if args.buckets else None
    only = set(args.machines.split(",")) if args.machines else None
    descs = []
    for name in sorted(os.listdir(base)):
        path = os.path.join(base, name, "bucket.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f, object_pairs_hook=OrderedDict)
            if wanted is None or d["id"] in wanted:
                descs.append((os.path.join(base, name), d))
    if wanted and set(args.buckets.split(",")) - {d["id"] for _, d in descs}:
        sys.exit("--buckets 里的 %s 在 %s 下没有" % ("、".join(sorted(set(args.buckets.split(",")) - {d["id"] for _, d in descs})), rel_base))
    if not descs:
        sys.exit("%s 下没有要跑的桶" % rel_base)

    rows, failed = [], 0
    for bdir, d in descs:
        bid = d["id"]
        # 桶相对 el0_mvp 的路径（不带两头的斜杠）：本地和目标机上是一样的
        rel = "/".join(p for p in (rel_base, os.path.basename(bdir)) if p not in ("", "."))
        expected = tc.RESULTHEADER_SIZE + tc.TESTRESULT_SIZE * d["cases"]     # 执行器第 2 版：文件头 + N 条记录
        with open(os.path.join(bdir, "cases.bin"), "rb") as f:
            cases_fnv = tc.fnv1a64(f.read())
        emulators = d.get("emulators") or {}
        members = [m for m in d["machines"] if only is None or m in only]
        if not members:
            continue
        for m in members:
            if m in emulators:
                rows.append((bid, m, "模拟器的结果由 cross/qemu/run_qemu.sh 在本机跑（--cpu %s），这里跳过" % emulators[m]["cpu_model"]))
                continue
            if m not in targets:
                rows.append((bid, m, "没有连接信息，跳过"))
                continue
            t = targets[m]
            rdir = "%s/%s" % (remote_dir, rel)          # 目标机上这个桶的目录
            local = os.path.join(bdir, "results", m + ".bin")
            local_mem = tc.mem_path(local)
            if not args.force and os.path.exists(local) and os.path.getsize(local) == expected \
                    and os.path.exists(local_mem):
                rows.append((bid, m, "已有带文件头的结果，跳过"))
                continue
            ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-p", t["port"]]

            # 推送用例。tar：本地打包，输出直接接到远端解包；rsync：沿用原来的写法，远端先把目录补齐
            if args.transport == "tar":
                rc, tail = pipe(["tar", "-czf", "-", "-C", bdir] + list(PUSH_FILES),
                                ssh + [t["userhost"], "mkdir -p '%s' && tar -xzf - -C '%s'" % (rdir, rdir)])
            else:
                rc, tail = run(["rsync", "-a", "-e", "ssh -p %s -o BatchMode=yes -o ConnectTimeout=15" % t["port"],
                                "--rsync-path", "mkdir -p %s && rsync" % rdir]
                               + [os.path.join(bdir, n) for n in PUSH_FILES] + ["%s:%s/" % (t["userhost"], rdir)])
            if rc:
                rows.append((bid, m, "连不上或同步失败，跳过" if args.skip_unreachable else "同步用例失败：" + tail))
                failed += 0 if args.skip_unreachable else 1
                continue
            # 目标机上执行。结果先写进 results/.part/，执行成功再把三个文件挪到 results/ 下
            P = {"dir": remote_dir, "rel": rel, "rr": "%s/results" % rel, "part": "%s/results/.part" % rel,
                 "m": m, "pin": t["pin_cpu"] or ""}
            script = RUN_SCRIPT.format(**P)
            rc, tail = run(ssh + [t["userhost"], "sh -s"], stdin_text=script)
            if rc:
                offline = rc == 255 and args.skip_unreachable        # ssh 自己失败（连不上、认证失败）时退出码是 255
                rows.append((bid, m, "连不上，跳过" if offline else "目标机执行失败：" + tail))
                failed += 0 if offline else 1
                continue
            # 取回三个文件：先落到本地 results/.part/，核对过了才挪到 results/ 下
            part = os.path.join(bdir, "results", ".part")
            if os.path.isdir(part):
                for stale in os.listdir(part):
                    os.remove(os.path.join(part, stale))
            os.makedirs(part, exist_ok=True)
            names = ["%s.bin" % m, "%s_mem.bin" % m, "%s.log" % m]
            if args.transport == "tar":
                rc, tail = pipe(ssh + [t["userhost"], "cd '%s/results' && tar -czf - %s" % (rdir, " ".join(names))],
                                ["tar", "-xzf", "-", "-C", part])
            else:
                rc, tail = run(["rsync", "-a", "-e", "ssh -p %s -o BatchMode=yes -o ConnectTimeout=15" % t["port"]]
                               + ["%s:%s/results/%s" % (t["userhost"], rdir, n) for n in names] + [part + os.sep])
            pl = [os.path.join(part, n) for n in names]
            if rc or not all(os.path.exists(p) for p in pl) or os.path.getsize(pl[0]) != expected:
                rows.append((bid, m, "取回结果失败：" + tail))
                failed += 1
                continue
            # 取回后核对：文件头里的机器代号、条数、用例集哈希；内存记录能完整解析且条数相同
            problems = []
            try:
                header, data = tc.load_result_file(pl[0])
                if header is None:
                    problems.append("结果文件没有文件头（目标机上的执行器还是旧版？）")
                else:
                    if header["machine_id"] != m:
                        problems.append("文件头里的机器代号是 %s" % header["machine_id"])
                    if header["case_count"] != d["cases"] or len(data) != tc.TESTRESULT_SIZE * d["cases"]:
                        problems.append("文件头记了 %d 条" % header["case_count"])
                    if header["cases_fnv1a64"] != cases_fnv:
                        problems.append("用例集哈希与本地的 cases.bin 不同")
                mm = tc.memdiffs_by_case(pl[1])
                if len(mm) != d["cases"]:
                    problems.append("内存记录有 %d 条" % len(mm))
            except (ValueError, OSError) as e:
                problems.append(str(e))
            rc, tail = run(ssh + ["-n", t["userhost"], "cd '%s' && sha256sum %s" % (rdir, " ".join("results/%s" % n for n in names[:2]))])
            remote_sums = re.findall(r"\b[0-9a-f]{64}\b", tail)      # 两行输出依次是 .bin、_mem.bin 的校验和
            local_sums = [sha256_of(p) for p in pl[:2]]
            if not (rc == 0 and remote_sums[:2] == local_sums):
                problems.append("与目标机上的校验和不一致")
            if problems:
                rows.append((bid, m, "取回的结果有问题：" + "；".join(problems)))
                failed += 1
                continue
            os.makedirs(os.path.dirname(local), exist_ok=True)
            for n, p in zip(names, pl):
                os.replace(p, os.path.join(bdir, "results", n))
            os.rmdir(part)
            with open(os.path.join(bdir, "results", m + ".log"), "r", encoding="utf-8", errors="replace") as f:
                log = [line.strip() for line in f if line.strip() and not line.startswith("已执行")
                       and not line.startswith("结果文件") and not line.startswith("内存记录")]
            rows.append((bid, m, "完成；%s" % "；".join(log)))

    w = max(len(r[0]) for r in rows), max(len(r[1]) for r in rows)
    for bid, m, status in rows:
        print("%-*s  %-*s  %s" % (w[0], bid, w[1], m, status))
    skipped = sum(1 for r in rows if r[2].startswith(("连不上", "没有连接信息")))
    emu = sum(1 for r in rows if "模拟器的结果" in r[2])
    print("共 %d 次执行，失败 %d 次%s%s" % (len(rows) - emu, failed,
                                       "，跳过 %d 次（连不上或没有连接信息）" % skipped if skipped else "",
                                       "；模拟器成员 %d 次由 run_qemu.sh 跑" % emu if emu else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
