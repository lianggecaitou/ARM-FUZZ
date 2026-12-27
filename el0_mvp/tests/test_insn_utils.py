"""tests/test_insn_utils.py —— gen/insn_utils.py 的回归测试（纯离线，只读模板库、sidecar 和已有的用例）。

    python3 -I tests/test_insn_utils.py

  · 约束求值器交叉核对：模板库全部 field_constraints，逐条与 gen_single.py 里的求值器在随机编码上比结果；
  · encode_with_regs / skeleton_of：全部模板，骨架 → 填寄存器 → 再取骨架，逐位域核对；拆成两个位域的寄存器一起写；
  · check_insn：各桶与各机单机体检里已有的指令池样本，policy=main 下应当全部合规——只有一处已知的例外（见 KNOWN）；
    再按场景构造编码：固定位、约束、reg_max、偶寄存器对、寄存器列表、31 号、同类寄存器撞号、暂存队列；
  · build_ir / pack_ir：中间表示的字段，打包成 888 字节，与直接调用 common/testcase.py 的 pack_testcase 逐字节相同；
  · 纯度：模块里没有文件、进程、网络相关的调用。

有检查没通过时退出码为 1。
"""
import ast
import copy
import glob
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
from collections import OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(EL0, "..", "template_builder", "output", "a64_templates_v1.jsonl")
SIDECAR = os.path.join(EL0, "data", "instruction_semantics_v1.jsonl")


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


iu = load_mod("insn_utils", os.path.join(EL0, "gen", "insn_utils.py"))
gs = load_mod("gen_single", os.path.join(EL0, "gen", "gen_single.py"))      # 只为交叉核对约束求值器
tc = load_mod("testcase", os.path.join(EL0, "common", "testcase.py"))
rows = [json.loads(line) for line in open(TEMPLATES, encoding="utf-8")]
by_uid = {r["uid"]: r for r in rows}
sem = {}
for line in open(SIDECAR, encoding="utf-8"):
    rec = json.loads(line)
    if rec.get("kind") != "header":
        sem[rec["uid"]] = rec

passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def raises(fn, *args, **kw):
    """fn 应当抛 ValueError，返回它的消息；没抛或者抛的是别的异常都算没通过（返回 None）。"""
    try:
        fn(*args, **kw)
    except ValueError as ex:
        return str(ex)
    except Exception as ex:                      # noqa
        return None
    return None


def one(uid):
    return by_uid[uid]


def base_of(t):
    enc = t["encoding"]
    return int(enc["fixed"], 16) | int(enc["soft_value"], 16)


def scatter(pos, value):
    return sum(1 << b for i, b in enumerate(pos) if value >> i & 1)


def legal_skeleton(t):
    """寄存器位域全 0、其余位满足固定位与约束的一条骨架：在非寄存器的自由位上穷举。"""
    enc = t["encoding"]
    locked = int(enc["mask"], 16) | int(enc["soft_mask"], 16)
    reg_mask = 0
    for b in iu.reg_fields(t):
        reg_mask |= iu.field_mask(b)
    pos = [b for b in range(32) if (0xFFFFFFFF & ~locked & ~reg_mask) >> b & 1]
    assert len(pos) <= 16, "%s 的非寄存器自由位太多，没法穷举" % t["uid"]
    for v in range(1 << len(pos)):
        w = base_of(t) | scatter(pos, v)
        if iu.check_insn(t, w, None, "any") == []:
            return w
    sys.exit("%s 找不到合规的骨架" % t["uid"])


def words(template, **regs):
    """在合规骨架上填寄存器。"""
    return iu.encode_with_regs(template, SKEL[template["uid"]], regs)


def problems(template, w, policy="main", with_sem=True):
    return iu.check_insn(template, w, sem.get(template["uid"]) if with_sem else None, policy)


U = {
    "casp": "A64/ldst/comswappr/CASP_CP64_comswappr",
    "caspalt": None, "tbl": "A64/simd_dp/asimdtbl/TBL_asimdtbl_L2_2",
    "stxp": "A64/ldst/ldstexclp/STXP_SP32_ldstexclp",
    "stxr": "A64/ldst/ldstexclr/STXR_SR64_ldstexclr",
    "ldp": "A64/ldst/ldstpair_off/LDP_32_ldstpair_off",
    "stp": "A64/ldst/ldstpair_off/STP_64_ldstpair_off",
    "ldr_post": "A64/ldst/ldst_immpost/LDR_64_ldst_immpost",
    "ldr_idx": "A64/ldst/ldst_regoff/LDR_64_ldst_regoff",
    "ldur": "A64/ldst/ldst_unscaled/LDUR_64_ldst_unscaled",
    "ld1": "A64/ldst/asisdlse/LD1_asisdlse_R1_1v",
    "add_v": "A64/simd_dp/asimdsame/ADD_asimdsame_only",
    "add_x": "A64/dpreg/addsub_shift/ADD_64_addsub_shift",
    "usdot": "A64/simd_dp/asimdelem/USDOT_asimdelem_D",
}
U["caspalt"] = next(r["uid"] for r in rows if r["mnemonic"] == "CASPALT" and "X" in r["asm_template"].split("<")[1])
T = OrderedDict((k, one(u)) for k, u in U.items())
SKEL = {t["uid"]: legal_skeleton(t) for t in T.values()}
# 已知的例外：已有的样本里，按元素的 SIMD 指令第三个寄存器的编号被拆成 Rm（低 4 位）和 M（第 5 位）两个位域，
# 生成器按位域各分各的编号，所以目的寄存器可以和它撞上（读在写之前，结果确定，八台加模拟器一致）。见下面的 I3
KNOWN = {"FMLS_asisdelem_RH_H": ["Rd 与 Rm 相同"]}

# ---------------- E：encode_with_regs / skeleton_of
rng = random.Random(20261225)
n_ok, bad = 0, []
for r in rows:
    groups = iu.reg_groups(r)
    word = rng.getrandbits(32)
    sk = iu.skeleton_of(r, word)
    reg_map = {parts[0]["name"]: rng.randrange(1 << sum(p["width"] for p in parts)) for parts in groups.values()}
    try:
        w2 = iu.encode_with_regs(r, sk, reg_map)
        ok = iu.skeleton_of(r, w2) == sk and all(iu.field_of(sk, b) == iu.field_of(word, b) for b in iu.nonreg_fields(r)) \
            and all(iu.reg_number(w2, iu.locate(r, k)) == v for k, v in reg_map.items()) \
            and all(iu.field_of(sk, b) == 0 for b in iu.reg_fields(r))
    except (ValueError, AssertionError) as ex:
        ok, w2 = False, str(ex)
    n_ok += ok
    if not ok:
        bad.append((r["uid"], w2))
check("E1 全部 %d 条模板：骨架的寄存器位全 0（连被拆开的高位那 1 位一起）、非寄存器位原样；填寄存器后逐位域核对，再取骨架还是同一条（%d 条通过）"
      % (len(rows), n_ok), not bad, bad[:5])

usdot = T["usdot"]
w = words(usdot, Rd=3, Rn=4, Rm=17)
check("E2 编号拆成两个位域的寄存器（USDOT 的 Vm）：reg_map 写 Rm = 17，Rm（低 4 位）与 M（第 5 位）一起写",
      iu.field_of(w, {"start": 16, "width": 5}) == 17 and [p["name"] for p in iu.locate(usdot, "Rm")] == ["Rm", "M"], hex(w))
w2 = iu.encode_with_regs(usdot, w, {"M": 0})
check("E3 只写 M 这一位：V17 变成 V1，别的位不动", iu.field_of(w2, {"start": 16, "width": 5}) == 1 and (w2 ^ w) == (1 << 20), hex(w2))
check("E4 用 (start, width) 指定位域也能写", iu.encode_with_regs(usdot, w, {(0, 5): 9}) == words(usdot, Rd=9, Rn=4, Rm=17))
sk0 = SKEL[usdot["uid"]]
check("E5 放不进的编号、不认识的键、不是整数的编号都报错",
      all(raises(iu.encode_with_regs, usdot, sk0, rm) for rm in ({"Rm": 32}, {"Rd": 32}, {"Rn": -1}, {"Rt": 1}, {"Rd": True}, {"Rd": "x3"},
                                                                   {"Rm": 1.5})) and "Rt" in raises(iu.encode_with_regs, usdot, sk0, {"Rt": 1}),
      [raises(iu.encode_with_regs, usdot, sk0, rm) for rm in ({"Rm": 32}, {"Rt": 1}, {"Rd": True})])
check("E6 skeleton_of：fill = 1 时寄存器位全是 1；fill 放不进位域时报错",
      all(iu.field_of(iu.skeleton_of(usdot, w, 1), b) == 1 for b in iu.reg_fields(usdot))
      and raises(iu.skeleton_of, usdot, w, 2) is not None and raises(iu.skeleton_of, usdot, 0x1FFFFFFFF, 0) is not None)
# 按元素的 SIMD 指令里第 20 位（M）的含义随形式而变，模板库的类型标注与此一致（2026-12-25 用 llvm-mc 逐条翻转核对）：
# FMLA（按元素，半精度）的 M 记成 imm，是方括号里元素下标的一位，不是寄存器的高位——不归并，Rm 就是 4 位的寄存器，取骨架时 M 原样保留
fmla = next(r for r in rows if r["uid"].endswith("simd_dp/asisdelem/FMLA_asisdelem_RH_H"))
rm_f, m_f = (next(b for b in fmla["bitfields"] if b["name"] == n) for n in ("Rm", "M"))
wf = iu.encode_with_regs(fmla, (1 << 20) | iu.skeleton_of(fmla, 0), {"Rd": 20, "Rn": 1, "Rm": 15})
check("E7 M 记成 imm 的模板（FMLA 按元素、半精度）：M 是元素下标的一位，不和 Rm 归并；Rm 是 4 位的寄存器，放 16 就报错；取骨架时 M 原样保留",
      iu.locate(fmla, "Rm") == [rm_f] and iu.field_of(wf, rm_f) == 15 and iu.field_of(wf, m_f) == 1
      and iu.field_of(iu.skeleton_of(fmla, wf), m_f) == 1 and iu.field_of(iu.skeleton_of(fmla, wf), rm_f) == 0
      and raises(iu.encode_with_regs, fmla, iu.skeleton_of(fmla, 0), {"Rd": 1, "Rn": 2, "Rm": 16}) is not None
      and [b["name"] for b in iu.nonreg_fields(fmla)] == ["H", "M", "L"], [b["name"] for b in iu.nonreg_fields(fmla)])
check("E7b M 记成 reg_simd 的模板（SUDOT 按元素）：Rm 加 M 归成一个 5 位的寄存器，写 Rm 时两个位域一起写，取骨架时一起清零",
      iu.locate(usdot, "Rm") == [next(b for b in usdot["bitfields"] if b["name"] == n) for n in ("Rm", "M")]
      and iu.field_of(iu.encode_with_regs(usdot, iu.skeleton_of(usdot, 0), {"Rd": 1, "Rn": 2, "Rm": 21}), {"start": 16, "width": 5}) == 21
      and "M" not in [b["name"] for b in iu.nonreg_fields(usdot)])
# 用 llvm-mc 实测这两种归并在反汇编里的样子：翻转 FMLA 的 M 变的是方括号里的下标，翻转 SUDOT 的 M 变的是寄存器号
def mc_text(word):
    p = subprocess.run(["llvm-mc", "--disassemble", "--triple=aarch64", "--mattr=+all"],
                       input="0x%02x 0x%02x 0x%02x 0x%02x\n" % tuple(word.to_bytes(4, "little")), capture_output=True, text=True)
    return p.stdout.strip() if p.stdout.strip() and not p.stderr.strip() else None
bp = load_mod("build_skeleton_pool", os.path.join(EL0, "gen", "build_skeleton_pool.py"))


def legal_with_regs(row, regs):
    """骨架池生成器的 Plan 给出的一个合法的非寄存器取值（全 0 的骨架不保证是合法编码），填上寄存器号。"""
    plan = bp.Plan(row, sem.get(row["uid"]) or {}, gs, iu)
    return None if plan.problem or not plan.any_legal() else iu.encode_with_regs(row, plan.any_legal(), regs)
bf_ = legal_with_regs(fmla, {"Rd": 1, "Rn": 2, "Rm": 3})
bs = legal_with_regs(usdot, {"Rd": 1, "Rn": 2, "Rm": 3})
tf0, tf1, ts0, ts1 = (mc_text(w) for w in (bf_, bf_ ^ (1 << 20), bs, bs ^ (1 << 20)))
check("E7c llvm-mc 实测：FMLA 翻转 M，v3.h[0] 变成 v3.h[1]（下标变了、寄存器没变）；SUDOT 翻转 M，v3.4b[0] 变成 v19.4b[0]（寄存器变了、下标没变）",
      tf0 is not None and tf1 is not None and ts0 is not None and ts1 is not None and "v3.h[0]" in tf0 and "v3.h[1]" in tf1
      and "v3.4b[0]" in ts0 and "v19.4b[0]" in ts1, (tf0, tf1, ts0, ts1))
orr = next(r for r in rows if r["uid"].endswith("dpimm/log_imm/ORR_64_log_imm"))
wo = iu.skeleton_of(orr, 0) | (1 << 22)
check("E8 逻辑立即数的 N 位（第 22 位）不是寄存器的高位：不和 Rn 归并，骨架里原样保留",
      [p["name"] for p in iu.locate(orr, "Rn")] == ["Rn"] and iu.skeleton_of(orr, wo) == wo and any(b["name"] == "N" for b in iu.nonreg_fields(orr)))

# ---------------- X：约束求值器交叉核对
n_cmp, n_unsup, mismatch = 0, 0, []
for r in rows:
    for c in r["field_constraints"]:
        for _ in range(20):
            w = rng.getrandbits(32)

            def run(f):
                try:
                    return ("ok", f(c["ast"], w, c["ranges"]))
                except (gs.Unsupported, iu.Unsupported):
                    return ("unsup",)
            a, b = run(gs.eval_field_expr), run(iu.eval_field_expr)
            n_cmp += 1
            n_unsup += a[0] == "unsup"
            if a != b:
                mismatch.append((r["uid"], c.get("expr"), hex(w), a, b))
check("X1 约束求值器与 gen_single.py 的那一个逐条一致：%d 条约束 × 20 个随机编码 = %d 次比对（其中求值器不支持的 %d 次）"
      % (sum(len(r["field_constraints"]) for r in rows), n_cmp, n_unsup), not mismatch, mismatch[:5])

# ---------------- I：check_insn 对已有的样本
n_all, n_bad, unexpected = 0, 0, []
for path in sorted(glob.glob(os.path.join(EL0, "cross_campaigns", "all7_smoke", "b_*", "cases_meta.jsonl"))
                   + glob.glob(os.path.join(EL0, "runs", "*", "cases_meta.jsonl"))):
    for line in open(path, encoding="utf-8"):
        m = json.loads(line)
        if m.get("kind") != "pool":
            continue
        n_all += 1
        ps = problems(by_uid[m["uid"]], int(m["encoding"], 16))
        if not ps:
            continue
        n_bad += 1
        name = m["uid"].split("/")[-1]
        if name not in KNOWN or len(ps) != 1 or not all(k in ps[0] for k in KNOWN[name]):
            unexpected.append((os.path.relpath(path, EL0), m["case_id"], name, m["asm"], ps))
check("I1 已有的指令池样本 %d 条（all7_smoke 各桶加各机的单机体检）在 policy=main 下合规，只有已知的 %d 条 %s" %
      (n_all, n_bad, "、".join(KNOWN)), not unexpected and n_bad > 0, unexpected[:5])

# ---------------- C：按场景构造编码
casp, stxp, stxr, ldp, stp = T["casp"], T["stxp"], T["stxr"], T["ldp"], T["stp"]
ldr_post, ldr_idx, ld1, add_v, add_x, tbl = T["ldr_post"], T["ldr_idx"], T["ld1"], T["add_v"], T["add_x"], T["tbl"]
ldur = T["ldur"]
good = words(ldp, Rt=1, Rn=20, Rt2=2)
fixed_ps = problems(ldp, good ^ 0x40000000)
check("C1 固定位不对：翻掉一个固定位 → 只报“固定位不对”，并指出是哪一位；翻一个自由位（imm7）不算",
      len(fixed_ps) == 1 and fixed_ps[0].startswith("固定位不对") and fixed_ps[0].endswith("1 位不同（0x40000000）")
      and problems(ldp, good ^ (1 << 15)) == [], fixed_ps)
constrained = [r for r in rows if r["field_constraints"] and not (r["semantics"]["uses_sve"] or r["semantics"]["uses_sme"])]
viol = []
for r in constrained:
    enc = r["encoding"]
    locked = int(enc["mask"], 16) | int(enc["soft_mask"], 16)
    reg_mask = 0
    for b in iu.reg_fields(r):
        reg_mask |= iu.field_mask(b)
    pos = [b for b in range(32) if (0xFFFFFFFF & ~locked & ~reg_mask) >> b & 1]
    if len(pos) > 12:
        continue
    for v in range(1 << len(pos)):
        w = base_of(r) | scatter(pos, v)
        ps = iu.check_insn(r, w, None, "any")
        if ps and any(p.startswith("不满足约束") for p in ps) and not any(p.startswith("固定位") for p in ps):
            viol.append((r, w, ps))
            break
check("C2 违反 field_constraints：穷举 %d 条模板的非寄存器位，找到 %d 条违反约束的编码，都被拦下并指出是哪条约束"
      % (len(constrained), len(viol)), len(viol) >= 40 and all(any(p.startswith("不满足约束") for p in ps) for _, _, ps in viol),
      [(r["uid"], ps) for r, _, ps in viol[:3]])

narrowed = copy.deepcopy(add_v)
narrowed["uid"] += "#reg_max=7"
for b in narrowed["bitfields"]:
    if b["kind"] == "reg_simd":
        b["reg_max"] = 7
narrow_ps = iu.check_insn(narrowed, words(add_v, Rd=9, Rn=10, Rm=11), None, "any")
check("C3 reg_max：同一条编码，把模板的 reg_max 改成 7 后三个寄存器都报“超过上限”（现库里 reg_max 都等于位宽能表示的最大值，所以用改过的模板试）",
      problems(add_v, words(add_v, Rd=9, Rn=10, Rm=11)) == [] and narrow_ps == [
          "寄存器位域 Rd 取 9，超过上限 reg_max = 7", "寄存器位域 Rn 取 10，超过上限 reg_max = 7", "寄存器位域 Rm 取 11，超过上限 reg_max = 7"]
      and all(b["reg_max"] == (1 << b["width"]) - 1 for r in rows for b in iu.reg_fields(r) if b["reg_max"] is not None), narrow_ps)

check("C4 偶寄存器对（CASP）：Rs、Rt 都是偶数合规；奇数在两种 policy 下都被拦下",
      problems(casp, words(casp, Rs=0, Rt=2, Rn=5)) == [] and problems(casp, words(casp, Rs=0, Rt=30, Rn=5)) == []
      and all(len(problems(casp, words(casp, Rs=s, Rt=t, Rn=5), "any")) == 1
              and problems(casp, words(casp, Rs=s, Rt=t, Rn=5), "any")[0].startswith("偶寄存器对") for s, t in ((1, 2), (0, 3), (31, 4))),
      problems(casp, words(casp, Rs=1, Rt=2, Rn=5), "any"))
check("C4b 寄存器列表（TBL）：从奇数号或 v31 开始都合规，列表按 32 取模循环，不要求偶数",
      problems(tbl, words(tbl, Rd=5, Rn=7, Rm=9)) == [] and problems(tbl, words(tbl, Rd=5, Rn=31, Rm=9)) == []
      and [x[1] for x in iu.reg_lists(tbl)] == [2])
suspended = [r for r in rows if sem.get(r["uid"], {}).get("suspend_group")]
pa = next(r for r in suspended if sem[r["uid"]]["suspend_group"] == "pauth")
check("C5 暂存队列：pauth / mte 两组共 %d 条模板，给了 sidecar 记录就在两种 policy 下都被拦下；不给记录只当没挂起" % len(suspended),
      len({sem[r["uid"]]["suspend_group"] for r in suspended}) == 2
      and all(p.startswith("模板在暂存队列里") for p in problems(pa, legal_skeleton(pa), "any"))
      and not any(p.startswith("模板在暂存队列") for p in problems(pa, legal_skeleton(pa), "any", with_sem=False)),
      problems(pa, legal_skeleton(pa), "any"))
check("C6 policy 写错 → ValueError；编码不是 32 位整数 → ValueError", raises(iu.check_insn, ldp, 0, None, "strict") is not None
      and raises(iu.check_insn, ldp, -1, None, "main") is not None and raises(iu.check_insn, ldp, True, None, "main") is not None)

# ---------------- M：policy=main 另外拦的
check("M1 带回写的访存（LDR 后变址）Rt == Rn：main 拦下并说明是带回写；any 不管",
      problems(ldr_post, words(ldr_post, Rt=3, Rn=3)) == ["同类寄存器撞号：访存的基址与带回写的数据寄存器相同（x3）"]
      and problems(ldr_post, words(ldr_post, Rt=3, Rn=3), "any") == []
      and problems(ldr_post, words(ldr_post, Rt=3, Rn=4)) == [], problems(ldr_post, words(ldr_post, Rt=3, Rn=3)))
check("M2 成对访存 LDP / STP 的 Rt == Rt2：main 拦下；两个都是零寄存器不算",
      all(problems(t, words(t, Rt=2, Rt2=2, Rn=7)) == ["同类寄存器撞号：成对访存的两个数据寄存器相同（Rt == Rt2）（x2）"]
          and problems(t, words(t, Rt=31, Rt2=31, Rn=7)) == [] and problems(t, words(t, Rt=2, Rt2=3, Rn=7)) == [] for t in (ldp, stp)),
      problems(ldp, words(ldp, Rt=2, Rt2=2, Rn=7)))
check("M3 独占存储 STXR / STXP 的 Ws 与数据或基址相同：main 拦下（说明要靠 sidecar 记录里的 mem_class）",
      problems(stxr, words(stxr, Rs=1, Rt=1, Rn=4)) == ["同类寄存器撞号：独占存储的状态寄存器与数据寄存器相同（x1）"]
      and problems(stxr, words(stxr, Rs=4, Rt=1, Rn=4)) == ["同类寄存器撞号：独占存储的状态寄存器与基址相同（x4）"]
      and problems(stxp, words(stxp, Rs=2, Rt=1, Rt2=2, Rn=4)) == ["同类寄存器撞号：独占存储的状态寄存器与数据寄存器相同（x2）"]
      and problems(stxp, words(stxp, Rs=2, Rt=1, Rt2=3, Rn=4)) == []
      and problems(stxr, words(stxr, Rs=1, Rt=1, Rn=4), with_sem=False) == ["同类寄存器撞号：Rt 与 Rs 相同（x1）"],
      [problems(stxr, words(stxr, Rs=1, Rt=1, Rn=4)), problems(stxr, words(stxr, Rs=4, Rt=1, Rn=4)),
       problems(stxp, words(stxp, Rs=2, Rt=1, Rt2=2, Rn=4)), problems(stxp, words(stxp, Rs=2, Rt=1, Rt2=3, Rn=4)),
       problems(stxr, words(stxr, Rs=1, Rt=1, Rn=4), with_sem=False)])
check("M4 ld1 { v3 }, [x3]：数据是向量寄存器、基址是通用寄存器，不算撞号", problems(ld1, words(ld1, Rt=3, Rn=3)) == [],
      problems(ld1, words(ld1, Rt=3, Rn=3)))
check("M5 两个操作数都是零寄存器（add xzr, xzr, xzr）不算撞号；add v0.4s, v0.4s, v0.4s 是同类撞号，main 拦、any 不管",
      problems(add_x, words(add_x, Rd=31, Rn=31, Rm=31)) == []
      and len(problems(add_v, words(add_v, Rd=0, Rn=0, Rm=0))) == 3 and problems(add_v, words(add_v, Rd=0, Rn=0, Rm=0), "any") == []
      and problems(add_v, words(add_v, Rd=0, Rn=1, Rm=2)) == [], problems(add_v, words(add_v, Rd=0, Rn=0, Rm=0)))
check("M6 寄存器对连第二个一起算：CASP 的 Rs = 2 与 Rt = 2 撞号；Rs = 2、Rt = 4 不撞；基址落在某个寄存器对的第二个上（Rn = 3、Rs = 2）也算",
      len(problems(casp, words(casp, Rs=2, Rt=2, Rn=5))) == 1 and problems(casp, words(casp, Rs=2, Rt=4, Rn=7)) == []
      and problems(casp, words(casp, Rs=2, Rt=4, Rn=3)) == ["同类寄存器撞号：访存的基址与要写的数据寄存器相同（x3）"],
      [problems(casp, words(casp, Rs=2, Rt=2, Rn=5)), problems(casp, words(casp, Rs=2, Rt=4, Rn=3))])
check("M7 拆成两个位域的寄存器按整个编号比：USDOT 的 Vd = 14 与 Vm = 14 撞号，与 Vm = 30（Rm = 14、M = 1）不撞",
      len(problems(usdot, words(usdot, Rd=14, Rn=4, Rm=14))) == 1 and problems(usdot, words(usdot, Rd=14, Rn=4, Rm=30)) == [],
      problems(usdot, words(usdot, Rd=14, Rn=4, Rm=14)))
check("M8 访存的基址是 31 号：LDUR 的基址可以是 SP，合规；LDR（寄存器变址）的变址不可以是 SP，main 拦、any 不管",
      problems(ldur, words(ldur, Rt=1, Rn=31)) == [] and iu.field_of(words(ldur, Rt=1, Rn=31), {"start": 5, "width": 5}) == 31
      and any("变址 Rm 是 31 号" in p for p in problems(ldr_idx, words(ldr_idx, Rt=1, Rn=4, Rm=31)))
      and not any("31 号" in p for p in problems(ldr_idx, words(ldr_idx, Rt=1, Rn=4, Rm=31), "any")),
      problems(ldr_idx, words(ldr_idx, Rt=1, Rn=4, Rm=31)))

# ---------------- R：中间表示与打包
BASE, SP, INDEX = 0x10008000, 0x1000C000, 0x1FFFFFFFFFFFFFF0
env = iu.make_env_profile("main", x=[k + 100 for k in range(31)], sp=SP, nzcv=0xA0000000, mem_seed=0x0123456789ABCDEF,
                          fpcr=tc.INIT_FPCR, fpsr=0)
ir = iu.build_ir(ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "boundary", 7, mem_base=BASE, mem_index=INDEX)
want_keys = ["case_id", "kind", "template_uid", "mnemonic", "top_group", "skeleton_word", "insn_word", "slot_type", "reg_map", "fields",
             "env_profile", "mem_base", "mem_index", "fpcr", "fpsr", "nzcv", "mem_seed", "init_x", "init_v", "init_sp", "problems"]
check("R1 build_ir 的字段齐全：template_uid、skeleton_word、slot_type、reg_map、env_profile、mem_base、fpcr 都在",
      list(ir) == want_keys and ir["template_uid"] == ldp["uid"] and ir["skeleton_word"] == SKEL[ldp["uid"]] and ir["slot_type"] == "boundary"
      and ir["reg_map"] == OrderedDict([("Rt", 1), ("Rn", 20), ("Rt2", 2)]) and ir["env_profile"] is env
      and ir["mem_base"] == OrderedDict([("x20", BASE)]) and ir["fpcr"] == tc.INIT_FPCR and ir["mem_index"] == {} and ir["problems"] == [],
      {"字段": list(ir), "reg_map": ir["reg_map"], "mem_base": dict(ir["mem_base"]), "problems": ir["problems"]})
check("R2 初始寄存器：基址寄存器 X20 盖成 mem_base，其余沿用环境画像；SP、FPCR、标志位、种子与画像一致",
      ir["init_x"][20] == BASE and all(ir["init_x"][k] == k + 100 for k in range(31) if k != 20) and ir["init_sp"] == SP
      and ir["fpcr"] == tc.INIT_FPCR and ir["nzcv"] == 0xA0000000 and ir["mem_seed"] == 0x0123456789ABCDEF and ir["init_v"] == [[0, 0]] * 32
      and ir["fields"] == OrderedDict(("%s@%d" % (b["name"], b["start"]), iu.field_of(ir["insn_word"], b)) for b in ldp["bitfields"]))
blob = iu.pack_ir(ir, tc.pack_testcase)
direct = tc.pack_testcase(7, [ir["insn_word"]], ir["init_x"], SP, ir["init_v"], 0x0123456789ABCDEF, init_fpcr=tc.INIT_FPCR, init_nzcv=0xA0000000)
back = tc.unpack_testcase(blob)
check("R3 pack_ir：888 字节，与直接调用 pack_testcase 的结果逐字节相同，解包后编码与初始寄存器对得上",
      len(blob) == tc.TESTCASE_SIZE == 888 and blob == direct and back["case_id"] == 7 and list(back["code"][:1]) == [ir["insn_word"]]
      and list(back["init_x"]) == ir["init_x"] and back["init_sp"] == SP and back["init_fpcr"] == tc.INIT_FPCR, (len(blob), blob == direct))
ir_bad = iu.build_ir(ldp, SKEL[ldp["uid"]], {"Rt": 2, "Rn": 20, "Rt2": 2}, env, "boundary", 8, mem_base=BASE)
check("R4 编码不合规的中间表示：pack_ir 拒绝打包并带上问题；allow_problems=True 才放行",
      raises(iu.pack_ir, ir_bad, tc.pack_testcase) is not None and "Rt == Rt2" in raises(iu.pack_ir, ir_bad, tc.pack_testcase)
      and len(iu.pack_ir(ir_bad, tc.pack_testcase, allow_problems=True)) == 888, ir_bad["problems"])
ir_idx = iu.build_ir(ldr_idx, SKEL[ldr_idx["uid"]], {"Rt": 1, "Rn": 4, "Rm": 5}, env, "random", 9, mem_base=BASE, mem_index=INDEX)
ir_sp = iu.build_ir(ldur, SKEL[ldur["uid"]], {"Rt": 1, "Rn": 31}, env, "random", 10, mem_base=BASE)
ir_named = iu.build_ir(ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "random", 11, mem_base={(5, 5): BASE + 16})
ir_named2 = iu.build_ir(ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "random", 13, mem_base={"Rn": BASE + 32})
check("R5 变址寄存器盖成 mem_index；基址是 SP 时 mem_base 记成 sp、X 寄存器不动；mem_base 可以用位域名或 (start, width) 指定位域",
      ir_idx["mem_index"] == OrderedDict([("x5", INDEX)]) and ir_idx["init_x"][5] == INDEX and ir_idx["mem_base"] == OrderedDict([("x4", BASE)])
      and ir_idx["init_x"][4] == BASE and ir_sp["mem_base"] == OrderedDict([("sp", BASE)]) and ir_sp["init_x"] == list(range(100, 131))
      and ir_named["mem_base"] == OrderedDict([("x20", BASE + 16)]) and ir_named2["mem_base"] == OrderedDict([("x20", BASE + 32)])
      and raises(iu.build_ir, ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "random", 12, mem_base={"Rt": 1}) is not None,
      (dict(ir_idx["mem_index"]), dict(ir_sp["mem_base"]), dict(ir_named["mem_base"])))

bad_envs = [dict(iu.make_env_profile("e"), x=[0] * 30), dict(iu.make_env_profile("e"), v=[[0]] * 32),
            dict(iu.make_env_profile("e"), x=[0] * 30 + [-1]), dict(iu.make_env_profile("e"), sp=1 << 64), dict(iu.make_env_profile("e"), fpcr=True)]
no_key = iu.make_env_profile("e")
del no_key["mem_seed"]
bad_envs.append(no_key)
msgs = [raises(iu.make_env_profile, ""), raises(iu.make_env_profile, "  ")] + [raises(iu.check_env_profile, e) for e in bad_envs]
check("R6 环境画像写坏了报错（名字为空、X 或 V 的个数不对、取值越界、类型不对、缺字段）：共 %d 种" % len(msgs),
      all(msgs) and all("环境画像" in m for m in msgs), msgs)
args = [(ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "", 1, BASE), (ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "r", -1, BASE),
        (ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "r", 1, BASE, -1), (ldp, SKEL[ldp["uid"]], {"Rt": 1, "Rn": 20, "Rt2": 2}, env, "r", 1, BASE, 0, None, "strict")]
check("R7 build_ir 的参数写错了报错：slot_type 为空、case_id 为负、mem_index 为负、policy 不认识", all(raises(iu.build_ir, *a) is not None for a in args),
      [raises(iu.build_ir, *a) for a in args])

# ---------------- P：纯度
tree = ast.parse(open(os.path.join(EL0, "gen", "insn_utils.py"), encoding="utf-8").read())
imports = sorted({(n.names[0].name if isinstance(n, ast.Import) else n.module).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))})
calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
io_names = {"open", "print", "input", "exec", "eval", "__import__"} | {x for x in calls if x.startswith("os_")}
attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
check("P1 纯函数模块：只 import re 与 collections，没有文件 / 进程 / 网络相关的调用", imports == ["collections", "re"]
      and not (calls & io_names) and not (attrs & {"open", "popen", "system", "socket", "write", "read"}), (imports, sorted(calls), sorted(attrs)))

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
