#!/usr/bin/env python3
"""任务 A：固化 llvm-mc 实例化校验与失败归因。

对 a64_templates_raw.jsonl 中每条真实指令（is_alias=false）采样 N=10 个严格合规的 32 位编码，
批量交给 llvm-mc 反汇编，比对助记符，并给出归因分类。只读上一阶段产出，不修改它。

采样遵守：mask/fixed 强固定位；soft_mask/soft_value（软固定位按 soft_value 填充）；
所有 status == "restrictive" 的 field_constraints（含复杂表达式）。约束求值复用
extract_a64_templates.py 里已验证的 AST 求值器（按路径加载，不改动原脚本）。

首轮 10 个样本全部无效的指令会自动追加采样（默认到 200 个为止）再下结论：合法取值占比很低的
指令（如位域类、成对 CASP）靠 10 个样本很容易“全失败”，那属于隐含约束而不是指令本身有问题。

用法（数据是外部输入，用 -I 隔离模式运行，并以参数传路径）:
    python -I scripts/validate_with_llvm.py --raw output/a64_templates_raw.jsonl \
        --out output/llvm_validation.json [--n 10] [--max-n 200] [--batch 4000]
"""
import argparse
import hashlib
import importlib.util
import itertools
import json
import os
import random
import re
import subprocess
import sys
import time
import zlib
from collections import Counter, defaultdict
from datetime import datetime

WIDTH = 32
FULL = 0xFFFFFFFF
NOP_WORD = 0xD503201F          # 既可能是被测编码，也用作输出对齐的标记行
MARKER = "nop"
UNDECODED_MNEMONICS = {"", ".word", ".inst", "<unknown>", "unknown", "unallocated"}
MAX_ENUM_BITS = 16             # 受约束/分支位不超过这个数就穷举其合法取值，否则无法采样（数据中未出现）
LLVM_CMD = ["llvm-mc", "--disassemble", "--triple=aarch64", "--mattr=+all"]

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def log(msg=""):
    print(msg, flush=True)


def load_extractor():
    """按路径加载上一阶段脚本，复用其中的 AST 约束求值器。不在 scripts/ 下生成 __pycache__。"""
    sys.dont_write_bytecode = True
    path = os.path.join(SCRIPTS_DIR, "extract_a64_templates.py")
    spec = importlib.util.spec_from_file_location("extract_a64_templates", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_seed(uid):
    return zlib.crc32(uid.encode("utf-8")) & 0xFFFFFFFF


# ---------------------------------------------------------------- 位运算小工具

def positions(mask):
    return [b for b in range(WIDTH) if mask >> b & 1]


def scatter(pos, value):
    word = 0
    for i, b in enumerate(pos):
        if value >> i & 1:
            word |= 1 << b
    return word


def range_mask(r):
    return ((1 << r["width"]) - 1) << r["start"]


def bytes_line(word):
    return "0x%02x 0x%02x 0x%02x 0x%02x" % (word & 255, word >> 8 & 255, word >> 16 & 255, word >> 24 & 255)


# ---------------------------------------------------------------- 采样器

class Sampler:
    """为一条真实指令规划并生成严格合规的候选编码。

    E 位：受 restrictive 约束、或决定 expr 分支的位，穷举出全部合法取值；
    O 位：其余自由位，随机取值。固定位保持 fixed，软固定位填 soft_value。
    """

    def __init__(self, ex, rec, n, rng):
        self.ex = ex
        self.rec = rec
        self.n = n
        self.rng = rng
        self.note = None
        self.enumerated_all = False
        self.seen = set()

    def with_features(self, e, implemented):
        """把条件 AST 里的特性原子替换成常量，得到只含字段比较的 AST。"""
        ex = self.ex
        if isinstance(e, dict):
            if ex.is_feature_atom(e):
                return {"_type": "AST.Bool", "value": bool(implemented(e["arguments"][0]["value"]))}
            if e.get("_type") == "AST.Identifier" and ex.FEAT_RE.match(str(e.get("value"))):
                return {"_type": "AST.Bool", "value": bool(implemented(e["value"]))}
            return {k: self.with_features(v, implemented) for k, v in e.items()}
        if isinstance(e, list):
            return [self.with_features(v, implemented) for v in e]
        return e

    def constraints_ok(self, word):
        return all(self.ex.eval_field_expr(c["ast"], word, self.ex.constraint_ranges(c))
                   for c in self.cons)

    def plan(self):
        rec, ex = self.rec, self.ex
        enc = rec["encoding"]
        mask, fixed = int(enc["mask"], 16), int(enc["fixed"], 16)
        smask, sval = int(enc["soft_mask"], 16), int(enc["soft_value"], 16)
        self.base = fixed | (sval & smask)                 # 软固定位默认按 soft_value 填充
        free = FULL & ~(mask | smask)
        self.free_bits = len(positions(free))
        self.cons = [c for c in rec["field_constraints"] if c["status"] == "restrictive"]
        e_bits = 0
        for c in self.cons:
            for r in ex.constraint_ranges(c).values():
                e_bits |= range_mask(r)

        # feature_logic == "expr"：条件里混有位域取值与特性。把混有两者的合取项单独拿出来，
        # 用来判断某个编码是否“不需要额外特性也合法”（baseline 分支），采样时两个分支都取。
        self.expr = None
        if rec["feature_logic"] == "expr":
            mixed, ranges, resolvable = [], {}, True
            for atom in ex.split_conjuncts(rec["own_condition"]["ast"]):
                feats, fields = [], []
                ex.collect_refs(atom, feats, fields)
                if not (feats and fields):
                    continue
                mixed.append(atom)
                for f in fields:
                    # 同名位域可能不止一个，必须能按 (start, width) 唯一定位才可用于分层
                    found = [(bf["start"], bf["width"]) for bf in rec["bitfields"] if bf["name"] == f]
                    if len(found) != 1:
                        resolvable = False
                        continue
                    ranges[f] = {"start": found[0][0], "width": found[0][1]}
                    e_bits |= range_mask(ranges[f])
            self.expr = {"ranges": ranges, "stratifiable": resolvable and bool(mixed),
                         "none_atoms": [self.with_features(a, lambda _n: False) for a in mixed]}
        e_bits &= free

        self.e_pos = positions(e_bits)
        self.o_pos = positions(free & ~e_bits)
        self.valid_e, self.buckets, self.total_legal = [], {}, None
        if len(self.e_pos) > MAX_ENUM_BITS:
            self.note = "too_many_constrained_bits_to_enumerate"
            return self
        for v in range(1 << len(self.e_pos)):
            word = self.base | scatter(self.e_pos, v)
            if not self.constraints_ok(word):
                continue
            self.valid_e.append(v)
            if self.expr and self.expr["stratifiable"]:
                bucket = "baseline" if self.branch_free(word) else "feature_gated"
                self.buckets.setdefault(bucket, []).append(v)
        self.total_legal = len(self.valid_e) << len(self.o_pos)
        if not self.valid_e:
            self.note = "no_sample_satisfies_restrictive_constraints"
        return self

    def branch_free(self, word):
        """所有可选特性都未实现时该编码仍合法：不需要额外特性。无法求值则按受限分支处理。"""
        try:
            return all(self.ex.eval_field_expr(a, word, self.expr["ranges"]) for a in self.expr["none_atoms"])
        except self.ex.UnsupportedExpr:
            return False

    def branch_of(self):
        return {v: name for name, vals in self.buckets.items() for v in vals}

    def take(self, k):
        """再取最多 k 个互不相同的合规编码，返回 [(word, branch)]。"""
        if not self.valid_e:
            return []
        branch_of = self.branch_of()
        if self.total_legal < self.n:                    # 合法组合总数不足 n：穷举全部
            self.enumerated_all = True
            k = self.total_legal
        if self.total_legal <= len(self.seen) + k:       # 剩余组合不多：直接枚举未取过的
            out = []
            for v in self.valid_e:
                for o in range(1 << len(self.o_pos)):
                    word = self.base | scatter(self.e_pos, v) | scatter(self.o_pos, o)
                    if word not in self.seen:
                        self.seen.add(word)
                        out.append((word, branch_of.get(v)))
            if len(out) < k:
                self.enumerated_all = True
            return out
        order = list(self.valid_e)
        self.rng.shuffle(order)
        out, i, tries = [], 0, 0
        while len(out) < k and tries < 50 * k + 1000:
            tries += 1
            v = order[i % len(order)]
            i += 1
            word = self.base | scatter(self.e_pos, v) | scatter(self.o_pos, self.rng.getrandbits(len(self.o_pos)))
            if word in self.seen:
                continue
            self.seen.add(word)
            out.append((word, branch_of.get(v)))
        return out

    def take_first(self):
        """首轮采样。有分支信息时两个分支交替，保证样本里两种取值都出现。"""
        if not self.valid_e:
            return []
        if self.total_legal < self.n:
            return self.take(self.n)
        branch_of = self.branch_of()
        if len(self.buckets) != 2:
            return self.take(self.n)
        a, b = list(self.buckets["baseline"]), list(self.buckets["feature_gated"])
        self.rng.shuffle(a)
        self.rng.shuffle(b)
        order = [v for pair in itertools.zip_longest(a, b) for v in pair if v is not None]
        out, i, tries = [], 0, 0
        while len(out) < self.n and tries < 50 * self.n + 1000:
            tries += 1
            v = order[i % len(order)]
            i += 1
            word = self.base | scatter(self.e_pos, v) | scatter(self.o_pos, self.rng.getrandbits(len(self.o_pos)))
            if word in self.seen:
                continue
            self.seen.add(word)
            out.append((word, branch_of.get(v)))
        return out


# ---------------------------------------------------------------- llvm-mc 批量调用

def consume_output(out, words):
    """按标记行切分 llvm-mc 的输出。无法解码的输入不产生输出行，所以必须用标记行对齐。"""
    results, k = [], 0
    for w in words:
        item = []
        if w == NOP_WORD:                    # 该编码本身就是 nop：先输出一行实例，再输出标记行
            if k >= len(out) or out[k] != MARKER:
                raise RuntimeError("llvm-mc 输出与输入没有对齐（nop 编码处）")
            item.append(out[k])
            k += 1
        while k < len(out) and out[k] != MARKER:
            item.append(out[k])
            k += 1
        if k >= len(out):
            raise RuntimeError("llvm-mc 输出与输入没有对齐（缺少标记行）")
        k += 1                              # 跳过标记行
        results.append(parse_item(item))
    if k != len(out):
        raise RuntimeError("llvm-mc 输出比输入多出 %d 行" % (len(out) - k))
    return results


def parse_item(lines):
    if not lines:
        return {"decoded": False, "mnemonic": None, "text": None}
    body = lines[0].split("//")[0].strip()
    mnemonic = body.split()[0].lower() if body else ""
    if mnemonic in UNDECODED_MNEMONICS:
        return {"decoded": False, "mnemonic": mnemonic, "text": lines[0]}
    return {"decoded": True, "mnemonic": mnemonic, "text": lines[0]}


def run_llvm_mc(words, batch_items):
    """分批喂给 llvm-mc，返回 (与 words 等长的结果列表, stderr 报错行数, 子进程数)。"""
    results, stderr_errors, n_batches = [], 0, 0
    for off in range(0, len(words), batch_items):
        chunk = words[off:off + batch_items]
        lines = []
        for w in chunk:
            lines.append(bytes_line(w))
            lines.append(bytes_line(NOP_WORD))        # 标记行
        proc = subprocess.run(LLVM_CMD, input="\n".join(lines) + "\n", capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError("llvm-mc 退出码 %d: %s" % (proc.returncode, proc.stderr[:300]))
        results.extend(consume_output([l.strip() for l in proc.stdout.splitlines()], chunk))
        stderr_errors += sum(1 for l in proc.stderr.splitlines() if l.strip())
        n_batches += 1
    return results, stderr_errors, n_batches


def llvm_version():
    try:
        first = subprocess.run(["llvm-mc", "--version"], capture_output=True, text=True).stdout.splitlines()
        return first[0].strip() if first else "unknown"
    except OSError as exc:
        return "unknown (%s)" % exc


# ---------------------------------------------------------------- 助记符判定

class ClaimIndex:
    """判定“JSON 里还有哪些模板合法占用这个编码”，用数据本身识别共享编码空间，不维护人工别名表。"""

    def __init__(self, ex, records):
        self.ex = ex
        self.all = records
        self.by_mnemonic = defaultdict(list)
        for r in records:
            self.by_mnemonic[str(r["mnemonic"]).lower()].append(r)

    @staticmethod
    def shape(r):
        e = r["encoding"]
        return int(e["mask"], 16), int(e["fixed"], 16)

    def constraints_ok(self, r, word):
        return all(self.ex.eval_field_expr(c["ast"], word, self.ex.constraint_ranges(c))
                   for c in r["field_constraints"] if c["status"] == "restrictive")

    def claimants(self, word, mnemonic, exclude_uid):
        """形状匹配、约束满足、助记符相同的其他模板（真实指令或别名）。"""
        out = []
        for r in self.by_mnemonic.get(mnemonic, ()):
            mask, fixed = self.shape(r)
            if r["uid"] != exclude_uid and word & mask == fixed and self.constraints_ok(r, word):
                out.append(r)
        return out

    def shape_matches(self, word, exclude_uid):
        """忽略约束时形状能匹配这个编码的模板，用来解释不一致的样本。"""
        out = []
        for r in self.all:
            if r["uid"] == exclude_uid:
                continue
            mask, fixed = self.shape(r)
            if word & mask == fixed:
                out.append({"uid": r["uid"], "constraints_satisfied": self.constraints_ok(r, word)})
        return out


def naming_variants(records):
    """助记符本身带有可变部分的模板，按规则识别，用于兼容 LLVM 的写法差异。

    q_variant:   节点名不以助记符开头、助记符以 2 结尾、Q(30) 是变量域（如 XTN2，Q=0 时 LLVM 写 XTN）；
    suffix:      汇编模板里助记符后面紧跟可变后缀（如 BFMLAL<bt>，LLVM 写 BFMLALB / BFMLALT）。
    """
    q_variant, suffix = set(), set()
    for r in records:
        mnem, template = str(r["mnemonic"]), str(r["asm_template"] or "")
        if mnem.endswith("2") and str(r["name"]).split("_", 1)[0] != mnem and \
                any((bf["name"], bf["start"], bf["width"]) == ("Q", 30, 1) for bf in r["bitfields"]):
            q_variant.add(r["uid"])
        if template.startswith(mnem + "<"):
            suffix.add(r["uid"])
    return q_variant, suffix


def judge(rec, word, res, claims, q_variant, suffix, siblings):
    """verdict: pass / pass_q_variant / pass_suffix_variant / pass_alias_name / fail_undecoded / fail_mismatch。

    别名判定不维护人工别名表，而是用数据本身：LLVM 写出的助记符如果对应 JSON 里另一个合法占用
    该编码的模板，或对应同一真实指令的别名，就认为只是命名差异，不算提取错误。
    """
    if not res["decoded"]:
        return "fail_undecoded", None
    got = res["mnemonic"]
    want = str(rec["mnemonic"]).lower()
    if got == want:
        return "pass", None
    if rec["uid"] in q_variant and got == want[:-1] and (word >> 30) & 1 == 0:
        return "pass_q_variant", {"note": "Q=0 时 LLVM 使用不带 2 的基础形式助记符"}
    if rec["uid"] in suffix and got.startswith(want) and got[len(want):].isalpha():
        return "pass_suffix_variant", {"note": "助记符带可变后缀，LLVM 写出具体形式"}
    if re.fullmatch(re.escape(want) + r"\.[a-z0-9]+", got):
        return "pass_alias_name", {"alias": got, "note": "LLVM 带条件码后缀"}
    found = claims.claimants(word, got, rec["uid"])
    if found:
        return "pass_alias_name", {"alias": got, "claimed_by": [f["uid"] for f in found][:4],
                                   "note": "该编码同时被其他 JSON 模板合法占用"}
    # 同一真实指令的别名之间只靠字段约束区分（如 BFI 要求 Rn != 31、BFC 要求 Rn == 31），
    # LLVM 的打印不一定遵守同样的取舍；只要仍是本指令的别名，编码模板就没有问题。
    same = siblings.get(rec["uid"], ())
    if any(str(a["mnemonic"]).lower() == got for a in same):
        return "pass_alias_name", {
            "alias": got, "note": "同一真实指令的别名；LLVM 的别名选择与 JSON 的字段约束不一致",
            "json_aliases_satisfying_constraints": [a["mnemonic"] for a in same if claims.constraints_ok(a, word)]}
    return "fail_mismatch", {"decoded_as": got, "text": res["text"],
                             "shape_matches": claims.shape_matches(word, rec["uid"])[:6]}


# ---------------------------------------------------------------- 操作数个数一致性

def template_operands(t):
    """把 JSON 汇编模板规范成便于计数的操作数串。

    占位符 <...> 记为 R；"[<" / "[[" 开头的方括号是内存或索引操作数，原样保留；
    "[ " / "[," 开头的方括号是可选分组，其内容用 \\x01..\\x02 包起来（计算最少个数时整段去掉）。
    """
    chars, i = [], 0
    while i < len(t):
        if t[i] == "<":
            j = t.index(">", i)
            chars.append("R")
            i = j + 1
        else:
            chars.append(t[i])
            i += 1
    out, stack, i = [], [], 0
    while i < len(chars):
        ch = chars[i]
        if ch != "[":
            if ch == "]":
                if (stack.pop() if stack else "mem") == "mem":
                    out.append("]")
                else:
                    out.append("\x02")
            else:
                out.append(ch)
            i += 1
            continue
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if nxt == "R" or nxt == "[":
            stack.append("mem")
            out.append("[")
        else:
            stack.append("opt")
            out.append("\x01")
        i += 1
    return "".join(out)


def split_operands(s):
    """按顶层逗号切分操作数；[...] 与 {...} 内部的逗号不分隔。"""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "[{":
            depth += 1
        if ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def template_operand_range(t):
    """汇编模板的操作数个数范围 (最少, 最多)。

    助记符是开头到第一个空白或方括号为止的部分：像 "RET[ <Xn>]" 这种写法助记符后没有空格。
    """
    m = re.match(r"[^\s\[]*", t)
    body = template_operands(t[m.end():]).strip()
    if not body:
        return 0, 0
    hi = len(split_operands(body.replace("\x01", "").replace("\x02", "")))
    lo = len(split_operands(re.sub(r"\x01.*?\x02", "", body)))
    return min(lo, hi), hi


def llvm_operand_count(text):
    body = text.split("//")[0].strip().replace("\t", " ")
    _, _, rest = body.partition(" ")
    return len(split_operands(rest.strip())) if rest.strip() else 0


def operand_count_check(template, exact_samples):
    """助记符完全一致的样本：LLVM 输出的操作数个数是否落在模板的范围内。

    这是一项比助记符比对更强的健全性检查：同一助记符下往往有多个变体（带/不带谓词、是否写回等），
    如果模板丢了固定位，采样会落到别的变体上，操作数个数就会对不上。
    """
    lo, hi = template_operand_range(template)
    counts = sorted({llvm_operand_count(s["text"]) for s in exact_samples})
    return {"status": "consistent" if all(lo <= n <= hi for n in counts) else "differs",
            "json_range": [lo, hi], "llvm_counts": counts}


def is_valid(verdict):
    return not verdict.startswith("fail")


# ---------------------------------------------------------------- 归因

def necessary_features(it):
    """按特性条件，这条指令必然需要（无法被别的特性替代）的特性集合。

    CNF 子句里只有一个特性的子句说明该特性不可替代：all_of 下每个必需特性都是如此；
    any_of / mixed 下只有单元素子句才算。expr 形式的条件没有子句，按“全部必需”处理。
    """
    clauses = it.get("feature_clauses")
    if not clauses:
        return set(it["required_features"]) if it["feature_logic"] == "expr" else set()
    return {f for clause in clauses if len(clause) == 1 for f in clause}


def feature_evidence(instructions):
    """每个特性“必然需要它的指令数”，以及其中出现过有效样本的指令数。分类之前就能算。"""
    ev = defaultdict(lambda: {"necessary_feature_instructions": 0, "instructions_with_valid_sample": 0})
    for it in instructions:
        for f in necessary_features(it):
            ev[f]["necessary_feature_instructions"] += 1
            ev[f]["instructions_with_valid_sample"] += it["samples_valid"] > 0
    return ev


def feature_support(instructions, evidence):
    """用 LLVM 的实际解码行为推断各特性的支持情况（不硬编码特性名）。分类之后调用。

    supported:    至少有一条必然需要该特性的指令出现过有效样本；
    unsupported:  没有有效样本，且存在“只缺这一个特性”的全失败指令；
    unproven:     没有有效样本，但相关指令同时还依赖别的未证实特性，证据不足以单独下结论。
    """
    ev = {f: dict(e, fail_all_instructions=0, fail_all_where_only_unproven_feature=0) for f, e in evidence.items()}
    for it in instructions:
        if it["llvm_status"] != "fail_all_new_feat":
            continue
        unproven = set(it["features_not_proven_supported"])
        for f in necessary_features(it) & unproven:
            ev[f]["fail_all_instructions"] += 1
            ev[f]["fail_all_where_only_unproven_feature"] += unproven == {f}
    out = {}
    for f, e in sorted(ev.items()):
        if e["instructions_with_valid_sample"]:
            status = "supported"
        elif e["fail_all_where_only_unproven_feature"]:
            status = "unsupported"
        else:
            status = "unproven"
        out[f] = dict(e, status=status)
    return out


def features_not_proven_supported(it, supported):
    """按特性条件，LLVM 未能证明能支持的那些特性；空列表表示特性层面 LLVM 应该能支持。"""
    logic = it["feature_logic"]
    if logic == "none":
        return []
    clauses = it.get("feature_clauses")
    if logic == "expr" or not clauses:
        return sorted(f for f in it["required_features"] if f not in supported)
    if all(any(f in supported for f in clause) for clause in clauses):
        return []
    return sorted({f for clause in clauses for f in clause if f not in supported})


def classify(it, supported):
    tried, valid = it["samples_tried"], it["samples_valid"]
    if tried == 0:
        it["llvm_status"] = "no_samples"
        it["attribution"] = it.get("sampling_note") or "no_samples"
        return
    if valid == tried:
        it["llvm_status"] = "pass_all"
        it["attribution"] = "all_samples_ok"
        return
    it["features_not_proven_supported"] = features_not_proven_supported(it, supported)
    failures = Counter("undecoded" if s["verdict"] == "fail_undecoded" else "decoded_as_other"
                       for s in it["samples"] if not is_valid(s["verdict"]))
    it["failure_kind"] = "+".join(sorted(failures))
    if valid == 0:
        if it["features_not_proven_supported"]:
            it["llvm_status"] = "fail_all_new_feat"
            it["attribution"] = "llvm_lacks_feature"
        else:
            it["llvm_status"] = "fail_all_other"
            it["attribution"] = "undetermined"
        return
    it["llvm_status"] = "pass_partial"
    it["attribution"] = ("implicit_constraint_suspected" if failures.get("undecoded")
                         else "partial_decode_conflict")


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, help="上一阶段产出 a64_templates_raw.jsonl（只读）")
    ap.add_argument("--out", required=True, help="输出 llvm_validation.json")
    ap.add_argument("--n", type=int, default=10, help="每条指令首轮的采样数")
    ap.add_argument("--max-n", type=int, default=200,
                    help="首轮全部无效的指令追加采样到这个数为止（0 表示不追加）")
    ap.add_argument("--batch", type=int, default=4000, help="每个 llvm-mc 子进程处理的编码数")
    args = ap.parse_args()

    t0 = time.time()
    ex = load_extractor()
    with open(args.raw, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    real = [r for r in records if not r["is_alias"]]
    log("[%.1fs] 已载入 %s：%d 条记录，其中真实指令 %d 条" % (time.time() - t0, args.raw, len(records), len(real)))

    q_variant, suffix = naming_variants(real)
    log("命名变体模板：Q 变体 %d 条；助记符带可变后缀 %d 条 %s"
        % (len(q_variant), len(suffix),
           sorted({str(r["asm_template"]).split(" ", 1)[0] for r in real if r["uid"] in suffix})))
    claims = ClaimIndex(ex, records)
    siblings = defaultdict(list)                 # 真实指令 uid -> [它的别名记录]
    for r in records:
        if r["is_alias"]:
            siblings[r["parent_uid"]].append(r)
    samples = defaultdict(list)                  # samples[uid] = [entry, ...]
    verdict_count = Counter()
    n_batches = stderr_errors = 0

    def judge_batch(pairs):
        """pairs: [(rec, sampler, [(word, branch), ...])]；批量反汇编并逐样本判定。"""
        nonlocal n_batches, stderr_errors
        words = [word for _, _, got in pairs for word, _ in got]
        results, err, batches = run_llvm_mc(words, args.batch)
        n_batches += batches
        stderr_errors += err
        k = 0
        for rec, _, got in pairs:
            for word, branch in got:
                res = results[k]
                verdict, detail = judge(rec, word, res, claims, q_variant, suffix, siblings)
                k += 1
                verdict_count[verdict] += 1
                entry = {"word": "0x%08X" % word, "verdict": verdict, "llvm_mnemonic": res["mnemonic"],
                         "text": res["text"]}
                if branch:
                    entry["expr_branch"] = branch
                if detail:
                    entry["detail"] = detail
                samples[rec["uid"]].append(entry)

    # ---- 首轮采样（随机种子由 uid 决定，结果可复现）
    first = []
    for rec in real:
        sampler = Sampler(ex, rec, args.n, random.Random(stable_seed(rec["uid"]))).plan()
        first.append((rec, sampler, sampler.take_first()))
    log("[%.1fs] 首轮采样：%d 个编码" % (time.time() - t0, sum(len(g) for _, _, g in first)))
    judge_batch(first)
    n_fewer = sum(1 for _, _, got in first if len(got) < args.n)
    log("[%.1fs] 首轮判定完成；不足 %d 个样本的指令 %d 条（合法组合不足则穷举）"
        % (time.time() - t0, args.n, n_fewer))

    # ---- 追加采样：首轮 0 个有效样本的指令取到 max_n 为止，避免把“合法取值占比低”误判成全失败
    if args.max_n > args.n:
        more = []
        for rec, sampler, got in first:
            have = len(samples[rec["uid"]])
            if have and not any(is_valid(s["verdict"]) for s in samples[rec["uid"]]):
                extra = sampler.take(args.max_n - have)
                if extra:
                    more.append((rec, sampler, extra))
        if more:
            log("[%.1fs] 对 %d 条首轮全部无效的指令追加采样：%d 个编码"
                % (time.time() - t0, len(more), sum(len(g) for _, _, g in more)))
            judge_batch(more)

    # ---- 汇总每条指令
    instructions = []
    for rec, sampler, _ in first:
        got = samples[rec["uid"]]
        it = {
            "uid": rec["uid"],
            "name": rec["name"],
            "mnemonic": rec["mnemonic"],
            "top_group": rec["top_group"],
            "required_features": rec["required_features"],
            "feature_logic": rec["feature_logic"],
            "feature_clauses": rec["feature_clauses"],
            "samples_tried": len(got),
            "samples_decoded": sum(1 for s in got if s["verdict"] != "fail_undecoded"),
            "samples_valid": sum(1 for s in got if is_valid(s["verdict"])),
            "sampling": {"free_bits": sampler.free_bits,
                         "restrictive_constraints": len(sampler.cons),
                         "legal_combinations": sampler.total_legal,
                         "enumerated_all": sampler.enumerated_all},
            "samples": got,
        }
        if got:
            it["valid_sample_rate"] = round(it["samples_valid"] / it["samples_tried"], 4)
        if len(got) > args.n:
            it["resampled"] = True
        if sampler.note:
            it["sampling_note"] = sampler.note
        if rec["uid"] in q_variant:
            it["naming_variant"] = "q_variant_2"
        elif rec["uid"] in suffix:
            it["naming_variant"] = "variable_suffix"
        exact = [s for s in got if s["verdict"] == "pass"]
        if exact:
            it["operand_count_check"] = operand_count_check(rec["asm_template"], exact)
        if rec["feature_logic"] == "expr":
            def n_of(branch, only_valid=False):
                return sum(1 for s in got if s.get("expr_branch") == branch
                           and (is_valid(s["verdict"]) or not only_valid))
            it["expr_sampling"] = {
                "mode": "all_features",
                "stratified": len(sampler.buckets) == 2,
                "condition": rec["own_condition"]["expr"],
                "baseline_samples": n_of("baseline"),
                "feature_gated_samples": n_of("feature_gated"),
                "baseline_valid": n_of("baseline", True),
                "feature_gated_valid": n_of("feature_gated", True),
            }
        instructions.append(it)

    evidence = feature_evidence(instructions)
    supported = {f for f, e in evidence.items() if e["instructions_with_valid_sample"]}
    for it in instructions:
        classify(it, supported)
    support = feature_support(instructions, evidence)

    status_count = Counter(it["llvm_status"] for it in instructions)
    occ = Counter(it["operand_count_check"]["status"] for it in instructions if "operand_count_check" in it)
    meta = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tool": llvm_version(),
        "command": " ".join(LLVM_CMD),
        "input": args.raw,
        "input_sha256": sha256_of(args.raw),
        "n_samples_requested": args.n,
        "max_samples_for_resample": args.max_n,
        "batch_items": args.batch,
        "n_batches": n_batches,
        "instruction_count": len(instructions),
        "samples_total": sum(it["samples_tried"] for it in instructions),
        "samples_undecoded": sum(it["samples_tried"] - it["samples_decoded"] for it in instructions),
        "instructions_resampled": sum(1 for it in instructions if it.get("resampled")),
        "instructions_rescued_by_resample": sum(
            1 for it in instructions if it.get("resampled") and it["llvm_status"] == "pass_partial"),
        "llvm_stderr_error_lines": stderr_errors,
        "status_counts": dict(sorted(status_count.items())),
        "attribution_counts": dict(sorted(Counter(
            "%s/%s" % (it["llvm_status"], it["attribution"]) for it in instructions).items())),
        "verdict_counts": dict(sorted(verdict_count.items())),
        "fail_all_failure_kind_counts": dict(sorted(Counter(
            it["failure_kind"] for it in instructions if it["llvm_status"].startswith("fail_all")).items())),
        "operand_count_check": {"consistent": occ.get("consistent", 0), "differs": occ.get("differs", 0),
                                "not_checked": len(instructions) - sum(occ.values())},
        "features_proven_supported": sorted(supported),
        "features_observed_unsupported": sorted(f for f, v in support.items() if v["status"] == "unsupported"),
        "features_unproven": sorted(f for f, v in support.items() if v["status"] == "unproven"),
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "feature_support": support, "instructions": instructions},
                  f, ensure_ascii=False, separators=(",", ":"))
    log("[%.1fs] 已写出 %s" % (time.time() - t0, args.out))
    log("llvm_status: %s" % dict(sorted(status_count.items())))
    log("归因: %s" % meta["attribution_counts"])
    log("样本判定: %s" % dict(sorted(verdict_count.items())))
    log("操作数个数一致性: %s" % meta["operand_count_check"])
    log("特性：已证明受支持 %d 个；无有效证据 %d 个；证据不足 %d 个 %s"
        % (len(meta["features_proven_supported"]), len(meta["features_observed_unsupported"]),
           len(meta["features_unproven"]), meta["features_unproven"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
