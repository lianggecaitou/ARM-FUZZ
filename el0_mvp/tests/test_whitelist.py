"""tests/test_whitelist.py —— 白名单与 QEMU 型号防呆的回归测试。

    python3 -I tests/test_whitelist.py                                         # 离线检查
    python3 -I tests/test_whitelist.py --qemu-a76-result <qemu-aarch64.bin>    # 再加上依赖 -cpu cortex-a76 结果的检查

用冻结的 cross/faults、cross/b01 两个桶的真实结果和 runs/cortex-a720-9247/trial/ 里 A720 的试跑结果做底（都只读），
按场景在临时目录里改结果文件、白名单、特性档案，逐个核对 gen/diff_results.py 的判定：该解释的要解释掉，
不该解释的必须算未解释（退出码 1），写坏了必须直接报错。临时目录跑完就删，仓库里不放任何结果文件。
治理字段（rule_type / status / version_scope）、按 sidecar 语义字段筛的 sem 条件、version_scope 的核对也在这里测（S15、S16）。

--qemu-a76-result 是 QEMU 换 -cpu cortex-a76 跑冻结的 faults 桶得到的 qemu-aarch64.bin（旁边要有同名的 _mem.bin）。
在 el0_mvp/ 下这样生成（D 是临时目录）：

    D=$(mktemp -d /tmp/el0_a76_XXXX) && cp -r cross/faults "$D"/ && rm -rf "$D"/faults/results
    bash cross/qemu/run_qemu.sh --dir "$D" --cpu cortex-a76
    python3 -I tests/test_whitelist.py --qemu-a76-result "$D"/faults/results/qemu-aarch64.bin
    rm -rf "$D"

不传时跳过依赖它的检查，其余照常跑。有检查没通过时退出码为 1。
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILES = os.path.join(EL0, "machines", "hardware_profiles.json")
WL = os.path.join(EL0, "cross", "whitelist.jsonl")
A720 = "cortex-a720-9247"
QEMU = "qemu-aarch64"
REAL = ["firefly-9057", "firefly-9067", "firefly-9078", "kunpeng920", "pi-4b-4", "zgc-9079"]
LSE = {14, 15, 16, 17, 18, 19}                 # faults 桶里六条地址没对齐的原子 / 独占 / acquire-release 访存
LSE_ENTRY = "unaligned-atomic-by-lse2"

_spec = importlib.util.spec_from_file_location("testcase", os.path.join(EL0, "common", "testcase.py"))
tc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tc)
HDR, RS = tc.RESULTHEADER_SIZE, tc.TESTRESULT_SIZE

ap = argparse.ArgumentParser(description="白名单与 QEMU 型号防呆的回归测试", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
ap.add_argument("--qemu-a76-result", default=None, metavar="qemu-aarch64.bin",
                help="QEMU 换 -cpu cortex-a76 跑冻结的 faults 桶得到的结果文件；不传就跳过依赖它的检查")
args_a76 = ap.parse_args().qemu_a76_result
if args_a76:
    args_a76 = os.path.abspath(args_a76)
    if not os.path.exists(args_a76) or not os.path.exists(tc.mem_path(args_a76)):
        sys.exit("--qemu-a76-result %s 不存在，或者旁边没有 %s" % (args_a76, os.path.basename(tc.mem_path(args_a76))))

W = tempfile.mkdtemp(prefix="el0_wltest_")     # 临时目录：改过的结果、白名单、档案都放这里，跑完删掉
passed = failed = skipped = 0


def res(bucket, mid):
    """冻结的 cross/<桶>/results/ 下某台机器的结果。"""
    return os.path.join(EL0, "cross", bucket, "results", mid + ".bin")


def trial(bucket, mid):
    """A720 的试跑结果（runs/<A720>/trial/<桶>/）。"""
    return os.path.join(EL0, "runs", A720, "trial", bucket, mid + ".bin")


def split(path):
    """结果文件 → (文件头, 记录部分)。没有文件头的旧格式，文件头是空的。"""
    data = open(path, "rb").read()
    return (data[:HDR], data[HDR:]) if data[:4] == tc.RESULTHEADER_MAGIC else (b"", data)


def patch(out, src, edits=None, copy_from=None):
    """把 src 的结果文件改一改写到 out：edits 是 {case: 修改字段的函数}，copy_from 是 {case: 另一台的结果文件}（整条记录照搬）。"""
    header, body = split(src)
    b = bytearray(body)
    for i, fn in (edits or {}).items():
        b[i * RS:(i + 1) * RS] = struct.pack(tc.TESTRESULT_FMT, *fn(list(struct.unpack(tc.TESTRESULT_FMT, bytes(b[i * RS:(i + 1) * RS])))))
    for i, other in (copy_from or {}).items():
        b[i * RS:(i + 1) * RS] = split(other)[1][i * RS:(i + 1) * RS]
    open(out, "wb").write(header + bytes(b))
    return out


def xflip(k, xor=1):
    """让 x<k> 多变一个位。"""
    return lambda v: v[:11 + k] + [v[11 + k] ^ xor] + v[12 + k:]


def patched_qemu(name, bucket, edits):
    """改一份 QEMU 的结果（edits 见 patch）放到临时目录，带上同名内存记录和 -cpu max 的 .log → 新的结果文件路径。"""
    d = workdir(name)
    p = patch(os.path.join(d, "q.bin"), res(bucket, QEMU), edits=edits)
    shutil.copy(tc.mem_path(res(bucket, QEMU)), tc.mem_path(p))
    with open(os.path.join(d, "q.log"), "w", encoding="utf-8") as f:
        f.write(MAX_LOG)
    return p


def workdir(name):
    d = os.path.join(W, name)
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    return d


def qemu_copy(name, bin_src, log_text):
    """把一份 QEMU 的结果复制到临时目录，旁边放指定的 .log → 结果文件的新路径（.log 是 diff_results 核对型号的依据）。"""
    d = workdir(name)
    shutil.copy(bin_src, os.path.join(d, QEMU + ".bin"))
    mem = tc.mem_path(bin_src)
    if os.path.exists(mem):
        shutil.copy(mem, os.path.join(d, QEMU + "_mem.bin"))
    if log_text is not None:
        with open(os.path.join(d, QEMU + ".log"), "w", encoding="utf-8") as f:
            f.write(log_text)
    return os.path.join(d, QEMU + ".bin")


MAX_LOG = "cpu: max\nqemu: qemu-aarch64 version X\ncmdline: qemu-aarch64-static -cpu max runner --machine qemu-aarch64\n"


def load_wl(path):
    return [json.loads(l, object_pairs_hook=OrderedDict) for l in open(path, encoding="utf-8") if l.strip()]


def save_wl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def profiles_copy(name, mutate):
    """改一份特性档案的副本 → 副本的路径。mutate 收到 (真机档案, 模拟器档案)，就地改。"""
    with open(PROFILES, "r", encoding="utf-8") as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    real = OrderedDict((k, v) for k, v in data.items() if not k.startswith("_") and v.get("kind") != "emulator")
    emu = OrderedDict((k, v) for k, v in data.items() if isinstance(v, dict) and v.get("kind") == "emulator")
    mutate(real, emu)
    path = os.path.join(W, name)
    out = OrderedDict([("_what", "tests/test_whitelist.py 改过的档案副本，只给测试用")])
    out.update(real)
    out.update(emu)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return path


def run(name, bucket, results, whitelist=None, profiles=None, semantics=None):
    """跑一遍 gen/diff_results.py，返回退出码、最后一行输出，以及报告里的各计数。"""
    d = workdir(name)
    cmd = [sys.executable, "-I", os.path.join(EL0, "gen", "diff_results.py"), "--cases", os.path.join(EL0, "cross", bucket)]
    for mid, path in results:
        cmd += ["--result", "%s=%s" % (mid, path)]
    if whitelist:
        cmd += ["--whitelist", whitelist]
    if profiles:
        cmd += ["--profiles", profiles]
    if semantics:
        cmd += ["--semantics", semantics]
    cmd += ["--out", os.path.join(d, "diff.md")]
    p = subprocess.run(cmd, cwd=EL0, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    g = dict(rc=p.returncode, out=out.splitlines()[-1] if out else "")
    rp = os.path.join(d, "diff.md")
    if os.path.exists(rp):
        rep = open(rp, encoding="utf-8").read()
        m = re.search(r"有效对拍 (\d+) 条：一致 (\d+) 条，分歧 (\d+) 条(?:（其中白名单解释 (\d+) 条，未解释 (\d+) 条）)?", rep)
        if m:
            g.update(agree=int(m.group(2)), diverge=int(m.group(3)), explained=int(m.group(4) or 0), unexplained=int(m.group(5) or 0))
        sec = rep.split("被白名单解释的分歧", 1)[1].split("\n## ", 1)[0] if "被白名单解释的分歧" in rep else ""
        g["expl"] = {int(x) for x in re.findall(r"^\| (\d+) \|", sec, re.M)}
        det = rep.split("## 分歧明细", 1)[1].split("\n## ", 1)[0] if "## 分歧明细" in rep else ""
        g["unex"] = {int(x) for x in re.findall(r"^### case (\d+)：", det, re.M)}
        g["entries"] = {int(c): e.strip() for c, e in re.findall(r"^\| (\d+) \| [^|]* \| [^|]* \| ([^|]+) \|", sec, re.M)} if sec else {}
        g["rep"] = rep
    return g


def check(name, cond, got):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % {k: v for k, v in got.items() if k != "rep"})


def skip(name, why):
    global skipped
    skipped += 1
    print("跳过 %s（%s）" % (name, why))


def errors(name, got, *needles):
    """退出码 1、没有写出报告、输出里带着应有的说明文字。"""
    return got["rc"] == 1 and "rep" not in got and all(n in got["out"] for n in needles)


base6 = [(m, res("faults", m)) for m in REAL] + [(QEMU, res("faults", QEMU))]
with_a720 = base6 + [(A720, trial("faults", A720))]
both = {8, 10}                                   # 跨页的 128 位访存：QEMU 与真机不同，两条 QEMU 专属的条目解释

# ---------------- 正向：真实数据
g = run("s1_real", "faults", base6)
check("S1 六机 + QEMU(-cpu max)：退出码 0，8 条分歧全部被解释", g["rc"] == 0 and g["expl"] == both | LSE and g["agree"] == 15, g)
g = run("s1b_a720", "faults", with_a720)
check("S1b 加上 A720：退出码 0，A720 与 QEMU 同在“有 FEAT_LSE2”一侧", g["rc"] == 0 and g["expl"] == both | LSE
      and all(g["entries"][i] == LSE_ENTRY for i in LSE), g)
check("S1b 报告写明 A720 的 FEAT_LSE2 取自档案的 behavior_traits", "rep" in g and "| cortex-a720-9247 | 有 |" in g["rep"]
      and "behavior_traits" in g["rep"] and "ID_AA64MMFR2_EL1.AT = 1" in g["rep"], g)
g = run("s1c_b01", "b01", [(m, res("b01", m)) for m in REAL + [QEMU]] + [(A720, trial("b01", A720))])
check("S1c b01 八台：退出码 0，3 条 UDF 由 udf-si-code 解释", g["rc"] == 0 and g["expl"] == {0, 1, 2}
      and set(g["entries"].values()) == {"udf-si-code"}, g)

# ---------------- QEMU 的 CPU 型号防呆
q = qemu_copy("q_n1", res("faults", QEMU), "cpu: neoverse-n1\n")
g = run("s2_model_n1", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
check("S2 .log 记的型号（neoverse-n1）在档案里没有：直接报错", errors("S2", g, "qemu-aarch64@neoverse-n1", "run_probe.sh"), g)
q = qemu_copy("q_nolog", res("faults", QEMU), None)
g = run("s2b_nolog", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
check("S2b QEMU 的结果旁边没有 .log：直接报错", errors("S2b", g, "没有记着 -cpu 型号的 .log"), g)
q = qemu_copy("q_two", res("faults", QEMU), "cpu: max\ncmdline: qemu-aarch64-static -cpu cortex-a76 runner\n")
g = run("s2c_twomodels", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
check("S2c .log 第一行是 -cpu max、命令行里是 -cpu cortex-a76：直接报错", errors("S2c", g, "两处对不上"), g)
q = qemu_copy("q_max", res("faults", QEMU), MAX_LOG)
g = run("s2d_noprofile", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)],
        profiles=profiles_copy("profiles_no_qemu.json", lambda real, emu: emu.clear()))
check("S2d 档案里一个 QEMU 型号都没有：直接报错", errors("S2d", g, "没有 qemu-aarch64@max"), g)
d = workdir("real_log")
shutil.copy(res("faults", "zgc-9079"), os.path.join(d, "zgc-9079.bin"))
open(os.path.join(d, "zgc-9079.log"), "w").write("cpu: max\n")
g = run("s2e_real_as_qemu", "faults", [(m, res("faults", m)) for m in REAL if m != "zgc-9079"]
        + [(QEMU, res("faults", QEMU)), ("zgc-9079", os.path.join(d, "zgc-9079.bin"))])
check("S2e 真机的结果旁边放着 QEMU 的 .log：直接报错", errors("S2e", g, "zgc-9079 是真机"), g)
g = run("s2f_version", "faults", base6)
check("S2f 版本一致时报告里不出现“QEMU 版本不同”的注意", g["rc"] == 0 and "版本不同" not in g["rep"], g)
q = qemu_copy("q_ver", res("faults", QEMU), MAX_LOG.replace("version X", "version 0.0"))
g = run("s2g_version_diff", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
check("S2g .log 里的 QEMU 版本与档案探的版本不同：照常对拍，但报告里给出注意", g["rc"] == 0 and "版本不同" in g["rep"], g)

if args_a76:
    q = qemu_copy("q_a76", args_a76, "cpu: cortex-a76\n")
    g = run("s3_a76", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
    check("S3 结果是 -cpu cortex-a76 跑的、档案里有这个型号：退出码 0；14、15、16、18、19 变成一致，17 由 qemu-stxr-unaligned 解释",
          g["rc"] == 0 and g["agree"] == 20 and g["expl"] == {8, 10, 17} and g["entries"][17] == "qemu-stxr-unaligned", g)
    g = run("s3b_a76_noprofile", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)],
            profiles=profiles_copy("profiles_no_a76.json",
                                   lambda real, emu: emu.pop("qemu-aarch64@cortex-a76", None) if emu else None))
    check("S3b 同上，但档案里删掉了 qemu-aarch64@cortex-a76：直接报错", errors("S3b", g, "qemu-aarch64@cortex-a76"), g)
else:
    skip("S3、S3b（-cpu cortex-a76 的真实结果）", "没有传 --qemu-a76-result")
# .log 写的型号与实际跑的不符（拿 -cpu max 的结果冒充 cortex-a76）：工具没法知道日志在说谎，但特性对不上，分歧不会被悄悄解释掉
q = qemu_copy("q_lie", res("faults", QEMU), "cpu: cortex-a76\n")
g = run("s3c_lie", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, q)])
check("S3c 拿 -cpu max 的结果冒充 cortex-a76：退出码 1，14、15、16、18、19 未解释（日志的型号与实际不符时不会被解释掉）",
      g["rc"] == 1 and g["unex"] == LSE - {17} and g["expl"] == {8, 10, 17}, g)

# ---------------- 反例：改 A720 的结果
p = patch(os.path.join(workdir("a720_bus"), A720 + ".bin"), trial("faults", A720), copy_from={i: res("faults", "zgc-9079") for i in LSE})
g = run("s4", "faults", base6 + [(A720, p)])
check("S4 有 LSE2 的 A720 却报 SIGBUS：退出码 1，14–19 未解释，8、10 照常解释", g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both, g)
check("S4 报告的“哪里对不上”写明了 A720 不在它该在的一侧",
      "rep" in g and "的机器不在同一侧：没有 FEAT_LSE2 一侧 5 台，有 FEAT_LSE2 一侧 cortex-a720-9247" in g["rep"]
      and "cortex-a720-9247 有 FEAT_LSE2，而“其余机器”一侧只适用于没有 FEAT_LSE2 的机器" in g["rep"], g)

p = patched_qemu("qemu_extra", "faults", {14: xflip(5)})
g = run("s5", "faults", [(m, res("faults", m)) for m in REAL] + [(QEMU, p), (A720, trial("faults", A720))])
check("S5 同在有 LSE2 一侧的 QEMU 多变了一个 x5：退出码 1，case 14 未解释", g["rc"] == 1 and g["unex"] == {14}
      and g["expl"] == both | (LSE - {14}), g)
check("S5 报告写明“同一侧结果却不同”", "rep" in g and "有两组在“有 FEAT_LSE2”这一侧、结果却不同" in g["rep"], g)

p = patched_qemu("udf_x0", "b01", {1: xflip(0)})
g = run("s6", "b01", [(m, res("b01", m)) for m in REAL] + [(QEMU, p)])
check("S6 UDF 的 QEMU 结果多变了 x0：退出码 1，case 1 未解释", g["rc"] == 1 and g["unex"] == {1} and g["expl"] == {0, 2}
      and "预期寄存器都不变，实际变了 x0" in g["rep"], g)

d = workdir("new_machine")
open(os.path.join(d, "new-machine.bin"), "wb").write(split(trial("faults", A720))[1])     # 没有文件头，当作一台没入网的机器
shutil.copy(tc.mem_path(trial("faults", A720)), os.path.join(d, "new-machine_mem.bin"))
g = run("s7", "faults", with_a720 + [("new-machine", os.path.join(d, "new-machine.bin"))])
check("S7 新机器不在档案里（FEAT_LSE2 无从查）：退出码 1，14–19 未解释", g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both
      and "new-machine 的 FEAT_LSE2 取值无法判定" in g["rep"] and "取值无法判定" in g["rep"], g)

# ---------------- 反例：改白名单 / 档案
rows = load_wl(WL)
r2 = load_wl(WL)
for r in r2:
    if r["id"] in (LSE_ENTRY, "qemu-stxr-unaligned"):
        r["where"]["unaligned"] = False
wq = os.path.join(W, "wl_where_false.jsonl")
save_wl(wq, r2)
g = run("s8", "faults", with_a720, whitelist=wq)
check("S8 where 条件写反（要求地址对齐）：LSE2 与 STXR 两条不再适用，14–19 未解释", g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both, g)


def qemu_no_lse2(real, emu):
    emu["qemu-aarch64@max"]["behavior_traits"]["FEAT_LSE2"]["value"] = False


pq = profiles_copy("profiles_qemu_no_lse2.json", qemu_no_lse2)
g = run("s9", "faults", with_a720, profiles=pq)
check("S9 档案把 QEMU(-cpu max) 写成没有 LSE2（对拍里有 A720）：14–19 全部未解释（A720 照常执行，STXR 那条的“其余机器”一侧不适用于它）",
      g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both, g)
g = run("s9b", "faults", base6, profiles=pq)
check("S9b 同上，对拍里没有 A720：17 改由 qemu-stxr-unaligned 解释，其余五条未解释", g["rc"] == 1
      and g["unex"] == LSE - {17} and g["expl"] == {8, 10, 17} and g["entries"][17] == "qemu-stxr-unaligned", g)

d = workdir("a720_stxr_only")
p = patch(os.path.join(d, A720 + ".bin"), trial("faults", A720), copy_from={17: res("faults", "zgc-9079")})
g = run("s14", "faults", base6 + [(A720, p)])
check("S14 只有 STXR 这一条上 A720 报了对齐故障：不能被 qemu-stxr-unaligned 当成正常现象，case 17 未解释", g["rc"] == 1
      and g["unex"] == {17} and g["expl"] == both | (LSE - {17}), g)
check("S14 报告写明“这一侧只适用于没有 FEAT_LSE2 的机器”", "rep" in g and "只适用于有 FEAT_LSE2" not in g["rep"]
      and "只适用于没有 FEAT_LSE2 的机器" in g["rep"] and "cortex-a720-9247 有 FEAT_LSE2" in g["rep"], g)

r2 = load_wl(WL)
r2[0]["case"] = [1]
wq = os.path.join(W, "wl_udf_case1.jsonl")
save_wl(wq, r2)
g = run("s12", "b01", [(m, res("b01", m)) for m in REAL + [QEMU]], whitelist=wq)
check("S12 UDF 条目加了 case: [1]：只有 case 1 被解释，0、2 未解释", g["rc"] == 1 and g["expl"] == {1} and g["unex"] == {0, 2}, g)

r2 = load_wl(WL)
next(r for r in r2 if r["id"] == LSE_ENTRY)["what"] = ["CAS"]
wq = os.path.join(W, "wl_what_cas.jsonl")
save_wl(wq, r2)
g = run("s13", "faults", with_a720, whitelist=wq)
check("S13 LSE2 条目加了 what: [\"CAS\"]：只有 case 15 被它解释", g["rc"] == 1 and g["unex"] == LSE - {15} and g["entries"][15] == LSE_ENTRY, g)

# ---------------- 治理字段与 sem 筛选（任务六 3.1）
rows = load_wl(WL)
check("S15 白名单每条都有 rule_type / status / version_scope，取值在规定的范围里",
      all(r["rule_type"] in ("feature_rule", "machine_exception") and r["status"] in ("expected", "known_bug", "pending_spec")
          and r["version_scope"] for r in rows), {"取值": [(r["id"], r.get("rule_type"), r.get("status"), r.get("version_scope")) for r in rows]})
lse_row = next(r for r in rows if r["id"] == LSE_ENTRY)
check("S15a LSE2 条目是 feature_rule、按特性分两侧、版本范围 all，用 sem.mem_class 筛三类访存而不再列助记符",
      lse_row["rule_type"] == "feature_rule" and "by" in lse_row["sides"] and lse_row["version_scope"] == "all"
      and set(lse_row["sem"]["mem_class"]) == {"atomic", "exclusive", "acq_rel"} and "mnemonic" not in lse_row, lse_row)
g = run("s15b_table", "faults", with_a720)
check("S15b 报告的白名单表列出性质、状态、版本范围", g["rc"] == 0 and all(
    s in g["rep"] for s in ("`feature_rule`（纯架构 / 能力差异", "`machine_exception`（模拟器 bug", "`known_bug`（已知缺陷）",
                            "`pending_spec`（规范没有明文，待查）", "| expected | qemu <= 9.2.1 |", "| known_bug | qemu <= 9.2.1 |",
                            "| pending_spec | qemu <= 9.2.1 |", "mem_class 是 atomic / exclusive / acq_rel")), g)

r2 = load_wl(WL)
next(r for r in r2 if r["id"] == LSE_ENTRY)["sem"] = {"mem_class": ["atomic"]}
wq = os.path.join(W, "wl_sem_atomic.jsonl")
save_wl(wq, r2)
g = run("s15c", "faults", with_a720, whitelist=wq)
check("S15c sem 收窄成只要 atomic：14（LDADD）、15（CAS）照常解释，16–19 未解释",
      g["rc"] == 1 and g["unex"] == LSE - {14, 15} and g["expl"] == both | {14, 15}, g)
r2 = load_wl(WL)
next(r for r in r2 if r["id"] == LSE_ENTRY)["sem"] = {"affected_by_lse2": True}       # 单值的写法
wq = os.path.join(W, "wl_sem_affected.jsonl")
save_wl(wq, r2)
g = run("s15d", "faults", with_a720, whitelist=wq)
check("S15d sem 换成 affected_by_lse2 = true（单值）：14–19 照常解释", g["rc"] == 0 and g["expl"] == both | LSE, g)
r2 = load_wl(WL)
next(r for r in r2 if r["id"] == LSE_ENTRY)["sem"] = {"mem_class": ["pair_load"]}     # sidecar 里取值对不上的
wq = os.path.join(W, "wl_sem_wrong.jsonl")
save_wl(wq, r2)
g = run("s15e", "faults", with_a720, whitelist=wq)
check("S15e sem 换成与这六条无关的 mem_class：一条都命中不了，14–19 全部未解释", g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both, g)
g = run("s15f", "faults", with_a720, semantics=os.path.join(W, "no_such_sidecar.jsonl"))
check("S15f 白名单里有带 sem 的条目、sidecar 却不存在：直接报错，不会让这些条目悄悄失效",
      g["rc"] == 1 and "rep" not in g and "sidecar" in g["out"] and "sem" in g["out"], g)

q = qemu_copy("q_ver_921", res("faults", QEMU), MAX_LOG.replace("version X", "version 9.2.1"))
g = run("s16_scope_in", "faults", base6 + [(QEMU, q)])
check("S16 QEMU 9.2.1 在各条目的 version_scope（qemu <= 9.2.1）之内：报告里没有“超出了范围”的注意", g["rc"] == 0 and "超出了范围" not in g["rep"], g)
q = qemu_copy("q_ver_1000", res("faults", QEMU), MAX_LOG.replace("version X", "version 10.0.0"))
g = run("s16b_scope_out", "faults", base6 + [(QEMU, q)])
check("S16b QEMU 10.0.0 超出点名它的条目的 version_scope：照常对拍（退出码 0，8 条分歧照常解释），报告里给出注意",
      g["rc"] == 0 and g["expl"] == both | LSE and g["agree"] == 15 and "超出了范围" in g["rep"]
      and "qemu-stxr-unaligned" in g["rep"].split("超出了范围", 1)[1], g)

# ---------------- 写坏了：必须直接报错
def udf():                                       # 每次要一份新的拷贝（有的场景要往里塞两行）
    return next(r for r in load_wl(WL) if r["id"] == "udf-si-code")


def lse():
    return next(r for r in load_wl(WL) if r["id"] == LSE_ENTRY)


def stxr():
    return json.loads(json.dumps(next(r for r in load_wl(WL) if r["id"] == "qemu-stxr-unaligned")), object_pairs_hook=OrderedDict)


bad = []
bad.append(("旧写法（machine + field）", [OrderedDict(id="x", machine=QEMU, field=["*"], reason="r", evidence="e")]))
r = udf(); r["sides"]["listed"]["fault_addr"] = 0; bad.append(("预期结果里多了一个不认识的键", [r]))
r = udf(); r["sides"]["listed"]["state"] = "same"; bad.append(("state 的值写错", [r]))
r = udf(); r["sides"]["by"] = "FEAT_LSE2"; bad.append(("by 与 by_machine 同时写", [r]))
r = udf(); r["machines"] = QEMU; bad.append(("条目里多了一个不认识的键", [r]))
r = lse(); del r["sides"]["no"]["pc_offset"]; bad.append(("预期结果缺 pc_offset", [r]))
r = lse(); r["sides"]["yes"]["changed"] = "x0"; r["sides"]["yes"]["state"] = "unchanged"; bad.append(("state 与 changed 同时写", [r]))
r = udf(); r["sides"]["others"]["changed"] = ["z0"]; bad.append(("changed 里有不认识的寄存器", [r]))
r = lse(); r["where"]["alignd"] = True; bad.append(("where 里多了一个不认识的键", [r]))
r = stxr(); r["sides"]["others"]["when"] = {"FEAT_LSE2": "no"}; bad.append(("when 的值不是 true / false", [r]))
r = udf(); r["case"] = "8"; bad.append(("case 写成字符串", [r]))
r = lse(); r["sides"]["yes"]["pc_offset"] = -1; bad.append(("pc_offset 是负数", [r]))
r = lse(); r["sides"]["yes"]["pc_offset"] = True; bad.append(("pc_offset 是 true", [r]))
bad.append(("两行同一个 id", [udf(), udf()]))
# 治理字段：缺失、取值不合法、性质与分侧的方式对不上、feature_rule 里出现机器或模拟器的代号、sem 写坏了
def tweak(r, **kv):
    r.update(kv)
    return r


def drop(r, key):
    del r[key]
    return r


bad.append(("缺 rule_type", [drop(udf(), "rule_type")]))
bad.append(("缺 status", [drop(lse(), "status")]))
bad.append(("缺 version_scope", [drop(lse(), "version_scope")]))
bad.append(("rule_type 的取值不认识", [tweak(udf(), rule_type="feature")]))
bad.append(("status 的取值不认识", [tweak(udf(), status="accepted")]))
bad.append(("version_scope 的写法不对", [tweak(udf(), version_scope="qemu 9.2.1")]))
bad.append(("feature_rule 却按机器分两侧", [tweak(udf(), rule_type="feature_rule")]))
bad.append(("machine_exception 却按特性分两侧", [tweak(lse(), rule_type="machine_exception")]))
bad.append(("feature_rule 的依据里出现了机器代号", [tweak(lse(), evidence="实测 cortex-a720-9247 照常执行")]))
bad.append(("feature_rule 的原因里出现了模拟器的名字", [tweak(lse(), reason="QEMU 照常执行")]))
bad.append(("sem 里有不认识的字段", [tweak(lse(), sem={"aligned": True})]))
bad.append(("sem 是空对象", [tweak(lse(), sem={})]))
bad.append(("sem 里的列表是空的", [tweak(lse(), sem={"mem_class": []})]))
bad.append(("sem 里的值是嵌套的对象", [tweak(lse(), sem={"mem_class": {"a": 1}})]))
for k, (name, rs) in enumerate(bad):
    wq = os.path.join(W, "wl_bad_%d.jsonl" % k)
    save_wl(wq, rs)
    g = run("bad_wl_%d" % k, "faults", base6, whitelist=wq)
    check("报错：%s" % name, errors(name, g, "白名单", "行"), g)

pb = os.path.join(W, "profiles_bad.json")
open(pb, "w", encoding="utf-8").write('{"_schema": 2, "zgc-9079": ')
g = run("bad_profiles", "faults", base6, profiles=pb)
check("报错：特性档案不是合法的 JSON", errors("bad_profiles", g, "特性档案", "JSON"), g)
pb = profiles_copy("profiles_bad_value.json", lambda real, emu: real["zgc-9079"]["behavior_traits"]["FEAT_LSE2"].__setitem__("value", "true"))
g = run("bad_profiles_value", "faults", base6, profiles=pb)
check("报错：档案里行为特性的 value 写成字符串", errors("bad_value", g, "zgc-9079", "FEAT_LSE2", "value"), g)
pb = profiles_copy("profiles_bad_evidence.json", lambda real, emu: real["zgc-9079"]["behavior_traits"]["FEAT_LSE2"].__setitem__("evidence", " "))
g = run("bad_profiles_evidence", "faults", base6, profiles=pb)
check("报错：档案里行为特性没有依据", errors("bad_evidence", g, "zgc-9079", "没有依据"), g)
pb = profiles_copy("profiles_unknown.json", lambda real, emu: real["zgc-9079"]["behavior_traits"]["FEAT_LSE2"].__setitem__("value", None))
g = run("unknown_trait", "faults", base6, profiles=pb)
check("档案里一台机器的 FEAT_LSE2 是未知（null）：不报错，但凡是按它分两侧的条目都解释不了，14–19 全部未解释，退出码 1",
      g["rc"] == 1 and g["unex"] == LSE and g["expl"] == both and "zgc-9079 的 FEAT_LSE2 取值无法判定" in g["rep"], g)

# ---------------- 没有白名单
g = run("no_wl", "faults", base6, whitelist=os.path.join(W, "does_not_exist.jsonl"))
check("没有白名单文件：8 条分歧全部未解释，退出码 1", g["rc"] == 1 and g["unex"] == both | LSE and "没有条目" in g["rep"], g)
open(os.path.join(W, "empty.jsonl"), "w").write("\n")
g = run("empty_wl", "faults", base6, whitelist=os.path.join(W, "empty.jsonl"))
check("白名单是空文件：同上", g["rc"] == 1 and g["unex"] == both | LSE, g)

shutil.rmtree(W, ignore_errors=True)
print("\n合计 %d 项：通过 %d，跳过 %d，没通过 %d" % (passed + failed + skipped, passed, skipped, failed))
sys.exit(1 if failed else 0)
