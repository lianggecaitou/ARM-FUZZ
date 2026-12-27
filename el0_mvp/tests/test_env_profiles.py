"""tests/test_env_profiles.py —— gen/env_profiles.py 的回归测试（离线：不联网、不起外部进程、不往仓库里写东西）。

    python3 -I tests/test_env_profiles.py

  · 路由：1113 条模板分成 A 209、B 290、C 502、D 24、E 88；A 类里用浮点数据的（FPAtomicOp）是 0 条；
  · 配方：配方 I 12 组（8 边界 + 4 random）、配方 II 10 组（6 + 4），五类各自的组成逐项核对；
  · 端到端：全部模板 × 骨架池里挑出的骨架 × 两套配方逐组实例化，没有一条报错；每条都核对
      访存区间落在安全区里、严格对齐的模板地址对齐、SP 红线、通用寄存器操作数不取 31 号、
      非对齐组真的跨过边界、变址寄存器是受控小偏移、访存要读的那个字确实是极值（用 common/testcase.py 的 golden_bytes 核对）；
  · 数据极值：int_edge 的源寄存器都在整数极值表里；fp_edge 的源寄存器按数据种类由对应的特殊值拼成；
  · 浮点状态：C 类 fp_edge 用默认 FPCR；fpcr_sweep 的值逐档核对，DN=1、AH=0、FIZ=0、不开陷阱；FZ16 只在全员支持 FP16 时出现；
  · nzcv_sweep 把 16 种标志组合都覆盖到；
  · SplitMix64 反解：seed_for_word 对随机的 (序号, 值) 都能反解出来；
  · 可复现：同一组参数两次实例化逐字节相同，换种子、换环境组就不同；
  · case_meta 与 gen_single.case_meta 的键兼容，记的寄存器初值与 TestCase 里的一致。

有检查没通过时退出码为 1。
"""
import importlib.util
import json
import os
import random
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ep = load_mod("env_profiles", os.path.join(EL0, "gen", "env_profiles.py"))
iu, tc = ep.iu, ep.tc
gs = load_mod("gen_single", os.path.join(EL0, "gen", "gen_single.py"))
bp = load_mod("build_skeleton_pool", os.path.join(EL0, "gen", "build_skeleton_pool.py"))

passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def lanes(lo, hi, width):
    """128 位值按 width 字节分通道。"""
    v = (hi << 64) | lo
    return [(v >> (i * width * 8)) & ((1 << (width * 8)) - 1) for i in range(16 // width)]


def made_of(lo, hi, width, values):
    return all(l in values for l in lanes(lo, hi, width))


def made_of_subtype(lo, hi, subtype):
    """reg_pattern(subtype, 任意序号) 拼出来的值：浮点种类每个通道都是该精度的特殊值；simd_int 是某一种宽度的打包整数极值。"""
    if subtype == "simd_int":
        return any(made_of(lo, hi, w, ep.SIMD_INT[w]) for w in (1, 2, 4, 8))
    return made_of(lo, hi, ep.FP_LANES[subtype], ep.FP_SPECIALS[ep.FP_LANES[subtype]])


rows = gs.load_templates(bp.DEFAULT_TEMPLATES)
sem = gs.load_semantics(os.path.join(EL0, "data", "instruction_semantics_v1.jsonl"))
pool = {}
with open(os.path.join(EL0, "s2_boundary", "skeleton_pool", "skeletons.jsonl"), "r", encoding="utf-8") as f:
    for line in f:
        x = json.loads(line, object_pairs_hook=OrderedDict)
        pool.setdefault(x["uid"], []).append(x)
union = [r for r in rows if r["uid"] in pool]

# ---------------------------------------------------------------- 路由与配方
cls_of = {r["uid"]: ep.route(r["semantics"], sem.of(r["uid"])) for r in union}
dist = Counter(cls_of.values())
check("P1 路由：1113 条模板分成 A 209、B 290、C 502、D 24、E 88",
      len(union) == 1113 and dist == {"A": 209, "B": 290, "C": 502, "D": 24, "E": 88}, dict(dist))
check("P2 每条模板都归到五类之一", set(dist) <= set(ep.CLASSES) and len(cls_of) == len(union), sorted(set(dist)))
check("P3 D 类恰好是 sidecar 里 reads_nzcv 为真、又不访存也不用浮点的 24 条",
      sorted(u for u, c in cls_of.items() if c == "D") == sorted(
          r["uid"] for r in union if sem.of(r["uid"]).get("mem_class") == "none" and not r["semantics"]["uses_fp_simd"]
          and sem.of(r["uid"]).get("reads_nzcv") is True))
fp_atomic = [r["uid"] for r in union if cls_of[r["uid"]] == "A" and r["semantics"]["uses_fp_simd"]]
check("P4 A 类里用浮点 / SIMD 数据的（FPAtomicOp）是 0 条", not fp_atomic, fp_atomic)
check("P5 数据极值：A 类按 uses_fp 选 fp_edge / int_edge；B 类 simd_ldst 或 uses_fp 用 fp_edge，其余 int_edge",
      all(ep.data_kind("A", r["semantics"], sem.of(r["uid"])) == ("fp_edge" if r["semantics"]["uses_fp_simd"] else "int_edge")
          for r in union if cls_of[r["uid"]] == "A")
      and all(ep.data_kind("B", r["semantics"], sem.of(r["uid"])) ==
              ("fp_edge" if (sem.of(r["uid"]).get("mem_class") == "simd_ldst" or r["semantics"]["uses_fp_simd"]) else "int_edge")
              for r in union if cls_of[r["uid"]] == "B"))

want = {
    ("I", "A"): ["mem_aligned_boundary"] * 4 + ["<data>"] * 2 + ["nzcv_sweep"] * 2 + ["random"] * 4,
    ("I", "B"): ["mem_aligned_boundary"] * 3 + ["mem_unaligned_boundary"] * 3 + ["<data>"] * 2 + ["random"] * 4,
    ("I", "C"): ["fp_edge"] * 4 + ["fpcr_sweep"] * 4 + ["random"] * 4,
    ("I", "D"): ["int_edge"] * 4 + ["nzcv_sweep"] * 4 + ["random"] * 4,
    ("I", "E"): ["int_edge"] * 6 + ["nzcv_sweep"] * 2 + ["random"] * 4,
    ("II", "A"): ["mem_aligned_boundary"] * 3 + ["<data>"] * 2 + ["nzcv_sweep"] + ["random"] * 4,
    ("II", "B"): ["mem_aligned_boundary"] * 2 + ["mem_unaligned_boundary"] * 2 + ["<data>"] * 2 + ["random"] * 4,
    ("II", "C"): ["fp_edge"] * 3 + ["fpcr_sweep"] * 3 + ["random"] * 4,
    ("II", "D"): ["int_edge"] * 3 + ["nzcv_sweep"] * 3 + ["random"] * 4,
    ("II", "E"): ["int_edge"] * 4 + ["nzcv_sweep"] * 2 + ["random"] * 4,
}
bad = []
for (rec, c), names in want.items():
    for kind in (("fp_edge",) if c == "C" else ("int_edge", "fp_edge") if c == "B" else ("int_edge",)):
        plan = ep.plan_envs(c, rec, kind)
        got = ["<data>" if p["name"] == kind and c in "AB" else p["name"] for p in plan]
        if got != names or sum(p["name"] == "random" for p in plan) != 4 or [p["g"] for p in plan[:1]] != [0]:
            bad.append((rec, c, kind, got))
check("P6 两套配方：五类各自的组成逐项对（配方 I 12 组 = 8 边界 + 4 random，配方 II 10 组 = 6 + 4）", not bad, bad[:2])
plan = ep.plan_envs("B", "I", "int_edge")
check("P7 同名环境里的序号 g 从 0 连续编号",
      [p["g"] for p in plan if p["name"] == "random"] == [0, 1, 2, 3]
      and [(p["name"], p["g"]) for p in plan][:4] == [("mem_aligned_boundary", 0), ("mem_aligned_boundary", 1), ("mem_aligned_boundary", 2),
                                                        ("mem_unaligned_boundary", 0)],
      [(p["name"], p["g"]) for p in plan])

# ---------------------------------------------------------------- 端到端
SEED = 20261225
cases, errs, stats = [], [], Counter()
n_case = 0
for r in union:
    uid, sc = r["uid"], sem.of(r["uid"])
    sk = pool[uid]
    b = [x for x in sk if x["slot_type"] == "boundary"]
    rd = [x for x in sk if x["slot_type"] == "random"]
    sel = ([b[0], b[-1]] if len(b) >= 2 else b) + rd[:1]                    # Stage 2A 的选法
    sel = sel + [b[0]]                                                        # 再多试一个游标
    for recipe in ep.RECIPES:
        for x in sel:
            for e in range(12 if recipe == "I" else 10):
                n_case += 1
                cursor = x["idx"] + (1 if x is sel[-1] else 0)
                try:
                    ir, info = ep.instantiate(r, sc, x, e, recipe, SEED, n_case, fp16_all=True, cursor=cursor)
                    blob = iu.pack_ir(ir, tc.pack_testcase)
                except Exception as ex:
                    errs.append((uid, x["asm"], recipe, e, repr(ex)[:160]))
                    continue
                cases.append((r, sc, x, recipe, e, ir, info, blob))
                stats["env:" + info["env_profile"]] += 1
                for key in ("envelope", "fallback", "sp_base", "unaligned_only"):
                    stats[key] += info[key]
check("E1 端到端：1113 条模板 × 4 个骨架 × 两套配方逐组实例化，共 %d 个用例，没有一条报错" % n_case, not errs, errs[:3])

bad = []


def flag(cond, *what):
    if not cond:
        bad.append(what)


def gpr_sources(r, ir):
    """作为数据的通用寄存器操作数（不含基址、变址、后索引的 Rm、31 号）：[(编号, 在数据操作数里的序号)]。"""
    form = (iu.addressing(r) or {}).get("form")
    groups = {b["name"]: b for b in r["bitfields"]}
    out, si = [], 0
    for op in iu.operands(r):
        b = op["bitfield"]
        if op["kind"] == "reg_gpr" and op["role"] == "m" and form in ("regoff", "regpost"):
            continue
        if "R" not in b["access"] or b["is_mem_base"] or b["is_mem_index"]:
            continue
        if op["kind"] == "reg_gpr":
            n = ir["reg_map"][b["name"]]
            if n != 31:
                out.append((n, si))
        si += op["members"] if op["kind"] != "reg_gpr" else 1
    return out, si


for r, sc, x, recipe, e, ir, info, blob in cases:
    uid = r["uid"]
    groups = {b["name"]: b for b in r["bitfields"]}
    t, span, al = info["target_off"], info["span"], info["align"]
    if t is not None:
        lo, hi = ep.SAFE
        flag(lo <= t and t + span <= hi, uid, "访问区间不在安全区", t, span)
        flag(lo <= info["base_off"] < hi, uid, "基址不在安全区", info["base_off"])
        flag(info["writeback"] is None or lo <= info["writeback"] < hi, uid, "写回值不在安全区", info["writeback"])
        flag(not (sc["align_strict"] and t % al), uid, "严格对齐的模板地址没对齐", t, al)
        env = info["env_profile"]
        if info["sp_base"]:
            flag(info["base_off"] % 16 == 0 and ep.SP_RANGE[0] <= info["base_off"] <= ep.SP_RANGE[1], uid, "SP 作基址越线", info["base_off"])
            flag(info["writeback"] is None or (info["writeback"] % 16 == 0 and ep.SP_RANGE[0] <= info["writeback"] <= ep.SP_RANGE[1]),
                 uid, "写回 SP 越线", info["writeback"])
            flag(ir["init_sp"] == tc.SANDBOX_ADDR + info["base_off"] and list(ir["mem_base"]) == ["sp"], uid, "SP 的值与说明不一致")
            flag(env != "mem_unaligned_boundary", uid, "非对齐组用了 SP 作基址")
        else:
            flag(ir["init_sp"] == tc.SANDBOX_ADDR + ep.SP_DEFAULT, uid, "SP 不是默认值")
            flag(int(info["mem_base"], 16) == tc.SANDBOX_ADDR + info["base_off"], uid, "mem_base 与 base_off 不一致")
        if env == "mem_aligned_boundary" and not info["fallback"]:
            flag(any(t == bb or t + al == bb for bb in ep.BOUNDARIES), uid, "对齐边界组的 target 不在候选点上", t, al)
        if env == "mem_unaligned_boundary" and span > 1:
            flag(any(t < bb < t + span for bb in ep.BOUNDARIES), uid, "非对齐组没有跨过边界", t, span)
        if env == "mem_unaligned_boundary":
            flag(info["unaligned_only"] == (span <= 1), uid, "unaligned_only 标记不对", span)
        if info["index_value"] is not None:
            allowed = ep.INDEX_VALUES_UNALIGNED if env == "mem_unaligned_boundary" else ep.INDEX_VALUES
            flag(info["index_value"] in allowed, uid, "变址不是受控小偏移", info["index_value"])
            flag(len(ir["mem_index"]) == 1 and all(ir["init_x"][int(k[1:])] == info["index_value"] & ep.MASK64 for k in ir["mem_index"]),
                 uid, "变址寄存器的值不对", dict(ir["mem_index"]))
            rm = [b for b in groups.values() if b["kind"] == "reg_gpr" and b["name"] == "Rm"]
            flag(bool(rm) and rm[0]["width"] in (4, 5), uid, "没有 Rm 位域却有变址")
            if rm and rm[0]["width"] == 4:                                   # Wm 形式：只取非负，免得按 32 位扩展成巨大的偏移
                flag(info["index_value"] >= 0, uid, "Wm 变址取了负数")
        if info["seed_word"] is not None:
            nb = min(8 - t % 8, span or 8)
            got = int.from_bytes(tc.golden_bytes(ir["mem_seed"], t, nb), "little")
            exp_v = (ep.INT_EDGE[(info["env_g"] + info["skeleton_cursor"]) % len(ep.INT_EDGE)] if info["data_kind"] == "int_edge"
                     else ep.reg_pattern(info["subtype"] or "f64", info["env_g"] + info["skeleton_cursor"])[0])
            flag(got == (exp_v & ((1 << (nb * 8)) - 1)), uid, "访存要读的字不是极值", hex(got))
        flag(info["mem_base"] is not None and info["target_ea"] == "0x%016X" % (tc.SANDBOX_ADDR + t), uid, "target_ea 不对")
        if info["writeback"] is not None:
            flag(info["writeback_ea"] == "0x%016X" % (tc.SANDBOX_ADDR + info["writeback"]), uid, "writeback_ea 不对")
    else:
        flag(info["mem_base"] is None and info["target_ea"] is None and ir["init_sp"] == tc.SANDBOX_ADDR + ep.SP_DEFAULT,
             uid, "不访存的用例带了访存说明")
    for name, num in ir["reg_map"].items():
        if groups[name]["kind"] == "reg_gpr":
            flag(num != 31 or (info["sp_base"] and groups[name]["is_mem_base"]), uid, "通用寄存器操作数取了 31 号", name)
        else:
            flag(0 <= num <= 31, uid, "向量寄存器编号越界")
    n_regs = sum(op["members"] for op in iu.operands(r)) - sum(       # 各操作数连寄存器列表的成员一起，减去落在 31 号（SP）上的
        1 for name, num in ir["reg_map"].items() if num == 31 and groups[name]["kind"] == "reg_gpr")
    flag(not ir["problems"] and len(blob) == tc.TESTCASE_SIZE and len(ir["regs"]) == n_regs, uid, "编码不合规、长度不对或 regs 条数不对",
         len(ir["regs"]), n_regs)
check("E2 逐条核对：访存区间、基址、写回值都在安全区；严格对齐；SP 红线；边界组落在候选点上；非对齐组真的跨过边界；变址是受控小偏移；读的内存字是极值",
      not bad, bad[:4])
check("E3 这次端到端里触发保守 64 字节包络的 %d 个、走确定性回退的 %d 个（都应当是 0）" % (stats["envelope"], stats["fallback"]),
      stats["envelope"] == 0 and stats["fallback"] == 0 and stats["sp_base"] > 100, dict(stats))
none_acc = [r for r in union if r["semantics"].get("is_memory") and r["semantics"].get("memory_access_bytes") is None]
qpair = [r for r in none_acc if r["mnemonic"] in ("LDP", "STP", "LDNP", "STNP")]
check("E4 access_bytes 为空的访存模板 %d 条全是 simd_ldst：Q 寄存器成对访存的 %d 条在骨架池里记着 32 字节，"
      "其余 %d 条每条骨架都能从反汇编算出确切字节数（都用不到保守包络）" % (len(none_acc), len(qpair), len(none_acc) - len(qpair)),
      len(none_acc) == 78 and len(qpair) == 8 and all(sem.of(r["uid"]).get("mem_class") == "simd_ldst" for r in none_acc)
      and all(x.get("access_bytes") == 32 for r in qpair for x in pool[r["uid"]])
      and all(isinstance(iu.ldst_bytes(x["asm"]), int) for r in none_acc if r not in qpair for x in pool[r["uid"]]))
lit_uids = {r["uid"] for r in union if (iu.addressing(r) or {}).get("form") == "literal"}
check("E5 字面量加载与预取 %d 条：不设基址、不动 SP，说明里没有访存地址" % len(lit_uids),
      len(lit_uids) == 7 and all(i["target_ea"] is None and i["mem_base"] is None for r, sc, x, rec, e, ir, i, b in cases if r["uid"] in lit_uids))
check("E6 SP 作基址的用例 %d 个，基址一律 16 字节对齐、在 [%#x, %#x] 里" % (stats["sp_base"], *ep.SP_RANGE), stats["sp_base"] > 100)

# ---------------------------------------------------------------- 数据极值
bad = []
for r, sc, x, recipe, e, ir, info, blob in cases:
    kind, env = info["data_kind"], info["env_profile"]
    if env == "random":
        continue
    pair = env == "int_edge" and (info["env_g"] + info["skeleton_cursor"]) % 2 == 1
    src, _ = gpr_sources(r, ir)
    for si, (num, order) in enumerate(src):
        if kind == "int_edge" and (not pair or order == 0) and ir["init_x"][num] not in ep.INT_EDGE:
            bad.append((r["uid"], "x%d" % num, hex(ir["init_x"][num])))
    if kind == "fp_edge" and info["subtype"]:
        ops = iu.operands(r)
        toks = iu.reg_tokens(x["asm"])
        exp = [(op, j) for op in ops for j in range(op["members"])]
        si = 0
        for op, tok in zip([o for o, _ in exp], toks):
            b = op["bitfield"]
            if op["kind"] == "reg_gpr" and op["role"] == "m" and (iu.addressing(r) or {}).get("form") in ("regoff", "regpost"):
                continue
            if "R" not in b["access"] or b["is_mem_base"] or b["is_mem_index"]:
                continue
            if op["kind"] == "reg_simd":
                for j in range(op["members"]):
                    num = (ir["reg_map"][b["name"]] + j) % 32
                    lo, hi = ir["init_v"][num]
                    okv = made_of(lo, hi, tok["esize"], ep.lane_specials(tok["esize"])) if tok["indexed"] \
                        else made_of_subtype(lo, hi, info["subtype"])
                    if not okv:
                        bad.append((r["uid"], "v%d" % num, "%016X%016X" % (hi, lo), info["subtype"], bool(tok["indexed"])))
            si += 1
check("D1 数据极值：除 random 组外，int_edge 的通用寄存器源都在整数极值表里（第二种轮换只有第一个源是极值）；fp_edge 的向量寄存器源由对应的特殊值拼成",
      not bad, bad[:3])

sub = Counter()
for r, sc, x, recipe, e, ir, info, blob in cases:
    if info["env_profile"] == "fp_edge":
        sub[(info["class"], recipe, info["env_g"], info["subtype"])] += 1
order4 = ("f64", "f32", "f16", "simd_int")
check("D2 C 类 fp_edge 配方 I 的 4 组依次是 f64、f32、f16、simd_int",
      all(sub.get(("C", "I", g, st)) for g, st in enumerate(order4))
      and not [k for k in sub if k[:2] == ("C", "I") and k[3] != order4[k[2]]], sorted(k for k in sub if k[:2] == ("C", "I")))
check("D3 A / B 类的 fp_edge 只有 f64、simd_int（FP16 寄存器形式的访存是 f16），A 类一条也没有",
      set(st for (c, rec, g, st) in sub if c == "B") <= {"f64", "simd_int", "f16"} and not any(c == "A" for (c, rec, g, st) in sub),
      sorted(set((c, st) for (c, rec, g, st) in sub)))

# ---------------------------------------------------------------- 浮点状态与标志位
bad, seen = [], Counter()
for r, sc, x, recipe, e, ir, info, blob in cases:
    f = int(info["fpcr"], 16)
    if not (f & (1 << 25) and not f & 0x1 and not f & 0x800E):
        bad.append((r["uid"], "FPCR 不满足 DN=1、AH=0、FIZ=0、不开陷阱", hex(f)))
    if not (info["class"] == "C" and info["env_profile"] in ("fpcr_sweep", "random")) and f != ep.FPCR_DEFAULT:
        bad.append((r["uid"], "不该动 FPCR 的环境动了 FPCR", hex(f)))
    if f & ep.FPCR_FZ16 and not (info["class"] == "C" and info["env_profile"] in ("fpcr_sweep", "random")):
        bad.append((r["uid"], "FZ16 出现在不该出现的地方", hex(f)))
    if info["class"] == "C":
        seen[(info["env_profile"], recipe, info["env_g"], info["fpcr"])] += 1
    if info["env_profile"] == "nzcv_sweep":
        seen[("nzcv", info["env_g"], int(info["nzcv"], 16) >> 28)] += 1
check("F1 全部用例的 FPCR：DN=1、AH=0、FIZ=0、不开异常陷阱；除 C 类的 fpcr_sweep / random 外一律是默认值；FZ16 只出现在 C 类的 fpcr_sweep / random",
      not bad, bad[:3])
sweep = sorted(k[3] for k in seen if k[:2] == ("fpcr_sweep", "I"))
check("F2 C 类 fpcr_sweep（配方 I）：前 3 组是 RP / RM / RZ，第 4 组在 0x03080000、0x02080000、0x03000000 之间轮换",
      {k[3] for k in seen if k[:3] == ("fpcr_sweep", "I", 0)} == {"0x02400000"}
      and {k[3] for k in seen if k[:3] == ("fpcr_sweep", "I", 1)} == {"0x02800000"}
      and {k[3] for k in seen if k[:3] == ("fpcr_sweep", "I", 2)} == {"0x02C00000"}
      and {k[3] for k in seen if k[:3] == ("fpcr_sweep", "I", 3)} == {"0x03080000", "0x02080000", "0x03000000"}, sweep)
check("F2b C 类 fpcr_sweep（配方 II）：3 组 × 不同游标把 FPCR_SWEEP_II_FP16 的 9 个值（RMode 4 档 × FZ，加 FZ16 的 3 个）都覆盖到",
      {k[3] for k in seen if k[:2] == ("fpcr_sweep", "II")} == {"0x%08X" % v for v in ep.FPCR_SWEEP_II_FP16},
      sorted({k[3] for k in seen if k[:2] == ("fpcr_sweep", "II")}))
check("F3 C 类 fp_edge 组的 FPCR 都是默认值 0x02000000", not [k for k in seen if k[0] == "fp_edge" and k[3] != "0x02000000"])
check("F4 nzcv_sweep：各组 × 不同游标把 16 种 NZCV 组合都覆盖到了",
      {k[2] for k in seen if k[0] == "nzcv"} == set(range(16)), sorted({k[2] for k in seen if k[0] == "nzcv"}))
rn = {int(k[3], 16) for k in seen if k[0] == "random"}
check("F5 C 类 random 组的 FPCR（%d 种）都在主轨约束内：除 RMode、FZ、FZ16 外的位与默认值相同" % len(rn),
      len(rn) > 4 and all((f & ~0x01C80000) == ep.FPCR_DEFAULT for f in rn), sorted(hex(f) for f in rn))
check("F6 除 nzcv_sweep 外 NZCV 是随机的 4 位，nzcv_sweep 里就是 (游标 + 8g) mod 16",
      all(int(i["nzcv"], 16) >> 28 == (i["skeleton_cursor"] + 8 * i["env_g"]) % 16 for *_, ir, i, b in cases
          if i["env_profile"] == "nzcv_sweep")
      and len({i["nzcv"] for *_, ir, i, b in cases if i["env_profile"] == "random"}) > 10)
bad = []
n16 = 0
for r in union:
    if cls_of[r["uid"]] != "C":
        continue
    for e in range(12):
        for k in (0, 1, 2, 3, 4):
            ir, info = ep.instantiate(r, sem.of(r["uid"]), pool[r["uid"]][0], e, "I", SEED, 1, fp16_all=False, cursor=k)
            f = int(info["fpcr"], 16)
            n16 += 1
            if f & ep.FPCR_FZ16 or (f & ~0x01C00000) != ep.FPCR_DEFAULT:
                bad.append((r["uid"], e, hex(f)))
check("F7 全员不支持 FP16 的桶（fp16_all=False）：%d 个用例的 FPCR 都没有 FZ16，第 4 组 fpcr_sweep 是 0x03000000" % n16,
      not bad and ep.fpcr_slot4(5, False) == ep.FPCR_FZ, bad[:3])

# ---------------------------------------------------------------- SplitMix64 反解
rng = random.Random(7)
pairs = [(rng.randrange(tc.SANDBOX_SIZE // 8), rng.getrandbits(64)) for _ in range(200)]
check("S1 SplitMix64 反解：200 组随机的 (字的序号, 值) 都能让沙箱初始镜像的那个字等于指定的值",
      all(tc.golden_bytes(ep.seed_for_word(i, v), i * 8, 8) == v.to_bytes(8, "little") for i, v in pairs))
ok = True
for off in (0, 1, 3, 7, 8, 0x1234, 0xFFEF):
    v = rng.getrandbits(64)
    seed, wi = ep.mem_seed_for(off, v, 8)
    got = tc.golden_bytes(seed, off, min(8, 8 - off % 8))
    ok &= got == (v & ((1 << (8 * len(got))) - 1)).to_bytes(len(got), "little") and wi == off // 8
check("S2 mem_seed_for：对齐的、跨字的 target 都让 target 起的字节等于指定值的低位字节", ok)
bad, n_off = [], 0
for r, sc, x, recipe, e, ir, info, blob in cases:
    addr = iu.addressing(r)
    if addr and addr["field"] and addr["form"] != "literal":
        n_off += 1
        got = iu.offset_bytes(addr, iu.field_of(ir["insn_word"], addr["field"]), info["access_bytes"])
        if got != info["eff_offset"] or abs(got) > bp.OFFSET_CAP:
            bad.append((r["uid"], got, info["eff_offset"]))
check("S3 带偏移立即数的 %d 条用例：立即数 × 倍数就是说明里记的有效偏移，绝对值不超过 0x%X" % (n_off, bp.OFFSET_CAP), not bad, bad[:3])
env = ep.address_engine(OrderedDict(form="base", field=None, signed=False, scale=None, pair=False, fixed=0, label=None), 0, None,
                        OrderedDict(mem_class="load"), "random", 0, 0, random.Random(1))
check("S4 地址引擎在 access_bytes 判不出时走保守包络：span 64 字节、对齐 16 字节，并标 envelope",
      env["envelope"] and env["span"] == ep.ENVELOPE_SPAN and env["align"] == ep.ENVELOPE_ALIGN, dict(env))
check("S5 fill_lanes：1 字节通道填满 16 个、8 字节通道填满 2 个，值都截到通道宽度以内",
      ep.fill_lanes(1, [ep.MASK64], 0) == [ep.MASK64, ep.MASK64] and ep.fill_lanes(8, [1, 2], 0) == [1, 2]
      and ep.fill_lanes(2, [0x12345], 0)[0] == 0x2345 * (1 + 2 ** 16 + 2 ** 32 + 2 ** 48))

# ---------------------------------------------------------------- 可复现
r0 = next(r for r in union if cls_of[r["uid"]] == "B")
s0 = pool[r0["uid"]][0]
ir1, i1 = ep.instantiate(r0, sem.of(r0["uid"]), s0, 0, "I", SEED, 7, cursor=0)
ir2, i2 = ep.instantiate(r0, sem.of(r0["uid"]), s0, 0, "I", SEED, 7, cursor=0)
ir3, _ = ep.instantiate(r0, sem.of(r0["uid"]), s0, 0, "I", SEED + 1, 7, cursor=0)
ir4, _ = ep.instantiate(r0, sem.of(r0["uid"]), s0, 1, "I", SEED, 7, cursor=0)
ir5, _ = ep.instantiate(r0, sem.of(r0["uid"]), s0, 0, "I", SEED, 7, cursor=5)
check("R1 可复现：同一组参数两次实例化，TestCase 逐字节相同、说明相同",
      iu.pack_ir(ir1, tc.pack_testcase) == iu.pack_ir(ir2, tc.pack_testcase) and i1 == i2 and json.dumps(i1, sort_keys=True, default=list))
check("R2 换种子、换环境组、换游标，TestCase 就不同",
      len({iu.pack_ir(x, tc.pack_testcase) for x in (ir1, ir3, ir4, ir5)}) == 4)
check("R3 骨架池里的 word 是 \"0x%08X\" 形式的字符串，instantiate 也认",
      isinstance(s0["word"], str) and iu.pack_ir(ir1, tc.pack_testcase) ==
      iu.pack_ir(ep.instantiate(r0, sem.of(r0["uid"]), OrderedDict(s0, word=int(s0["word"], 16)), 0, "I", SEED, 7)[0], tc.pack_testcase))

# ---------------------------------------------------------------- case_meta
bad = []
need = ("case_id", "kind", "mnemonic", "top_group", "encoding", "asm", "shape_match", "uid", "sample", "required_features", "fields", "regs",
        "mem_base", "mem_index", "sem", "has_decode_undef", "mem_seed", "init_nzcv",
        "batch_id", "round_id", "phase", "bucket_id", "skeleton_word", "slot_type", "skeleton_cursor", "seed", "env_profile", "fpcr", "target_ea")
for r, sc, x, recipe, e, ir, info, blob in cases[::53]:
    m = ep.case_meta(ir, r, x, x["asm"], True, OrderedDict(batch_id="t", round_id=0, phase="2A", bucket_id="b"))
    missing = [k for k in need if k not in m]
    if missing:
        bad.append((r["uid"], "缺 " + ",".join(missing)))
        continue
    if not (m["case_id"] == ir["case_id"] and m["encoding"] == "0x%08X" % ir["insn_word"] and m["kind"] == "pool"
            and m["mem_base"] == OrderedDict((k, "0x%016X" % v) for k, v in ir["mem_base"].items())
            and m["mem_index"] == OrderedDict((k, "0x%016X" % v) for k, v in ir["mem_index"].items())
            and m["skeleton_word"] == "0x%08X" % int(x["word"], 16) and m["skeleton_cursor"] == info["skeleton_cursor"]
            and m["seed"] == SEED and m["batch_id"] == "t" and m["phase"] == "2A" and m["sample"] == x["idx"]
            and m["mem_seed"] == "0x%016X" % ir["mem_seed"] and m["init_nzcv"] == "0x%08X" % ir["nzcv"] and m["fpcr"] == info["fpcr"]
            and m["sem"]["is_load"] == r["semantics"]["is_load"] and m["has_decode_undef"] == r["semantics"]["has_decode_undef"]
            and list(m["fields"]) == list(ir["fields"]) and m["target_ea"] == info["target_ea"]):
        bad.append((r["uid"], "值不对"))
check("M1 case_meta：与 gen_single.case_meta 的键兼容，另带任务六的字段；批次说明原样并入；编码、mem_base、mem_index、骨架字、游标、种子都对",
      not bad, bad[:3])
m0 = ep.case_meta(ir1, r0, s0, s0["asm"], True)
check("M2 case_meta 的 regs 与 TestCase 里的初值一致（x 按低 64 位、v 按 128 位），能被 json.dumps 序列化",
      all(int(v, 16) == ir1["init_x"][int(k[1:])] for k, v in m0["regs"].items() if k[0] == "x")
      and all(int(v, 16) == (ir1["init_v"][int(k[1:])][1] << 64 | ir1["init_v"][int(k[1:])][0]) for k, v in m0["regs"].items() if k[0] == "v")
      and bool(json.loads(json.dumps(m0))))

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
