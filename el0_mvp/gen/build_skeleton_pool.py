#!/usr/bin/env python3
"""gen/build_skeleton_pool.py —— 离线 4 字节骨架池（任务六任务 3）。

    python3 -I gen/build_skeleton_pool.py                                   # 写 s2_boundary/skeleton_pool/skeletons.jsonl 与 manifest.json
    python3 -I gen/build_skeleton_pool.py --check                           # 不写文件：带在目录里的与重新生成的逐字节相同才返回 0
    python3 -I gen/build_skeleton_pool.py --out-dir <目录> --random-per-tpl 200 --max-attempts 2000 --seed 20261225

骨架 = 把寄存器位域（连被拆开的高位那 1 位一起）清零之后剩下的 32 位编码：只固化非寄存器位域（操作码、立即数、移位量、
通道号、配置位、条件码），用 gen/insn_utils.py 的 skeleton_of 取。严禁存成 888 字节的 TestCase。
范围是 machines/ssh_targets.txt 里的全部真机加 --emulator 的并集（现在 8 台加 qemu-aarch64@max 共 1113 条模板；
EL0、非分支、非系统、不用 SVE / SME、pass_all、不在暂存队列里）。

每条模板先按“非寄存器位域的取值组合数 C”分三类，规则全部定死：
  · 纯寄存器模板（C = 1）          1 条 boundary 骨架，0 条 random；
  · 小位宽独立空间（1 < C ≤ 64）   100% 全枚举，过约束与 llvm-mc 之后合法的全部标 boundary（≤ 64 条），0 条 random；
  · 大位宽或耦合位域空间（C > 64）  boundary：每个独立位域取边界值（0、1、2、max、max−1、half、half−1、2 的幂及相邻点）、
                                   其余位域取 0 的单因素展开，加全 0、全 max 两个角点，超过 64 条按确定性步长均匀截到 64 条；
                                   耦合位域（逻辑立即数、has_decode_undef、跨位域的约束）另有一套取舍：逻辑立即数先构造典型
                                   合法掩码，其余取试探结果里前 min(16, 合法数) 条；
                                   random：过滤后的目标合法骨架数是 200 条（不是尝试次数），每条模板最多试 2000 个候选、
                                   分最多 3 轮批量送 llvm-mc；试满还不够的照实保留，记进 underfilled_templates。

合法的判法沿用 M1：先过 check_insn(policy="main")（寄存器位域填确定性安全号 1、2、3…，避开 0 和 31），再批量交给
llvm-mc --disassemble（每批 10,000 条经 stdin）：有输出、不是 .inst 的才算解码得出。
llvm-mc 是按全特性解码的，看不到“按位域取值才要求某个特性”的条件（2026-12-25 Stage 2B 在没有 FEAT_FP16 的 pi-4b-4 上
熔断的那一批：fcvtzs h, h, #16）。所以再加一道：拿 sidecar 的 decode_undef（规范解码段里 if … then EndOfDecode(Decode_UNDEF)
的全部条件，gen/decode_gates.py 解析与求值）逐条骨架判断——
  · 特性齐全时也未定义的（保留编码），或者在全部成员上都未定义的：不收，记进 rejected.decode_undef。
    模板库 reserved/ 组里故意留着的未定义对照（UDF，M1 起就在池里，用来验证 SIGILL 路径与 si_code）不在此列，照收；
  · 只在部分成员上未定义的（如 FCVTZS 的半精度形式）：照收，manifest 的 decode_gates 里记下在哪些成员上未定义；
    发给哪个桶由 gen/run_s2_stages.py 按成员的特性集逐条过滤。
  条件里引用到寄存器位域的模板不在这里丢骨架（骨架里的寄存器号不是用例里真正的号），留给调度脚本按实际编码逐条判断。
  sidecar 里有带特性项却解析不了的条件时直接报错退出，不带着盲区生成。

两条任务书没写到、这里按红线补的可行性规则（都记在 manifest.json 里）：
  · 访存偏移立即数：地址引擎要把基址反推回 64KB 沙箱里，|立即数 × 倍数| 不能超过 0x3F00 字节；超出的边界值换成最大可行值，
    random 只在可行值里抽。不这样做的话这些骨架一跑就是 SIGSEGV。
  · 字面量加载的 19 位位移限定在可读的代码页里（与 gen_single.py 相同的范围）。

输出 s2_boundary/skeleton_pool/：
  skeletons.jsonl   每条骨架一行：uid、word（32 位十六进制）、slot_type（boundary / random）、idx（同类里从 0 数的序号）、
                    asm（填安全号时 llvm-mc 的反汇编文本）、access_bytes（这个骨架的确切访问字节数，不访存或判不出是 null）、
                    shape（反汇编出来的助记符与 SIMD 排布是不是模板自己这个变体；别名写法是 false）
    manifest.json     总模板数、三类分布、boundary / random 总数、约束拒绝数、llvm-mc 拒绝数、解码段条件拒绝数（decode_gates）、
                     underfilled_templates、0 骨架告警、文件大小、耗时、种子、llvm-mc 版本、每条模板的明细
输入都是数据文件，路径用参数传入；llvm-mc 只在本机跑，不在任何数据目录里执行东西。
"""
import argparse
import hashlib
import importlib.util
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(EL0_MVP_DIR, "s2_boundary", "skeleton_pool")
DEFAULT_TEMPLATES = os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl")
DEFAULT_PROFILES = os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json")
DEFAULT_TARGETS = os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt")

RANDOM_PER_TPL, MAX_ATTEMPTS, ROUNDS = 200, 2000, 3
SMALL_CAP, BOUNDARY_CAP, COUPLED_CAP, MC_BATCH = 64, 64, 16, 10000
OFFSET_CAP = 0x3F00                                   # 访存偏移立即数 × 倍数的绝对值上限（字节）
CODE_PAGE_SIZE, CODE_TEST_OFFSET = 0x1000, 8          # 与 common/testcase.py 相同：字面量加载的 label 落在代码页里
LABEL_RANGE = (-(CODE_TEST_OFFSET // 4), (CODE_PAGE_SIZE - CODE_TEST_OFFSET) // 4 - 1)
LOG_IMM_FIELDS = ("N", "immr", "imms")
# 逻辑立即数的典型掩码（任务书点名的几类），位宽各自试；汇编不出来的（如全 1）不收
LOG_IMM_MASKS = {
    32: ["0x1", "0xff", "0xffff", "0xffffffff", "0x55555555", "0xaaaaaaaa", "0x80000000", "0xfffffffe"],
    64: ["0x1", "0xff", "0xffff", "0xffffffff", "0xffffffffffffffff", "0x5555555555555555", "0xaaaaaaaaaaaaaaaa",
         "0x8000000000000000", "0x80000000", "0xfffffffffffffffe", "0xfffffffe"],
}
NOP_WORD = 0xD503201F
MC_FLAGS = ["--disassemble", "--triple=aarch64", "--mattr=+all"]


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def bytes_line(word):
    return "0x%02x 0x%02x 0x%02x 0x%02x" % (word & 255, word >> 8 & 255, word >> 16 & 255, word >> 24 & 255)


def stride_take(items, cap):
    """按确定性步长从 items 里均匀截取不超过 cap 条（首尾都留）。"""
    if len(items) <= cap:
        return list(items)
    idx = sorted({round(i * (len(items) - 1) / (cap - 1)) for i in range(cap)})
    return [items[i] for i in idx]


# ---------------------------------------------------------------- llvm-mc

class Mc:
    """llvm-mc 的批量解码：每个编码后面跟一条 NOP 作标记（解码不出的编码不产生输出行，要靠标记行对齐）。"""

    def __init__(self, exe):
        self.cmd = [exe] + MC_FLAGS
        self.batches, self.rejected = 0, 0
        self.version = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.splitlines()[0]

    def disassemble(self, words):
        out = []
        for off in range(0, len(words), MC_BATCH):
            chunk = words[off:off + MC_BATCH]
            self.batches += 1
            lines = []
            for w in chunk:
                lines += [bytes_line(w), bytes_line(NOP_WORD)]
            proc = subprocess.run(self.cmd, input="\n".join(lines) + "\n", capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError("llvm-mc 退出码 %d：%s" % (proc.returncode, proc.stderr[:300]))
            printed = [line.strip() for line in proc.stdout.splitlines()]
            k = 0
            for w in chunk:
                text = None
                if w == NOP_WORD:
                    text, k = "nop", k + 1
                while k < len(printed) and printed[k] != "nop":
                    text, k = printed[k], k + 1
                if k >= len(printed):
                    raise RuntimeError("llvm-mc 的输出与输入没有对齐")
                k += 1
                out.append(None if text is None or text.startswith(".inst") else text)
        return out

    def assemble(self, text):
        """汇编一条指令，返回 32 位编码（llvm-mc 把它写在 “// encoding: [0x.., ..]” 里）；汇编不出来返回 None。"""
        proc = subprocess.run([self.cmd[0], "--triple=aarch64", "--mattr=+all", "--show-encoding"],
                              input=text + "\n", capture_output=True, text=True)
        m = re.search(r"encoding\s*:\s*\[\s*0x([0-9a-fA-F]{2})\s*,\s*0x([0-9a-fA-F]{2})\s*,\s*0x([0-9a-fA-F]{2})\s*,\s*0x([0-9a-fA-F]{2})\s*\]", proc.stdout)
        return None if not m else int("".join(g for g in m.groups()[::-1]), 16)      # llvm-mc 按小端列出 4 个字节

    def log_imm(self, width):
        """ORR <w|x>d, <w|x>n, #<mask> 的 N:immr:imms（逻辑立即数 12 位加 N），逐个掩码用 llvm-mc 反算。返回 [(掩码, (N, immr, imms))]。"""
        out = []
        for mask in LOG_IMM_MASKS[width]:
            word = self.assemble("orr %s1, %s2, #%s" % ("w" if width == 32 else "x", "w" if width == 32 else "x", mask))
            if word is not None:
                out.append((mask, ((word >> 22) & 1, (word >> 16) & 63, (word >> 10) & 63)))
        return out


# ---------------------------------------------------------------- 每条模板的取值空间

def signed(b, v):
    return v - (1 << b["width"]) if v & (1 << (b["width"] - 1)) else v


def boundary_values(b):
    """一个位域的边界值：0、1、2、max、max−1、half、half−1，以及 2 的幂和它的相邻点。"""
    w, top = b["width"], (1 << b["width"]) - 1
    vals = [0, 1, 2, top, top - 1, 1 << (w - 1), (1 << (w - 1)) - 1]
    vals += [x for k in range(2, w - 1) for x in ((1 << k) - 1, 1 << k, (1 << k) + 1)]
    out = []
    for v in vals:
        if 0 <= v <= top and v not in out:
            out.append(v)
    return out


def key(b):
    """位域的键：一律用模板里记下的 (start, width)，不按名字（PRFM 的两个位域都叫 option）。"""
    return (b["start"], b["width"])


class Plan:
    """一条模板：哪些位域进骨架、取值空间多大、哪些值可行。取值一律以位域的 (start, width) 为键。"""

    def __init__(self, row, sem, gs, iu):
        self.row, self.sem, self.gs, self.iu = row, sem, gs, iu
        enc = row["encoding"]
        self.fixed = int(enc["fixed"], 16) | (int(enc["soft_value"], 16) & int(enc["soft_mask"], 16))
        self.locked = int(enc["mask"], 16) | int(enc["soft_mask"], 16)
        self.base = self.fixed
        self.uid = row["uid"]
        self.fields = iu.nonreg_fields(row)
        self.keys = [key(b) for b in self.fields]
        self.problem = None
        if row["feature_logic"] == "expr":
            self.problem = "特性条件里混着位域取值（feature_logic = expr），骨架池不处理"
        covered = 0
        for b in self.fields:                      # 自检：非寄存器位域互不重叠、都落在自由位里
            m = ((1 << b["width"]) - 1) << b["start"]
            if covered & m or m & self.locked:
                self.problem = self.problem or "非寄存器位域重叠，或者落在固定位上"
            covered |= m
        free = ~self.locked & 0xFFFFFFFF
        regbits = 0
        for parts in iu.reg_groups(row).values():
            for p in parts:
                regbits |= ((1 << p["width"]) - 1) << p["start"]
        if not self.problem and covered | regbits != free:
            self.problem = "位域没有铺满自由位"
        self.cons = list(row["field_constraints"])
        self.cons_names = set(n for c in self.cons for n in c["ranges"])
        self.cons_fields = [b for b in self.fields if b["name"] in self.cons_names]     # 约束涉及的非寄存器位域
        self.nbits = sum(b["width"] for b in self.fields)
        named = lambda name: [b for b in self.fields if b["name"] == name]
        self.logimm = "log_imm" in row["group_path"] and len(named("immr")) == 1 and len(named("imms")) == 1
        self.coupled = bool(row["semantics"]["has_decode_undef"]) or self.logimm or \
            any(len([n for n in c["ranges"] if n in self.cons_names]) >= 2 for c in self.cons)
        self.addr = iu.addressing(row)
        self.access = sem.get("access_bytes") if isinstance(sem.get("access_bytes"), int) else None
        self.feasible = {}                         # 位域的 (start, width) → 可行值列表；不在里面的位域不受限
        off = self.addr["field"] if self.addr and self.addr["field"] else None
        if off is not None:
            mult = self.addr["scale"] if self.addr["scale"] is not None else \
                (self.access // 2 if self.addr["pair"] else self.access)
            if mult is None:                       # imm12 的倍数是访问字节数，而这条模板判不出访问字节数：按最严的 16 算
                mult = 16
            vals = [v for v in range(1 << off["width"])
                    if abs((signed(off, v) if self.addr["signed"] else v) * mult) <= OFFSET_CAP]
            if len(vals) != 1 << off["width"]:
                self.feasible[key(off)] = vals
        label = self.addr["label"] if self.addr and self.addr["form"] == "literal" else None
        if label is not None:
            lo, hi = LABEL_RANGE
            self.feasible[key(label)] = [v for v in range(1 << label["width"]) if lo <= signed(label, v) <= hi]
        self.fill = self._legal_fill()             # 约束涉及的那几个位域的一组合法取值（补全候选时用）

    def range_of(self, b):
        return self.feasible.get(key(b)) or range(1 << b["width"])

    def legal(self, word):
        """全部 field_constraints 是否成立。"""
        for c in self.cons:
            try:
                if not self.iu.as_bool(self.iu.eval_field_expr(c["ast"], word, c["ranges"])):
                    return False
            except self.iu.Unsupported:
                raise RuntimeError("%s 的约束 %s 无法求值" % (self.uid, c.get("expr", "")))
        return True

    def word_of(self, assign):
        """非寄存器位域按 assign（键是 (start, width)）取值、寄存器位全 0 的骨架；assign 里没给的非寄存器位域取 0。"""
        word = self.base
        for b in self.fields:
            word |= (assign.get(key(b), 0) & ((1 << b["width"]) - 1)) << b["start"]
        return word & 0xFFFFFFFF

    def _legal_fill(self):
        """约束涉及的非寄存器位域的第一组合法取值；没有约束或全 0 就合法时是空表；没有合法组合时是 None。"""
        if not self.cons_fields or self.legal(self.base):
            return {}
        for vals in itertools.product(*[range(1 << b["width"]) for b in self.cons_fields]):
            a = dict(zip([key(b) for b in self.cons_fields], vals))
            if self.legal(self.word_of(a)):
                return a
        return None

    def any_legal(self):
        """任意一个满足约束的骨架字（给安全寄存器号的自检用）。没有就返回 None。"""
        return None if self.fill is None else self.word_of(self.fill)

    def space(self):
        """非寄存器位域满足约束的取值组合数 C。"""
        if self.nbits == 0:
            return 1
        if not self.cons_fields:
            return 1 << self.nbits
        if sum(b["width"] for b in self.cons_fields) > 16:
            raise RuntimeError("%s 的约束涉及 %d 位非寄存器位域，数不过来" % (self.uid, sum(b["width"] for b in self.cons_fields)))
        legal = sum(1 for vals in itertools.product(*[range(1 << b["width"]) for b in self.cons_fields])
                    if self.legal(self.word_of(dict(zip([key(b) for b in self.cons_fields], vals)))))
        return legal << sum(b["width"] for b in self.fields if b not in self.cons_fields)

    def all_assignments(self):
        """全部满足约束、而且各个受限位域取可行值的取值（只用于小空间：组合数不超过 2^16）。"""
        total = 1
        for b in self.fields:
            total *= len(self.range_of(b))
        if total > 1 << 16:
            return None
        return [a for a in (dict(zip(self.keys, vals))
                            for vals in itertools.product(*[self.range_of(b) for b in self.fields]))
                if self.legal(self.word_of(a))]

    def complete(self, assign):
        """把一组取值补全成满足约束的：约束涉及的位域先取 legal_fill，再盖上 assign 给的值。补不全返回 None。"""
        a = dict(self.fill or {})
        a.update(assign)
        return a if self.legal(self.word_of(a)) else None

    def values_of(self, b):
        """b 的边界值；b 的取值受限时，越界的边界值换成最近的可行值。"""
        feasible = self.feasible.get(key(b))
        out = []
        for v in boundary_values(b):
            if feasible:
                v = min(max(v, feasible[0]), feasible[-1])
                if v not in feasible:              # 受限集合不连续时取不小于它的第一个可行值
                    v = next(x for x in feasible if x >= v)
            if v not in out:
                out.append(v)
        return out

    def boundary_assignments(self, logimm):
        """边界槽位的候选取值（确定性顺序、全部满足约束，还没按上限截取）。"""
        out = []
        if self.logimm and logimm:
            named = lambda name: [b for b in self.fields if b["name"] == name]
            for mask, (n, immr, imms) in logimm:
                a = {key(named("imms")[0]): imms, key(named("immr")[0]): immr}
                if named("N"):
                    a[key(named("N")[0])] = n
                a = self.complete(a)
                if a is not None:
                    out.append(a)
            return out
        corners = [{}, {key(b): self.range_of(b)[-1] for b in self.fields}]
        for b in self.fields:
            corners += [{key(b): v} for v in self.values_of(b)]
        for c in corners:
            a = self.complete(c)
            if a is not None:
                out.append(a)
        return out

    def random_assignment(self, rng):
        return OrderedDict((key(b), rng.choice(self.feasible[key(b)]) if key(b) in self.feasible else rng.getrandbits(b["width"]))
                           for b in self.fields)


def safe_regs(plan):
    """确定性安全号：各逻辑寄存器依次取 1、2、3…，避开 0 和 31；偶寄存器对对齐到偶数；寄存器列表连后面的号一起占住。
    填好后 check_insn(policy=main) 必须没有问题，否则换一组更大的间隔再试。"""
    iu, row = plan.iu, plan.row
    probe = plan.any_legal()
    if probe is None:
        raise RuntimeError("%s：没有满足约束的非寄存器取值" % plan.uid)
    lists = iu.reg_lists(row)
    groups = list(iu.reg_groups(row).values())
    for step in (1, 2, 3):
        used, reg_map, n = {0}, OrderedDict(), 1
        for parts in groups:
            owner = parts[0]
            length = max([l for b, l in (lists or []) if b is owner] or [1])
            while n in used or (length > 1 and owner["kind"] == "reg_gpr" and n % 2) or n + length > 31:
                n += 1
            reg_map[owner["name"]] = n
            used |= set(range(n, n + length)) if owner["kind"] == "reg_gpr" else {(n + k) % 32 for k in range(length)}
            n += step + (length - 1)
        word = iu.encode_with_regs(row, probe, reg_map)
        if not iu.check_insn(row, word, plan.sem, "main"):
            return reg_map
    raise RuntimeError("%s：找不到一组不撞号的安全寄存器号" % plan.uid)


# ---------------------------------------------------------------- 主流程

def build(args):
    gs, iu, gb = load_mod("gen_single", "gen_single.py"), load_mod("insn_utils", "insn_utils.py"), load_mod("gen_buckets", "gen_buckets.py")
    t0 = time.time()
    with open(args.profiles, "r", encoding="utf-8") as f:
        profiles = json.load(f, object_pairs_hook=OrderedDict)
    targets = gb.load_targets(args.targets)
    real_ids = [m.strip() for m in args.machines.split(",") if m.strip()] if args.machines else \
        [m for m in targets if isinstance(profiles.get(m), dict) and profiles[m].get("kind") != "emulator"]
    keys = real_ids + args.emulator
    feats = {k: set(profiles[k]["feats"]) for k in keys}
    rows = gs.load_templates(args.templates)
    sem = gs.load_semantics(args.semantics)
    support = {}
    for k in keys:
        for r in gs.select_pool(rows, feats[k], sem)[0]:
            support.setdefault(r["uid"], []).append(k)
    buckets = OrderedDict()
    for r in rows:
        s = tuple(k for k in keys if k in support.get(r["uid"], []))
        if len(s) >= args.min_machines:
            buckets.setdefault(s, []).append(r["uid"])
    union = [r for r in rows if r["uid"] in support]
    mc = Mc(args.llvm_mc or shutil.which("llvm-mc"))
    logimm = {w: mc.log_imm(w) for w in (32, 64)}
    dg = load_mod("decode_gates", "decode_gates.py")

    # ---- 规范解码段的 UNDEFINED 条件（sidecar 的 decode_undef）：带特性项却解析不了的条件不能带着盲区生成
    blind = sorted(set(sem.header.get("decode_undef_unparsed_with_feats") or []) & {r["uid"] for r in union})
    if blind:
        sys.exit("这些模板的解码段里有带特性项却解析不了的条件（见 data/instruction_semantics_v1.md），骨架池不敢生成：\n  %s"
                 % "\n  ".join(blind[:20]))
    gates = {r["uid"]: dg.Gates((sem.of(r["uid"]) or {}).get("decode_undef")) for r in union}
    reg_names = {r["uid"]: {b["name"] for b in r["bitfields"] if b["kind"] in iu.REG_KINDS} for r in union}
    deliberate = {r["uid"] for r in union if r["group_path"][0] == "reserved"}   # 模板库 reserved/ 组：故意留着的未定义对照（UDF），不丢

    def gate_verdict(p, skel):
        """这条骨架按规范解码段的条件：(是否丢掉, 在哪些成员上未定义)。"""
        g = gates[p.uid]
        if not g.stmts or p.uid in deliberate:
            return False, []
        word = iu.encode_with_regs(p.row, skel, safe[p.uid])
        bad = g.undefined_on(word, feats)
        if not bad:
            return False, []
        if len(bad) == len(keys) or (g.always(word) and not set(g.names) & reg_names[p.uid]):
            return True, []
        return False, bad          # 引用到寄存器位域的条件只按安全号看了一眼，这里不丢；调度脚本按实际编码再判

    # ---- 每条模板的取值空间与边界候选
    plans, skipped = [], []
    for r in union:
        p = Plan(r, sem.of(r["uid"]) or {}, gs, iu)
        if p.problem:
            skipped.append((p.uid, p.problem))
        else:
            plans.append(p)
    C = {p.uid: p.space() for p in plans}
    for p in plans:
        p.cls = "pure" if C[p.uid] == 1 else ("small" if C[p.uid] <= SMALL_CAP else "large")
    cand = OrderedDict()                           # uid → [(候选骨架字, 是不是边界候选)]
    for p in plans:
        if p.cls == "pure":
            cands = [{}]
        elif p.cls == "small":
            cands = p.all_assignments()
            if cands is None:
                cands = p.boundary_assignments(None)
        else:
            cands = p.boundary_assignments(logimm[64 if any(b["name"] == "N" for b in p.fields) else 32] if p.logimm else None)
            cands = stride_take(cands, BOUNDARY_CAP)
        cand[p.uid] = [(p.word_of(a), True) for a in cands]
    boundary_total = sum(len(v) for v in cand.values())

    # ---- 过约束（check_insn，寄存器位填安全号）与 llvm-mc、规范解码段的条件
    rej_cons, rej_mc, rej_dec, safe, by_tpl = Counter(), Counter(), Counter(), {}, OrderedDict()
    gated = Counter()                                             # (uid, 成员) → 在这个成员上未定义的骨架数
    words, owner = [], []
    active = []
    plans_by_uid = OrderedDict((p.uid, p) for p in plans)
    for p in plans:
        try:
            safe[p.uid] = safe_regs(p)
        except RuntimeError as ex:
            skipped.append((p.uid, str(ex)))
            continue
        active.append(p)
        seen = set()
        for skel, is_b in cand[p.uid]:
            if skel in seen:
                continue
            seen.add(skel)
            word = iu.encode_with_regs(p.row, skel, safe[p.uid])
            if iu.check_insn(p.row, word, p.sem, "main"):
                rej_cons[p.uid] += 1
                continue
            words.append(word)                     # 送 llvm-mc 的是填好安全号的完整编码（寄存器位全 0 时别名会走样）
            owner.append((p.uid, skel))
    texts = mc.disassemble(words)
    def keep(p, skel):
        """规范解码段条件下这条骨架收不收。丢掉的记进 rej_dec；只在部分成员上未定义的记进 gated。"""
        drop, bad = gate_verdict(p, skel)
        if drop:
            rej_dec[p.uid] += 1
            return False
        gated.update((p.uid, m) for m in bad)
        return True


    valid = OrderedDict((p.uid, []) for p in plans)
    for (uid, skel), text in zip(owner, texts):
        if text is None:
            rej_mc[uid] += 1
            continue
        if keep(plans_by_uid[uid], skel):
            valid[uid].append((skel, text))
    boundary = OrderedDict()
    for p in plans:
        got = valid[p.uid]
        if p.cls == "large" and p.coupled and not p.logimm:
            got = stride_take(got, COUPLED_CAP)
        boundary[p.uid] = got

    # ---- random 槽位（只有大空间才有）
    rng = random.Random("%d|skeleton-pool" % args.seed)
    attempts, rnd = Counter(), OrderedDict((p.uid, []) for p in plans)
    budget = OrderedDict((p.uid, args.max_attempts) for p in active if p.cls == "large")
    for rnd_no in range(ROUNDS):                   # 最多 3 轮，每轮把剩余的候选预算平分
        left = ROUNDS - rnd_no
        pending = [p for p in active if p.uid in budget and len(rnd[p.uid]) < args.random_per_tpl and budget[p.uid] > 0
                   and C[p.uid] - len(boundary[p.uid]) - len(rnd[p.uid]) > 0]        # 取值空间已经用完的不再试
        if not pending:
            break
        words, owner = [], []
        for p in pending:
            seen = {s for s, _ in boundary[p.uid]} | {s for s, _ in rnd[p.uid]}
            take = -(-budget[p.uid] // left)
            n = 0
            while n < take and budget[p.uid] > 0:
                a = p.random_assignment(rng)
                budget[p.uid] -= 1
                attempts[p.uid] += 1
                if not p.legal(p.word_of(a)):
                    continue
                skel = p.word_of(a)
                if skel in seen:
                    continue
                seen.add(skel)
                word = iu.encode_with_regs(p.row, skel, safe[p.uid])
                if iu.check_insn(p.row, word, p.sem, "main"):
                    rej_cons[p.uid] += 1
                    continue
                words.append(word)
                owner.append((p.uid, skel))
                n += 1
        texts = mc.disassemble(words)
        for (uid, skel), text in zip(owner, texts):
            if text is None:
                rej_mc[uid] += 1
            elif len(rnd[uid]) < args.random_per_tpl and keep(plans_by_uid[uid], skel):   # 在成员上未定义的不占 random 的名额
                rnd[uid].append((skel, text))

    # ---- 落盘用的记录
    records, detail = [], []
    for p in active:
        def exact(text):
            if p.access is not None:
                return p.access
            if p.addr and p.addr["form"] not in ("literal",) and (p.sem.get("mem_class") == "simd_ldst"):
                return iu.ldst_bytes(text)
            return None
        n_b, n_r = 0, 0
        for slot, lst in (("boundary", boundary[p.uid]), ("random", rnd[p.uid])):
            for skel, text in lst:
                try:
                    shape = p.gs.shape_matches(p.row, text)
                except (ValueError, IndexError):
                    shape = False
                records.append(OrderedDict([("uid", p.uid), ("word", "0x%08X" % skel), ("slot_type", slot),
                                            ("idx", n_b if slot == "boundary" else n_r),
                                            ("asm", text), ("access_bytes", exact(text)), ("shape", shape)]))
                if slot == "boundary":
                    n_b += 1
                else:
                    n_r += 1
        detail.append(OrderedDict([("uid", p.uid), ("mnemonic", p.row["mnemonic"]), ("class", p.cls), ("coupled", p.coupled),
                                   ("space", C[p.uid]), ("nonreg_bits", p.nbits),
                                   ("boundary", n_b), ("random", n_r), ("attempts", attempts[p.uid]),
                                   ("rejected", OrderedDict([("constraints", rej_cons[p.uid]), ("llvm_mc", rej_mc[p.uid]),
                                                             ("decode_undef", rej_dec[p.uid])]))]))
    zero = [d["uid"] for d in detail if d["boundary"] + d["random"] == 0]
    under = [OrderedDict([("uid", d["uid"]), ("class", d["class"]), ("space", d["space"]), ("boundary", d["boundary"]),
                          ("random", d["random"]), ("attempts", d["attempts"]),
                          ("reason", "取值空间只有 %d 种，去掉边界骨架只剩 %d 种" % (d["space"], d["space"] - d["boundary"])
                           if d["space"] - d["boundary"] < args.random_per_tpl else
                           "试满 %d 个候选后只有 %d 条合法" % (d["attempts"], d["random"]))])
             for d in detail if d["class"] == "large" and d["random"] < args.random_per_tpl]
    cls_count = Counter(d["class"] for d in detail)
    unc = OrderedDict()                                # 分桶避不开的：这个成员的指令池里有这条模板，却有骨架在它上面未定义
    for u, m in sorted(gated):
        if m in support.get(u, []):
            row = unc.setdefault(u, OrderedDict([("feats", sorted(set(gates[u].feats) - feats[m])), ("members", []), ("skeletons", 0)]))
            row["members"].append(m)
            row["skeletons"] += gated[(u, m)]
    capped = [p.uid for p in active if p.addr and p.addr["field"] and key(p.addr["field"]) in p.feasible]
    lit = [p.uid for p in active if p.addr and p.addr["form"] == "literal"]
    manifest = OrderedDict([
        ("kind", "skeleton_pool"), ("created", time.strftime("%Y-%m-%dT%H:%M:%S")),
        ("members", keys), ("real_machines", real_ids), ("emulators", args.emulator),
        ("buckets", OrderedDict((gb.bucket_hash(s), OrderedDict([("members", list(s)), ("templates", len(v))])) for s, v in buckets.items())),
        ("pool", OrderedDict([
            ("rule", "ssh_targets.txt 里的真机加 --emulator 的并集：EL0、非分支、非系统、不用 SVE / SME、pass_all、不在暂存队列里"),
            ("templates", len(union)), ("skipped", skipped),
            ("semantics", os.path.abspath(args.semantics)), ("semantics_sha256", sha256_of(args.semantics)),
            ("templates_file", os.path.abspath(args.templates)), ("templates_sha256", sha256_of(args.templates))])),
        ("rules", OrderedDict([
            ("random_per_tpl", args.random_per_tpl), ("max_attempts", MAX_ATTEMPTS), ("rounds", ROUNDS),
            ("small_cap", SMALL_CAP), ("boundary_cap", BOUNDARY_CAP), ("coupled_cap", COUPLED_CAP), ("mc_batch", MC_BATCH),
            ("seed", args.seed), ("validity", "check_insn(policy=main)（寄存器位填安全号 1、2、3…，避开 0 和 31）之后 llvm-mc --disassemble 解码得出"),
            ("coupled_rule", "has_decode_undef 为真、或含逻辑立即数 N:immr:imms、或有跨位域约束的模板：逻辑立即数先用 llvm-mc 反算典型合法掩码，"
                             "其余把确定性边界试探的结果按步长均匀截到 min(16, 合法数) 条作 boundary"),
            ("offset_cap_bytes", OFFSET_CAP),
            ("offset_cap_rule", "访存偏移立即数 × 倍数的绝对值不超过 0x3F00 字节（地址引擎要把基址反推回 64KB 沙箱）；超出的边界值换成最大可行值，"
                                "random 只在可行值里抽"),
            ("templates_offset_capped", capped), ("label_range", list(LABEL_RANGE)), ("templates_literal", lit),
            ("log_imm_masks", OrderedDict((str(w), OrderedDict([("tried", len(LOG_IMM_MASKS[w])), ("assembled", len(logimm[w])),
                                                                ("masks", [m for m, _ in logimm[w]])])) for w in (32, 64))),
        ])),
        ("classes", OrderedDict([("pure", cls_count["pure"]), ("small", cls_count["small"]), ("large", cls_count["large"])])),
        ("coupled_templates", sum(1 for d in detail if d["coupled"])),
        ("boundary_total", sum(d["boundary"] for d in detail)), ("random_total", sum(d["random"] for d in detail)),
        ("skeletons_total", len(records)),
        ("rejected", OrderedDict([("constraints", sum(rej_cons.values())), ("llvm_mc", sum(rej_mc.values())),
                                  ("decode_undef", sum(rej_dec.values())),
                                  ("templates_hit", OrderedDict([("constraints", sorted(rej_cons)), ("llvm_mc", sorted(rej_mc)),
                                                                 ("decode_undef", sorted(rej_dec))]))])),
        ("decode_gates", OrderedDict([
            ("rule", "sidecar 的 decode_undef（规范解码段里 if … then EndOfDecode(Decode_UNDEF) 的条件）逐条骨架判断："
                     "特性齐全时也未定义的、或在全部成员上都未定义的不收（rejected.decode_undef）；只在部分成员上未定义的照收，"
                     "记在 feature_gated 里，由 gen/run_s2_stages.py 按桶成员的特性集过滤"),
            ("templates_with_conditions", sum(1 for p in active if gates[p.uid].stmts)),
            ("templates_unparsed", sorted(p.uid for p in active if gates[p.uid].status == "unparsed")),   # 条件没解析全：这些模板只靠 llvm-mc 挡保留编码
            ("deliberate_undef", sorted(deliberate)),
            ("feature_gated", OrderedDict([
                ("rule", "骨架在部分成员上未定义（成员缺解码条件要求的特性）。这个成员的指令池里本来就没有这条模板的（要求的特性在模板 "
                         "required_features 里），分桶时就避开了；在的（uncovered）分桶避不开，只能靠逐条编码过滤"),
                ("templates", len({u for u, _ in gated})),
                ("skeletons", sum(gated.values())),
                ("uncovered", unc),
            ])),
        ])),
        ("alias_printed", sum(1 for x in records if not x["shape"])),
        ("underfilled_templates", under), ("zero_skeleton_alarm", zero),
        ("llvm", OrderedDict([("cmd", " ".join(mc.cmd)), ("version", mc.version), ("batches", mc.batches)])),
        ("elapsed_seconds", round(time.time() - t0, 3)), ("templates_detail", detail),
    ])
    text = "\n".join(json.dumps(x, ensure_ascii=False) for x in records) + "\n"
    manifest["files"] = OrderedDict([("skeletons.jsonl", OrderedDict([("records", len(records)), ("bytes", len(text.encode("utf-8")))]))])
    mtext = json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    return text, mtext, manifest


def main():
    ap = argparse.ArgumentParser(description="离线 4 字节骨架池：每条模板的非寄存器位域骨架，boundary 与 random 两类槽位。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--out-dir", default=DEFAULT_OUT)
    ap.add_argument("--random-per-tpl", type=int, default=RANDOM_PER_TPL, help="每条大空间模板的 random 合法骨架目标数（默认 200）")
    ap.add_argument("--max-attempts", type=int, default=MAX_ATTEMPTS, help="每条模板最多试多少个候选（默认 2000）")
    ap.add_argument("--seed", type=int, default=20261225)
    ap.add_argument("--emulator", action="append", default=[], help="参与的模拟器档案键（如 qemu-aarch64@max），可以重复")
    ap.add_argument("--machines", help="参与的真机代号，逗号分隔；默认 ssh_targets.txt 里的全部")
    ap.add_argument("--min-machines", type=int, default=2, help="成员数少于这个值的模板不进骨架池（模拟器也算成员）")
    ap.add_argument("--templates", default=DEFAULT_TEMPLATES)
    ap.add_argument("--profiles", default=DEFAULT_PROFILES)
    ap.add_argument("--semantics", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl"))
    ap.add_argument("--targets", default=DEFAULT_TARGETS)
    ap.add_argument("--llvm-mc", default=None, help="llvm-mc 的路径；默认到 PATH 里找")
    ap.add_argument("--check", action="store_true", help="不写文件，只核对 --out-dir 里的两个文件与重新生成的结果是否逐字节相同")
    args = ap.parse_args()
    if not args.emulator:
        args.emulator = ["qemu-aarch64@max"]
    exe = args.llvm_mc or shutil.which("llvm-mc")
    if not exe:
        sys.exit("找不到 llvm-mc（用 --llvm-mc 指定路径）")
    text, mtext, manifest = build(args)
    rel = os.path.relpath(os.path.abspath(args.out_dir), EL0_MVP_DIR)
    p_sk, p_mf = os.path.join(args.out_dir, "skeletons.jsonl"), os.path.join(args.out_dir, "manifest.json")
    if args.check:
        # manifest 里的生成时间与耗时每次都不一样，核对时两边都去掉
        strip = lambda m: {k: v for k, v in m.items() if k not in ("created", "elapsed_seconds")}
        ok = os.path.exists(p_sk) and open(p_sk, "rb").read() == text.encode("utf-8") and \
            os.path.exists(p_mf) and json.loads(json.dumps(strip(json.load(open(p_mf, "r", encoding="utf-8"))))) == \
            json.loads(json.dumps(strip(manifest)))
        print("%s：%d 条模板，%d 条骨架；带在目录里的%s" % (rel, manifest["pool"]["templates"], manifest["skeletons_total"],
                                                  "逐字节相同" if ok else "不一致（重新跑一次不带 --check 的命令）"))
        return 0 if ok else 1
    os.makedirs(args.out_dir, exist_ok=True)
    with open(p_sk, "w", encoding="utf-8") as f:
        f.write(text)
    with open(p_mf, "w", encoding="utf-8") as f:
        f.write(mtext)
    r, c = manifest["rules"], manifest["classes"]
    print("已写入 %s：%d 条模板 → %d 条骨架（boundary %d、random %d），%.1f 秒" % (
        rel, manifest["pool"]["templates"], manifest["skeletons_total"], manifest["boundary_total"], manifest["random_total"],
        manifest["elapsed_seconds"]))
    print("  三类：纯寄存器 %d、小位宽 %d、大位宽 / 耦合 %d（其中耦合 %d）；别名写法 %d 条" % (
        c["pure"], c["small"], c["large"], manifest["coupled_templates"], manifest["alias_printed"]))
    print("  拒绝：约束 %d 个候选（%d 条模板）、llvm-mc %d 个候选（%d 条模板）、规范解码段的 UNDEFINED 条件 %d 条骨架（%d 条模板）；llvm-mc 批次 %d" % (
        manifest["rejected"]["constraints"], len(manifest["rejected"]["templates_hit"]["constraints"]),
        manifest["rejected"]["llvm_mc"], len(manifest["rejected"]["templates_hit"]["llvm_mc"]),
        manifest["rejected"]["decode_undef"], len(manifest["rejected"]["templates_hit"]["decode_undef"]), manifest["llvm"]["batches"]))
    g = manifest["decode_gates"]
    print("  解码段的 UNDEFINED 条件：有条件的模板 %d 条，条件没解析全的 %d 条；故意留着的未定义对照 %d 条（%s）；"
          "只在部分成员上未定义、留给调度脚本过滤的骨架 %d 条（%d 条模板），其中要求的特性不在 required_features 里的：%s" % (
              g["templates_with_conditions"], len(g["templates_unparsed"]), len(g["deliberate_undef"]),
              "、".join(u.split("/")[-1] for u in g["deliberate_undef"]) or "无",
              g["feature_gated"]["skeletons"], g["feature_gated"]["templates"],
              "、".join("%s %d 条（%s；%s）" % (u.split("/")[-1], v["skeletons"], "、".join(v["feats"]), "、".join(v["members"]))
                        for u, v in g["feature_gated"]["uncovered"].items()) or "无"))
    print("  访存偏移受限的模板 %d 条；字面量加载 %d 条；逻辑立即数典型掩码汇编得出 %d / %d 个（32 位）、%d / %d 个（64 位）" % (
        len(r["templates_offset_capped"]), len(r["templates_literal"]),
        r["log_imm_masks"]["32"]["assembled"], r["log_imm_masks"]["32"]["tried"],
        r["log_imm_masks"]["64"]["assembled"], r["log_imm_masks"]["64"]["tried"]))
    print("  没凑满 random 的模板 %d 条；无法实例化的模板 %d 条" % (len(manifest["underfilled_templates"]), len(manifest["pool"]["skipped"])))
    if manifest["zero_skeleton_alarm"]:
        print("**** 告警：%d 条模板一条合法骨架都没有：%s" % (len(manifest["zero_skeleton_alarm"]),
                                              "、".join(manifest["zero_skeleton_alarm"][:10])), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
