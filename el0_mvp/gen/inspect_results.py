#!/usr/bin/env python3
"""inspect_results.py —— 把一次运行的 cases.bin、cases_meta.jsonl、results.bin 对齐后汇总成 summary.md。

结果文件带文件头（执行器第 2 版起）时读出机器代号、内核、用例集哈希并核对；目录里有内存记录文件
results_mem.bin（执行器 --mem sparse / full）时读入改动过的内存字节，Store 样例给出改动前后的内容。
两者的结构都在 common/testcase.h。旧格式的结果（没有文件头、没有内存记录）照样能汇总。

summary.md 的内容：
    · 总览：用例数、模板数、各种结束方式的条数
    · top_group × 信号表
    · 非 UDF 却触发 SIGILL 的指令（完整列出）
    · SIGSEGV / SIGBUS 的原因分析（大偏移、非对齐、原子指令的对齐要求……逐条列出）
    · 状态变化统计与一致性检查
    · 5 条正常样例：整数、浮点 / SIMD、Load、Store、修改标志位，各给出寄存器执行前后的值与内存改动
    · 生成阶段的记录（gen_info.json：解码核对时重抽了多少候选、哪些样本走了退路）

故障分类规则里的信号与 si_code 是 Linux 的通用值（asm-generic/siginfo.h）。各条规则对应的现象都在
Cortex-A76 + Linux 6.6（树莓派 5，16KB 页）上实测过，见 README.md 的“故障路径实测”一节。

用法（在 el0_mvp/ 下；输入是数据文件，路径用参数传入，用 -I 隔离模式运行）：
    python3 -I gen/inspect_results.py --run runs/<machine_id>
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 信号编号与 si_code：Linux 通用值（目标机 /usr/include/asm-generic/siginfo.h 核对过）
SIGILL, SIGTRAP, SIGBUS, SIGFPE, SIGSEGV = 4, 5, 7, 8, 11
SIGNAL_NAMES = {SIGILL: "SIGILL", SIGTRAP: "SIGTRAP", SIGBUS: "SIGBUS", SIGFPE: "SIGFPE", SIGSEGV: "SIGSEGV"}
ILL_ILLOPC, TRAP_BRKPT, BUS_ADRALN, SEGV_MAPERR, SEGV_ACCERR = 1, 1, 1, 1, 2

# 结束方式的分类，顺序也是表格里的列顺序
CATS = OrderedDict([("ok", "正常结束"), ("udf", "UDF（预期中的 SIGILL）"), ("ill", "非 UDF 的 SIGILL"),
                    ("segv", "SIGSEGV"), ("bus", "SIGBUS"), ("fpe", "SIGFPE"), ("other", "其他 / 异常")])

# 地址空间布局：与 common/testcase.h 是同一组数字，load_testcase() 载入后核对
SANDBOX_ADDR, SANDBOX_SIZE, CODE_PAGE_ADDR = 0x10000000, 0x10000, 0x20000000


def load_testcase():
    """按路径载入 common/testcase.py（用 -I 运行时脚本目录不在 sys.path 里）。"""
    spec = importlib.util.spec_from_file_location("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in ("SANDBOX_ADDR", "SANDBOX_SIZE", "CODE_PAGE_ADDR"):
        assert getattr(mod, name) == globals()[name], "inspect_results.py 与 testcase.py 的 %s 不一致" % name
    return mod


def hx(v):
    return "0x%016X" % v


def hxv(v):
    """向量寄存器写成 32 位十六进制，高 64 位在前。"""
    return "%016X%016X" % (v[1], v[0])


def md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(md_cell(x) for x in row) + " |" for row in rows]
    return out


def sign_extend(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def uid_short(uid):
    return uid.split("/")[-1] if uid else ""


def asm_text(m):
    """反汇编文本：去掉 llvm-mc 附在后面的 `// …` 注释，制表符换成空格；没有反汇编文本时退回模板。"""
    text = (m.get("asm") or m.get("asm_template") or m.get("uid") or "").split("//")[0].strip()
    return text.replace("\t", " ")


def start_text(ad):
    """访问起点的可读写法：基址 + 立即数能算出确切地址；带变址寄存器的只写出基址和变址寄存器。"""
    if not ad:
        return "—"
    if ad["index"]:
        return "%s ＋变址 %s" % (hx(ad["base"]), next(iter(ad["index"])))
    return hx(ad["base"] + ad["imm"]) if ad["imm"] is not None else hx(ad["base"])


# ---------------------------------------------------------------- 读入并对齐三份文件

def load_run(run_dir, tc):
    with open(os.path.join(run_dir, "cases_meta.jsonl"), "r", encoding="utf-8") as f:
        metas = [json.loads(line) for line in f]
    cases = list(tc.iter_testcases(os.path.join(run_dir, "cases.bin")))
    res_path = os.path.join(run_dir, "results.bin")
    header, _ = tc.load_result_file(res_path)        # 有文件头时是 dict（执行器第 2 版起）；旧文件是 None
    results = list(tc.iter_results(res_path))
    if not len(metas) == len(cases) == len(results):
        sys.exit("三份文件的条数不一致：cases_meta.jsonl %d，cases.bin %d，results.bin %d（结果偏少说明没有跑完）"
                 % (len(metas), len(cases), len(results)))
    joined = []
    for i, (m, c, r) in enumerate(zip(metas, cases, results)):
        if not m["case_id"] == c["case_id"] == r["case_id"] == i:
            sys.exit("第 %d 条的 case_id 没有对齐：meta %s，cases.bin %s，results.bin %s"
                     % (i, m["case_id"], c["case_id"], r["case_id"]))
        if int(m["encoding"], 16) != c["code"][0]:
            sys.exit("第 %d 条的编码与 cases.bin 里的不一致" % i)
        joined.append(OrderedDict(m=m, c=c, r=r, mem=None))
    if header is not None:
        # 文件头里记着输入用例集的哈希：对不上就说明这份结果不是本目录的 cases.bin 跑出来的
        with open(os.path.join(run_dir, "cases.bin"), "rb") as f:
            cases_fnv = tc.fnv1a64(f.read())
        if header["cases_fnv1a64"] != cases_fnv:
            sys.exit("结果文件头里的用例集哈希 0x%016X 与本目录 cases.bin 的 0x%016X 不同：这份结果不是这份用例跑出来的"
                     % (header["cases_fnv1a64"], cases_fnv))
        if header["case_count"] != len(joined):
            sys.exit("结果文件头记了 %d 条用例，文件里实际有 %d 条记录（没跑完？）" % (header["case_count"], len(joined)))
    # 内存记录（执行器 --mem sparse / full 时写在 results_mem.bin）：与 results.bin 逐条对齐。
    # 改动字节数对不上，说明两份文件不是同一次运行写出来的，不能带着用
    mem_file = tc.mem_path(res_path)
    has_mem = os.path.exists(mem_file)
    if has_mem:
        mems = tc.memdiffs_by_case(mem_file)
        if len(mems) != len(joined):
            sys.exit("内存记录 %s 有 %d 条，results.bin 有 %d 条" % (mem_file, len(mems), len(joined)))
        bad = []
        for j in joined:
            j["mem"] = mems.get(j["r"]["case_id"])
            if j["mem"] is None:
                sys.exit("内存记录里没有 case %d" % j["r"]["case_id"])
            if not (j["mem"]["flags"] & tc.MEM_DIFF_TRUNCATED) \
                    and tc.memdiff_changed(j["c"]["mem_seed"], j["mem"]["chunks"]) != j["r"]["mem_changed_bytes"]:
                bad.append(j["r"]["case_id"])
        if bad:
            sys.exit("内存记录与 results.bin 对不上：%d 条用例的改动字节数不一致（case %s 等），两份文件可能不是同一次运行写出来的"
                     % (len(bad), "、".join(str(k) for k in bad[:10])))
    for j in joined:
        j["hdr"] = header                                  # 全部指向同一个 dict
    path = os.path.join(run_dir, "gen_info.json")
    info = None
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            info = json.load(f, object_pairs_hook=OrderedDict)
    return joined, info


def header_text(h):
    """结果文件头的一行摘要。"""
    return "机器 `%s`，内核 `%s`，执行器版本 %s，页大小 %d，开始于 %s；用例集（cases.bin）的 FNV-1a 64 `0x%016X`" % (
        h["machine_id"], h["kernel"], h["runner_version"] or "?", h["page_size"],
        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(h["started_unix"])), h["cases_fnv1a64"])


# ---------------------------------------------------------------- 结束方式与故障原因

def insn_count_of(j):
    """这条用例有几条测试指令：先看用例本身（TestCase 的 insn_count），再看元数据里记的 insn_count（gen/gen_chain.py 的多指令序列），
    都没有就按单指令算 1 条。"""
    n = (j.get("c") or {}).get("insn_count") or (j.get("m") or {}).get("insn_count") or 1
    return n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 16 else 1


def outcome(j):
    """一条用例的结束方式类别（CATS 的键）。撞上末尾的 BRK #0 且 pc_offset 正好是 4 × 指令条数才是正常结束：
    单指令是 4，多指令序列（任务七）是 4 × insn_count。"""
    m, r = j["m"], j["r"]
    if r["signo"] == SIGTRAP:
        return "ok" if r["pc_offset"] == 4 * insn_count_of(j) else "other"
    if r["signo"] == SIGILL:
        return "udf" if m["mnemonic"] == "UDF" else "ill"
    return {SIGSEGV: "segv", SIGBUS: "bus", SIGFPE: "fpe"}.get(r["signo"], "other")


def outcome_note(j):
    """类别之外需要补充说明的情况；没有就返回 None。"""
    m, r = j["m"], j["r"]
    if r["pc_offset"] == 0xFFFFFFFF:
        return "出信号时 PC 不在测试指令区内"
    if r["signo"] == SIGTRAP and r["pc_offset"] != 4 * insn_count_of(j):
        if r["pc_offset"] % 4 == 0 and 0 <= r["pc_offset"] < 4 * insn_count_of(j):
            return "没有走完整条序列：第 %d 步之后撞上了 BRK（pc_offset = %d，整条序列是 %d 步）" % (
                r["pc_offset"] // 4, r["pc_offset"], insn_count_of(j))
        return "测试指令自己就是断点指令（pc_offset = %d）" % r["pc_offset"]
    if r["signo"] == SIGILL and r["si_code"] != ILL_ILLOPC:
        return "SIGILL 的 si_code = %d（不是 ILL_ILLOPC）" % r["si_code"]
    if r["signo"] == SIGTRAP and r["si_code"] != TRAP_BRKPT:
        return "SIGTRAP 的 si_code = %d（不是 TRAP_BRKPT）" % r["si_code"]
    return None


def x_changed(j):
    return [k for k in j["m"]["regs"] if k[0] == "x" and j["r"]["out_x"][int(k[1:])] != j["c"]["init_x"][int(k[1:])]]


def v_changed(j):
    return [k for k in j["m"]["regs"] if k[0] == "v" and j["r"]["out_v"][int(k[1:])] != j["c"]["init_v"][int(k[1:])]]


def addressing(j):
    """访存信息：基址寄存器及其值、立即数偏移、变址寄存器及其值、回写形式。只从 meta 与反汇编文本里读，
    不涉及指令语义。地址部分写成 `[xN]` 或 `[xN, #imm]` 时立即数是确切数字（前者为 0），其他写法是 None；
    writeback 是紧跟在 `]` 后面的部分（`!` 是前变址，`, #imm` / `, xN` 是后变址），没有就是 None。"""
    base = j["m"].get("mem_base") or {}
    if len(base) != 1:
        return None
    (reg, _), = base.items()
    hit = re.search(r"\[%s\b(?:, #(-?\d+))?\](!|, [^\]]+)?" % reg, asm_text(j["m"]))
    index = OrderedDict((k, int(v, 16)) for k, v in (j["m"].get("mem_index") or {}).items())
    return {"reg": reg, "base": j["c"]["init_x"][int(reg[1:])],
            "imm": (int(hit.group(1)) if hit.group(1) is not None else 0) if hit else None,
            "writeback": hit.group(2) if hit else None, "index": index}


def shift_text(shift):
    return "左移 %d 位" % shift if shift else "不移位"


def offset_explain(fa, ad):
    """大偏移是怎么来的：拿基址与变址 / 立即数去凑出错地址，凑得到就说明白，凑不到就照实说差了多少。"""
    if not ad:
        return ""
    base = ad["base"]
    if not SANDBOX_ADDR <= base < SANDBOX_ADDR + SANDBOX_SIZE:
        return "基址寄存器本身指向沙箱之外（%s）" % hx(base)
    if ad["index"]:
        (ireg, val), = ad["index"].items()
        for shift in range(5):
            if base + ((val & 0xFFFFFFFF) << shift) == fa:
                if val < 1 << 31:
                    return "基址 %s + 变址寄存器 %s %s" % (hx(base), ireg, shift_text(shift))
                return "基址 %s + 变址寄存器 %s 只取低 32 位无符号数%s%s" % (
                    hx(base), ireg, "，再左移 %d 位" % shift if shift else "",
                    "（寄存器里是负数，于是变成很大的正偏移）" if val >> 63 else "")
        if val >> 63 and any(base + ((val - (1 << 64)) << s) == fa for s in range(5)):
            return "基址 %s + 变址寄存器 %s（负数）" % (hx(base), ireg)
    elif ad["imm"] is not None and base + ad["imm"] == fa:
        return "基址 %s + 立即数偏移 %d，越过了沙箱和沙箱后面的护栏页" % (hx(base), ad["imm"])
    return "出错地址与基址 %s 相差 %#x" % (hx(base), fa - base)


def fault_cause(j):
    """SIGSEGV / SIGBUS 的原因。返回 (原因类别, 这条用例的具体说明)。"""
    m, r, ad = j["m"], j["r"], addressing(j)
    fa, code = r["fault_addr"], r["si_code"]
    lo, hi = SANDBOX_ADDR, SANDBOX_ADDR + SANDBOX_SIZE
    if r["signo"] == SIGBUS:
        if code == BUS_ADRALN:
            if m["sem"]["is_atomic"]:
                return "对齐错误：原子 / 独占 / acquire-release 指令要求自然对齐", "地址 %#x 没有按访问宽度对齐" % fa
            return "对齐错误", "地址 %#x 没有对齐" % fa
        return "SIGBUS（si_code = %d）" % code, ""
    if code == SEGV_ACCERR:                       # 地址已经映射，但没有权限：护栏页、只读的代码页
        if CODE_PAGE_ADDR <= fa < CODE_PAGE_ADDR + 0x10000:
            return "访问只读可执行的代码页", "代码页只有读和执行权限，写入被拒绝"
        if lo <= fa < hi:
            return "沙箱内部（不应出现）", "沙箱是可读写的，请检查映射"
        inside = ad is not None and lo <= ad["base"] < hi
        if hi <= fa < hi + 0x10000:
            if inside and ad["imm"] is not None and not ad["index"] and ad["base"] + ad["imm"] < hi:
                return "访问跨过沙箱末尾（护栏页）", "访问起点 %s 在沙箱内，后半段落进了护栏页" % hx(ad["base"] + ad["imm"])
            return "偏移越界（护栏页）", "地址落在沙箱末尾之后紧邻的护栏页"
        if lo - 0x10000 <= fa < lo:
            return "偏移越界（护栏页）", "地址落在沙箱起点之前紧邻的护栏页"
        return "其他已映射但无权限的地址", ""
    if code == SEGV_MAPERR:                       # 地址没有映射：多半是偏移太大
        return "大偏移（地址没有映射）", offset_explain(fa, ad)
    return "SIGSEGV（si_code = %d）" % code, ""


FAULT_RULES = [
    "SIGBUS + si_code 1（BUS_ADRALN）：对齐错误。普通 load / store 在 AArch64 Linux 上允许非对齐；"
    "原子指令（CAS、SWP、LDADD、LDSET 一类）、独占访问（LDXR / STXR）、acquire-release（LDAR / STLR / LDAPR）"
    "要求按访问宽度自然对齐，否则出错，且出错地址就是那条没有对齐的访问地址。",
    "SIGSEGV + si_code 2（SEGV_ACCERR）：地址已经映射但没有权限。沙箱前后各有一页 PROT_NONE 的护栏页，"
    "代码页只读可执行。一次访问跨越沙箱末尾时，出错地址是落进护栏页的那一页的地址，而不是访问的起点。",
    "SIGSEGV + si_code 1（SEGV_MAPERR）：地址没有映射，也就是偏移大到越过了沙箱和护栏页："
    "比例立即数偏移、变址寄存器的大数值，或者 32 位变址寄存器里存着负数、按无符号数扩展再移位。",
]


# ---------------------------------------------------------------- 5 条样例

def is_ldst(j, prefix):
    return asm_text(j["m"]).split()[0].startswith(prefix)


def simple_addr(j):
    """只用“基址寄存器 + 立即数”寻址：没有变址寄存器，也不回写基址寄存器。"""
    ad = addressing(j)
    return ad is not None and ad["imm"] is not None and not ad["index"] and ad["writeback"] is None


def data_changed(j):
    """除基址寄存器之外，执行前后发生变化的 X / V 寄存器。"""
    base = set(j["m"].get("mem_base") or {})
    return [k for k in x_changed(j) + v_changed(j) if k not in base]


# 5 条样例的类别：(标题, 入选条件, “更典型”的偏向)。偏向只决定同类里挑哪一条，不影响入选。
SAMPLES = [
    ("整数", lambda j: not j["m"]["sem"]["uses_fp_simd"] and j["m"]["top_group"] in ("dpimm", "dpreg")
        and len(x_changed(j)) == 1 and not j["r"]["mem_changed_bytes"],
     lambda j: not j["m"]["sem"]["touches_flags"]),                       # 偏向不改标志位的，寄存器前后对照更干净
    ("浮点 / SIMD", lambda j: j["m"]["top_group"] == "simd_dp" and not j["m"].get("mem_base")
        and len(v_changed(j)) == 1 and not j["r"]["mem_changed_bytes"],
     lambda j: asm_text(j["m"]).startswith("f")),                          # 偏向浮点运算，而不是整数 SIMD 运算
    ("Load", lambda j: is_ldst(j, "ld") and simple_addr(j) and not j["r"]["mem_changed_bytes"]
        and len(data_changed(j)) == 1 and not j["m"]["sem"]["is_atomic"],
     lambda j: data_changed(j)[0][0] == "x" and asm_text(j["m"]).startswith("ldr ")),   # 偏向读进 X 寄存器的 LDR
    ("Store", lambda j: is_ldst(j, "st") and simple_addr(j) and j["r"]["mem_changed_bytes"] > 0
        and not j["m"]["sem"]["is_atomic"],
     lambda j: asm_text(j["m"]).startswith("str ") and j["r"]["mem_changed_bytes"] == 8),
    ("修改标志位", lambda j: j["r"]["out_nzcv"] != j["c"]["init_nzcv"],
     lambda j: j["m"]["sem"]["touches_flags"]),
]


def pick_sample(joined, cond, typical):
    """按固定规则挑一条样例：先满足类别条件 cond，再偏向 typical 为真的，最后取 case_id 最小的。"""
    pool = [j for j in joined if j["m"]["kind"] == "pool" and cond(j)]
    return min(pool, key=lambda j: (not typical(j), j["m"]["case_id"])) if pool else None


def load_check(image, off, value):
    """读进寄存器的值与初始镜像里从 off 开始的整字节对不对得上。"""
    for k in (1, 2, 4, 8, 16):
        if off + k > len(image):
            break
        raw = int.from_bytes(image[off:off + k], "little")
        if raw == value:
            return "与初始镜像该处起 %d 字节（小端）完全一致" % k
        if k < 16 and sign_extend(raw, 8 * k) == value:
            return "与初始镜像该处起 %d 字节（小端，符号扩展到 64 位）一致" % k
    return "与初始镜像该处的整字节都对不上（可能只写了寄存器的一部分）"


def render_sample(title, j, tc):
    m, c, r = j["m"], j["c"], j["r"]
    L = ["### %s：`%s`" % (title, md_cell(asm_text(m))), "",
         "case %d，编码 `%s`，模板 `%s`。" % (m["case_id"], m["encoding"], uid_short(m["uid"])), ""]
    rows = []
    for name in m["regs"]:
        n = int(name[1:])
        if name[0] == "x":
            before, after = hx(c["init_x"][n]), hx(r["out_x"][n])
        else:
            before, after = hxv(c["init_v"][n]), hxv(r["out_v"][n])
        rows.append((name, before, after, "变了" if before != after else ""))
    if r["out_sp"] != c["init_sp"]:
        rows.append(("sp", hx(c["init_sp"]), hx(r["out_sp"]), "变了"))
    rows.append(("NZCV", "%08X" % (c["init_nzcv"] >> 28), "%08X" % (r["out_nzcv"] >> 28),
                 "变了" if r["out_nzcv"] != c["init_nzcv"] else ""))
    rows.append(("FPSR", "%08X" % c["init_fpsr"], "%08X" % r["out_fpsr"], "变了" if r["out_fpsr"] != c["init_fpsr"] else ""))
    L += table(["寄存器 / 状态", "执行前", "执行后", "变化"], rows)

    ad = addressing(j)
    image = None
    if ad:
        start = ad["base"] + (ad["imm"] or 0)
        L += ["", "- 访存地址：基址 %s = %s%s = %s（沙箱内偏移 %#x）"
              % (ad["reg"], hx(ad["base"]), " + %d" % ad["imm"] if ad["imm"] else "",
                 hx(start), start - SANDBOX_ADDR)]
        if ad["writeback"]:
            L.append("- 这条指令之后还把基址寄存器回写：`%s`" % ad["writeback"].lstrip(", "))
        image = tc.sandbox_image(c["mem_seed"])
        off = start - SANDBOX_ADDR
        if 0 <= off + 16 <= len(image):
            L.append("- 初始镜像里从该地址起的 16 字节（按地址从低到高）：`%s`" % image[off:off + 16].hex().upper())
            dst = data_changed(j)
            if title == "Load" and dst and dst[0][0] == "x":
                L.append("- 核对：%s 执行后的值 %s" % (dst[0], load_check(image, off, r["out_x"][int(dst[0][1:])])))
    if not ad:                                     # 没有列过访存信息时，与上面的表格空一行
        L.append("")
    L += ["- 沙箱改动了 **%d** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0x%016X`。"
          % (r["mem_changed_bytes"], r["out_mem_hash"])]
    mem = j["mem"]
    if mem and mem["chunks"]:
        if image is None:
            image = tc.sandbox_image(c["mem_seed"])
        L.append("- 改动前后的字节（来自 `results_mem.bin`，偏移相对沙箱起点，按地址从低到高）：")
        for off, data in mem["chunks"][:4]:
            L.append("  - 沙箱 + %#x，长 %d：执行前 `%s`，执行后 `%s`" % (off, len(data), image[off:off + len(data)].hex().upper(),
                                                                      data.hex().upper()))
        if len(mem["chunks"]) > 4:
            L.append("  - 另有 %d 块，见 `gen/show_case.py --case %d`" % (len(mem["chunks"]) - 4, r["case_id"]))
    L.append("")
    return L


# ---------------------------------------------------------------- 汇总

def render_summary(joined, info, machine, tc):
    pool = [j for j in joined if j["m"]["kind"] == "pool"]
    neg = [j for j in joined if j["m"]["kind"] != "pool"]
    cat = {id(j): outcome(j) for j in joined}
    counts = Counter(cat.values())
    L = ["# 单指令执行汇总：`%s`" % machine, "",
         "由 `gen/inspect_results.py` 生成，数字全部来自 `cases.bin`、`cases_meta.jsonl`、`results.bin` 三份文件的逐条比对。", "",
         "## 一、总览", ""]
    L += table(["项目", "数值"], [
        ("用例总数", len(joined)),
        ("其中：指令池样本", "%d 条样本，来自 %d 条模板" % (len(pool), len({j["m"]["uid"] for j in pool}))),
        ("其中：显式负向用例（UDF #0）", sum(1 for j in neg if j["m"]["kind"] == "negative")),
        ("其中：显式故障用例（gen/fault_cases.py）", sum(1 for j in neg if j["m"]["kind"] == "fault")),
        ("执行的指令", "每条用例 1 条指令，之后紧跟 BRK #0"),
        ("初始状态", "FPCR = %s，SP = %s，基址寄存器 = 沙箱 + 0x8000" % (hx(tc.INIT_FPCR), hx(SANDBOX_ADDR + 0xC000))),
        ("结果文件头", header_text(joined[0]["hdr"]) if joined[0]["hdr"] else "无（执行器第 1 版写的结果文件）"),
        ("内存记录文件", "`results_mem.bin`，改动过内存的用例 %d 条" % sum(1 for j in joined if j["mem"] and j["mem"]["chunks"])
         if joined[0]["mem"] is not None else "无（这份结果只有沙箱哈希与改动字节数）"),
    ])
    if info and info.get("templates_sha256"):
        L.append("")
        L.append("模板库 `a64_templates_v1.jsonl` 的 SHA-256：`%s`；随机种子：%s" % (info["templates_sha256"], info["seed"]))
    L += ["", "结束方式：", ""]
    L += table(["结束方式", "条数", "其中不在指令池里的用例"],
               [(name, counts[k], sum(1 for j in neg if cat[id(j)] == k)) for k, name in CATS.items() if counts[k]])
    notes = [(j, outcome_note(j)) for j in joined if outcome_note(j)]
    if notes:
        L += ["", "需要说明的条目：", ""]
        L += table(["case", "反汇编", "说明"], [(j["m"]["case_id"], j["m"]["asm"], note) for j, note in notes])
    ill = [j for j in joined if cat[id(j)] == "ill"]
    segv_bus = [j for j in joined if cat[id(j)] in ("segv", "bus")]
    L += ["", "**结论：非 UDF 却触发 SIGILL 的指令 %d 条；SIGSEGV / SIGBUS %d 条；其他异常 %d 条。**"
          % (len(ill), len(segv_bus), counts["other"] + counts["fpe"]), ""]

    # ---- top_group × 信号
    L += ["## 二、top_group × 信号", ""]
    groups = sorted({j["m"]["top_group"] for j in joined})
    rows = []
    for g in groups:
        js = [j for j in joined if j["m"]["top_group"] == g]
        c = Counter(cat[id(j)] for j in js)
        rows.append([g] + [c[k] or "" for k in CATS] + [len(js)])
    rows.append(["**合计**"] + [counts[k] or "" for k in CATS] + [len(joined)])
    L += table(["top_group"] + list(CATS.values()) + ["合计"], rows)

    # ---- 非 UDF 的 SIGILL
    L += ["", "## 三、非 UDF 却触发 SIGILL 的指令（完整列出）", ""]
    if ill:
        L += table(["case", "top_group", "模板", "反汇编", "编码", "模板标注可能未定义", "所需特性", "生成时的变体核对"],
                   [(j["m"]["case_id"], j["m"]["top_group"], uid_short(j["m"]["uid"]), asm_text(j["m"]), j["m"]["encoding"],
                     "是" if j["m"].get("has_decode_undef") else "否", "、".join(j["m"].get("required_features") or []) or "无",
                     "通过" if j["m"].get("shape_match") else "未通过") for j in ill])
        L.append("")
        L.append("排查建议：先看生成阶段的解码核对（第七节）里这条模板有没有抽到过解码不出的候选，"
                 "再核对该指令在本机的特性判定（probe_hw 的 ID 寄存器规则与 HWCAP）。")
    else:
        L.append("没有。%s" % ("全部 %d 条 SIGILL 都来自 UDF（显式的 UDF #0 与 UDF 模板的样本）。" % counts["udf"]
                          if counts["udf"] else "本次运行没有出现 SIGILL。"))

    # ---- SIGSEGV / SIGBUS
    L += ["", "## 四、SIGSEGV / SIGBUS 原因分析", "", "归类规则（信号与 si_code 是实测值）：", ""]
    L += ["- " + rule for rule in FAULT_RULES]
    L.append("")
    if segv_bus:
        causes = OrderedDict()
        for j in segv_bus:
            causes[fault_cause(j)[0]] = causes.get(fault_cause(j)[0], 0) + 1
        L += table(["原因", "条数"], list(causes.items()))
        L += ["", "逐条列出：", ""]
        rows = []
        for j in segv_bus:
            kind, detail = fault_cause(j)
            rows.append((j["m"]["case_id"], asm_text(j["m"]), j["m"]["encoding"], SIGNAL_NAMES.get(j["r"]["signo"]),
                         j["r"]["si_code"], hx(j["r"]["fault_addr"]), start_text(addressing(j)), kind, detail))
        L += table(["case", "反汇编", "编码", "信号", "si_code", "出错地址", "访问起点", "原因", "说明"], rows)
    else:
        L.append("本次运行没有出现 SIGSEGV / SIGBUS。生成阶段把基址寄存器统一设在沙箱正中、地址偏移取小值，"
                 "正常样本都落在沙箱内，所以这几类故障没有自然出现。上面三条规则的每一条都用 `gen/fault_cases.py` "
                 "构造的故障用例在真机上验证过，结果见同目录下的 `faults/summary.md`（没有这个目录就还没有跑过）。")
    if counts["fpe"] or counts["other"]:
        L += ["", "SIGFPE / 其他异常的条目：", ""]
        L += table(["case", "反汇编", "编码", "信号", "si_code", "pc_offset", "说明"],
                   [(j["m"]["case_id"], asm_text(j["m"]), j["m"]["encoding"], SIGNAL_NAMES.get(j["r"]["signo"], j["r"]["signo"]),
                     j["r"]["si_code"], j["r"]["pc_offset"], outcome_note(j) or "") for j in joined
                    if cat[id(j)] in ("fpe", "other")])

    # ---- 状态变化统计
    L += ["", "## 五、状态变化统计", ""]
    if pool:
        def n(cond):
            return sum(1 for j in pool if cond(j))
        changed = [j["r"]["mem_changed_bytes"] for j in pool]
        fpsr = n(lambda j: j["r"]["out_fpsr"] != j["c"]["init_fpsr"])
        L += table(["项目（只统计指令池样本）", "用例数", "备注"], [
            ("沙箱内存有改动", n(lambda j: j["r"]["mem_changed_bytes"] > 0),
             "改动字节合计 %d，单条最多 %d" % (sum(changed), max(changed))),
            ("指令用到的 X 寄存器有变化", n(x_changed), ""),
            ("指令用到的 V 寄存器有变化", n(v_changed), ""),
            ("SP 有变化", n(lambda j: j["r"]["out_sp"] != j["c"]["init_sp"]), ""),
            ("NZCV 有变化", n(lambda j: j["r"]["out_nzcv"] != j["c"]["init_nzcv"]), ""),
            ("FPSR 有变化", fpsr, "浮点运算设置了异常标志位" if fpsr else ""),
            ("FPCR 有变化", n(lambda j: j["r"]["out_fpcr"] != j["c"]["init_fpcr"]), ""),
        ])
        L.append("")
    else:
        L += ["这次运行里没有指令池样本，跳过统计。", ""]

    # 一致性检查：对全部用例做
    def failing(cond):
        return [j["m"]["case_id"] for j in joined if cond(j)]
    bad = {
        "FPCR 保持初始值（指令池里没有写 FPCR 的指令）": failing(lambda j: j["r"]["out_fpcr"] != j["c"]["init_fpcr"]),
        "每次都从信号现场读到了 FPSIMD 记录（读出的 FPCR 不是 0）": failing(lambda j: j["r"]["out_fpcr"] == 0),
        "出信号时 PC 在测试指令区内": failing(lambda j: j["r"]["pc_offset"] == 0xFFFFFFFF),
    }
    if joined[0]["hdr"]:
        bad["结果文件头里的机器代号与这次汇总的机器代号（%s）一致" % machine] = \
            failing(lambda j: j["hdr"]["machine_id"] != machine)
    if joined[0]["mem"] is not None:
        bad["内存记录（results_mem.bin）与 results.bin 逐条对齐，改动字节数一致"] = []      # 载入时核对过，不一致会直接退出
    L += table(["检查项（全部用例）", "结果"],
               [(name, "全部 %d 条通过" % len(joined) if not ids else "%d 条不通过：%s" % (
                   len(ids), "、".join(str(i) for i in ids[:20]) + ("…" if len(ids) > 20 else "")))
                for name, ids in bad.items()])
    L.append("")

    # ---- 5 条样例
    L += ["## 六、5 条正常样例", "",
          "挑选规则固定（先满足类别条件，再偏向更典型的，最后取 case_id 最小的），同一批结果每次挑出同样的样例。",
          "“执行前”取自 cases.bin，“执行后”取自 results.bin；X 寄存器按 64 位显示，V 寄存器按 128 位显示、高 64 位在前。", ""]
    for title, cond, typical in SAMPLES:
        j = pick_sample(joined, cond, typical)
        L += render_sample(title, j, tc) if j else ["### %s" % title, "", "没有符合条件的样例。", ""]

    # ---- 生成阶段的记录
    L += ["## 七、生成阶段的记录（来自 gen_info.json）", ""]
    if info and info.get("llvm"):
        rej = info["llvm_rejected"]
        L += ["解码核对工具：%s（`%s`）。候选编码先满足模板自身的约束，再交给 llvm-mc 反汇编：解码不出、"
              "或解出来不是本模板这个变体的候选重抽。" % (info["llvm"]["version"], info["llvm"]["cmd"]), ""]
        L += table(["项目", "数值"], [
            ("重抽：解码不出", "%d 个候选，涉及 %d 条模板" % (rej["undecodable"], rej["templates_hit_undecodable"])),
            ("重抽：解出来不是本模板的变体", rej["shape_mismatch"]),
            ("最终仍解码不出的样本", len(info["fallback"]["undecodable"])),
            ("最终走了退路（能解码，但 LLVM 打印的不是模板自己的助记符）的样本", len(info["fallback"]["shape_mismatch"])),
        ])
        if rej["undecodable_by_template"]:
            L += ["", "抽到过“解码不出”的候选的模板。封板的模板库只记了“可能未定义”的标志，没有记具体条件，"
                      "这些就是没写成约束的隐含条件（每条模板的两个最终样本都通过了核对）：", ""]
            L += table(["模板", "被重抽的候选数"], [(uid_short(u), k) for u, k in rej["undecodable_by_template"]])
        if info["fallback"]["shape_mismatch"]:
            L += ["", "走退路的样本：LLVM 对这些编码总是打印别名（例如把 LSLV 打印成 lsl、把 INS 打印成 mov），"
                      "试满次数也等不到模板自己的助记符。编码合法、能解码，照常上机执行：", ""]
            L += table(["模板", "编码", "LLVM 反汇编"], [(uid_short(u), w, a) for u, w, a in info["fallback"]["shape_mismatch"]])
    else:
        L.append("没有 gen_info.json，或生成时没有做解码核对。")
    L += ["", "## 八、已知局限", "",
          "- 模板库里的 `is_load` / `is_store` 等语义标记是按 XML 页面记的，覆盖同页的多种指令（例如 LD1 与 ST1 在同一页），"
          "所以样例挑选时区分 load 与 store 用的是反汇编出来的助记符。",
          "- 执行器第 1 版写的结果文件没有文件头，也没有内存记录（`results_mem.bin`），对这样的旧结果 Store 样例只能给出"
          "改动字节数，给不出改后的字节；第 2 版起的结果给出改动前后的字节。",
          "- 单条指令只取 2 个样本，寄存器与立即数是随机的，样本覆盖不到一条指令的全部取值空间。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="运行目录 runs/<machine_id>")
    ap.add_argument("--machine", default=None, help="写进标题的机器代号，默认取目录名")
    args = ap.parse_args()
    tc = load_testcase()
    joined, info = load_run(args.run, tc)
    machine = args.machine or os.path.basename(os.path.normpath(args.run))
    text = render_summary(joined, info, machine, tc)
    with open(os.path.join(args.run, "summary.md"), "w", encoding="utf-8") as f:
        f.write(text)
    c = Counter(outcome(j) for j in joined)
    print("已写入 %s：%d 条用例，%s" % (os.path.join(args.run, "summary.md"), len(joined),
                                 "，".join("%s %d" % (name, c[k]) for k, name in CATS.items() if c[k])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
