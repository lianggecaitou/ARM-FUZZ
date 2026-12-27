#!/usr/bin/env python3
"""步骤二：展平 A64 解码树、合并位约束，导出指令模板库并自动自检。

字段名与结构均以 scripts/inspect_schema.py 的真实探查结果为准，
见 output/schema_notes.md。

用法（数据目录是外部输入，请用 -I 隔离模式运行，并以参数传路径）:
    python -I scripts/extract_a64_templates.py \
        --instructions aarchmrs_2026_09/Instructions.json \
        --features     aarchmrs_2026_09/Features.json \
        --isa A64 --out-dir output

输出（都写入 --out-dir）:
    a64_templates_raw.jsonl   每条具体编码一行：Instruction(is_alias=false) 与 InstructionAlias(is_alias=true)
    stats_report.md           一致性自检结果与分布统计
    selfcheck_anomalies.json  报告中引用的全部异常/明细（机器可读）
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

sys.setrecursionlimit(10000)

WIDTH = 32
FULL = 0xFFFFFFFF
FEAT_RE = re.compile(r"^FEAT_[A-Za-z0-9_]+$")
BITSTR_RE = re.compile(r"^'[01x]+'$")
HEX32_RE = re.compile(r"^0x[0-9A-F]{8}$")

T_SET = "Instruction.InstructionSet"
T_GROUP = "Instruction.InstructionGroup"
T_INST = "Instruction.Instruction"
T_ALIAS = "Instruction.InstructionAlias"
T_BITS = "Instruction.Encodeset.Bits"
T_FIELD = "Instruction.Encodeset.Field"
T_LITERAL = "Instruction.Symbols.Literal"
T_REF = "Instruction.Symbols.RuleReference"

# 每个位在合并状态中的取值
X, V = "X", "V"            # 未定 / 变量位
STRONG = ("0", "1")        # 强固定位
SOFT = ("s0", "s1")        # 软固定位（should_be_mask）

TOP_GROUP_FAMILY = {
    "dpimm": "标量整数（立即数）",
    "dpreg": "标量整数（寄存器）",
    "ldst": "访存",
    "control": "系统 / 控制 / 异常",
    "simd_dp": "SIMD / 浮点",
    "sve": "SVE",
    "sme": "SME",
    "reserved": "永久未定义",
}

REQUIRED_KEYS = ("uid", "name", "mnemonic", "is_alias", "group_path", "required_features",
                 "encoding", "bitfields", "asm_template", "operation_id")
ENC_KEYS = ("mask", "fixed", "soft_mask", "soft_value", "unspecified_mask")

# 报告末尾的三条人工核对样本：(类别, 选取规则, Arm ARM 标题, 编码图, 期望 mask, 期望 fixed)。
# 选取规则为 ("uid", uid) 或 ("name", 顶层分组, 节点名)。
# 期望值是人工录入的 Arm ARM 编码，并用 llvm-mc 20.1.2 的 -show-encoding 实际编码核对过：
#   add x0, x1, #0        -> 0x91000000        ldr x0, [x1]                  -> 0xf9400020
#   add z0.b, p0/m, z1.b  -> 0x04000020 (+sve)
SAMPLE_SPECS = [
    ("标量整数", ("uid", "A64/dpimm/addsub_imm/ADD_64_addsub_imm"), "ADD (immediate), 64-bit",
     "sf=1 op=0 S=0 100010 sh imm12 Rn Rd", 0xFF800000, 0x91000000),
    ("访存", ("name", "ldst", "LDR_64_ldst_pos"), "LDR (immediate, unsigned offset), 64-bit",
     "size=11 111 V=0 01 opc=01 imm12 Rn Rt", 0xFFC00000, 0xF9400000),
    ("SVE", ("uid", "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_"),
     "ADD (vectors, predicated)", "00000100 xx000000 xxx000 Pt2 M:Zm Pg Zdn", 0xFF3FE000, 0x04000000),
]


def log(msg=""):
    print(msg, flush=True)


def unquote(s):
    """Values.Value.value -> 位串；不是 '01x' 单引号形式时返回 None。"""
    if isinstance(s, str) and BITSTR_RE.match(s):
        return s[1:-1]
    return None


def hex32(v):
    return "0x%08X" % v


def md_cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def md_table(headers, rows):
    out = ["| " + " | ".join(md_cell(h) for h in headers) + " |",
           "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows:
        out.append("| " + " | ".join(md_cell(c) for c in r) + " |")
    return "\n".join(out)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- AST 工具

def ast_str(e):
    """把 AST 表达式渲染成可读字符串。"""
    if not isinstance(e, dict):
        return "null" if e is None else json.dumps(e, ensure_ascii=False)
    t = e.get("_type")
    if t == "AST.Bool":
        return "true" if e.get("value") else "false"
    if t in ("AST.Identifier", "AST.Integer", "Values.Value"):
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
    return "<%s>" % t


def split_conjuncts(e):
    """把 && 链拆成合取项列表（顶层不是 && 时整体作为一项）。"""
    if isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") == "&&":
        return split_conjuncts(e.get("left")) + split_conjuncts(e.get("right"))
    return [e]


def and_join(asts):
    """把若干 AST 用 && 左结合地拼起来。"""
    node = asts[0]
    for nxt in asts[1:]:
        node = {"_type": "AST.BinaryOp", "left": node, "op": "&&", "right": nxt}
    return node


def is_feature_atom(e):
    """IsFeatureImplemented(FEAT_xxx) 形态的 AST.Function。"""
    return (isinstance(e, dict) and e.get("_type") == "AST.Function"
            and e.get("name") == "IsFeatureImplemented"
            and len(e.get("arguments") or []) == 1
            and isinstance(e["arguments"][0], dict)
            and e["arguments"][0].get("_type") == "AST.Identifier")


def feature_clause(e):
    """e 是单个特性原子或它们的 || 链时返回特性名列表，否则返回 None。"""
    if is_feature_atom(e):
        return [e["arguments"][0]["value"]]
    if isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") == "||":
        left, right = feature_clause(e.get("left")), feature_clause(e.get("right"))
        return left + right if left is not None and right is not None else None
    return None


def feature_cnf(e, limit=64):
    """纯特性表达式（只含 &&、||、特性原子）-> CNF 子句列表；否则返回 None。

    只做机械的分配律展开，不改变语义；子句数超过 limit 时放弃，交由调用方保留原始 AST。
    """
    if is_feature_atom(e):
        return [[e["arguments"][0]["value"]]]
    if isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") in ("&&", "||"):
        left, right = feature_cnf(e.get("left")), feature_cnf(e.get("right"))
        if left is None or right is None:
            return None
        if e["op"] == "&&":
            merged = left + right
        else:
            merged = [sorted(set(a) | set(b)) for a in left for b in right]
        out = absorb_clauses(merged)
        return out if len(out) <= limit else None
    return None


def absorb_clauses(clauses):
    """CNF 化简：去重，并按吸收律去掉包含其他子句的超子句。"""
    unique = []
    for cl in clauses:
        cl = sorted(set(cl))
        if cl not in unique:
            unique.append(cl)
    return [c for c in unique if not any(c != d and set(c) > set(d) for d in unique)]


def eval_feature_ast(e, impl):
    """在给定的已实现特性集合上求值特性表达式 AST。"""
    if not isinstance(e, dict):
        raise ValueError("不是 AST 节点: %r" % (e,))
    t = e.get("_type")
    if t == "AST.Bool":
        return bool(e.get("value"))
    if is_feature_atom(e):
        return e["arguments"][0]["value"] in impl
    if t == "AST.BinaryOp" and e.get("op") in ("&&", "||"):
        left, right = eval_feature_ast(e.get("left"), impl), eval_feature_ast(e.get("right"), impl)
        return (left and right) if e["op"] == "&&" else (left or right)
    if t == "AST.UnaryOp" and e.get("op") == "!":
        return not eval_feature_ast(e.get("expr"), impl)
    raise ValueError("无法求值的 AST 节点类型: %s" % t)


def collect_refs(e, feats, fields):
    """收集表达式里引用的特性名与字段名（不深入 IsFeatureImplemented 的参数）。"""
    if isinstance(e, dict):
        if is_feature_atom(e):
            name = str(e["arguments"][0]["value"])
            (feats if FEAT_RE.match(name) else fields).append(name)
            return
        if e.get("_type") == "AST.Identifier":
            name = str(e.get("value"))
            (feats if FEAT_RE.match(name) else fields).append(name)
            return
        for v in e.values():
            collect_refs(v, feats, fields)
    elif isinstance(e, list):
        for v in e:
            collect_refs(v, feats, fields)


def clauses_to_expr(clauses):
    parts = []
    for cl in clauses:
        atoms = ["IsFeatureImplemented(%s)" % f for f in cl]
        parts.append(atoms[0] if len(atoms) == 1 else "(" + " || ".join(atoms) + ")")
    return " && ".join(parts) if parts else "true"


# ---------------------------------------------------------------- 异常收集

class Anomalies:
    """按类别收集所有“没有静默吞掉”的边界情况。"""

    def __init__(self):
        self.items = defaultdict(list)

    def add(self, kind, **detail):
        self.items[kind].append(detail)

    def count(self, kind):
        return len(self.items.get(kind, ()))   # 查询不创建空条目


# ---------------------------------------------------------------- 汇编渲染

class AsmRenderer:
    """按 schema_notes 第 6 节的规则把 assembly.symbols 渲染成模板字符串。"""

    def __init__(self, rules, anom):
        self.rules = rules
        self.anom = anom

    def render_symbols(self, symbols, stack=()):
        out = []
        for s in symbols:
            if not isinstance(s, dict):
                continue
            if s.get("_type") == T_LITERAL:
                out.append(str(s.get("value")))
            elif s.get("_type") == T_REF:
                out.append(self.render_rule(s.get("rule_id"), stack))
            else:
                out.append("<symbol:%s>" % s.get("_type"))
        return "".join(out)

    def render_rule(self, rid, stack):
        rule = self.rules.get(rid)
        if rule is None:
            self.anom.add("asm_rule_missing", rule_id=rid)
            return "<%s>" % rid
        if rid in stack:
            self.anom.add("asm_rule_cycle", rule_id=rid)
            return "<%s>" % rid
        stack = stack + (rid,)
        display = rule.get("display")
        if isinstance(display, str):
            return display
        kind = str(rule.get("_type", "")).rsplit(".", 1)[-1]
        if kind == "Token":
            return str(rule.get("default") or "")
        if kind == "Rule":
            return self.render_symbols((rule.get("symbols") or {}).get("symbols") or [], stack)
        if kind == "Choice":
            alts = [self.render_symbols((c or {}).get("symbols") or [], stack)
                    for c in rule.get("choices") or []]
            nonempty = [a for a in alts if a.strip()]
            return "[" + "|".join(nonempty) + "]" if nonempty else ""
        self.anom.add("asm_rule_unknown_type", rule_id=rid, rule_type=rule.get("_type"))
        return "<%s>" % rid

    @staticmethod
    def normalize(text):
        return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- DFS 状态

class State:
    """DFS 过程中沿路径携带的已合并状态；每个节点拿到一份副本。"""

    def __init__(self):
        self.bits = [X] * WIDTH        # 每位：X 未定 / V 变量 / 0,1 强固定 / s0,s1 软固定
        self.names = [None] * WIDTH    # 变量位的 (字段名, start, width, 来源路径)，最深层优先
        self.fields = {}               # 字段名 -> [(层级, start, width, 来源路径), ...]
        self.conds = []                # 路径上各节点解析后的 condition
        self.group_path = []
        self.events = Counter()
        self.level = 0
        self.node_path = ""

    def copy(self):
        s = State.__new__(State)
        s.bits = list(self.bits)
        s.names = list(self.names)
        s.fields = {k: list(v) for k, v in self.fields.items()}
        s.conds = list(self.conds)
        s.group_path = list(self.group_path)
        s.events = Counter(self.events)
        s.level = self.level
        s.node_path = self.node_path
        return s

    def resolve_field(self, name):
        """字段名 -> 当前最深层定义的位区间；找不到返回 None，有歧义返回字符串 AMBIGUOUS。"""
        entries = self.fields.get(name)
        if not entries:
            return None
        top = max(e[0] for e in entries)
        cands = [e for e in entries if e[0] == top]
        if len({(e[1], e[2]) for e in cands}) != 1:
            return "AMBIGUOUS"
        e = cands[-1]
        return {"start": e[1], "width": e[2], "source": e[3]}


# ---------------------------------------------------------------- 提取器

class Extractor:
    def __init__(self, doc, isa_name, anom):
        self.anom = anom
        self.rules = doc.get("assembly_rules") or {}
        self.operations = doc.get("operations") or {}
        self.renderer = AsmRenderer(self.rules, anom)
        self.isa = next((i for i in doc.get("instructions") or [] if i.get("name") == isa_name), None)
        if self.isa is None:
            raise SystemExit("!! Instructions.json 中没有名为 %r 的 InstructionSet" % isa_name)
        if self.isa.get("_type") != T_SET:
            raise SystemExit("!! 节点 %r 的 _type 是 %r，不是 %s" % (isa_name, self.isa.get("_type"), T_SET))
        self.isa_name = isa_name
        self.records = []
        self.node_types = Counter()
        self.child_types = Counter()

    # ---- 编码合并

    def merge_encodings(self, node, st):
        enc = node.get("encoding")
        if not isinstance(enc, dict):
            self.anom.add("node_without_encoding", uid=st.node_path, node_type=node.get("_type"))
            return
        if enc.get("width") != WIDTH:
            self.anom.add("encoding_width_not_32", uid=st.node_path, width=enc.get("width"))
        seen = {}
        for item in enc.get("values") or []:
            rng = item.get("range") or {}
            start, width = rng.get("start"), rng.get("width")
            bits = unquote((item.get("value") or {}).get("value"))
            sbm_raw = (item.get("should_be_mask") or {}).get("value")
            sbm = unquote(sbm_raw)
            kind = str(item.get("_type", "")).rsplit(".", 1)[-1]
            if kind not in ("Bits", "Field"):
                self.anom.add("unknown_encodeset_item_type", uid=st.node_path, item_type=item.get("_type"))
                continue
            if (not isinstance(start, int) or not isinstance(width, int) or width < 1
                    or start < 0 or start + width > WIDTH):
                self.anom.add("bad_range", uid=st.node_path, range=rng)
                continue
            if bits is None:
                self.anom.add("bitstring_format_unexpected", uid=st.node_path,
                              value=(item.get("value") or {}).get("value"))
                continue
            if sbm_raw is not None and sbm is None:
                self.anom.add("should_be_mask_format_unexpected", uid=st.node_path, should_be_mask=sbm_raw)
            if sbm is None:
                sbm = "0" * width
            if len(bits) != width or len(sbm) != width:
                self.anom.add("bitstring_length_mismatch", uid=st.node_path, range=dict(rng),
                              value=(item.get("value") or {}).get("value"), should_be_mask=sbm_raw)
            name = item.get("name")
            if kind == "Field":
                if isinstance(name, str):
                    st.fields.setdefault(name, []).append((st.level, start, width, st.node_path))
                else:
                    self.anom.add("field_without_name", uid=st.node_path, range=dict(rng))
            for i in range(width):
                b = start + width - 1 - i
                if b in seen:
                    self.anom.add("intra_node_overlap", uid=st.node_path, bit=b,
                                  first=seen[b], second=name or kind)
                seen[b] = name or kind
                ch = bits[i] if i < len(bits) else "x"
                m = sbm[i] if i < len(sbm) else "0"
                if ch not in "01x":
                    self.anom.add("bad_bit_char", uid=st.node_path, bit=b, char=ch)
                    ch = "x"
                self.merge_bit(st, b, ch, m, name, start, width, st.node_path)

    def merge_bit(self, st, b, ch, m, name, start, width, src):
        """把条目的一位合并到继承状态上（schema_notes 第 10 节的状态机）。"""
        ev = st.events
        if ch == "x":
            if m == "1":
                self.anom.add("soft_mask_on_variable_bit", uid=src, bit=b)
            if name is not None:
                st.names[b] = (name, start, width, src)
            inh = st.bits[b]
            if inh == X:
                st.bits[b] = V
                ev["refine_variable"] += 1
            elif inh == V:
                ev["rename_variable"] += 1
            else:
                # 子节点写 x 但祖先已固定：子集不能大于父集，保留祖先值并记录
                ev["child_x_over_fixed"] += 1
                self.anom.add("child_x_over_fixed", uid=src, bit=b, inherited=inh, field=name)
            return
        loc = "s" + ch if m == "1" else ch
        inh = st.bits[b]
        if inh == X:
            st.bits[b] = loc
            ev["refine_soft" if m == "1" else "refine_strong"] += 1
        elif inh == loc or (inh in STRONG and loc == "s" + inh):
            ev["redundant"] += 1
        elif inh == V:
            st.bits[b] = loc
            st.names[b] = None
            ev["variable_to_soft" if m == "1" else "variable_to_strong"] += 1
        elif inh.lstrip("s") == loc.lstrip("s"):
            st.bits[b] = loc            # 软 -> 硬升级
            ev["soft_to_strong"] += 1
        else:
            ev["conflict"] += 1
            self.anom.add("merge_conflict", uid=src, bit=b, inherited=inh, local=loc, field=name)

    # ---- 条件解析

    def parse_condition(self, cond, st, node_type):
        """把节点 condition 拆成 特性子句(CNF) + 位域约束；字段名按该节点处的字段视图解析。"""
        src = st.node_path
        out = {"source": src, "node_type": node_type, "expr": None, "ast": None, "clauses": [],
               "feature_expr": None, "feature_ast": None, "field_atoms": []}
        if cond is None:
            out["feature_expr"] = "true"
            return out
        out["expr"], out["ast"] = ast_str(cond), cond
        separable = True
        feat_asts = []
        for atom in split_conjuncts(cond):
            if isinstance(atom, dict) and atom.get("_type") == "AST.Bool":
                if atom.get("value") is not True:
                    self.anom.add("const_false_condition", uid=src, node_type=node_type)
                continue
            feats, fields = [], []
            collect_refs(atom, feats, fields)
            if feats and not fields:
                cnf = feature_cnf(atom)
                if cnf is None:
                    separable = False
                    self.anom.add("complex_feature_expression", uid=src, expr=ast_str(atom))
                else:
                    out["clauses"].extend(cnf)
                    feat_asts.append(atom)
            elif not feats:
                out["field_atoms"].append(self.describe_field_atom(atom, st, src, node_type))
            else:
                separable = False
                self.anom.add("mixed_feature_field_atom", uid=src, expr=ast_str(atom))
        if not separable:
            out["clauses"] = None
            out["feature_ast"] = cond
            out["feature_expr"] = out["expr"]
        else:
            out["feature_expr"] = clauses_to_expr(out["clauses"])
            if not feat_asts:
                out["feature_ast"] = None
            else:
                out["feature_ast"] = cond if not out["field_atoms"] else and_join(feat_asts)
        return out

    def describe_field_atom(self, atom, st, src, node_type):
        """描述一个“以字段名为左值”的合取项，并解析其位区间。"""
        feats, fields = [], []
        collect_refs(atom, feats, fields)
        d = {"kind": "expr", "expr": ast_str(atom), "ast": atom, "fields": sorted(set(fields)),
             "ranges": {}, "source": src, "node_type": node_type}
        for f in d["fields"]:
            r = st.resolve_field(f)
            if r is None:
                self.anom.add("unresolved_field_in_constraint", uid=src, field=f, expr=d["expr"])
            elif r == "AMBIGUOUS":
                self.anom.add("ambiguous_field_in_constraint", uid=src, field=f, expr=d["expr"])
                r = None
            d["ranges"][f] = r
        if isinstance(atom, dict) and atom.get("_type") == "AST.BinaryOp":
            left, right, op = atom.get("left"), atom.get("right"), atom.get("op")
            l_is_id = isinstance(left, dict) and left.get("_type") == "AST.Identifier"
            r_is_val = isinstance(right, dict) and right.get("_type") == "Values.Value"
            if op in ("==", "!=") and l_is_id and r_is_val:
                d.update(kind="cmp", field=left["value"], op=op, value=right.get("value"))
            elif (op == "IN" and l_is_id and isinstance(right, dict)
                  and right.get("_type") == "AST.Set" and right.get("values")
                  and all(isinstance(v, dict) and v.get("_type") == "Values.Value" for v in right["values"])):
                d.update(kind="in", field=left["value"], values=[v.get("value") for v in right["values"]])
        if d["kind"] != "expr":
            d["range"] = d["ranges"].get(d["field"])
            values = [d["value"]] if d["kind"] == "cmp" else d["values"]
            widths = sorted({len(u) for u in (unquote(v) for v in values) if u is not None})
            if d["range"] and widths and widths != [d["range"]["width"]]:
                self.anom.add("constraint_value_width_mismatch", uid=src, expr=d["expr"],
                              field=d["field"], field_width=d["range"]["width"], value_widths=widths)
        elif d["fields"]:
            self.anom.add("complex_field_constraint", uid=src, expr=d["expr"])
        return d

    # ---- 节点访问

    def run(self):
        root = self.isa
        st = State()
        self.node_types[T_SET] += 1
        st = self.apply_node(root, st, root["name"])
        for ch in root.get("children") or []:
            self.child_types[(T_SET, ch.get("_type"))] += 1
            self.visit(ch, st)
        return self.records

    def apply_node(self, node, parent_state, name):
        """进入一个带 encoding 的节点：副本状态 -> 合并编码 -> 解析自身 condition。"""
        st = parent_state.copy()
        st.level += 1
        st.node_path = parent_state.node_path + "/" + name if parent_state.node_path else name
        self.merge_encodings(node, st)
        st.conds.append(self.parse_condition(node.get("condition"), st, node.get("_type")))
        return st

    def visit(self, node, st):
        t = node.get("_type")
        if t == T_GROUP:
            st2 = self.apply_node(node, st, node["name"])
            st2.group_path = st.group_path + [node["name"]]
            self.node_types[T_GROUP] += 1
            for ch in node.get("children") or []:
                self.child_types[(T_GROUP, ch.get("_type"))] += 1
                self.visit(ch, st2)
        elif t == T_INST:
            st2 = self.apply_node(node, st, node["name"])
            self.node_types[T_INST] += 1
            rec = self.make_record(node, st2, is_alias=False, parent=None)
            self.records.append(rec)
            for ch in node.get("children") or []:
                self.child_types[(T_INST, ch.get("_type"))] += 1
                if ch.get("_type") != T_ALIAS:
                    self.anom.add("unexpected_child_of_instruction", uid=st2.node_path,
                                  child_type=ch.get("_type"))
                    continue
                # 别名没有 encoding：继承父指令的全部合并结果，只追加自己的 condition
                st3 = st2.copy()
                st3.level += 1
                st3.node_path = st2.node_path + "/" + ch["name"]
                st3.conds.append(self.parse_condition(ch.get("condition"), st3, T_ALIAS))
                self.node_types[T_ALIAS] += 1
                self.records.append(self.make_record(ch, st3, is_alias=True, parent=rec))
        else:
            self.anom.add("unexpected_node_type", uid=st.node_path, node_type=t)

    # ---- 生成记录

    def make_record(self, node, st, is_alias, parent):
        uid = st.node_path
        bits = st.bits
        mask = fixed = smask = sval = unspec = bmask = 0
        bitstring, soft_bits = [], []
        for b in range(WIDTH):
            s = bits[b]
            if s == "0":
                mask |= 1 << b
            elif s == "1":
                mask |= 1 << b
                fixed |= 1 << b
            elif s == "s0":
                smask |= 1 << b
                soft_bits.append({"bit": b, "value": 0})
            elif s == "s1":
                smask |= 1 << b
                sval |= 1 << b
                soft_bits.append({"bit": b, "value": 1})
            elif s == V:
                bmask |= 1 << b
            else:
                unspec |= 1 << b
        for b in reversed(range(WIDTH)):
            s = bits[b]
            bitstring.append("0" if s == "0" else "1" if s == "1" else "x" if s == V
                             else "s" if s in SOFT else "?")

        # 变量位 -> bitfields：按 (字段名, 声明区间, 来源) 切成连续位段
        bitfields = []
        b = 0
        while b < WIDTH:
            if bits[b] != V or st.names[b] is None:
                if bits[b] == V:
                    self.anom.add("variable_bit_without_name", uid=uid, bit=b)
                b += 1
                continue
            key = st.names[b]
            e = b
            while e + 1 < WIDTH and bits[e + 1] == V and st.names[e + 1] == key:
                e += 1
            bitfields.append({"name": key[0], "start": b, "width": e - b + 1, "hibit": e,
                              "declared_range": {"start": key[1], "width": key[2]},
                              "source": key[3], "constraints": []})
            b = e + 1
        dup_names = {n: k for n, k in Counter(bf["name"] for bf in bitfields).items() if k > 1}
        if dup_names:
            self.anom.add("duplicate_bitfield_name", uid=uid, names=dup_names,
                          ranges=[(bf["name"], bf["start"], bf["width"]) for bf in bitfields
                                  if bf["name"] in dup_names])

        # 沿路径汇总 特性子句 与 位域约束（各按内容去重）
        clauses, constraints = [], []
        seen_clauses, seen_cons, seen_asts = set(), set(), set()
        feature_asts, feature_exprs, complex_nodes = [], [], []
        for c in st.conds:
            if c["clauses"] is None:
                complex_nodes.append(c["source"])
            else:
                for cl in c["clauses"]:
                    key = tuple(sorted(set(cl)))
                    if key not in seen_clauses:
                        seen_clauses.add(key)
                        clauses.append(list(key))
            if c["feature_ast"] is not None and c["feature_expr"] not in seen_asts:
                seen_asts.add(c["feature_expr"])
                feature_asts.append({"source": c["source"], "expr": c["feature_expr"],
                                     "ast": c["feature_ast"]})
            if c["feature_expr"] != "true":
                feature_exprs.append(c["feature_expr"])
            for fa in c["field_atoms"]:
                key = (fa["expr"], tuple(sorted((k, v["start"], v["width"])
                                                for k, v in fa["ranges"].items() if v)))
                if key not in seen_cons:
                    seen_cons.add(key)
                    constraints.append(fa)
        clauses = absorb_clauses(clauses)
        if complex_nodes:
            logic = "expr"
            feature_expr = " && ".join(dict.fromkeys(feature_exprs)) or "true"
            feats = set()
            for c in st.conds:
                part_f, _ = [], []
                collect_refs(c["ast"], part_f, _)
                feats.update(part_f)
        else:
            feature_expr = clauses_to_expr(clauses)
            feats = {f for cl in clauses for f in cl}
            if not clauses:
                logic = "none"
            elif all(len(cl) == 1 for cl in clauses):
                logic = "all_of"
            elif len(clauses) == 1:
                logic = "any_of"
            else:
                logic = "mixed"

        # 约束挂到与之位区间有重叠的 bitfield 上；status 稍后由 evaluate_constraints 求值
        for idx, c in enumerate(constraints):
            c["id"] = idx
            c["status"] = "pending"
            targets = []
            if c.get("range"):
                lo = c["range"]["start"]
                hi = lo + c["range"]["width"] - 1
                for bf in bitfields:
                    if bf["start"] <= hi and bf["hibit"] >= lo:
                        bf["constraints"].append(idx)
                        targets.append(bf["name"])
            c["attached_bitfields"] = targets

        # 操作层
        oid = node.get("operation_id")
        op = self.operations.get(oid)
        if op is None:
            self.anom.add("operation_id_missing", uid=uid, operation_id=oid)
        base_oid = oid
        if op and op.get("_type") == "Instruction.OperationAlias":
            base_oid = op.get("operation_id")

        # 汇编层
        symbols = (node.get("assembly") or {}).get("symbols") or []
        asm_symbols = []
        for s in symbols:
            if isinstance(s, dict) and s.get("_type") == T_LITERAL:
                asm_symbols.append({"lit": s.get("value")})
            elif isinstance(s, dict):
                asm_symbols.append({"rule": s.get("rule_id")})
        asm_template = None
        if symbols:
            asm_template = self.renderer.normalize(self.renderer.render_symbols(symbols))
        # 助记符 = 渲染后模板开头的连续字母数字（"FCVTN2 <Vd>..." -> "FCVTN2"，"B.<cond>..." -> "B"）
        head = re.match(r"[A-Za-z0-9]+", asm_template) if asm_template else None
        mnemonic = head.group(0) if head else None
        if (mnemonic and mnemonic.endswith("2") and str(node.get("name")).split("_", 1)[0] != mnemonic
                and any(bf["name"] == "Q" and bf["start"] == 30 and bf["width"] == 1 for bf in bitfields)):
            # 节点名是 XTN/ADDHN… 而助记符是 XTN2/ADDHN2…，且 Q 位可变：
            # 数据把基础形式（Q=0）与 "…2" 形式（Q=1）合并成一个模板，但汇编展示只给出 "…2"。
            # LD2/ST2 这类节点名本身就以数字结尾的指令不在此列。
            self.anom.add("mnemonic_2_with_variable_Q", uid=uid, mnemonic=mnemonic)
        encoded_in = (node.get("_meta") or {}).get("encoded_in") or {}
        asm_operands = [{"placeholder": k, "fields": [a.get("value") for a in v if isinstance(a, dict)]}
                        for k, v in encoded_in.items()]

        preferred = node.get("preferred")
        own = st.conds[-1]
        return {
            "uid": uid,
            "isa": self.isa_name,
            "node_type": node.get("_type"),
            "is_alias": is_alias,
            "name": node.get("name"),
            "mnemonic": mnemonic,
            "group_path": list(st.group_path),
            "top_group": st.group_path[0] if st.group_path else None,
            "depth": st.level - 1,
            "parent_uid": parent["uid"] if parent else None,
            "alias_of": parent["name"] if parent else None,
            "required_features": sorted(feats),
            "feature_logic": logic,
            "feature_clauses": None if logic == "expr" else clauses,
            "feature_expr": feature_expr,
            "feature_ast": feature_asts,
            "own_condition": {"expr": own["expr"], "ast": own["ast"]},
            "condition_chain": [{"source": c["source"], "node_type": c["node_type"], "expr": c["expr"]}
                                for c in st.conds],
            "field_constraints": constraints,
            "encoding": {
                "mask": hex32(mask),
                "fixed": hex32(fixed),
                "soft_mask": hex32(smask),
                "soft_value": hex32(sval),
                "unspecified_mask": hex32(unspec),
                "bitstring": "".join(bitstring),
                "soft_bits": soft_bits,
            },
            "bitfields": bitfields,
            "asm_template": asm_template,
            "asm_symbols": asm_symbols,
            "asm_operands": asm_operands,
            "operation_id": oid,
            "operation_type": str(op.get("_type", "")).rsplit(".", 1)[-1] if op else None,
            "base_operation_id": base_oid,
            "preferred": {"expr": ast_str(preferred), "ast": preferred} if preferred is not None else None,
            "merge_events": dict(st.events),
        }


# ---------------------------------------------------------------- 约束求值

def pattern_match(field_bits, pattern):
    """ASL 的 bits 比较：较短者左侧补 0 对齐；pattern 里的 x 匹配任意位。"""
    n = max(len(field_bits), len(pattern))
    return all(p == "x" or p == f for f, p in zip(field_bits.zfill(n), pattern.zfill(n)))


class UnsupportedExpr(Exception):
    """约束表达式用到了求值器不支持的构造。"""


def eval_field_expr(e, word, ranges):
    """在具体 32 位编码上求值一个位域约束 AST。

    位串用 '0'/'1' 字符串表示；支持 Bool、字段名、Values.Value、==、!=、IN、&&、||、!、::、UInt()，
    以及整数比较与加减。其余构造抛 UnsupportedExpr，由调用方把约束标成 unknown。
    """
    t = e.get("_type") if isinstance(e, dict) else None
    if t == "AST.Bool":
        return bool(e.get("value"))
    if t == "AST.Identifier":
        rng = ranges.get(e.get("value"))
        if not rng:
            raise UnsupportedExpr("字段 %s 无法解析" % e.get("value"))
        return format((word >> rng["start"]) & ((1 << rng["width"]) - 1), "0%db" % rng["width"])
    if t == "Values.Value":
        bits = unquote(e.get("value"))
        if bits is None:
            raise UnsupportedExpr("非法位串 %r" % (e.get("value"),))
        return bits
    if t == "AST.Set":
        vals = [eval_field_expr(v, word, ranges) for v in e.get("values") or []]
        if not all(isinstance(v, str) for v in vals):
            raise UnsupportedExpr("IN 集合里有非位串元素")
        return vals
    if t == "AST.UnaryOp" and e.get("op") == "!":
        return not _as_bool(eval_field_expr(e.get("expr"), word, ranges))
    if t == "AST.Function" and e.get("name") == "UInt" and len(e.get("arguments") or []) == 1:
        v = eval_field_expr(e["arguments"][0], word, ranges)
        if not isinstance(v, str) or "x" in v:
            raise UnsupportedExpr("UInt 的参数不是具体位串")
        return int(v, 2)
    if t == "AST.BinaryOp":
        op = e.get("op")
        if op in ("&&", "||"):
            left = _as_bool(eval_field_expr(e.get("left"), word, ranges))
            return (left and _as_bool(eval_field_expr(e.get("right"), word, ranges))) if op == "&&" \
                else (left or _as_bool(eval_field_expr(e.get("right"), word, ranges)))
        left = eval_field_expr(e.get("left"), word, ranges)
        right = eval_field_expr(e.get("right"), word, ranges)
        if op == "::" and isinstance(left, str) and isinstance(right, str):
            return left + right
        if op == "IN" and isinstance(left, str) and isinstance(right, list):
            return any(pattern_match(left, p) for p in right)
        if op in ("==", "!=") and isinstance(left, str) and isinstance(right, str):
            return pattern_match(left, right) if op == "==" else not pattern_match(left, right)
        if op in ("==", "!=", "<", ">", "<=", ">=", "+", "-") \
                and isinstance(left, int) and isinstance(right, int) \
                and not isinstance(left, bool) and not isinstance(right, bool):
            return {"==": left == right, "!=": left != right, "<": left < right,
                    ">": left > right, "<=": left <= right, ">=": left >= right,
                    "+": left + right, "-": left - right}[op]
    raise UnsupportedExpr("不支持的构造 %s %s" % (t, e.get("op") or e.get("name")))


def _as_bool(v):
    if isinstance(v, bool):
        return v
    raise UnsupportedExpr("需要布尔值，得到 %r" % (v,))


def constraint_ranges(c):
    return {k: v for k, v in c["ranges"].items() if v}


def evaluable(c, word):
    """约束能否被求值器处理（用试探编码跑一次，不抛异常即可）。"""
    try:
        eval_field_expr(c["ast"], word, constraint_ranges(c))
        return True
    except UnsupportedExpr:
        return False


def evaluate_constraints(rec, anom):
    """枚举约束涉及的全部自由位，判断每条约束是 恒真/有约束力/恒假，以及整体是否可满足。"""
    cons = rec["field_constraints"]
    summary = {"evaluated": 0, "satisfying": 0}
    for c in cons:
        c["status"] = "unknown"
    if not cons:
        return dict(summary, status="no_constraints")
    enc = rec["encoding"]
    mask, fixed = int(enc["mask"], 16), int(enc["fixed"], 16)
    base = fixed | (int(enc["soft_value"], 16) & int(enc["soft_mask"], 16))
    simple = [c for c in cons if evaluable(c, base)]
    if not simple:
        return dict(summary, status="unknown")
    union = 0
    for c in simple:
        for r in constraint_ranges(c).values():
            union |= ((1 << r["width"]) - 1) << r["start"]
    positions = [b for b in range(WIDTH) if (union & ~mask) >> b & 1]
    if len(positions) > 18:
        return dict(summary, status="unknown")
    total = 1 << len(positions)
    passing = [0] * len(simple)
    satisfying = 0
    for assign in range(total):
        word = base
        for i, b in enumerate(positions):
            if assign >> i & 1:
                word |= 1 << b
        ok = True
        for k, c in enumerate(simple):
            if eval_field_expr(c["ast"], word, constraint_ranges(c)):
                passing[k] += 1
            else:
                ok = False
        if ok:
            satisfying += 1
    for c, p in zip(simple, passing):
        c["status"] = "always_true" if p == total else "restrictive" if p else "always_false"
        if c["status"] == "always_false":
            anom.add("constraint_always_false", uid=rec["uid"], expr=c["expr"])
    status = "satisfiable" if satisfying else "unsatisfiable"
    if satisfying == 0:
        anom.add("unsatisfiable_constraints", uid=rec["uid"], exprs=[c["expr"] for c in cons])
    if len(simple) != len(cons):
        status += "+unknown"
    return dict(summary, status=status, evaluated=total, satisfying=satisfying)


# ---------------------------------------------------------------- 自检

def check_record(rec, anom):
    """单条记录的内部一致性；返回覆盖位数字典。"""
    enc = rec["encoding"]
    for k in ENC_KEYS:
        if not HEX32_RE.match(str(enc.get(k))):
            anom.add("hex_field_malformed", uid=rec["uid"], field=k, value=enc.get(k))
            enc[k] = "0x00000000"
    mask, fixed = int(enc["mask"], 16), int(enc["fixed"], 16)
    smask, sval = int(enc["soft_mask"], 16), int(enc["soft_value"], 16)
    bf_mask = 0
    for f in rec["bitfields"]:
        s, w = f["start"], f["width"]
        if not (isinstance(s, int) and isinstance(w, int) and 0 <= s and s + w <= WIDTH and w >= 1):
            anom.add("bitfield_out_of_range", uid=rec["uid"], bitfield=f["name"])
            continue
        if f.get("hibit") != s + w - 1:
            anom.add("bitfield_hbit_mismatch", uid=rec["uid"], bitfield=f["name"])
        m = ((1 << w) - 1) << s
        if bf_mask & m:
            anom.add("bitfields_overlap", uid=rec["uid"], bitfield=f["name"])
        bf_mask |= m
    if bf_mask & mask:
        anom.add("bitfield_overlaps_mask", uid=rec["uid"])
    if bf_mask & smask:
        anom.add("bitfield_overlaps_soft_mask", uid=rec["uid"])
    if mask & smask:
        anom.add("mask_overlaps_soft_mask", uid=rec["uid"])
    if fixed & ~mask:
        anom.add("fixed_outside_mask", uid=rec["uid"])
    if sval & ~smask:
        anom.add("soft_value_outside_soft_mask", uid=rec["uid"])
    covered = mask | smask | bf_mask
    if int(enc["unspecified_mask"], 16) != (FULL & ~covered):
        anom.add("unspecified_mask_mismatch", uid=rec["uid"])
    bs = enc["bitstring"]
    if len(bs) != WIDTH:
        anom.add("bitstring_length", uid=rec["uid"])
    else:
        for b in range(WIDTH):
            s = bits_state(mask, fixed, smask, bf_mask, b)
            if bs[WIDTH - 1 - b] != s:
                anom.add("bitstring_mismatch", uid=rec["uid"], bit=b)
                break
    missing = [b for b in range(WIDTH) if not covered >> b & 1]
    if missing:
        anom.add("coverage_incomplete", uid=rec["uid"], missing_bits=missing)
    return {"mask": mask, "fixed": fixed, "smask": smask, "covered": covered, "missing": missing}


def bits_state(mask, fixed, smask, bf_mask, b):
    if mask >> b & 1:
        return "1" if fixed >> b & 1 else "0"
    if smask >> b & 1:
        return "s"
    return "x" if bf_mask >> b & 1 else "?"


def check_global(records, feature_names, anom):
    """跨记录检查：uid 唯一、别名编码等于父指令、FEAT 名存在于 Features.json。"""
    dup = [u for u, c in Counter(r["uid"] for r in records).items() if c > 1]
    for u in dup:
        anom.add("duplicate_uid", uid=u)
    by_uid = {}
    for r in records:
        if r["parent_uid"] is not None:
            p = by_uid.get(r["parent_uid"])
            if p is None or p["is_alias"]:
                anom.add("alias_parent_missing", uid=r["uid"], parent_uid=r["parent_uid"])
            else:
                for k in ENC_KEYS:
                    if p["encoding"][k] != r["encoding"][k]:
                        anom.add("alias_encoding_differs_from_parent", uid=r["uid"], field=k)
        by_uid[r["uid"]] = r
        if feature_names is not None:
            for f in r["required_features"]:
                if f not in feature_names:
                    anom.add("feature_not_in_features_json", uid=r["uid"], feature=f)


def pair_intersection(ri, rj):
    """两条模板的公共编码空间：被位域约束完全分开 / 仍相交 / 无法判断。"""
    cons = ri["field_constraints"] + rj["field_constraints"]
    if any(c["status"] == "unknown" for c in cons):
        return "unknown", None
    ei, ej = ri["encoding"], rj["encoding"]
    free = FULL & ~(int(ei["mask"], 16) | int(ej["mask"], 16))
    positions = [b for b in range(WIDTH) if free >> b & 1]
    if len(positions) > 18:
        return "unknown", None
    base_word = int(ei["fixed"], 16) | int(ej["fixed"], 16)
    common = 0
    for assign in range(1 << len(positions)):
        word = base_word
        for k, b in enumerate(positions):
            if assign >> k & 1:
                word |= 1 << b
        if all(eval_field_expr(c["ast"], word, constraint_ranges(c)) for c in cons):
            common += 1
    return ("remain", common) if common else ("separated", 0)


def analyze_overlaps(records, anom):
    """真实指令模板两两比较：编码空间是否相交，以及位域约束能否把相交部分完全分开。

    这是信息性统计：相交不等于译码冲突，还要看两条模板的特性条件能否同时成立。
    """
    base = [r for r in records if not r["is_alias"]]
    masks = [int(r["encoding"]["mask"], 16) for r in base]
    fixeds = [int(r["encoding"]["fixed"], 16) for r in base]
    result = {"pairs": 0, "same_shape": 0, "verdict": Counter(), "by_group_pair": Counter(),
              "remain_kind": Counter(), "remain_members": Counter(),
              "remain_by_group_pair": Counter(), "samples": defaultdict(list)}
    for i in range(len(base)):
        mi, fi, ri = masks[i], fixeds[i], base[i]
        for j in range(i + 1, len(base)):
            if (fi ^ fixeds[j]) & mi & masks[j]:
                continue
            rj = base[j]
            result["pairs"] += 1
            result["same_shape"] += mi == masks[j] and fi == fixeds[j]
            key = " / ".join(sorted((str(ri["top_group"]), str(rj["top_group"]))))
            result["by_group_pair"][key] += 1
            verdict, common = pair_intersection(ri, rj)
            result["verdict"][verdict] += 1
            if verdict == "remain":
                fa, fb = set(ri["required_features"]), set(rj["required_features"])
                if not fa and not fb:
                    kind = "both_no_feature"
                elif not fa or not fb:
                    kind = "one_no_feature"
                elif fa & fb:
                    kind = "names_shared"
                else:
                    kind = "names_disjoint"
                result["remain_kind"][kind] += 1
                result["remain_members"][ri["name"]] += 1
                result["remain_members"][rj["name"]] += 1
                result["remain_by_group_pair"][key] += 1
                bucket = "remain_" + kind
            else:
                bucket = verdict
            if len(result["samples"][bucket]) < 12:
                result["samples"][bucket].append(
                    {"a": ri["uid"], "b": rj["uid"], "common": common,
                     "feats_a": ri["feature_expr"], "feats_b": rj["feature_expr"],
                     "cons_a": [c["expr"] for c in ri["field_constraints"]],
                     "cons_b": [c["expr"] for c in rj["field_constraints"]]})
    return result


def check_feature_equivalence(rec, anom):
    """穷举特性的实现组合，验证 feature_clauses 与保留的原始特性 AST 语义等价。"""
    if rec["feature_logic"] == "expr":
        return
    feats = rec["required_features"]
    if len(feats) > 14:
        anom.add("feature_equivalence_skipped", uid=rec["uid"], n_features=len(feats))
        return
    try:
        for bits in range(1 << len(feats)):
            impl = {f for k, f in enumerate(feats) if bits >> k & 1}
            raw = all(eval_feature_ast(a["ast"], impl) for a in rec["feature_ast"])
            cnf = all(any(f in impl for f in cl) for cl in rec["feature_clauses"])
            if raw != cnf:
                anom.add("feature_cnf_mismatch", uid=rec["uid"], implemented=sorted(impl),
                         raw=raw, cnf=cnf)
                return
    except ValueError as exc:
        anom.add("feature_ast_eval_error", uid=rec["uid"], error=str(exc))


# ---------------------------------------------------------------- 报告

def short_uid(uid):
    """去掉 ISA 前缀，让报告里的样例短一些。"""
    return "/".join(uid.split("/")[1:]) if "/" in uid else uid


def layout_string(rec):
    """把记录渲染成 Arm ARM 风格的编码图（31→0），便于人工核对。

    连续的强固定位合并成一串 0/1，软固定位显示为 (0)/(1)，变量位显示字段名，未定义位显示 ?。
    """
    enc = rec["encoding"]
    mask, fixed = int(enc["mask"], 16), int(enc["fixed"], 16)
    smask, sval = int(enc["soft_mask"], 16), int(enc["soft_value"], 16)
    field_name, field_key = {}, {}
    for f in rec["bitfields"]:
        for b in range(f["start"], f["hibit"] + 1):
            field_name[b] = f["name"]
            field_key[b] = (f["name"], f["start"])
    tokens = []
    for b in range(WIDTH - 1, -1, -1):
        if mask >> b & 1:
            kind, key, text = "fixed", None, "1" if fixed >> b & 1 else "0"
        elif smask >> b & 1:
            kind, key, text = "soft", None, "1" if sval >> b & 1 else "0"
        elif b in field_name:
            kind, key, text = "field", field_key[b], field_name[b]
        else:
            kind, key, text = "unspec", None, "?"
        if tokens and tokens[-1][0] == kind and tokens[-1][1] == key:
            if kind != "field":
                tokens[-1][2] += text
        else:
            tokens.append([kind, key, text])
    return " ".join("(%s)" % text if kind == "soft" else text for kind, _, text in tokens)


def pick_samples(records):
    by_uid = {r["uid"]: r for r in records}
    out = []
    for label, rule, title, arm_layout, exp_mask, exp_fixed in SAMPLE_SPECS:
        rec = None
        if rule[0] == "uid":
            rec = by_uid.get(rule[1])
        else:
            rec = next((r for r in records if not r["is_alias"] and r["top_group"] == rule[1]
                        and r["name"] == rule[2]), None)
        if rec is not None:
            out.append((label, rec, title, arm_layout, exp_mask, exp_fixed))
    return out


def compute_stats(records, cons_status):
    base = [r for r in records if not r["is_alias"]]
    alias = [r for r in records if r["is_alias"]]
    top = Counter(r["top_group"] for r in records)
    stats = {"total": len(records), "base": len(base), "alias": len(alias), "top": top}

    def covered(r):
        e = r["encoding"]
        m = int(e["mask"], 16) | int(e["soft_mask"], 16)
        for f in r["bitfields"]:
            m |= ((1 << f["width"]) - 1) << f["start"]
        return m

    stats["full_coverage"] = sum(1 for r in records if covered(r) == FULL)
    stats["distinct_shapes"] = len({(r["encoding"]["mask"], r["encoding"]["fixed"]) for r in base})
    stats["with_soft"] = sum(1 for r in records if int(r["encoding"]["soft_mask"], 16))
    stats["soft_bits_total"] = sum(len(r["encoding"]["soft_bits"]) for r in base)
    stats["with_feat"] = sum(1 for r in records if r["required_features"])
    stats["with_cons"] = sum(1 for r in records if r["field_constraints"])
    stats["with_restrictive"] = sum(1 for r in records if any(c["status"] == "restrictive"
                                                           for c in r["field_constraints"]))
    stats["bitfields"] = sum(len(r["bitfields"]) for r in base)
    stats["unspecified_records"] = sum(1 for r in records if int(r["encoding"]["unspecified_mask"], 16))
    stats["feat"] = Counter(f for r in records for f in r["required_features"])
    stats["feat_base"] = Counter(f for r in base for f in r["required_features"])
    stats["logic"] = Counter(r["feature_logic"] for r in records)
    stats["cons_status"] = Counter(c["status"] for r in records for c in r["field_constraints"])
    stats["cons_summary"] = Counter(cons_status[r["uid"]]["status"] for r in records)
    stats["events"] = Counter()
    for r in base:
        stats["events"].update(r["merge_events"])
    stats["second"] = defaultdict(Counter)
    for r in base:
        if len(r["group_path"]) >= 2:
            stats["second"][r["group_path"][0]][r["group_path"][1]] += 1
    stats["signatures"] = defaultdict(Counter)
    for r in base:
        stats["signatures"][r["top_group"]]["|".join(r["required_features"]) or "(无特性依赖)"] += 1
    stats["bfield_dist"] = Counter(len(r["bitfields"]) for r in base)
    return stats


def write_report(path, ctx):
    s, anom, cov = ctx["stats"], ctx["anom"], ctx["cov"]
    records = ctx["records"]
    L = []
    A = L.append
    A("# A64 指令模板库自检与验收报告")
    A("")
    A("- 生成时间：%s" % ctx["generated"])
    A("- 数据源：`%s`" % ctx["instructions"])
    A("  sha256 `%s`" % ctx["sha256"])
    A("- 数据版本：AARCHMRS_OPENSOURCE_A_profile_FAT-2026-09；仅提取 `%s` 指令集" % ctx["isa"])
    A("- 提取脚本：`scripts/extract_a64_templates.py`；探查依据：`output/schema_notes.md`")
    A("- 输出文件：`output/a64_templates_raw.jsonl`（%d 行）" % len(records))
    A("")
    A("## 1. 总览")
    A("")
    A(md_table(["项目", "数值"], [
        ["A64 总编码条数", s["total"]],
        ["真实指令 `is_alias=false`", s["base"]],
        ["别名 `is_alias=true`", s["alias"]],
        ["遍历的节点数（InstructionSet / InstructionGroup / Instruction / InstructionAlias）",
         " / ".join(str(ctx["node_types"].get(t, 0)) for t in (T_SET, T_GROUP, T_INST, T_ALIAS))],
        ["不同的 (mask, fixed) 形态数（仅真实指令）", s["distinct_shapes"]],
        ["含软固定位的记录数（真实指令 + 别名） / 软固定位总数（真实指令）",
         "%d / %d" % (s["with_soft"], s["soft_bits_total"])],
        ["含 `FEAT_*` 依赖的记录数", s["with_feat"]],
        ["含位域约束的记录数 / 其中有实际约束力的", "%d / %d" % (s["with_cons"], s["with_restrictive"])],
        ["真实指令的 bitfield 总数", s["bitfields"]],
    ]))
    A("")
    A("## 2. 32 位比特完整性检查")
    A("")
    A("### 2.1 单条记录内部一致性")
    A("")
    checks = [
        ("`mask`、`fixed`、`soft_mask`、`soft_value`、`unspecified_mask` 均为 8 位十六进制",
         ("hex_field_malformed",)),
        ("`mask & soft_mask == 0`（强固定与软固定不重叠）", ("mask_overlaps_soft_mask",)),
        ("`fixed & ~mask == 0`（fixed 只落在 mask 上）", ("fixed_outside_mask",)),
        ("`soft_value & ~soft_mask == 0`（soft_value 只落在 soft_mask 上）", ("soft_value_outside_soft_mask",)),
        ("各 `bitfields` 互不重叠", ("bitfields_overlap",)),
        ("`bitfields` 与 `mask` 不重叠（强固定位与位域无覆盖冲突）", ("bitfield_overlaps_mask",)),
        ("`bitfields` 与 `soft_mask` 不重叠", ("bitfield_overlaps_soft_mask",)),
        ("`bitfields` 的 start/width/hibit 自洽且在 0..31 内",
         ("bitfield_out_of_range", "bitfield_hbit_mismatch")),
        ("`unspecified_mask` 等于未被覆盖的位", ("unspecified_mask_mismatch",)),
        ("`bitstring` 与掩码一致", ("bitstring_length", "bitstring_mismatch")),
        ("`uid` 全局唯一", ("duplicate_uid",)),
        ("每条别名都有真实指令作父节点，且编码字段与父节点完全相同",
         ("alias_parent_missing", "alias_encoding_differs_from_parent")),
        ("`required_features` 都存在于 `Features.json`", ("feature_not_in_features_json",)),
        ("`feature_clauses` 与保留的原始特性 AST 语义等价（穷举特性实现组合）",
         ("feature_cnf_mismatch", "feature_ast_eval_error")),
        ("`operation_id` 都能在 `operations` 中找到", ("operation_id_missing",)),
        ("回读 JSONL：行数一致、必需键齐全、`is_alias` 为布尔值", ("readback_",)),
    ]
    rows = []
    for label, kinds in checks:
        n = sum(anom.count(k) for k in kinds)
        rows.append([label, "通过（0 个异常）" if n == 0 else "异常 %d 个" % n])
    A(md_table(["检查项", "结果"], rows))
    A("")
    A("### 2.2 父子节点合并（合法细化已正确处理，非法冲突报警）")
    A("")
    ev = s["events"]
    A(md_table(["合并事件（按真实指令统计）", "次数", "说明"], [
        ["冗余重述", ev.get("redundant", 0), "子节点与祖先位值相同"],
        ["细化：未定 → 强固定 / 软固定", "%d / %d" % (ev.get("refine_strong", 0), ev.get("refine_soft", 0)),
         "合法细化；本数据中为 0，因为根节点和各分组层先把大块位声明成变量字段（op0、op1 …），"
         "每个位都是先成为变量位，再在更深层被固定或改名"],
        ["细化：未定 → 变量位", ev.get("refine_variable", 0), "合法细化"],
        ["变量位被更深层字段重新命名", ev.get("rename_variable", 0), "合法，取最深层的字段名"],
        ["变量位被更深层固定为强固定 / 软固定",
         "%d / %d" % (ev.get("variable_to_strong", 0), ev.get("variable_to_soft", 0)), "合法细化"],
        ["软固定升级为强固定", ev.get("soft_to_strong", 0), "合法细化"],
        ["**冲突：父子固定值不一致**", ev.get("conflict", 0), "**非法，已报警**"],
        ["**子节点写 x 但祖先已固定**", ev.get("child_x_over_fixed", 0), "**异常，已报警**"],
    ]))
    A("")
    A("### 2.3 覆盖完整率（`mask | soft_mask | all_bitfields_mask`）")
    A("")
    A("- 覆盖完整（32/32 位）的记录：**%d / %d**，完整率 **%.2f%%**"
      % (s["full_coverage"], s["total"], 100.0 * s["full_coverage"] / s["total"]))
    A("- 存在未定义位（`unspecified_mask != 0`）的记录：%d" % s["unspecified_records"])
    incomplete = anom.items.get("coverage_incomplete", [])
    if incomplete:
        A("- 未完整覆盖样例（最多 20 条）：")
        for it in incomplete[:20]:
            A("  - `%s` 缺位 %s" % (it["uid"], it["missing_bits"]))
    else:
        A("- 未完整覆盖的异常样例：**无**。每条编码沿路径合并后 32 位全部被显式定义。")
    A("")
    A("### 2.4 位域约束（来自 `condition`）")
    A("")
    cs = s["cons_status"]
    A(md_table(["约束状态", "条数", "含义"], [
        ["always_true", cs.get("always_true", 0), "在当前模板的所有编码上恒成立（已被固定位满足，无约束力）"],
        ["restrictive", cs.get("restrictive", 0), "真正排除了一部分编码，实例化时必须遵守"],
        ["always_false", cs.get("always_false", 0), "与固定位矛盾，模板不可满足（已报警）"],
        ["unknown", cs.get("unknown", 0), "求值器不支持的构造，保留原始 AST 供后续处理（本数据中为 0）"],
    ]))
    A("")
    sm = s["cons_summary"]
    A("- 按记录：无约束 %d，约束可满足 %d，不可满足 %d，无法完全求值 %d"
      % (sm.get("no_constraints", 0), sum(v for k, v in sm.items() if k.startswith("satisfiable")),
         sum(v for k, v in sm.items() if k.startswith("unsatisfiable")),
         sum(v for k, v in sm.items() if k.startswith("unknown"))))
    A("")
    A("### 2.5 模板间重叠（信息性，不计入异常）")
    A("")
    ov = ctx["overlap"]
    if ov is None:
        A("（未执行）")
    else:
        v = ov["verdict"]
        A("- %d 条真实指令模板两两比较，编码空间相交的组合：%d（其中 `mask`、`fixed` 完全相同的 %d 组）"
          % (s["base"], ov["pairs"], ov["same_shape"]))
        A("- 判定结果：被位域约束**完全分开** %d 组；约束后**仍相交** %d 组；无法判断 %d 组"
          % (v.get("separated", 0), v.get("remain", 0), v.get("unknown", 0)))
        A("- “被约束分开”指一条模板用 `!=`、`IN` 等约束排除掉的取值，恰好是另一条模板所占的子空间（见下方样例）。"
          "这正说明实例化时必须遵守 `field_constraints`，否则会生成落入其他指令的编码。")
        rk = ov["remain_kind"]
        A("- “仍相交”的 %d 组按特性条件分：%d 组双方都没有特性条件（无条件重叠）；%d 组只有一方带特性条件；"
          "%d 组双方都有特性条件且名字不相交；%d 组特性名有交集。"
          "它们是否构成真实的译码冲突，取决于两条模板的特性条件能否同时成立，本阶段只列出、不下结论。"
          % (v.get("remain", 0), rk.get("both_no_feature", 0), rk.get("one_no_feature", 0),
             rk.get("names_disjoint", 0), rk.get("names_shared", 0)))
        A("- 参与仍相交组合最多的模板（名称：出现次数）：%s"
          % "，".join("%s：%d" % kv for kv in ov["remain_members"].most_common(8)))
        A("- 相交组合按顶层分组：" + "，".join("%s=%d" % kv for kv in ov["by_group_pair"].most_common()))
        A("- 仍相交组合按顶层分组："
          + ("，".join("%s=%d" % kv for kv in ov["remain_by_group_pair"].most_common()) or "无"))
        for bucket, title in (("remain_both_no_feature", "仍相交：双方都没有特性条件"),
                              ("remain_one_no_feature", "仍相交：只有一方带特性条件"),
                              ("remain_names_disjoint", "仍相交：双方都有特性条件、名字不相交"),
                              ("remain_names_shared", "仍相交：特性名有交集"),
                              ("separated", "被位域约束分开"),
                              ("unknown", "无法判断")):
            if ov["samples"][bucket]:
                A("- %s（最多 8 组）：" % title)
                for it in ov["samples"][bucket][:8]:
                    A("  - `%s` ⟷ `%s`" % (short_uid(it["a"]), short_uid(it["b"])))
                    A("    - 特性：`%s` / `%s`；约束：%s / %s；公共编码：%s"
                      % (it["feats_a"], it["feats_b"], it["cons_a"] or "无", it["cons_b"] or "无",
                         it["common"] if it["common"] is not None else "未统计"))
    A("")
    A("### 2.6 全部异常与边界情况")
    A("")
    A("所有未静默处理的边界情况都记录在 `output/selfcheck_anomalies.json`。")
    names = {
        "merge_conflict": "父子固定值冲突", "child_x_over_fixed": "子节点 x 覆盖祖先固定位",
        "intra_node_overlap": "同一节点内条目重叠", "bitstring_length_mismatch": "位串长度与 range.width 不一致",
        "constraint_value_width_mismatch": "约束值位宽与字段位宽不一致（按 ASL 零扩展语义求值）",
        "complex_field_constraint": "无法结构化的复杂位域约束（保留原始 AST）",
        "complex_feature_expression": "无法转成特性子句的表达式（如含取反）",
        "mixed_feature_field_atom": "同一合取项混有特性与位域取值，整条按原始 AST 求值",
        "unresolved_field_in_constraint": "约束引用的字段名无法解析",
        "ambiguous_field_in_constraint": "约束引用的字段名有歧义", "const_false_condition": "恒假 condition",
        "unsatisfiable_constraints": "约束不可满足", "constraint_always_false": "约束与固定位矛盾",
        "coverage_incomplete": "覆盖不完整", "unknown_encodeset_item_type": "未知编码条目类型",
        "unexpected_node_type": "未知节点类型", "unexpected_child_of_instruction": "指令下的非别名子节点",
        "node_without_encoding": "节点缺 encoding", "asm_rule_missing": "汇编规则缺失",
        "asm_rule_cycle": "汇编规则循环引用", "asm_rule_unknown_type": "未知汇编规则类型",
        "duplicate_bitfield_name": "同一条记录内有同名但不相邻的位域（数据本身如此）",
        "mnemonic_2_with_variable_Q": "助记符以 2 结尾但 Q 位是变量域（基础形式与 …2 形式被合并成一个模板）",
        "feature_cnf_mismatch": "特性子句与原始 AST 不等价", "feature_ast_eval_error": "特性 AST 无法求值",
        "feature_equivalence_skipped": "特性过多，未做等价性穷举",
    }
    rows = [[names.get(k, k), k, len(v), json.dumps(v[0], ensure_ascii=False)[:150]]
            for k, v in sorted(anom.items.items(), key=lambda kv: -len(kv[1])) if v]
    A(md_table(["类别", "内部名", "数量", "首个样例"], rows) if rows else "无。")
    A("")
    A("### 2.7 已知局限（使用模板库之前必须知道）")
    A("")
    A("1. **模板只包含解码树层面的约束。** 各指令隐含的操作数合法性规则（移位量不能为 0、窄化/加宽指令的"
      "元素大小组合、立即数编码必须合法等）写在指令的解码伪代码里，而本开源包中 `decode` 字段全为 null，"
      "所以这些规则**不在**模板库中。在模板的变量位域里随意取值，可能得到体系结构上未分配的编码。"
      "后续阶段用 `llvm-mc` 之类的工具做实例化校验时必须处理这一点。")
    A("2. `feature_logic == \"expr\"` 的记录（%d 条）：`condition` 里混有位域取值（如 `(sz == '0') || FEAT_xxx`），"
      "`required_features` 只是“提及的特性”，精确的可用性必须按 `feature_ast` 里的原始 AST 求值。"
      % s["logic"].get("expr", 0))
    A("3. %d 条记录含软固定位：这些位不参与译码（`mask` 中为 0），实例化时应取 `soft_value` 的值。"
      % s["with_soft"])
    A("4. 开源包不含执行伪代码：`operations[*].operation` 全是 `\"// Not specified\"`，"
      "寄存器读写角色需要下一阶段另行标注。")
    A("5. %d 条记录内有两个同名但不相邻的位域（`PRFM`/`RPRFM` 寄存器偏移形式的两个 `option`），"
      "引用位域时请用 `start`/`width` 而不是只用名字。"
      % anom.count("duplicate_bitfield_name"))
    A("6. %d 条记录的助记符以 `2` 结尾但 Q 位是变量域：数据把基础形式（Q=0）与 `…2` 形式（Q=1）"
      "合并成了一个模板，`asm_template` 只展示了 `…2` 形式。"
      % anom.count("mnemonic_2_with_variable_Q"))
    A("")
    A("## 3. 数据规模与分布统计")
    A("")
    A("### 3.1 按顶层分组")
    A("")
    rows = []
    for g, n in s["top"].most_common():
        b = sum(1 for r in records if r["top_group"] == g and not r["is_alias"])
        f = sum(1 for r in records if r["top_group"] == g and r["required_features"])
        rows.append([g, TOP_GROUP_FAMILY.get(g, "(未标注)"), b, n - b, n,
                     "%.1f%%" % (100.0 * n / s["total"]), f])
    A(md_table(["顶层分组", "指令族", "真实指令", "别名", "合计", "占比", "含 FEAT 依赖"], rows))
    A("")
    A("### 3.2 SVE / SME 分组内按特性依赖划分")
    A("")
    A("签名为该记录 `required_features` 的排序拼接；`any_of` 表示其中任一特性成立即可（见记录的 `feature_logic` / `feature_clauses`）。")
    A("")
    rows = []
    for g in ("sve", "sme"):
        for sig, n in s["signatures"][g].most_common(14):
            rows.append([g, sig, n])
    A(md_table(["分组", "特性签名", "真实指令数"], rows))
    A("")
    A("### 3.3 按二级分组")
    A("")
    for g, n in s["top"].most_common():
        A("- **%s**（%d）：%s" % (g, n, "，".join("%s=%d" % kv for kv in s["second"][g].most_common())))
    A("")
    A("### 3.4 出现频率最高的 FEAT_*")
    A("")
    A(md_table(["排名", "FEAT_*", "引用它的记录数", "其中真实指令"],
               [[i + 1, f, c, s["feat_base"][f]] for i, (f, c) in enumerate(s["feat_top"])]))
    A("")
    A("共出现 %d 个不同的 `FEAT_*`。按 `feature_logic` 统计记录数："
      "`all_of` %d（列出的特性全部需要），`any_of` %d（单组任一特性即可），`mixed` %d（多组子句合取），"
      "无特性依赖 %d，`expr` %d（条件里混有位域取值，`required_features` 只是“提及的特性”，"
      "精确可用性必须按 `feature_ast` 求值）。"
      % (len(s["feat"]), s["logic"].get("all_of", 0), s["logic"].get("any_of", 0),
         s["logic"].get("mixed", 0), s["logic"].get("none", 0), s["logic"].get("expr", 0)))
    A("")
    A("## 4. 典型样本")
    A("")
    A("三条完整记录，`layout` 行是把掩码和位域按 Arm ARM 习惯还原的编码图，`对照` 行是人工录入的 Arm ARM 编码。")
    for i, (label, rec, title, arm_layout, exp_mask, exp_fixed) in enumerate(ctx["samples"]):
        enc = rec["encoding"]
        ok = int(enc["mask"], 16) == exp_mask and int(enc["fixed"], 16) == exp_fixed
        A("### 4.%d %s：`%s`" % (i + 1, label, rec["uid"]))
        A("")
        A("- 类别：%s；Arm ARM：%s" % (label, title))
        A("- `layout`：`%s`" % layout_string(rec))
        A("- 对照：`%s`，期望 mask `%s` fixed `%s` → **%s**"
          % (arm_layout, hex32(exp_mask), hex32(exp_fixed), "一致" if ok else "不一致，需人工排查"))
        A("")
        A("```json")
        A(json.dumps(rec, ensure_ascii=False, indent=2))
        A("```")
        A("")
    A("## 5. 复现")
    A("")
    A("```bash")
    A('cd "/home/asus/桌面/ARM模糊测试/template_builder"')
    A(".venv/bin/python -I scripts/extract_a64_templates.py \\")
    A("    --instructions aarchmrs_2026_09/Instructions.json \\")
    A("    --features     aarchmrs_2026_09/Features.json \\")
    A("    --isa %s --out-dir output" % ctx["isa"])
    A("```")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instructions", required=True)
    ap.add_argument("--features")
    ap.add_argument("--isa", default="A64")
    ap.add_argument("--out-dir", default="output")
    ap.add_argument("--skip-overlap", action="store_true", help="跳过模板两两重叠分析")
    args = ap.parse_args()

    t0 = time.time()
    anom = Anomalies()
    with open(args.instructions, "r", encoding="utf-8") as f:
        doc = json.load(f)
    log("[%.1fs] 已载入 %s" % (time.time() - t0, args.instructions))

    feature_names = None
    if args.features:
        with open(args.features, "r", encoding="utf-8") as f:
            fdoc = json.load(f)
        feature_names = {p.get("name") for p in fdoc.get("parameters") or []}
        log("[%.1fs] 已载入 Features.json，%d 个参数" % (time.time() - t0, len(feature_names)))

    ex = Extractor(doc, args.isa, anom)
    records = ex.run()
    log("[%.1fs] DFS 完成：%d 条记录（%d 真实指令 + %d 别名）"
        % (time.time() - t0, len(records), sum(1 for r in records if not r["is_alias"]),
           sum(1 for r in records if r["is_alias"])))

    cons_status = {r["uid"]: evaluate_constraints(r, anom) for r in records}
    cov = {r["uid"]: check_record(r, anom) for r in records}
    check_global(records, feature_names, anom)
    for r in records:
        check_feature_equivalence(r, anom)
    log("[%.1fs] 单条与跨记录检查完成" % (time.time() - t0))

    overlap = None if args.skip_overlap else analyze_overlaps(records, anom)
    log("[%.1fs] 模板两两重叠分析完成" % (time.time() - t0))

    os.makedirs(args.out_dir, exist_ok=True)
    jsonl = os.path.join(args.out_dir, "a64_templates_raw.jsonl")
    with open(jsonl, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    log("[%.1fs] 已写出 %s" % (time.time() - t0, jsonl))

    # 回读校验：确认落盘的内容与内存一致
    with open(jsonl, "r", encoding="utf-8") as f:
        lines = f.readlines()
    n_back = 0
    for ln in lines:
        r = json.loads(ln)
        n_back += 1
        missing = [k for k in REQUIRED_KEYS if k not in r]
        if missing:
            anom.add("readback_missing_key", uid=r.get("uid"), keys=missing)
        if not isinstance(r["is_alias"], bool):
            anom.add("readback_is_alias_not_bool", uid=r.get("uid"))
    if n_back != len(records):
        anom.add("readback_line_count_mismatch", written=len(records), read_back=n_back)
    log("[%.1fs] 回读校验完成：%d 行" % (time.time() - t0, n_back))

    stats = compute_stats(records, cons_status)
    stats["feat_top"] = stats["feat"].most_common(30)
    ctx = {"records": records, "anom": anom, "cov": cov, "stats": stats, "overlap": overlap,
           "node_types": ex.node_types, "samples": pick_samples(records),
           "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "isa": args.isa,
           "instructions": args.instructions, "sha256": sha256_of(args.instructions)}

    anom_path = os.path.join(args.out_dir, "selfcheck_anomalies.json")
    with open(anom_path, "w", encoding="utf-8") as f:
        json.dump({"generated": ctx["generated"], "counts": {k: len(v) for k, v in sorted(anom.items.items())},
                   "items": {k: v for k, v in sorted(anom.items.items())}}, f, ensure_ascii=False, indent=1)
    report = os.path.join(args.out_dir, "stats_report.md")
    write_report(report, ctx)
    log("[%.1fs] 已写出 %s" % (time.time() - t0, report))
    log("[%.1fs] 已写出 %s" % (time.time() - t0, anom_path))

    hard = sum(anom.count(k) for k in ("merge_conflict", "child_x_over_fixed", "coverage_incomplete",
                                      "unsatisfiable_constraints", "duplicate_uid"))
    log("完成。硬性异常（合并冲突/覆盖不完整/不可满足/uid 重复）共 %d 个；其余边界情况见 %s"
        % (hard, os.path.basename(anom_path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
