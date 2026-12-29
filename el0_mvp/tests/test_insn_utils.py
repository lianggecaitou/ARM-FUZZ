"""tests/test_insn_utils.py —— gen/insn_utils.py 的回归测试（纯离线，只读模板库、sidecar 和已有的用例）。

    python3 -I tests/test_insn_utils.py

  · 约束求值器交叉核对：模板库全部 field_constraints，逐条与 gen_single.py 里的求值器在随机编码上比结果；
  · encode_with_regs / skeleton_of：全部模板，骨架 → 填寄存器 → 再取骨架，逐位域核对；拆成两个位域的寄存器一起写；
  · check_insn：各桶与各机单机体检里已有的指令池样本，policy=main 下应当全部合规——只有一处已知的例外（见 KNOWN）；
    再按场景构造编码：固定位、约束、reg_max、偶寄存器对、寄存器列表、31 号、同类寄存器撞号、暂存队列；
  · build_ir / pack_ir：中间表示的字段，打包成 888 字节，与直接调用 common/testcase.py 的 pack_testcase 逐字节相同；
  · 多指令序列（任务七 M2-a）：seq_ops / seq_mem 的寄存器用法与访存信息，check_seq 的 8 条不变量逐项场景，build_seq_ir / pack_seq_ir
    与单指令 API 的兼容，本机 QEMU 真跑一条三步链（没有 qemu 时跳过）；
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
import shutil
import struct
import subprocess
import sys
import tempfile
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
skipped = []                        # 跳过的检查（环境不具备：如本机没有 QEMU）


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

# ---------------- S：多指令序列（任务七 M2-a）：seq_ops / seq_mem / check_seq / build_seq_ir / pack_seq_ir
SEQ_ROLES = OrderedDict([("base_regs", [4, 5]), ("idx_reg", 6), ("wb_regs", [7]), ("hot_x", [1, 2, 3, 8]), ("hot_v", [0, 1, 2, 3])])
ADD64, LDR64, LDRQ, LDRPOST, LDAR64, CASP32, STXR64, UDF, PACIA, SUBS64S, LDP64, LDRBLIT, PRFM_REG = (
    one(u) for u in (
        "A64/dpreg/addsub_shift/ADD_64_addsub_shift", "A64/ldst/ldst_pos/LDR_64_ldst_pos", "A64/ldst/ldst_pos/LDR_Q_ldst_pos",
        "A64/ldst/ldst_immpost/LDR_64_ldst_immpost", "A64/ldst/ldstord/LDAR_LR64_ldstord", "A64/ldst/comswappr/CASP_CP32_comswappr",
        "A64/ldst/ldstexclr/STXR_SR64_ldstexclr", "A64/reserved/perm_undef/UDF_only_perm_undef", "A64/control/hints/PACIA1716_HI_hints",
        "A64/dpimm/addsub_imm/SUBS_64S_addsub_imm", "A64/ldst/ldstpair_off/LDP_64_ldstpair_off", "A64/ldst/ldst_regoff/LDRB_32BL_ldst_regoff",
        "A64/ldst/ldst_regoff/PRFM_P_ldst_regoff"))
PRFM_IMM = next(r for r in rows if r["mnemonic"] == "PRFM" and (iu.addressing(r) or {}).get("form") == "imm")
LIT64, LITQ = one("A64/ldst/loadlit/LDR_64_loadlit"), one("A64/ldst/loadlit/LDR_Q_loadlit")
SEQ_X = [0] * 31
SEQ_X[1], SEQ_X[2], SEQ_X[6] = 5, 7, 8
for n, off in ((4, 0x8000), (5, 0x9000), (7, 0x8500)):
    SEQ_X[n] = tc.SANDBOX_ADDR + off
SB = tc.SANDBOX_ADDR


def seq_env(x=None, sp_off=0xC000):
    return iu.make_env_profile("seq", x=list(SEQ_X if x is None else x), sp=SB + sp_off, mem_seed=1, fpcr=0x02000000)


def seq_spec(t, reg_map, skel=None, **kw):
    d = OrderedDict([("uid", t["uid"]), ("skeleton_word", base_of(t) if skel is None else skel), ("reg_map", OrderedDict(reg_map)), ("slot_type", "boundary")])
    d.update(kw)
    return d


def seq_ir_of(specs, x=None, sp_off=0xC000, roles=None, code_base_offset=8):
    return iu.build_seq_ir(specs, roles or SEQ_ROLES, seq_env(x, sp_off), 7, by_uid, sem, OrderedDict([("seq_id", 0)]), code_base_offset=code_base_offset)


def seq_errors(specs, **kw):
    return iu.check_seq(seq_ir_of(specs, **kw), by_uid, sem, code_base_offset=8)[1]


def seq_x(**offs):
    """改几个寄存器的初值（相对沙箱的偏移；负数或超过沙箱大小就按原值加）。"""
    x = list(SEQ_X)
    for k, v in offs.items():
        x[int(k[1:])] = SB + v if 0 <= v <= 0x20000 else v & iu.MASK64
    return x


ADD = lambda d, n, m: seq_spec(ADD64, {"Rd": d, "Rn": n, "Rm": m})
LDR = lambda t=11, n=4, **kw: seq_spec(LDR64, {"Rt": t, "Rn": n}, access_bytes=8, **kw)
POST = lambda t=11, n=7, imm=8: seq_spec(LDRPOST, {"Rt": t, "Rn": n}, skel=0xF8400000 | (imm << 12), access_bytes=8)
GOOD = [ADD(9, 1, 2), ADD(10, 9, 2), LDR()]
ir_good = seq_ir_of(GOOD)
msgs = [seq_ir_of, iu.check_seq, iu.pack_seq_ir]
try:
    iu.check_seq(ir_good, by_uid, sem)
    need_kw = None
except TypeError as ex:
    need_kw = str(ex)
try:
    iu.pack_seq_ir(ir_good, tc.pack_testcase)
    need_kw2 = None
except TypeError as ex:
    need_kw2 = str(ex)
check("S1 code_base_offset 是必传的关键字：check_seq、build_seq_ir、pack_seq_ir 少了它都报 TypeError", need_kw and need_kw2 and "code_base_offset" in need_kw and "code_base_offset" in need_kw2,
      (need_kw, need_kw2))
ok, errs = iu.check_seq(ir_good, by_uid, sem, code_base_offset=8)
check("S2 合规的三步链（加、加、读）：check_seq 通过，中间表示的字段齐全", ok and not errs and ir_good["kind"] == "chain" and ir_good["insn_count"] == 3
      and ir_good["words"] == [0x8B020029, 0x8B02012A, 0xF940008B] and ir_good["case_id"] == 7 and ir_good["seq_id"] == 0 and ir_good["env_profile"] == "seq"
      and ir_good["steps"][2]["mem"]["form"] == "imm" and ir_good["steps"][2]["mem"]["span"] == 8, (ok, errs))
blob = iu.pack_seq_ir(ir_good, tc.pack_testcase, code_base_offset=8)
code = struct.unpack_from("<17I", blob, struct.calcsize(tc.TESTCASE_FMT[:tc.TESTCASE_FMT.index("17I")]))
check("S3 pack_seq_ir：888 字节；code[0..2] 是三条编码，code[3] 是 BRK #0（0xD4200000）；与直接调 pack_testcase 逐字节相同；"
      "TESTCASE_CODE_OFFSET 与字段表算出来的一致",
      len(blob) == 888 and list(code[:3]) == ir_good["words"] and code[3] == iu.BRK0 and code[4] == iu.BRK0
      and blob == tc.pack_testcase(7, ir_good["words"], ir_good["init_x"], ir_good["init_sp"], ir_good["init_v"], 1, init_fpcr=0x02000000, init_nzcv=0)
      and iu.TESTCASE_CODE_OFFSET == struct.calcsize(tc.TESTCASE_FMT[:tc.TESTCASE_FMT.index("17I")]), (len(blob), [hex(c) for c in code[:5]]))
rm = {"Rt": 11, "Rn": 4}
ir_single = iu.build_ir(LDR64, base_of(LDR64), rm, seq_env(), "boundary", 7, SB + 0x8000)
check("S4 单步序列与单指令 API 兼容：同样一条指令，build_seq_ir + pack_seq_ir 与 build_ir + pack_ir 打包结果逐字节相同",
      iu.pack_seq_ir(seq_ir_of([seq_spec(LDR64, rm, access_bytes=8)]), tc.pack_testcase, code_base_offset=8) == iu.pack_ir(ir_single, tc.pack_testcase))
cases = [  # (说明, steps, 额外参数, 期望 errors 里出现的字样)
    ("不变量 1：空序列", [], {}, "步数 0"), ("不变量 1：17 步", [ADD(9, 1, 2)] + [ADD(10, 9, 2)] * 16, {}, "步数 17"),
    ("不变量 2：某步编码的固定位不对", [ADD(9, 1, 2), seq_spec(ADD64, {"Rd": 10, "Rn": 9, "Rm": 2}, skel=base_of(ADD64) ^ (1 << 31))], {}, "check_insn 不通过"),
    ("不变量 3：UDF", [ADD(9, 1, 2), seq_spec(UDF, {})], {}, "UDF"),
    ("不变量 3：独占访问族 STXR", [seq_spec(STXR64, {"Rt": 1, "Rn": 4, "Rs": 9})], {}, "exclusive"),
    ("不变量 3：暂存队列里的 PACIA1716", [seq_spec(PACIA, {})], {}, "暂存队列"),
    ("不变量 4：写 base_regs", [ADD(4, 1, 2)], {}, "受保护的寄存器 x4"), ("不变量 4：写 idx_reg", [ADD(6, 1, 2)], {}, "受保护的寄存器 x6"),
    ("不变量 4：普通指令写 wb_reg", [ADD(7, 1, 2)], {}, "受保护的寄存器 x7"), ("不变量 4：CASP 的隐含配对寄存器撞上 base_regs",
     [seq_spec(CASP32, {"Rt": 10, "Rn": 4, "Rs": 4})], {}, "受保护的寄存器 x4、x5"),
    ("不变量 4：写 SP（ADD 的 Rd 取 31，<Xd|SP> 形式）", [seq_spec(one("A64/dpimm/addsub_imm/ADD_64_addsub_imm"), {"Rd": 31, "Rn": 1})], {}, "写 SP"),
    ("不变量 4：写零寄存器不算写 SP（SUBS 的 Rd 取 31，合法）", [seq_spec(SUBS64S, {"Rd": 31, "Rn": 1})], {}, ""),
    ("不变量 5：wb_reg 在回写步之前被写", [ADD(7, 1, 2), POST()], {}, "受保护的寄存器 x7"),
    ("不变量 5：回写步之后又拿 wb_reg 当基址", [POST(), LDR(11, 7)], {}, "又拿 wb_reg x7 当基址"),
    ("不变量 5：回写步之前拿 wb_reg 当基址", [LDR(11, 7), POST()], {}, "又拿 wb_reg x7 当基址"),
    ("不变量 5：两条回写指令共用一个 wb_reg", [POST(), POST(10)], {}, "共用"),
    ("不变量 5：回写访存的基址不是 wb_reg", [POST(11, 9)], {}, "不在 wb_regs 里"),
    ("不变量 6：基址是 0，地址在沙箱之前", [LDR()], {"x": seq_x(x4=0)}, "不在安全区"),
    ("不变量 6：访问区间跨出安全区末尾", [LDR()], {"x": seq_x(x4=0xFF00)}, "不在安全区"),
    ("不变量 6：严格对齐的 LDAR 地址差 1", [seq_spec(LDAR64, {"Rt": 11, "Rn": 4})], {"x": seq_x(x4=0x8001)}, "要求 8 字节对齐"),
    ("不变量 6：保守包络的 PRFM 没有 16 字节对齐", [seq_spec(PRFM_IMM, {"Rn": 4})], {"x": seq_x(x4=0x8001)}, "要求 16 字节对齐"),
    ("不变量 6：后索引回写的值出了安全区", [POST()], {"x": seq_x(x7=0xFEF8)}, "回写的地址"),
    ("不变量 6：基址不在 base_regs 里", [LDR(11, 9)], {"x": seq_x(x9=0x8000)}, "不在 base_regs 里"),
    ("不变量 6：变址不是 idx_reg", [seq_spec(LDRBLIT, {"Rt": 10, "Rn": 4, "Rm": 9})], {"x": seq_x(x9=8)}, "不是 idx_reg"),
    ("不变量 6：32 位变址寄存器里是负数，按无符号数扩展后跑出沙箱",
     [seq_spec(PRFM_REG, {"Rn": 4, "Rm": 6}, skel=base_of(PRFM_REG) | (1 << 12))], {"x": seq_x(x6=-8)}, "不在安全区"),
    ("不变量 6：以 SP 作基址、16 字节访问没有对齐（SP 同时不满足不变量 8）", [seq_spec(LDRQ, {"Rt": 1, "Rn": 31})], {"sp_off": 0xC008}, "以 SP 作基址"),
    ("不变量 7：PC 相对加载的落点在代码页之前", [seq_spec(LIT64, {"Rt": 9}, skel=0x58FFFFA0, access_bytes=8)], {}, "不变量 7"),
    ("不变量 7：落点加宽度跨出代码页", [seq_spec(LITQ, {"Rt": 1}, skel=base_of(LITQ) | (1024 << 5), access_bytes=16)], {}, "不变量 7"),
    ("不变量 7：落点正好是代码页末尾前 16 字节（合法）", [seq_spec(LITQ, {"Rt": 1}, skel=base_of(LITQ) | (0x3F0 << 5), access_bytes=16)], {}, ""),
    ("不变量 8：SP 没有 16 字节对齐", GOOD, {"sp_off": 0xC008}, "不变量 8"), ("不变量 8：SP 出了 [0x1000, 0xF000]", GOOD, {"sp_off": 0xF010}, "不变量 8"),
    ("不变量 8：SP 在区间端点上（合法）", GOOD, {"sp_off": 0xF000}, ""),
    ("不变量 8：以 SP 作基址的 16 字节加载、地址对齐（合法）", [seq_spec(LDRQ, {"Rt": 1, "Rn": 31}, access_bytes=16)], {"sp_off": 0xC000}, ""),
]
got = []
for name, specs, kw, want in cases:
    errs = seq_errors(specs, **kw)
    text = "\n".join(errs)
    good = (not errs) if want == "" else (want in text)
    got.append((name, good, text if not good else ""))
check("S5 8 条不变量逐项：共 %d 个场景（不满足的报出对应的不变量编号，合法的没有报错）" % len(cases), all(g for _, g, _ in got),
      [(n, t) for n, g, t in got if not g])
lit = seq_spec(LIT64, {"Rt": 9}, skel=0x58FFFFC0, access_bytes=8)               # 落点 = code_base_offset − 8
check("S6 落点随 code_base_offset 变：同一条 PC 相对加载在偏移 8 时落点是 0（合规），在偏移 4 时是 −4（不合规）",
      iu.check_seq(seq_ir_of([lit]), by_uid, sem, code_base_offset=8)[0]
      and "不变量 7" in "\n".join(iu.check_seq(seq_ir_of([lit]), by_uid, sem, code_base_offset=4)[1]))
bad_roles = [OrderedDict([("base_regs", [4, 5]), ("idx_reg", 6), ("wb_regs", [7, 4]), ("hot_x", [1, 2, 3, 8]), ("hot_v", [0, 1, 2, 3])]),
             OrderedDict([("base_regs", [4, 5]), ("idx_reg", 6), ("wb_regs", [7, 8, 9]), ("hot_x", [1, 2, 3, 10]), ("hot_v", [0, 1, 2, 3])]),
             OrderedDict([("base_regs", [4, 5]), ("idx_reg", 6), ("wb_regs", [7]), ("hot_x", [1, 2, 3, 7]), ("hot_v", [0, 1, 2, 3])]),
             OrderedDict([("base_regs", [4, 31]), ("idx_reg", None), ("wb_regs", []), ("hot_x", [1, 2, 3, 8]), ("hot_v", [0, 1, 2, 3])])]
role_errs = [iu.check_reg_roles(r) for r in bad_roles]
check("S7 寄存器角色分区写错了会被查出来：wb 与 base 重叠、wb 超过 2 个、hot_x 撞上 wb、通用寄存器编号 31",
      all(e for _, e in role_errs) and "重叠" in role_errs[0][1][0] and "最多 2 个" in role_errs[1][1][0] and "重叠" in role_errs[2][1][0]
      and "超出 0–30" in role_errs[3][1][0], [e for _, e in role_errs])
casp_w = iu.encode_with_regs(CASP32, base_of(CASP32), {"Rt": 4, "Rn": 8, "Rs": 2})
o = iu.seq_ops(CASP32, casp_w)
ldp_w = iu.encode_with_regs(LDP64, base_of(LDP64), {"Rt": 1, "Rn": 4, "Rt2": 2})
o2 = iu.seq_ops(LDP64, ldp_w)
o3 = iu.seq_ops(LDRPOST, iu.encode_with_regs(LDRPOST, 0xF8408000, {"Rt": 11, "Rn": 7}))
o4 = iu.seq_ops(LDRBLIT, iu.encode_with_regs(LDRBLIT, base_of(LDRBLIT), {"Rt": 10, "Rn": 4, "Rm": 6}))
o5 = iu.seq_ops(LDRQ, iu.encode_with_regs(LDRQ, base_of(LDRQ), {"Rt": 1, "Rn": 31}))
check("S8 seq_ops：CASP 的两对寄存器（含隐含的 +1）、LDP 的第二个目标、后索引回写基址、寄存器变址、SP 作基址",
      o["writes_x"] == {2, 3} and o["reads_x"] == {2, 3, 4, 5, 8} and o["base"] == 8 and not o["wb"]
      and o2["writes_x"] == {1, 2} and o2["reads_x"] == {4} and o3["writes_x"] == {7, 11} and o3["wb"] == 7 and o3["base"] == 7
      and o4["index"] == 6 and o4["base"] == 4 and o4["reads_x"] == {4, 6} and o5["base"] == 31 and o5["reads_x"] == set() and not o5["sp_write"],
      (sorted(o["writes_x"]), sorted(o["reads_x"]), o2, o3, o4, o5))
m1 = iu.seq_mem(PRFM_REG, base_of(PRFM_REG) | (1 << 12), sem.get(PRFM_REG["uid"]))
m2 = iu.seq_mem(PRFM_REG, base_of(PRFM_REG) | (1 << 15) | (1 << 12), sem.get(PRFM_REG["uid"]))
m3 = iu.seq_mem(LDRBLIT, base_of(LDRBLIT) | (1 << 12), sem.get(LDRBLIT["uid"]), 1)
m4 = iu.seq_mem(PRFM_IMM, iu.encode_with_regs(PRFM_IMM, base_of(PRFM_IMM), {"Rn": 4}), sem.get(PRFM_IMM["uid"]))
m5 = iu.seq_mem(LITQ, base_of(LITQ) | (0x3F0 << 5), sem.get(LITQ["uid"]), 16)
m6 = iu.seq_mem(LDRPOST, 0xF8400000 | (0x1F8 << 12), sem.get(LDRPOST["uid"]), 8)
ea1, wb1 = iu.mem_address(m1, SB + 0x8000, 8)
ea2, wb2 = iu.mem_address(m2, SB + 0x8000, (1 << 64) - 4)
ea3, wb3 = iu.mem_address(m4, SB + 0x8000)
ea4, wb4 = iu.mem_address(m6, SB + 0x8500)
check("S9 seq_mem / mem_address：PRFM 寄存器变址的 uxtw #3（32 位无符号，左移 3）与 sxtw #3（32 位带符号）、LDRB 变址的 LSL 位、"
      "PRFM 立即数偏移 ×8 与保守包络、PC 相对加载的位移、后索引的负立即数",
      m1["index32"] and not m1["index_signed"] and m1["shift"] == 3 and ea1 == SB + 0x8040 and m2["index_signed"] and ea2 == SB + 0x8000 - 32
      and m3["shift"] == 1 and m4["imm"] == 0 and m4["span"] == 64 and m4["envelope"] and m4["align"] == 16 and ea3 == SB + 0x8000
      and m5["pc_imm"] == 0x3F0 * 4 and m5["span"] == 16 and m6["imm"] == -8 and ea4 == SB + 0x8500 and wb4 == SB + 0x84F8,
      (dict(m1), ea1 - SB, dict(m2), ea2 - SB, dict(m3), dict(m4), dict(m5), dict(m6), wb4 - SB))
bad = seq_ir_of([POST()])
bad["problems"] = ["x"]
msg1 = raises(iu.pack_seq_ir, seq_ir_of([ADD(4, 1, 2)]), tc.pack_testcase, code_base_offset=8)
msg2 = raises(iu.pack_seq_ir, seq_ir_of([lit]), tc.pack_testcase, code_base_offset=4)
msg3 = raises(iu.pack_seq_ir, seq_ir_of(GOOD, code_base_offset=8), tc.pack_testcase, code_base_offset=4)   # GOOD 没有字面量加载，换偏移也合规
msg4 = raises(iu.pack_seq_ir, ir_single, tc.pack_testcase, code_base_offset=8)
check("S10 pack_seq_ir 拒绝不合规的序列：problems 不为空、按传入的 code_base_offset 复核不过；单指令的中间表示不当多指令序列打包",
      msg1 and "受保护" in msg1 and msg2 and "不变量 7" in msg2 and msg3 is None and msg4 is not None, (msg1, msg2, msg3, msg4))
qemu, runner = shutil.which("qemu-aarch64-static"), os.path.join(EL0, "cross", "qemu", "runner_el0.static")
if qemu and os.access(runner, os.X_OK):
    tmp = tempfile.mkdtemp(prefix="seq_")
    try:
        with open(os.path.join(tmp, "cases.bin"), "wb") as f:
            f.write(blob)
        p = subprocess.run([qemu, "-cpu", "max", runner, "--in", os.path.join(tmp, "cases.bin"), "--out", os.path.join(tmp, "r.bin"),
                            "--machine", "qemu-aarch64", "--mem", "none"], capture_output=True, text=True)
        header, data = tc.load_result_file(os.path.join(tmp, "r.bin"))
        r = tc.unpack_result(data[:tc.TESTRESULT_SIZE])
        want = int.from_bytes(tc.golden_bytes(1, 0x8000, 8), "little")
        qemu_ok = p.returncode == 0 and r["signo"] == 5 and r["pc_offset"] == 12 and r["out_x"][9] == 12 and r["out_x"][10] == 19 and r["out_x"][11] == want
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("S11 本机 QEMU 真跑一遍 S2 那条三步链：SIGTRAP、pc_offset = 12（三条指令后面的 BRK #0），x9 = 12、x10 = 19、x11 = 沙箱 0x8000 处的 8 字节", qemu_ok,
          None if qemu_ok else (p.returncode, p.stdout[-300:], p.stderr[-300:], r if header else None))
else:
    skipped.append("S11 本机 QEMU 真跑一遍三步链（没有 qemu-aarch64-static 或 cross/qemu/runner_el0.static）")

# ---------------- P：纯度
tree = ast.parse(open(os.path.join(EL0, "gen", "insn_utils.py"), encoding="utf-8").read())
imports = sorted({(n.names[0].name if isinstance(n, ast.Import) else n.module).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))})
calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
io_names = {"open", "print", "input", "exec", "eval", "__import__"} | {x for x in calls if x.startswith("os_")}
attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
check("P1 纯函数模块：只 import re 与 collections，没有文件 / 进程 / 网络相关的调用", imports == ["collections", "re"]
      and not (calls & io_names) and not (attrs & {"open", "popen", "system", "socket", "write", "read"}), (imports, sorted(calls), sorted(attrs)))

for name in skipped:
    print("跳过 %s" % name)
print("\n合计 %d 项：通过 %d，跳过 %d，没通过 %d" % (passed + failed + len(skipped), passed, len(skipped), failed))
sys.exit(1 if failed else 0)
