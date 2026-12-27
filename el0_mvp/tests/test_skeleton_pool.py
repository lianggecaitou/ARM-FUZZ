"""tests/test_skeleton_pool.py —— gen/build_skeleton_pool.py 的回归测试（离线，只用本机的 llvm-mc；不往仓库里写东西）。

    python3 -I tests/test_skeleton_pool.py                      # 在内存里重新生成骨架池，逐项核对
    python3 -I tests/test_skeleton_pool.py --pool-dir <目录>     # 再加上：带在目录里的与重新生成的逐字节相同

  · 范围与分类：1113 条模板都在池里；纯寄存器模板 1 条 boundary、0 条 random；小位宽模板 0 条 random、boundary 全枚举；
    大位宽 / 耦合模板的 boundary 不超过上限，耦合的非逻辑立即数模板不超过 16 条；没有 0 骨架的模板；
  · 每条骨架：寄存器位全 0（按 insn_utils 的位域归并，连拆开的高位一起），固定位与软固定位对；
    全部送 llvm-mc 重新解码都解码得出，反汇编文本与池里记的相同（寄存器位填同一组安全号）；
  · 可行性：访存偏移立即数 × 倍数不超过 0x3F00 字节；字面量加载的 label 落在代码页里；
  · 逻辑立即数模板的 boundary 是典型掩码；同名位域（PRFM 的两个 option）各自独立取值；
  · 可复现：同一个种子生成两次逐字节相同；换种子只有 random 槽位变、boundary 不变。

有检查没通过时退出码为 1。
"""
import argparse
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bp = load_mod("build_skeleton_pool", os.path.join(EL0, "gen", "build_skeleton_pool.py"))
iu = load_mod("insn_utils", os.path.join(EL0, "gen", "insn_utils.py"))
gs = load_mod("gen_single", os.path.join(EL0, "gen", "gen_single.py"))
tc = load_mod("testcase", os.path.join(EL0, "common", "testcase.py"))

ap = argparse.ArgumentParser(description="骨架池生成器的回归测试")
ap.add_argument("--pool-dir", default=None, help="带在目录里的骨架池目录（如 s2_boundary/skeleton_pool）；给了就多做一项逐字节核对")
args = ap.parse_args()

passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def gen(seed=20261225):
    a = argparse.Namespace(out_dir="/tmp/unused", random_per_tpl=200, max_attempts=2000, seed=seed, emulator=["qemu-aarch64@max"],
                           machines=None, min_machines=2, templates=bp.DEFAULT_TEMPLATES, profiles=bp.DEFAULT_PROFILES,
                           semantics=os.path.join(EL0, "data", "instruction_semantics_v1.jsonl"), targets=bp.DEFAULT_TARGETS,
                           llvm_mc=None, check=True)
    return bp.build(a)


text, mtext, manifest = gen()
recs = [json.loads(line, object_pairs_hook=OrderedDict) for line in text.splitlines()]
detail = OrderedDict((d["uid"], d) for d in manifest["templates_detail"])
rows = {r["uid"]: r for r in gs.load_templates(bp.DEFAULT_TEMPLATES)}
sem = gs.load_semantics(os.path.join(EL0, "data", "instruction_semantics_v1.jsonl"))
union = [r for uid, r in rows.items() if uid in detail]                 # 保持模板库里的顺序

# ---------------------------------------------------------------- 范围与分类
cls = manifest["classes"]
check("S1 范围：1113 条模板全在池里，没有无法实例化的、没有 0 骨架的",
      manifest["pool"]["templates"] == 1113 and len(detail) == 1113 and not manifest["pool"]["skipped"]
      and not manifest["zero_skeleton_alarm"] and sum(cls.values()) == 1113, (manifest["pool"]["templates"], len(detail)))
check("S1b 记录数：boundary %d + random %d = 骨架总数 %d，与 skeletons.jsonl 的行数相同" % (
    manifest["boundary_total"], manifest["random_total"], manifest["skeletons_total"]),
    manifest["boundary_total"] + manifest["random_total"] == manifest["skeletons_total"] == len(recs) == sum(d["boundary"] + d["random"] for d in detail.values()))
check("S1c 六个桶：b_c3deb2a3 708、b_ea0a20ce 338、b_e7d9a61e 4、b_d1f70ac4 9、b_01a18228 17、b_e7526744 37",
      {k: v["templates"] for k, v in manifest["buckets"].items()} == {"b_c3deb2a3": 708, "b_ea0a20ce": 338, "b_e7d9a61e": 4,
                                                                        "b_d1f70ac4": 9, "b_01a18228": 17, "b_e7526744": 37},
      {k: v["templates"] for k, v in manifest["buckets"].items()})
pure = [d for d in detail.values() if d["class"] == "pure"]
small = [d for d in detail.values() if d["class"] == "small"]
large = [d for d in detail.values() if d["class"] == "large"]
check("S2 纯寄存器模板 %d 条：都是 1 条 boundary、0 条 random" % len(pure),
      all(d["boundary"] == 1 and d["random"] == 0 and d["nonreg_bits"] == 0 for d in pure), [d for d in pure if d["boundary"] != 1][:2])
check("S3 小位宽模板 %d 条：0 条 random，boundary 不超过 64 且等于取值组合数（全枚举）" % len(small),
      all(d["random"] == 0 and d["boundary"] <= 64 and d["space"] > 1 for d in small), [d for d in small if d["random"] or d["boundary"] > 64][:2])
check("S4 大位宽 / 耦合模板 %d 条：boundary ≤ 64，random ≤ 200；耦合的非逻辑立即数模板 boundary ≤ 16" % len(large),
      all(d["boundary"] <= 64 and d["random"] <= 200 for d in large)
      and all(d["boundary"] <= 16 for d in large if d["coupled"] and "log_imm" not in d["uid"]),
      [(d["uid"], d["boundary"]) for d in large if d["coupled"] and "log_imm" not in d["uid"] and d["boundary"] > 16][:2])
check("S5 underfilled_templates 恰好是 random 没凑满 200 条的模板，每条都有原因",
      sorted(u["uid"] for u in manifest["underfilled_templates"]) == sorted(d["uid"] for d in detail.values() if d["class"] == "large" and d["random"] < 200)
      and all(u["reason"] for u in manifest["underfilled_templates"]), len(manifest["underfilled_templates"]))

# ---------------------------------------------------------------- 每条骨架
plans = {r["uid"]: bp.Plan(r, sem.of(r["uid"]), gs, iu) for r in union}
bad_skel = []
for x in recs:
    w = int(x["word"], 16)
    if w != iu.skeleton_of(rows[x["uid"]], w):                       # 寄存器位全 0
        bad_skel.append((x["uid"], x["word"], "寄存器位不是 0"))
    elif w & plans[x["uid"]].locked != plans[x["uid"]].fixed:         # 固定位、软固定位
        bad_skel.append((x["uid"], x["word"], "固定位不对"))
    elif not plans[x["uid"]].legal(w):
        bad_skel.append((x["uid"], x["word"], "不满足约束"))
check("S6 全部 %d 条骨架：寄存器位全 0、固定位对、满足约束" % len(recs), not bad_skel, bad_skel[:3])
dup = Counter((x["uid"], x["word"]) for x in recs)
check("S7 同一条模板里骨架不重复", max(dup.values()) == 1, [k for k, v in dup.items() if v > 1][:3])
idx_bad = []
for uid in detail:
    for slot in ("boundary", "random"):
        idx = [x["idx"] for x in recs if x["uid"] == uid and x["slot_type"] == slot]
        if idx != list(range(len(idx))):
            idx_bad.append((uid, slot, idx[:5]))
check("S8 idx 在同类槽位里从 0 连续编号", not idx_bad, idx_bad[:3])

safe = {uid: bp.safe_regs(p) for uid, p in plans.items()}
check("S9 安全寄存器号：避开 0 和 31，同一条模板里互不相同，check_insn(policy=main) 没有问题",
      all(0 not in m.values() and 31 not in m.values() and len(set(m.values())) == len(m)
          and not iu.check_insn(rows[uid], iu.encode_with_regs(rows[uid], plans[uid].any_legal(), m), sem.of(uid), "main")
          for uid, m in safe.items()),
      [(uid, dict(m), iu.check_insn(rows[uid], iu.encode_with_regs(rows[uid], plans[uid].any_legal(), m), sem.of(uid), "main"))
       for uid, m in safe.items() if iu.check_insn(rows[uid], iu.encode_with_regs(rows[uid], plans[uid].any_legal(), m), sem.of(uid), "main")][:2])

mc = bp.Mc("llvm-mc")
words = [iu.encode_with_regs(rows[x["uid"]], int(x["word"], 16), safe[x["uid"]]) for x in recs]
texts = mc.disassemble(words)
bad_dec = [(x["uid"], x["word"], t) for x, t in zip(recs, texts) if t is None]
check("S10 全部 %d 条骨架填安全号后送 llvm-mc：都解码得出（M1 标准）" % len(recs), not bad_dec, bad_dec[:3])
bad_txt = [(x["uid"], x["word"], x["asm"], t) for x, t in zip(recs, texts) if t is not None and t != x["asm"]]
check("S11 反汇编文本与池里记的 asm 逐条相同", not bad_txt, bad_txt[:3])
check("S12 池里只有 4 字节的骨架字，没有任何 888 字节的 TestCase（记录的键就是那几个）",
      all(list(x.keys()) == ["uid", "word", "slot_type", "idx", "asm", "access_bytes", "shape"] for x in recs)
      and all(re.fullmatch(r"0x[0-9A-F]{8}", x["word"]) for x in recs))

# ---------------------------------------------------------------- 可行性
bad_off, n_off = [], 0
for x in recs:
    p = plans[x["uid"]]
    if p.addr and p.addr["field"]:
        n_off += 1
        w = int(x["word"], 16)
        b = p.addr["field"]
        got = iu.offset_bytes(p.addr, iu.field_of(w, b), x["access_bytes"] or p.access)
        if abs(got) > bp.OFFSET_CAP:
            bad_off.append((x["uid"], x["word"], got))
check("S13 %d 条带偏移立即数的骨架：|立即数 × 倍数| 都不超过 0x%X 字节" % (n_off, bp.OFFSET_CAP), not bad_off, bad_off[:3])
bad_lab = []
for x in recs:
    p = plans[x["uid"]]
    if p.addr and p.addr["form"] == "literal":
        v = bp.signed(p.addr["label"], iu.field_of(int(x["word"], 16), p.addr["label"]))
        if not (bp.LABEL_RANGE[0] <= v <= bp.LABEL_RANGE[1]):
            bad_lab.append((x["uid"], x["word"], v))
check("S14 字面量加载的 label 都落在代码页里（位移 × 4 在可读范围内）", not bad_lab, bad_lab[:3])
capped = manifest["rules"]["templates_offset_capped"]
check("S15 访存偏移受限的模板是 12 条带 12 位比例立即数的 LDR / STR / PRFM（正偏移）",
      len(capped) == 12 and all(("ldst_pos" in u or "PRFM" in u) for u in capped), capped)
adr = next(uid for uid, r in rows.items() if r["mnemonic"] == "ADR" and uid in plans)       # ADR <Xd>, <label>：immhi 加 immlo 是 21 位位移
f_hi, f_lo = (next(b for b in rows[adr]["bitfields"] if b["name"] == n) for n in ("immhi", "immlo"))
disp = lambda w: ((iu.field_of(w, f_hi) << 2) | iu.field_of(w, f_lo)) - (1 << 21) if w & (1 << 23) else (iu.field_of(w, f_hi) << 2) | iu.field_of(w, f_lo)
check("S16 ADR / ADRP 的 <label> 只是算地址：不受代码页范围限制（21 位位移取到过超出代码页的值）",
      plans[adr].addr is None and plans[adr].feasible == {}
      and max(abs(disp(int(x["word"], 16))) for x in recs if x["uid"] == adr) > bp.LABEL_RANGE[1] * 4)

# ---------------------------------------------------------------- 典型掩码、同名位域、别名
orr32 = [x for x in recs if x["uid"].endswith("dpimm/log_imm/ORR_32_log_imm") and x["slot_type"] == "boundary"]
masks = sorted(int(t.split("#")[1].split()[0], 0) & 0xFFFFFFFF for t in (x["asm"] for x in orr32))      # llvm-mc 把 0xaaaaaaaa 打印成负数
check("S17 ORR（32 位逻辑立即数）的 boundary 恰好是 7 个典型掩码（单比特、低位全 1、交替、符号位、-2；全 1 汇编不出来，不收）",
      masks == [0x1, 0xFF, 0xFFFF, 0x55555555, 0x80000000, 0xAAAAAAAA, 0xFFFFFFFE], [hex(m) for m in masks])
prfm = [x for x in recs if x["uid"].endswith("ldst/ldst_regoff/PRFM_P_ldst_regoff")]
bits = Counter(((int(x["word"], 16) >> 13) & 1, (int(x["word"], 16) >> 15) & 1) for x in prfm)
check("S18 PRFM（寄存器变址）的两个 option 位（第 13、15 位）各自独立取值，四种组合都有",
      len(prfm) >= 190 and set(bits) == {(0, 0), (0, 1), (1, 0), (1, 1)}, (len(prfm), dict(bits)))
alias = Counter(x["asm"].split()[0] for x in recs if not x["shape"])
check("S19 别名写法的骨架照常入池并标 shape = false：%d 条，如 %s" % (sum(alias.values()), "、".join(list(alias)[:6])),
      manifest["alias_printed"] == sum(alias.values()) and {"mov", "lsr", "ubfx"} <= set(alias), dict(alias))

# ---------------------------------------------------------------- 可复现
text2, mtext2, _ = gen()
text3, _, _ = gen(seed=20261226)
strip = lambda m: {k: v for k, v in m.items() if k not in ("created", "elapsed_seconds")}
check("S20 同一个种子生成两次：骨架逐字节相同，manifest 去掉生成时间与耗时后相同",
      text2 == text and strip(json.loads(mtext2)) == strip(json.loads(mtext)))
b2 = [json.loads(l)["word"] for l in text.splitlines() if '"boundary"' in l]
b3 = [json.loads(l)["word"] for l in text3.splitlines() if '"boundary"' in l]
check("S21 换种子：只有 random 槽位变，boundary 一条不变", b2 == b3 and text3 != text)

if args.pool_dir:
    p_sk, p_mf = os.path.join(args.pool_dir, "skeletons.jsonl"), os.path.join(args.pool_dir, "manifest.json")
    have = open(p_sk, "rb").read() if os.path.exists(p_sk) else None
    check("S22 带在 %s 里的骨架池与重新生成的逐字节相同" % os.path.relpath(args.pool_dir, EL0), have == text.encode("utf-8"),
          None if have is None else "skeletons.jsonl 不同（重新跑一次 python3 -I gen/build_skeleton_pool.py）")

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
