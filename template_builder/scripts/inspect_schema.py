#!/usr/bin/env python3
"""只读探查 AARCHMRS 机读规范 JSON 的真实结构（步骤一）。

绝不打印数据文件全文：只输出聚合统计、字段名集合和少量**截断**样例。
用法（数据目录是外部输入，请用 -I 隔离模式运行，并以参数传路径）:
    python -I scripts/inspect_schema.py --instructions aarchmrs_2026_09/Instructions.json \
        [--features aarchmrs_2026_09/Features.json] [--isa A64] [--samples 2]
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict

sys.setrecursionlimit(20000)

FEAT_RE = re.compile(r"^FEAT_[A-Za-z0-9_]+$")
VALUE_FMT_RE = re.compile(r"^(0(b[01x]+|x[0-9A-Fa-f]+)|'[01x]+')$")


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def short(obj, max_len=400):
    """截断的 JSON 文本，防止样例把大对象整个打出来。"""
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= max_len else s[:max_len] + " ...<截断,共 %d 字符>" % len(s)


def bits_of(value_obj):
    """取出 Values.Value.value 的位串，去掉单引号。"""
    return str(value_obj.get("value")).strip("'") if isinstance(value_obj, dict) else ""


def classify_bitstring(s):
    """按 Values.Value.value 的真实 pattern 归类位串写法。"""
    if not isinstance(s, str):
        return "非字符串:" + type(s).__name__
    if not VALUE_FMT_RE.match(s):
        return "不符合 schema pattern: " + repr(s[:40])
    if s.startswith("'"):
        return "二进制单引号含x '01x1'" if "x" in s else "二进制单引号 '0101'"
    return "0b/0x 前缀"


def show_counter(c, indent="  "):
    for k, v in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        print("%s%-60s %8d" % (indent, str(k), v))


class TypeRegistry:
    """记录遍历中出现的每个带 _type 的对象：出现次数与键集合。"""

    def __init__(self):
        self.counts = Counter()
        self.keysets = defaultdict(Counter)

    def visit(self, obj):
        if isinstance(obj, dict):
            t = obj.get("_type")
            if isinstance(t, str):
                self.counts[t] += 1
                self.keysets[t][tuple(sorted(k for k in obj if k != "_type"))] += 1
            for v in obj.values():
                self.visit(v)
        elif isinstance(obj, list):
            for v in obj:
                self.visit(v)


def walk(node, path=(), depth=0):
    """DFS 前序遍历指令树，产出 (node, path, depth)。path 是从根开始的 name 元组。"""
    yield node, path, depth
    for ch in node.get("children") or []:
        yield from walk(ch, path + (ch.get("name"),), depth + 1)


def walk_ast(expr):
    """遍历 AST 表达式子树，产出所有 dict 节点。"""
    if isinstance(expr, dict):
        yield expr
        for v in expr.values():
            yield from walk_ast(v)
    elif isinstance(expr, list):
        for v in expr:
            yield from walk_ast(v)


def ast_str(e):
    """把 AST 表达式渲染成可读字符串（只用于展示）。"""
    t = e.get("_type")
    if t == "AST.Bool":
        return "true" if e.get("value") else "false"
    if t == "AST.Identifier":
        return str(e.get("value"))
    if t == "AST.Integer":
        return str(e.get("value"))
    if t == "Values.Value":
        return str(e.get("value"))
    if t == "AST.Function":
        return "%s(%s)" % (e.get("name"), ", ".join(ast_str(a) for a in e.get("arguments") or []))
    if t == "AST.BinaryOp":
        return "(%s %s %s)" % (ast_str(e.get("left")), e.get("op"), ast_str(e.get("right")))
    if t == "AST.UnaryOp":
        return "%s%s" % (e.get("op"), ast_str(e.get("expr")))
    if t == "AST.Set":
        return "{%s}" % ", ".join(ast_str(v) for v in e.get("values") or [])
    if t == "AST.SquareOp":
        return "%s[%s]" % (ast_str(e.get("var")), ", ".join(ast_str(a) for a in e.get("arguments") or []))
    return "<%s> %s" % (t, short(e, 120))


def split_conjuncts(e):
    """把 && 链拆成合取项列表（非 && 表达式原样返回为单项）。"""
    if isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") == "&&":
        return split_conjuncts(e.get("left")) + split_conjuncts(e.get("right"))
    return [e]


def describe_top(doc, label):
    print("\n== %s 顶层结构 ==" % label)
    for k, v in doc.items():
        if isinstance(v, dict):
            print("  %-20s dict  %6d 个键" % (k, len(v)))
        elif isinstance(v, list):
            print("  %-20s list  %6d 项" % (k, len(v)))
        else:
            print("  %-20s %s = %s" % (k, type(v).__name__, short(v)))


def describe_isas(doc):
    isas = doc.get("instructions") or []
    print("\n== 指令集列表 (instructions[]) ==")
    for isa in isas:
        enc = isa.get("encoding") or {}
        kids = isa.get("children") or []
        depth_max = max(d for _, _, d in walk(isa))
        print("  _type=%s name=%r read_width=%s encoding.width=%s 直接子节点=%d 最大深度=%d"
              % (isa.get("_type"), isa.get("name"), isa.get("read_width"), enc.get("width"),
                 len(kids), depth_max))
    return isas


def describe_tree(isa):
    reg = TypeRegistry()
    reg.visit(isa)
    print("\n== A64 树内全部对象：_type 出现次数 ==")
    show_counter(reg.counts)
    print("\n== 各 _type 的键集合（出现次数最多的前 4 种） ==")
    for t in sorted(reg.keysets):
        for keys, c in reg.keysets[t].most_common(4):
            print("  %-36s x%-6d %s" % (t, c, list(keys)))

    print("\n== A64 树形状 ==")
    by_type = defaultdict(Counter)
    kids_by_type = defaultdict(Counter)
    keys_by_type = defaultdict(Counter)
    max_depth = 0
    for node, path, depth in walk(isa):
        t = node.get("_type")
        by_type[t][depth] += 1
        max_depth = max(max_depth, depth)
        for ch in node.get("children") or []:
            kids_by_type[t][ch.get("_type")] += 1
        for k in node:
            keys_by_type[t][k] += 1
    print("  最大深度: %d" % max_depth)
    for t in sorted(by_type):
        ds = by_type[t]
        print("  %-36s 共 %5d，深度范围 %d..%d，子节点类型: %s"
              % (t, sum(ds.values()), min(ds), max(ds), dict(kids_by_type[t])))
        print("      键频率: %s" % dict(keys_by_type[t].most_common()))

    # 附属字段的真实形态：是 null、空容器还是有内容
    print("\n== Instruction / InstructionAlias 附属字段形态 ==")
    shape = defaultdict(Counter)
    propkeys = Counter()
    for node, path, depth in walk(isa):
        t = node.get("_type")
        if t not in ("Instruction.Instruction", "Instruction.InstructionAlias"):
            continue
        for k, v in node.items():
            if k in ("_type", "name", "encoding", "assembly", "condition", "preferred", "operation_id"):
                continue
            shape[(t.split(".")[-1], k)][type(v).__name__ + ("(空)" if not v else "(非空)")] += 1
        for pk in node.get("properties") or {}:
            propkeys[pk] += 1
    for k in sorted(shape):
        print("  %-45s %s" % (k, dict(shape[k])))
    print("  properties 的键频次: %s" % dict(propkeys))
    print("  _meta.encoded_in 样例: %s" % short(
        next(((n.get("_meta") or {}).get("encoded_in") for n, p, d in walk(isa)
              if (n.get("_meta") or {}).get("encoded_in")), None), 300))


def describe_encodesets(isa):
    widths = Counter()
    item_types = Counter()
    value_types = Counter()
    value_fmt = Counter()
    sbm_fmt = Counter()
    range_keys = Counter()
    len_mismatch = []
    field_shapes = Counter()
    field_shape_samples = defaultdict(list)
    soft_fixed = []
    extra_keys = Counter()

    for node, path, depth in walk(isa):
        enc = node.get("encoding")
        if not isinstance(enc, dict):
            continue
        widths[enc.get("width")] += 1
        for k in enc:
            if k not in ("_type", "width", "values", "_meta"):
                extra_keys[k] += 1
        for it in enc.get("values") or []:
            t = it.get("_type")
            item_types[t] += 1
            rng = it.get("range") or {}
            range_keys[tuple(sorted(rng))] += 1
            w = rng.get("width")
            val = it.get("value")
            value_types[(t.split(".")[-1], val.get("_type") if isinstance(val, dict) else type(val).__name__)] += 1
            s = bits_of(val)
            value_fmt[classify_bitstring(val.get("value") if isinstance(val, dict) else None)] += 1
            sbm_obj = it.get("should_be_mask")
            sbm_fmt["缺失" if sbm_obj is None else classify_bitstring(sbm_obj.get("value"))] += 1
            s2 = bits_of(sbm_obj)
            if len(s) != w or (sbm_obj is not None and len(s2) != w):
                len_mismatch.append((path, it))
            if t == "Instruction.Encodeset.Field":
                k = ("全x" if set(s) == {"x"} else "全固定" if set(s) <= {"0", "1"} else "混合") + \
                    (" + should_be_mask含1" if "1" in s2 else "")
                field_shapes[k] += 1
                if len(field_shape_samples[k]) < 3:
                    field_shape_samples[k].append(("/".join(map(str, path)) or "<root>", it.get("name"),
                                                   "%d:%d" % (rng.get("start") + w - 1, rng.get("start")), s, s2))
            if "1" in s2:
                soft_fixed.append((path, t.split(".")[-1], it.get("name"), rng.get("start"), w, s, s2))

    print("\n== Encodeset ==")
    print("  encoding.width 分布: %s" % dict(widths))
    print("  encoding 的额外键: %s" % dict(extra_keys))
    print("  values[] 条目 _type 分布: %s" % dict(item_types))
    print("  range 的键集合分布: %s" % {k: v for k, v in range_keys.items()})
    print("  (条目类型, value._type) 分布:")
    for k, c in sorted(value_types.items(), key=lambda kv: -kv[1]):
        print("      %-28s %6d" % (k, c))
    print("  Values.Value.value 的书写格式分布: %s" % dict(value_fmt))
    print("  should_be_mask 书写格式分布: %s" % dict(sbm_fmt))
    print("  位串长度 != range.width 的条目数: %d %s" % (len(len_mismatch), [short(x[1], 120) for x in len_mismatch[:3]]))
    print("  Field 的值形态分布:")
    show_counter(field_shapes, "      ")
    for k in sorted(field_shape_samples):
        print("      样例 %s: %s" % (k, field_shape_samples[k]))
    print("  含软固定位(should_be_mask 含 '1') 的条目数: %d，按条目类型: %s"
          % (len(soft_fixed), dict(Counter(x[1] for x in soft_fixed))))
    print("  软固定位条目中 Bits 类型: %s" % [x for x in soft_fixed if x[1] == "Bits"])
    print("  软固定位条样例: %s" % [x for x in soft_fixed if x[1] == "Field"][:4])


def describe_merge(isa):
    """同一节点内条目是否重叠；按位模拟父->子合并的事件规模；叶子的显式覆盖位数。"""
    print("\n== 同一 encodeset 内部条目位重叠 ==")
    intra = Counter()
    own_bits = Counter()
    for node, path, depth in walk(isa):
        seen = {}
        for it in (node.get("encoding") or {}).get("values") or []:
            s, w = it["range"]["start"], it["range"]["width"]
            for b in range(s, s + w):
                intra["重叠位次数"] += b in seen
                seen[b] = 1
        own_bits[len(seen)] += 1
    print("  重叠位次数: %d" % intra["重叠位次数"])
    print("  每个节点自身 encodeset 覆盖的位数分布: %s" % dict(sorted(own_bits.items())))

    events = Counter()
    conflicts = []

    def merge(node, bits, covered, path):
        bits, covered = list(bits), list(covered)
        for it in (node.get("encoding") or {}).get("values") or []:
            s, w = it["range"]["start"], it["range"]["width"]
            val = bits_of(it["value"])
            sbm = bits_of(it.get("should_be_mask"))
            for i, ch in enumerate(val):
                b = s + w - 1 - i
                covered[b] = True
                m = sbm[i] if i < len(sbm) else "0"
                loc = "x" if ch == "x" else ("s" + ch if m == "1" else ch)
                inh = bits[b]
                if loc == "x":
                    events["子节点x落在父节点已定位(保留父值)"] += inh != "x"
                    continue
                if inh == "x":
                    events["细化 未定->" + loc] += 1
                elif inh == loc:
                    events["冗余重述 %s" % loc] += 1
                elif inh.lstrip("s") == loc.lstrip("s"):
                    events["软/硬同值 %s->%s" % (inh, loc)] += 1
                else:
                    events["冲突 %s->%s" % (inh, loc)] += 1
                    if len(conflicts) < 10:
                        conflicts.append((path, b, inh, loc, it.get("name"), val, sbm))
                # 硬固定位不会被软固定位或 x 削弱
                if not (inh in ("0", "1") and loc.startswith("s")):
                    bits[b] = loc
        return bits, covered

    # DFS 携带状态：每个节点只统计自己这一层的合并事件
    cov = Counter()
    uncovered = []

    def dfs(node, bits, covered, path):
        bits, covered = merge(node, bits, covered, "/".join(map(str, path)))
        if node.get("_type") == "Instruction.Instruction":
            n = sum(covered)
            cov[n] += 1
            if n < 32 and len(uncovered) < 10:
                uncovered.append(("/".join(map(str, path)), [i for i, c in enumerate(covered) if not c]))
        for ch in node.get("children") or []:
            dfs(ch, bits, covered, path + (ch.get("name"),))

    dfs(isa, ["x"] * 32, [False] * 32, ())
    print("\n== 父->子按位合并事件（每个节点相对其祖先的已合并状态） ==")
    show_counter(events, "  ")
    print("  冲突样例: %s" % conflicts)

    print("\n== Instruction 叶子的显式覆盖位数（沿路径被任何条目触及的位） ==")
    print("  覆盖位数分布: %s" % dict(sorted(cov.items())))
    print("  覆盖 32 位的叶子: %d / %d" % (cov[32], sum(cov.values())))
    for p, b in uncovered:
        print("      未覆盖样例 %s 缺位 %s" % (p, b))


def describe_conditions(isa):
    hosts = Counter()
    ast_types = Counter()
    funcs = Counter()
    ops = Counter()
    feats = Counter()
    kinds = Counter()
    kind_samples = defaultdict(list)

    for node, path, depth in walk(isa):
        for field in ("condition", "preferred"):
            if field not in node:
                continue
            cond = node[field]
            hosts[(field, node.get("_type").split(".")[-1], "null" if cond is None else "AST")] += 1
            for d in walk_ast(cond):
                t = d.get("_type")
                ast_types[t] += 1
                if t == "AST.Function":
                    funcs[d.get("name")] += 1
                elif t in ("AST.BinaryOp", "AST.UnaryOp"):
                    ops["%s %s" % (t.split(".")[-1], d.get("op"))] += 1
                elif t == "AST.Identifier" and FEAT_RE.match(str(d.get("value"))):
                    feats[d.get("value")] += 1
            if field == "condition":
                k = classify_condition(cond)
                kinds[(node.get("_type").split(".")[-1], k)] += 1
                if not k.startswith("常量") and k != "仅特性":
                    kind_samples[k].append(("/".join(map(str, path)), ast_str(cond)[:200]))

    print("\n== 条件字段 (condition / preferred) ==")
    print("  (字段, 节点类型, 取值形态) -> 数量:")
    show_counter(hosts, "      ")
    print("  条件子树内 AST._type 分布:")
    show_counter(ast_types, "      ")
    print("  AST.Function 名字分布: %s" % dict(funcs))
    print("  运算符分布: %s" % dict(ops))
    print("  出现过的 FEAT_* 标识符个数: %d" % len(feats))
    print("  condition 的语义分类 (节点类型, 类别) -> 数量:")
    show_counter(kinds, "      ")
    for k in sorted(kind_samples):
        print("  样例 [%s]" % k)
        for p, s in kind_samples[k][:4]:
            print("      %s\n        %s" % (p, s))


def classify_condition(cond):
    """常量true / 仅特性 / 特性+位域约束 / 含位域逻辑。"""
    if isinstance(cond, dict) and cond.get("_type") == "AST.Bool":
        return "常量%s" % cond.get("value")
    funcs = {d.get("name") for d in walk_ast(cond) if d.get("_type") == "AST.Function"}
    idents = [d.get("value") for d in walk_ast(cond) if d.get("_type") == "AST.Identifier"]
    non_feat = [i for i in idents if not FEAT_RE.match(str(i))]
    if set(funcs) <= {"IsFeatureImplemented"} and not non_feat:
        return "仅特性"
    if set(funcs) <= {"IsFeatureImplemented"}:
        return "特性+位域约束(==/!=/IN)"
    return "含复杂位域逻辑"


def describe_assembly_operations(doc, isa):
    rules = doc.get("assembly_rules") or {}
    ops = doc.get("operations") or {}
    sym_types = Counter()
    rule_ref = Counter()
    rule_types = Counter()
    rule_display = Counter()
    rule_cond = Counter()
    op_types = Counter()
    op_keys = Counter()
    op_text = Counter()
    op_missing = []
    first_symbol = Counter()
    description_text = Counter()

    for node, path, depth in walk(isa):
        asm = node.get("assembly")
        if isinstance(asm, dict):
            symbols = asm.get("symbols") or []
            first_symbol[(node.get("_type").split(".")[-1],
                          symbols[0].get("_type").split(".")[-1] if symbols else "空")] += 1
            desc = asm.get("description") or {}
            description_text[bool(desc.get("before") or desc.get("after"))] += 1
            for s in symbols:
                sym_types[s.get("_type")] += 1
                if "rule_id" in s:
                    rule_ref[s["rule_id"]] += 1
        oid = node.get("operation_id")
        if isinstance(oid, str) and oid not in ops:
            op_missing.append(("/".join(map(str, path)), oid))
    for rid, r in rules.items():
        rule_types[r.get("_type")] += 1
        d = r.get("display")
        rule_display[(r.get("_type").split(".")[-1], type(d).__name__)] += 1
        c = r.get("condition")
        rule_cond[(r.get("_type").split(".")[-1], "无" if c is None else
                   "true" if c == {"_type": "AST.Bool", "value": True} else "其他表达式")] += 1
    for oid, o in ops.items():
        op_types[o.get("_type")] += 1
        op_keys[tuple(sorted(o))] += 1
        op_text[str(o.get("operation"))[:40]] += 1

    print("\n== 汇编层 ==")
    print("  (节点类型, 首符号类型) -> 数量: %s" % dict(first_symbol))
    print("  assembly.description 非空的节点数: %d / %d" % (description_text[True], sum(description_text.values())))
    print("  assembly.symbols[] 的 _type 分布: %s" % dict(sym_types))
    print("  assembly_rules: %d 条; _type 分布 %s" % (len(rules), dict(rule_types)))
    print("  assembly_rules 的 (类型, display 类型) 分布: %s" % dict(rule_display))
    print("  assembly_rules 的 (类型, condition) 分布: %s" % dict(rule_cond))
    print("  被引用的 rule_id 个数: %d; 在 assembly_rules 中找不到的: %d"
          % (len(rule_ref), len([r for r in rule_ref if r not in rules])))
    print("  规则样例: SPACE=%s COMMA=%s" % (short(rules.get("SPACE"), 120), short(rules.get("COMMA"), 120)))
    print("\n== 操作层 (operations) ==")
    print("  operations: %d 条; _type 分布 %s" % (len(ops), dict(op_types)))
    print("  operations 键集合: %s" % dict(op_keys))
    print("  operation 文本(前40字符)分布: %s" % dict(op_text.most_common(4)))
    print("  operation_id 指向不存在 operation 的节点数: %d" % len(op_missing))


def describe_features(features, isa):
    describe_top(features, "Features.json")
    params = features.get("parameters") or []
    print("\n== Features.json parameters ==")
    print("  _type 分布: %s" % dict(Counter(p.get("_type") for p in params)))
    print("  首条键: %s" % sorted(params[0]) if params else "  <空>")
    names = {p.get("name") for p in params}
    used = {d["arguments"][0].get("value") for n, p, d in walk(isa)
            for f in ("condition", "preferred") for d in walk_ast(n.get(f))
            if isinstance(d, dict) and d.get("_type") == "AST.Function"
            and d.get("name") == "IsFeatureImplemented" and d.get("arguments")}
    print("  A64 条件引用的 FEAT_* 个数: %d; 不在 parameters 中的: %s" % (len(used), sorted(used - names)))


def sample_nodes(isa, n):
    """每种节点类型给 1 个截断样例；另给含软固定位、含位域约束条件的样例。"""
    print("\n== 样例（截断） ==")
    seen = set()
    soft_done = field_done = 0
    for node, path, depth in walk(isa):
        t = node.get("_type")
        if t not in seen and depth >= 1:
            seen.add(t)
            print("\n[%s] 路径=%s 深度=%d\n  %s" % (t, "/".join(map(str, path)), depth, short(node, 700)))
        if soft_done < n and depth >= 1:
            for it in (node.get("encoding") or {}).get("values") or []:
                if "1" in bits_of(it.get("should_be_mask")):
                    print("\n[含软固定位 should_be_mask] 路径=%s\n  条目=%s"
                          % ("/".join(map(str, path)), short(it, 300)))
                    soft_done += 1
                    break
        if field_done < n and depth >= 1 and classify_condition(node.get("condition")) == "特性+位域约束(==/!=/IN)":
            print("\n[condition 含位域约束] 路径=%s %s\n  condition=%s"
                  % ("/".join(map(str, path)), t.split(".")[-1], ast_str(node["condition"])))
            field_done += 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instructions", required=True)
    ap.add_argument("--features")
    ap.add_argument("--isa", default="A64", help="要深入探查的指令集名称（默认 A64）")
    ap.add_argument("--samples", type=int, default=2)
    args = ap.parse_args()

    doc = load(args.instructions)
    describe_top(doc, "Instructions.json")
    isas = describe_isas(doc)

    isa = next((i for i in isas if i.get("name") == args.isa), None)
    if isa is None:
        print("\n!! 未找到名为 %r 的指令集" % args.isa)
        return 2

    print("\n" + "#" * 70)
    print("# 以下为指令集 %r 的深入探查" % args.isa)
    print("#" * 70)
    describe_tree(isa)
    describe_encodesets(isa)
    describe_merge(isa)
    describe_conditions(isa)
    describe_assembly_operations(doc, isa)
    if args.features:
        describe_features(load(args.features), isa)
    sample_nodes(isa, args.samples)
    return 0


if __name__ == "__main__":
    sys.exit(main())
