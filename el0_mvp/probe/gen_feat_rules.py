#!/usr/bin/env python3
"""从 Arm 机读规范和 Linux 内核文档生成声明式的特性规则表 probe/feat_rules.json，给 probe/derive_features.py 用。

规则表不手写，而是从两份互相独立的来源机械生成，derive_features.py 拿它和各机的原始读数交叉验证：

  Arm AARCHMRS 规范包      Features.json   每个 FEAT_* 的定义式，如 FEAT_LSE <=> UInt(ID_AA64ISAR0_EL1.Atomic) >= 2
                           Registers.json  ID 寄存器里各字段的位位置、mrs 编码
  Linux 内核               hwcap.h         HWCAP / HWCAP2 / HWCAP3 的位编号
                           elf_hwcaps.rst  每个 HWCAP 位对应的 ID 寄存器条件

生成的表只有数据，分三部分：
  isa_features     模板库引用到的 FEAT_*，决定一条指令在不在（“指令存在的前提”），每个特性一条记录
  behavior_traits  不决定指令在不在、但会改变已有指令行为的特性（如 FEAT_LSE2 改变独占/原子访存的对齐检查），
                   每条带 Arm 依据（定义式出自 Features.json，行为出自 ISA 伪代码）
  hwcap_bits       Linux 的 HWCAP 位 → ID 寄存器条件的对照表；hwcap_all 是 hwcap.h 里的全部位（只用来列名字）

只认这些定义形态，其余的不生成 ID 规则（推导时记成“无法判定”，不会误报）：
    FEAT_X <=> 字段比较
    FEAT_AA64EL1 ==> (FEAT_X <=> 字段比较)          AArch64 下 FEAT_AA64EL1 恒真
    其他前提 ==> (FEAT_X <=> 字段比较)               没有无前提的定义时才采用，前提写进记录
字段比较支持 UInt/SInt(寄存器.字段) 与整数的 >=、>、==（仅当等于字段最大值），以及单 bit 的 == '1'。
AArch32 的 ID_* 寄存器和外部调试的 EDPFR 不在本任务范围内，那样的定义式直接跳过。

用法（输入都是只读的数据文件，路径用参数传入，用 -I 隔离模式运行）:
    python3 -I gen_feat_rules.py --features <Features.json> --registers <Registers.json> \\
        --templates <a64_templates_v1.jsonl> --hwcap-h <hwcap.h> --hwcap-rst <elf_hwcaps.rst> \\
        --out feat_rules.json --linux-commit <提交号>
"""
import argparse
import json
import re
import sys
from collections import OrderedDict

FEAT_RE = re.compile(r"^FEAT_[A-Za-z0-9_]+$")
ID_RE = re.compile(r"^ID_AA64[A-Za-z0-9_]*_EL1$")        # 只用 AArch64 的 ID 寄存器

# 规范里没有可用的单一定义式、需要人工指定 HWCAP 位的特性。
# FEAT_PAuth 的三条定义都是合取形态（(FEAT_PAuth && FEAT_PACQARMA5) <=> APA >= 1 等），无法单独判定 FEAT_PAuth；
# Linux 的 HWCAP_PACA 正是“地址认证指令在 EL0 可用”（APA >= 1 或 API >= 1）。
MANUAL_HWCAP = {
    "FEAT_PAuth": ("HWCAP_PACA", "规范里的定义都是合取形态；HWCAP_PACA = APA >= 1 或 API >= 1"),
}

# 行为特性：--traits 里每一个都要在这里写明 Arm 依据，没写的拒绝生成（不凭印象登记特性）。
TRAIT_REFS = {
    "FEAT_LSE2": {
        "affects": "独占、原子、acquire-release 访存的对齐检查：落在这个特性规定的单副本原子粒度内时不报对齐故障",
        "ref": "ISA_A64_xml_A_profile-2026-09 的 shared_pseudocode.xml：AArch64.UnalignedAccessFaults() 里 "
               "accdesc.exclusive || accdesc.atomicop 时返回 !IsFeatureImplemented(FEAT_LSE2) || !AllInSCAGranule(address, size)；"
               "AArch64.Mem[] 里整次访问落在同一粒度内时按一次 MemSingle{size} 完成，不拆成多次",
    },
}


def binop(e, *ops):
    return isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") in ops


def identifier(e):
    return e.get("value") if isinstance(e, dict) and e.get("_type") == "AST.Identifier" else None


def field_of(e):
    """Types.Field -> (寄存器名, 字段名)；不是则 None。"""
    if isinstance(e, dict) and e.get("_type") == "Types.Field" and isinstance(e.get("value"), dict):
        v = e["value"]
        return v.get("name"), v.get("field")
    return None


def show(e):
    """把 AST 渲染成紧凑的可读字符串（只用于写进注释）。"""
    if not isinstance(e, dict):
        return json.dumps(e)
    t = e.get("_type")
    if t in ("AST.Identifier", "AST.Integer"):
        return str(e["value"])
    if t == "Values.Value":
        return str(e["value"]) if str(e["value"]).startswith("'") else "'%s'" % e["value"]
    if t == "Types.Field":
        return "%s.%s" % field_of(e)
    if t == "AST.Function":
        return "%s(%s)" % (e["name"], ", ".join(show(a) for a in e.get("arguments") or []))
    if t == "AST.BinaryOp":
        return "(%s %s %s)" % (show(e["left"]), e["op"], show(e["right"]))
    if t == "AST.UnaryOp":
        return "%s%s" % (e["op"], show(e["expr"]))
    return "<%s>" % t


def feature_refs(e, acc):
    """AST 里引用到的特性名（不含 v8Ap0 这类版本号）。"""
    if isinstance(e, dict):
        name = identifier(e)
        if name and FEAT_RE.match(str(name)):
            acc.add(name)
        for v in e.values():
            feature_refs(v, acc)
    elif isinstance(e, list):
        for v in e:
            feature_refs(v, acc)


def cond_of(e, width_of):
    """单个字段比较 -> (状态, 条件)。状态：ok / other_state（不是 ID_AA64 寄存器）/ unsupported。

    条件统一整理成“字段值 >= value”：> n 记成 >= n+1；== 最大值 等价于 >= 最大值。
    """
    if not binop(e, ">=", ">", "==", "!="):
        return "unsupported", None
    op, lhs, rhs = e["op"], e["left"], e["right"]
    signed, f = False, field_of(lhs)
    if f is None and isinstance(lhs, dict) and lhs.get("_type") == "AST.Function" \
            and lhs.get("name") in ("UInt", "SInt") and len(lhs.get("arguments") or []) == 1:
        signed, f = lhs["name"] == "SInt", field_of(lhs["arguments"][0])
    if f is None or f[0] is None or f[1] is None:
        return "unsupported", None
    if not ID_RE.match(str(f[0])):
        return "other_state", None
    width = width_of(f)
    if width is None:
        return "unsupported", None
    if isinstance(rhs, dict) and rhs.get("_type") == "AST.Integer":
        value = int(rhs["value"])
    elif isinstance(rhs, dict) and rhs.get("_type") == "Values.Value" and op == "==" \
            and re.fullmatch(r"'?[01]+'?", str(rhs["value"])):
        bits = str(rhs["value"]).strip("'")
        if len(bits) != width:            # 字面量比字段窄：是“等于某个中间值”，不能用 >= 表达
            return "unsupported", None
        value = int(bits, 2)
    else:
        return "unsupported", None
    if op == ">":
        op, value = ">=", value + 1
    if op == "!=" or (op == "==" and value != (1 << width) - 1):
        return "unsupported", None
    return "ok", {"reg": f[0], "field": f[1], "value": value, "signed": signed}


def conds_of(e, width_of):
    """字段比较，或它们的 && 链 -> (状态, [条件])；有 || 等其他构造时状态为 unsupported。"""
    status, c = cond_of(e, width_of)
    if c:
        return "ok", [c]
    if status == "other_state":
        return "other_state", None
    if binop(e, "&&"):
        s1, left = conds_of(e["left"], width_of)
        s2, right = conds_of(e["right"], width_of)
        if s1 == s2 == "ok":
            return "ok", left + right
        if "unsupported" in (s1, s2):
            return "unsupported", None
        return "other_state", None
    return "unsupported", None


def load_field_layout(registers):
    """ID_AA64* 寄存器的字段位位置：寄存器名 -> {字段名(小写): [[(start, width), ...], ...]}。"""
    layout = {}
    for reg in registers:
        if not (isinstance(reg, dict) and reg.get("_type") == "Register") or not ID_RE.match(str(reg.get("name", ""))):
            continue
        fields = layout.setdefault(reg["name"], {})
        for fs in reg.get("fieldsets") or []:
            cond = fs.get("condition")
            if cond and not (cond.get("_type") == "AST.Bool" and cond.get("value") is True):
                continue                                   # 只取无条件生效的那套字段布局
            for f in fs.get("values") or []:
                ranges = [(r["start"], r["width"]) for r in f.get("rangeset") or []]
                if f.get("_type") == "Fields.ConditionalField":
                    for alt in f.get("fields") or []:      # 同一段位在不同条件下的不同名字，如 SVEver / SMEver
                        name = (alt.get("field") or {}).get("name")
                        if name:
                            fields.setdefault(str(name).lower(), []).append(ranges)
                elif "name" in f:
                    fields.setdefault(str(f["name"]).lower(), []).append(ranges)
    return layout


def load_mrs_encodings(registers):
    """ID_AA64* 寄存器的 mrs 编码 -> {寄存器名: "s3_0_c0_c6_0"}。

    用数字编码而不是寄存器名来写 mrs 指令：旧汇编器不认识规范新增的寄存器名，数字编码永远可用。
    规范里 op0 的取值就是实际值（系统寄存器的 op0 只能是 2 或 3）。
    """
    out = {}
    for reg in registers:
        if not (isinstance(reg, dict) and reg.get("_type") == "Register") or not ID_RE.match(str(reg.get("name", ""))):
            continue
        found = set()
        for acc in reg.get("accessors") or []:
            for enc in acc.get("encoding") or []:
                e = enc.get("encodings") or {}
                if not all(k in e for k in ("op0", "op1", "CRn", "CRm", "op2")):
                    continue
                bits = {k: int(str(e[k]["value"]).strip("'"), 2) for k in e}
                found.add("s%d_%d_c%d_c%d_%d" % (bits["op0"], bits["op1"], bits["CRn"], bits["CRm"], bits["op2"]))
        if len(found) == 1:
            out[reg["name"]] = found.pop()
    return out


def parse_hwcap_h(text):
    """hwcap.h -> {HWCAP 名: (第几个 auxv 字, 位号)}。"""
    bits = {}
    for m in re.finditer(r"#define\s+(HWCAP\d*_[A-Z0-9_]+)\s+\(\s*1U?L?\s*<<\s*(\d+)\s*\)", text):
        name = m.group(1)
        digits = re.match(r"HWCAP(\d*)_", name).group(1)
        word = int(digits) if digits else 0          # 名字里的编号：HWCAP → 0，HWCAP2 → 2，HWCAP3 → 3；对应 AT_HWCAP、AT_HWCAP2、AT_HWCAP3
        bits[name] = (word, int(m.group(2)))
    return bits


def parse_hwcap_rst(text):
    """elf_hwcaps.rst -> [(HWCAP 名, [(寄存器, 字段, 值)], 是否“或”), ...]。

    没有 ID 条件的位（EVTSTRM、CPUID）不收。
    """
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        m = re.match(r"^(HWCAP\d*_[A-Z0-9_]+)$", lines[i].strip())
        if m and i + 1 < len(lines) and lines[i + 1][:1].isspace() and lines[i + 1].strip():
            body, i = [], i + 1
            while i < len(lines) and (lines[i][:1].isspace() or not lines[i].strip()):
                if lines[i].strip():
                    body.append(lines[i].strip())
                i += 1
            flat = " ".join(body)
            conds = [(r, f, int(v, 2)) for r, f, v in re.findall(r"(ID_AA64\w+)\.(\w+)\s*==\s*0b([01]+)", flat)]
            if conds:
                out.append((m.group(1), conds, " or " in flat))
            continue
        i += 1
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--features", required=True)
    ap.add_argument("--registers", required=True)
    ap.add_argument("--templates", required=True, help="a64_templates_v1.jsonl：只需要它引用到的 FEAT_*")
    ap.add_argument("--hwcap-h", required=True)
    ap.add_argument("--hwcap-rst", required=True)
    ap.add_argument("--traits", default=",".join(TRAIT_REFS),
                    help="当作行为特性推导的 FEAT_*，逗号分隔（默认 %s）；每个都要在 TRAIT_REFS 里有 Arm 依据" % ",".join(TRAIT_REFS))
    ap.add_argument("--out", required=True, help="输出路径，一般是 probe/feat_rules.json")
    ap.add_argument("--linux-commit", default="?", help="Linux 文档的提交号，写进规则表备查")
    args = ap.parse_args()

    with open(args.features, "r", encoding="utf-8") as f:
        feats = json.load(f)
    with open(args.registers, "r", encoding="utf-8") as f:
        registers = json.load(f)
    with open(args.templates, "r", encoding="utf-8") as f:
        needed = sorted({feat for line in f for feat in json.loads(line)["required_features"]})
    with open(args.hwcap_h, "r", encoding="utf-8") as f:
        hwcap_bits = parse_hwcap_h(f.read())
    with open(args.hwcap_rst, "r", encoding="utf-8") as f:
        hwcap_conds = parse_hwcap_rst(f.read())
    traits = [t.strip() for t in args.traits.split(",") if t.strip()]
    version = feats["_meta"]["version"]
    layout = load_field_layout(registers)
    mrs_encodings = load_mrs_encodings(registers)
    problems = []

    def position(reg, field):
        """(寄存器, 字段) -> (start, width)；字段名不分大小写。定位不唯一或不存在时返回 None。"""
        if not ID_RE.match(str(reg)) or reg not in layout:
            return None
        found = layout[reg].get(str(field).lower())
        if not found or len(found) != 1 or len(found[0]) != 1:     # 同名字段只出现一次，且是连续的一段位
            return None
        (start, width), = found[0]
        return start, width

    def width_of(f):
        pos = position(*f)
        return pos[1] if pos else None

    # ---- 每个特性的 ID 寄存器定义（模板引用到的特性和行为特性用同一套办法）
    in_spec = {p["name"] for p in feats["parameters"]}
    problems += ["行为特性 %s 不在 Features.json 里" % t for t in traits if t not in in_spec]
    problems += ["行为特性 %s 在 TRAIT_REFS 里没有 Arm 依据" % t for t in traits if t not in TRAIT_REFS]
    wanted = sorted(set(needed) | set(traits))
    rules = {}
    for p in feats["parameters"]:
        if p["name"] not in wanted:
            continue
        defs, skipped = [], []
        for c in p["constraints"]:
            premise, body = set(), c
            if binop(c, "==>"):
                feature_refs(c["left"], premise)
                premise.discard("FEAT_AA64EL1")
                body = c["right"]
            if not binop(body, "<=>"):
                continue                                   # 版本号或特性之间的蕴含，不是定义式
            if identifier(body["left"]) != p["name"]:
                skipped.append(show(body))
                continue
            status, conds = conds_of(body["right"], width_of)
            if status == "other_state":
                continue                                   # AArch32 / 外部调试寄存器上的定义
            if status != "ok":
                skipped.append(show(body["right"]))
                continue
            defs.append({"premise": sorted(premise), "conds": conds, "text": show(body["right"])})
        unconditional = [d for d in defs if not d["premise"]]
        rule = {"conds": [], "premise": [], "notes": [], "skipped": skipped, "manual_hwcap": None}
        for d in (unconditional or defs):
            rule["conds"] += d["conds"]
            rule["premise"] = sorted(set(rule["premise"]) | set(d["premise"]))
            rule["notes"].append(d["text"])
        if p["name"] in MANUAL_HWCAP:
            if p["name"] in traits:
                problems.append("行为特性 %s 没有可用的 ID 定义式，不能当行为特性推导" % p["name"])
            rule["manual_hwcap"] = list(MANUAL_HWCAP[p["name"]])
        rules[p["name"]] = rule

    # ---- 给条件填上位位置，并检查取值范围
    reg_names = set()
    for name in wanted:
        if name not in rules:
            continue
        rule = rules[name]
        resolved = []
        for c in rule["conds"]:
            pos = position(c["reg"], c["field"])
            if pos is None:
                problems.append("%s: 字段定位失败 %s.%s" % (name, c["reg"], c["field"]))
                continue
            c["shift"], c["width"] = pos
            if not -(1 << (c["width"] - 1)) <= c["value"] < 1 << c["width"]:
                problems.append("%s: 比较值超出字段范围 %s" % (name, c))
                continue
            reg_names.add(c["reg"])
            resolved.append(c)
        rule["conds"] = resolved

    # ---- HWCAP 位表：只保留条件全部能定位到字段的位。定位不到的只是收不进表（相应特性改由 ID 规则判定），记为警告。
    hw_rows, warnings = [], []
    for name, conds, is_or in hwcap_conds:
        if name not in hwcap_bits:
            continue
        row = []
        for reg, field, value in conds:
            pos = position(reg, field)
            if pos is None:
                warnings.append("HWCAP %s 的条件 %s.%s 在规范包里定位不到字段，未收进 HWCAP 位表" % (name, reg, field))
                break
            row.append({"reg": reg, "shift": pos[0], "width": pos[1], "value": value})
        else:
            word, bit = hwcap_bits[name]
            hw_rows.append({"name": name, "word": word, "bit": bit, "is_or": is_or, "conds": row})
    hw_rows.sort(key=lambda r: (r["word"], r["bit"]))

    # 每个特性能从哪些 HWCAP 位得到证据
    for name in wanted:
        if name not in rules:
            continue
        names = set()
        for c in rules[name]["conds"]:
            for h in hw_rows:
                if not h["is_or"] and any(x["reg"] == c["reg"] and x["shift"] == c["shift"] and x["width"] == c["width"]
                                          for x in h["conds"]):
                    names.add(h["name"])
        rules[name]["hwcap_related"] = sorted(names, key=lambda n: hwcap_bits[n])

    # ---- 汇总
    no_id = [n for n in wanted if n in rules and not rules[n]["conds"]]
    no_hw = [n for n in wanted if n in rules and rules[n]["conds"] and not rules[n]["hwcap_related"]]
    with_premise = [n for n in wanted if n in rules and rules[n]["conds"] and rules[n]["premise"]]
    regs = sorted(reg_names | {c["reg"] for h in hw_rows for c in h["conds"]})   # HWCAP 对照表用到的寄存器也要读
    problems += ["寄存器 %s 没有 mrs 编码" % r for r in regs if r not in mrs_encodings]

    # ---- 输出
    def record(name):
        r = rules[name]
        return {
            "name": name,
            "conds": [{"reg": c["reg"], "field": c["field"], "shift": c["shift"], "width": c["width"],
                       "signed": c["signed"], "value": c["value"]} for c in r["conds"]],
            "premise": r["premise"],
            "manual_hwcap": r["manual_hwcap"],
            "hwcap_related": r["hwcap_related"],
            "notes": r["notes"],
            "skipped": r["skipped"],
        }

    notes = []
    notes.append("没有 ID 规则的 %d 个：%s" % (
        len(no_id), "、".join("%s（%s）" % (n, "人工指定 %s" % rules[n]["manual_hwcap"][0] if rules[n]["manual_hwcap"] else "规范里没有可用的定义式")
                              for n in no_id)))
    notes.append("只有 ID 规则、HWCAP 里没有对应位的 %d 个：%s" % (len(no_hw), "、".join(no_hw)))
    notes.append("定义式带其他特性作前提的 %d 个（推导时直接按定义式判定；前提特性不存在时相应字段读出为 0）：%s"
                 % (len(with_premise), "、".join(with_premise)))
    notes += ["未能收进 HWCAP 位表的位（相应特性改由 ID 规则判定）：%s" % w for w in warnings]
    notes += ["生成时发现的问题（请先处理）：%s" % p for p in problems]
    out = OrderedDict([
        ("_schema", 1),
        ("_about", "由 gen_feat_rules.py 生成，请勿手改；重新生成的命令见 el0_mvp/README.md。"
                   "isa_features 是模板库引用到、决定指令在不在的 FEAT_*；behavior_traits 是不决定指令在不在、"
                   "但改变已有指令行为的特性，每条带 Arm 依据（ref）；hwcap_bits 是 Linux 的 HWCAP 位与 ID 寄存器条件的对照。"
                   "cond 统一写成“字段值 >= value”（signed 为真时字段按有符号解释）。"),
        ("_sources", OrderedDict([
            ("spec", "%s build %s" % (version.get("ref"), version.get("build"))),
            ("linux_commit", args.linux_commit),
            ("templates", len(needed)),
        ])),
        ("_notes", notes),
        ("registers", OrderedDict((r, OrderedDict([("encoding", mrs_encodings.get(r))])) for r in regs)),
        ("isa_features", [record(n) for n in needed if n in rules]),
        ("behavior_traits", [dict(record(t), affects=TRAIT_REFS[t]["affects"], ref=TRAIT_REFS[t]["ref"]) for t in traits if t in rules]),
        ("hwcap_bits", hw_rows),
        ("hwcap_all", [OrderedDict([("name", name), ("word", word), ("bit", bit)])
                       for name, (word, bit) in sorted(hwcap_bits.items(), key=lambda kv: kv[1])]),
    ])
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("已写出 %s" % args.out)
    for n in notes:
        print("  " + n)
    for name in wanted:
        if name in rules:
            for s in rules[name]["skipped"]:
                print("  未采用  %s: %s" % (name, s))
    if problems:
        print("问题：", file=sys.stderr)
        for p in problems:
            print("  " + p, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
