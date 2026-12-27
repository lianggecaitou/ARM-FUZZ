"""gen/decode_gates.py —— Arm 规范指令页解码段（section="Decode"）里“这条编码未定义”的条件的解析与求值。

纯函数：不读写文件、不起子进程、不 import 项目里别的脚本。输入是解码段的文本（去掉 XML 标签之后的伪代码）、
32 位编码、位域位置表 {位域名: (start, width)} 和机器的特性集。

为什么要有这个模块：规范里一条编码未定义，写在解码伪代码的
    if <条件> then EndOfDecode(Decode_UNDEF); end;
条件里可以引用位域（immh、Q、size[0]、cmode::op），也可以引用特性（IsFeatureImplemented(FEAT_FP16)）。封板的模板库只收了
寄存器图方框上的约束（field_constraints，如 immh != '0000'）和整条模板的 required_features，没有收这些伪代码条件；漏掉的
一类是“按位域取值才要求某个特性”：FCVTZS (scalar, fixed-point) 的半精度形式 immh IN {'001x'} 要有 FEAT_FP16，而模板的
required_features 只有 FEAT_AdvSIMD，缺这个特性的机器上它是 UNDEFINED（2026-12-25 Stage 2B Phase 1 在 pi-4b-4 上熔断的那一批）。

条件只认下面这一小部分 ASL 写法，别的写法一律抛 Unsupported，由调用方照实记下、标“待查”：
    or   := and ('||' and)*            and := unary ('&&' unary)*          unary := '!' unary | '(' or ')' | 叶子
    叶子 := IsFeatureImplemented(FEAT_xxx)
          | 操作数 ('==' | '!=') ('位串' | 操作数)   操作数 := 位域名 ['[' 高位 ':' 低位 | '位']'] ('::' 位域名)*
          | 操作数 IN {'位串', …}                位串由 0 / 1 / x 组成，x 匹配任意位；两边长度要相同

语句结构按伪代码的嵌套展平：某一层 if 里的 EndOfDecode(Decode_UNDEF)，条件是它外面各层 if 条件的合取，在 else 分支里的那一层取反。
写在这些结构之外（case 的分支里、别的没解析的语句里）的 UNDEFINED 同样抛 Unsupported，不会被悄悄漏掉。

提供的函数：
    parse_decode(text)                     解码段全文 → [(条件 AST, 原文), …]，条件成立即未定义
    eval_cond(ast, word, names, feats)     一条条件在编码 word 与特性集 feats 下成不成立
    undefined(stmts, word, names, feats)   任一条条件成立（这台机器上这条编码未定义）
    always_undefined(stmts, word, names)   条件里出现的特性不管实现没实现都未定义（保留编码）
    feats_of(ast)                          条件里引用的特性
    analyze(stmts, names, mask, fixed)     归纳到模板一级（在模板自己的取值空间里逐个编码看）：feats_all 整条编码都要的特性、
                                            feats_part 只对一部分编码才要求的特性、has_reserved 特性齐全时也有未定义的编码
    Gates                                  上面几样按 sidecar 记录（decode_undef 字段）打包的对象，给骨架池和调度脚本用
"""
import itertools
import re


class Unsupported(Exception):
    """条件用到了这里不认的写法。"""


_TOKEN_RE = re.compile(r"""\s*(?:
    (?P<bs>'[01x ]+')                                  # 位串字面量（中间可以有空格，如 '11 01'）
  | (?P<name>[A-Za-z_]\w*)                             # 位域名、函数名、关键字
  | (?P<num>\d+)                                       # 整数字面量（出现就是没解析的写法）
  | (?P<op>::|==|!=|<=|>=|&&|\|\||[-+*/%&|^!~<>()\[\]{},;:=.@])
  | (?P<other>\S)                                      # 别的字符：留给调用方看
)""", re.X)


class Lexer(object):
    def __init__(self, text):
        self.text, self.toks, self.pos = text, [], 0
        i = 0
        while i < len(text):
            if text[i].isspace():
                i += 1
                continue
            m = _TOKEN_RE.match(text, i)
            if not m or m.end() == i:
                raise Unsupported("无法切词：%s" % text[i:i + 24])
            self.toks.append((m.group(m.lastgroup), m.start(m.lastgroup), m.end(m.lastgroup)))
            i = m.end()

    def peek(self, k=0):
        return self.toks[self.pos + k][0] if self.pos + k < len(self.toks) else None

    def take(self):
        """取走一个词，返回它的文本。"""
        t = self.toks[self.pos]
        self.pos += 1
        return t[0]

    def expect(self, x):
        if self.peek() != x:
            raise Unsupported("期望 %s，实际 %s" % (x, self.peek()))
        return self.take()


# ---------------------------------------------------------------- 条件表达式

def parse_operand(lex):
    parts, start = [], lex.toks[lex.pos][1]
    name = lex.take()
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise Unsupported("期望位域名，实际 %s" % name)
    sl = None
    if lex.peek() == "[":
        lex.take()
        a = lex.take()
        if lex.peek() == ":":
            lex.take()
            sl = (int(a), int(lex.take()))
        else:
            sl = (int(a), int(a))
        lex.expect("]")
    parts.append([name, list(sl) if sl else None])
    while lex.peek() == "::":
        lex.take()
        parts.append([lex.take(), None])
    return parts, lex.text[start:lex.toks[lex.pos - 1][2]]


def parse_expr(lex):
    return _parse_or(lex)


def _parse_or(lex):
    left = _parse_and(lex)
    while lex.peek() == "||":
        lex.take()
        left = ["or", left, _parse_and(lex)]
    return left


def _parse_and(lex):
    left = _parse_unary(lex)
    while lex.peek() == "&&":
        lex.take()
        left = ["and", left, _parse_unary(lex)]
    return left


def _parse_unary(lex):
    if lex.peek() == "!":
        lex.take()
        return ["not", _parse_unary(lex)]
    if lex.peek() == "(":
        lex.take()
        x = _parse_or(lex)
        lex.expect(")")
        return x
    return _parse_leaf(lex)


def _literal(lex):
    """取一个位串字面量，返回去掉引号和空格的位串；不是位串字面量就抛 Unsupported。"""
    lit = lex.take()
    if not re.fullmatch(r"'[01x ]+'", lit):
        raise Unsupported("比较的不是位串字面量：%s" % lit)
    return lit.strip("'").replace(" ", "")


def _parse_leaf(lex):
    t = lex.peek()
    if t == "IsFeatureImplemented":
        lex.take()
        lex.expect("(")
        feat = lex.take()
        lex.expect(")")
        if not re.fullmatch(r"FEAT_\w+", feat):
            raise Unsupported("IsFeatureImplemented 的参数不是单个特性：%s" % feat)
        return ["feat", feat]
    operand, _ = parse_operand(lex)
    op = lex.peek()
    if op in ("==", "!="):
        lex.take()
        if re.fullmatch(r"[A-Za-z_]\w*", lex.peek() or ""):       # 两个位域比：N != sf
            return ["cmpf", op, operand, parse_operand(lex)[0]]
        return ["cmp", op, operand, _literal(lex)]
    if op == "IN":
        lex.take()
        lex.expect("{")
        lits = []
        while True:
            lits.append(_literal(lex))
            if lex.peek() != ",":
                break
            lex.take()
        lex.expect("}")
        return ["in", operand, lits]
    raise Unsupported("不认识的条件写法：%s" % _context(lex))


def _context(lex, back=6):
    toks = lex.toks[max(0, lex.pos - back):lex.pos + 8]
    return lex.text[toks[0][1]:toks[-1][2]] if toks else ""


def parse_cond(text):
    """一条 if 条件的文本 → AST。"""
    lex = Lexer(text)
    ast = parse_expr(lex)
    if lex.pos != len(lex.toks):
        raise Unsupported("条件后面还有没解析的内容：%s" % _context(lex))
    return ast


def _conjunction(conds):
    out = None
    for ast, _ in conds:
        out = ast if out is None else ["and", out, ast]
    return out if out is not None else ["const", True]


# ---------------------------------------------------------------- 语句结构

COMMENT_RE = re.compile(r"//[^\n]*")

def parse_decode(text):
    """解码段全文 → [(条件 AST, 原文), …]。每一条成立都意味着这条编码未定义。
    文本必须正好解析完：中途停下的（没配对的 end、不认识的语句）抛 Unsupported，不能把后面的语句悄悄丢掉。"""
    lex, out = Lexer(COMMENT_RE.sub(" ", text)), []     # “//” 到行尾是注释（里面可能有 if、end 之类的词）
    _block(lex, [], out)
    if lex.pos != len(lex.toks):
        raise Unsupported("解码段在这里之后没能解析：%s" % _context(lex))
    return out


def _block(lex, stack, out):
    """解析到本层的 end / else（或文本末尾）为止。stack 是外面各层 if 的 [(条件, 原文, 是否取反), …]。"""
    while True:
        t = lex.peek()
        if t is None or t in ("end", "else"):
            return
        if t == ";":
            lex.take()
            continue
        if t == "if":
            lex.take()
            start = lex.toks[lex.pos][1]
            ast = parse_expr(lex)
            lex.expect("then")
            text = re.sub(r"\s+", " ", lex.text[start:lex.toks[lex.pos - 1][1]]).strip()
            _block(lex, stack + [(ast, text, False)], out)
            if lex.peek() == "else":
                lex.take()
                _block(lex, stack + [(ast, text, True)], out)
            lex.expect("end")
            continue
        if t == "EndOfDecode":
            lex.take()
            lex.expect("(")
            what = lex.take()
            lex.expect(")")
            if what == "Decode_NOP":                            # 规范里 EndOfDecode 只有这两种：Decode_NOP 是当成 NOP，不是未定义
                continue
            if what != "Decode_UNDEF":
                raise Unsupported("EndOfDecode 的不是 Decode_UNDEF：%s" % what)
            parts = [(["not", a] if neg else a, ("!(" + s + ")") if neg else s) for a, s, neg in stack]
            out.append((_conjunction(parts), " && ".join(s for _, s in parts) or "无条件"))
            continue
        if t in ("Decode_UNDEF", "UNDEFINED"):
            raise Unsupported("UNDEFINED 写成了这里没解析的语句：%s" % _context(lex))
        _skip_statement(lex)


def _skip_statement(lex):
    """跳过一条别的语句。里面要是还藏着 UNDEFINED 就不能当作没有。"""
    t = lex.peek()
    if t in ("for", "while", "case"):                      # 带语句体的：跳到与它配对的 end
        head, level, prev = t, 0, None
        while True:
            if lex.peek() is None:
                raise Unsupported("解码段里的 %s 没有配对的 end" % head)
            t = lex.take()
            # 只数语句位置上的 if / case：写在赋值号后面的 if … then … else … 是表达式，没有 end
            if t in ("if", "case", "for", "while") and (prev is None or prev in (";", "do", "then", "else", "=>")):
                level += 1
            elif t == "end":
                level -= 1
                if level == 0:
                    break
            elif t in ("EndOfDecode", "Decode_UNDEF", "UNDEFINED"):
                raise Unsupported("UNDEFINED 写在 case 或循环体里：%s" % _context(lex))
            prev = t
        if lex.peek() == ";":
            lex.take()
        return
    if t == "repeat":
        raise Unsupported("解码段里有 repeat 循环，没解析：%s" % _context(lex))
    depth = 0
    while True:
        t = lex.peek()
        if t is None or (t == "end" and depth == 0):
            return
        if t == ";":
            if depth == 0:
                lex.take()
                return
        elif t in ("(", "[", "{"):
            depth += 1
        elif t in (")", "]", "}"):
            depth -= 1
        elif t in ("EndOfDecode", "Decode_UNDEF", "UNDEFINED"):
            raise Unsupported("UNDEFINED 写在没解析的语句里：%s" % _context(lex))
        lex.take()


# ---------------------------------------------------------------- 求值

def feats_of(ast, acc=None):
    acc = set() if acc is None else acc
    if ast[0] == "feat":
        acc.add(ast[1])
    elif ast[0] in ("not", "and", "or"):
        for x in ast[1:]:
            feats_of(x, acc)
    return acc


def names_of(ast, acc=None):
    """条件里引用的位域名（两个位域相比的条件，两边都算）。"""
    acc = set() if acc is None else acc
    k = ast[0]
    if k in ("cmp", "cmpf"):
        acc.update(p[0] for p in ast[2])
        if k == "cmpf":
            acc.update(p[0] for p in ast[3])
    elif k == "in":
        acc.update(p[0] for p in ast[1])
    elif k in ("not", "and", "or"):
        for x in ast[1:]:
            names_of(x, acc)
    return acc


def _bits(operand, word, names):
    """操作数的位串（高位在前）。names 以位域名为键给出 (start, width)，位置一律来自规范页的寄存器图。"""
    out = ""
    for name, sl in operand:
        if name not in names:
            raise Unsupported("位域 %s 在这条编码里定位不了" % name)
        start, width = names[name]
        v = (word >> start) & ((1 << width) - 1)
        bits = format(v, "0%db" % width)                       # 第 k 个字符是第 width−1−k 位
        if sl:
            hi, lo = sl
            if not 0 <= lo <= hi <= width - 1:
                raise Unsupported("切片 %s[%d:%d] 越界" % (name, hi, lo))
            bits = bits[width - 1 - hi:width - lo]
        out += bits
    return out


def _match(bits, pattern):
    """位串与位串模式比较：模式里的 x 匹配任意位。ASL 规定长度不同时较短者左边补 0。"""
    n = max(len(bits), len(pattern))
    return all(p == "x" or p == b for b, p in zip(bits.zfill(n), pattern.zfill(n)))


def eval_cond(ast, word, names, feats):
    """一条条件在编码 word、特性集 feats 下成不成立。"""
    k = ast[0]
    if k == "const":
        return ast[1]
    if k == "feat":
        return ast[1] in feats
    if k == "not":
        return not eval_cond(ast[1], word, names, feats)
    if k == "and":
        return eval_cond(ast[1], word, names, feats) and eval_cond(ast[2], word, names, feats)
    if k == "or":
        return eval_cond(ast[1], word, names, feats) or eval_cond(ast[2], word, names, feats)
    if k == "cmp":
        same = _match(_bits(ast[2], word, names), ast[3])
        return same if ast[1] == "==" else not same
    if k == "in":
        bits = _bits(ast[1], word, names)
        return any(_match(bits, p) for p in ast[2])
    if k == "cmpf":
        same = _match(_bits(ast[2], word, names), _bits(ast[3], word, names))
        return same if ast[1] == "==" else not same
    raise Unsupported("不认识的节点 %r" % (k,))


def undefined(stmts, word, names, feats):
    """stmts 是 parse_decode 的返回值（或只取其中的 AST）。任一条条件成立就是未定义。"""
    return any(eval_cond(s[0] if isinstance(s, tuple) else s, word, names, feats) for s in stmts)


def always_undefined(stmts, word, names, limit=10):
    """把这些条件里出现的特性挨个取舍，每一种组合下都未定义才是“保留编码”（与实现了哪些特性无关）。"""
    feats = sorted(set().union(*[feats_of(s[0] if isinstance(s, tuple) else s) for s in stmts])) if stmts else []
    if len(feats) > limit:
        raise Unsupported("条件里的特性超过 %d 个，枚举不了" % limit)
    return all(undefined(stmts, word, names, set(c)) for n in range(len(feats) + 1) for c in itertools.combinations(feats, n))


def words_of(asts, names, mask, fixed, limit=12):
    """模板的取值空间里可能让这些条件变样的编码：条件引用到的位域中模板没写死的位（mask 之外），其余位取 fixed。
    没写死的位超过 limit 个时返回 None（枚举不了）。"""
    span = 0
    for a in asts:
        for name in names_of(a):
            if name in names:
                start, width = names[name]
                span |= ((1 << width) - 1) << start
    bits = [b for b in range(32) if (span & ~mask) >> b & 1]
    if len(bits) > limit:
        return None
    return [fixed | sum(((k >> i) & 1) << b for i, b in enumerate(bits)) for k in range(1 << len(bits))]


def analyze(stmts, names, mask, fixed):
    """把条件归纳到模板一级（stmts 是 [(AST, 原文), …]）。在模板的取值空间里逐个编码、逐个特性看条件成不成立：
      feats_all    少了它，这条模板的每一个编码都未定义（整条编码都要的特性）
      feats_part   少了它，只有一部分编码未定义（要看位域取值）
      has_reserved 特性齐全时也有未定义的编码（保留编码）
      analysis     ok（枚举过）/ not_enumerated（没写死的位太多，feats 全部按 feats_part 记，宁可保守）"""
    asts = [a for a, _ in stmts]
    feats = sorted(set().union(*[feats_of(a) for a in asts])) if asts else []
    out = {"feats_all": [], "feats_part": [], "has_reserved": False, "analysis": "ok"}
    if not asts:
        return out
    words = words_of(asts, names, mask, fixed)
    if words is None:
        plain = [f for f in feats if all(not names_of(a) for a in asts if f in feats_of(a))]
        return {"feats_all": plain, "feats_part": [f for f in feats if f not in plain], "has_reserved": False, "analysis": "not_enumerated"}
    have = set(feats)
    live = [w for w in words if not undefined(stmts, w, names, have)]      # 特性齐全时有定义的编码（保留编码不算）
    out["has_reserved"] = len(live) != len(words)
    for f in feats:                                               # 少了 f：有定义的编码里哪些“因此”未定义
        if not live:
            break
        because = [undefined(stmts, w, names, have - {f}) for w in live]
        if not any(because):
            continue
        (out["feats_all"] if all(because) else out["feats_part"]).append(f)
    return out


# ---------------------------------------------------------------- 给调用方用的对象

class Gates(object):
    """一条模板的解码段条件。rec 是 sidecar 记录里的 decode_undef 字段（没有就当没有条件）。"""

    def __init__(self, rec=None):
        rec = rec or {}
        self.status = rec.get("status", "none")
        self.names = {k: tuple(v) for k, v in (rec.get("fields") or {}).items()}
        self.stmts = [(x["ast"], x["text"]) for x in rec.get("stmts") or []]
        self.feats = sorted(set().union(*[feats_of(a) for a, _ in self.stmts])) if self.stmts else []

    def undefined(self, word, feats):
        return undefined(self.stmts, word, self.names, feats)

    def undefined_on(self, word, feats_by_machine):
        """在哪些机器上未定义：feats_by_machine 是 {机器: 特性集}。"""
        return [m for m, f in feats_by_machine.items() if self.undefined(word, f)]

    def always(self, word):
        return bool(self.stmts) and always_undefined(self.stmts, word, self.names)
