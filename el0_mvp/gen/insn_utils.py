"""insn_utils.py —— 指令编码与校验的纯函数模块：不做任何文件、网络、子进程 I/O，也不 import 项目里别的脚本，
给步骤 3（多指令依赖链）直接复用。输入是模板库里的一条模板（template_builder/output/a64_templates_v1.jsonl 的一行）、
指令行为语义 sidecar 里对应的记录，以及调用方给的环境画像。

    encode_with_regs(template, skeleton_word, reg_map)    按 bitfields[] 的 (start, width) 只覆写寄存器位域
    skeleton_of(template, insn_word, fill=0)              把寄存器位域全部置成 fill，得到只含非寄存器位的骨架
    check_insn(template, insn_word, semantics, policy)    一条编码对这条模板是否合规
    make_env_profile(...) / build_ir(...) / pack_ir(...)  打包 888 字节 TestCase 之前先建的结构化中间表示
    seq_ops(...) / seq_mem(...)                           一条编码的寄存器读写与访存信息（多指令序列的校验和依赖统计用）
    check_seq(...) / build_seq_ir(...) / pack_seq_ir(...) 多指令序列：序列级校验、中间表示、打包（任务七 M2-a，见文件后半部分）

    位域一律按模板里记下的 (start, width) 定位，不按名字猜。哪些位域是寄存器、能不能是 31 号（SP）、编号上限多少、是不是访存的
基址或变址，也都只看 bitfields[] 里记的字段（kind、allow_sp、reg_max、is_mem_base、is_mem_index、access）。

一个寄存器不一定正好是一个位域，有两种情况要合起来看：
  · 编号被拆成两个位域：按元素的 SIMD 三寄存器指令里，第三个操作数占 Rm（16–19 位）加第 20 位（名字是 M）。这一位在不同形式里
    含义不同，模板库的类型标注与此一致：单精度、双精度与点积形式里它是寄存器号的最高位（记成 reg_simd，全库 15 条、当前池里 3 条），
    写 Rm 时两个位域一起写；半精度形式里它是方括号里元素下标的一位（下标 = H:L:M，记成 imm，全库 43 条、当前池里 13 条），
    不归并，取骨架时原样保留。2026-12-25 用 llvm-mc 把这一位逐条翻转核对过：标成 reg_simd 的变的是寄存器号，标成 imm 的变的是下标，没有例外。
    reg_map 里写 "Rm" 指的是整个寄存器（两个位域一起写），写 "M" 只改这一位。
  · 寄存器对 / 寄存器列表：汇编里写成 <X(s+1)>、<Vn+1> 这种“第一个加一”的，指令实际用到连续的几个寄存器。
    通用寄存器对（CASP、CASPALT、RCWCASP、MRRS）的第一个必须是偶数——llvm-mc 汇编时对奇数报
    “expected first even register of a consecutive same-size even/odd register pair”，反汇编把奇数的编码判为 invalid。
    SIMD 寄存器列表（TBL / TBX 的 2 到 4 个连续寄存器）按 32 取模循环（tbl v0.16b, { v31.16b, v0.16b }, v3.16b 是合法的），
    不要求偶数。

check_insn 查什么：
  · 两种 policy 都查的（编码本身合不合法）：固定位（mask 与 soft_mask 覆盖的位要等于 fixed 与 soft_value）、field_constraints
    的每一条（求值器与 gen_single.py 里的是同一套写法，tests/test_insn_utils.py 拿模板库的全部约束交叉核对过）、
    寄存器编号不超过 reg_max、通用寄存器对的第一个是偶数、模板不在暂存队列里（sidecar 记录的 suspend_group 得是空）。
  · policy="main" 另外拦主轨要避开的写法：访存的基址或变址是 31 号而这位又不可以是 SP（那它只能是零寄存器，地址是 0）；
    同一条指令里同一种寄存器撞号。撞号只比同一种寄存器（reg_gpr 对 reg_gpr、reg_simd 对 reg_simd……），所以
    ld1 { v3 }, [x3] 不算；31 号是零寄存器，两个操作数都是 31 也不算；寄存器对和列表连它们隐含的寄存器一起算。
    主轨的生成器本来就给同一条指令的各操作数分配互不相同的编号（零寄存器除外），这里把它写成校验：
    带回写的访存数据寄存器与基址相同、LDP / STP 的 Rt == Rt2、STXR 的 Ws 与数据或基址相同都在其中。
    policy="any" 只查编码本身合不合法。

中间表示（build_ir 的返回值）是一个 OrderedDict，字段：
    case_id、template_uid、mnemonic、top_group       这条用例是谁
    skeleton_word                                    只含非寄存器位的骨架
    insn_word                                        填好寄存器之后的完整编码
    slot_type                                        槽位类型（boundary / random …，由调用方定，要是非空字符串）
    reg_map                                          OrderedDict {位域名: 编号}，调用方给了哪些寄存器位域、各是什么编号
    fields                                           OrderedDict {"位域名@start": 值}，全部位域
    env_profile                                      调用方给的环境画像（名字、各寄存器与内存的初始值），原样带着
    mem_base、mem_index                              OrderedDict {"x<n>": 值}（基址是 SP 时键是 "sp"），作基址 / 变址的寄存器和初始值
    fpcr、fpsr、nzcv、mem_seed                        浮点状态、标志位、沙箱镜像种子
    init_x、init_v、init_sp                           最终的初始寄存器（环境画像的值，再盖上映射到寄存器上的基址和变址）
    problems                                         check_insn 对这条编码给出的问题，空列表就是合规
pack_ir 把它交给 common/testcase.py 的 pack_testcase 打包（那个函数从参数传进来，这里不 import 它）；problems 不为空时拒绝打包。

模板操作数与寻址形式（骨架池 gen/build_skeleton_pool.py 与环境画像 gen/env_profiles.py 共用）：
    operands(template)                    汇编模板里的寄存器操作数（角色、位域、连用几个、排布、能否是 SP）
    nonreg_fields(template)               不对应寄存器的位域（立即数、移位量、配置位、条件码）
    addressing(template) / offset_bytes   访存形式与偏移立即数的字节数
    reg_tokens(asm_text) / ldst_bytes     llvm-mc 反汇编文本里的寄存器；LDn / STn 一族的确切访问字节数
"""
import re
from collections import OrderedDict

FULL32 = 0xFFFFFFFF
MASK64 = (1 << 64) - 1
REG_KINDS = ("reg_gpr", "reg_simd", "reg_sve_z", "reg_sve_p", "reg_sme_za")     # bitfields[].kind 里表示寄存器的几种
POLICIES = ("main", "any")
# 汇编里“第一个加一”的寄存器对 / 列表：<X(s+1)>、<W(t+1)>、<Vn+2>。字母是操作数角色，对应的位域叫 R<字母>
REG_PLUS_RE = re.compile(r"<([XWV])\(?([a-z])\+(\d+)\)?>")


class Unsupported(Exception):
    """约束表达式用到了求值器不支持的构造。"""


# ---------------------------------------------------------------- 约束求值（与 gen_single.eval_field_expr 是同一套写法）

def pattern_match(bits, pattern):
    """ASL 的位串比较：较短者左边补 0 对齐；pattern 里的 x 匹配任意位。"""
    n = max(len(bits), len(pattern))
    return all(p == "x" or p == f for f, p in zip(bits.zfill(n), pattern.zfill(n)))


def as_bool(v):
    if isinstance(v, bool):
        return v
    raise Unsupported("需要布尔值，得到 %r" % (v,))


def eval_field_expr(e, word, ranges):
    """在具体的 32 位编码上求值一个约束 AST。位串用 '0'/'1' 字符串表示。
    支持 Bool、字段名、位串字面量、==、!=、<、>、<=、>=、IN、::、&&、||、!、UInt()。
    ranges 以字段名为键给出位区间，一律来自模板里记录的 (start, width)，不按名字猜。"""
    t = e.get("_type") if isinstance(e, dict) else None
    if t == "AST.Bool":
        return bool(e["value"])
    if t == "AST.Identifier":
        rng = ranges.get(e["value"])
        if not rng:
            raise Unsupported("字段 %s 无法定位" % e["value"])
        return format((word >> rng["start"]) & ((1 << rng["width"]) - 1), "0%db" % rng["width"])
    if t == "Values.Value":
        bits = str(e["value"]).strip("'")
        if not re.fullmatch(r"[01x]+", bits):
            raise Unsupported("非法位串 %r" % e["value"])
        return bits
    if t == "AST.Set":
        vals = [eval_field_expr(v, word, ranges) for v in e["values"]]
        if not all(isinstance(v, str) for v in vals):
            raise Unsupported("IN 集合里有非位串元素")
        return vals
    if t == "AST.UnaryOp" and e["op"] == "!":
        return not as_bool(eval_field_expr(e["expr"], word, ranges))
    if t == "AST.Function" and e["name"] == "UInt" and len(e["arguments"]) == 1:
        v = eval_field_expr(e["arguments"][0], word, ranges)
        if not isinstance(v, str) or "x" in v:
            raise Unsupported("UInt 的参数不是具体位串")
        return int(v, 2)
    if t == "AST.BinaryOp":
        op = e["op"]
        if op in ("&&", "||"):
            left = as_bool(eval_field_expr(e["left"], word, ranges))
            return (left and as_bool(eval_field_expr(e["right"], word, ranges))) if op == "&&" \
                else (left or as_bool(eval_field_expr(e["right"], word, ranges)))
        left = eval_field_expr(e["left"], word, ranges)
        right = eval_field_expr(e["right"], word, ranges)
        if op == "::" and isinstance(left, str) and isinstance(right, str):
            return left + right
        if op == "IN" and isinstance(left, str) and isinstance(right, list):
            return any(pattern_match(left, p) for p in right)
        if op in ("==", "!=") and isinstance(left, str) and isinstance(right, str):
            return pattern_match(left, right) if op == "==" else not pattern_match(left, right)
        if op in ("==", "!=", "<", ">", "<=", ">=") and type(left) is int and type(right) is int:
            return {"==": left == right, "!=": left != right, "<": left < right, ">": left > right,
                    "<=": left <= right, ">=": left >= right}[op]
    raise Unsupported("不支持的构造 %s" % t)


# ---------------------------------------------------------------- 位域与寄存器

def check_uint(value, top, what):
    """value 要是 0 到 top 的整数（bool 不算），否则抛 ValueError；合规时原样返回。"""
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= top:
        raise ValueError("%s 要是 0 到 %d 的整数，现在是 %r" % (what, top, value))
    return value


def check_word(word, what):
    return check_uint(word, FULL32, "%s（32 位无符号整数）" % what)


def field_mask(b):
    return ((1 << b["width"]) - 1) << b["start"]


def field_of(word, b):
    return (word >> b["start"]) & ((1 << b["width"]) - 1)


def split_bit(template, b):
    """b 是不是某个寄存器被拆开的高位：1 位宽，类型是寄存器，名字是 X，同一条模板里有寄存器位域 R<X>，而且 b 正好紧挨在它上方
    （Rm 在 16–19 位、M 在第 20 位）。只认类型是寄存器的：同一个位置上的那一位在半精度的按元素形式里是元素下标的一位
    （模板库记成 imm），不是寄存器，见文件开头的说明。"""
    if b["width"] != 1 or b["kind"] not in REG_KINDS:
        return False
    return any(o["kind"] in REG_KINDS and o["name"].upper() == "R" + b["name"].upper() and o["start"] + o["width"] == b["start"]
               for o in template["bitfields"])


def reg_fields(template):
    """模板里属于寄存器的位域（连被拆开的高位那 1 位一起），按 bitfields[] 里的顺序。"""
    return [b for b in template["bitfields"] if b["kind"] in REG_KINDS or split_bit(template, b)]


def reg_groups(template):
    """逻辑寄存器 → 组成它的位域（按 start 从小到大，第一个是主位域）。
    编号被拆开的寄存器按名字归并：1 位宽的位域 X，与同一条模板里另一个寄存器位域 R<X> 是同一个寄存器（见文件开头的说明）。
    返回 OrderedDict {主位域 id: [位域…]}，顺序与 bitfields[] 一致。"""
    fields = reg_fields(template)
    owners = [b for b in fields if b["width"] != 1]
    groups = OrderedDict((id(b), [b]) for b in owners)
    for b in fields:
        if b["width"] != 1:
            continue
        hit = [o for o in owners if o["name"].upper() == "R" + b["name"].upper()]
        if hit:
            groups[id(hit[0])].append(b)
        else:
            groups[id(b)] = [b]                  # 找不到主位域的 1 位寄存器位域（SVE / SME 里的）单独算
    for parts in groups.values():
        parts.sort(key=lambda x: x["start"])
    return groups


def reg_number(word, parts):
    """逻辑寄存器的编号：主位域（start 最小的）是低位，其余位域按 start 从小到大接在高位。"""
    n = 0
    for part in sorted(parts, key=lambda x: x["start"], reverse=True):
        n = (n << part["width"]) | field_of(word, part)
    return n


def locate(template, key):
    """reg_map 的键 → 要写的位域列表。
    键可以是主位域的名字（写整个逻辑寄存器，拆开的两个位域一起写）、别的位域的名字（只写这一个位域），或者 (start, width)。"""
    fields = reg_fields(template)
    who = "%s 的寄存器位域" % template["uid"]
    if isinstance(key, (tuple, list)) and len(key) == 2:
        hit = [b for b in fields if (b["start"], b["width"]) == tuple(key)]
        if len(hit) != 1:
            raise ValueError("%s 里没有 (start, width) = %r 的" % (who, tuple(key)))
        return [hit[0]]
    hit = [b for b in fields if b["name"] == key]
    if not hit:
        raise ValueError("%s 里没有叫 %r 的（有：%s）" % (who, key, "、".join(b["name"] for b in fields) or "无"))
    if len(hit) > 1:
        raise ValueError("%s 里叫 %r 的不止一个，改用 (start, width) 指定" % (who, key))
    return reg_groups(template).get(id(hit[0]), [hit[0]])


def encode_with_regs(template, skeleton_word, reg_map):
    """把 skeleton_word 里 reg_map 指定的寄存器位域改成给定的编号，其余位（操作码、立即数、移位、通道号，以及没指定的寄存器位域）
    原样保留。reg_map 是 {位域名或 (start, width): 编号}，键的写法见 locate；编号要放得进这个位域（或整个逻辑寄存器）。
    返回新的 32 位编码。"""
    word = check_word(skeleton_word, "skeleton_word")
    for key, value in reg_map.items():
        parts = locate(template, key)
        width = sum(p["width"] for p in parts)
        check_uint(value, (1 << width) - 1, "%s 的寄存器位域 %s（%d 位）的编号" % (template["uid"], key, width))
        rest = value
        for part in parts:                       # 从低位到高位依次写
            word = (word & ~field_mask(part)) | ((rest & ((1 << part["width"]) - 1)) << part["start"])
            rest >>= part["width"]
    return word & FULL32


def skeleton_of(template, insn_word, fill=0):
    """把 insn_word 里的寄存器位域全部置成 fill（默认 0），得到只含非寄存器位的骨架；非寄存器位原样保留。"""
    word = check_word(insn_word, "insn_word")
    for b in reg_fields(template):
        check_uint(fill, (1 << b["width"]) - 1, "寄存器位域 %s 的 fill" % b["name"])
        word = (word & ~field_mask(b)) | (fill << b["start"])
    return word & FULL32


def reg_lists(template):
    """汇编里连用几个寄存器的写法 → [(主位域, 用到几个寄存器)]；定位不到位域时返回 None。
    <X(s+1)> 是通用寄存器对（2 个，第一个必须是偶数）；<Vn+2> 是 SIMD 寄存器列表（3 个，按 32 取模循环）。"""
    out, owners = [], {b["name"]: b for b in reg_fields(template)}
    for m in REG_PLUS_RE.finditer(template["asm_template"]):
        owner = owners.get("R" + m.group(2))
        if owner is None or owner["kind"] != {"X": "reg_gpr", "W": "reg_gpr", "V": "reg_simd"}[m.group(1)]:
            return None
        length = int(m.group(3)) + 1
        hit = [x for x in out if x[0] is owner]
        if hit:
            hit[0] = (owner, max(hit[0][1], length))
        else:
            out.append((owner, length))
    return out


def used_numbers(template, owner, number, lists):
    """一个逻辑寄存器（编号 number）实际占用的寄存器编号集合：单独一个就是它自己；寄存器对 / 列表连后面的一起算。"""
    hit = [length for b, length in (lists or []) if b is owner]
    if not hit:
        return {number}
    if owner["kind"] == "reg_simd":
        return {(number + i) % 32 for i in range(hit[0])}
    return {number + i for i in range(hit[0])}


# ---------------------------------------------------------------- 校验

def check_insn(template, insn_word, semantics=None, policy="main"):
    """这条编码对这条模板是否合规，返回问题列表（空列表就是合规）。
    semantics 是 sidecar（data/instruction_semantics_v1.jsonl）里这条模板的记录，用来查 suspend_group、说明寄存器撞号是哪一种写法；
    不给就当不在暂存队列里。policy 是 main（默认，连主轨要避开的写法一起拦）或 any（只查编码本身合不合法）。"""
    if policy not in POLICIES:
        raise ValueError("policy 只能是 %s，现在是 %r" % (" 或 ".join(POLICIES), policy))
    word = check_word(insn_word, "insn_word")
    uid = template["uid"]
    out = []

    # 固定位：mask 与 soft_mask 覆盖的位要等于 fixed 与 soft_value
    enc = template["encoding"]
    locked = int(enc["mask"], 16) | int(enc["soft_mask"], 16)
    fixed = int(enc["fixed"], 16) | (int(enc["soft_value"], 16) & int(enc["soft_mask"], 16))
    if word & locked != fixed:
        bad = (word ^ fixed) & locked
        out.append("固定位不对：0x%08X 与 fixed 0x%08X 在 mask 覆盖的位里有 %d 位不同（0x%08X）" % (word, fixed, bin(bad).count("1"), bad))

    # field_constraints：每一条都要成立
    for c in template["field_constraints"]:
        try:
            ok = as_bool(eval_field_expr(c["ast"], word, c["ranges"]))
        except Unsupported as exc:
            out.append("约束 %s 无法求值：%s" % (c.get("expr", ""), exc))
            continue
        if not ok:
            out.append("不满足约束 %s" % c.get("expr", "").strip())

    # 寄存器位域：编号上限；通用寄存器对的第一个要是偶数
    lists = reg_lists(template)
    if REG_PLUS_RE.search(template["asm_template"]) and lists is None:
        out.append("汇编里有连用几个寄存器的写法，但在 bitfields[] 里定位不到对应的位域")
    for b in reg_fields(template):
        v = field_of(word, b)
        if b["reg_max"] is not None and v > b["reg_max"]:
            out.append("寄存器位域 %s 取 %d，超过上限 reg_max = %d" % (b["name"], v, b["reg_max"]))
    for owner, length in lists or []:
        if owner["kind"] == "reg_gpr" and field_of(word, owner) % 2:
            out.append("偶寄存器对：%s = %d，它是连续 %d 个通用寄存器的第一个，必须是偶数" % (owner["name"], field_of(word, owner), length))

    # 暂存队列
    group = (semantics or {}).get("suspend_group")
    if group:
        out.append("模板在暂存队列里（suspend_group = %s），主轨不跑" % group)

    if policy == "main":
        # 每个逻辑寄存器占用的编号（寄存器对和列表连隐含的一起算；通用寄存器的 31 号是零寄存器，不占位置）
        groups = []
        for parts in reg_groups(template).values():
            owner = parts[0]
            if owner["kind"] != "reg_gpr":
                used = used_numbers(template, owner, reg_number(word, parts), lists)
            else:
                n = reg_number(word, parts)
                if (owner["is_mem_base"] or owner["is_mem_index"]) and n == 31 and not owner["allow_sp"]:
                    out.append("访存的%s %s 是 31 号：这位不可以是 SP（allow_sp 为假），只能是零寄存器，地址是 0"
                               % ("基址" if owner["is_mem_base"] else "变址", owner["name"]))
                used = set() if n == 31 else used_numbers(template, owner, n, lists)
            groups.append((owner, used))
        out += ["同类寄存器撞号：%s" % text for text in collisions(groups, template["semantics"], semantics)]
    return out


def collisions(groups, tsem, semantics):
    """同类寄存器撞号的说明列表。groups 是 [(主位域, {占用的编号})]；tsem 是模板库自己记的语义标记，semantics 是 sidecar 记录。"""
    mem = semantics or {}
    out = []
    for i, (a, used_a) in enumerate(groups):
        for b, used_b in groups[i + 1:]:
            if a["kind"] != b["kind"] or not used_a & used_b:
                continue
            base, other = (a, b) if a["is_mem_base"] else (b, a) if b["is_mem_base"] else (None, None)
            names = {a["name"], b["name"]}
            if mem.get("mem_class") == "exclusive" and mem.get("real_is_store") and "Rs" in names:
                how = "独占存储的状态寄存器与%s相同" % ("基址" if "Rn" in names else "数据寄存器")
            elif base is not None and (tsem.get("has_writeback") or "W" in other["access"] or other["is_mem_index"]):
                how = "访存的基址与%s相同" % ("变址" if other["is_mem_index"]
                                         else "带回写的数据寄存器" if tsem.get("has_writeback") else "要写的数据寄存器")
            elif names == {"Rt", "Rt2"} and (tsem.get("is_load") or tsem.get("is_store")):
                how = "成对访存的两个数据寄存器相同（Rt == Rt2）"
            else:
                how = "%s 与 %s 相同" % (a["name"], b["name"])
            same = sorted(used_a & used_b)
            out.append("%s（%s）" % (how, "、".join("x%d" % n for n in same) if a["kind"] == "reg_gpr"
                                    else "%s、%s 都是 %s" % (a["name"], b["name"], "、".join(str(n) for n in same))))
    return out


# ---------------------------------------------------------------- 中间表示与打包

ENV_KEYS = ("x", "v", "sp", "nzcv", "mem_seed", "fpcr", "fpsr")


def make_env_profile(name, x=None, v=None, sp=0, nzcv=0, mem_seed=0, fpcr=0, fpsr=0):
    """环境画像：各通用寄存器、向量寄存器、SP、标志位的初始值，沙箱镜像的种子，浮点状态寄存器。不给的寄存器全是 0。
    返回 OrderedDict，字段就是 build_ir 的 env_profile 要的全部内容。"""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("环境画像要有名字（非空字符串）")
    return OrderedDict([("name", name), ("x", list(x) if x is not None else [0] * 31),
                        ("v", [list(r) for r in v] if v is not None else [[0, 0]] * 32), ("sp", sp), ("nzcv", nzcv),
                        ("mem_seed", mem_seed), ("fpcr", fpcr), ("fpsr", fpsr)])


def check_env_profile(env):
    """环境画像的取值范围：31 个 X、32 个 V（各两个 64 位半部）、64 位的 SP 与种子、32 位的标志位与浮点状态。出错抛 ValueError。"""
    if not isinstance(env, dict) or not isinstance(env.get("name"), str) or not env["name"].strip():
        raise ValueError("环境画像要是一个带 name 的对象")
    for key in ENV_KEYS:
        if key not in env:
            raise ValueError("环境画像缺 %s" % key)
    if len(env["x"]) != 31:
        raise ValueError("环境画像的 x 要有 31 个值（X0–X30），现在是 %d 个" % len(env["x"]))
    for k, v in enumerate(env["x"]):
        check_uint(v, MASK64, "环境画像的 x[%d]" % k)
    if len(env["v"]) != 32:
        raise ValueError("环境画像的 v 要有 32 个值（V0–V31），现在是 %d 个" % len(env["v"]))
    for k, r in enumerate(env["v"]):
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            raise ValueError("环境画像的 v[%d] 要是 [低 64 位, 高 64 位]" % k)
        check_uint(r[0], MASK64, "环境画像的 v[%d] 的低 64 位" % k)
        check_uint(r[1], MASK64, "环境画像的 v[%d] 的高 64 位" % k)
    check_uint(env["sp"], MASK64, "环境画像的 sp")
    check_uint(env["nzcv"], FULL32, "环境画像的 nzcv")
    check_uint(env["mem_seed"], MASK64, "环境画像的 mem_seed")
    check_uint(env["fpcr"], FULL32, "环境画像的 fpcr")
    check_uint(env["fpsr"], FULL32, "环境画像的 fpsr")


def build_ir(template, skeleton_word, reg_map, env_profile, slot_type, case_id, mem_base, mem_index=0,
             semantics=None, policy="main"):
    """打包 TestCase 之前先建中间表示。
    template 是模板库里的一条；skeleton_word 与 reg_map 交给 encode_with_regs 得到完整编码；env_profile 由 make_env_profile 生成；
    slot_type 是调用方定的槽位类型（非空字符串）；mem_base 是访存基址寄存器的值（一个整数，各基址位域都用它；或者
    {位域名或 (start, width): 整数}），mem_index 是变址寄存器的值。基址是 31 号而这位可以是 SP 时用环境画像的 sp；
    基址或变址落在别的寄存器上时，把它们的值盖到环境画像对应的 X 寄存器上。
    返回的中间表示里带着 check_insn 的结果（problems）。"""
    word = encode_with_regs(template, skeleton_word, reg_map)
    check_env_profile(env_profile)
    if not isinstance(slot_type, str) or not slot_type.strip():
        raise ValueError("slot_type 要是非空字符串")
    check_uint(case_id, FULL32, "case_id")
    check_uint(mem_index, MASK64, "mem_index")
    init_x, init_v = list(env_profile["x"]), [list(r) for r in env_profile["v"]]
    reg_map = OrderedDict((k if isinstance(k, str) else tuple(k), v) for k, v in reg_map.items())
    base, index = OrderedDict(), OrderedDict()
    for parts in reg_groups(template).values():
        owner = parts[0]                             # 主位域：是不是基址、能不能是 SP 这些标记都记在它上面
        if owner["kind"] != "reg_gpr":
            continue
        n = reg_number(word, parts)
        if n == 31 and not owner["allow_sp"]:
            continue                                  # 31 号且不可以是 SP：零寄存器，不占位置，也没有值可设
        if owner["is_mem_base"]:
            if isinstance(mem_base, dict):
                value = mem_base.get(owner["name"], mem_base.get((owner["start"], owner["width"])))
                if value is None:
                    raise ValueError("mem_base 里没有基址位域 %s（%d, %d）的值" % (owner["name"], owner["start"], owner["width"]))
            else:
                value = mem_base
            check_uint(value, MASK64, "mem_base")
            if n != 31:
                init_x[n] = value
            base["sp" if n == 31 else "x%d" % n] = value
        elif owner["is_mem_index"]:
            init_x[n] = mem_index
            index["x%d" % n] = mem_index
    return OrderedDict([
        ("case_id", case_id), ("kind", "pool"), ("template_uid", template["uid"]), ("mnemonic", template["mnemonic"]),
        ("top_group", template["top_group"]),
        ("skeleton_word", check_word(skeleton_word, "skeleton_word")), ("insn_word", word), ("slot_type", slot_type),
        ("reg_map", OrderedDict((k, reg_number(word, locate(template, k))) for k in reg_map)),
        ("fields", OrderedDict(("%s@%d" % (b["name"], b["start"]), field_of(word, b)) for b in template["bitfields"])),
        ("env_profile", env_profile),
        ("mem_base", base), ("mem_index", index),
        ("fpcr", env_profile["fpcr"]), ("fpsr", env_profile["fpsr"]), ("nzcv", env_profile["nzcv"]), ("mem_seed", env_profile["mem_seed"]),
        ("init_x", init_x), ("init_v", init_v), ("init_sp", env_profile["sp"]),
        ("problems", check_insn(template, word, semantics, policy)),
    ])


def pack_ir(ir, pack_testcase, allow_problems=False):
    """把中间表示交给 common/testcase.py 的 pack_testcase，得到 888 字节的 TestCase。
    problems 不为空时拒绝打包（allow_problems 为真才放行），免得明知不合规的编码进了用例集。"""
    if ir["problems"] and not allow_problems:
        raise ValueError("case %d（%s）的编码不合规，不打包：%s" % (ir["case_id"], ir["template_uid"], "；".join(ir["problems"])))
    return pack_testcase(ir["case_id"], [ir["insn_word"]], ir["init_x"], ir["init_sp"], ir["init_v"], ir["mem_seed"],
                         init_fpcr=ir["fpcr"], init_fpsr=ir["fpsr"], init_nzcv=ir["nzcv"])


# ---------------------------------------------------------------- 多指令序列（任务七 M2-a）：寄存器用法、访存信息、序列级校验与打包
#
# 一条多指令序列 = TestCase 的 code[0..L-1]，执行器在 code[L] 放 BRK #0；全部执行完时 pc_offset = 4 * L。
# 序列里各步的寄存器按角色硬隔离（见 check_seq 的说明），这里只做校验和打包，不负责挑选寄存器——挑选在 gen/gen_chain.py。

BRK0 = 0xD4200000
MAX_SEQ_STEPS = 16                        # 与 common/testcase.h 的 MAX_INSNS 相同
TESTCASE_CODE_OFFSET = 816                # struct TestCase 里 code[] 的字节偏移（tests/test_insn_utils.py 按字段表核对）
SANDBOX_ADDR, SANDBOX_SIZE = 0x10000000, 0x10000
SEQ_SAFE = (0x0100, 0xFF00)               # 访存安全区（相对沙箱起点的偏移）：两头各留 256 字节不碰护栏页，与 gen/env_profiles.py 相同
SEQ_SP_RANGE = (0x1000, 0xF000)           # 初始 SP 在沙箱里的落点（闭区间），且要 16 字节对齐
ENVELOPE_SPAN, ENVELOPE_ALIGN = 64, 16    # access_bytes 判不出时的保守包络：按 64 字节、16 字节对齐处理
ROLE_LIMITS = OrderedDict([("base_regs", 2), ("wb_regs", 2), ("hot_x", 4), ("hot_v", 4)])     # 寄存器角色最多几个
MEM_CLASSES = ("none", "load", "store", "atomic", "exclusive", "acq_rel", "pair_load", "pair_store", "simd_ldst", "literal_load",
               "prefetch", "mte_tag", "unknown")


def check_reg_roles(reg_roles):
    """寄存器角色分区（reg_roles 是 {base_regs: […], idx_reg: n 或 None, wb_regs: […], hot_x: […], hot_v: […]}）。
    返回 (整理成 OrderedDict 的角色, 问题列表)：编号要在范围内（通用寄存器 0–30，向量寄存器 0–31）、各自不重复，
    base_regs / idx_reg / wb_regs 两两不交，hot_x 不与它们相交，个数不超过 ROLE_LIMITS。缺的角色按空处理。"""
    roles, errors = OrderedDict([("base_regs", []), ("idx_reg", None), ("wb_regs", []), ("hot_x", []), ("hot_v", [])]), []
    if not isinstance(reg_roles, dict):
        return roles, ["reg_roles 要是一个对象"]
    for name, limit in ROLE_LIMITS.items():
        top = 30 if name != "hot_v" else 31
        vals = reg_roles.get(name)
        if vals is None:
            vals = []
        if not isinstance(vals, (list, tuple)):
            errors.append("%s 要是编号列表" % name)
            continue
        vals = list(vals)
        if any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= top for v in vals):
            errors.append("%s 里有超出 0–%d 的编号：%r" % (name, top, vals))
        if len(set(vals)) != len(vals):
            errors.append("%s 里有重复的编号：%r" % (name, vals))
        if len(vals) > limit:
            errors.append("%s 最多 %d 个，现在是 %d 个" % (name, limit, len(vals)))
        roles[name] = [v for v in vals if isinstance(v, int) and not isinstance(v, bool)]
    idx = reg_roles.get("idx_reg")
    if idx is not None:
        if isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx <= 30:
            errors.append("idx_reg 要是 0–30 的编号或 None，现在是 %r" % (idx,))
        else:
            roles["idx_reg"] = idx
    locked = set(roles["base_regs"]) | set(roles["wb_regs"]) | ({roles["idx_reg"]} if roles["idx_reg"] is not None else set())
    dup = sorted(set(roles["base_regs"]) & set(roles["wb_regs"]))
    if dup:
        errors.append("base_regs 与 wb_regs 重叠：%s" % "、".join("x%d" % n for n in dup))
    if roles["idx_reg"] in set(roles["base_regs"]) | set(roles["wb_regs"]):
        errors.append("idx_reg x%d 与 base_regs 或 wb_regs 重叠" % roles["idx_reg"])
    hit = sorted(set(roles["hot_x"]) & locked)
    if hit:
        errors.append("hot_x 与 base_regs / idx_reg / wb_regs 重叠：%s" % "、".join("x%d" % n for n in hit))
    return roles, errors


def seq_ops(template, insn_word):
    """一条编码的寄存器用法。返回 OrderedDict：
        reads_x / writes_x   读到 / 写到的通用寄存器编号集合（0–30；31 号是零寄存器的不算，是 SP 的另记在 sp_write / base 里）
        reads_v / writes_v   读到 / 写到的向量寄存器编号集合（寄存器列表连后面的成员一起算，按 32 回绕）
        sp_write             是否写 SP（某个通用寄存器位域是 31 号而这位又可以写 SP）
        zr_read              有没有通用寄存器操作数读的是零寄存器
        base                 访存基址寄存器的编号（SP 记 31；不访存，或基址是零寄存器时是 None）
        index                变址寄存器的编号（寄存器变址、后索引寄存器形式；没有是 None）
        wb                   基址被回写（前索引、后索引、后索引寄存器）时是基址编号，否则 None
    只看模板 bitfields[] 里记的 access、is_mem_base、is_mem_index、allow_sp 和汇编里的寄存器对 / 列表写法。"""
    word = check_word(insn_word, "insn_word")
    lists, groups = reg_lists(template), reg_groups(template)
    out = OrderedDict([("reads_x", set()), ("writes_x", set()), ("reads_v", set()), ("writes_v", set()), ("sp_write", False),
                       ("zr_read", False), ("base", None), ("index", None), ("wb", None)])
    base_writes = False
    for op in operands(template):
        owner = op["bitfield"]
        parts = groups.get(id(owner), [owner])
        n = reg_number(word, parts)
        if op["kind"] == "reg_gpr":
            if n == 31:
                if owner["allow_sp"]:
                    if "W" in owner["access"]:
                        out["sp_write"] = True
                    if owner["is_mem_base"]:
                        out["base"] = 31
                else:
                    out["zr_read"] = True
                continue
        nums = used_numbers(template, owner, n, lists)              # 寄存器对 / 列表连后面的成员一起算（CASP 的 <W(s+1)> 这种写法）
        key = "x"
        if op["kind"] != "reg_gpr":
            key = "v"
        if "R" in owner["access"]:
            out["reads_" + key] |= nums
        if "W" in owner["access"]:
            out["writes_" + key] |= nums
        if owner["is_mem_base"]:
            out["base"] = n
            base_writes = "W" in owner["access"]                # 基址位域标着 RW：这条指令回写基址（前 / 后索引）
        if owner["is_mem_index"]:
            out["index"] = n
    addr = addressing(template)
    if out["base"] is not None and base_writes or (out["base"] is not None and addr and addr["form"] in ("pre", "post", "regpost")):
        out["wb"] = out["base"]                                 # LD1 / LDnR 一族“多寄存器 + 后索引立即数”的写法是 ], <imm>（没有 #），寻址形式认成 base，但基址照样回写
    if addr and addr["form"] == "regpost":                    # 后索引寄存器形式：模板没把 Rm 标成变址，按角色找
        for op in operands(template):
            if op["kind"] == "reg_gpr" and op["role"] == "m" and reg_number(word, groups[id(op["bitfield"])]) != 31:
                out["index"] = reg_number(word, groups[id(op["bitfield"])])
    return out


def seq_mem(template, insn_word, semantics=None, access_hint=None):
    """一条编码的访存信息。不访存返回 None，否则 OrderedDict：
        form        寻址形式（addressing() 的 form）
        imm         立即数偏移的字节数（带符号；寄存器变址形式是 0；写死的后索引常数在 fixed 里，一并算进 imm）
        shift       寄存器变址要左移的位数
        index32     变址按 32 位处理（Wm 形式、UXTW / SXTW / LSL 的 32 位写法）；index_signed 时再符号扩展到 64 位
        span        访问字节数：sidecar 的 access_bytes，没有就取 access_hint（骨架池按反汇编算好的确切字节数），
                    再没有就按保守包络 64 字节
        envelope    span 是不是保守包络
        align       要求的自然对齐字节数（align_strict 或 envelope 时地址要按它对齐）
        strict      sidecar 的 align_strict
        writeback   基址是否被回写（前索引、后索引、后索引寄存器）
        pc_imm      PC 相对加载 / 预取的位移字节数（带符号）"""
    word = check_word(insn_word, "insn_word")
    sem = semantics or {}
    addr = addressing(template)
    if addr is None:
        return None
    access = sem.get("access_bytes")
    if access is None and isinstance(access_hint, int) and access_hint > 0:
        access = access_hint
    envelope = access is None
    out = OrderedDict([("form", addr["form"]), ("imm", 0), ("shift", 0), ("index32", False), ("index_signed", False),
                       ("span", access if access else ENVELOPE_SPAN), ("envelope", envelope),
                       ("align", (sem.get("align_bytes") or access or ENVELOPE_ALIGN)), ("strict", bool(sem.get("align_strict"))),
                       ("writeback", False), ("pc_imm", None)])
    if addr["form"] == "literal":
        b = addr["label"]
        v = field_of(word, b)
        out["pc_imm"] = (v - (1 << b["width"])) * addr["scale"] if v & (1 << (b["width"] - 1)) else v * addr["scale"]
        return out
    if addr["form"] == "regoff":
        fields = {b["start"]: b for b in nonreg_fields(template)}
        s = field_of(word, fields[12]) if 12 in fields else 0
        if 13 in fields and 15 in fields and fields[13]["width"] == 1 and fields[15]["width"] == 1:
            # <extend>[ <amount>]：option 占 15–13 三位（中间那位在合法编码里恒为 1，是固定位）：010 UXTW、011 LSL、110 SXTW、111 SXTX；
            # UXTW / SXTW 的变址按 32 位看。移位量：PRFM 的 32 位写法是 S × 3、SXTX 是 S × 8；LDR / STR 一族的 extend 写法按访问字节数
            opt = (field_of(word, fields[15]) << 2) | 0b10 | field_of(word, fields[13])
            out["index32"], out["index_signed"] = opt in (0b010, 0b110), opt == 0b110
            out["shift"] = s * ((8 if opt == 0b111 else 3) if template["mnemonic"].upper().startswith("PRFM") else (access or 8))
        else:                                                               # <Xm>[, LSL <amount>]：不移或按访问字节数
            out["shift"] = s * (access or 8)
        return out
    if addr["form"] == "post" and addr["field"] is None:
        out["imm"] = addr["fixed"]
    elif addr["field"] is not None:
        out["imm"] = offset_bytes(addr, field_of(word, addr["field"]), access)     # 倍数随访问字节数变而 access 判不出时它会抛 ValueError
    out["writeback"] = addr["form"] in ("pre", "post", "regpost")
    # 基址位域标着 RW 而寻址形式不是前 / 后索引的，只有 LD1 / LDnR 一族“多寄存器 + 后索引立即数”的写法（], <imm>，没有 #）：
    # 访问地址就是基址，回写量是访问的字节数
    if not out["writeback"] and any(b["is_mem_base"] and "W" in b["access"] for b in template["bitfields"]):
        out["form"], out["imm"], out["writeback"] = "post", out["span"], True
    return out


def mem_address(mem, base, index=None):
    """访存的有效地址与回写值（64 位无符号整数；不回写时回写值是 None）。base 是基址寄存器的值，寄存器变址形式给 index。"""
    if mem["form"] == "regoff":
        v = index & 0xFFFFFFFF if mem["index32"] else index & MASK64
        if mem["index32"] and mem["index_signed"] and v >> 31:
            v -= 1 << 32
        ea = (base + ((v << mem["shift"]) & MASK64)) & MASK64
        return ea, None
    if mem["form"] == "regpost":
        return base & MASK64, (base + (index & MASK64)) & MASK64
    if mem["form"] == "post":
        return base & MASK64, (base + mem["imm"]) & MASK64
    ea = (base + mem["imm"]) & MASK64
    return ea, (ea if mem["form"] == "pre" else None)


def check_seq(seq_ir, templates_by_uid, semantics_by_uid, *, code_page_size=4096, code_base_offset):
    """一条多指令序列是否合规：返回 (ok, errors)，errors 空列表就是合规。
    seq_ir 是 build_seq_ir 的返回值或同构的字典（steps、reg_roles、init_x、init_sp）；
    code_base_offset 是测试指令在代码页里的起始偏移（执行器 runner_el0.c 的 CODE_PROLOGUE_BYTES，现在是 8），
    必须由调用方按执行器的实际情况传入，这里不给默认值——PC 相对加载的落点全靠它。
    逐项校验 8 条不变量，哪条不满足都在 errors 里说明：
      1. 1 <= len(steps) <= 16；
      2. 每步的编码对它的模板合规（check_insn policy="main"：固定位、约束、寄存器编号上限、偶寄存器对、同类寄存器撞号、暂存队列）；
      3. 全序列不含 UDF、不含独占访问族（sidecar 的 mem_class == "exclusive"）、不在暂存队列里；
      4. 任何一步写入的通用寄存器（显式 W / RW 位域，寄存器对连 +1 的那个一起算，前 / 后索引回写的 Rn）都不碰
         base_regs、idx_reg，也不写 SP；
      5. 回写访存的基址只能是 wb_regs 里的；一个 wb_reg 只属于一条回写指令，除了它自己那一步，前后任何一步都不拿它当基址或变址
         （所以它在自己的回写步之前不会被写入：写它的只有那一步）；
      6. 每条访存的有效区间 [ea, ea + span) 落在沙箱安全区 [0x0100, 0xFF00) 里，回写的值也要在安全区里；span 取 sidecar 的
         access_bytes，没有就取这一步记的 access_bytes（骨架池算好的确切字节数），再没有按 64 字节保守包络；
         align_strict 为真或走保守包络时，ea 要按 align_bytes（包络按 16）对齐；不回写的访存基址只能是 base_regs 或 SP，
         以 SP 作基址时地址还要按访问字节数对齐；变址只能是 idx_reg；
      7. PC 相对加载（literal_load）第 k 步的落点 pc_target = code_base_offset + 4k + pc_imm 要满足
         0 <= pc_target 且 pc_target + span <= code_page_size；
      8. 初始 SP 16 字节对齐，且落在沙箱的 [0x1000, 0xF000] 里。"""
    if not isinstance(seq_ir, dict):
        return False, ["seq_ir 要是一个对象"]
    check_uint(code_page_size, 1 << 20, "code_page_size")
    check_uint(code_base_offset, code_page_size - 4, "code_base_offset")
    errors = []
    steps = seq_ir.get("steps")
    if not isinstance(steps, list):
        return False, ["不变量 1：steps 要是列表"]
    if not 1 <= len(steps) <= MAX_SEQ_STEPS:
        errors.append("不变量 1：步数 %d 不在 1 到 %d 之间" % (len(steps), MAX_SEQ_STEPS))
    roles, errs = check_reg_roles(seq_ir.get("reg_roles"))
    errors += ["寄存器角色：%s" % e for e in errs]
    protected = set(roles["base_regs"]) | set(roles["wb_regs"]) | ({roles["idx_reg"]} if roles["idx_reg"] is not None else set())
    init_x = seq_ir.get("init_x")
    if not (isinstance(init_x, (list, tuple)) and len(init_x) == 31 and all(isinstance(v, int) and 0 <= v <= MASK64 for v in init_x)):
        errors.append("init_x 要有 31 个 64 位值")
        init_x = [0] * 31
    sp = seq_ir.get("init_sp")
    if isinstance(sp, bool) or not isinstance(sp, int) or not 0 <= sp <= MASK64:
        errors.append("init_sp 要是 64 位值，现在是 %r" % (sp,))
        sp = SANDBOX_ADDR + 0xC000
    if sp % 16 or not SEQ_SP_RANGE[0] <= sp - SANDBOX_ADDR <= SEQ_SP_RANGE[1]:
        errors.append("不变量 8：初始 SP %#x 没有 16 字节对齐，或不在沙箱的 [%#x, %#x] 里" % (sp, SEQ_SP_RANGE[0], SEQ_SP_RANGE[1]))
    name = lambda n: "sp" if n == 31 else "x%d" % n
    where = lambda v: "沙箱+%#x" % v if v >= 0 else "沙箱-%#x" % -v          # 相对沙箱起点的偏移的可读写法（负数是沙箱之前）
    infos, wb_owner = [], {}
    for k, st in enumerate(steps):
        tag = "第 %d 步" % (k + 1)
        if not isinstance(st, dict):
            errors.append("%s：不是对象" % tag)
            infos.append(None)
            continue
        uid, tpl = st.get("uid"), templates_by_uid.get(st.get("uid"))
        sem = (semantics_by_uid or {}).get(uid)
        if tpl is None:
            errors.append("%s：模板库里没有 %r" % (tag, uid))
            infos.append(None)
            continue
        tag = "第 %d 步（%s）" % (k + 1, tpl["mnemonic"])
        try:
            word = check_word(st.get("insn_word"), "第 %d 步的 insn_word" % (k + 1))
        except ValueError as ex:
            errors.append(str(ex))
            infos.append(None)
            continue
        probs = check_insn(tpl, word, sem, "main")
        if probs:
            errors.append("不变量 2：%s check_insn 不通过：%s" % (tag, "；".join(probs)))
        if tpl["mnemonic"].upper() == "UDF" or tpl["group_path"][0] == "reserved":
            errors.append("不变量 3：%s 是 UDF（模板库 reserved/ 组的未定义对照），多指令序列里不放" % tag)
        if (sem or {}).get("mem_class") == "exclusive":
            errors.append("不变量 3：%s 是独占访问族（sidecar 的 mem_class == exclusive），多指令主轨不放" % tag)
        if (sem or {}).get("suspend_group"):
            errors.append("不变量 3：%s 在暂存队列里（suspend_group = %s），多指令主轨不放" % (tag, sem["suspend_group"]))
        ops = seq_ops(tpl, word)
        if ops["sp_write"]:
            errors.append("不变量 4：%s 写 SP" % tag)
        own = {ops["wb"]} if ops["wb"] in roles["wb_regs"] else set()       # 回写步写自己的 wb_reg 是允许的
        hit = sorted((ops["writes_x"] - own) & (protected | {31}))
        if hit:
            errors.append("不变量 4：%s 写入受保护的寄存器 %s" % (tag, "、".join(name(n) for n in hit)))
        try:
            mem = seq_mem(tpl, word, sem, st.get("access_bytes"))
        except ValueError as ex:
            errors.append("不变量 6：%s：%s" % (tag, ex))
            mem = None
        if mem and mem["form"] != "literal":
            b, i = ops["base"], ops["index"]
            if mem["writeback"]:
                if b is None or b == 31:
                    errors.append("不变量 5：%s 是回写访存，基址不是通用寄存器" % tag)
                elif b not in roles["wb_regs"]:
                    errors.append("不变量 5：%s 是回写访存，基址 %s 不在 wb_regs 里（回写只能写 wb_regs）" % (tag, name(b)))
                elif b in wb_owner:
                    errors.append("不变量 5：wb_reg %s 被第 %d、%d 步两条回写指令共用" % (name(b), wb_owner[b] + 1, k + 1))
                else:
                    wb_owner[b] = k
            elif b is not None and b != 31 and b not in roles["base_regs"]:
                errors.append("不变量 6：%s 的访存基址 %s 不在 base_regs 里" % (tag, name(b)))
            if i is not None and i != roles["idx_reg"]:
                errors.append("不变量 6：%s 的变址寄存器 %s 不是 idx_reg" % (tag, name(i)))
        infos.append((tag, tpl["mnemonic"], ops, mem))
    for k, info in enumerate(infos):
        if info is None:
            continue
        tag, _, ops, mem = info
        for r in (ops["base"], ops["index"]):
            if r is not None and r in wb_owner and wb_owner[r] != k:
                errors.append("不变量 5：第 %d 步又拿 wb_reg %s 当基址 / 变址（它属于第 %d 步的回写）" % (k + 1, name(r), wb_owner[r] + 1))
        if mem is None or mem["form"] == "literal":
            continue
        if ops["base"] is None:
            errors.append("不变量 6：%s 访存但没有基址寄存器" % tag)
            continue
        b = ops["base"]
        ea, wb = mem_address(mem, sp if b == 31 else init_x[b], None if ops["index"] is None else init_x[ops["index"]])
        rel = ea - SANDBOX_ADDR
        span = mem["span"]
        if not SEQ_SAFE[0] <= rel or rel + span > SEQ_SAFE[1]:
            errors.append("不变量 6：%s 的访问区间 [%s, %s) 不在安全区 [沙箱+%#x, 沙箱+%#x) 内"
                          % (tag, where(rel), where(rel + span), SEQ_SAFE[0], SEQ_SAFE[1]))
        if (mem["strict"] or mem["envelope"]) and ea % mem["align"]:
            errors.append("不变量 6：%s 要求 %d 字节对齐，访问地址 %#x（%s）没有对齐" % (tag, mem["align"], ea, where(rel)))
        if b == 31 and ea % span:
            errors.append("不变量 6：%s 以 SP 作基址，访问地址 %#x 没有按访问字节数（%d）对齐" % (tag, ea, span))
        if wb is not None and not SEQ_SAFE[0] <= wb - SANDBOX_ADDR < SEQ_SAFE[1]:
            errors.append("不变量 6：%s 回写的地址 %#x（%s）不在安全区 [沙箱+%#x, 沙箱+%#x) 内"
                          % (tag, wb, where(wb - SANDBOX_ADDR), SEQ_SAFE[0], SEQ_SAFE[1]))
    for k, info in enumerate(infos):
        if info is not None and info[3] is not None and info[3]["form"] == "literal":
            target = code_base_offset + 4 * k + info[3]["pc_imm"]
            if target < 0 or target + info[3]["span"] > code_page_size:
                errors.append("不变量 7：第 %d 步（%s）PC 相对加载的落点是代码页内偏移 %d（宽 %d 字节），不在 [0, %d) 里"
                              % (k + 1, info[1], target, info[3]["span"], code_page_size))
    return not errors, errors


def build_seq_ir(step_specs, reg_roles, env_profile, case_id, templates_by_uid, semantics_by_uid, extra=None, *,
                 code_page_size=4096, code_base_offset):
    """多指令序列的中间表示（打包 TestCase 之前）。
    step_specs 每一项是一个对象：uid（模板）、skeleton_word（骨架池里的骨架）、reg_map（{位域名或 (start, width): 编号}，交给
    encode_with_regs）、slot_type（非空字符串）、access_bytes（可选，骨架池记的确切访问字节数）、anchor（可选，是不是桶锚点），
    其余键原样带着。reg_roles 是寄存器角色分区（check_reg_roles），env_profile 由 make_env_profile 生成，extra 里的键放到返回值顶层。
    返回 OrderedDict：case_id、kind = "chain"、words、insn_count、steps（每步带编码、位域、寄存器用法、访存信息）、reg_roles、
    env_profile、fpcr、fpsr、nzcv、mem_seed、init_x、init_v、init_sp、problems（check_seq 的问题，空列表就是合规），以及 extra 的各键。
    编码对模板不合规时直接抛 ValueError；序列级的问题只记在 problems 里，由 pack_seq_ir 把关。"""
    check_env_profile(env_profile)
    check_uint(case_id, FULL32, "case_id")
    roles, errs = check_reg_roles(reg_roles)
    if errs:
        raise ValueError("寄存器角色不合规：%s" % "；".join(errs))
    steps = []
    for k, spec in enumerate(step_specs):
        if not isinstance(spec, dict):
            raise ValueError("第 %d 步要是对象" % (k + 1))
        tpl = templates_by_uid.get(spec.get("uid"))
        if tpl is None:
            raise ValueError("第 %d 步：模板库里没有 %r" % (k + 1, spec.get("uid")))
        if not isinstance(spec.get("slot_type"), str) or not spec["slot_type"].strip():
            raise ValueError("第 %d 步的 slot_type 要是非空字符串" % (k + 1))
        sem = (semantics_by_uid or {}).get(spec["uid"])
        word = encode_with_regs(tpl, spec.get("skeleton_word"), spec.get("reg_map") or {})
        st = OrderedDict(spec)
        st.update([("index", k), ("mnemonic", tpl["mnemonic"]), ("insn_word", word),
                   ("reg_map", OrderedDict((key, reg_number(word, locate(tpl, key))) for key in (spec.get("reg_map") or {}))),
                   ("fields", OrderedDict(("%s@%d" % (b["name"], b["start"]), field_of(word, b)) for b in tpl["bitfields"])),
                   ("ops", seq_ops(tpl, word)), ("mem", seq_mem(tpl, word, sem, spec.get("access_bytes")))])
        st.setdefault("anchor", False)
        steps.append(st)
    ir = OrderedDict(extra or ())
    ir.update([("case_id", case_id), ("kind", "chain"), ("words", [st["insn_word"] for st in steps]), ("insn_count", len(steps)),
               ("steps", steps), ("reg_roles", roles), ("env_profile", env_profile["name"]),
               ("fpcr", env_profile["fpcr"]), ("fpsr", env_profile["fpsr"]), ("nzcv", env_profile["nzcv"]), ("mem_seed", env_profile["mem_seed"]),
               ("init_x", list(env_profile["x"])), ("init_v", [list(r) for r in env_profile["v"]]), ("init_sp", env_profile["sp"]), ("problems", [])])
    ir["_templates"], ir["_semantics"] = templates_by_uid, semantics_by_uid or {}
    ir["problems"] = check_seq(ir, templates_by_uid, semantics_by_uid, code_page_size=code_page_size, code_base_offset=code_base_offset)[1]
    return ir


def pack_seq_ir(seq_ir, pack_testcase_fn, *, code_page_size=4096, code_base_offset):
    """把多指令序列的中间表示交给 common/testcase.py 的 pack_testcase 打包成 888 字节的 TestCase：
    code[0..L-1] 是各步的编码，code[L] 是 BRK #0（0xD4200000），再往后由 pack_testcase 补齐。
    打包前再跑一遍 check_seq（以传入的 code_base_offset 为准），有任何问题都拒绝打包。"""
    if seq_ir.get("kind") != "chain" or "_templates" not in seq_ir:
        raise ValueError("pack_seq_ir 要的是 build_seq_ir 生成的中间表示")
    if seq_ir["problems"]:
        raise ValueError("case %d 的多指令序列不合规，不打包：%s" % (seq_ir["case_id"], "；".join(seq_ir["problems"])))
    ok, errors = check_seq(seq_ir, seq_ir["_templates"], seq_ir["_semantics"], code_page_size=code_page_size, code_base_offset=code_base_offset)
    if not ok:
        raise ValueError("case %d 的多指令序列不合规，不打包：%s" % (seq_ir["case_id"], "；".join(errors)))
    words, n = list(seq_ir["words"]), seq_ir["insn_count"]
    if len(words) != n or not 1 <= n <= MAX_SEQ_STEPS:
        raise ValueError("case %d 的步数 %d 不对" % (seq_ir["case_id"], n))
    blob = pack_testcase_fn(seq_ir["case_id"], words, seq_ir["init_x"], seq_ir["init_sp"], seq_ir["init_v"], seq_ir["mem_seed"],
                            init_fpcr=seq_ir["fpcr"], init_fpsr=seq_ir["fpsr"], init_nzcv=seq_ir["nzcv"])
    code = [int.from_bytes(blob[TESTCASE_CODE_OFFSET + 4 * k:TESTCASE_CODE_OFFSET + 4 * k + 4], "little") for k in range(n + 1)]
    if code[:n] != words or code[n] != BRK0:
        raise ValueError("case %d 打包出来的 code[] 与序列不一致：%s" % (seq_ir["case_id"], " ".join("%08X" % c for c in code)))
    return blob


# ---------------------------------------------------------------- 操作数、寻址形式与访问字节数（骨架池与环境画像共用）

# 汇编模板里的占位符 <…>；寄存器操作数的几种写法见 operands()
PH_RE = re.compile(r"<([^<>]+)>")
GPR_PH = re.compile(r"^([XW])([a-z]\d?)(\|.*)?$")                # <Xd>、<Wt1>、<Xn|SP>、<Wd|WSP>
SIMD_PH = re.compile(r"^([VBHSDQ])([a-z]\d?)(\+\d+)?$")          # <Vd>、<Vn+2>、<Ht>、<Qt1>
ROLE_PH = re.compile(r"^[a-z]\d?$")                              # 单独的角色：<V><d>、<R><n>、D<d> 里的 <d>、<n>
ARR_PH = re.compile(r"^\s*\.(<T[a-z]?>|\d*[BHSD])")              # 寄存器后面的排布：.<T>（随 size / Q 变）或写死的 .16B、.4S
WIDTH_BYTES = {"B": 1, "H": 2, "S": 4, "D": 8, "Q": 16}           # 标量形式的宽度字母 → 字节数
ELEM_BYTES = {"b": 1, "h": 2, "s": 4, "d": 8}                    # 排布里的元素字母（llvm-mc 的小写写法）→ 元素字节数
# llvm-mc 反汇编文本里的寄存器：v0.16b、v0.s[2]、v0.16b - v3.16b（区间）、标量 d0 / q1、通用寄存器 x3 / w4 / sp / wzr。
# 前面不能紧挨着字母、数字、下划线或小数点，免得把 #0x2a 里的 x2 当成寄存器
TOK_RE = re.compile(r"(?<![a-z0-9_.])(?:v(\d+)\.(\d*)([bhsd])(?:\[(\d+)\])?(?:\s*-\s*v(\d+)\.\d*[bhsd])?"
                    r"|([bhsdq])(\d+)|([xw])(\d+|sp|zr)|sp)")


def operands(template):
    """汇编模板里的寄存器操作数，按出现顺序。每一项是 OrderedDict：
        kind        reg_gpr / reg_simd
        role        汇编里的角色（d、n、m、a、t、t2…），对应的位域叫 R<role>
        bitfield    主位域（bitfields[] 里的那一项）
        members     这个操作数实际占几个连续的寄存器：单独一个寄存器是 1，寄存器对 / 列表是 2–4
        arrange     写死的排布（"16B"、"4S"…）；随 size / Q 位变化的（<T>、<Ta>）和标量形式是 None
        scalar      标量形式的宽度字母（B / H / S / D / Q，如 <Dd>、D<d>）；向量形式是 None
        indexed     通道形式（<Vm>.<T>[<index>]）
        can_sp      通用寄存器可以写成 SP（<Xn|SP>、<Wd|WSP>）
    连用的几个寄存器只记一项：{ <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T> } 的 <Vt2>、<Vt3> 没有自己的位域，归到 <Vt>，
    <Vn+1>、<Vn+2> 这种写法同理。定位不到位域，或者位域的类型对不上，抛 ValueError。"""
    parts = template["asm_template"].split(None, 1)
    body = parts[1] if len(parts) > 1 else ""
    fields = {b["name"]: b for b in reg_fields(template)}
    toks = [(m.start(), m.end(), m.group(1)) for m in PH_RE.finditer(body)]
    out, i = [], 0
    while i < len(toks):
        start, end, inner = toks[i]
        kind = role = scalar = plus = can_sp = None
        m = GPR_PH.match(inner)
        if m:
            kind, role, can_sp = "reg_gpr", m.group(2), bool(m.group(3))
        else:
            m = SIMD_PH.match(inner)
            if m:
                kind, role, plus = "reg_simd", m.group(2), m.group(3)
                scalar = None if m.group(1) == "V" else m.group(1)
            elif inner in ("V", "R") and i + 1 < len(toks) and ROLE_PH.match(toks[i + 1][2]):
                kind, role = "reg_simd", toks[i + 1][2]                 # <V><d>；<R><n> 是通用或 SIMD 寄存器，看位域
                i, end = i + 1, toks[i + 1][1]
            else:
                m = ROLE_PH.match(inner)
                if m and start > 0 and body[start - 1] in WIDTH_BYTES and (start < 2 or not body[start - 2].isalnum()):
                    kind, role, scalar = "reg_simd", inner, body[start - 1]    # D<d>、S<n> 这种宽度字母在尖括号外面的写法
        if kind is None:
            i += 1
            continue
        rest = body[end:next((t[0] for t in toks if t[0] >= end), len(body))]
        ma = ARR_PH.match(rest)
        arrange = None
        if ma:                                            # 写死的排布：.16B、.4S
            arrange = ma.group(1)
            end += ma.end()
        elif rest.strip() == "." and i + 1 < len(toks) and re.fullmatch(r"T[a-z]?", toks[i + 1][2]):
            i, end = i + 1, toks[i + 1][1]                # 排布本身是一个占位符：<Vd>.<Ts>[<index>]、<Vd>.<T>，随 size / Q 变
        rest = body[end:next((t[0] for t in toks if t[0] >= end), len(body))]
        bit, members = fields.get("R" + role), 1
        if plus:
            members = int(plus) + 1
        elif bit is None and len(role) == 2 and role[1].isdigit():     # <Vt2>、<Vt3>：连用寄存器里的第 2、3 个，没有自己的位域
            bit, members = fields.get("R" + role[0]), int(role[1])
        if bit is None or (bit["kind"] != kind and inner != "R"):
            raise ValueError("%s 的汇编操作数 <%s> 在 bitfields[] 里定位不到对应的%s位域" % (
                template["uid"], inner, "通用寄存器" if kind == "reg_gpr" else "SIMD 寄存器"))
        kind = bit["kind"]
        hit = [op for op in out if op["bitfield"] is bit]
        if hit:                                                        # 同一个位域又出现一次：<Vn> 与 <Vn+1>、<Vn+2> 是一个列表
            hit[0]["members"] = max(hit[0]["members"], members)
        else:
            out.append(OrderedDict([("kind", kind), ("role", role), ("bitfield", bit), ("members", members),
                                    ("arrange", arrange), ("scalar", scalar),
                                    ("indexed", rest.lstrip().startswith("[")), ("can_sp", bool(can_sp))]))
        i += 1
    return out


def nonreg_fields(template):
    """不对应寄存器的位域（立即数、移位量、配置位、条件码…）：不在任何一个逻辑寄存器里的那些，顺序同 bitfields[]。"""
    reg = {id(p) for parts in reg_groups(template).values() for p in parts}
    return [b for b in template["bitfields"] if id(b) not in reg]


ADDRESS_FORMS = ("base", "imm", "pre", "post", "regpost", "regoff", "literal")
# 偏移立即数位域的名字 → (是不是补码, 乘几倍才是字节数)。imm12 的倍数是访问字节数，由调用方给（None）
OFFSET_FIELDS = OrderedDict([("imm12", (False, None)), ("imm9", (True, 1)), ("imm7", (True, None))])
PAIR_RE = re.compile(r"(?:ldp|stp|ldnp|stnp|ldpsw)$", re.I)            # 成对访存：imm7 按单个寄存器的大小缩放，访问字节数是两个的和


def addressing(template):
    """访存指令的寻址形式。不访存（汇编里既没有含 <Xn|SP> 的方括号，也没有 <label>）返回 None，否则返回 OrderedDict：
        form     base     只有基址：[<Xn|SP>]、[<Xn|SP>[, #0]]
                 imm      基址加可选的立即数：[<Xn|SP>[, #<pimm>]]、[, #<simm>]、[, #<imm>]
                 pre      前索引：[<Xn|SP>, #<imm>]!（访问地址就是写回值）
                 post     后索引，立即数：[<Xn|SP>], #<imm>（或写死的常数，如 LD1 的 #8）
                 regpost  后索引，寄存器：[<Xn|SP>], <Xm>
                 regoff   基址加变址寄存器：[<Xn|SP>, <Xm>[, LSL <amount>]]
                 literal  PC 相对：<label>
        field    偏移立即数的位域（imm12 / imm9 / imm7）；没有立即数位域的形式是 None
        signed   立即数是不是补码
        scale    立即数乘几倍才是字节数（imm9 是 1，预取的 imm12 是 8）；imm12 和成对访存的 imm7 记 None：倍数随模板变，
                 见 offset_bytes（imm12 是访问字节数，imm7 是访问字节数的一半）
        pair     是不是成对访存（LDP / STP / LDNP / STNP / LDPSW）
        fixed    写死的偏移字节数（如 LD1 后索引的 #8），没有是 0
        label    literal 形式的 19 位位移位域"""
    asm = template["asm_template"]
    fields = {b["name"]: b for b in template["bitfields"] if b["kind"] == "imm"}
    # PC 相对的访存与预取才是 literal；ADR / ADRP 的 <label> 只是算一个地址出来，不访存
    if "<label>" in asm and (template["semantics"]["is_memory"] or "PRF" in template["mnemonic"]):
        return OrderedDict([("form", "literal"), ("field", None), ("signed", True), ("scale", 4), ("pair", False), ("fixed", 0),
                            ("label", fields.get("imm19"))])
    if "[<Xn|SP>" not in asm:
        return None
    i, depth, j = asm.index("[<Xn|SP>"), 0, asm.index("[<Xn|SP>")
    while j < len(asm):                        # 找到包住基址的最外层方括号的右括号（里面有嵌套的可选方括号）
        depth += asm[j] == "["
        depth -= asm[j] == "]"
        if depth == 0:
            break
        j += 1
    inner = asm[i + len("[<Xn|SP>"):j].strip("[]").strip()
    after = asm[j + 1:]
    pre = after.lstrip().startswith("!")
    mpost = re.match(r"\s*!?\s*,\s*(#(<[a-z0-9]+>|\d+)|<Xm>)", after)
    name = next((n for n in OFFSET_FIELDS if n in fields), None)
    signed, scale = OFFSET_FIELDS[name] if name else (False, 1)
    if name == "imm12" and "PRF" in template["mnemonic"]:
        scale = 8                                                  # 预取的 12 位立即数固定按 8 字节缩放（没有访问字节数）
    field, fixed = (fields[name] if name else None), 0
    if pre:
        form = "pre"
    elif mpost:
        if mpost.group(1) == "<Xm>":
            form = "regpost"
        else:
            form = "post"
            if re.fullmatch(r"\d+", mpost.group(2) or ""):     # 写死的常数（如 LD1 后索引的 #8）：没有位域
                field, fixed = None, int(mpost.group(2))
    elif "<Xm>" in inner:
        form = "regoff"
    elif "<" in inner:
        form = "imm"
    else:
        form, field = "base", None
    return OrderedDict([("form", form), ("field", field), ("signed", signed if field else False),
                        ("scale", scale if field else 1), ("pair", bool(PAIR_RE.fullmatch(template["mnemonic"]))), ("fixed", fixed), ("label", None)])


def offset_bytes(addr, field_value, access_bytes):
    """寻址形式 addr 里，偏移立即数取某个值时对应的字节数（带符号）。
    imm12 按访问字节数缩放、成对访存的 imm7 按单个寄存器的大小缩放（访问字节数的一半），倍数随模板变的这两个由 access_bytes 给。"""
    b = addr["field"]
    if b is None:
        return addr["fixed"]
    if addr["scale"] is None and not (isinstance(access_bytes, int) and access_bytes > 0):
        raise ValueError("这条访存的偏移立即数按访问字节数缩放，access_bytes 要给正整数（现在是 %r）" % (access_bytes,))
    v = field_value & ((1 << b["width"]) - 1)
    if addr["signed"] and v & (1 << (b["width"] - 1)):
        v -= 1 << b["width"]
    mult = addr["scale"] if addr["scale"] is not None else (access_bytes // 2 if addr["pair"] else access_bytes)
    return v * mult


def reg_tokens(asm_text):
    """llvm-mc 反汇编文本里的寄存器，按出现顺序（助记符之后、注释之前）。每一项是 OrderedDict：
        kind      reg_gpr / reg_simd
        number    寄存器编号（sp / wsp / xzr / wzr 记 31）
        esize     元素或标量的字节数（v0.16b 是 1，d3 是 8，q1 是 16）
        count     一个寄存器里有几个元素（标量是 1）
        indexed   通道形式（v0.s[2]）
    v0.16b - v3.16b 这样的区间展开成 4 个。顺序与 operands() 里把列表展开之后的样子一一对应。"""
    parts = asm_text.split("//")[0].split(None, 1)
    out = []
    for m in TOK_RE.finditer(parts[1] if len(parts) > 1 else ""):
        if m.group(1) is not None:
            lo, hi = int(m.group(1)), int(m.group(5) or m.group(1))
            for n in range(lo, hi + 1):
                out.append(OrderedDict([("kind", "reg_simd"), ("number", n), ("esize", ELEM_BYTES[m.group(3)]),
                                        ("count", int(m.group(2) or 1)), ("indexed", m.group(4) is not None)]))
        elif m.group(6) is not None:
            out.append(OrderedDict([("kind", "reg_simd"), ("number", int(m.group(7))), ("esize", WIDTH_BYTES[m.group(6).upper()]),
                                    ("count", 1), ("indexed", False)]))
        else:                                                         # x3、w4、sp、wsp、xzr、wzr
            letter, g = m.group(8), m.group(9)
            out.append(OrderedDict([("kind", "reg_gpr"), ("number", 31 if g is None or g in ("sp", "zr") else int(g)),
                                    ("esize", 4 if letter == "w" else 8), ("count", 1), ("indexed", False)]))
    return out


def ldst_bytes(asm_text):
    """LD1–LD4 / ST1–ST4（含 LDnR、STnR 一族）一次访问的字节数，按 llvm-mc 的反汇编文本算：
    每个向量寄存器操作数各取 count × 元素字节数（通道形式每个寄存器只取一个元素）。不是这类指令返回 None。"""
    mn = asm_text.split("//")[0].split(None, 1)[0].lower()
    if not re.fullmatch(r"(?:ld|st)[1-4]r?", mn):
        return None
    regs = [t for t in reg_tokens(asm_text) if t["kind"] == "reg_simd"]
    return sum(t["esize"] if t["indexed"] else t["esize"] * t["count"] for t in regs) if regs else None
