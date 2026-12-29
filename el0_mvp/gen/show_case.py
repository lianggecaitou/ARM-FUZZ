"""show_case.py —— 把 runs/<machine_id>/ 里的用例翻译成人能读的文本。

    python3 -I gen/show_case.py --run runs/zgc-9079 --list                    # 清单：每条用例一行
    python3 -I gen/show_case.py --run runs/zgc-9079 --case 63                 # 第 63 条用例到底长什么样
    python3 -I gen/show_case.py --run runs/zgc-9079/faults --case 14          # 故障用例：为什么出错
    python3 -I gen/show_case.py --run runs/zgc-9079 --sample 3 --outcome bus  # 随机抽 3 条 SIGBUS 的看
    python3 -I gen/show_case.py --run runs/zgc-9079 --list --mnemonic LDADD   # 只列某个助记符的
    python3 -I gen/show_case.py --run runs/zgc-9079 --case 11 --all-regs      # 连同全部寄存器的初值

cases.bin 里只有结构体的字节，直接打开看不出内容。这个脚本把同一条用例在三份文件里的信息合起来，
按“指令 → 代码页 → 执行前 → 执行后”打印：cases_meta.jsonl 给模板与反汇编，cases.bin 给完整的初值，
results.bin 给执行后的寄存器与信号，同目录有 results_mem.bin（执行器 --mem sparse / full 写的内存记录）时
再给出改动前后的内存字节。目录里没有 results.bin 时只打印到“执行前”。
筛选参数（--mnemonic / --asm / --template / --outcome）可以叠加，对 --list 和 --sample 都有效。
"""
import argparse
import importlib.util
import json
import os
import random
import sys

sys.dont_write_bytecode = True

# 代码页布局：与 common/testcase.h 的宏、runner/runner_el0.c 的 code_page_load() 是同一组数字
CODE_PAGE_ADDR = 0x20000000
CODE_TEST_OFFSET = 8                     # 前面是 2 条序言
CODE_LIT_X16_OFFSET, CODE_LIT_X30_OFFSET = 0xFF0, 0xFF8
BRK0 = 0xD4200000

# 状态位的位置与名字：取自机读规范 Registers.json（2026-09）里 FPSR / FPCR 的 rangeset
FPSR_BITS = [(0, "IOC"), (1, "DZC"), (2, "OFC"), (3, "UFC"), (4, "IXC"), (7, "IDC"), (27, "QC")]
FPCR_BITS = [(8, "IOE"), (9, "DZE"), (10, "OFE"), (11, "UFE"), (12, "IXE"), (15, "IDE"),
             (24, "FZ"), (25, "DN"), (26, "AHP")]
RMODE = {0: "舍入到最近偶数", 1: "向正无穷舍入", 2: "向负无穷舍入", 3: "向零舍入"}
MEM_DIFF_TRUNCATED = 1                   # 内存记录的 flags：改动块超过上限（与 common/testcase.h 相同）


def ldr_literal(rt, imm19):
    """LDR（字面量）：0101 1000 imm19 Rt，与 testcase.h 的同名宏相同。"""
    return 0x58000000 | ((imm19 & 0x7FFFF) << 5) | rt


def load_inspect():
    """按路径载入同目录的 inspect_results.py（用 -I 运行时脚本目录不在 sys.path 里），复用它读文件、
    判断结束方式与故障原因的代码。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inspect_results.py")
    spec = importlib.util.spec_from_file_location("inspect_results", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.CODE_PAGE_ADDR == CODE_PAGE_ADDR, "show_case.py 与 inspect_results.py 的代码页地址不一致"
    return mod


def load(run_dir, ir):
    """读入一个运行目录。有 results.bin 就交给 inspect_results.load_run 对齐三份文件；
    没有就只读用例，做同样的对齐检查。"""
    tc = ir.load_testcase()
    if os.path.exists(os.path.join(run_dir, "results.bin")):
        return ir.load_run(run_dir, tc)
    with open(os.path.join(run_dir, "cases_meta.jsonl"), "r", encoding="utf-8") as f:
        metas = [json.loads(line) for line in f]
    cases = list(tc.iter_testcases(os.path.join(run_dir, "cases.bin")))
    if len(metas) != len(cases):
        sys.exit("两份文件的条数不一致：cases_meta.jsonl %d，cases.bin %d" % (len(metas), len(cases)))
    joined = []
    for i, (m, c) in enumerate(zip(metas, cases)):
        if not m["case_id"] == c["case_id"] == i or int(m["encoding"], 16) != c["code"][0]:
            sys.exit("第 %d 条的 case_id 或编码没有对齐" % i)
        joined.append({"m": m, "c": c, "r": None})
    return joined, None


def wanted(args, j, ir):
    m = j["m"]
    if args.mnemonic and m["mnemonic"] != args.mnemonic.upper():
        return False
    if args.asm and args.asm.lower() not in ir.asm_text(m).lower():
        return False
    if args.template and args.template.lower() not in (m.get("uid") or "").lower():
        return False
    if args.outcome and (j["r"] is None or ir.outcome(j) != args.outcome):
        return False
    return True


def set_bits(value, bits):
    return [name for start, name in bits if value >> start & 1]


def nzcv_text(v):
    return " ".join("%s=%d" % (ch, v >> (31 - i) & 1) for i, ch in enumerate("NZCV"))


def fpcr_text(v):
    known = 0b11 << 22                                       # RMode
    for start, _ in FPCR_BITS:
        known |= 1 << start
    rest = v & ~known
    return "0x%08X（置位：%s；舍入方式：%s%s）" % (
        v, "、".join(set_bits(v, FPCR_BITS)) or "无", RMODE[v >> 22 & 3],
        "；其余位 0x%X 也置位了" % rest if rest else "")


def fpsr_text(v):
    return "0x%08X（置位的标志：%s）" % (v, "、".join(set_bits(v, FPSR_BITS)) or "无")


def mem_lines(image, base, start, nbytes=64):
    """从访问起点所在的 16 字节块起，打印 nbytes 字节的初始内存；每 8 个十六进制字符是按地址从低到高的 4 个字节。"""
    off = start - base
    first = off & ~0xF
    last = min(first + nbytes, len(image))
    out = []
    for a in range(first, last, 16):
        chunk = image[a:a + 16]
        out.append("    %08X   %s" % (base + a, " ".join(chunk[k:k + 4].hex().upper() for k in (0, 4, 8, 12))))
    return out


def off_in(image, start, base, nbytes=16):
    """访问起点在镜像内、并且后面至少还有 nbytes 字节时，返回起点在镜像里的偏移；否则返回 None。"""
    off = start - base
    return off if 0 <= off and off + nbytes <= len(image) else None


def outcome_text(j, ir):
    m, c, r = j["m"], j["c"], j["r"]
    cat = ir.outcome(j)
    sig = "%s（si_code = %d）" % (ir.SIGNAL_NAMES.get(r["signo"], "信号 %d" % r["signo"]), r["si_code"])
    pc = "pc_offset = %d" % r["pc_offset"] if r["pc_offset"] != 0xFFFFFFFF else "PC 不在测试指令区内"
    if cat == "ok":
        return "%s：%s，%s。测试指令执行完，PC 停在收尾的 BRK #0 上" % (ir.CATS[cat], sig, pc)
    if cat == "udf":
        return "%s：%s，%s。测试指令本身是未定义指令，没有执行" % (ir.CATS[cat], sig, pc)
    if cat == "ill":
        return "%s：%s，%s。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行" % (
            ir.CATS[cat], sig, pc)
    if cat in ("segv", "bus"):
        return "%s，%s，出错地址 %s" % (sig, pc, ir.hx(r["fault_addr"]))
    return "%s：%s，%s" % (ir.CATS[cat], sig, pc)


def after_bytes(image, mem, off, size):
    """执行后沙箱里 [off, off + size) 的字节：初始镜像加上内存记录里的改动块。
    没有内存记录、或记录被截断时返回 None。"""
    if mem is None or mem["flags"] & MEM_DIFF_TRUNCATED:
        return None
    out = bytearray(image[off:off + size])
    for co, data in mem["chunks"]:
        for k, b in enumerate(data):
            if off <= co + k < off + size:
                out[co + k - off] = b
    return bytes(out)


def render(j, ir, tc, all_regs):
    m, c, r = j["m"], j["c"], j["r"]
    asm = ir.asm_text(m)
    n = c["insn_count"]
    lo, hi = ir.SANDBOX_ADDR, ir.SANDBOX_ADDR + ir.SANDBOX_SIZE
    L = ["=" * 78,
         "用例 %d%s" % (m["case_id"], "" if r else "（目录里没有 results.bin，只显示用例本身）"),
         "-" * 78,
         "指令      %s" % asm,
         "编码      %s" % m["encoding"]]
    if m["kind"] == "pool":
        L.append("模板      %s（样本 %s；所需特性：%s）"
                 % (m["uid"], m.get("sample"), "、".join(m.get("required_features") or []) or "无"))
    elif m["kind"] == "chain":
        L.append("来源      gen/gen_chain.py 生成的多指令依赖链：%s；模板 %s；所需特性：%s"
                 % ("、".join("%s = %s" % (k, m[k]) for k in ("mode", "seq_id", "env_profile", "env_idx") if k in m) or "多指令序列",
                    m.get("uid"), "、".join(m.get("required_features") or []) or "无"))
    elif m["kind"] == "fault":
        L.append("来源      gen/fault_cases.py 构造的故障用例：%s" % m.get("what", ""))
    else:
        L.append("来源      gen/gen_single.py 显式加入的负向用例")
    if m.get("fields"):
        L.append("位域      " + "  ".join("%s=%s" % kv for kv in m["fields"].items()))

    # 代码页：runner_el0.c 的 code_page_load() 每条用例都重写一遍
    a = CODE_PAGE_ADDR
    L += ["",
          "代码页    执行时 0x%08X 处实际的内容：" % a,
          "    %08X  %08X  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值"
          % (a, ldr_literal(16, (CODE_LIT_X16_OFFSET - 0x0) // 4)),
          "    %08X  %08X  ldr x30, 字面量池    序言：同上，取回 x30"
          % (a + 4, ldr_literal(30, (CODE_LIT_X30_OFFSET - 0x4) // 4))]
    # 多指令序列：每一步的反汇编文本跟着编码一起列（元数据的 steps 里按步记着）
    texts = [asm] if n == 1 else [str(s.get("asm") or "") for s in (m.get("steps") or [])]
    for k in range(n):
        text = texts[k] if k < len(texts) else ""
        L.append("    %08X  %08X  %s%s" % (a + CODE_TEST_OFFSET + 4 * k, c["code"][k], (text + "  ") if text else "",
                                          "← 被测指令" if n == 1 else ("← 第 %d 步%s" % (k + 1, "（锚点）" if (m.get("anchor_indices") or []) and k in m["anchor_indices"] else ""))))
    assert c["code"][n] == BRK0, "code[insn_count] 应当是 BRK #0"
    L.append("    %08X  %08X  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP"
             % (a + CODE_TEST_OFFSET + 4 * n, BRK0))
    L.append("    %08X  %016X  字面量池：init_x[16]" % (a + CODE_LIT_X16_OFFSET, c["init_x"][16]))
    L.append("    %08X  %016X  字面量池：init_x[30]" % (a + CODE_LIT_X30_OFFSET, c["init_x"][30]))

    # 执行前
    L += ["",
          "执行前    跳板起跳前灌入的状态（%s）："
          % ("全部寄存器如下" if all_regs else "只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部")]
    base, index, listed = m.get("mem_base") or {}, m.get("mem_index") or {}, m.get("regs") or {}
    names = (["x%d" % k for k in range(31)] + ["v%d" % k for k in range(32)]) if all_regs else list(listed)
    for name in names:
        k = int(name[1:])
        if name[0] == "x":
            value = c["init_x"][k]
            note = ""
            if name in base:
                note = "   访存基址" + ("，沙箱 + %#x" % (value - lo) if lo <= value < hi else "")
            elif name in index:
                note = "   变址"
            same = "" if int(listed.get(name, "0x%X" % value), 16) == value else "   （与 cases_meta.jsonl 记的不一致！）"
            L.append("    x%-2d = %s%s%s" % (k, ir.hx(value), note, same))
        else:
            value = c["init_v"][k]
            same = "" if int(listed.get(name, "%016X%016X" % (value[1], value[0])), 16) == (value[1] << 64 | value[0]) \
                else "   （与 cases_meta.jsonl 记的不一致！）"
            L.append("    v%-2d = %s%s" % (k, ir.hxv(value), same))
    if not names:
        L.append("    （这条用例没有登记操作数寄存器）")
    L.append("    sp   = %s%s" % (ir.hx(c["init_sp"]), "   沙箱 + %#x" % (c["init_sp"] - lo) if lo <= c["init_sp"] < hi else ""))
    L.append("    NZCV = %08X  %s" % (c["init_nzcv"] >> 28, nzcv_text(c["init_nzcv"])))
    L.append("    FPCR = %s" % fpcr_text(c["init_fpcr"]))
    L.append("    FPSR = %s" % fpsr_text(c["init_fpsr"]))

    # 访存：地址与那里的初始内存
    ad = ir.addressing(j)
    image, start = None, None
    if ad:
        start = ad["base"] + (ad["imm"] or 0)
        L += ["",
              "访存      %s = %s%s%s；初始内存由 mem_seed %s 展开成 64KB"
              % (ad["reg"], ir.hx(ad["base"]), " + %d" % ad["imm"] if ad["imm"] else "",
                 "，再加变址寄存器 %s" % "、".join(ad["index"]) if ad["index"] else "", ir.hx(c["mem_seed"]))]
        if lo <= start < hi:
            image = tc.sandbox_image(c["mem_seed"])
            L.append("          访问起点 %s（沙箱内偏移 %#x）%s。下面是初始内存里从起点所在的 16 字节块起的 64 字节，"
                     % (ir.hx(start), start - lo, "" if start % 16 == 0 else "，没有落在 16 字节边界上"))
            L.append("          每 8 个十六进制字符是按地址从低到高的 4 个字节：")
            L += mem_lines(image, lo, start)
        else:
            L.append("          访问起点 %s 不在沙箱内，那里没有初始内存" % ir.hx(start))
        if ad["writeback"]:
            L.append("          执行后还会把新地址回写到基址寄存器（%s）" % ad["writeback"].lstrip(", "))
    else:
        if m["kind"] == "chain":
            L.append("    沙箱内存由 mem_seed %s 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 %s）"
                     % (ir.hx(c["mem_seed"]), "、".join(base) or "没有"))
        else:
            L.append("    沙箱内存由 mem_seed %s 展开成 64KB；这条指令不访存" % ir.hx(c["mem_seed"]))
    if r is None:
        return L

    # 执行后
    mem = j.get("mem")                          # 内存记录（results_mem.bin）里这条用例的改动块；旧格式的结果没有
    L += ["", "执行后    来自 results.bin：", "    结束方式  %s" % outcome_text(j, ir)]
    xch = [k for k in range(31) if r["out_x"][k] != c["init_x"][k]]
    vch = [k for k in range(32) if r["out_v"][k] != c["init_v"][k]]
    for k in xch:
        L.append("    x%-2d   %s → %s" % (k, ir.hx(c["init_x"][k]), ir.hx(r["out_x"][k])))
    for k in vch:
        L.append("    v%-2d   %s" % (k, ir.hxv(c["init_v"][k])))
        L.append("        → %s" % ir.hxv(r["out_v"][k]))
    if r["out_sp"] != c["init_sp"]:
        L.append("    sp    %s → %s" % (ir.hx(c["init_sp"]), ir.hx(r["out_sp"])))
    if not xch and not vch and r["out_sp"] == c["init_sp"]:
        L.append("    寄存器    全部等于初值，没有变化")
    L.append("    NZCV      %s → %s%s" % (nzcv_text(c["init_nzcv"]), nzcv_text(r["out_nzcv"]),
                                        "" if r["out_nzcv"] == c["init_nzcv"] else "   变了"))
    L.append("    FPSR      置位：%s → 置位：%s" % ("、".join(set_bits(c["init_fpsr"], FPSR_BITS)) or "无",
                                                "、".join(set_bits(r["out_fpsr"], FPSR_BITS)) or "无"))
    if r["out_fpcr"] != c["init_fpcr"]:
        L.append("    FPCR      %s → %s   变了" % (fpcr_text(c["init_fpcr"]), fpcr_text(r["out_fpcr"])))
    L.append("    沙箱      改动 %d 字节；执行后整块沙箱的哈希 %s%s"
             % (r["mem_changed_bytes"], ir.hx(r["out_mem_hash"]),
                "（这份结果没有内存记录文件，给不出改后的字节）" if r["mem_changed_bytes"] and mem is None else ""))
    if mem and mem["chunks"]:
        if image is None:                       # 不访存地址信息的用例（例如带回写的存储）还没有建过初始镜像
            image = tc.sandbox_image(c["mem_seed"])
        L.append("    内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：")
        for off, data in mem["chunks"][:8]:
            L.append("      沙箱 + %#06x  长 %d 字节" % (off, len(data)))
            for p in range(0, len(data), 16):
                n = min(16, len(data) - p)
                before, after = image[off + p:off + p + n].hex().upper(), data[p:p + n].hex().upper()
                L.append("        执行前 %s" % before)
                L.append("        执行后 %s%s" % (after, "" if before == after else "   变了"))
        if len(mem["chunks"]) > 8:
            L.append("      ……另有 %d 块" % (len(mem["chunks"]) - 8))
        if mem["flags"] & tc.MEM_DIFF_TRUNCATED:
            L.append("      注意：改动块超过上限，内存记录里只有前面的一部分")
    elif mem is not None:
        L.append("    内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）")
    # 读进来的值与初始内存核对（只对“基址 + 立即数”寻址、不回写的 load；多指令序列没有单一的访存起点，start 为 None）
    off = off_in(image, start, lo) if image is not None and start is not None else None
    if ir.outcome(j) == "ok" and off is not None and ir.simple_addr(j) and ir.is_ldst(j, "ld"):
        if len(xch) == 1 and not vch:
            L.append("    核对      读进 x%d 的值%s" % (xch[0], ir.load_check(image, off, r["out_x"][xch[0]])))
        elif len(vch) == 1 and not xch:
            v = r["out_v"][vch[0]]
            same = image[off:off + 8] == v[0].to_bytes(8, "little") and image[off + 8:off + 16] == v[1].to_bytes(8, "little")
            L.append("    核对      读进 v%d 的 128 位%s" % (
                vch[0], "与初始镜像该处起 16 字节完全一致" if same
                else "与初始镜像该处起的 16 字节对不上（可能只装了寄存器的一部分）"))
    # 写出去的内容（只对单个 X / W 寄存器的 str / stur）：有内存记录时，执行后该处的字节应当正是这个寄存器的低 4 / 8 字节；
    # 没有内存记录（旧格式的结果）时只能推算改动字节数，与 results.bin 记的比
    words = asm.split()
    src = words[1].rstrip(",") if len(words) > 1 and words[0] in ("str", "stur") else ""
    if ir.outcome(j) == "ok" and off is not None and ir.simple_addr(j) and not m["sem"]["is_atomic"] \
            and len(src) == 2 and src[0] in "xw" and src[1:].isdigit():
        size = 8 if src[0] == "x" else 4
        value = r["out_x"][int(src[1:])]
        old = image[off:off + size]
        new = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
        after = after_bytes(image, mem, off, size)
        if after is not None:
            L.append("    核对      写入 %s 的低 %d 字节：内存里原来是 %s，执行后是 %s；%s"
                     % (src, size, old.hex().upper(), new.hex().upper(),
                        "与内存记录里的字节逐字节一致" if after == new else "内存记录里是 %s，对不上！" % after.hex().upper()))
        else:
            n_diff = sum(a != b for a, b in zip(old, new))
            L.append("    核对      写入 %s 的低 %d 字节：内存里原来是 %s，执行后应当是 %s；不同的字节 %d 个，"
                     "results.bin 记录改动 %d 字节，%s"
                     % (src, size, old.hex().upper(), new.hex().upper(), n_diff, r["mem_changed_bytes"],
                        "一致" if n_diff == r["mem_changed_bytes"] else "不一致！"))
    if r["signo"] in (ir.SIGSEGV, ir.SIGBUS):
        cause, detail = ir.fault_cause(j)
        L.append("    原因      " + cause + ("：%s" % detail if detail else ""))
    note = ir.outcome_note(j)
    if note:
        L.append("    注意      %s" % note)
    return L


def list_line(j, ir):
    m, r = j["m"], j["r"]
    cat = ir.outcome(j) if r else None
    return "%5d  %-52s %s%s" % (m["case_id"], ir.asm_text(m), m["encoding"],
                                "" if cat in (None, "ok") else "  " + ir.CATS[cat])


def main():
    ap = argparse.ArgumentParser(description="把一个运行目录里的用例翻译成人能读的文本。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--run", required=True, help="运行目录，例如 runs/zgc-9079 或 runs/zgc-9079/faults")
    ap.add_argument("--case", type=int, action="append", metavar="N", help="看编号为 N 的用例，可以重复")
    ap.add_argument("--list", action="store_true", help="只列清单，每条用例一行")
    ap.add_argument("--sample", type=int, metavar="K", help="从筛出来的用例里随机抽 K 条看")
    ap.add_argument("--seed", type=int, default=0, help="--sample 的随机种子（默认 0）")
    ap.add_argument("--mnemonic", help="按助记符筛，不区分大小写，例如 LDADD")
    ap.add_argument("--asm", help="按反汇编文本筛（子串，不区分大小写）")
    ap.add_argument("--template", help="按模板 uid 筛（子串，不区分大小写）")
    ap.add_argument("--outcome", choices=["ok", "udf", "ill", "segv", "bus", "fpe", "other"], help="按结束方式筛")
    ap.add_argument("--all-regs", action="store_true", help="列出全部 31 个 X、32 个 V 寄存器的初值")
    args = ap.parse_args()
    if not (args.case or args.list or args.sample):
        ap.error("请用 --case / --list / --sample 指定要看的用例")
    ir = load_inspect()
    tc = ir.load_testcase()
    joined, _ = load(args.run, ir)
    sel = [j for j in joined if wanted(args, j, ir)]
    if args.case:
        by_id = {j["m"]["case_id"]: j for j in joined}
        try:
            sel = [by_id[k] for k in args.case]
        except KeyError as e:
            sys.exit("没有编号为 %d 的用例（这个目录里共 %d 条，编号 0 到 %d）" % (e.args[0], len(joined), len(joined) - 1))
    if not sel:
        sys.exit("没有符合筛选条件的用例")
    if args.list:
        for j in sel:
            print(list_line(j, ir))
        return
    pool = random.Random(args.seed).sample(sel, args.sample) if args.sample else sel
    for j in pool:
        print("\n".join(render(j, ir, tc, args.all_regs)))


if __name__ == "__main__":
    main()
