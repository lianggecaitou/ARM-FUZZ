"""tests/test_decode_gates.py —— 规范解码段 UNDEFINED 条件的解析、求值与它在骨架池 / 调度脚本里的用法（离线，不往仓库里写东西）。

    python3 -I tests/test_decode_gates.py

  · D 组：gen/decode_gates.py 的解析——规范的几种写法、嵌套 if 的展平、else 分支取反、位串切片与拼接、两个位域相比、
    注释与 Decode_NOP；不认的写法（整数比较、case 里的 UNDEFINED、没配对的 end …）必须抛 Unsupported，不能悄悄当成没有；
  · E 组：求值——FCVTZS (scalar, fixed-point) 的五种编码、保留编码的判定；
  · A 组：归纳到模板一级（feats_all / feats_part / has_reserved），共享同一个伪代码块的几种形式各算各的；
  · R 组：拿真的规范页、模板库、sidecar、骨架池核对——sidecar 能从规范页逐字节重建、每条条件都能用记下的位域位置求值、
    带特性项的条件没有解析不了的；整个骨架池里“成员的指令池里有这条模板、却有骨架在它上面未定义”的只有 FCVTZS 在 pi-4b-4 上；
  · S 组：调度脚本 gen/run_s2_stages.py 按桶过滤——只有 9 台公共桶受影响，过滤后生成的用例逐条按实际编码复核仍是 0 条违规；
    QEMU 浓缩子集按去掉编号后的哈希（tc_key）对回 Stage 2A（整条哈希含编号，编号一错位就对不上），真跑本机 QEMU 核对整条路径，
    旧版签名文件、对不上的用例都判失败。

2026-12-25 Stage 2B Phase 1 在 pi-4b-4（没有 FEAT_FP16）上出了一批 fcvtzs h, h, #16 的 SIGILL 并熔断，起因是封板的模板库只记了
整条模板的 required_features（FEAT_AdvSIMD），没有记“immh IN {'001x'} 要 FEAT_FP16”这一条。本文件锁住这个修补。

有检查没通过时退出码为 1。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FCVT = "A64/simd_dp/asisdshf/FCVTZS_asisdshf_C"
UDF = "A64/reserved/perm_undef/UDF_only_perm_undef"
BIG = "b_c3deb2a3"                                           # 9 台（8 台真机 + QEMU）公共的桶，pi-4b-4 在里面


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dg = load_mod("decode_gates", os.path.join(EL0, "gen", "decode_gates.py"))
bsem = load_mod("build_semantics", os.path.join(EL0, "gen", "build_semantics.py"))
gs = load_mod("gen_single", os.path.join(EL0, "gen", "gen_single.py"))
bp = load_mod("build_skeleton_pool", os.path.join(EL0, "gen", "build_skeleton_pool.py"))
rs = load_mod("run_s2_stages", os.path.join(EL0, "gen", "run_s2_stages.py"))
SIDECAR = os.path.join(EL0, "data", "instruction_semantics_v1.jsonl")
POOL = os.path.join(EL0, "s2_boundary", "skeleton_pool")
passed = failed = 0


def check(name, cond, got=None):
    global passed, failed
    ok = bool(cond)
    passed, failed = passed + ok, failed + (not ok)
    print("%s %s" % ("通过" if ok else "**没通过**", name))
    if not ok:
        print("     实际：%s" % (got,))


def rejected(text):
    """parse_decode(text) 抛了 Unsupported 就返回 None，否则返回“没有抛”的说明。"""
    try:
        out = dg.parse_decode(text)
    except dg.Unsupported:
        return None
    return "没有抛 Unsupported，返回 %r" % (out,)


NAMES = OrderedDict([("immh", (19, 4)), ("immb", (16, 3)), ("Q", (30, 1)), ("cmode", (12, 4)), ("op", (29, 1)), ("sf", (31, 1)),
                     ("N", (22, 1)), ("sz", (22, 2)), ("ftype", (22, 2)), ("opcode", (15, 4)), ("imm16", (5, 16))])
FCVT_TEXT = ("if !IsFeatureImplemented(FEAT_AdvSIMD) then EndOfDecode(Decode_UNDEF); end;\n"
             "if immh IN {'000x'} || (immh IN {'001x'} && !IsFeatureImplemented(FEAT_FP16)) then\n"
             "    EndOfDecode(Decode_UNDEF);\nend;\n\nlet d : integer{} = UInt(Rd);\n"
             "let esize : integer{} = if immh IN {'1xxx'} then 64 else if immh IN {'01xx'} then 32 else 16;\n")
FULL = {"FEAT_AdvSIMD", "FEAT_FP16"}
NOFP16 = {"FEAT_AdvSIMD"}

# ---------------------------------------------------------------- D 组：解析
st = dg.parse_decode(FCVT_TEXT)
check("D1 FCVTZS 的解码段 → 2 条条件，原文照规范、AST 可求值",
      [t for _, t in st] == ["!IsFeatureImplemented(FEAT_AdvSIMD)", "immh IN {'000x'} || (immh IN {'001x'} && !IsFeatureImplemented(FEAT_FP16))"]
      and st[0][0] == ["not", ["feat", "FEAT_AdvSIMD"]]
      and st[1][0] == ["or", ["in", [["immh", None]], ["000x"]], ["and", ["in", [["immh", None]], ["001x"]], ["not", ["feat", "FEAT_FP16"]]]]
      and json.loads(json.dumps([a for a, _ in st])) == [a for a, _ in st], [(a, t) for a, t in st])
fmov = dg.parse_decode("if !IsFeatureImplemented(FEAT_AdvSIMD) then EndOfDecode(Decode_UNDEF); end;\n"
                       "if cmode::op == '11111' then\n    // FMOV Dn,#imm is in main FP instruction set\n"
                       "    if Q == '0' then EndOfDecode(Decode_UNDEF); end;\nend;\nlet datasize : integer{} = 64 << UInt(Q);")
f = fmov[1][0] if len(fmov) > 1 else None
got = [dg.eval_cond(f, w, NAMES, {"FEAT_AdvSIMD"}) for w in ((0xF << 12) | (1 << 29), 0xF << 12, 0x7 << 12, (0xF << 12) | (1 << 30) | (1 << 29))]
check("D2 嵌套 if 展平成合取（FMOV 向量立即数的解码段），注释不碍事；Q == '0' 且 cmode::op == '11111' 才未定义",
      [t for _, t in fmov] == ["!IsFeatureImplemented(FEAT_AdvSIMD)", "cmode::op == '11111' && Q == '0'"] and got == [True, False, False, False],
      ([t for _, t in fmov], got))
els = dg.parse_decode("if Q == '1' then if sz == '11' then EndOfDecode(Decode_UNDEF); end; else if sz != '11' then EndOfDecode(Decode_UNDEF); end; end;")
check("D3 else 分支里的条件取反：Q == '1' && sz == '11'、!(Q == '1') && sz != '11'（Q = 1 且 sz = 11、Q = 0 且 sz ≠ 11 时未定义）",
      [t for _, t in els] == ["Q == '1' && sz == '11'", "!(Q == '1') && sz != '11'"]
      and [dg.undefined(els, w, NAMES, set()) for w in ((1 << 30) | (3 << 22), 1 << 30, 3 << 22, 1 << 22)] == [True, False, False, True],
      ([t for _, t in els], [dg.undefined(els, w, NAMES, set()) for w in ((1 << 30) | (3 << 22), 1 << 30, 3 << 22, 1 << 22)]))
check("D4 Decode_NOP 不是未定义、整段只有注释、注释里有 if / end、空文本：都不产生条件",
      dg.parse_decode("if CRm == '0000' then EndOfDecode(Decode_NOP); end; // if x then end;\n") == [] and dg.parse_decode("// Empty.") == []
      and dg.parse_decode("") == [], dg.parse_decode("if CRm == '0000' then EndOfDecode(Decode_NOP); end;"))
sl = dg.parse_decode("if size[0] == '1' && immh[3] != '1' || sf == '01' || opcode[2:1]::rmode == '11 01' then EndOfDecode(Decode_UNDEF); end;")
N5 = {"size": (26, 2), "immh": (10, 4), "sf": (31, 1), "opcode": (15, 4), "rmode": (28, 2)}
got = [dg.undefined(sl, w, N5, set()) for w in ((1 << 26) | (0x7 << 10), 1 << 31, (0x7 << 15) | (1 << 28), 0x7 << 10, (1 << 27) | (0x7 << 10))]
check("D5 位串切片 [k] / [a:b]、拼接 ::、带空格的位串 '11 01'、长度不同补 0（sf == '01'）都按规范比较",
      got == [True, True, True, False, False] and [t for _, t in sl] == ["size[0] == '1' && immh[3] != '1' || sf == '01' || opcode[2:1]::rmode == '11 01'"], got)
tw = dg.parse_decode("if N != sf then EndOfDecode(Decode_UNDEF); end;")
check("D6 两个位域相比（N != sf）：N 与 sf 相同才是有定义的编码",
      [dg.undefined(tw, w, NAMES, set()) for w in (0, 1 << 22, (1 << 22) | (1 << 31), 1 << 31)] == [False, True, False, True])
D7 = ("if n == 31 then EndOfDecode(Decode_UNDEF); end;", "if UInt(immr) == 32 then EndOfDecode(Decode_UNDEF); end;",
      "if datasize == 64 && esize < 64 then EndOfDecode(Decode_UNDEF); end;",
      "case size of when '11' => if Q == '1' then EndOfDecode(Decode_UNDEF); end; end;",
      "repeat x = x + 1; until x == 3; if Q == '1' then EndOfDecode(Decode_UNDEF); end;",
      "if Q == '1' then EndOfDecode(Decode_UNDEF);", "if Q == '1' then EndOfDecode(Decode_UNPREDICTABLE); end;",
      "if Q == '1' then UNDEFINED;", "if Q == '1' £ then EndOfDecode(Decode_UNDEF); end;")
check("D7 不认的写法都抛 Unsupported：整数比较、UInt()、位域比整数、case 里的 UNDEFINED、repeat、没配对的 end、"
      "别的 EndOfDecode、裸的 UNDEFINED、没解析完的尾部、非 ASCII 的字符", all(rejected(x) is None for x in D7), [x for x in D7 if rejected(x)])
check("D8 循环体、case 语句、变量声明之后 if 里的条件照样收得到（不会把后面的语句悄悄丢掉；赋值号后面的 if … else 是表达式，没有 end）",
      [t for _, t in dg.parse_decode("let a : boolean; a = TRUE; for i = 0 to 3 do let y = if Q == '1' then 1 else 0; end; "
                                     "case esize of when 64 do_x(); end; if Q == '0' then EndOfDecode(Decode_UNDEF); end;")]
      == ["Q == '0'"] and rejected("while x < 3 do if Q == '1' then EndOfDecode(Decode_UNDEF); end; end;") is None
      and dg.parse_decode("EndOfDecode(Decode_UNDEF);")[0][1] == "无条件")

# ---------------------------------------------------------------- E 组：求值
table = [(0x5F10FC00, "fcvtzs h, h, #16（immh = 0010）", False, True, False), (0x5F1FFC00, "fcvtzs h, h, #1（immh = 0011）", False, True, False),
         (0x5F20FC00, "fcvtzs s, s, #32（immh = 0100）", False, False, False), (0x5F7FFC00, "fcvtzs d, d, #1（immh = 1111）", False, False, False),
         (0x5F08FC00, "immh = 0001（RESERVED）", True, True, True), (0x5F00FC00, "immh = 0000", True, True, True)]
got = [(dg.undefined(st, w, NAMES, FULL), dg.undefined(st, w, NAMES, NOFP16), dg.always_undefined(st, w, NAMES)) for w, *_ in table]
check("E1 FCVTZS 的 6 个编码逐个求值：（全特性下未定义, 缺 FEAT_FP16 时未定义, 保留编码）——"
      "半精度形式只在缺 FEAT_FP16 时未定义；immh = 0000 / 0001 是保留编码",
      got == [(a, b, r) for _, _, a, b, r in table], got)
check("E2 缺 FEAT_AdvSIMD 时任何编码都未定义；只给 FEAT_FP16 也一样（条件里没有的特性的有无不影响结果）",
      all(dg.undefined(st, w, NAMES, {"FEAT_FP16"}) for w, *_ in table)
      and dg.undefined(st, 0x5F10FC00, NAMES, FULL - {"FEAT_AdvSIMD"}))
check("E3 feats_of / names_of：特性与位域（含切片、拼接、两个位域相比的两边）",
      dg.feats_of(st[1][0]) == {"FEAT_FP16"} and dg.feats_of(f) == set() and dg.names_of(st[1][0]) == {"immh"}
      and dg.names_of(f) == {"cmode", "op", "Q"} and dg.names_of(tw[0][0]) == {"N", "sf"} and dg.names_of(sl[0][0]) == {"size", "immh", "sf", "opcode", "rmode"},
      (dg.feats_of(st[1][0]), dg.names_of(sl[0][0])))

# ---------------------------------------------------------------- A 组：归纳到模板一级
AN = dg.analyze(st, NAMES, 0xFF80FC00, 0x5F00FC00)              # FCVTZS：immh:immb 7 位都是自由位
check("A1 FCVTZS 模板：feats_all = [AdvSIMD]、feats_part = [FP16]、有保留编码、枚举过",
      AN == {"feats_all": ["FEAT_AdvSIMD"], "feats_part": ["FEAT_FP16"], "has_reserved": True, "analysis": "ok"}, AN)
hform = dg.parse_decode("if !IsFeatureImplemented(FEAT_FP) || !IsFeatureImplemented(FEAT_AdvSIMD) then EndOfDecode(Decode_UNDEF); end;\n"
                        "if ftype == '11' && !IsFeatureImplemented(FEAT_FP16) then EndOfDecode(Decode_UNDEF); end;")
M = 0xFF20FC00 | (3 << 22)
a_s, a_h, a_free = dg.analyze(hform, NAMES, M, 0), dg.analyze(hform, NAMES, M, 3 << 22), dg.analyze(hform, NAMES, 0xFF20FC00, 0)
check("A2 同一段伪代码（FADD 一族）按模板自己的取值空间归纳：单精度形式（ftype 写死 00）feats_all = [AdvSIMD, FP]；"
      "半精度形式（写死 11）feats_all = [AdvSIMD, FP, FP16]；ftype 不写死时 FP16 是 feats_part",
      a_s == {"feats_all": ["FEAT_AdvSIMD", "FEAT_FP"], "feats_part": [], "has_reserved": False, "analysis": "ok"}
      and a_h == {"feats_all": ["FEAT_AdvSIMD", "FEAT_FP", "FEAT_FP16"], "feats_part": [], "has_reserved": False, "analysis": "ok"}
      and a_free == {"feats_all": ["FEAT_AdvSIMD", "FEAT_FP"], "feats_part": ["FEAT_FP16"], "has_reserved": False, "analysis": "ok"}, (a_s, a_h, a_free))
wide = dg.parse_decode("if imm16 == '0000000000000000' && !IsFeatureImplemented(FEAT_X) then EndOfDecode(Decode_UNDEF); end;")
check("A3 没写死的位太多（imm16 的 16 位全自由）时 analysis = not_enumerated，特性全部记进 feats_part（保守）；没有条件时各项为空",
      dg.analyze(wide, NAMES, 0, 0) == {"feats_all": [], "feats_part": ["FEAT_X"], "has_reserved": False, "analysis": "not_enumerated"}
      and dg.analyze([], NAMES, 0, 0) == {"feats_all": [], "feats_part": [], "has_reserved": False, "analysis": "ok"}, dg.analyze(wide, NAMES, 0, 0))
g1, g2 = dg.Gates({"status": "ok", "fields": {"immh": [19, 4]}, "stmts": [{"text": t, "ast": a} for a, t in st]}), dg.Gates(None)
check("A4 Gates：从 sidecar 记录（JSON 过一遍）重建后与直接求值一致；undefined_on 列出缺特性的机器；没有条件的模板处处有定义",
      g1.undefined(0x5F10FC00, NOFP16) and not g1.undefined(0x5F20FC00, NOFP16)
      and g1.undefined_on(0x5F10FC00, OrderedDict([("a720", FULL), ("pi-4b-4", {"FEAT_AdvSIMD", "FEAT_FP", "FEAT_CRC32"}), ("qemu", FULL)])) == ["pi-4b-4"]
      and g1.always(0x5F08FC00) and not g1.always(0x5F10FC00) and g1.feats == ["FEAT_AdvSIMD", "FEAT_FP16"]
      and not g2.stmts and not g2.undefined(0, set()) and not g2.always(0) and g2.status == "none")

# ---------------------------------------------------------------- R 组：真的规范页、模板库、sidecar、骨架池
rows = gs.load_templates(bp.DEFAULT_TEMPLATES)
row_of = OrderedDict((r["uid"], r) for r in rows)
header, records, problems, text = bsem.build(rows, bsem.DEFAULT_XML_DIR, bp.DEFAULT_TEMPLATES)
with open(SIDECAR, "r", encoding="utf-8") as f:
    stored = f.read()
check("R1 带在目录里的 sidecar（%d 条模板）与按规范页重新生成的逐字节相同（build_semantics.py --check 做的就是这件事）" % len(records),
      stored == text)
side = OrderedDict((x["uid"], x) for x in records)
du = OrderedDict((u, x["decode_undef"]) for u, x in side.items())
check("R2 sidecar 文件头：没有带特性项却解析不了的条件；规范页写死的位与模板库 mask / fixed 对不上的 0 条；"
      "状态分布 none 186 / ok 1312 / unparsed 72",
      header["decode_undef_unparsed_with_feats"] == [] and header["decode_undef_pattern_mismatch"] == []
      and header["decode_undef_status"] == OrderedDict([("none", 186), ("ok", 1312), ("unparsed", 72)]),
      (header["decode_undef_status"], header["decode_undef_unparsed_with_feats"][:3], header["decode_undef_pattern_mismatch"][:3]))
bad = []
for u, d in du.items():
    g = dg.Gates(d)
    for s in d["stmts"]:
        try:
            dg.eval_cond(s["ast"], 0, g.names, set())
            if not set(dg.names_of(s["ast"])) <= set(g.names):
                bad.append((u, s["text"], "fields 里缺位域"))
        except dg.Unsupported as ex:
            bad.append((u, s["text"], str(ex)))
    if d["status"] == "unparsed" and any("IsFeatureImplemented" in t for t in d["unparsed"]):
        bad.append((u, "带特性项的条件没解析"))
check("R3 %d 条模板的 %d 条解码段条件：每条都能用记录里记下的位域位置求值；status 与 stmts / unparsed 自洽；没有带特性项却没解析的" % (
      len(du), sum(len(d["stmts"]) for d in du.values())),
      not bad and all(d["status"] == ("unparsed" if d["unparsed"] else ("ok" if d["stmts"] else "none")) for d in du.values()), bad[:3])
fc = du[FCVT]
check("R4 FCVTZS_asisdshf_C 在 sidecar 里：所在类 Scalar、解码段条件 2 条、feats_all = [AdvSIMD]、feats_part = [FP16]、"
      "required_features 里没有的那个就是 FEAT_FP16、有保留编码、规范页写死的位与模板库对得上",
      fc["iclass"] == ["Scalar"] and fc["ps"] == ["A64.simd_dp.asisdshf.FCVTZS_asisdshf_C"] and len(fc["stmts"]) == 2
      and fc["feats_all"] == ["FEAT_AdvSIMD"] and fc["feats_part"] == ["FEAT_FP16"] and fc["feats_part_uncovered"] == ["FEAT_FP16"]
      and fc["feats_extra"] == [] and fc["has_reserved"] and fc["pattern_match"] and fc["fields"] == {"immh": [19, 4]}
      and fc["analysis"] == "ok" and fc["status"] == "ok", {k: v for k, v in fc.items() if k != "stmts"})
uncovered = sorted(u for u, d in du.items() if d["feats_part_uncovered"])
check("R5 全库 %d 条模板里，按位域取值才要求的特性不在 required_features 里的只有 FCVTZS 这一条（feats_part 非空的共 %d 条）" % (
      len(du), sum(1 for d in du.values() if d["feats_part"])), uncovered == [FCVT], uncovered)
d2, fs, fh = du["A64/simd_dp/asimdimm/FMOV_asimdimm_D2_d"], du["A64/simd_dp/floatdp2/FADD_S_floatdp2"], du["A64/simd_dp/floatdp2/FADD_H_floatdp2"]
check("R6 别的例子：FMOV_asimdimm_D2_d 的嵌套条件只认 Q == '0'（D2 形式 Q 写死 1，没有保留编码）；FADD_S 只要 FEAT_FP，"
      "FADD_H 要 FEAT_FP 和 FEAT_FP16（与各自的 required_features 一致）；SCVTF / UCVTF / FCVTZU（标量定点）是 pass_partial，不在 sidecar 里也不在池里",
      [s["text"] for s in d2["stmts"]] == ["!IsFeatureImplemented(FEAT_AdvSIMD)", "cmode::op == '11111' && Q == '0'"] and not d2["has_reserved"]
      and d2["feats_all"] == ["FEAT_AdvSIMD"] and d2["feats_part"] == []
      and fs["feats_all"] == ["FEAT_FP"] and fs["feats_part"] == [] and fh["feats_all"] == ["FEAT_FP", "FEAT_FP16"] and fh["feats_part"] == []
      and fh["feats_extra"] == ["FEAT_FP"]
      and all(u not in side for u in ("A64/simd_dp/asisdshf/SCVTF_asisdshf_C", "A64/simd_dp/asisdshf/UCVTF_asisdshf_C", "A64/simd_dp/asisdshf/FCVTZU_asisdshf_C")),
      (fs["feats_all"], fh["feats_all"], fh["feats_extra"]))
with open(bp.DEFAULT_PROFILES, "r", encoding="utf-8") as f:
    profiles = json.load(f, object_pairs_hook=OrderedDict)
keys = [m for m in rs.gb.load_targets(bp.DEFAULT_TARGETS) if isinstance(profiles.get(m), dict) and profiles[m].get("kind") != "emulator"] + [rs.EMU]
feats = OrderedDict((k, set(profiles[k]["feats"])) for k in keys)
with open(os.path.join(POOL, "skeletons.jsonl"), "r", encoding="utf-8") as f:
    skels = [json.loads(l, object_pairs_hook=OrderedDict) for l in f]
with open(os.path.join(POOL, "manifest.json"), "r", encoding="utf-8") as f:
    manifest = json.load(f, object_pairs_hook=OrderedDict)
check("R6b 成员 %d 台（%s）；没有 FEAT_FP16 的只有 pi-4b-4" % (len(keys), "、".join(keys)),
      len(keys) == 9 and [k for k in keys if "FEAT_FP16" not in feats[k]] == ["pi-4b-4"], keys)
gates = OrderedDict((u, dg.Gates(d)) for u, d in du.items())
hit, hit_fcvt = [], []
for x in skels:
    u, w = x["uid"], int(x["word"], 16)
    if u not in gates or not gates[u].stmts or row_of[u]["group_path"][0] == "reserved":
        continue
    for m, fs_ in feats.items():
        if gates[u].undefined(w, fs_) and gs.features_satisfied(row_of[u], fs_)[0]:
            (hit_fcvt if u == FCVT else hit).append((u, m, x["slot_type"]))
check("R7 骨架池 %d 条骨架 × %d 台成员：成员的指令池里有这条模板（required_features 满足）、骨架却在它上面未定义的，"
      "只有 FCVTZS 在 pi-4b-4 上的 %d 条（boundary %d、random %d）；别的模板 0 条" % (
          len(skels), len(keys), len(hit_fcvt), sum(1 for h in hit_fcvt if h[2] == "boundary"), sum(1 for h in hit_fcvt if h[2] == "random")),
      not hit and {m for _, m, _ in hit_fcvt} == {"pi-4b-4"} and Counter(h[2] for h in hit_fcvt) == {"random": 14, "boundary": 2},
      (hit[:3], Counter(hit_fcvt)))
fz = [x for x in skels if x["uid"] == FCVT]
check("R8 熔断那批的两条骨架（0x5F10FC00 = fcvtzs h, h, #16、0x5F18FC00 = fcvtzs h, h, #8）都在其中；池里没有 FCVTZS 的保留编码",
      {0x5F10FC00, 0x5F18FC00} <= {int(x["word"], 16) for x in fz if gates[FCVT].undefined(int(x["word"], 16), feats["pi-4b-4"])}
      and sorted(int(x["word"], 16) for x in fz if x["slot_type"] == "boundary" and gates[FCVT].undefined(int(x["word"], 16), feats["pi-4b-4"])) == [0x5F10FC00, 0x5F18FC00]
      and len(fz) == 112 and not any(gates[FCVT].always(int(x["word"], 16)) for x in fz)
      and all("h1, h2" in x["asm"] for x in fz if gates[FCVT].undefined(int(x["word"], 16), feats["pi-4b-4"])),
      [x["asm"] for x in fz if int(x["word"], 16) in (0x5F10FC00, 0x5F18FC00)])
gd = manifest["decode_gates"]
check("R9 骨架池 manifest：解码段条件一条骨架都没丢（保留编码早被 llvm-mc 挡住了）、故意留着的未定义对照是 UDF、"
      "分桶避不开的只有 FCVTZS（FEAT_FP16，pi-4b-4，16 条）、条件没解析全的 30 条模板在 sidecar 里都是 unparsed",
      manifest["rejected"]["decode_undef"] == 0 and gd["deliberate_undef"] == [UDF] and gd["templates_with_conditions"] == 911
      and gd["feature_gated"]["uncovered"] == OrderedDict([(FCVT, OrderedDict([("feats", ["FEAT_FP16"]), ("members", ["pi-4b-4"]), ("skeletons", 16)]))])
      and len(gd["templates_unparsed"]) == 30 and all(du[u]["status"] == "unparsed" for u in gd["templates_unparsed"]),
      (manifest["rejected"], gd["feature_gated"]["uncovered"], gd["templates_with_conditions"]))

# ---------------------------------------------------------------- S 组：调度脚本按桶过滤
tmp = tempfile.mkdtemp(prefix="el0_dg_")
try:
    args = argparse.Namespace(stage="2b", out_dir=tmp, pool_dir=POOL, templates=bp.DEFAULT_TEMPLATES, profiles=bp.DEFAULT_PROFILES,
                              semantics=SIDECAR, targets=bp.DEFAULT_TARGETS, remote_dir="el0_mvp", cpu="max", machines=None, min_machines=2,
                              batch_max=50000, mem="none", qemu_only=False, limit=None, emit_only="x", breaker=20, reps_replay=5, no_replay=True,
                              no_cleanup=True, no_qemu_subset=True, minutes=45.0, max_cases=4000000, max_batches=None, resume=False)
    s2 = rs.S2(args)
    s2.setup()
    big = next(s for s in s2.buckets if s2.bid_of[s] == BIG)
    summ = s2.gate_summary()
    filtered = OrderedDict((b, v) for b, v in summ.items() if v["skeletons_dropped"] or v["templates_with_no_usable_skeleton"])
    check("S1 调度脚本的 6 个桶：只有 %s 按解码段条件过滤了骨架（FCVTZS：boundary 2、random 14，在 pi-4b-4 上未定义；剩 boundary 7、random 89），"
          "没有模板因此没有可用骨架" % BIG,
          list(filtered) == [BIG] and filtered[BIG]["skeletons_dropped"] == 16 and filtered[BIG]["templates_with_no_usable_skeleton"] == []
          and list(filtered[BIG]["detail"]) == [FCVT]
          and filtered[BIG]["detail"][FCVT]["dropped"] == OrderedDict([("boundary", 2), ("random", 14)])
          and filtered[BIG]["detail"][FCVT]["left"] == OrderedDict([("boundary", 7), ("random", 89)])
          and filtered[BIG]["detail"][FCVT]["members"] == ["pi-4b-4"] and len(big) == 9, filtered)
    check("S1b 其它 5 个桶一条骨架都没过滤", all(v["skeletons_dropped"] == 0 for b, v in summ.items() if b != BIG)
          and len(summ) == 6, summ)
    check("S2 Stage 2A 的抽样不受影响：FCVTZS 在 %s 里取的仍是第 0 条与最后一条 boundary（fcvtzs d, d, #1 与 s, s, #24）加第 0 条 random" % BIG,
          [x["asm"].replace("\t", " ") for x in s2.two_boundary(FCVT, big) + s2.pick(FCVT, "random", big)[:1]]
          == ["fcvtzs d1, d2, #1", "fcvtzs s1, s2, #24", "fcvtzs s1, s2, #4"], [x["asm"] for x in s2.two_boundary(FCVT, big)])
    p1 = s2.items_phase1(big)
    viol = [it for it in p1 if s2.gates[it["row"]["uid"]].stmts and it["row"]["group_path"][0] != "reserved"
            and any(s2.gates[it["row"]["uid"]].undefined(int(it["skel"]["word"], 16), s2.feats[m]) for m in big)]
    fp1 = [it for it in p1 if it["row"]["uid"] == FCVT]
    check("S3 %s 的 Phase 1（%d 条用例）里没有任何一条用的骨架在成员上未定义；FCVTZS 的 %d 条全是单精度 / 双精度形式（immh ≥ 0100）" % (
          BIG, len(p1), len(fp1)),
      not viol and len(fp1) == 7 * 12 and all(int(it["skel"]["word"], 16) >> 19 >= 0x4 for it in fp1), (len(viol), len(p1), len(fp1)))
    picked = (FCVT, UDF, "A64/simd_dp/asimdimm/FMOV_asimdimm_D2_d")
    sample = [it for it in p1 if it["row"]["uid"] in picked] + [it for it in p1 if it["row"]["uid"] not in picked][:240]
    blobs, metas, stats = s2.generate(sample, OrderedDict([("batch_id", "t"), ("stage", "2b"), ("phase", "phase1"), ("round_id", None), ("bucket_id", BIG)]))
    again = [m for m in metas if m["uid"] != UDF and s2.gates[m["uid"]].stmts and any(s2.gates[m["uid"]].undefined(int(m["encoding"], 16), s2.feats[k]) for k in big)]
    check("S4 生成 %d 条用例（填好了真实的寄存器号）：复核计数 decode_undef_on_member = 0；独立按 meta 里的实际编码逐条逐成员再判一遍也是 0 条" % len(blobs),
          stats.get("decode_undef_on_member", 0) == 0 and not again and stats.get("undecodable", 0) == 0 and stats.get("asm_mismatch", 0) == 0,
          (dict(stats), again[:2]))
    check("S5 UDF（故意留着的未定义对照）没有被过滤：%s 的 Phase 1 里仍有它的 16 条 boundary × 12 = 192 条；它在每台成员上都是未定义的编码" % BIG,
          sum(1 for it in p1 if it["row"]["uid"] == UDF) == 192 == 16 * 12 and all(s2.gates[UDF].undefined(0, s2.feats[m]) for m in big)
          and all((int(m["encoding"], 16) & 0xFFFF0000) == 0 for m in metas if m["uid"] == UDF) and sum(1 for m in metas if m["uid"] == UDF) == 192,
          sum(1 for it in p1 if it["row"]["uid"] == UDF))
    # QEMU 浓缩子集是 Stage 2A 的一部分（少了 random 那部分），同一用例在两个批次里编号不同：要按去掉编号后的哈希对号
    meta2a = OrderedDict([("batch_id", "t"), ("stage", "2a"), ("phase", "2a"), ("round_id", None), ("bucket_id", BIG)])
    b2a, m2a, _ = s2.generate(s2.items_2a(big)[:720], meta2a)
    bsub, msub, _ = s2.generate(s2.items_qemu_subset(big)[:480], OrderedDict([("batch_id", "t"), ("stage", "qemu-subset"), ("phase", "qemu-subset"),
                                                                              ("round_id", None), ("bucket_id", BIG)]))
    key2a = {rs.tc_key(b): i for i, b in enumerate(b2a)}
    sha2a = [hashlib.sha256(b).hexdigest()[:16] for b in b2a]
    hit = [key2a.get(rs.tc_key(b)) for b in bsub]
    cid = set(range(rs.rp.CASE_ID_OFF, rs.rp.CASE_ID_OFF + 4))
    pos = None if any(j is None for j in hit) else [[k for k in range(len(a)) if a[k] != b2a[j][k]] for a, j in zip(bsub, hit)]
    old = sum(1 for b in bsub if hashlib.sha256(b).hexdigest()[:16] in sha2a)
    check("S6 浓缩子集 %d 条按去掉编号后的哈希（tc_key）全部对回 Stage 2A，一一对不重；对上的两条模板、编码、寄存器初值、FPCR、环境序号都相同；"
          "两条之间只在 case_id 那 4 个字节上可能不同" % len(bsub),
          pos is not None and len(set(hit)) == len(bsub) and all(set(d) <= cid for d in pos)
          and all(m2a[j]["uid"] == m["uid"] and m2a[j]["encoding"] == m["encoding"] and m2a[j]["regs"] == m["regs"]
                  and m2a[j]["fpcr"] == m["fpcr"] and m2a[j]["env_idx"] == m["env_idx"] and m2a[j]["sample"] == m["sample"] for j, m in zip(hit, msub)),
          (sum(j is None for j in hit), [(m["uid"], m["env_idx"]) for j, m in zip(hit, msub) if j is None or m2a[j]["regs"] != m["regs"]][:3],
           None if pos is None else sum(1 for d in pos if not set(d) <= cid)))
    check("S6b 旧办法（整条 TestCase 的哈希，含编号）只对上 %d 条（编号恰好相同的那些），其余 %d 条对不上——2026-12-25 的 QEMU 浓缩子集就是这样漏比的"
          % (old, len(bsub) - old),
          pos is not None and 0 < old < len(bsub) and sum(1 for d in pos if not d) == old, (old, len(bsub)))
    first = s2.bid_of[next(iter(s2.buckets))]
    os.makedirs(os.path.join(tmp, first), exist_ok=True)
    with open(os.path.join(tmp, first, "s2a_sigs.json"), "w", encoding="utf-8") as f:
        json.dump({"cases": 1, "machines": ["qemu-aarch64"], "tc_sha": ["0" * 16], "status": ["agree"], "sigs": {"qemu-aarch64": ["0" * 8]}}, f)
    res = s2.stage_qemu_subset()
    check("S7 旧版 Stage 2A 留下的 s2a_sigs.json（没有 tc_key）：QEMU 浓缩子集整体判失败、说明原因，不是悄悄跳过", 
          res["status"] == "failed" and "tc_key" in (res["error"] or "") and not res["buckets"] and res is s2.qemu_subset_result, res)
    os.remove(os.path.join(tmp, first, "s2a_sigs.json"))
    # 真跑一遍本机 QEMU：浓缩子集逐条对回 Stage 2A。签名文件拿每个桶前 400 条 Stage 2A 用例拼出来，各机签名都填同一个假值
    s2.args.limit = None
    ref_meta = OrderedDict()
    for s in s2.buckets:
        bid = s2.bid_of[s]
        b400, m400, _ = s2.generate(s2.items_2a(s)[:400], OrderedDict(list(meta2a.items()) + [("bucket_id", bid)]))
        ref_meta[bid] = m400
        names = [m for m in s if m != rs.EMU] + [rs.QEMU]               # 结果文件的机器名：真机名加 qemu-aarch64
        os.makedirs(os.path.join(tmp, bid), exist_ok=True)
        with open(os.path.join(tmp, bid, "s2a_sigs.json"), "w", encoding="utf-8") as f:
            json.dump(OrderedDict([("cases", len(b400)), ("machines", names), ("cases_fnv1a64", "0x0"),
                                   ("tc_sha", [hashlib.sha256(b).hexdigest()[:16] for b in b400]), ("tc_key", [rs.tc_key(b) for b in b400]),
                                   ("uid", [m["uid"] for m in m400]), ("status", ["agree"] * len(b400)),
                                   ("sigs", OrderedDict((m2, ["deadbeef"] * len(b400)) for m2 in names))]), f)
    s2.args.limit = 60
    res = s2.stage_qemu_subset()
    rows_ = res["buckets"]
    want = OrderedDict((s2.bid_of[s], len(s2.limited(s2.items_qemu_subset(s)))) for s in s2.buckets)
    pairs = [(bid, x) for bid, r in rows_.items() for x in r["differs_from_real"]]
    check("S8 真跑本机 QEMU：每个桶的浓缩子集（--limit 60）全部对回 Stage 2A（%s；0 条对不上），每条都与 Stage 2A 里同模板、同环境组、同反汇编的那条对上；"
          "签名是假的，所以每条都如实报成“与 Stage 2A 不同”" % "、".join("%s %d 条" % (b, r["matched"]) for b, r in rows_.items()),
          res["status"] == "ok" and list(rows_) == list(want)
          and all(r["cases"] == want[b] and r["not_in_2a"] == 0 and r["matched"] == r["cases"] and r["dup_in_2a"] == 0
                  and len(r["differs_from_real"]) == r["cases"] and len(r["qemu_changed"]) == r["cases"] for b, r in rows_.items())
          and len({(b, x["case"]) for b, x in pairs}) == len(pairs)
          and all(ref_meta[b][x["case"]]["uid"] == x["uid"] and ref_meta[b][x["case"]]["env_profile"] == x["env_profile"]
                  and ref_meta[b][x["case"]]["asm"] == x["asm"] for b, x in pairs),
          (res["status"], res["error"], {b: (r["cases"], r["matched"], r["not_in_2a"], len(r["differs_from_real"])) for b, r in rows_.items()}))
    p9 = os.path.join(tmp, first, "s2a_sigs.json")
    with open(p9, "r", encoding="utf-8") as f:
        d9 = json.load(f, object_pairs_hook=OrderedDict)
    k0 = rows_[first]["differs_from_real"][30]["case"]                    # 子集第 30 条在 Stage 2A 里的编号
    for k in ("tc_sha", "tc_key", "uid", "status"):
        del d9[k][k0]
    for m2 in d9["sigs"]:
        del d9["sigs"][m2][k0]
    with open(p9, "w", encoding="utf-8") as f:
        json.dump(d9, f)
    res9 = s2.stage_qemu_subset()
    check("S9 Stage 2A 的签名文件里去掉一条（第 %d 条）：浓缩子集对不上就整体判失败、报出对不上的条数，不是跳过" % k0,
          res9["status"] == "failed" and list(res9["buckets"]) == [first] and res9["buckets"][first]["not_in_2a"] == 1
          and "对不上 Stage 2A" in (res9["error"] or ""), (res9["status"], res9["error"]))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n合计 %d 项：通过 %d，没通过 %d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
