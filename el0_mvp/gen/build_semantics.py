#!/usr/bin/env python3
"""gen/build_semantics.py —— 生成“指令行为语义 sidecar”：data/instruction_semantics_v1.jsonl（另附人读的 .md）。

    python3 -I gen/build_semantics.py                     # 写 data/instruction_semantics_v1.jsonl 与 .md
    python3 -I gen/build_semantics.py --check             # 不写文件：带在目录里的 sidecar 与重新生成的结果逐字节相同才返回 0
    python3 -I gen/build_semantics.py --xml-dir <目录> --templates <jsonl> --out <jsonl> --md <md>

模板库 a64_templates_v1.jsonl 是封板的、只读的，它的语义标记又是按 XML 整页粗记的（LD1 和 ST1 的 is_load / is_store
同时为真）。这里不改模板库，另出一份按 uid 索引的 sidecar，只收真正影响生成和判定的字段，每一条都有出处：

  uid, mnemonic, group           取自模板库（group 是 group_path 的最后一段）
  mem_class                      none / load / store / atomic / exclusive / acq_rel / pair_load / pair_store / simd_ldst /
                                 literal_load / prefetch / mte_tag / unknown
  real_is_load, real_is_store    这条指令是不是真的读、写内存。按规范各指令页 Operation 伪代码里访问描述符的 memop 定：
                                 AtomicOp / FPAtomicOp / RCW 读写都有，ExLDST / GPR / ASIMD 看它的 MemOp 参数
  access_bytes                   一次执行访问的字节总数（成对的访存算两个寄存器的和）；判不出确切数字的是 null
  align_bytes                    自然对齐字节数（AArch64.Mem[]：成对且非独占的访存按单个寄存器的大小对齐，其余按整次访问）
  align_rule                     非对齐地址报不报对齐故障、按哪条规则（AArch64.UnalignedAccessFaults()）：
                                   none      普通访存，不报
                                   lse2      exclusive / atomicop：!FEAT_LSE2 || !AllInSCAGranule(address, size)
                                   block16   acqsc / acqpc / relsc：SCTLR_ELx.nAA == 0 时每个寄存器的访问要落在同一个 16 字节块里
                                   always    rcw / ls64 / AccessType_GCS：不对齐就报
                                   tag16     MTE 标签存储：AArch64.MemTagWrite() 要求地址按 16 字节粒度对齐
  affected_by_lse2               align_rule 是 lse2 或 block16。lse2 是规范明文；block16 的规范字面只看 nAA，
                                 但实测没有 FEAT_LSE2 的机器上 LDAR / STLR 在 16 字节块内不对齐也报 SIGBUS，有 FEAT_LSE2 的照常执行
  align_strict                   现有单指令生成器（gen_single.py）要不要把它的偏移和变址取访问字节数的整数倍：
                                 mem_class 是 atomic / exclusive / acq_rel 的，以及 align_rule 是 always 的（rcw、ls64、GCS 访问，不对齐就报）
  suspend_group                  null / "pauth" / "mte"：整族挂起、不进任何指令池的模板（README 第 12 节的暂存队列）。
                                 文件头 suspend_groups 里 whole_family 为 true 的组（pauth）整族都挂，连分支 / 提示 / 非 EL0 的也算；
                                 为 false 的组（mte）只挂结构候选里的模板
  pauth                          只有 pauth 组才有：role（sign / auth / strip / auth_load / generate）、用到哪把密钥、
                                 uses_process_key、requires_valid_pac、affected_by_fpac
  state_note                     特殊语义的标签列表，各标签的含义写在文件头的 state_note_tags 里
  acc_desc                       规范伪代码里创建访问描述符的调用（证据），例如 "GPR(MemOp_LOAD)"；acc_desc_how 是按哪一级匹配到页面里的伪代码
  reads_nzcv                     执行时要不要读 NZCV：Operation 伪代码里有 ConditionHolds(cond)，或者读了 PSTATE.N / Z / C / V（赋值不算）；
                                 null 表示没有 XML 页面或找不到伪代码。依据写在 reads_nzcv_basis（2026-12-25 为任务六任务 4 的“读标志位整数”路由加的）
  decode_undef                  规范解码段里让这条编码未定义的全部条件（if … then EndOfDecode(Decode_UNDEF)，嵌套的 if 已展平）：
                                status      ok（条件都解析了）/ none（解码段没有这样的条件）/ unparsed（有解析不了的，原文记在 unparsed）/
                                            no_encoding（页面上找不到这条模板的 <encoding>）
                                stmts       [{text, ast, feats, ps}]：条件原文、可求值的 AST（gen/decode_gates.py）、引用的特性、所在的伪代码块
                                fields      条件里引用的位域 → [start, width]，位置取自规范页的寄存器图
                                unparsed    解析不了的条件或语句原文（带特性项的在文件头 coverage.decode_undef_unparsed_with_feats 里计数，不为 0 要人看）
                                feats_all   少了它这条模板的每一个编码都未定义的特性（整条编码都要的）
                                feats_part  少了它只有一部分编码未定义的特性（要看位域取值，如 FCVTZS (scalar, fixed-point) 的 immh IN {'001x'}）
                                             以上两个在这条模板自己的取值空间里逐个编码归纳（gen/decode_gates.analyze）；
                                             没写死的位太多、枚举不了时 analysis 记 not_enumerated，feats 全部记进 feats_part
                                has_reserved 特性齐全时也有未定义的编码（保留编码，如 immh == '0001'）
                                feats_extra feats_all 里有、模板的 required_features 里没有的特性
                                feats_part_uncovered  feats_part 里有、required_features 里没有的：模板会分到缺这个特性的机器所在的桶，
                                            只有逐条编码判断才能把在它上面未定义的取值挡住（不为 0 的模板列在摘要 .md 里）
                                为什么要收：封板的模板库只有方框上的约束和整条模板的 required_features，“按位域取值才要求某个特性”的条件两边都没有。
                                2026-12-25 Stage 2B Phase 1 因此在 pi-4b-4（没有 FEAT_FP16）上出了一批 fcvtzs h, h, #16 的 SIGILL。
                                骨架池和 gen/run_s2_stages.py 用它逐条编码判断：在某个特性集下未定义的骨架不发给对应的机器
                                （2026-12-25 为任务六任务 6 的熔断补的；条件的解析与求值见 gen/decode_gates.py）

覆盖范围：模板库里 EL0、有 XML 页面、非分支 / 系统 / SVE / SME、llvm_status 是 pass_all 的模板（不看机器支不支持，
以后加机器不用重新生成），加上暂存队列里整族挂起的模板（PAuth 里有 25 条是分支 / 提示 / 非 EL0 指令）。

判定依据全部取自 Arm 机读规范 ISA_A64_xml_A_profile-2026-09：各指令页的 Operation 伪代码，以及 shared_pseudocode.xml 里的
CreateAccDesc*（访问描述符构造函数）、AArch64.UnalignedAccessFaults()、AArch64.Mem[]、AArch64.MemTagRead() / MemTagWrite()、
Authenticate()。页面按 <ps name="A64.<group_path>.<NAME>"> 找到本模板那一段伪代码；找不到就依次退到同组同助记符、同组、整页，
用的是哪一级记在 acc_desc_how 里。

输入是数据文件，路径用参数传入，用 -I 隔离模式运行；不在 XML 目录里跑任何东西。
"""
import argparse
import hashlib
import html
import importlib.util
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_NAME = "ISA_A64_xml_A_profile-2026-09"
DEFAULT_XML_DIR = os.path.join(EL0_MVP_DIR, "..", SPEC_NAME, SPEC_NAME)
DEFAULT_TEMPLATES = os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl")

MEM_CLASSES = ("none", "load", "store", "atomic", "exclusive", "acq_rel", "pair_load", "pair_store", "simd_ldst",
               "literal_load", "prefetch", "mte_tag", "unknown")
ALIGN_RULES = OrderedDict([
    ("none", "普通访存，非对齐地址不报对齐故障"),
    ("lse2", "独占 / 原子访问（accdesc.exclusive || accdesc.atomicop）：!IsFeatureImplemented(FEAT_LSE2) || !AllInSCAGranule(address, size)"),
    ("block16", "带 acquire / release 语义的访问（acqsc / acqpc / relsc）：SCTLR_ELx.nAA == 0 时每个寄存器的访问要落在同一个 16 字节块里。"
                "规范字面与 FEAT_LSE2 无关；实测没有 LSE2 的机器上 LDAR / STLR 在 16 字节块内不对齐也报 SIGBUS，有 LSE2 的照常执行"),
    ("always", "rcw、ls64 或 AccessType_GCS 的访问：不对齐就报"),
    ("tag16", "MTE 标签存储：AArch64.MemTagWrite() 要求地址按 16 字节粒度（TAG_GRANULE）对齐；标签读取（MemTagRead）不要求，地址向下取整"),
])
STRICT_CLASSES = ("atomic", "exclusive", "acq_rel")
NOTE_TAGS = OrderedDict([
    ("exclusive_store", "独占存储。单条指令的用例里只走得到“失败”路径：每条用例末尾的 BRK → 信号返回走 AArch64_ExceptionReturn()，"
                        "里面有 ClearExclusiveLocal()，本地监视器在下一条用例之前已被清掉"),
    ("exclusive_load", "独占加载。读取本身总是成功，监视器在下一条用例之前被清（同 exclusive_store）"),
    ("sp_base_capable", "访存基址可以用 SP（基址位域 allow_sp）"),
    ("sp_write_capable", "结果寄存器或回写可以落到 SP 上（reg_gpr 位域 allow_sp 且访问含 W）"),
    ("literal_load", "PC 相对的字面量加载：地址 = 指令地址 + 19 位偏移 × 4"),
    ("prefetch_no_result", "预取：没有架构上可见的结果寄存器或内存变化"),
    ("gcs_access", "访问类型是 AccessType_GCS（Guarded Control Stack 的内存页），非对齐即报对齐故障"),
    ("mte_config_dependent", "MTE 标签指令：行为依赖标签内存和内核的标签检查配置（README 第 12 节）"),
])
PAUTH_ROLES = OrderedDict([
    ("sign", "计算 PAC 并写进指针的高位（PAC*）"),
    ("auth", "校验指针里的 PAC：通过则还原指针，不通过则按 FEAT_FPAC 报异常或把指针改坏（AUT*、带校验的分支与返回）"),
    ("strip", "无条件去掉高位（XPAC*），不用密钥"),
    ("auth_load", "先从内存加载指针再校验（LDRAA / LDRAB）"),
    ("generate", "只把算出来的 PAC 放进目标寄存器，不改任何指针（PACGA，用通用密钥 GA）"),
])
SUSPEND_GROUPS = OrderedDict([
    ("pauth", OrderedDict([
        ("family", "有状态 / 配对指令"),
        ("features", ["FEAT_PAuth"]), ("whole_family", True),      # 只看 FEAT_PAuth 本身；FEAT_PAuth_LR 的 17 条是另一族，不在这里
        ("reason", "结果依赖每个进程随机的密钥；实现了 FEAT_FPAC 的机器上校验类指令校验失败必报异常（Authenticate() 里调 AArch64_PACFailException()）"),
    ])),
    ("mte", OrderedDict([
        ("family", "有状态 / 配对指令"),
        ("features", ["FEAT_MTE", "FEAT_MTE2", "FEAT_MTE3"]), ("whole_family", False),
        ("reason", "行为依赖标签内存和内核的标签检查配置；标签指令要配成“写标签 → 读标签”的序列才有可比性"),
    ])),
])

# MTE 标签访存：一次执行碰多少字节（标签内存与数据内存合计），依据各指令页 Operation 里的 MemTag / Mem 调用
MTE_BYTES = {"LDG": (16, "1 次标签读取"), "STG": (16, "1 次标签写入"), "ST2G": (32, "2 次标签写入（address 与 address + 16）"),
             "STZG": (128, "数据清零 8 × TAG_GRANULE = 128 字节，外加 1 次标签写入"),
             "STZ2G": (256, "数据清零 16 × TAG_GRANULE = 256 字节，外加 2 次标签写入"),
             "STGP": (16, "写入 128 位数据（两个 X 寄存器），外加 1 次标签写入"),
             "LDGM": (None, "成块读标签，块大小是 4 × 2^GMID_EL1.BS，随实现而定"),
             "STGM": (None, "成块写标签，块大小是 4 × 2^GMID_EL1.BS，随实现而定"),
             "STZGM": (None, "成块清零并写标签，块大小是 4 × 2^DCZID_EL0.BS，随实现而定")}
MTE_REGISTER_OPS = ("ADDG", "SUBG", "IRG", "GMI", "SUBP", "SUBPS")
PAIR_GROUPS = ("ldstpair_off", "ldstpair_post", "ldstpair_pre", "ldstnapair_offs")
CALL_RE = re.compile(r"(CreateAccDesc\w+)\s*\(")
# 规范页寄存器图与 <encoding> 里的方框、<iclass>、伪代码块
BOX_RE = re.compile(r"<box ([^>]*?)(/>|>(.*?)</box>)", re.S)
C_RE = re.compile(r'<c(?: colspan="(\d+)")?\s*/>|<c(?: colspan="(\d+)")?>(.*?)</c>', re.S)
ICLASS_RE = re.compile(r'<iclass name="([^"]*)"[^>]*>(.*?)</iclass>', re.S)
REGDIAGRAM_RE = re.compile(r"<regdiagram\b[^>]*>(.*?)</regdiagram>", re.S)
ENCODING_RE = re.compile(r'<encoding name="([^"]+)"[^>]*>(.*?)</encoding>', re.S)
PS_RE = re.compile(r'<ps name="([^"]+)"[^>]*>(.*?)</ps>', re.S)
DECODE_RE = re.compile(r'<pstext[^>]*\bsection="Decode"[^>]*>(.*?)</pstext>', re.S)
FEAT_RE = re.compile(r"IsFeatureImplemented\((FEAT_\w+)\)")


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dg = load_mod("decode_gates", "decode_gates.py")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_templates(path):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def structural_candidate(row):
    """不看机器支不支持，只看模板自身的筛选条件（与 gen_single.select_pool 里挂起队列之后的几项相同）。"""
    s = row["semantics"]
    return (s["min_el"] == "EL0" and row["xml_file"] is not None
            and not (s["is_branch"] or s["is_system"] or s["uses_sve"] or s["uses_sme"])
            and row["validation"]["llvm_status"] == "pass_all")


def suspend_group_of(row):
    """引用到某个整族挂起的特性的模板归入那一组（特性名要精确对上 features 里的某一个）。
    whole_family 的组（PAuth）连分支 / 提示 / 非 EL0 的模板一起挂起，留给以后排序列；其余的组（MTE）只挂结构候选里的模板。"""
    for group, info in SUSPEND_GROUPS.items():
        if not info["whole_family"] and not structural_candidate(row):
            continue
        if set(row["required_features"]) & set(info["features"]):
            return group
    return None


class Pages:
    """各指令页里的伪代码块：[(ps 名, secttype, 去掉标签后的文本)]，按页缓存。"""

    def __init__(self, xml_dir):
        self.xml_dir, self.cache = xml_dir, {}
        self.raw_cache, self.ic_cache = {}, {}

    def raw(self, xml_file):
        """规范页的原文（blocks() 用去掉标签的文本，寄存器图要用原文）。"""
        if xml_file not in self.raw_cache:
            try:
                with open(os.path.join(self.xml_dir, xml_file), "r", encoding="utf-8") as f:
                    self.raw_cache[xml_file] = f.read()
            except OSError as ex:
                sys.exit("读不到规范页面 %s：%s" % (os.path.join(self.xml_dir, xml_file), ex))
        return self.raw_cache[xml_file]

    @staticmethod
    def boxes(text):
        """一段寄存器图 / 一个 <encoding> 里的方框 → [(属性表, 方框里的位串)]。位串只有 0 / 1，可变方框是空串。"""
        out = []
        for m in BOX_RE.finditer(text):
            if m.group(2) == "/>":                                     # <box …/>：没有内容
                out.append((dict(re.findall(r'(\w+)="([^"]*)"', m.group(1))), ""))
                continue
            digits = "".join(c.group(3) or "" for c in C_RE.finditer(m.group(3)))  # 自闭合的 <c colspan="n"/> 不贡献位
            out.append((dict(re.findall(r'(\w+)="([^"]*)"', m.group(1))), re.sub(r"\s+", "", digits)))
        return out

    @staticmethod
    def span(attrs, digits):
        """方框的 (最低位号, 宽度)：宽度取 width 属性，没有就数位串，再没有算 1 位。"""
        width = int(attrs["width"]) if "width" in attrs else max(1, len(digits))
        return int(attrs["hibit"]) - width + 1, width

    @classmethod
    def fixed_bits(cls, box_list, named):
        """方框里写死的位 → (mask, value)。named 为 False 取不具名的方框（寄存器图的固定位），为 True 取具名的（<encoding> 里
        区分各编码用的那几个位域）。两种都要求位串只有 0 / 1 且与宽度相同。"""
        mask = value = 0
        for attrs, digits in box_list:
            if ("name" in attrs) != named or not digits or not re.fullmatch(r"[01]+", digits) or len(digits) != cls.span(attrs, digits)[1]:
                continue
            start, width = cls.span(attrs, digits)
            for k, ch in enumerate(digits):                           # 位串高位在前
                mask |= 1 << (start + width - 1 - k)
                value |= int(ch) << (start + width - 1 - k)
        return mask, value

    def iclasses(self, xml_file):
        """页面 <classes> 下每个 <iclass>：寄存器图里不具名、写死 0 / 1 的方框 (fixed_mask, fixed_value)，位域的位置
        names {名: (start, width)}（寄存器图的具名方框，加上各 <encoding> 里出现的），各 <encoding> 自己写死的位
        encodings {名: (mask, value)}，类里的伪代码块 ps [(ps 名, 解码段文本)]。按页缓存。"""
        if xml_file not in self.ic_cache:
            out = []
            for m in ICLASS_RE.finditer(self.raw(xml_file)):
                body = m.group(2)
                names = OrderedDict()
                rd = REGDIAGRAM_RE.search(body)
                diagram = self.boxes(rd.group(1) if rd else "")
                for attrs, digits in diagram:
                    if "name" in attrs and re.fullmatch(r"\w+", attrs["name"]):
                        names[attrs["name"]] = self.span(attrs, digits)
                fm, fv = self.fixed_bits(diagram, named=False)
                encodings = OrderedDict()
                for e in ENCODING_RE.finditer(body):
                    enc_boxes = self.boxes(e.group(2))
                    encodings[e.group(1)] = self.fixed_bits(enc_boxes, named=True)
                    for attrs, digits in enc_boxes:                   # 只在某个 <encoding> 里出现的位域（如 op）也要能定位
                        if "name" in attrs and attrs["name"] not in names:
                            names[attrs["name"]] = self.span(attrs, digits)
                ps = []
                for p in PS_RE.finditer(body):
                    dec = "\n".join(html.unescape(re.sub(r"<[^>]+>", "", t)) for t in DECODE_RE.findall(p.group(2)))
                    if dec.strip():
                        ps.append((p.group(1), dec))
                out.append(OrderedDict([("name", m.group(1)), ("fixed_mask", fm), ("fixed_value", fv), ("names", names),
                                        ("encodings", encodings), ("ps", ps)]))
            self.ic_cache[xml_file] = out
        return self.ic_cache[xml_file]

    def encodings(self, row):
        """这条模板在它的规范页上所在的全部 <iclass>（模板名就是 <encoding name>）。找不到返回 []。"""
        if row["xml_file"] is None:
            return []
        return [ic for ic in self.iclasses(row["xml_file"]) if row["name"] in ic["encodings"]]

    def blocks(self, xml_file):
        if xml_file not in self.cache:
            try:
                with open(os.path.join(self.xml_dir, xml_file), "r", encoding="utf-8") as f:
                    s = f.read()
            except OSError as ex:
                sys.exit("读不到规范页面 %s：%s" % (os.path.join(self.xml_dir, xml_file), ex))
            out = []
            for m in re.finditer(r'<ps name="([^"]+)"([^>]*)>(.*?)</ps>', s, re.S):
                kind = re.search(r'secttype="([^"]*)"', m.group(2))
                out.append((m.group(1), kind.group(1) if kind else None, html.unescape(re.sub(r"<[^>]+>", "", m.group(3)))))
            self.cache[xml_file] = out
        return self.cache[xml_file]

    def operation(self, row, needle="CreateAccDesc"):
        """本模板的 Operation 伪代码：返回 (文本, 用的是哪一级匹配)。找不到返回 (None, None)。
        默认只取含访问描述符构造调用的块（needle="CreateAccDesc"）；needle 给 None 时取该级别全部的块。"""
        group = "A64." + ".".join(row["group_path"]) + "."
        stages = (("精确", lambda n: n == group + row["name"]),
                  ("同组同助记符", lambda n: n.startswith(group + row["mnemonic"] + "_")),
                  ("同组", lambda n: n.startswith(group)),
                  ("整页", lambda n: True))
        blocks = self.blocks(row["xml_file"])
        for how, pred in stages:
            hit = [t for n, _, t in blocks if pred(n) and (needle is None or needle in t)]
            if hit:
                return "\n".join(hit), how
        return None, None


def split_args(text):
    """按顶层逗号切开参数表（括号里的逗号不算）。"""
    args, depth, cur = [], 0, []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if text.strip() or args:
        args.append("".join(cur).strip())
    return args


def constructor_calls(text):
    """伪代码里的访问描述符构造调用 → [(构造函数名, [参数…])]。"""
    out = []
    for m in CALL_RE.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += text[i] in "([{"
            depth -= text[i] in ")]}"
            i += 1
        out.append((m.group(1), [re.sub(r"\s+", " ", a) for a in split_args(text[m.end():i - 1])]))
    return out


def is_pair(row):
    """两个数据寄存器的成对访存（LDP / STP / LDNP / STNP / LDTP / STTP / LDAP / STLP / LDXP / STXP）。"""
    return row["group_path"][-1] in PAIR_GROUPS or bool(re.search(r"<[XWQDS]t1>, <[XWQDS]t2>", row["asm_template"]))


def memory_semantics(row, pages, problems):
    """访存相关的字段。返回 (OrderedDict 各字段, 证据字符串列表)。"""
    none = OrderedDict(mem_class="none", real_is_load=False, real_is_store=False, access_bytes=None, access_bytes_basis=None,
                       align_bytes=None, align_rule="none", affected_by_lse2=False, align_strict=False, acc_desc=[], acc_desc_how=None)
    mn, group, s = row["mnemonic"], row["group_path"][-1], row["semantics"]
    has_base = any(b["is_mem_base"] for b in row["bitfields"])
    if "PRF" in mn and not has_base:                    # PRFM <label>：PC 相对的预取，没有访问描述符
        return OrderedDict(none, mem_class="prefetch"), []
    if mn in MTE_REGISTER_OPS or not (s["is_memory"] or has_base):
        return none, []                                  # 不访存（ADDG / IRG 这些只改寄存器，归在 MTE 组里是为了整族挂起）
    if row["xml_file"] is None:                          # 没有 XML 页面的模板只因为整族挂起才收进来，访存语义无从核对
        if not (s["is_load"] or s["is_store"] or s["is_atomic"]):
            return none, []
        out = OrderedDict(none, mem_class="unknown")
        problems.append((row["uid"], "没有 XML 页面，访存语义判不了"))
        return out, []
    text, how = pages.operation(row)
    if text is None:                                     # 有访存操作数、页面里却没有访问描述符：预取一类
        if "PRF" in mn:                                   # PRFM / PRFUM / RPRFM：只预取，没有访问描述符
            return OrderedDict(none, mem_class="prefetch"), []
        out = OrderedDict(none, mem_class="unknown")
        problems.append((row["uid"], "有访存操作数，但 %s 里没找到访问描述符" % row["xml_file"]))
        return out, []
    calls = constructor_calls(text)
    ctors = sorted({c for c, _ in calls})
    memops = sorted({a[0] for _, a in calls if a and a[0].startswith("MemOp_")})
    acc = ["%s(%s)" % (c.replace("CreateAccDesc", ""), a[0] if a else "无参数") for c, a in calls]
    if len(memops) > 1:
        problems.append((row["uid"], "同一段伪代码里既有 %s" % " 又有 ".join(memops)))
    load, store, rule = "MemOp_LOAD" in memops, "MemOp_STORE" in memops, "none"
    size, basis, mem_class = s["memory_access_bytes"], None, None    # 模板库按页记的访问字节数（成对的是两个寄存器的和）

    if "CreateAccDescLDGSTG" in ctors:                   # MTE 标签访存
        (size, basis), mem_class = MTE_BYTES[mn], "mte_tag"
        rule = "none" if load else "tag16"
    elif any(c in ctors for c in ("CreateAccDescAtomicOp", "CreateAccDescFPAtomicOp", "CreateAccDescRCW")):
        load = store = True                              # 读-改-写：这几个构造函数里 read = write = TRUE
        mem_class, rule = "atomic", "always" if "CreateAccDescRCW" in ctors else "lse2"
    elif "CreateAccDescExLDST" in ctors:
        mem_class, rule = "exclusive", "lse2"
    elif any(c in ctors for c in ("CreateAccDescAcqRel", "CreateAccDescLDAcqPC", "CreateAccDescLOR", "CreateAccDescASIMDAcqRel")):
        mem_class, rule = "acq_rel", "block16"
        load = load or "CreateAccDescLDAcqPC" in ctors   # LDAcqPC 的构造函数里写死 read = TRUE
    elif "CreateAccDescGCS" in ctors:
        mem_class, rule = "store" if store else "load", "always"
    elif "MemOp_PREFETCH" in memops:
        mem_class = "prefetch"
    elif group == "loadlit":
        mem_class = "literal_load"
    elif "CreateAccDescASIMD" in ctors:
        mem_class = "simd_ldst"
    elif "CreateAccDescGPR" in ctors:
        mem_class = ("pair_" if is_pair(row) else "") + ("store" if store else "load")
    else:
        mem_class = "unknown"
        problems.append((row["uid"], "访问描述符 %s 没有归类的规则" % "、".join(ctors)))
    if mem_class == "prefetch":
        size = None
    elif mem_class != "mte_tag":
        basis = "模板库 a64_templates_v1.jsonl 的 semantics.memory_access_bytes"
        if size is None and re.search(r"<Qt1>, <Qt2>", row["asm_template"]):
            size, basis = 32, "两个 Q 寄存器各 16 字节（模板库只记到 16，这一条是 null）"
    pair_not_exclusive = is_pair(row) and mem_class not in ("exclusive", "mte_tag")
    return OrderedDict([
        ("mem_class", mem_class), ("real_is_load", bool(load)), ("real_is_store", bool(store)),
        ("access_bytes", size), ("access_bytes_basis", basis if size is not None else None),
        ("align_bytes", None if size is None and mem_class != "mte_tag" else
         (16 if mem_class == "mte_tag" else (size // 2 if pair_not_exclusive else size))),
        ("align_rule", rule), ("affected_by_lse2", rule in ("lse2", "block16")),
        ("align_strict", mem_class in STRICT_CLASSES or rule == "always"),
        ("acc_desc", sorted(set(acc))), ("acc_desc_how", how),
    ]), []


def pauth_semantics(row):
    """PAuth 模板的角色和密钥。密钥按助记符里的字母认：I = APIA / APIB，D = APDA / APDB，Z 是修饰符为 0 的变体。"""
    mn = row["mnemonic"]
    if mn == "PACGA":
        role, key = "generate", "GA"
    elif mn.startswith("XPAC"):
        role, key = "strip", None
    elif mn.startswith("LDRA"):
        role, key = "auth_load", "A" if mn == "LDRAA" else "B"
    elif mn.startswith(("PAC", "AUT")):                      # PACIA / AUTIZB / PACDZA / PACIB1716 …
        body = re.sub(r"^(PAC|AUT)", "", mn)                  # IA、IZA、IB1716、DZB、DZA …
        letter = next(ch for ch in body if ch in "AB")        # I → APIA / APIB，D → APDA / APDB；Z 是修饰符为 0 的变体
        role, key = ("sign" if mn.startswith("PAC") else "auth"), ("D" if body.startswith("D") else "") + letter
    else:                                                    # BRAAZ / BRABZ / BLRAA / BLRAB / RETAA / RETAB / ERETAA / ERETAB
        body = re.sub(r"^(BL?R|ERET|RET)", "", mn)            # AAZ、ABZ、AA、AB：第一个字母是修饰符，第二个才是密钥
        role, key = "auth", body[1]
    return OrderedDict([
        ("role", role), ("key", key),
        ("uses_process_key", role != "strip"),                # 密钥由内核按进程随机给，跨进程、跨机器都比不了
        ("requires_valid_pac", role in ("auth", "auth_load")),
        # Authenticate()：IsFeatureImplemented(FEAT_FPACCOMBINE) || (IsFeatureImplemented(FEAT_FPAC) && !is_combined) 时校验失败调 AArch64_PACFailException()
        ("affected_by_fpac", role in ("auth", "auth_load") and row["semantics"]["min_el"] == "EL0"),
    ])


def state_notes(row, mem):
    notes = []
    if mem["mem_class"] == "exclusive":
        notes.append("exclusive_store" if mem["real_is_store"] else "exclusive_load")
    if any(b["is_mem_base"] and b["allow_sp"] for b in row["bitfields"]):
        notes.append("sp_base_capable")
    if any(b["kind"] == "reg_gpr" and b["allow_sp"] and "W" in b["access"] for b in row["bitfields"]):
        notes.append("sp_write_capable")
    if mem["mem_class"] == "literal_load":
        notes.append("literal_load")
    if mem["mem_class"] == "prefetch":
        notes.append("prefetch_no_result")
    if any(a.startswith("GCS(") for a in mem["acc_desc"]):
        notes.append("gcs_access")
    if mem["mem_class"] == "mte_tag" or row["mnemonic"] in MTE_REGISTER_OPS:
        notes.append("mte_config_dependent")
    return notes


# 标志位的赋值（写）：PSTATE.N = …、PSTATE.NZCV = …；等号后面不能再跟等号，免得把 == 比较当成赋值删掉
FLAG_WRITE_RE = re.compile(r"PSTATE\.(?:N|Z|C|V|NZCV)\s*=[^=]")
# 伪代码里 // 到行尾的注释：SETF8 的 Operation 里有 “//PSTATE.C unchanged;”，不是读
COMMENT_RE = re.compile(r"//[^\n]*")


def reads_nzcv_of(row, pages):
    """这条指令的执行要不要读 NZCV。依据是规范各指令页 Operation 伪代码：
      · 有 ConditionHolds(cond)：带 <cond> 操作数的指令（CSEL、CCMP、FCSEL 一族）靠它按 NZCV 求条件；
      · 读了 PSTATE.N / Z / C / V（或 PSTATE.NZCV）而没有写成赋值：ADC、SBC 一族读进位 C。
    只看伪代码文本，不做完整的 ASL 分析：写在别的共享函数里的读法看不到，这样的指令目前库里没有（AXFLAG / XAFLAG、MRS NZCV 是系统指令，不在覆盖范围）。
    返回 (True / False / None（没有 XML 页面或找不到伪代码）, 依据文字)。"""
    if row["xml_file"] is None:
        return None, None
    text, how = pages.operation(row, None)
    if text is None:
        return None, None
    body = FLAG_WRITE_RE.sub(" ", COMMENT_RE.sub(" ", text))
    if "ConditionHolds(" in body:
        return True, "Operation 伪代码里有 ConditionHolds(cond)（%s匹配）" % how
    m = re.search(r"PSTATE\.(?:N|Z|C|V)\b|PSTATE\.NZCV", body)
    if m:
        return True, "Operation 伪代码里读 %s（%s匹配）" % (m.group(0), how)
    return False, "Operation 伪代码里没有 ConditionHolds，也没有读 PSTATE.N/Z/C/V（%s匹配）" % how


def decode_undef_of(row, pages, problems):
    """规范解码段里让这条编码未定义的全部条件（字段含义见文件头 decode_undef）。
    伪代码块按 <encoding name="模板名"> 找：模板名就是规范页上的编码名，它所在的 <iclass> 里的 <ps> 就是它的解码段
    （一个类里几个编码共用一个块时，块名是其中一个编码的名字，例如 ADDS_64S 用 ADDS_32S 的块）。
    解析不了的条件照实记在 unparsed 里；带特性项的条件解析不了时另外记进 problems——那意味着有编码可能在缺特性的机器上未定义而这里看不出来。"""
    rec = OrderedDict([("status", "no_encoding"), ("iclass", []), ("ps", []), ("pattern_match", None), ("fields", OrderedDict()),
                       ("stmts", []), ("unparsed", []), ("feats_all", []), ("feats_part", []), ("feats_extra", []),
                       ("feats_part_uncovered", []), ("has_reserved", False), ("analysis", "ok")])
    found = pages.encodings(row)
    if not found:
        return rec
    names, ps, pm, pv = OrderedDict(), [], 0, 0
    for ic in found:
        for n, posn in ic["names"].items():
            if n in names and names[n] != posn:
                problems.append((row["uid"], "位域 %s 在规范页上定位不一：%s 与 %s" % (n, names[n], posn)))
            names.setdefault(n, posn)
        em, ev = ic["encodings"][row["name"]]
        pm, pv = pm | ic["fixed_mask"] | em, pv | ic["fixed_value"] | ev
        for name, text in ic["ps"]:
            if (name, text) not in ps:
                ps.append((name, text))
    for b in row["bitfields"]:                                        # 规范页上没定位到的位域退到模板库记的 (start, width)
        if b["name"] not in names:
            names[b["name"]] = (b["start"], b["width"])
    mask, fixed = int(row["encoding"]["mask"], 16), int(row["encoding"]["fixed"], 16)
    rec["pattern_match"] = bool(pm & mask == pm and pv & pm == fixed & pm)     # 规范页写死的位，模板库也都写死成同样的值
    stmts, unparsed = [], []
    for name, text in ps:
        try:
            for ast, stext in dg.parse_decode(text):
                missing = sorted(dg.names_of(ast) - set(names))
                if missing:
                    raise dg.Unsupported("条件里的位域 %s 不是编码位域（%s）" % ("、".join(missing), stext))
                stmts.append(OrderedDict([("text", stext), ("ast", ast), ("feats", sorted(dg.feats_of(ast))), ("ps", name)]))
        except dg.Unsupported as ex:
            unparsed.append("%s：%s" % (name, ex))
            if FEAT_RE.search(text):
                problems.append((row["uid"], "解码段里有带特性项的条件没能解析：%s（%s）" % (ex, name)))
    # 归纳到模板一级：在这条模板自己的取值空间里看（同一个伪代码块常被几种形式共用，别的形式的条件在这里可能根本成立不了）
    enc = row["encoding"]
    mask, fixed = int(enc["mask"], 16) | int(enc["soft_mask"], 16), int(enc["fixed"], 16) | (int(enc["soft_value"], 16) & int(enc["soft_mask"], 16))
    rec.update(dg.analyze([(s["ast"], s["text"]) for s in stmts], names, mask, fixed))
    rec["feats_extra"] = sorted(set(rec["feats_all"]) - set(row["required_features"]))
    rec["feats_part_uncovered"] = sorted(set(rec["feats_part"]) - set(row["required_features"]))
    rec["fields"] = OrderedDict((n, list(names[n])) for n in sorted(set().union(*[dg.names_of(s["ast"]) for s in stmts]))) if stmts else {}
    for s in stmts:                                                  # 自检：记下来的位置表足以给每一条条件求值
        try:
            dg.eval_cond(s["ast"], 0, rec["fields"], set())
        except dg.Unsupported as ex:
            raise AssertionError("%s 的条件 %s 用记下的位域位置求不了值：%s" % (row["uid"], s["text"], ex))
    rec.update(iclass=[ic["name"] for ic in found], ps=[n for n, _ in ps], stmts=stmts, unparsed=unparsed,
               status="unparsed" if unparsed else ("ok" if stmts else "none"))
    return rec


def build(rows, xml_dir, templates_path):
    pages, records, problems, by_uid = Pages(xml_dir), [], [], {r["uid"]: r for r in rows}
    covered = [r for r in rows if structural_candidate(r) or suspend_group_of(r)]
    for r in covered:
        group = suspend_group_of(r)
        mem, _ = memory_semantics(r, pages, problems)
        rec = OrderedDict([("uid", r["uid"]), ("mnemonic", r["mnemonic"]), ("group", r["group_path"][-1]), ("xml_file", r["xml_file"])])
        rec.update(mem)
        rec["suspend_group"] = group
        if group == "pauth":
            rec["pauth"] = pauth_semantics(r)
        rec["state_note"] = state_notes(r, mem)
        rec["reads_nzcv"], rec["reads_nzcv_basis"] = reads_nzcv_of(r, pages)
        rec["decode_undef"] = decode_undef_of(r, pages, problems)
        records.append(rec)

    def differ(x):                                     # 与模板库 V1 的 is_load / is_store 不一致（V1 按整页粗记）
        s = by_uid[x["uid"]]["semantics"]
        return x["mem_class"] not in ("none", "unknown", "prefetch") and (x["real_is_load"], x["real_is_store"]) != (s["is_load"], s["is_store"])

    header = OrderedDict([
        ("kind", "header"), ("schema_version", 1), ("generator", "gen/build_semantics.py"), ("spec", SPEC_NAME),
        ("templates", os.path.basename(templates_path)), ("templates_sha256", sha256_of(templates_path)),
        ("coverage", OrderedDict([
            ("rule", "EL0、有 XML 页面、非分支 / 系统 / SVE / SME、llvm_status 是 pass_all 的模板，加上暂存队列里整族挂起的模板"),
            ("templates", len(records)),
            ("by_mem_class", OrderedDict((c, n) for c, n in sorted(Counter(x["mem_class"] for x in records).items()) if c != "none")),
            ("none", sum(1 for x in records if x["mem_class"] == "none")),
            ("v1_flags_differ", sum(1 for x in records if differ(x))),
        ])),
        ("mem_class_values", list(MEM_CLASSES)),
        ("align_rule_values", ALIGN_RULES),
        ("suspend_groups", SUSPEND_GROUPS),
        ("pauth_role_values", PAUTH_ROLES),
        ("state_note_tags", NOTE_TAGS),
        ("reads_nzcv_rule", "执行时要不要读 NZCV：Operation 伪代码里有 ConditionHolds(cond)，或者读了 PSTATE.N / Z / C / V（赋值不算）；"
                            "null 表示没有 XML 页面或找不到伪代码。依据写在 reads_nzcv_basis 里"),
        ("reads_nzcv_templates", sum(1 for x in records if x["reads_nzcv"] is True)),
        ("decode_undef_rule", "规范解码段里 if … then EndOfDecode(Decode_UNDEF) 的全部条件，嵌套的 if 展平成合取；位域位置取自规范页的寄存器图。"
                              "骨架池与 gen/run_s2_stages.py 用它逐条编码判断：在某个特性集下未定义的编码不发给缺那个特性的机器"),
        ("decode_undef_status", OrderedDict(sorted(Counter(x["decode_undef"]["status"] for x in records).items()))),
        ("decode_undef_templates", sum(1 for x in records if x["decode_undef"]["stmts"])),
        ("decode_undef_unparsed_with_feats", sorted(x["uid"] for x in records if x["decode_undef"]["unparsed"] and any(
            FEAT_RE.search(u) for u in x["decode_undef"]["unparsed"]))),
        ("decode_undef_pattern_mismatch", sorted(x["uid"] for x in records if x["decode_undef"]["pattern_match"] is False)),
    ])
    text = "\n".join([json.dumps(header, ensure_ascii=False)] + [json.dumps(x, ensure_ascii=False) for x in records]) + "\n"
    return header, records, problems, text


def render_md(header, records, problems, out_rel):
    c = header["coverage"]
    n_of = lambda pred: sum(1 for x in records if pred(x))
    L = ["# 指令行为语义 sidecar 摘要（`%s`）" % out_rel, "",
         "由 `gen/build_semantics.py` 维护，与 JSONL 一起重新生成；字段含义见脚本开头的说明。规范依据：Arm 机读规范 %s；"
         "模板库 `%s` 的 SHA-256 前 16 位 `%s`。" % (header["spec"], header["templates"], header["templates_sha256"][:16]), "",
         "- 覆盖模板 %d 条（%s）。" % (c["templates"], c["rule"]),
         "- 与模板库 V1 的 `is_load` / `is_store` 不一致的 %d 条：V1 按 XML 整页粗记（例如 LD1 与 ST1 同时为真、独占加载也算成写），这里以规范伪代码为准。" % c["v1_flags_differ"], ""]
    L += ["## mem_class", "", "| mem_class | 模板数 | access_bytes 为 null | affected_by_lse2 | 挂起 |", "|---|---:|---:|---:|---|"]
    for k in MEM_CLASSES:
        xs = [x for x in records if x["mem_class"] == k]
        if xs:
            held = sorted(Counter(x["suspend_group"] for x in xs if x["suspend_group"]).items())
            L.append("| `%s` | %d | %d | %d | %s |" % (k, len(xs), sum(1 for x in xs if x["access_bytes"] is None),
                                                     sum(1 for x in xs if x["affected_by_lse2"]), "、".join("`%s` %d" % kv for kv in held) or "—"))
    L += ["", "`none` 里有 %d 条是 MTE 的纯寄存器指令（ADDG / SUBG / IRG / GMI / SUBP / SUBPS，不访存，只为整族挂起才收进来）。" % n_of(
        lambda x: x["mem_class"] == "none" and x["suspend_group"] == "mte") if n_of(lambda x: x["mem_class"] == "none" and x["suspend_group"] == "mte") else "",
          "", "## align_rule", "", "| align_rule | 模板数 | 含义 |", "|---|---:|---|"]
    for k, text in ALIGN_RULES.items():
        L.append("| `%s` | %d | %s |" % (k, n_of(lambda x, k=k: x["align_rule"] == k), text))
    L += ["", "对齐要求严格（`align_strict`：单指令生成器据此把偏移和变址取访问字节数的整数倍）的模板 %d 条。" % n_of(lambda x: x["align_strict"]),
          "伪代码按哪一级匹配到页面里的段：%s。" % "、".join("%s %d" % kv for kv in sorted(Counter(x["acc_desc_how"] or "不访存" for x in records).items())), ""]
    L += ["## 暂存队列", "", "| suspend_group | 类别 | 触发特性 | 范围 | 模板数 | 理由 |", "|---|---|---|---|---:|---|"]
    for g, info in header["suspend_groups"].items():
        L.append("| `%s` | %s | %s | %s | %d | %s |" % (g, info["family"], "、".join("`%s`" % f for f in info["features"]),
                                                     "整族（含分支 / 提示 / 非 EL0）" if info["whole_family"] else "只算结构候选里的模板",
                                                     n_of(lambda x, g=g: x["suspend_group"] == g), info["reason"]))
    roles = sorted(Counter(x["pauth"]["role"] for x in records if x["suspend_group"] == "pauth").items(), key=lambda kv: list(PAUTH_ROLES).index(kv[0]))
    L += ["", "PAuth 各角色：" + "、".join("`%s` %d 条" % kv for kv in roles) + "（角色的含义见 JSONL 文件头的 `pauth_role_values`）。", ""]
    L += ["## state_note", "", "| 标签 | 模板数 | 含义 |", "|---|---:|---|"]
    for k, text in header["state_note_tags"].items():
        L.append("| `%s` | %d | %s |" % (k, n_of(lambda x, k=k: k in x["state_note"]), text))
    readers = [x for x in records if x["reads_nzcv"] is True]
    L += ["", "## reads_nzcv", "",
          "执行时要读 NZCV 的模板 %d 条（依据：%s）：%s。判不出的 %d 条。"
          % (len(readers), header["reads_nzcv_rule"],
             "、".join("`%s` %d" % kv for kv in sorted(Counter(x["mnemonic"] for x in readers).items())) or "无",
             n_of(lambda x: x["reads_nzcv"] is None)), ""]
    du = [x["decode_undef"] for x in records]
    L += ["## 解码段的 UNDEFINED 条件（decode_undef）", "",
          "%s。状态：%s；有条件的模板 %d 条；规范页写死的位与模板库的 mask / fixed 对不上的 %d 条；有解析不了的条件的 %d 条。"
          % (header["decode_undef_rule"], "、".join("%s %d" % kv for kv in header["decode_undef_status"].items()),
             header["decode_undef_templates"], sum(1 for d in du if d["pattern_match"] is False),
             sum(1 for d in du if d["status"] == "unparsed")), ""]
    alarmed = header["decode_undef_unparsed_with_feats"]
    if alarmed:
        L += ["**带特性项的条件没能解析、要人看的（%d 条）**：%s" % (len(alarmed), "、".join("`%s`" % u for u in alarmed)), ""]
    part = [x for x in records if x["decode_undef"]["feats_part"]]
    uncovered = [x for x in part if x["decode_undef"]["feats_part_uncovered"]]
    L += ["只对一部分位域取值才要求的特性（feats_part）涉及 %d 条模板。其中模板库的 required_features 里没有这个特性的 %d 条要留意："
          "这样的模板会分到缺这个特性的机器所在的桶，只有逐条编码判断才能把在它上面未定义的取值挡住。" % (len(part), len(uncovered)), "",
          "| 模板 | feats_part | 其中不在 required_features 里的 |", "|---|---|---|"]
    for x in uncovered:
        L.append("| `%s` | %s | %s |" % (x["uid"].split("A64/")[-1], "、".join("`%s`" % f for f in x["decode_undef"]["feats_part"]),
                                      "、".join("`%s`" % f for f in x["decode_undef"]["feats_part_uncovered"])))
    L += ["" if uncovered else "| （无） | | |", ""]
    nulls = [x for x in records if x["access_bytes"] is None and x["mem_class"] not in ("none", "prefetch")]
    L += ["", "## access_bytes 无法确切判定的清单（%d 条）" % len(nulls), ""]
    if nulls:
        L += ["| 模板 | 指令 | mem_class | 原因 |", "|---|---|---|---|"] + [
            "| `%s` | %s | `%s` | %s |" % (x["uid"].split("A64/")[-1], x["mnemonic"], x["mem_class"],
                                          x["access_bytes_basis"] or "大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null")
            for x in nulls]
    else:
        L.append("没有无法判定的条目。")
    if problems:
        L += ["", "## 判定不了、需要人看的（%d 条）" % len(problems), ""] + ["- `%s`：%s" % p for p in problems]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="生成指令行为语义 sidecar（按 uid 索引的 JSON Lines，带出处）。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--templates", default=DEFAULT_TEMPLATES)
    ap.add_argument("--xml-dir", default=DEFAULT_XML_DIR, help="Arm 机读规范解开的目录（各指令一页 XML，另有 shared_pseudocode.xml）")
    ap.add_argument("--out", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl"))
    ap.add_argument("--md", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.md"))
    ap.add_argument("--check", action="store_true", help="不写文件，只核对 --out / --md 与重新生成的结果是否逐字节相同")
    args = ap.parse_args()
    if not os.path.isdir(args.xml_dir):
        sys.exit("找不到规范目录 %s（用 --xml-dir 指到解开的 %s）" % (args.xml_dir, SPEC_NAME))
    rows = load_templates(args.templates)
    header, records, problems, text = build(rows, args.xml_dir, args.templates)
    md = render_md(header, records, problems, os.path.relpath(os.path.abspath(args.out), EL0_MVP_DIR))
    out_rel, md_rel = os.path.relpath(os.path.abspath(args.out), EL0_MVP_DIR), os.path.relpath(os.path.abspath(args.md), EL0_MVP_DIR)
    if args.check:
        with open(args.out, "r", encoding="utf-8") as f:
            old = f.read()
        md_old = open(args.md, "r", encoding="utf-8").read() if os.path.exists(args.md) else None
        ok = old == text and md_old == md
        print("%s、%s：%d 条模板的 sidecar 与带在目录里的%s" % (out_rel, md_rel, len(records), "逐字节相同" if ok else "不一致（重新跑一次不带 --check 的命令）"))
        return 0 if ok else 1
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    with open(args.md, "w", encoding="utf-8") as f:
        f.write(md)
    print("已写入 %s、%s：%d 条模板（%s）" % (out_rel, md_rel, len(records), "、".join("`%s` %d" % kv for kv in header["coverage"]["by_mem_class"].items())))
    print("  暂存：%s；对齐要求严格 %d 条；access_bytes 判不出 %d 条；判定不了 %d 条" % (
        "、".join("%s %d" % (g, sum(1 for x in records if x["suspend_group"] == g)) for g in header["suspend_groups"]),
        sum(1 for x in records if x["align_strict"]),
        sum(1 for x in records if x["access_bytes"] is None and x["mem_class"] not in ("none", "prefetch")), len(problems)))
    print("  解码段的 UNDEFINED 条件：%s；带特性项却解析不了的 %d 条；规范页写死的位与模板库对不上的 %d 条" % (
        "、".join("%s %d" % kv for kv in header["decode_undef_status"].items()), len(header["decode_undef_unparsed_with_feats"]),
        len(header["decode_undef_pattern_mismatch"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
