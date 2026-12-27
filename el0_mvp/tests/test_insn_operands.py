"""tests/test_insn_operands.py —— gen/insn_utils.py 里操作数 / 寻址形式 / 访问字节数那一段的回归测试
（纯离线，只读模板库、sidecar 和 cross_campaigns/all7_smoke 里已有的用例）。

    python3 -I tests/test_insn_operands.py

  · operands()：全部 1113 条在桶里的模板都能定位，每个逻辑寄存器恰好对应一个操作数；
    与 all7_smoke 里 2226 条样本的 llvm-mc 反汇编文本逐个对齐（个数、类型、顺序）；
  · nonreg_fields()：寄存器位域与非寄存器位域正好把 bitfields[] 分完；
  · addressing() / offset_bytes()：各寻址形式的分布与独立写的一套正则一致；样本里立即数的字节数与 llvm-mc 打印的数字相同；
  · reg_tokens() / ldst_bytes()：按场景核对；LDn / STn 一族的确切访问字节数与元素宽度一致。

有检查没通过时退出码为 1。
"""
import importlib.util
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(EL0, "..", "template_builder", "output", "a64_templates_v1.jsonl")
SIDECAR = os.path.join(EL0, "data", "instruction_semantics_v1.jsonl")
SMOKE = os.path.join(EL0, "cross_campaigns", "all7_smoke")


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


iu = load_mod("insn_utils", os.path.join(EL0, "gen", "insn_utils.py"))
rows = [json.loads(line) for line in open(TEMPLATES, encoding="utf-8")]
by_uid = {r["uid"]: r for r in rows}
sem = {}
for line in open(SIDECAR, encoding="utf-8"):
    rec = json.loads(line)
    if rec.get("kind") != "header":
        sem[rec["uid"]] = rec

samples, uids = [], set()
for name in sorted(os.listdir(SMOKE)):
    p = os.path.join(SMOKE, name, "cases_meta.jsonl")
    if os.path.isdir(os.path.join(SMOKE, name)) and os.path.exists(p) and name != "faults":
        for line in open(p, encoding="utf-8"):
            m = json.loads(line, object_pairs_hook=OrderedDict)
            if m.get("kind") == "pool":
                samples.append(m)
                uids.add(m["uid"])
union = [r for r in rows if r["uid"] in uids]                 # 保持模板库里的顺序

passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def one(uid):
    return by_uid["A64/" + uid]


def brief(op):
    return (op["kind"], op["role"], op["bitfield"]["name"], op["members"], op["arrange"], op["scalar"], op["indexed"], op["can_sp"])


# ---------------------------------------------------------------- operands()

ops_of, errors = {}, []
for r in union:
    try:
        ops_of[r["uid"]] = iu.operands(r)
    except ValueError as ex:
        errors.append(str(ex))
check("O1 operands：在桶里的 %d 条模板全部能定位" % len(union), len(union) == 1113 and not errors, errors[:3])
wrong = []
for r in union:
    main = [parts[0] for parts in iu.reg_groups(r).values()]
    got = [op["bitfield"] for op in ops_of[r["uid"]]]
    if Counter(id(b) for b in main) != Counter(id(b) for b in got):
        wrong.append((r["uid"], [b["name"] for b in main], [b["name"] for b in got]))
check("O1b operands：每个逻辑寄存器恰好对应一个操作数（寄存器列表只记一项）", not wrong, wrong[:3])

mis = []
for m in samples:
    exp = [o for o in ops_of[m["uid"]] for _ in range(o["members"])]
    got = iu.reg_tokens(m["asm"])
    if len(exp) != len(got) or any(e["kind"] != g["kind"] for e, g in zip(exp, got)):
        mis.append((m["uid"], m["asm"], len(exp), len(got)))
check("O2 operands 与 llvm-mc 反汇编文本逐个对齐：%d 条样本（在桶里的 %d 条模板）" % (len(samples), len(ops_of)),
      len(samples) == 2226 and len(ops_of) == 1113 and not mis, mis[:3])

ld1 = next(r for r in rows if r["asm_template"] == "LD1 { <Vt>.<T>, <Vt2>.<T> }, [<Xn|SP>]")
check("O3a LD1 { <Vt>, <Vt2> }：一个 SIMD 操作数占 2 个寄存器，加一个基址",
      [brief(o) for o in iu.operands(ld1)] == [("reg_simd", "t", "Rt", 2, None, None, False, False),
                                               ("reg_gpr", "n", "Rn", 1, None, None, False, True)],
      [brief(o) for o in iu.operands(ld1)])
ld4 = next(r for r in rows if r["asm_template"].startswith("LD1 { <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T>, <Vt4>.<T> }, [<Xn|SP>]"))
check("O3b LD1 四连：members 是 4", [o["members"] for o in iu.operands(ld4)] == [4, 1], [brief(o) for o in iu.operands(ld4)])
tbl = next(r for r in rows if "<Vn+2>" in r["asm_template"])
check("O3c TBL <Vn>、<Vn+1>、<Vn+2>：归成一个 3 个寄存器的列表",
      [brief(o) for o in iu.operands(tbl)] == [("reg_simd", "d", "Rd", 1, None, None, False, False),
                                               ("reg_simd", "n", "Rn", 3, "16B", None, False, False),
                                               ("reg_simd", "m", "Rm", 1, None, None, False, False)],
      [brief(o) for o in iu.operands(tbl)])
ins = one("simd_dp/asimdins/INS_asimdins_IR_r")
check("O3d INS <Vd>.<Ts>[<index>], <R><n>：<R> 是通用寄存器（看位域），第一个操作数带通道下标",
      [brief(o) for o in iu.operands(ins)] == [("reg_simd", "d", "Rd", 1, None, None, True, False),
                                               ("reg_gpr", "n", "Rn", 1, None, None, False, False)],
      [brief(o) for o in iu.operands(ins)])
cmgt = next(r for r in rows if r["asm_template"] == "CMGT D<d>, D<n>, #0")
check("O3e CMGT D<d>, D<n>：宽度字母在尖括号外的标量写法",
      [(o["scalar"], o["role"]) for o in iu.operands(cmgt)] == [("D", "d"), ("D", "n")], [brief(o) for o in iu.operands(cmgt)])
add = one("dpimm/addsub_imm/ADD_32_addsub_imm")
check("O3g ADD <Wd|WSP>, <Wn|WSP>, #<imm>：两个操作数都可以是 SP，立即数不是寄存器",
      [(o["role"], o["can_sp"], o["bitfield"]["access"]) for o in iu.operands(add)] == [("d", True, "W"), ("n", True, "R")],
      [brief(o) for o in iu.operands(add)])
prfm = next(r for r in rows if "<prfop>" in r["asm_template"] and "<Xm>" in r["asm_template"])
check("O3h PRFM [<prfop>|#<imm5>], [<Xn|SP>, <Xm>]：<prfop> 是 imm5 位域，不是通用寄存器",
      [(o["kind"], o["role"]) for o in iu.operands(prfm)] == [("reg_gpr", "n"), ("reg_gpr", "m")], [brief(o) for o in iu.operands(prfm)])
suq = next(r for r in union if r["asm_template"].startswith("SUQADD"))
check("O3f SUQADD <V><d>, <V><n>：<V> 加角色两段写法，排布随 size / Q 变",
      [(o["role"], o["scalar"], o["arrange"], o["bitfield"]["access"]) for o in iu.operands(suq)] == [("d", None, None, "RW"), ("n", None, None, "R")],
      [brief(o) for o in iu.operands(suq)])
insv = next(r for r in union if r["asm_template"].startswith("INS <Vd>.<Ts>[<index1>]"))
check("O3i INS（向量）：两个通道形式都带下标", [o["indexed"] for o in iu.operands(insv)] == [True, True], [brief(o) for o in iu.operands(insv)])
fmla = next(r for r in union if r["uid"].endswith("FMLA_asisdelem_RH_H"))
check("O3j FMLA（按元素）：<Vm>.<T>[<index>] 带下标；<Hd>、<Hn> 是半精度标量",
      [(o["scalar"], o["role"], o["indexed"]) for o in iu.operands(fmla)] == [("H", "d", False), ("H", "n", False), (None, "m", True)],
      [brief(o) for o in iu.operands(fmla)])

# ---------------------------------------------------------------- nonreg_fields()

bad = []
for r in union:
    reg = [p for parts in iu.reg_groups(r).values() for p in parts]
    nr = iu.nonreg_fields(r)
    if Counter(id(b) for b in reg + nr) != Counter(id(b) for b in r["bitfields"]) or any(b["kind"] in iu.REG_KINDS for b in nr):
        bad.append(r["uid"])
check("O4 nonreg_fields：寄存器位域与非寄存器位域正好分完 bitfields[]，没有寄存器混进来", not bad, bad[:3])
sudot = next(r for r in union if r["uid"].endswith("asimdelem/SUDOT_asimdelem_D"))
check("O4b 按元素的 SIMD 指令：M 记成 reg_simd 的（SUDOT）Rm 加 M 整体算寄存器位；M 记成 imm 的（FMLA 半精度）M 是元素下标的一位，留在非寄存器位域里",
      sorted(b["name"] for b in iu.reg_fields(sudot)) == ["M", "Rd", "Rm", "Rn"] and "M" not in [b["name"] for b in iu.nonreg_fields(sudot)]
      and [b["name"] for b in iu.nonreg_fields(fmla)] == ["H", "M", "L"] and sorted(b["name"] for b in iu.reg_fields(fmla)) == ["Rd", "Rm", "Rn"],
      ([(b["name"], b["kind"]) for b in fmla["bitfields"]], [(b["name"], b["kind"]) for b in sudot["bitfields"]]))

# ---------------------------------------------------------------- addressing() / offset_bytes()


def independent_form(r):
    """独立写的一套粗分类，只用来核对分布。"""
    a = r["asm_template"]
    if "<label>" in a and not r["mnemonic"].startswith("ADR"):
        return "literal"
    if "[<Xn|SP>" not in a:
        return None
    if re.search(r"\]\s*!", a):
        return "pre"
    if re.search(r"\]\s*,\s*#", a):
        return "post"
    if re.search(r"\]\s*,\s*<Xm>", a):
        return "regpost"
    if re.search(r"\[\s*<Xn\|SP>\s*,\s*(\[<Wm>\|)?<Xm>", a):
        return "regoff"
    if re.search(r"#<", a[a.index("[<Xn|SP>"):]):
        return "imm"
    return "base"


mine = Counter((iu.addressing(r) or {}).get("form") for r in union)
theirs = Counter(independent_form(r) for r in union)
check("O5 addressing：各寻址形式的分布与独立分类一致", mine == theirs, (dict(mine), dict(theirs)))
check("O5b addressing：base 254、imm 95、pre 34、post 66、regpost 46、regoff 7、literal 7（6 条字面量加载加 PRFM <label>）、不访存 604",
      mine == {"base": 254, "imm": 95, "pre": 34, "post": 66, "regpost": 46, "regoff": 7, "literal": 7, None: 604}, dict(mine))
adr = next(r for r in union if r["asm_template"].startswith("ADR <Xd>, <label>"))
check("O5m ADR <Xd>, <label>：只算地址，不访存，addressing 返回 None", iu.addressing(adr) is None)

str32 = one("ldst/immldst/STR_32_ldst_imm") if "ldst/immldst/STR_32_ldst_imm" in uids else \
    next(r for r in union if r["asm_template"] == "STR <Wt>, [<Xn|SP>[, #<pimm>]]")
a = iu.addressing(str32)
check("O5c STR (pimm)：imm 形式，imm12，无符号，倍数是访问字节数",
      (a["form"], a["field"]["name"], a["signed"], a["scale"]) == ("imm", "imm12", False, None)
      and iu.offset_bytes(a, 3, 4) == 12 and iu.offset_bytes(a, 0, 4) == 0, a)
ldur = next(r for r in union if r["asm_template"] == "LDUR <Xt>, [<Xn|SP>[, #<simm>]]")
a = iu.addressing(ldur)
check("O5d LDUR：imm 形式，imm9，补码，倍数 1",
      (a["form"], a["field"]["name"], a["signed"], a["scale"]) == ("imm", "imm9", True, 1)
      and iu.offset_bytes(a, 511, 8) == -1 and iu.offset_bytes(a, 256, 8) == -256 and iu.offset_bytes(a, 255, 8) == 255, a)
ldp = one("ldst/ldstpair_post/LDP_32_ldstpair_post") if "ldst/ldstpair_post/LDP_32_ldstpair_post" in uids else \
    next(r for r in union if r["asm_template"] == "LDP <Wt1>, <Wt2>, [<Xn|SP>], #<imm>")
a = iu.addressing(ldp)
check("O5e LDP 后索引：post 形式，imm7，补码，倍数 8",
      (a["form"], a["field"]["name"], a["signed"], a["pair"]) == ("post", "imm7", True, True)
      and iu.offset_bytes(a, 127, 8) == -4 and iu.offset_bytes(a, 2, 8) == 8, a)      # 32 位成对：访问 8 字节，imm7 乘 4
stp_pre = next(r for r in union if r["asm_template"] == "STP <Wt1>, <Wt2>, [<Xn|SP>, #<imm>]!")
check("O5f STP 前索引：pre 形式", iu.addressing(stp_pre)["form"] == "pre" and iu.addressing(stp_pre)["field"]["name"] == "imm7")
stp64 = next(r for r in union if r["asm_template"].startswith("STP <Xt1>, <Xt2>, [<Xn|SP>], #<imm>"))
check("O5f2 STP（64 位）后索引：访问 16 字节，imm7 乘 8", iu.addressing(stp64)["pair"] and iu.offset_bytes(iu.addressing(stp64), 3, 16) == 24)
prf = next(r for r in union if "#<pimm>" in r["asm_template"] and r["mnemonic"].startswith("PRF"))
check("O5f3 PRFM 的 imm12：固定按 8 字节缩放，不需要访问字节数", iu.addressing(prf)["scale"] == 8 and iu.offset_bytes(iu.addressing(prf), 5, None) == 40)
ld1_post = next(r for r in union if re.search(r"\], #8$", r["asm_template"]))
a = iu.addressing(ld1_post)
check("O5g LD1 { <Vt>.D }[<index>], [<Xn|SP>], #8：post 形式，写死的 8，没有位域",
      (a["form"], a["field"], a["fixed"]) == ("post", None, 8) and iu.offset_bytes(a, 0, 8) == 8, a)
ld1_reg = next(r for r in union if r["asm_template"] == "LD1 { <Vt>.<T> }, [<Xn|SP>], <Xm>")
check("O5h LD1 …, [<Xn|SP>], <Xm>：regpost 形式", iu.addressing(ld1_reg)["form"] == "regpost" and iu.addressing(ld1_reg)["field"] is None)
ldreg = next(r for r in union if re.search(r"\[<Xn\|SP>, <Xm>\[, LSL <amount>\]\]", r["asm_template"]))
check("O5i LDR (寄存器变址)：regoff 形式", iu.addressing(ldreg)["form"] == "regoff")
lit = next(r for r in union if r["asm_template"] == "LDR <Xt>, <label>")
a = iu.addressing(lit)
check("O5j LDR <label>：literal 形式，imm19，倍数 4", (a["form"], a["label"]["name"], a["scale"]) == ("literal", "imm19", 4), a)
ldadd = next(r for r in union if r["asm_template"] == "LDADD <Xs>, <Xt>, [<Xn|SP>]")
check("O5k LDADD：base 形式，没有偏移", iu.addressing(ldadd)["form"] == "base" and iu.addressing(ldadd)["field"] is None)
check("O5l ADD (immediate) 不访存：addressing 返回 None", iu.addressing(add) is None)


def llvm_offset(asm, form):
    """llvm-mc 文本里的偏移立即数（字节数）：imm / pre 在方括号里，post 在方括号后面。"""
    text = asm.split("//")[0].split(None, 1)[1]
    m = re.search(r"\[([^\]]*)\]", text)
    if form in ("imm", "pre"):
        if m.group(1).count(",") == 0:
            return 0
        return int(m.group(1).split(",")[1].strip().lstrip("#"), 0)
    return int(text[m.end():].strip().lstrip(",").strip().lstrip("#"), 0)


bad, n_off = [], 0
for m in samples:
    r = by_uid[m["uid"]]
    a = iu.addressing(r)
    if not a or not a["field"] or a["form"] not in ("imm", "pre", "post"):
        continue
    n_off += 1
    f = a["field"]
    got = iu.offset_bytes(a, m["fields"]["%s@%d" % (f["name"], f["start"])], sem[m["uid"]]["access_bytes"])
    if got != llvm_offset(m["asm"], a["form"]):
        bad.append((m["uid"], m["asm"], got, llvm_offset(m["asm"], a["form"])))
check("O6 offset_bytes：%d 条带偏移立即数的样本，字节数与 llvm-mc 打印的相同" % n_off, n_off > 300 and not bad, bad[:3])

# ---------------------------------------------------------------- reg_tokens() / ldst_bytes()

tk = lambda s: [(t["kind"][4:], t["number"], t["esize"], t["count"], t["indexed"]) for t in iu.reg_tokens(s)]
check("O7a 通用寄存器", tk("add\tw1, w2, w3") == [("gpr", 1, 4, 1, False), ("gpr", 2, 4, 1, False), ("gpr", 3, 4, 1, False)], tk("add\tw1, w2, w3"))
check("O7b #0x2a 里的 x2 不是寄存器", tk("ldr\tx0, [x1, #0x2a]") == [("gpr", 0, 8, 1, False), ("gpr", 1, 8, 1, False)], tk("ldr\tx0, [x1, #0x2a]"))
check("O7c 区间 v1.16b - v3.16b 展开成 3 个",
      tk("tbl\tv0.16b, { v1.16b - v3.16b }, v4.16b") == [("simd", 0, 1, 16, False), ("simd", 1, 1, 16, False), ("simd", 2, 1, 16, False),
                                                     ("simd", 3, 1, 16, False), ("simd", 4, 1, 16, False)],
      tk("tbl\tv0.16b, { v1.16b - v3.16b }, v4.16b"))
check("O7d sp / wzr 记 31 号", tk("stp\twzr, w2, [sp], #16") == [("gpr", 31, 4, 1, False), ("gpr", 2, 4, 1, False), ("gpr", 31, 8, 1, False)],
      tk("stp\twzr, w2, [sp], #16"))
check("O7e 排布：v0.4s 的元素是 4 字节、4 个", tk("ld1\t{ v0.4s, v1.4s }, [x2]") == [("simd", 0, 4, 4, False), ("simd", 1, 4, 4, False), ("gpr", 2, 8, 1, False)],
      tk("ld1\t{ v0.4s, v1.4s }, [x2]"))
check("O7f 通道形式 v2.s[1]", tk("fmla\tv0.4s, v1.4s, v2.s[1]")[2] == ("simd", 2, 4, 1, True), tk("fmla\tv0.4s, v1.4s, v2.s[1]"))
check("O7g 标量 d0 / h1 / q2", tk("fadd\td0, h1, q2") == [("simd", 0, 8, 1, False), ("simd", 1, 2, 1, False), ("simd", 2, 16, 1, False)], tk("fadd\td0, h1, q2"))
check("O7h 没有操作数", tk("nop") == [], tk("nop"))

bad, n_ld, nulls = [], 0, 0
for m in samples:
    if sem[m["uid"]]["mem_class"] != "simd_ldst":
        continue
    b = iu.ldst_bytes(m["asm"])
    if b is None:
        if sem[m["uid"]]["access_bytes"] is not None or not re.match(r"[ls]d[1-4]", m["asm"].split()[0]):
            continue                                      # 不是 LDn / STn 一族
        nulls += 1
        bad.append((m["asm"], None))
        continue
    n_ld += 1
    regs = [t for t in iu.reg_tokens(m["asm"]) if t["kind"] == "reg_simd"]
    per = b // len(regs)
    if b % len(regs) or per not in (1, 2, 4, 8, 16) or (regs[0]["indexed"] and per != regs[0]["esize"]) \
            or (not regs[0]["indexed"] and per != regs[0]["esize"] * regs[0]["count"]):
        bad.append((m["asm"], b))
check("O8 ldst_bytes：%d 条 LDn / STn 样本，访问字节数 = 寄存器个数 × 每个寄存器的字节数（通道形式只算一个元素）" % n_ld,
      n_ld >= 200 and nulls == 0 and not bad, bad[:3])
check("O8b 不是 LDn / STn 的文本返回 None", iu.ldst_bytes("ldr\tq0, [x1]") is None and iu.ldst_bytes("add\tx0, x1, x2") is None)

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
