#!/usr/bin/env python3
"""fault_cases.py —— 生成 23 条硬编码的故障用例，用来在真机上验证故障采集通路与 summary.md 的故障分类规则。

正式用例集（gen_single.py gen）里基址寄存器统一设在沙箱正中、偏移取小值，正常样本不会出 SIGSEGV / SIGBUS，
所以那部分通路要靠这里的用例单独验证。这些用例不在指令池里，与正式用例集分开存放，不要混进 cases.bin。

覆盖的现象（都在 Cortex-A76 + Linux 6.6 上实测过，见 README.md“故障路径实测”）：
    · 护栏页、只读代码页、访问跨过沙箱末尾            → SIGSEGV，si_code = 2（SEGV_ACCERR）
    · 未映射地址：大立即数偏移、大的变址、负数 W 变址    → SIGSEGV，si_code = 1（SEGV_MAPERR）
    · 非对齐的原子 / 独占 / acquire-release 指令        → SIGBUS，si_code = 1（BUS_ADRALN）
    · 对照组：沙箱内非对齐的普通 load、LDNP、PRFM、对齐的 LDADD → 不应报错

指令编码全部由 llvm-mc 从汇编文本汇编得到，再反汇编核对一遍，不手工拼。

用法（在 el0_mvp/ 下；需要本机有 llvm-mc）：
    python3 -I gen/fault_cases.py --machine <machine_id>            # 写到 runs/<machine_id>/faults/，--list 逐条列出
    python3 -I gen/fault_cases.py --out-dir <目录>
之后在目标机上：./runner_el0 --in runs/<machine_id>/faults/cases.bin --out runs/<machine_id>/faults/results.bin
再回到生成机：python3 -I gen/inspect_results.py --run runs/<machine_id>/faults
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (说明, 汇编文本, X20 的取值, 额外的寄存器初值, 是否原子 / 独占 / acquire-release 类)
# X20 的取值：`+0x…` / `-0x…` 是相对沙箱起点的偏移；far、0、code_page 是三个固定地址
CASES = [
    ("护栏页：沙箱末尾之后", "ldr x0, [x20]", "+0x10000", {}, False),
    ("护栏页：沙箱起点之前", "ldr x0, [x20]", "-8", {}, False),
    ("基址指向远处未映射地址", "ldr x0, [x20]", "far", {}, False),
    ("基址是空指针", "ldr x0, [x20]", "0", {}, False),
    ("变址寄存器的大数值", "ldr x0, [x20, x21]", "+0x8000", {21: 0x40000000}, False),
    ("负数 W 变址寄存器按无符号数扩展后左移 2 位", "ldr w0, [x20, w21, uxtw #2]", "+0x8000", {21: "all_ones"}, False),
    ("负数 W 变址寄存器按无符号数扩展", "ldr w0, [x20, w21, uxtw]", "+0x8000", {21: "-100"}, False),
    ("128 位读跨过沙箱末尾", "ldr q0, [x20]", "+0xFFF8", {}, False),
    ("128 位写跨过沙箱末尾", "str q0, [x20]", "+0xFFF8", {}, False),
    ("写只读可执行的代码页", "str x0, [x20]", "code_page", {}, False),
    ("LD1 跨过沙箱末尾", "ld1 {v0.16b}, [x20]", "+0xFFF8", {}, False),
    ("对照组：预取未映射地址，不应报错", "prfm pldl1keep, [x20]", "far", {}, False),
    ("对照组：沙箱内非对齐的 64 位读，不应报错", "ldur x0, [x20, #4]", "+0x8000", {}, False),
    ("比例立即数偏移越过沙箱和护栏页", "ldr q0, [x20, #65520]", "+0x8000", {}, False),
    ("LDADD W 非对齐", "ldadd w0, w1, [x20]", "+0x8002", {}, True),
    ("CAS X 非对齐", "cas x0, x1, [x20]", "+0x8004", {}, True),
    ("LDXR X 非对齐", "ldxr x0, [x20]", "+0x8001", {}, True),
    ("STXR W 非对齐", "stxr w2, x0, [x20]", "+0x8002", {}, True),
    ("LDAR X 非对齐", "ldar x0, [x20]", "+0x8004", {}, True),
    ("STLR W 非对齐", "stlr w0, [x20]", "+0x8002", {}, True),
    ("CASP 非对齐 8 字节", "casp x0, x1, x2, x3, [x20]", "+0x8008", {}, True),
    ("对照组：LDNP 非对齐，不应报错", "ldnp x0, x1, [x20]", "+0x8004", {}, False),
    ("对照组：LDADD W 对齐，不应报错", "ldadd w0, w1, [x20]", "+0x8000", {}, True),
]


def load_testcase():
    spec = importlib.util.spec_from_file_location("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def assemble(lines):
    """用 llvm-mc 把汇编文本汇编成 32 位编码，再反汇编一遍核对，返回 [(编码, 反汇编文本)]。"""
    flags = ["-triple=aarch64", "-mattr=+all"]
    out = subprocess.run(["llvm-mc"] + flags + ["-show-encoding"], input="\n".join(lines) + "\n",
                         capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("llvm-mc 汇编失败：%s" % out.stderr[:400])
    words = [int("".join(b[2:] for b in reversed(re.findall(r"0x[0-9a-f]+", m))), 16)
             for m in re.findall(r"// encoding: \[([^\]]+)\]", out.stdout)]
    if len(words) != len(lines):
        sys.exit("llvm-mc 给出的编码数（%d）与汇编行数（%d）不一致" % (len(words), len(lines)))
    back = subprocess.run(["llvm-mc", "--disassemble"] + flags,
                          input="\n".join("0x%02x 0x%02x 0x%02x 0x%02x" % (w & 255, w >> 8 & 255, w >> 16 & 255, w >> 24 & 255)
                                          for w in words) + "\n", capture_output=True, text=True)
    texts = [line.strip() for line in back.stdout.splitlines()]
    if len(texts) != len(lines):
        sys.exit("llvm-mc 反汇编出来的行数（%d）与编码数（%d）不一致" % (len(texts), len(words)))
    return list(zip(words, texts))


def base_value(kind, tc):
    if kind.startswith(("+", "-")):
        return tc.SANDBOX_ADDR + int(kind, 16)
    return {"far": 0x50000000, "0": 0, "code_page": tc.CODE_PAGE_ADDR}[kind]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--machine", default=None, help="机器代号；默认输出到 runs/<machine_id>/faults/")
    ap.add_argument("--out-dir", default=None, help="输出目录（优先于 --machine）")
    ap.add_argument("--list", action="store_true", help="逐条打印用例的汇编文本与编码")
    args = ap.parse_args()
    if args.machine is None and args.out_dir is None:
        sys.exit("请给出 --machine 或 --out-dir")
    out_dir = args.out_dir or os.path.join(EL0_MVP_DIR, "runs", args.machine, "faults")

    tc = load_testcase()
    sandbox, all_ones = tc.SANDBOX_ADDR, (1 << 64) - 1
    blobs, metas = [], []
    for i, ((name, asm, base_kind, extra, atomic), (word, text)) in enumerate(zip(CASES, assemble([c[1] for c in CASES]))):
        init_x = [0x1111111111111100 + n for n in range(31)]
        init_x[0], init_x[1], init_x[2], init_x[3], init_x[20] = (0xAAAAAAAAAAAAAAAA, 0x5555555555555555, 7,
                                                                 0x6666666666666666, base_value(base_kind, tc))
        for n, v in extra.items():
            init_x[n] = {"all_ones": all_ones, "-100": all_ones - 99}.get(v, v)
        init_v = [[0x0123456789ABCDEF, 0xFEDCBA9876543210] for _ in range(32)]
        seed = 0x123456789
        blobs.append(tc.pack_testcase(i, [word], init_x, sandbox + 0xC000, init_v, seed))
        regs, mem_base, mem_index = {}, {"x20": "0x%016X" % init_x[20]}, {}
        for n in sorted({20} | set(extra)):
            regs["x%d" % n] = "0x%016X" % init_x[n]
        if 21 in extra:
            mem_index["x21"] = "0x%016X" % init_x[21]
        writes = text.startswith(("st", "cas", "swp", "ldadd", "ldset"))
        metas.append(json.dumps({
            "case_id": i, "kind": "fault", "mnemonic": text.split()[0].upper(), "top_group": "故障用例",
            "encoding": "0x%08X" % word, "asm": text, "shape_match": True,
            "uid": "fault/%s" % name.split("：")[0], "what": name, "required_features": [], "fields": {},
            "regs": regs, "mem_base": mem_base, "mem_index": mem_index,
            "sem": {"is_load": text.startswith("ld"), "is_store": writes, "is_atomic": atomic, "has_writeback": False,
                    "touches_flags": False, "uses_fp_simd": False, "memory_access_bytes": None},
            "has_decode_undef": False, "mem_seed": "0x%016X" % seed, "init_nzcv": "0x00000000",
        }, ensure_ascii=False))
        if args.list:
            print("%2d %-34s %-36s 0x%08X  %s" % (i, name, asm, word, text.replace("\t", " ")))

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "cases.bin"), "wb") as f:
        f.write(b"".join(blobs))
    with open(os.path.join(out_dir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join(metas) + "\n")
    print("已写入 %s：%d 条故障用例" % (out_dir, len(blobs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
