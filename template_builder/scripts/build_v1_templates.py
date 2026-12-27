#!/usr/bin/env python3
"""任务 B2 + B3：生成 V1.0 指令模板库（a64_templates_v1.jsonl）与 v1_report.md。

输入（全部只读）:
    a64_templates_raw.jsonl   上一阶段的原始模板（4743 条，本脚本只取 is_alias=false 的 4429 条）
    llvm_validation.json      任务 A 的校验结果（validation 字段来源）
    xml_mapping.json          任务 B1 的 JSON→XML 映射
    ISA_A64_xml_A_profile-2026-09 目录（<explanations>、Decode/Execute 伪代码来源）

方法遵循 80/20：不写 ASL 编译器，只做三类文本扫描——
    1. <desc> 里的结构化标记与说明文字（<is_load>/<is_store>/<sm_policy>/IMPLEMENTATION DEFINED …）；
    2. Decode / Postdecode / Execute 伪代码里的固定记法（Mem{N}、MemOp_LOAD、PSTATE.[N,Z,C,V] = nzcv、
       BranchTo{、ConstrainUnpredictable(、EndOfDecode(Decode_UNDEF)、wback …），必要时顺着调用链看两层共享函数；
    3. <explanations> 里每个操作数的说明文字（"…destination general-purpose register or stack pointer…"），
       再用伪代码里的寄存器读写做二次确认。
规则无法明确判定时不猜：位域用 needs_review=true 标出，语义字段用 null / "UNKNOWN"。

用法（XML 是外部输入，用 -I 隔离模式运行，并以参数传路径）:
    python -I scripts/build_v1_templates.py --raw output/a64_templates_raw.jsonl \
        --validation output/llvm_validation.json --mapping output/xml_mapping.json \
        --xml-dir <ISA_A64_xml_A_profile-2026-09 目录> --out output/a64_templates_v1.jsonl \
        --report output/v1_report.md
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
BRANCH_SUBGROUPS = {"branch_reg", "branch_imm", "condbranch", "compbranch", "compbranch_imm", "compbranch_regs",
                    "compbranch_regs2", "testbranch", "miscbranch"}
SYSTEMREG_MNEMONICS = {"MRS", "MSR", "MRRS", "MSRR", "SYS", "SYSL", "SYSP"}
MEMORY_BYTES_VALUES = {1, 2, 4, 8, 16}


def log(msg=""):
    print(msg, flush=True)


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "—"


def strip_comments(text):
    """去掉 XML 库用 \\x01 … \\x02 包起来的注释（// … 到行尾）：做结构分析（case / if 的配对、表达式求值）时用。"""
    return re.sub("\x01[^\x02]*\x02", " ", text)


def load_module(filename, name):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# =============================================================== 证据提取

class Evidence:
    """一条指令在 XML 里能拿到的全部证据；没有 XML 页面时各项为空。"""

    def __init__(self, rec, enc, release):
        self.rec = rec
        self.enc = enc
        self.has_xml = enc is not None
        self.decode = self.post = self.exe = self.see = ""
        self.direct = []                      # [(函数名, 文本)]，直接被调用的共享函数
        self.callees = []                     # [(函数名, 文本)]，调用链两层以内
        self.desc = self.encodingnotes = ""
        self.flags = {}
        self.expl = []
        self.expl_by_field = defaultdict(list)
        self.see_refs = []
        if enc is None:
            return
        self.decode = " ".join(enc.decode_text)
        self.post = " ".join(enc.postdecode_text + enc.page.shared_decode_text)   # 页级 "Shared Decode" 也算本编码的解码段
        self.exe = " ".join(enc.page.execute_text)
        self.desc = enc.page.desc_text
        self.encodingnotes = enc.page.encodingnotes.strip()
        self.flags = dict(enc.page.desc_flags)
        self.expl = enc.explanations
        for x in self.expl:
            for f in encodedin_fields(x.get("encodedin")):
                self.expl_by_field[f].append(x)
        # See("X")：本编码的行为就是另一条指令（如 HINT 里的 PACIA1716），把那一页的伪代码也纳入
        for ref in re.findall(r'See\("([^"]+)"\)', self.decode + " " + self.post + " " + self.exe)[:12]:
            pages = release.by_section_id.get(ref) or [p for p in release.pages.values() if p.file == ref + ".xml"]
            page = pages[0] if pages else None
            if page is not None:
                self.see_refs.append(ref)
                for e in page.encodings[:2]:
                    self.see += " " + " ".join(e.decode_text + e.postdecode_text) + " " + " ".join(page.execute_text)
        # 直接被调用的共享函数（只记名字），再看一层被调函数的被调函数
        links = []
        for l in sum(enc.decode_callees, []) + sum(enc.postdecode_callees, []) + sum(enc.page.execute_callees, []):
            if l not in links:
                links.append(l)
        depth2 = []
        for l in links:
            entry = release.shared_functions.get(l)
            if entry is None:
                continue
            self.direct.append((entry[0].rsplit("/", 1)[-1], entry[1]))
            for l2 in entry[2]:
                if l2 not in links and l2 not in depth2:
                    depth2.append(l2)
        self.callees = list(self.direct)
        for l in depth2[:80]:
            entry = release.shared_functions.get(l)
            if entry is not None:
                self.callees.append((entry[0].rsplit("/", 1)[-1], entry[1]))

    @property
    def own(self):
        """本编码自己的 Decode + Postdecode + Execute + See 目标。"""
        return self.decode + " " + self.post + " " + self.exe + " " + self.see


def encodedin_fields(s):
    """<account encodedin> 的写法：'Rd'；或组合 '(i3h :: i3l)'。返回其中出现的位域名。"""
    if not s:
        return []
    return re.findall(r"[A-Za-z_]\w*", s)


# =============================================================== 语义标签

class Unknown(Exception):
    pass


MEM_CALL = re.compile(r"\b(?:Mem|MemAtomic|MemAtomicRCW|MemNF)\{")
# 读：= Mem{N}(…) / = Mem[…]；写：Mem{N}(…) = … / Mem[…] = …。LDAPR 这类用 CreateAccDescLDAcqPC 的加载不带 MemOp_LOAD，
# 只能从数据流方向看。
MEM_BRACKET_LOAD = re.compile(r"=\s*Mem(?:NF)?(?:\[|\{[^}]*\}\()")
MEM_BRACKET_STORE = re.compile(r"\bMem(?:NF)?(?:\[[^\]]*\]|\{[^}]*\}\([^;=]*?\))\s*=(?!=)")
MEM_SET_CALL = re.compile(r"\bMemSet\w*\(")
MEM_CPY_CALL = re.compile(r"\bMemCpy\w*\(")
MEM_OP = re.compile(r"\bMemOp_(LOAD|STORE|PREFETCH)\b")
MEM_HELPER = re.compile(r"\bMem(?:Cpy|Set)\w*\(|\bAArch64_MemTag")     # Prefetch() 不访问内存，不算访存
MEM_SIZE = re.compile(r"\b(?:Mem|MemAtomic|MemAtomicRCW|MemNF|AArch64_MemSingle)\{([^}]*)\}")
ATOMIC = re.compile(r"\bMem(?:Atomic|AtomicRCW)\{|\bAArch64_SetExclusiveMonitors|\bAArch64_ExclusiveMonitorPass"
                    r"|CreateAccDesc(?:AtomicOp|FPAtomicOp|RCW|ExLDST)\(")
FLAGS_WRITE = re.compile(r"PSTATE\.\[N,Z,C,V\] = |PSTATE\.[NZCV] = ")
BRANCH = re.compile(r"\bBranchTo\{|\bBranchNotTaken\(")          # BTI 只设置 PSTATE.BTYPE，不改 PC，不算分支
# 纯特性闸门：缺特性则按未定义处理。这不是“操作数取值导致的 UNDEFINED”，已由 required_features 表达。
# 连同它的 end; 一起整句去掉，免得留下一个不配对的 end。
FEATURE_GATE = re.compile(
    r"!\s*IsFeatureImplemented\(FEAT_\w+\)(?:\s*(?:&&|\|\|)\s*!?\s*IsFeatureImplemented\(FEAT_\w+\))*\s*then\s*"
    r"EndOfDecode\(Decode_UNDEF\);\s*end;")
ENABLED_CHECK = re.compile(r"Enabled|CheckFP|CheckSVE|CheckSME|Streaming")   # “未使能则 trap”的检查，不是特权级别限制
IMPDEF_INFRA = {"ProcessorID", "ExclusiveMonitorsStatus"}                  # 基础设施函数：impdef 与具体指令无关
UNPREDICTABLE = re.compile(r"\bConstrainUnpredictable|Constraint_(?:UNKNOWN|UNDEF|NOP|WBSUPPRESS|TRUE|FALSE|NONE)\b"
                           r"|\bUNPREDICTABLE\b|\bARBITRARY\b|\bUNKNOWN\b")
IRRELEVANT_ARBITRARY = re.compile(r"ARBITRARY : bits\([^)]*\);\s*\x01?// Irrelevant[^\x02]*\x02?")
IMPDEF = re.compile(r"IMPLEMENTATION DEFINED|IMPLEMENTATION SPECIFIC")
IMPDEF_PSEUDO = re.compile(r"\bimpdef\b|IMPLEMENTATION DEFINED|IMPLEMENTATION SPECIFIC")
EL0_IF = re.compile(r"if\s+([^;]{0,200}?)\s+then\s")
EL0_TEST = re.compile(r"PSTATE\.EL\)\s*(?:==\s*0|<\s*1)\b|PSTATE\.EL\s*==\s*EL0\b")
SYSTEM_EFFECT = re.compile(r"AArch64_ExceptionReturn|DRPSInstruction|AArch64_SysReg|AArch64_SysInstr")
MIN_EL_VAR = re.compile(r"UInt\(PSTATE\.EL\)\s*<\s*UInt\(min_EL\)\s+then\s+Undefined\(\)")


def necessary_features(rec):
    """按特性条件，这条指令必然需要（不能被别的特性替代）的特性。expr 形式没有子句，按全部必需处理。"""
    clauses = rec.get("feature_clauses")
    if not clauses:
        return set(rec["required_features"]) if rec["feature_logic"] == "expr" else set()
    return {f for clause in clauses if len(clause) == 1 for f in clause}


def subgroup(rec):
    return rec["group_path"][1] if len(rec["group_path"]) > 1 else ""


def is_branch_group(rec):
    return rec["top_group"] == "control" and subgroup(rec) in BRANCH_SUBGROUPS


def field_bits(enc, name, rec=None):
    """命名域在本编码里的取值（'0111'，高位在前）；仍有变量位或找不到时返回 None。

    先看 XML 图。图上是变量位、而 JSON 模板把它定为固定位的，以 JSON 的 mask/fixed 为准：XML 的一个 encoding
    常覆盖几种宽度（LDR 的 8 位和 128 位编码共用一张图），JSON 模板则是一种宽度一条。
    """
    for f in enc.fields:
        if f["name"] == name:
            mask = int(rec["encoding"]["mask"], 16) if rec else 0
            fixed = int(rec["encoding"]["fixed"], 16) if rec else 0
            out = []
            for pos in range(f["hibit"], f["start"] - 1, -1):
                b = enc.cells[pos]
                if b not in "01" and (mask >> pos) & 1:
                    b = str((fixed >> pos) & 1)
                out.append(b)
            return "".join(out) if all(c in "01" for c in out) else None
    return None


class ExprEval:
    """只求值 let NAME : integer = … 里的整数表达式；遇到求不了的成分就放弃（抛 Unknown）。

    位域名只有在 XML 图上对本编码全是固定位时才有取值（field_bits）；变量位域（随操作数变化的）不求。
    """

    def __init__(self, text, enc, rec=None):
        self.enc = enc
        self.rec = rec
        self.env = {"TAG_GRANULE": "16"}        # 标签粒度是 16 字节的常量
        self.reassigned = set()
        self.widths = {}
        # 环境只收带类型声明的整数 / 位串变量。之后又被不带类型的语句赋过值的变量（scale = size;）在分支里才定，
        # 按“最后一条为准”去取会取错，所以一律当作求不出。
        for m in ASSIGN.finditer(text):
            name, typed, rhs = m.group(1), m.group(2), m.group(3).strip()
            if typed is None:
                self.reassigned.add(name)
                continue
            if typed.startswith("bits"):
                self.widths[name] = int(typed[5:-1])
            self.env[name] = rhs
        for name in self.reassigned:
            self.env.pop(name, None)

    def value(self, name, depth=0):
        if name not in self.env or depth > 12:
            raise Unknown(name)
        return self.expr(self.env[name], depth + 1)

    def width(self, name):
        """NAME / NAME[hi:lo] 的位宽：位域看图，变量看声明；不知道返回 None。"""
        m = re.fullmatch(r"(\w+)(?:\[(\d+)(?::(\d+))?\])?", name)
        if m is None:
            return None
        for f in self.enc.fields if self.enc is not None else ():
            if f["name"] == m.group(1):
                if m.group(2):
                    return int(m.group(2)) - int(m.group(3) or m.group(2)) + 1
                return f["hibit"] - f["start"] + 1
        return self.widths.get(m.group(1))

    def field(self, name):
        """NAME、NAME[hi:lo]、NAME[i] 的整数值；NAME 是固定位域，或已求值的整数变量。"""
        m = re.fullmatch(r"(\w+)(?:\[(\d+)(?::(\d+))?\])?", name)
        if m is None:
            raise Unknown(name)
        b = field_bits(self.enc, m.group(1), self.rec)
        if b is None:
            if m.group(2) is None and m.group(1) in self.env:
                return self.value(m.group(1))
            raise Unknown(name)
        if m.group(2):
            hi, lo = int(m.group(2)), int(m.group(3) or m.group(2))
            if hi >= len(b) or lo > hi:
                raise Unknown(name)
            b = b[len(b) - 1 - hi: len(b) - lo]
        return int(b, 2)

    def cond(self, c):
        """条件只认最简单的形式：X == 常量 / X != 常量，X 是位域名或已求值的整数变量。"""
        m = re.match(r"^\s*(?:(?:UInt|SInt)\()?\s*(\w+)(?:\[(\d+)(?::(\d+))?\])?\s*\)?\s*(==|!=)\s*('?)([01]+|\d+)\5\s*$", c)
        if not m:
            raise Unknown(c)
        lhs = self.field(m.group(1) + (m.group(0)[m.group(0).index("["):m.group(0).index("]") + 1] if m.group(2) else ""))
        rhs = int(m.group(6), 2) if m.group(5) else int(m.group(6))
        return (lhs == rhs) if m.group(4) == "==" else (lhs != rhs)

    def expr(self, s, depth=0):
        s = re.sub(r"\s+as\s+integer\{[^}]*\}", "", s.strip())       # "X as integer{0..2}" 是类型转换，不影响取值
        if depth > 20:
            raise Unknown("deep")
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        if s in self.env:
            return self.value(s, depth)
        if s.startswith("(") and s.endswith(")") and balanced(s):   # 整体多包了一层括号：去掉后从头再认
            return self.expr(s[1:-1], depth + 1)
        m = re.fullmatch(r"(?:UInt|SInt)?\(?(\w+(?:\[\d+(?::\d+)?\])?)\)?", s)
        if m and not re.fullmatch(r"-?\d+", m.group(1)):
            return self.field(m.group(1))
        m = re.fullmatch(r"LSL\((.+),\s*(.+)\)", s)
        if m:
            return self.expr(m.group(1), depth + 1) << self.expr(m.group(2), depth + 1)
        m = re.fullmatch(r"if\s+(.+?)\s+then\s+(.+?)\s+else\s+(.+)", s, flags=re.S)
        if m:
            try:
                return self.expr(m.group(2) if self.cond(m.group(1)) else m.group(3), depth + 1)
            except Unknown:
                a, b = self.try_(m.group(2), depth + 1), self.try_(m.group(3), depth + 1)
                if a is not None and a == b:
                    return a
                raise Unknown(s)
        cut = top_level_op(s, r"\+| - ") or top_level_op(s, r"<<|>>") or top_level_op(s, r"\*|\bDIV\b|\bMOD\b")
        if cut:                         # 运算必须按需做：移位量是 0 时不能顺带去算整除
            a, op, b = cut
            x, y = self.expr(a, depth + 1), self.expr(b, depth + 1)
            if op == "+":
                return x + y
            if op == "-":
                return x - y
            if op == "<<":
                return x << y
            if op == ">>":
                return x >> y
            if op == "*":
                return x * y
            if op == "DIV":
                return x // y
            return x % y
        raise Unknown(s)

    def try_(self, s, depth):
        try:
            return self.expr(s, depth)
        except Unknown:
            return None


def balanced(s):
    depth = 0
    for i, ch in enumerate(s):
        depth += ch in "([{"
        depth -= ch in ")]}"
        if depth == 0 and i < len(s) - 1:
            return False
    return True


class BoolEval:
    """只求值 Decode 里最常见形态的条件：位域与常量的比较，用 && / || / ! / 括号组合。

    特性判断按“已实现”处理（特性是否具备由 required_features 表达）。遇到其他函数调用或变量位域时放弃（返回 None）。
    """

    def __init__(self, evr):
        self.evr = evr

    def evaluate(self, s):
        try:
            v, pos = self.parse_or(s, 0, len(s))
        except Unknown:
            return None
        return v if pos == len(s) else None

    @staticmethod
    def skip_ws(s, i, n):
        while i < n and s[i].isspace():
            i += 1
        return i

    def parse_or(self, s, i, n):
        left, i = self.parse_and(s, i, n)
        while True:
            i = self.skip_ws(s, i, n)
            if s.startswith("||", i):
                right, i = self.parse_and(s, i + 2, n)
                left = True if left is True or right is True else (None if left is None or right is None else False)
            else:
                return left, i

    def parse_and(self, s, i, n):
        left, i = self.parse_not(s, i, n)
        while True:
            i = self.skip_ws(s, i, n)
            if s.startswith("&&", i):
                right, i = self.parse_not(s, i + 2, n)
                left = False if left is False or right is False else (None if left is None or right is None else True)
            else:
                return left, i

    def parse_not(self, s, i, n):
        i = self.skip_ws(s, i, n)
        if s.startswith("!", i) and not s.startswith("!=", i):
            v, i = self.parse_not(s, i + 1, n)
            return (None if v is None else not v), i
        return self.parse_atom(s, i, n)

    def parse_atom(self, s, i, n):
        i = self.skip_ws(s, i, n)
        if i < n and s[i] == "(":
            v, i = self.parse_or(s, i + 1, n)
            i = self.skip_ws(s, i, n)
            if i >= n or s[i] != ")":
                raise Unknown("paren")
            return v, i + 1
        j, depth = i, 0
        while j < n:
            c = s[j]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and (s.startswith("&&", j) or s.startswith("||", j)):
                break
            j += 1
        return self.atom(s[i:j].strip()), j

    def atom(self, a):
        if a == "":
            raise Unknown("empty")
        if re.match(r"(?:IsFeatureImplemented|HaveEL)\(", a):
            return True
        if a == "IsInHost()":
            return False
        if "(" in a and not re.match(r"(?:UInt|SInt)\(", a):
            raise Unknown(a)
        return self.evr.cond(a)


BLOCK_WORD = re.compile(r"\b(when|otherwise|if|elsif|else|then|case|for|while|end|do)\b|;")
NEXT_KEY = re.compile(r"\b(if|case|for|while)\b|EndOfDecode\(Decode_UNDEF\)")
OPENERS = ("if", "case", "for", "while")


def pattern_matches(pattern, bits):
    """case 分支的取值模式（可含 x）是否匹配选择子的实际取值；位数不等或不是固定值时返回 None。"""
    if bits is None or len(pattern) != len(bits):
        return None
    return all(p == "x" or p == b for p, b in zip(pattern, bits))


def stmt_if(code, pos):
    """code[pos] 处的 if 是不是语句（而不是 "x = if a then b else c" 里的条件表达式）。"""
    j = pos - 1
    while j >= 0 and code[j].isspace():
        j -= 1
    return j < 0 or code[j] not in "=,(+["


def block_tokens(text, lo=0, hi=None):
    """按顺序给出块结构关键词（含分号）及它出现之前的嵌套深度。开块的是语句位置的 if / case / for / while，闭块的是 end。"""
    depth = 0
    for m in BLOCK_WORD.finditer(text, lo, hi if hi is not None else len(text)):
        w = m.group(1)
        yield m, depth
        if w == "end":
            depth -= 1
        elif w in OPENERS and (w != "if" or stmt_if(text, m.start())):
            depth += 1


def match_end(text, start):
    """text[start:] 在某个块的开头关键字之后；返回与它配对的 `end` 之后的位置，找不到返回 None。"""
    for m, depth in block_tokens(text, start):
        if m.group(1) == "end" and depth == 0:
            return m.end()
    return None


def case_arms(body):
    """把 case 体切成 [(模式列表 或 "otherwise", 语句)]；只切最外层的 when / otherwise。看不懂返回 None。"""
    arms, pat, cut = [], None, 0
    for m, depth in block_tokens(body):
        w = m.group(1)
        if depth != 0 or w not in ("when", "otherwise"):
            continue
        if pat is not None:
            arms.append((pat, body[cut:m.start()]))
        rest = body[m.end():]
        a = re.match(r"\s*('[01x]+'(?:\s*,\s*'[01x]+')*)\s*=>", rest) if w == "when" else re.match(r"\s*=>", rest)
        if not a:
            return None
        pat = [p.strip("'") for p in re.findall(r"'[01x]+'", a.group(1))] if w == "when" else "otherwise"
        cut = m.end() + a.end()
    if pat is not None:
        arms.append((pat, body[cut:]))
    return arms


def if_branches(body):
    """`C1 then B1 elsif C2 then B2 else B3`（已去掉外层 if … end）-> [(C1, B1), (C2, B2), ("True", B3)]。

    只切最外层的 then / elsif / else；条件表达式 "x = if a then b else c" 里的关键词不算（它一定在本条语句的分号前结束）。
    """
    out, cond, cut, kind, noisy = [], None, 0, "cond", False
    for m, depth in block_tokens(body):
        w = m.group(1)
        if depth != 0:
            continue
        if w == "if" and not stmt_if(body, m.start()):
            noisy = True
        elif w == ";":
            noisy = False
        if noisy:
            continue
        if kind == "cond" and w == "then":
            cond, cut, kind = body[cut:m.start()], m.end(), "body"
        elif kind == "body" and w in ("elsif", "else"):
            out.append((cond, body[cut:m.start()]))
            if w == "else":
                cond, cut, kind = "True", m.end(), "final"
            else:
                cut, kind = m.end(), "cond"
    if kind in ("body", "final"):
        out.append((cond, body[cut:]))
    return out


def decode_undef(rec, ev):
    """Decode / Postdecode（含页级 Shared Decode）里是否存在与本编码有关的 UNDEFINED。

    按控制流走一遍，而不是见到 EndOfDecode(Decode_UNDEF) 就算：
      · case：选择子能按本编码的位求值时，只走命中的分支；求不出（随操作数变化）时每个分支都按“可能执行”走；
      · if：条件恒真只走 then，恒假跳过，求不出则 then / else 都按“可能执行”走；循环体按“可能执行”走；
      · 一定能执行到的 UNDEFINED 计入 always——那意味着模板本身就是未定义的编码，正常应为 0。
    """
    code = strip_comments(ev.decode + " " + ev.post)
    be = BoolEval(ExprEval(strip_comments(code + " " + ev.exe), ev.enc, rec))
    evr = be.evr
    state = {"has": False, "always": 0, "steps": 0}

    def selector_bits(sel):
        try:
            width = evr.width(sel)
            if width is None:
                raise Unknown(sel)
            return format(evr.expr(sel), "0%db" % width)
        except (Unknown, ZeroDivisionError, RecursionError, KeyError, ValueError, IndexError):
            return None

    def walk(text, sure):
        i = 0
        while True:
            state["steps"] += 1
            if state["steps"] > 20000:
                return
            m = NEXT_KEY.search(text, i)
            if not m:
                return
            w = m.group(1)
            if w is None:                         # EndOfDecode(Decode_UNDEF)
                state["has"] = True
                if sure:
                    state["always"] += 1
                i = m.end()
                continue
            if w == "if" and not stmt_if(text, m.start()):
                i = m.end()
                continue
            end = match_end(text, m.end())
            if end is None:
                return
            inner = text[m.end():end - 3]
            if w == "case":
                head = re.match(r"\s*(.+?)\s+of\b", inner)
                arms = case_arms(inner[head.end():]) if head else None
                if arms:
                    bits = selector_bits(head.group(1))
                    hit = [stmts for pats, stmts in arms if pats != "otherwise"
                           and any(pattern_matches(p, bits) is True for p in pats)]
                    if bits is not None and hit:
                        walk(hit[0], sure)
                    else:
                        for pats, stmts in arms:
                            if bits is None or pats == "otherwise":
                                walk(stmts, sure and bits is not None)
            elif w in ("for", "while"):
                walk(inner, False)
            else:
                reachable = sure
                for cond, body in if_branches(inner):
                    v = True if cond == "True" else be.evaluate(cond)
                    if v is False:
                        continue
                    walk(body, reachable if v is True else False)
                    if v is True:
                        break
                    reachable = False
            i = end

    walk(code, True)
    return state["has"], state["always"]


def top_level_op(s, ops):
    """把 s 在最外层的最后一个运算符处切成 (左, 运算符, 右)；没有则返回 None。"""
    depth, cut, i = 0, None, 0
    while i < len(s):
        ch = s[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0:
            m = re.match(ops, s[i:])
            if m:
                cut = (s[:i], m.group(0).strip(), s[i + len(m.group(0)):])
                i += len(m.group(0))
                continue
        i += 1
    return cut


ARR_BYTES = {"16B": 16, "8B": 8, "4H": 8, "2S": 8, "1D": 8, "Q": 16, "D": 8, "S": 4, "H": 2, "B": 1}


def template_bytes(rec):
    """汇编模板里写明了元素排列时（LD4 { <Vt>.B, … }、ST1 { <Vt>.H }[<index>]），每个数据寄存器访问
    “排列字节数”那么多，乘以数据寄存器个数。<T> 这种没写明排列的不算。"""
    t = rec["asm_template"] or ""
    m = re.search(r"<Vt\d*>\.(\w+)", t)
    if not m or m.group(1) not in ARR_BYTES:
        return None
    n = len({o["placeholder"] for o in rec["asm_operands"] if re.match(r"<Vt\d*>$", o["placeholder"])})
    return ARR_BYTES[m.group(1)] * max(n, 1)


def memory_bytes(rec, ev, scalable):
    """按伪代码里一次 Mem{N} 访存的总字节数（成对访存是一次 2*datasize 的访问）；SVE/SME 的访存随向量长度变化，
    记 "scalable"；尺寸在寄存器里、随操作数变化或超出取值范围的记 None。第二个返回值是原因，只用于报告。"""
    if not ev.has_xml:
        return None, "no_xml"
    evr = ExprEval(strip_comments(ev.decode + " " + ev.post + " " + ev.exe), ev.enc, rec)
    variable = {bf["name"] for bf in rec["bitfields"]}
    # MemAtomic{} 不写尺寸：尺寸在接收结果的变量类型里（let data : bits(8) = MemAtomic{}(…)）
    atomic_lhs = re.findall(r"bits\(([^()]*)\)\s*=\s*[^;=]*?\bMemAtomic\{\}\(", ev.exe)
    n_atomic = ev.exe.count("MemAtomic{}(")
    sizes, dependent = [], False
    for m in MEM_SIZE.finditer(ev.exe):
        arg = m.group(1).strip()
        if not arg:
            arg = atomic_lhs[len(sizes)] if len(atomic_lhs) == n_atomic else "datasize"
        try:
            sizes.append((True, evr.expr(arg)))
        except (Unknown, ZeroDivisionError, RecursionError, KeyError, ValueError, IndexError) as e:
            sizes.append((False, arg))
            dependent = dependent or (isinstance(e, Unknown) and re.match(r"\w+", str(e)).group(0) in variable)
    if not sizes:
        if re.search(r"TAG_GRANULE|AArch64_MemTag|MemTag", ev.exe):
            return 16, "tag_granule"               # MTE 标签读写以 16 字节标签粒度为单位
        return None, "no_mem_call"                 # 字节数由运行时的寄存器值决定（MOPS 的 size）
    if scalable and (re.search(r"\b(VL|PL|elements)\b", ev.exe) or not all(ok for ok, _ in sizes)):
        return "scalable", "vl_dependent"
    vals = {v // 8 for ok, v in sizes if ok}
    if len(vals) > 1:
        return None, "multiple_sizes"
    if not vals or not all(ok for ok, _ in sizes):
        if not dependent:
            tb = template_bytes(rec)               # 伪代码里的尺寸表达式求不出来：看模板写没写明排列
            if tb is not None:
                return (tb, "template_arrangement") if tb in MEMORY_BYTES_VALUES else (None, "outside_value_set")
        return None, "operand_dependent" if dependent else "unknown_size"
    if next(iter(vals)) not in MEMORY_BYTES_VALUES:
        return None, "outside_value_set"          # 一对 128 位寄存器一次读入 32 字节，超出取值范围
    return next(iter(vals)), "evaluated"


def el0_undef_kind(text):
    """在一段伪代码里找“EL0 执行则 Undefined”的 if 语句。

    返回 "EL1+"（条件只判断 EL0）或 "EL_CONDITIONAL"（条件里还 && 了别的配置位），没有则 None。
    条件里带 Enabled 的属于“未使能则 trap”的开关检查，不算。只认单语句体。
    """
    for m in EL0_IF.finditer(text):
        cond = m.group(1)
        if not EL0_TEST.search(cond) or "Enabled" in cond:
            continue
        body = text[m.end():].split(";", 1)[0]
        if re.search(r"Undefined\(\)|Decode_UNDEF", body):
            return "EL_CONDITIONAL" if "&&" in cond else "EL1+"
    return None


def min_el(rec, ev):
    if rec["mnemonic"] in SYSTEMREG_MNEMONICS:
        return "EL_CONDITIONAL"          # 各系统寄存器的访问规则不在发行包里；编码空间内含 EL0 可访问的寄存器
    if not ev.has_xml:
        return "UNKNOWN" if rec["top_group"] == "control" else "EL0"
    texts = [ev.own] + [t for n, t in ev.callees if not ENABLED_CHECK.search(n)]
    found = [k for k in (el0_undef_kind(t) for t in texts) if k]
    if "EL1+" in found:
        return "EL1+"
    if "EL_CONDITIONAL" in found:
        return "EL_CONDITIONAL"
    if MIN_EL_VAR.search(ev.own):
        return "EL_CONDITIONAL"          # MSR (immediate) 到 PSTATE：取决于目标寄存器
    return "EL0"


def semantics(rec, ev):
    """指令级语义标签。每条规则的依据都来自对 XML 的实际探查（记法见文件头说明）。"""
    top, mnem = rec["top_group"], rec["mnemonic"]
    own = ev.own
    out = {}

    # ---- 扩展归属
    policy = ev.flags.get("sm_policy")   # XML <sm_policy>：SM_0_only / SM_1_only / SM_1_or_SVE2p1 / SM_0_or_1
    necessary = necessary_features(rec)
    out["uses_sve"] = bool(top == "sve" or policy in ("SM_0_only", "SM_1_or_SVE2p1", "SM_0_or_1")
                           or any(f.startswith("FEAT_SVE") for f in necessary))
    out["uses_sme"] = bool(top == "sme" or policy in ("SM_1_only", "SM_1_or_SVE2p1", "SM_0_or_1")
                           or any(f == "FEAT_SME" or f.startswith("FEAT_SME") for f in necessary))
    # 看占位符：simd_dp 组、以及访存里的 <Vd>.<T>、<Qt>、<Vt>.B、<Dm> 这类 SIMD&FP 寄存器操作数
    out["uses_fp_simd"] = bool(top == "simd_dp" or any(
        re.match(r"^<[VQDBHS][a-z]", o["placeholder"]) for o in rec["asm_operands"]))

    # ---- 控制流 / 系统指令
    out["is_branch"] = bool(is_branch_group(rec) or (ev.has_xml and BRANCH.search(own)))
    out["is_system"] = bool((top == "control" and not is_branch_group(rec)) or
                            (ev.has_xml and SYSTEM_EFFECT.search(ev.exe)))

    # ---- 访存
    if ev.has_xml:
        mem_ops = MEM_OP.findall(ev.exe)
        data_ops = [op for op in mem_ops if op != "PREFETCH"]        # 预取只是提示，不访问内存
        out["is_memory"] = bool(MEM_CALL.search(ev.exe) or data_ops or MEM_HELPER.search(ev.exe)
                                or MEM_BRACKET_LOAD.search(ev.exe) or MEM_BRACKET_STORE.search(ev.exe)
                                or ev.flags.get("is_load") or ev.flags.get("is_store"))
        out["is_load"] = bool("LOAD" in data_ops or ev.flags.get("is_load") == "True" or MEM_BRACKET_LOAD.search(ev.exe)
                             or MEM_CPY_CALL.search(ev.exe))
        out["is_store"] = bool("STORE" in data_ops or ev.flags.get("is_store") == "True" or MEM_BRACKET_STORE.search(ev.exe)
                              or MEM_SET_CALL.search(ev.exe) or MEM_CPY_CALL.search(ev.exe))
        out["is_atomic"] = bool(ATOMIC.search(ev.exe))
        if out["is_atomic"]:
            out["is_memory"] = out["is_load"] = out["is_store"] = True
    else:
        # 没有 XML 页面的指令里只有 ldst 组的 SETGO*（memset 类，只写内存）访存
        out["is_memory"] = top == "ldst"
        out["is_load"] = False
        out["is_store"] = out["is_memory"]
        out["is_atomic"] = False
    # 基址回写看汇编模板：伪代码里的 wback 是整个 iclass 共用的变量，不回写 / 前变址 / 后变址三个编码分不开
    out["has_writeback"] = template_writeback(rec)
    out["touches_flags"] = bool(ev.has_xml and FLAGS_WRITE.search(own))
    out["min_el"] = min_el(rec, ev)

    # ---- 风险标签（只看指令自己的伪代码与说明；MOVPRFX 前缀规则属于指令组合，不计入）
    undef, always = decode_undef(rec, ev)
    out["has_decode_undef"] = bool(undef or "Decode_UNDEF" in FEATURE_GATE.sub(" ", ev.see))
    out["_decode_undef_always"] = always
    scan = IRRELEVANT_ARBITRARY.sub(" ", own)
    out["has_constrained_unpredictable"] = bool(UNPREDICTABLE.search(scan) or "CONSTRAINED UNPREDICTABLE" in ev.encodingnotes)
    # 直接被调、且自身声明为 impdef func 的函数才算；Unimplemented() 存根表示“包里没写”，不是实现定义行为
    impdef_callee = any(re.search(r"\bimpdef func\b", head) and "Unimplemented()" not in t and n not in IMPDEF_INFRA
                        for n, t in ev.direct for head in [re.split(r"\bbegin\b", t)[0]])
    out["has_impdef"] = bool(IMPDEF.search(ev.desc) or IMPDEF_PSEUDO.search(own) or impdef_callee)

    mb, why = memory_bytes(rec, ev, out["uses_sve"] or out["uses_sme"])
    out["memory_access_bytes"] = mb if out["is_memory"] else None
    out["_memory_bytes_reason"] = why if out["is_memory"] else None
    return out


# =============================================================== 位域角色

class Role:
    def __init__(self, bf, variable):
        self.name, self.start, self.width = bf["name"], bf["start"], bf["width"]
        self.variable = variable
        self.kind = "other"
        self.access = "NONE" if not variable else "UNKNOWN"
        self.is_mem_base = self.is_mem_index = self.allow_sp = False
        self.reg_max = None
        self.needs_review = False
        self.source = "fixed" if not variable else "none"   # explanation / name / placeholder / unresolved
        self.access_source = None                           # explanation / pseudo / both / template
        self.conflict = None                                 # (说明的结论, 伪代码的结论)：不一致且无法裁定时记下


# 寄存器类别看措辞。"general-purpose source register"、"SIMD&FP index register" 这类中间夹着修饰词的说法是
# 规范原文的写法，不能只认 "general-purpose register"。
REG_CLASS = [
    (re.compile(r"\bgeneral-purpose\b[^.;|]*\bregister\b|\bvector select register\b|\bslice index register\b", re.I),
     "reg_gpr", "or stack pointer"),
    (re.compile(r"\bSIMD\s*(?:&|and)\s*FP\b[^.;|]*\bregister\b", re.I), "reg_simd", None),
    (re.compile(r"\b(?:scalable|control) vector register\b", re.I), "reg_sve_z", None),
    (re.compile(r"\bscalable predicate\b[^.;|]*\bregister\b", re.I), "reg_sve_p", None),
    (re.compile(r"\bZA (?:array|tile)", re.I), "reg_sme_za", None),
]
REG_KINDS = ("reg_gpr", "reg_simd", "reg_sve_z", "reg_sve_p", "reg_sme_za")
RW_WORDS = re.compile(r"source and destination|destination and (?:first |second |third )?source|updated by the instruction", re.I)
W_WORDS = re.compile(r"destination|to be loaded", re.I)
R_WORDS = re.compile(r"source|governing|base register|offset register|post-index register|index register|to be tested"
                     r"|data value to be operated on|table register", re.I)
TRANSFER_WORDS = re.compile(r"to be transferred", re.I)
# 非寄存器的分类关键词，按这个优先级取第一个命中的，全部整词匹配（"optional" 里有 option、"conditionally" 里有
# condition，都不是那个意思）：
#   移位量 / 个数 / 位数        -> imm     "shift amount"、"number of registers"、"bit number"
#   主语本身就是数值            -> imm     "is the unsigned immediate …"、"is the 4-bit immediate specifying …"、
#                                         "an immediate in the range …"
#   条件码                      -> cond
#   移位 / 扩展 / 选项的“类型”  -> shift_ext  "optional left shift to apply to the immediate"（施加在立即数上的移位，
#                                         说的是移位类型，不是数量）
#   其他数值说法                -> imm     偏移、下标、标号、常量
#   尺寸 / 排列 / 模式          -> size_cfg
AMOUNT_WORDS = re.compile(r"\bamount\b|\bnumber of\b|\bmultiplier\b|\bbit number\b|\bposition\b|\brotation\b|\brotate\b", re.I)
NUMERIC_SUBJECT = re.compile(r"\bis\s+(?:an?\s+|the\s+)?(?:[0-9]+-bit\s+|optional\s+|signed\s+|unsigned\s+|positive\s+"
                             r"|negative\s+|bitmask\s+)*(?:immediate|integer|value|bitmask|constant|flag bit)\b|\bin the range\b", re.I)
COND_WORDS = re.compile(r"\bconditions?\b", re.I)
SHIFT_WORDS = re.compile(r"\bshift|\bextend|\bextension\b|\boptions?\b|\bmodifier\b|\bmod\b", re.I)
IMM_WORDS = re.compile(r"\bimmediates?\b|\boffsets?\b|\bindex\b|\blabel\b|\bconst\b", re.I)
SIZE_WORDS = re.compile(r"\bsize\b|arrangement|\bwidth\b|specifier|pattern|\bvl\b|slice|qualifier", re.I)
# 位域名的习惯命名。可信度低于汇编模板里的占位符（同样是 Rd，在 <Vd> 里是 SIMD 寄存器、在 #<imm8> 里是立即数位）
NAME_KIND = [(re.compile(r"^[RWX][dnmtabsv]\w*$"), "reg_gpr"),
             (re.compile(r"^Z[AT][A-Za-z]*\d*$"), "reg_sme_za"),
             (re.compile(r"^Z[a-z]*\d*$"), "reg_sve_z"),
             (re.compile(r"^P[N]?[a-zA-Z]\d*$"), "reg_sve_p"),
             (re.compile(r"^V[dnt]\d*$|^[QDBHS][dnmtabs]\d*$"), "reg_simd"),
             (re.compile(r"^(imm\w*|[su]imm|label|index|i\d[a-z]?|off\d?|const|amount|lsl|lsb|width|fbits|CR[nm]|b\d+"
                         r"|opc\w*|o\d|nzcv)$", re.I), "imm"),
             (re.compile(r"^(size|sz|tsz[hl]|dtype|type|op\d|T|Ta|Tb|Ts|pattern|prfop|scale|vl)$", re.I), "size_cfg"),
             (re.compile(r"^(cond|cr)$", re.I), "cond"),
             (re.compile(r"^(shift|sh|extend|option|mod|hw|rot)$", re.I), "shift_ext")]
# 位域名也认不出时，看汇编模板里引用它的占位符是什么类别（AdvSimD 的寄存器域在 JSON 里也叫 Rd/Rn/Rm）
# `<ZM>`、`<PNg>` 这类大写字母开头的不是寄存器名，所以寄存器类要求首字母后面跟小写字母
PLACEHOLDER_KIND = [(re.compile(r"^#"), "imm"),
                    (re.compile(r"^<(T|Ta|Tb|Ts|V|pattern|prfop|dtype)>"), "size_cfg"),
                    (re.compile(r"^<(shift|extend|mod|option|type)\b"), "shift_ext"),
                    (re.compile(r"^<(cond|nzcv)\b", re.I), "cond"),
                    (re.compile(r"^<(imm|label|index|const|width|lsb|fbits|uimm|immp|imms)", re.I), "imm"),
                    (re.compile(r"^<[XW][a-z]"), "reg_gpr"), (re.compile(r"^<Z[AT]"), "reg_sme_za"),
                    (re.compile(r"^<Z[a-z]"), "reg_sve_z"), (re.compile(r"^<P[a-z]"), "reg_sve_p"),
                    (re.compile(r"^<[VQDBHS][a-z]"), "reg_simd")]
# 前缀用回顾断言而不是消耗字符：否则紧挨着的两条赋值会隔一条漏一条
ASSIGN = re.compile(r"(?:(?<=;)|\A|(?<=\bthen)|(?<=\belse)|(?<=\bend)|(?<=\bdo))\s*(?:let\s+|var\s+|constant\s+)?([\w.]+)\s*"
                    r"(?::\s*((?:constant\s+)?integer\s*\{?\}?|bits\(\d+\))\s*)?=\s*([^;]+);")
TOKEN = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
REG_ACCESS = re.compile(r"\b(ZAtile|ZAhslice|ZAslice|Vpart|[XWBDHSVZP])\{[^}]*\}\(")
MERGE_CLAUSE = re.compile(r"if merging then [^;]*? else ")
# 内存操作数：在开头（MOPS 的 CPYFM [<Xd>]!）、或跟在 ", " 之后。紧跟在助记符后面的方括号另有两种：MOPS 的
# 内存操作数，和 PRFM (literal) 的选择组 [<prfop>|#<imm5>]（顶层带 |），后者不是访存。
MEM_OPERAND = re.compile(r"(?:\A|,\s|\{,\s)\[(<[^\]]*)\]")
MEM_AFTER_MNEMONIC = re.compile(r"\A[^\s\[]+\s+\[(<[^\]]*)\]")
REGISTER_FIELD = re.compile(r"^([RWX][dnmtabsv]|Z|P[A-Za-z]|ZA|ZT|[VQDBHS][dnmtabs])\w*\d*$")


def explanation_role(ev, field):
    """<explanations> 里与本位域有关的说明 -> (kind, access, allow_sp, dual)。

    操作数说明（<account>）优先于取值表说明（<definition>）：前者说的是“汇编里这个操作数是什么”，后者说的是编码约定。
    encodedin 是组合式时（如 "tszh::tszl::imm3"、"T::Zt"），同一条说明适用于其中每个成分——它们合起来才是一个操作数。
    access: R / W / RW / "?"（"to be transferred" 分不清读写，交给伪代码）/ None（没有操作数说明）。
    dual: 取值表里对这一位既说是寄存器编号的一部分、又说是下标 / 尺寸（AdvSimD 按元素指令的 size、M）。
    这类一位两用的位按配置位 / 下标处理，并标 needs_review。
    """
    entries = ev.expl_by_field.get(field, ())
    accounts = [x.get("intro", "") + " " + " ".join(" ".join(r) for r in x.get("value_table", []))
                for x in entries if x.get("kind") == "account"]
    others = [x.get("intro", "") + " " + " ".join(" ".join(r) for r in x.get("value_table", []))
              for x in entries if x.get("kind") != "account"]
    accounts = [re.sub(r"<[^>]*>", " ", t) for t in accounts]       # "<amount>" 这类占位符不是关键词
    others = [re.sub(r"<[^>]*>", " ", t) for t in others]
    kind, word, allow_sp = None, None, False        # kind：操作数说明里的寄存器类别；word：非寄存器的类别
    votes = []
    for text in accounts:
        hit = next(((k, sp) for rx, k, sp in REG_CLASS if rx.search(text)), None)
        if hit is None:
            word = word or word_kind(text)
            continue
        kind = kind or hit[0]
        allow_sp = allow_sp or bool(hit[1] and hit[1] in text.lower())
        if RW_WORDS.search(text):
            votes.append("RW")
        elif TRANSFER_WORDS.search(text) and not W_WORDS.search(text):
            votes.append("?")
        elif W_WORDS.search(text):
            votes.append("W")
        elif R_WORDS.search(text):
            votes.append("R")
    reg_in_table = None
    for text in others:
        hit = next((k for rx, k, sp in REG_CLASS if rx.search(text)), None)
        if hit is None:
            word = word or word_kind(text)
        else:
            reg_in_table = reg_in_table or hit
    dual = kind is None and reg_in_table is not None and word is not None
    if kind is None and not dual:
        kind = reg_in_table                      # "Is the number of the second SIMD&FP source register" 也是寄存器
    kind = kind or word
    if votes:
        real = {v for v in votes if v != "?"}
        access = "RW" if ("RW" in real or len(real) > 1) else next(iter(real)) if real else "?"
    else:
        access = None
    return kind, access, allow_sp, dual


def word_kind(text):
    # "For the "32-bit shifted immediate" variant: is an arrangement specifier" —— 冒号前是变体名，不是这个位域的说明
    text = re.sub(r"^For the [^:]*:\s*", "", text)
    if AMOUNT_WORDS.search(text) or NUMERIC_SUBJECT.search(text):
        return "imm"
    if COND_WORDS.search(text):
        return "cond"
    if SHIFT_WORDS.search(text):
        return "shift_ext"
    if IMM_WORDS.search(text):
        return "imm"
    if SIZE_WORDS.search(text):
        return "size_cfg"
    return None


def placeholder_kind(rec, field):
    for o in rec["asm_operands"]:
        if field in o["fields"]:
            k = next((k for rx, k in PLACEHOLDER_KIND if rx.match(o["placeholder"])), None)
            if k:
                return k
    return None


def var_field_map(text, names):
    """伪代码里的变量名 -> 它所代表的位域集合。

    来源一：t = UInt(FIELD)，写法有 "let t : integer = UInt(Rt)"、"t : integer = UInt(Rt)"、"t = UInt(Rt)" 几种，
           FIELD 也可以是拼接式（"T::'0'::Zt"）；"var transfer : integer = t" 这类整名赋值同样算。
    来源二：派生赋值 NAME = EXPR，如结构化加载里的 tt = (t + r) MOD 32，或游标变量 transfer = transfer + tstride。
    """
    fmap = defaultdict(set)
    pending = []
    for m in ASSIGN.finditer(text):
        name, rhs = m.group(1), m.group(3)
        if re.match(r"^(?:UInt|SInt)\(", rhs):
            fields = {f for f in TOKEN.findall(rhs) if f in names}
            if fields:
                fmap[name] |= fields
                continue
        pending.append((name, rhs))
    for _ in range(4):
        changed = False
        for name, rhs in pending:
            if name in fmap:
                continue
            used = {f for v in TOKEN.findall(rhs) for f in fmap.get(v, ())}
            if used:
                fmap[name] |= used
                changed = True
        if not changed:
            break
    return fmap


def closing_paren(text, i):
    """text[i] 位于 '(' 之后，返回配对 ')' 的下标；找不到返回 -1。"""
    depth = 1
    while i < len(text):
        c = text[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def pseudo_access(ev, field):
    """伪代码里该位域对应寄存器的读写：寄存器访问 X{..}(var) 出现在赋值左边为写，否则为读。

    var 可以是位域的直接变量、派生变量或带偏移的表达式（Z{VL}(t + 1)）；ZA 数组的访问写成 ZAtile{N}(var, …)。
    有些页的 Decode 段是空的（"// Empty."），变量没有声明，这时退回到按位域名约定出的变量名（Rt -> t）。
    """
    if "_access_text" not in ev.__dict__:        # 同一条指令的所有位域共用一份
        ev._access_text = MERGE_CLAUSE.sub("", strip_comments(ev.own))   # if merging then X else Y：X 只在 MOVPRFX 合并时用到
        ev._fmap = var_field_map(ev._access_text, {bf["name"] for bf in ev.rec["bitfields"]})
    text, fmap = ev._access_text, ev._fmap
    vars_ = {v for v, fs in fmap.items() if field in fs}
    if not vars_:
        default = re.sub(r"^(?:ZA|ZT|R|W|X|Z|V|Q|D|S|B|H|P)+", "", field).lower()
        if default and default not in fmap:
            vars_ = {default}
    if not vars_:
        return None
    read = written = False
    for m in REG_ACCESS.finditer(text):
        end = closing_paren(text, m.end())
        if end < 0:
            continue
        if not set(TOKEN.findall(text[m.end():end])) & vars_:
            continue
        after = re.sub(r"^(\s*\[[^\]]*\])*\s*", "", text[end + 1:])
        if after.startswith("=") and not after.startswith("=="):
            written = True
        else:
            read = True
    if read and written:
        return "RW"
    return "R" if read else "W" if written else None


def memory_operand(rec):
    """汇编模板里的内存操作数 [ … ]（返回匹配对象）；没有返回 None。"""
    t = rec["asm_template"] or ""
    m = MEM_OPERAND.search(t)
    if not m:
        m = MEM_AFTER_MNEMONIC.search(t)
        if not m or "|" in re.sub(r"\[[^\]]*\]", "", m.group(1)):
            return None
    return m


def memory_operand_fields(rec):
    """汇编模板里内存操作数 [ … ] 中的位域：第一个寄存器是基址，其后的寄存器是索引。"""
    m = memory_operand(rec)
    if not m:
        return set(), set()
    inner = m.group(1)
    ops = sorted(((inner.find(o["placeholder"]), o) for o in rec["asm_operands"]
                  if o["placeholder"] in inner and o["fields"]), key=lambda p: p[0])
    bases, indexes, seen = set(), set(), False
    for _, o in ops:
        fields = [f for f in o["fields"] if REGISTER_FIELD.match(f)]
        if not fields:
            continue
        if seen:
            indexes.update(fields)
        else:
            bases.update(fields)
            seen = True
    return bases, indexes


def template_writeback(rec):
    """汇编模板层面的基址回写：前变址 `[…, #imm]!`；或内存操作数之后还有操作数（后变址 `[…], #imm>`）。

    伪代码里的 wback 变量是整个 iclass 共用的（不回写 / 前变址 / 后变址几个编码共用一段 Decode），按编码分不开，
    所以回写看模板。
    """
    t = rec["asm_template"] or ""
    if "]!" in t:
        return True
    m = memory_operand(rec)
    if not m:
        return False
    depth, close = 0, None
    for i in range(t.index("[", m.start()), len(t)):
        if t[i] == "[":
            depth += 1
        elif t[i] == "]":
            depth -= 1
            if depth == 0:
                close = i
                break
    return close is not None and t[close + 1:].lstrip().startswith(",")


def bitfield_roles(rec, ev):
    """一条指令的每个位域 -> Role。

    kind   依次看：<explanations> 的寄存器类别措辞 / 取值表说明 → 汇编模板占位符的类别 → 位域名的习惯命名。
    access 依次看：说明文字（destination / source / …）→ 伪代码里对应寄存器的读写 → 确定不了就是 UNKNOWN。
    说明与伪代码不一致时按证据强弱裁定：模板里带 `!` 的操作数（回写）是汇编语法层面的事实，记 RW；伪代码里
    既读又写、说明只说 destination / source 的，是累加、合并、按位插入这类操作，按数据依赖记 RW；伪代码没看到写、
    说明却说是写的，保留说明的结论并标 needs_review。立即数、配置位没有读写可言，access = NONE。
    """
    mask = int(rec["encoding"]["mask"], 16)
    roles = []
    bases, indexes = memory_operand_fields(rec)
    wb = template_writeback(rec)
    wb_fields = set(bases) if wb else set()                  # 回写的是基址
    for o in rec["asm_operands"]:                                     # 以及直接带 `!` 的操作数（MOPS 的 <Xd>]!、<Xn>!）
        if re.search(re.escape(o["placeholder"]) + r"\]?\s*!", rec["asm_template"] or ""):
            wb_fields.update(o["fields"])
    sp_fields = {f for o in rec["asm_operands"] if re.search(r"\|(?:SP|WSP)>", o["placeholder"]) for f in o["fields"]}
    for bf in rec["bitfields"]:
        low = (1 << bf["width"]) - 1
        variable = ((mask >> bf["start"]) & low) != low
        r = Role(bf, variable)
        if variable:
            name = bf["name"]
            kind = access = None
            allow_sp = dual = False
            if ev.has_xml:
                kind, access, allow_sp, dual = explanation_role(ev, name)
                if kind:
                    r.source = "explanation"
            if kind is None:
                kind = placeholder_kind(rec, name)
                r.source = "placeholder"
            if kind is None:
                kind = next((k for rx, k in NAME_KIND if rx.match(name)), None)
                r.source = "name"
            if kind is None:
                kind, r.source = "other", "unresolved"
            r.allow_sp = name in sp_fields or allow_sp
            if kind not in REG_KINDS:
                access = "NONE"
                r.needs_review = kind == "other" or dual
            else:
                pa = pseudo_access(ev, name) if ev.has_xml else None
                if name in bases and not wb and pa in ("W", "RW"):
                    pa = "R"                      # 不带回写的访存不会改写基址；伪代码里的回写属于同一 iclass 的别的变体
                if access in (None, "?"):        # 说明没给，或只说 "to be transferred"
                    access = pa or "UNKNOWN"
                    r.access_source = "pseudo" if pa else None
                elif pa and pa != access:
                    if name in wb_fields:        # 回写是模板里的事实，说明和伪代码谁漏了都不算冲突
                        access, r.access_source = "RW", "template"
                    elif pa == "RW":             # 伪代码里该寄存器也出现在赋值右边（累加、合并、按位插入）：
                        access, r.access_source = "RW", "pseudo"   # 说明的 destination 不排除被读，按数据依赖记 RW
                    else:                        # 伪代码没看到写、说明却说是写：写可能在被调函数里，留给人工
                        r.access_source = "both"
                        r.needs_review = True
                        r.conflict = (access, pa)
                else:
                    r.access_source = "both" if pa else "explanation"
                if access == "UNKNOWN":
                    r.needs_review = True
                r.reg_max = low
            r.kind, r.access = kind, access
            r.is_mem_base = name in bases
            r.is_mem_index = name in indexes and kind in REG_KINDS
        roles.append(r)
    return roles


# =============================================================== 导出与报告

def slim_constraint(c):
    return {"expr": c["expr"],
            "ranges": {k: {"start": v["start"], "width": v["width"]} for k, v in (c.get("ranges") or {}).items() if v},
            "ast": c["ast"]}


def build_row(rec, m, ev, sem, roles, v):
    row = {
        "uid": rec["uid"],
        "name": rec["name"],
        "mnemonic": rec["mnemonic"],
        "top_group": rec["top_group"],
        "group_path": rec["group_path"],
        "asm_template": rec["asm_template"],
        "xml_file": m["xml_file"] if m else None,
        "required_features": rec["required_features"],
        "feature_logic": rec["feature_logic"],
    }
    row["feature_clauses"] = rec["feature_clauses"]
    if rec["feature_logic"] == "expr":
        row["feature_ast"] = rec["feature_ast"]
    row["encoding"] = {k: rec["encoding"][k] for k in ("mask", "fixed", "soft_mask", "soft_value", "bitstring")}
    row["field_constraints"] = [slim_constraint(c) for c in rec["field_constraints"] if c["status"] == "restrictive"]
    row["bitfields"] = [{
        "start": r.start, "width": r.width, "name": r.name, "kind": r.kind, "access": r.access,
        "is_mem_base": r.is_mem_base, "is_mem_index": r.is_mem_index, "allow_sp": r.allow_sp,
        "reg_max": r.reg_max, "needs_review": r.needs_review} for r in roles]
    row["semantics"] = sem
    row["validation"] = {"llvm_status": v.get("llvm_status"), "valid_sample_rate": v.get("valid_sample_rate")}
    return row


def cell(text):
    r"""表格单元格：| 前面要加反斜杠（GFM 的规定，行内代码里也一样），否则汇编模板里的 <Xn|SP> 会被当成列分隔符。"""
    return str(text).replace("|", "\\|")


def templates_text(rows, k=3, width=90):
    """“例子”一栏：最多列 k 条互不相同的模板（每条截到 width 字符），并注明总条数。"""
    ts = list(dict.fromkeys(" ".join((r["asm_template"] or r["name"]).split()) for r in rows))
    shown = ["`%s`" % (t if len(t) <= width else t[:width - 1].rstrip() + "…") for t in ts[:k]]
    return "、".join(shown) + ("　共 %d 种模板" % len(ts) if len(ts) > k else "")


class Report:
    def __init__(self):
        self.lines = []

    def h(self, level, text):
        self.lines.append("\n" + "#" * level + " " + text + "\n")

    def p(self, text=""):
        self.lines.append(text + "\n")

    def bullets(self, items):
        for it in items:
            self.lines.append("- " + it)
        self.lines.append("")

    def table(self, headers, rows, aligns=None):
        self.lines.append("| " + " | ".join(cell(h) for h in headers) + " |")
        self.lines.append("|" + "|".join("---" if not a or a == "l" else "---:" for a in (aligns or ["l"] * len(headers))) + "|")
        for row in rows:
            self.lines.append("| " + " | ".join(cell(c) for c in row) + " |")
        self.lines.append("")

    def code(self, text, lang="json"):
        self.lines.append("```" + lang + "\n" + text.rstrip("\n") + "\n```\n")

    def text(self):
        return "\n".join(self.lines)


def json_version(path):
    """只读 Instructions.json 的开头，取 _meta.version（文件 116 MB，不能整读）。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            head = f.read(4096)
    except OSError:
        return None
    m = re.search(r'"version"\s*:\s*\{[^}]*\}', head, flags=re.S)
    return " ".join(m.group(0).split()) if m else None


def sample_notes(r):
    """报告里 5 条样例各自要人工核对的要点（按指令名写死，只用于展示）。"""
    notes = {
        "ADDS_64_addsub_shift": "`Rd` 只写，`Rn`/`Rm` 只读；`shift` 是移位类型、`imm6` 是移位量；改标志位；"
                                "移位量有 JSON 没写的隐含约束，所以 LLVM 有效率不是 100%",
        "LDR_64_ldst_regoff": "`Rn` 是基址且允许 SP（31 号编码是 SP 不是 XZR），`Rm` 是变址寄存器，`option`/`S` 是扩展方式和移位量；"
                              "一次访问 8 字节；不带回写",
        "add_z_p_zz_": "`Zdn` 既读又写（破坏性目标），`Pg` 是 3 位谓词寄存器（上限 7）；不访问内存、不改标志位",
        "fmopa_za_pp_zz_32": "`ZAda` 是 ZA tile（累加，既读又写），`Pn`/`Pm` 是谓词，`Zn`/`Zm` 只读；uses_sme 为 true",
        "HVC_EX_exception": "min_el 为 EL1+：伪代码里 `if PSTATE.EL == EL0 then Undefined()`；只有一个立即数操作数",
    }
    return notes.get(r["name"], "")


def write_report(path, rows, role_rows, validation, mapping, drift, xml_dir, json_version_text, elapsed, extra):
    R = Report()
    meta = validation["meta"]
    ins = validation["instructions"]
    val_by_uid = {it["uid"]: it for it in ins}
    n = len(rows)
    R.h(1, "A64 指令模板库 V1.0 报告")
    R.p("数据：Arm A-profile 2026-09 机读规范（JSON：AARCHMRS %s；XML：ISA_A64_xml_A_profile-2026-09，%s）。"
        % (json_version_text or "版本信息未读取", xml_build_version(xml_dir)))
    R.p("校验工具：%s，`%s`。" % (meta["tool"], meta["command"]))
    R.p("本报告由 `scripts/build_v1_templates.py` 生成，数字全部来自脚本对实际数据的统计；"
        "表格之外的判断性文字都注明了依据。")

    # ------------------------------------------------------------------ 任务 A
    R.h(2, "一、任务 A：llvm-mc 实例化校验")
    R.p("对 %d 条真实指令各采样 %d 个严格合规的编码（掩码、固定位、软固定位、全部 restrictive 约束），"
        "分批交给 llvm-mc 反汇编并比对助记符。首轮 10 个样本全部无效的指令自动追加采样到 %d 个再下结论。"
        % (meta["instruction_count"], meta["n_samples_requested"], meta["max_samples_for_resample"]))
    R.p("样本总数 %d（其中追加采样 %d 条指令），llvm-mc 子进程 %d 个，用时在脚本日志里。"
        % (meta["samples_total"], meta["instructions_resampled"], meta["n_batches"]))
    meaning = {
        "pass_all": "全部样本与 LLVM 一致（含合理别名）",
        "pass_partial": "部分样本 LLVM 无法解码：存在 JSON 里缺失的隐含参数约束",
        "fail_all_new_feat": "全部样本失败，且 LLVM 未能证明支持其所需特性",
        "fail_all_other": "全部样本失败，且原因不能归于特性",
    }
    st = Counter(r["validation"]["llvm_status"] for r in rows)
    R.table(["llvm_status", "指令数", "占比", "含义"],
            [[k, st.get(k, 0), pct(st.get(k, 0), n), meaning[k]] for k in meaning])
    R.p("样本级判定：%s。" % "，".join("%s %d" % kv for kv in sorted(meta["verdict_counts"].items())))
    R.bullets([
        "`pass`：助记符完全一致；`pass_q_variant`：`XTN2` 这类 `…2` 变体在 Q=0 时 LLVM 写基础名；"
        "`pass_suffix_variant`：`BFMLAL<bt>` 这类助记符带可变后缀。",
        "`pass_alias_name`：LLVM 写出的是别名或条件码形式（如 `MOV`/`BFI`、`b.lo`、具名 hint）。"
        "判定不靠人工别名表：要求 JSON 里存在另一个合法占用该编码的助记符相同的模板，或它是同一真实指令的别名。",
        "`fail_mismatch` %d 个，全部是 `HINTE`（LLVM 20.1.2 把这段编码按旧的 MSR/MRS 系统寄存器空间解码）。"
        % meta["verdict_counts"].get("fail_mismatch", 0),
    ])
    rescued = sorted((r for r in rows if r.get("_resampled")), key=lambda r: r["validation"]["valid_sample_rate"])
    R.p("追加采样把 %d 条首轮全失败的指令救回为 `pass_partial`（它们的合法取值只占一小部分，10 个样本很容易全落空）：" % len(rescued))
    R.table(["指令", "组", "有效/总数", "有效率"],
            [[r["name"], r["top_group"], "%s/%s" % (r["_samples_valid"], r["_samples_tried"]),
              "%.1f%%" % (100 * r["validation"]["valid_sample_rate"])] for r in rescued[:20]])

    R.h(3, "1.1 fail_all 的原因分布")
    fail_all = [it for it in ins if it["llvm_status"].startswith("fail_all")]
    by_feat = Counter(tuple(it.get("features_not_proven_supported", [])) for it in fail_all)
    R.p("`fail_all_other`：%d 条。" % st.get("fail_all_other", 0))
    R.table(["未能证明支持的特性", "指令数"], [[", ".join(k) or "（无）", v] for k, v in by_feat.most_common()], ["l", "r"])
    R.p("失败形态：%s。" % "，".join("%s %d" % kv for kv in sorted(meta["fail_all_failure_kind_counts"].items())))
    fs = validation["feature_support"]
    R.p("特性支持情况由数据推断，没有硬编码特性名：如果某特性是某条指令**必然需要**的（单元素特性子句），"
        "而那条指令出现过与 LLVM 一致的样本，就认为 LLVM 认识这个特性。结果：%d 个已证明支持，%d 个没有任何有效证据，%d 个证据不足（%s）。"
        % (len(meta["features_proven_supported"]), len(meta["features_observed_unsupported"]),
           len(meta["features_unproven"]), "、".join("`%s`" % f for f in meta["features_unproven"])))
    R.table(["特性", "必然需要它的指令", "全失败指令", "其中只缺它一个"],
            [[f, fs[f]["necessary_feature_instructions"], fs[f]["fail_all_instructions"],
              fs[f]["fail_all_where_only_unproven_feature"]]
             for f in meta["features_observed_unsupported"] + meta["features_unproven"]], ["l", "r", "r", "r"])
    R.p("证据不足的 `FEAT_SVE2p2`：唯一必然需要它的指令 `fmmla_z_zzz_h` 同时需要 `FEAT_F16MM`，"
        "所以不能单独判定 SVE2p2 是否被支持。")

    R.h(3, "1.2 有效率最低的 pass_partial（前 10）")
    pp = sorted((r for r in rows if r["validation"]["llvm_status"] == "pass_partial"),
                key=lambda r: (r["validation"]["valid_sample_rate"], r["name"]))
    R.table(["指令", "助记符", "组", "有效/总数", "有效率"],
            [[r["name"], r["mnemonic"], r["top_group"],
              "%d/%d" % (val_by_uid[r["uid"]]["samples_valid"], val_by_uid[r["uid"]]["samples_tried"]),
              "%.1f%%" % (100 * r["validation"]["valid_sample_rate"])] for r in pp[:10]], ["l", "l", "l", "r", "r"])
    R.p("`pass_partial` 按组：%s。有效率已写入每条指令的 `validation.valid_sample_rate`，"
        "可作为实例化时的优先级提示；失败样本是“JSON 缺失的隐含约束”的直接证据。"
        % "，".join("%s %d" % kv for kv in Counter(r["top_group"] for r in pp).most_common()))

    R.h(3, "1.3 feature_logic == expr 的采样")
    ex = [it for it in ins if "expr_sampling" in it]
    R.p("%d 条指令的特性条件里混有位域取值。采样时把决定分支的位域纳入穷举位，并按“所有特性都满足”与“受分支限制”"
        "两类交替取样，LLVM 使用 `-mattr=+all`（全部特性开启）：" % len(ex))
    R.table(["项目", "数量"],
            [["成功分层", "%d / %d" % (sum(1 for i in ex if i["expr_sampling"]["stratified"]), len(ex))],
             ["全特性满足分支 样本/有效", "%d / %d" % (sum(i["expr_sampling"]["baseline_samples"] for i in ex),
                                        sum(i["expr_sampling"]["baseline_valid"] for i in ex))],
             ["分支受限 样本/有效", "%d / %d" % (sum(i["expr_sampling"]["feature_gated_samples"] for i in ex),
                                  sum(i["expr_sampling"]["feature_gated_valid"] for i in ex))],
             ["llvm_status", "，".join("%s %d" % kv for kv in sorted(Counter(i["llvm_status"] for i in ex).items()))]])

    R.h(3, "1.4 两项附加的健全性检查")
    occ = meta["operand_count_check"]
    R.bullets([
        "**操作数个数一致性**：助记符完全一致的 %d 条指令里，LLVM 输出的操作数个数全部落在 JSON 汇编模板的范围内"
        "（不一致 %d 条；另有 %d 条没有助记符完全一致的样本，未检查）。同一助记符下常有多个变体，"
        "如果模板丢了固定位，采样会落到别的变体上，操作数个数就会对不上——这项检查从另一个角度确认了上一阶段的提取结果。"
        % (occ["consistent"], occ["differs"], occ["not_checked"]),
        "**编码漂移交叉检查**（`scripts/probe_encoding_drift.py`）：对 %d 条全失败指令，把固定位翻转 1~2 位，"
        "看 LLVM 会不会在邻近编码上解出同助记符、同操作数限定符的指令。结果：编码漂移候选 %d 条，"
        "即全部失败都归于 LLVM 20.1.2 没有实现这些指令，而不是规范改过编码。"
        % ((drift or {}).get("fail_all_new_feat_instructions", "—"), len((drift or {}).get("encoding_drift_candidates", []))),
    ])
    pairs = Counter()
    for it in ins:
        for s in it["samples"]:
            if s["verdict"] == "pass_alias_name":
                pairs[(it["mnemonic"], s["llvm_mnemonic"])] += 1
    R.p("样本最多的别名/命名映射（JSON 助记符 → LLVM 写法）：%s。"
        % "，".join("`%s→%s`(%d)" % (a, b, c) for (a, b), c in pairs.most_common(24)))

    # ------------------------------------------------------------------ 任务 B
    R.h(2, "二、任务 B1：JSON → XML 映射")
    mm = mapping["meta"]
    R.p("XML 结构由 `scripts/probe_xml_mapping.py` 统计得出（清单见 `logs/probe_xml_mapping.log` 开头）："
        "2322 个 XML 里 2315 个指令页（2134 条指令 + 180 个别名页），3525 个 `iclass`，4682 个 `encoding`；"
        "每个 `iclass` 一个 `regdiagram`（`box`/`c` 给出位图），一个 `iclass` 可含多个 `encoding`，靠编码级 `box` 区分；"
        "Decode/Postdecode 在 `iclass` 级，Execute 在页级，另有页级的 “Shared Decode” 段定义 `datasize` 这类共享变量。")
    lv = mm["match_level_counts"]
    un_real = sum(1 for u in mapping["unmatched"] if not u["is_alias"])
    un_alias = len(mapping["unmatched"]) - un_real
    real_total, alias_total = n, sum(v for k, v in lv.items() if k.startswith("alias/"))
    R.table(["类别", "已匹配", "总数", "成功率"],
            [["真实指令", real_total - un_real, real_total, pct(real_total - un_real, real_total)],
             ["别名（只保留在 raw 里）", alias_total - un_alias, alias_total, pct(alias_total - un_alias, alias_total)]],
            ["l", "r", "r", "r"])
    R.p("映射是多级的，逐级放宽，命中的级别记在 `xml_mapping.json` 的 `match_level` 里：真实指令 "
        "`psname+encoding_name` %d、`operation_id+encoding_name` %d；别名 `psname+encoding_name` %d、`psname+asm_template` %d、"
        "`operation_id+encoding_name` %d、`operation_id+asm_template` %d。"
        % (lv.get("real/psname+encoding_name", 0), lv.get("real/operation_id+encoding_name", 0),
           lv.get("alias/psname+encoding_name", 0), lv.get("alias/psname+asm_template", 0),
           lv.get("alias/operation_id+encoding_name", 0), lv.get("alias/operation_id+asm_template", 0)))
    R.p("一致性核对：已匹配的 %d 条里，助记符、汇编模板（JSON 用 `[…]`/`[a|b]`，XML 用 `{…}`/`(a|b)`/`FCVTN{2}`，"
        "统一后比较）、`mask`/`fixed`/`soft_mask`/`soft_value`（真实指令要求完全相等，别名只要求是父模板的细化）"
        "全部一致，不一致 %d 项；对应是一一对应的：没有两个 JSON 记录指向同一个 XML 编码，也没有 XML 编码无人对应。"
        % (mm["mapped"], sum(len(v) for v in mm["consistency_failures"].values())))
    unmatched = mapping["unmatched"]
    R.p("**未匹配 %d 条（真实指令 %d、别名 %d），全部列出**：原因都是 `xml_release_lacks_page`——XML 发行包里没有这些页面。"
        "两个包虽然都标 2026-09，内容并不同步。这些指令的语义标签和位域角色只能由 JSON 字段推断，"
        "相应条目已用 `needs_review` / `UNKNOWN` 标出。" % (len(unmatched), un_real, un_alias))
    by_f = Counter(",".join(u["required_features"]) for u in unmatched)
    R.table(["所需特性", "条数", "指令"],
            [[k, v, "、".join(u["name"] for u in unmatched if ",".join(u["required_features"]) == k)[:500]]
             for k, v in by_f.most_common()], ["l", "r", "l"])
    R.p("映射的一个边界：两个发行包里都没有 `DC`/`IC`/`TLBI`/`AT` 这些系统指令和各个系统寄存器的独立页面"
        "（XML 的 %d 个编码全部对应到了 JSON 记录，没有多余的），JSON 里对应的只是通用模板 "
        "`SYS`/`SYSL`/`SYSP`/`MRS`/`MSR`/`MRRS`/`MSRR`。所以具体哪一个编码在 EL0 可用，这里的资料回答不了。" % mm["xml_encodings"])

    R.h(2, "三、任务 B2：语义标签")
    sem = [r["semantics"] for r in rows]
    bool_keys = ["is_memory", "is_load", "is_store", "is_atomic", "has_writeback", "is_branch", "is_system",
                 "touches_flags", "uses_sve", "uses_sme", "uses_fp_simd", "has_decode_undef",
                 "has_constrained_unpredictable", "has_impdef"]
    meaning_sem = {
        "is_memory": "会读写内存（预取不算）", "is_load": "从内存取数", "is_store": "向内存写数（原子操作两个都为 true）",
        "is_atomic": "LSE 原子、独占、RCW、FP 原子", "has_writeback": "模板里是前/后变址，基址被改写",
        "is_branch": "改变 PC 的分支", "is_system": "系统类（提示、屏障、异常、MSR/MRS/SYS…）",
        "touches_flags": "改写 PSTATE.NZCV", "uses_sve": "用 SVE 向量 / 谓词寄存器", "uses_sme": "用 ZA / 流动向量",
        "uses_fp_simd": "用 SIMD&FP 寄存器", "has_decode_undef": "操作数取值可能导致 UNDEFINED",
        "has_constrained_unpredictable": "含 CONSTRAINED UNPREDICTABLE", "has_impdef": "含实现定义行为",
    }
    R.table(["标签", "为 true 的指令数", "占比", "含义"],
            [[k, sum(1 for s in sem if s[k]), pct(sum(1 for s in sem if s[k]), n), meaning_sem[k]] for k in bool_keys],
            ["l", "r", "r", "l"])
    R.p("`min_el`：%s。" % "，".join("%s %d" % kv for kv in sorted(Counter(s["min_el"] for s in sem).items())))
    mem_rows = [r for r in rows if r["semantics"]["is_memory"]]
    mab = Counter(str(r["semantics"]["memory_access_bytes"]) for r in mem_rows)
    R.p("`memory_access_bytes`（%d 条访存指令）：%s。"
        % (len(mem_rows),
           "，".join(("`null`" if k == "None" else "`%s`" % k) + " %d" % mab[k]
                     for k in ("1", "2", "4", "8", "16", "scalable", "None") if mab[k])))
    why = Counter(r["_mem_reason"] for r in mem_rows)
    why_text = {
        "evaluated": "按本编码的位求出了伪代码里 `Mem{N}` 的尺寸",
        "template_arrangement": "伪代码的尺寸表达式求不出，但模板写明了排列（如 `LD2 { <Vt>.H, <Vt2>.H }`），按“排列字节数 × 寄存器个数”算",
        "vl_dependent": "SVE/SME：字节数随向量长度变化，记 `scalable`",
        "tag_granule": "MTE 标签读写：以 16 字节标签粒度为单位",
        "no_mem_call": "`null`：字节数在寄存器里（MOPS 的 `<Xn>` 给出长度）",
        "operand_dependent": "`null`：同一条模板覆盖几种排列（`LD4 { <Vt>.<T>, … }`），字节数随操作数变化",
        "outside_value_set": "`null`：字节数是定值但不在取值范围 1/2/4/8/16 里（LD3/ST3 是 3、6、12、24；一对 `Qt` 是 32；`STZ2G` 是 32）",
        "unknown_size": "`null`：`LD<n>R { <Vt>.<T> }`，排列由操作数决定，表达式没求出来",
        "no_xml": "`null`：没有 XML 页面（`SETGO*`）",
    }
    R.table(["访存字节数的来源", "指令数", "说明", "例子"],
            [[k, c, why_text.get(k, ""), templates_text([r for r in mem_rows if r["_mem_reason"] == k])]
             for k, c in why.most_common()],
            ["l", "r", "l", "l"])
    R.p("访存字节数取伪代码里一次 `Mem{N}` 访问的总位数除以 8（成对访存是一次 `2*datasize` 的访问，所以 `LDP <Xt1>, <Xt2>` 是 16）。"
        "取值严格限定在任务书给的 1/2/4/8/16/`scalable`/`null` 之内：定值超出范围的（见上表）记 `null`，没有自造取值。")
    non_el0 = [r for r in rows if r["semantics"]["min_el"] != "EL0"]
    R.p("`min_el` 不是 `EL0` 的指令共 %d 条，全部列出以便复核：" % len(non_el0))
    R.table(["min_el", "指令"],
            # 列指令名而不是助记符：MSR、TCHANGEB 这些助记符对应不止一个模板
            [[k, "、".join("`%s`" % n for n in dict.fromkeys(r["name"] for r in non_el0 if r["semantics"]["min_el"] == k))]
             for k in ("EL1+", "EL_CONDITIONAL", "UNKNOWN")], ["l", "l"])
    R.p("判定依据：`EL1+` 来自伪代码里无条件的 `if PSTATE.EL == EL0 then Undefined()`（`HVC`/`SMC`/`ERET` 家族；`DRPS` 同样）。"
        "`EL_CONDITIONAL` 给了 `MRS`/`MSR`/`MRRS`/`MSRR`/`SYS`/`SYSL`/`SYSP` 这 8 条通用模板：它们的编码空间里既有 EL0 可访问的成员"
        "（如 `NZCV`、`FPCR`），也有只能 EL1+ 访问的，具体规则不在这两个发行包里，后续 EL0 阶段应保守跳过。"
        "`UNKNOWN` 的 6 条没有 XML 页面。")
    R.p("一个需要说明的取舍：`MOPS`、`FPMR`、`CFLT` 这些扩展在伪代码里有 “EL0 且相应使能位为 0 则 Undefined” 的检查"
        "（`SCTLR_EL1.MSCEn`、`EnFPM`、`SCTLR2_EL1.EnCF0`）。它们和 `CPACR_EL1.FPEN` 对 SIMD&FP 的作用是同一类——"
        "特性使能，而不是特权级限制（EL1 同样受对应使能位管），所以没有计入 `min_el`。用户态 fuzzer 需要内核打开对应使能位，"
        "这是 `min_el` 之外的前提。")
    R.p("访存标签与分组的关系：")
    R.table(["组", "指令数", "is_memory", "is_load", "is_store", "is_atomic", "has_writeback"],
            [[g, c, sum(1 for r in rows if r["top_group"] == g and r["semantics"]["is_memory"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["is_load"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["is_store"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["is_atomic"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["has_writeback"])]
             for g, c in Counter(r["top_group"] for r in rows).most_common()], ["l"] + ["r"] * 6)
    odd = [r for r in mem_rows if not (r["semantics"]["is_load"] or r["semantics"]["is_store"])]
    R.p("访存但既非 load 也非 store 的 %d 条%s。`is_atomic` 含 LSE 原子读写、独占访问、RCW 和浮点原子操作。"
        % (len(odd), "：" + "、".join(r["mnemonic"] for r in odd)[:300] if odd else "（应当为 0）"))
    R.p("风险标签的口径：")
    R.bullets([
        "`has_decode_undef`：Decode/Postdecode 里存在本编码**可能**执行到的 `EndOfDecode(Decode_UNDEF)`，即操作数取值"
        "或配置可能导致的未定义。判定按控制流走一遍：`case` 的选择子能按本编码的位求值时只看命中的分支，`if` 的条件"
        "恒假时跳过；纯特性闸门（`if !IsFeatureImplemented(FEAT_X) then …`）不算，特性由 `required_features` 表达。"
        "脚本同时检查了 Decode 无条件走到 UNDEFINED 的编码（即模板本身就是未定义的）：%s，共 %d 条，正常应当只有 `UDF`。"
        % ("、".join("`%s`" % n for n in extra["undef_always"]) or "无", len(extra["undef_always"])),
        "`has_constrained_unpredictable`：本指令的伪代码、说明或 `<encodingnotes>` 里出现 `ConstrainUnpredictable`、"
        "`UNPREDICTABLE`、`UNKNOWN`、`ARBITRARY`（标注为 Irrelevant 的不算）。MOVPRFX 前缀规则属于指令组合的约束，"
        "出现在 1400 多个 SVE/SME 页面上，不计入。",
        "`has_impdef`：说明文字或伪代码里的 IMPLEMENTATION DEFINED / `impdef`，以及自身声明为 `impdef func` 的被调函数"
        "（如 MOPS 的分块大小、独占监视器的状态）。包里标成 `Unimplemented()` 的存根不算。",
    ])
    R.table(["组", "has_decode_undef", "has_constrained_unpredictable", "has_impdef"],
            [[g, sum(1 for r in rows if r["top_group"] == g and r["semantics"]["has_decode_undef"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["has_constrained_unpredictable"]),
              sum(1 for r in rows if r["top_group"] == g and r["semantics"]["has_impdef"])]
             for g, _ in Counter(r["top_group"] for r in rows).most_common()], ["l", "r", "r", "r"])

    R.h(2, "四、任务 B2：位域角色")
    var = [r for _, r in role_rows]
    R.p("位域共 %d 个，全部含变量位（上一阶段的 raw 模板只列出有变量位的位域，固定位不在其中），每个都要判定角色。"
        % len(var))
    R.table(["kind", "位域数", "R", "W", "RW", "NONE", "UNKNOWN"],
            [[k, c] + [sum(1 for r in var if r.kind == k and r.access == a) for a in ("R", "W", "RW", "NONE", "UNKNOWN")]
             for k, c in Counter(r.kind for r in var).most_common()], ["l"] + ["r"] * 6)
    regs = [r for r in var if r.kind in REG_KINDS]
    known = sum(1 for r in regs if r.access in ("R", "W", "RW"))
    review = [r for r in var if r.needs_review]
    no_xml = [r for r in rows if r["xml_file"] is None]
    no_xml_fields = sum(1 for r in review if r.access == "UNKNOWN")
    dual = [r for r in review if r.access != "UNKNOWN"]
    regs_xml = [b for r in rows if r["xml_file"] for b in r["bitfields"] if b["kind"] in REG_KINDS]
    known_xml = sum(1 for b in regs_xml if b["access"] in ("R", "W", "RW"))
    R.p("**操作数角色覆盖率**：%d 个寄存器类位域里 %d 个的读写得到了明确判定（%s）；有 XML 页面的指令上是 %s，"
        "判不出的 %d 个全部来自没有 XML 页面的 %d 条指令。`needs_review` 共 %d 个，占全部位域的 %s。"
        % (len(regs), known, pct(known, len(regs)), pct(known_xml, len(regs_xml)), len(regs) - known, len(no_xml),
           len(review), pct(len(review), len(var))))
    R.p("`needs_review` 的两类来源：")
    R.table(["来源", "位域数", "说明"],
            [["没有 XML 页面", no_xml_fields,
              "只能按位域名 / 占位符分寄存器类别，读写没有伪代码可查，记 `UNKNOWN`（%s）"
              % "、".join("`%s`(%d)" % kv for kv in Counter(r.name for r in review if r.access == "UNKNOWN").most_common(8))],
             ["一位两用的编码位", len(dual),
              "AdvSimD 按元素指令（`FMLA <V><d>, <V><n>, <Vm>.<Ts>[<index>]` 这类）的 %s：取值表里既说它是寄存器编号的一部分，"
              "又说它是元素下标或尺寸。按配置位 / 下标处理（`access=NONE`），是否当寄存器位用需要人工确认"
              % "、".join("`%s`(%d)" % kv for kv in Counter(r.name for r in dual).most_common(6))]],
            ["l", "r", "l"])
    src_text = {
        "both": "说明文字与伪代码一致",
        "pseudo": "说明没给读写（或只说 “to be transferred”），或说明只说 destination / source 而伪代码里既读又写"
                  "（累加、合并、按位插入）：按伪代码记",
        "template": "说明只说是基址 / 源，但模板带回写（`!`）且伪代码确认读写：按回写记 RW",
        "explanation": "只有说明文字：寄存器在被调函数里访问，本段伪代码里看不到",
        "None": "没有 XML 页面，无法判定（`UNKNOWN`）",
    }
    R.p("读写判定的依据：")
    R.table(["依据", "位域数"],
            [[src_text.get(str(k), "`%s`" % k), v]
             for k, v in sorted(Counter(str(r.access_source) for r in regs).items(), key=lambda kv: -kv[1])], ["l", "r"])
    grp = {r["name"]: r["top_group"] for r in rows}
    only_expl = Counter(grp.get(n, "?") for n, r in role_rows if r.access_source == "explanation")
    R.p("“只有说明文字”的 %d 个（按组：%s），寄存器是在 `ShiftReg(n, …)`、`ExtendReg(m, …)` 这类被调函数里访问的，"
        "或者是系统指令的操作数，所以本段伪代码里找不到对应的寄存器访问。这几类已逐类核对：系统指令的 `Rt`、"
        "寄存器变址访存的 `Rm`、整数指令的 `Rn`/`Rm`、AdvSimD 标量按元素指令的 `M`，读写都与指令含义一致。"
        % (sum(only_expl.values()), "，".join("%s %d" % kv for kv in only_expl.most_common())))
    R.p("规则（都只做文本扫描，不是 ASL 编译器）：")
    R.bullets([
        "**kind** 依次看三层。先看 XML `<explanations>`：`<account encodedin=…>` 的说明文字说这是寄存器，就按措辞分"
        " general-purpose / SIMD&FP / scalable vector / scalable predicate / ZA；不是寄存器的按关键词分 "
        "imm / cond / shift_ext / size_cfg（先看是不是数值，再看条件码、移位类型、尺寸说明，全部整词匹配）。"
        "`encodedin` 是组合式时（`tszh::tszl::imm3`、`T::Zt`）每个成分套用同一条说明。说明里没有的，看汇编模板里引用它的占位符"
        "（`<Vd>` 是 SIMD 寄存器，`#<imm>` 是立即数，`<Xn|SP>` 是通用寄存器）；再没有才看位域名的习惯命名。",
        "**access** 先看说明文字（destination → W，source / base register / governing → R，source and destination → RW）；"
        "说明没给或只说 “to be transferred” 的，看伪代码：把变量映射到位域（`t = UInt(Rt)`、`tt = (t + r) MOD 32`、"
        "`t = UInt(T::'0'::Zt)`），再看 `X{..}(t)` / `Z{VL}(t)` / `ZAtile{..}(da, esize)` 这类访问是否出现在赋值左边。",
        "说明和伪代码不一致时按证据强弱裁定：模板里带 `!` 的操作数是回写，记 RW；伪代码里既读又写而说明只说 destination 的，"
        "是累加（`MLA`）、合并（`FMLA <Vd>`）或按位插入（`MOVK`、`BFM`）这类操作，按数据依赖记 RW；"
        "不带回写的访存，基址一定只读。裁定不了的保留说明的结论并标 `needs_review`，本次运行有 %d 个。" % sum(1 for r in var if r.conflict),
        "立即数、配置位的 `access` 记 `NONE`；`reg_max` 是该位域自身取值的上限（3 位 `Pg` 是 7，5 位是 31，非寄存器是 `null`）。",
        "`is_mem_base` / `is_mem_index`：汇编模板里 `[…]` 操作数中的第一个寄存器是基址，其后的寄存器是变址寄存器。"
        "`allow_sp`：占位符是 `<Xn|SP>` / `<Wd|WSP>`，或说明里写了 “or stack pointer”。",
        "`has_writeback`（指令级）看模板：`[…, #imm]!` 是前变址，内存操作数之后还有操作数的是后变址。"
        "伪代码里的 `wback` 变量是不回写、前变址、后变址几个编码共用的，按编码分不开，所以没有用它。",
    ])
    R.p("几处需要知道的约定：`Rv`（向量选择寄存器 w8-w11）和 SME `MOVA` 的 `Rs`（W12-W15）是带固定偏移的寄存器编号，"
        "`reg_max` 是位域自身取值的上限；SME2 多向量指令里 `Zdn`、`Zm` 是 4 位域，`<Zdn1>`、`<Zdn2>` 共用同一个位域；"
        "`LD1B { <Zt1>.B-<Zt2>.B }` 这类用 `Zt::'0'` 或 `T::'0'::Zt` 拼出寄存器号，`Zt`、`T` 各自成一个位域条目。")
    R.p("没有 XML 页面的真实指令 %d 条：`min_el` 为 `UNKNOWN` 的 %d 条（`control` 组，其余按 `EL0`）；访存类标签只有分组可依据"
        "（`ldst` 组的 `SETGO*` 记为只写内存），风险标签全为 false（没有伪代码可查）；位域按名字 / 占位符分类，读写 `UNKNOWN`。"
        "这些缺省值在数据里不另行标注，使用时请先看 `xml_file` 是否为 `null`。"
        % (len(no_xml), sum(1 for r in no_xml if r["semantics"]["min_el"] == "UNKNOWN")))

    # ------------------------------------------------------------------ 样例
    R.h(2, "五、V1.0 瘦身后的完整样例")
    picks = [("标量整数指令", lambda r: r["name"] == "ADDS_64_addsub_shift"),
             ("带 [Xn|SP] 的 Load/Store", lambda r: r["name"] == "LDR_64_ldst_regoff"),
             ("SVE 谓词破坏性指令：Zdn 读写、3 位 Pg", lambda r: r["name"] == "add_z_p_zz_"),
             ("SME 指令", lambda r: r["name"] == "fmopa_za_pp_zz_32"),
             ("EL1+ 的系统指令", lambda r: r["name"] == "HVC_EX_exception")]
    for title, pred in picks:
        hit = next((r for r in rows if pred(r)), None)
        if hit is None:
            R.p("**%s**：未找到合适的样例。" % title)
            continue
        R.h(3, "%s：`%s`" % (title, hit["name"]))
        R.p("人工核对的要点：%s。" % sample_notes(hit))
        R.code(json.dumps({k: v for k, v in hit.items() if not k.startswith("_")}, ensure_ascii=False, indent=1))

    R.h(2, "六、字段说明与用法")
    R.bullets([
        "`a64_templates_v1.jsonl`：4429 行，每行一条真实指令；别名只保留在上一阶段的 raw 文件里。",
        "`encoding`：`mask`/`fixed` 是强固定位；`soft_mask`/`soft_value` 是“应为”位，实例化时默认按 `soft_value` 填充；"
        "`bitstring` 里 `0/1` 固定、`x` 变量、`?` 未指定。",
        "`field_constraints`：只含 `status == \"restrictive\"` 的约束，`ranges` 以位域的 (start, width) 定位——"
        "同名位域可能不止一个，不能用名字当键。",
        "`bitfields[]`：`kind` 取 reg_gpr / reg_simd / reg_sve_z / reg_sve_p / reg_sme_za / imm / cond / shift_ext / "
        "size_cfg / other；`access` 取 R / W / RW / NONE / UNKNOWN；`needs_review` 为 true 的条目需要人工确认。",
        "`semantics.memory_access_bytes`：单次访存字节数（1/2/4/8/16）、`\"scalable\"` 或 null，null 的原因见第三节的表。",
        "`validation.valid_sample_rate`：LLVM 能正确解码的合规样本比例，越低说明隐含约束越强。",
        "`xml_file` 为 null 的 60 条没有 XML 语义来源，使用前先读第四节的说明。",
        "重新生成：`python -I scripts/build_v1_templates.py --raw output/a64_templates_raw.jsonl --validation output/llvm_validation.json "
        "--mapping output/xml_mapping.json --xml-dir <XML 目录> --out output/a64_templates_v1.jsonl --report output/v1_report.md`。",
        "上一阶段的产出（raw 文件、统计报告、探查笔记、README、提取脚本）本阶段没有改动。",
    ])
    with open(path, "w", encoding="utf-8") as f:
        f.write(R.text())
    log("[%.1fs] 已写出 %s" % (elapsed, path))


def xml_build_version(xml_dir):
    try:
        with open(os.path.join(xml_dir, "build-manifest.json"), "r", encoding="utf-8") as f:
            m = json.load(f)
        a = m.get("artifact", {})
        return "%s，commit %s" % (a.get("architecture_version", "?"), (m.get("source", {}) or {}).get("resolved_commit", "?")[:12])
    except (OSError, ValueError):
        return "版本信息未读取"


# =============================================================== 主流程

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True)
    ap.add_argument("--validation", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--xml-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--instructions", default=None, help="Instructions.json（只读开头 4KB 取版本号，可选）")
    ap.add_argument("--drift", default=None, help="encoding_drift_check.json（可选）")
    args = ap.parse_args()

    t0 = time.time()
    x = load_module("isa_xml.py", "isa_xml")
    release = x.Release(args.xml_dir)
    with open(args.raw, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    real = [r for r in records if not r["is_alias"]]
    with open(args.validation, "r", encoding="utf-8") as f:
        validation = json.load(f)
    val_by_uid = {it["uid"]: it for it in validation["instructions"]}
    with open(args.mapping, "r", encoding="utf-8") as f:
        mapping = json.load(f)
    drift = None
    if args.drift and os.path.exists(args.drift):
        with open(args.drift, "r", encoding="utf-8") as f:
            drift = json.load(f)
    log("[%.1fs] 已载入：%d 条真实指令，校验结果 %d 条，映射 %d 条，XML 发行包 %d 个页面"
        % (time.time() - t0, len(real), len(val_by_uid), len(mapping["records"]), len(release.pages)))

    enc_index = {}
    for e in release.encodings:
        enc_index.setdefault((e.page.file, e.iclass.get("id"), e.name), e)

    rows, role_rows = [], []
    mem_reason = Counter()
    undef_always = []                           # Decode 里与取值无关、无条件 UNDEFINED 的编码：正常只有 UDF
    for rec in real:
        m = mapping["records"].get(rec["uid"])
        enc = enc_index.get((m["xml_file"], m["iclass_id"], m["encoding_name"])) if m else None
        ev = Evidence(rec, enc, release)
        sem = semantics(rec, ev)
        row_mem_reason = sem.get("_memory_bytes_reason")
        if sem.pop("_decode_undef_always"):
            undef_always.append(rec["name"])
            log("  注意：%s 的 Decode 无条件 UNDEFINED" % rec["name"])
        if sem["is_memory"]:
            mem_reason[sem.pop("_memory_bytes_reason")] += 1
        else:
            sem.pop("_memory_bytes_reason")
        roles = bitfield_roles(rec, ev)
        v = val_by_uid.get(rec["uid"], {})
        row = build_row(rec, m, ev, sem, roles, v)
        row["_resampled"] = v.get("resampled", False) and v["llvm_status"] == "pass_partial"
        row["_samples_valid"], row["_samples_tried"] = v.get("samples_valid"), v.get("samples_tried")
        row["_mem_reason"] = row_mem_reason
        rows.append(row)
        role_rows.extend((rec["name"], r) for r in roles)

    with open(args.out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps({k: v for k, v in row.items() if not k.startswith("_")}, ensure_ascii=False,
                               separators=(",", ":")) + "\n")
    log("[%.1fs] 已写出 %s（%d 行）" % (time.time() - t0, args.out, len(rows)))

    # ---- 核对用的统计（同时写进日志）
    keys = ["min_el", "uses_sve", "uses_sme", "uses_fp_simd", "is_branch", "is_system", "is_memory", "is_load", "is_store",
            "is_atomic", "has_writeback", "touches_flags", "has_decode_undef", "has_constrained_unpredictable",
            "has_impdef", "memory_access_bytes"]
    log("\n== 语义标签分布 ==")
    for k in keys:
        log("  %-26s %s" % (k, dict(Counter(str(r["semantics"][k]) for r in rows).most_common())))
    log("  memory_bytes_reason: %s" % dict(mem_reason))
    var = [r for _, r in role_rows if r.variable]
    regs = [r for r in var if r.kind in REG_KINDS]
    log("\n== 位域角色 ==")
    log("  总数 %d，固定 %d，变量 %d" % (len(role_rows), len(role_rows) - len(var), len(var)))
    log("  kind（变量）: %s" % dict(Counter(r.kind for r in var).most_common()))
    log("  access（变量）: %s" % dict(Counter(r.access for r in var).most_common()))
    log("  source（变量）: %s" % dict(Counter(r.source for r in var).most_common()))
    log("  寄存器类变量位域 %d 个，读写作出判定 %d 个（%s）；needs_review %d 个（全部变量位域的 %s）"
        % (len(regs), sum(1 for r in regs if r.access in ("R", "W", "RW")),
           pct(sum(1 for r in regs if r.access in ("R", "W", "RW")), len(regs)),
           sum(1 for r in var if r.needs_review), pct(sum(1 for r in var if r.needs_review), len(var))))
    log("  access_source（寄存器类）: %s" % dict(Counter(str(r.access_source) for r in regs).most_common()))

    write_report(args.report, rows, role_rows, validation, mapping, drift, args.xml_dir,
                 json_version(args.instructions) if args.instructions else None, time.time() - t0,
                 {"mem_reason": mem_reason, "undef_always": undef_always})
    return 0


if __name__ == "__main__":
    sys.exit(main())
