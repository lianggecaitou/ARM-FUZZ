"""gen/gen_chain.py —— 多指令依赖链生成器（任务七 M2-a，Stage 3A 的用例来源）。

    python3 -I gen/gen_chain.py --emit cross_campaigns/m2_chain_3a                   # 按任务书 4.1 的配额生成 6 个桶
    python3 -I gen/gen_chain.py --emit <目录> --buckets b_d1f70ac4 --scale 0.1        # 只生成部分桶、按比例缩小（试跑、单测用）
    python3 -I gen/gen_chain.py --emit <目录> --no-llvm                               # 生成后不调 llvm-mc 核对反汇编（元数据里用推算出来的文本）
    python3 -I gen/gen_chain.py --emit <目录> --stats -                               # 不写 m2_chain/gen_stats.json

输入（全部只读）：template_builder/output/a64_templates_v1.jsonl、data/instruction_semantics_v1.jsonl、
s2_boundary/skeleton_pool/（骨架池，只读复用）、machines/hardware_profiles.json、machines/ssh_targets.txt。
输出：<目录>/<桶名>/{cases.bin, cases_meta.jsonl, bucket.json}（gen/diff_results.py、gen/replay_diffs.py 认的桶目录），
另写 m2_chain/gen_stats.json（覆盖率、依赖密度、重试与回退计数、耗时）。

生成热路径里没有 llvm-mc：指令编码 = 骨架池的非寄存器位 + gen/insn_utils.encode_with_regs 填寄存器位，合规性由
check_insn（单步）与 check_seq（整条序列）静态校验。llvm-mc 只在全部用例生成之后做一遍反汇编（填元数据里的 asm、
数一遍实际编码与骨架是不是同一个写法），--no-llvm 可以关掉；生成耗时与反汇编耗时分开记。

桶与双池（任务书 2.2）：桶的划分与骨架池同一套算法（各机指令池 → 支持它的成员集合）。对桶 B：
  exclusive_pool(B)   支持集合恰好等于 B 成员集合的有效模板——锚点只能从这里取；
  common_pool(B)      B 的全部成员都支持的有效模板——其余槽位从这里取。
多指令主轨只比单指令池多排除两类：UDF（放在序列中段会立刻 SIGILL）和 sidecar 里 mem_class == exclusive 的独占访问族；
FJCVTZS 照常参与，只是元数据里标 contains_kp920_watch。
锚点按“洗牌轮询”抽：桶的独占模板先按种子洗一次牌，每次挑锚点在能放进当前槽位的模板里取用得最少的（用过的次数相同就按洗牌顺序），
所以 2,000 条链跑完，每条独占模板至少被轮到一次；实在放不进任何槽位的记进 uncovered_active_templates。

寄存器角色（任务书 2.3）：SP 全程只读（初值沙箱 + 0xC000，不用作基址）；base_regs 2 个只读；idx_reg 1 个只读（初值是受控小偏移）；
wb_regs 最多 2 个，每条回写访存独占一个；hot_x / hot_v 各 4 个是热依赖池；通用寄存器对在 X0–X28 里选不与受保护角色重叠的偶对。
每条链先在不依赖环境的情况下定好“哪一步放哪条模板的哪条骨架、各操作数用哪个寄存器”（规划 + 材料化），
再与 8 组环境逐一绑定（寄存器初值、FPCR、标志位、种子、访存锚点），绑定后每个 seq_ir 都独立过一遍 check_seq；
某个环境过不了就按确定性的顺序把锚点挪到附近的合法点重验，仍不过就整条链换一组随机数重新规划。

访存地址模型：不回写的访存基址只能是 base_regs[0] 或 [1]，同一个基址上第一条访存的偏移是这个基址的参考偏移 ref，
之后同基址上要求对齐的访存，偏移要满足 (off − ref) % align == 0，各步偏移与参考偏移之差不超过 OFF_WINDOW；
绑定时 base = 锚点 − ref，锚点在环境里取 16 字节对齐的点（Env 4 对要求对齐的参考步取 boundary − align），
于是每一步的 ea = 锚点 + (off − ref)。回写访存（前 / 后索引）用 wb_reg，初值让访问落在锚点上。
STLF 链：base_0 = ea_store − imm_s，base_1 = (ea_store + delta) − imm_l（双基址别名）或共用 base_0（同基址直连，要求 imm_l − imm_s == delta，
把所有能配上的 (写, 读, delta) 联合枚举出来挑，一类里一个都配不上才退回双基址）；重叠类别与基址模式按链序号分层（每 10 条一组
4 exact / 3 sub / 3 partial、3 同基址 / 7 双基址，组内顺序按桶种子洗牌），不是逐条独立抽样；
中间的访存锚点只用 base_0，免得抢在读之前成为 base_1 的参考。
PC 相对加载的落点限定在代码页里确定不变的两段：序言 + 本条序列的指令（[0, 8 + 4L + 4)）与页尾的字面量池，不读上一条用例留下的陈旧指令字。
cross_domain_chain 的长度下限是 4：L = 4 时放不下 5 个环节，省掉末尾那条消费 x_b 的整数指令（GP → V → GP 的往返仍然完整）。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import sys
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))


def load_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


iu = load_path("insn_utils", os.path.join(GEN_DIR, "insn_utils.py"))
tc = load_path("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))
ep = load_path("env_profiles", os.path.join(GEN_DIR, "env_profiles.py"))      # 整数 / 浮点极值表（INT_EDGE、reg_pattern），与单指令环境画像同一套
gs = load_path("gen_single", os.path.join(GEN_DIR, "gen_single.py"))
gb = load_path("gen_buckets", os.path.join(GEN_DIR, "gen_buckets.py"))
dgl = load_path("decode_gates", os.path.join(GEN_DIR, "decode_gates.py"))
rb = load_path("run_buckets", os.path.join(GEN_DIR, "run_buckets.py"))

QEMU, EMU = "qemu-aarch64", "qemu-aarch64@max"
CAMPAIGN, BASE_SEED, ENVS = "m2_chain_3a", 20261225, 8
CODE_BASE_OFFSET = 8                     # runner_el0.c 的 CODE_PROLOGUE_BYTES：测试指令在代码页里的起点（任务 0 核实）
KP920_WATCH_UIDS = {"A64/simd_dp/float2int/FJCVTZS_32D_float2int"}
MODES = ("general_dep", "stlf_chain", "flag_chain", "cross_domain_chain")
# 任务书 4.1：桶 → (依赖链数, 四种模式的条数)
QUOTAS = OrderedDict([
    ("b_c3deb2a3", (800, (400, 200, 100, 100))),
    ("b_ea0a20ce", (500, (250, 125, 63, 62))),
    ("b_e7d9a61e", (100, (50, 25, 13, 12))),
    ("b_d1f70ac4", (120, (60, 30, 15, 15))),
    ("b_01a18228", (180, (90, 45, 23, 22))),
    ("b_e7526744", (300, (150, 75, 38, 37))),
])
ENV_NAMES = ("int_edge", "fp_edge", "fpcr_rmode", "fpcr_fz", "boundary_nzcv", "random_5", "random_6", "random_7")
BOUNDARIES = (0x4000, 0x8000, 0xC000, 0x8040, 0x4040)        # Env 4 的锚点：4KB / 16KB 逻辑页边界与 64 字节缓存行边界
FPCR_DEFAULT, FPCR_RP, FPCR_RM, FPCR_RZ = ep.FPCR_DEFAULT, ep.FPCR_RP, ep.FPCR_RM, ep.FPCR_RZ
INDEX_VALUES, INDEX_VALUES_UNALIGNED = (0, 8, -8, 16), (1, 2, 3)
OFF_WINDOW = 0x1D00                     # 同一基址上各步偏移与参考偏移之差的上限：锚点在 [0x2000, 0xE000] 里随便取，访问都留在安全区
SP_OFF = 0xC000
LIT_POOL = (0xFF0, 0xFF8)
SANDBOX = tc.SANDBOX_ADDR
MASK64 = iu.MASK64
MAX_ATTEMPTS = 40                       # 一条链最多重新规划多少次
# 高延迟指令：除法、平方根、乘法与乘加一族、点积 / 矩阵乘、加密哈希；非严格对齐的访存也算
SLOW_MNEMONICS = {"FDIV", "FSQRT", "SDIV", "UDIV", "MUL", "MNEG", "MADD", "MSUB", "SMADDL", "SMSUBL", "SMULH", "SMULL", "UMADDL", "UMSUBL",
                  "UMULH", "UMULL", "FMADD", "FMSUB", "FNMADD", "FNMSUB", "FMUL", "FMULX", "FMLA", "FMLS", "PMULL", "PMULL2", "PMUL", "SDOT",
                  "UDOT", "SUDOT", "USDOT", "SMMLA", "UMMLA", "USMMLA", "BFDOT", "BFMMLA", "BFMLAL", "BFMLAL2", "BFMLSL", "BFMLSL2", "FMLAL",
                  "FMLAL2", "FMLSL", "FMLSL2"}
SLOW_PREFIXES = ("SHA", "AES", "SM3", "SM4", "EOR3", "BCAX", "RAX1", "XAR")
REG_RE = re.compile(r"(?<![a-z0-9_.#])(?:([xw]\d+|sp|[xw]zr)|([bhsdqv]\d+))(?![a-z0-9_])")


def sha256_u64(*parts):
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16], 16)


def norm_asm(text):
    """反汇编文本里的寄存器号抹掉、空白压成一个空格之后的样子：比较实际编码与骨架是不是同一个写法。"""
    return REG_RE.sub(lambda m: "V" if m.group(2) else "R", text.split("//")[0].replace("\t", " ").strip())


def now_text():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def word_of(skel):
    return int(skel["word"], 16) if isinstance(skel["word"], str) else skel["word"]


def align_down(x, a):
    return x & ~(a - 1)


def overlap_deltas(w_s, w_l):
    """部分重叠：delta ∈ {−2, −1, +1, +2, +3} 里让 [delta, delta + w_l) 与 [0, w_s) 至少 1 字节相交、且互不包含的那些。"""
    return [d for d in (-2, -1, 1, 2, 3)
            if d < w_s and d + w_l > 0 and not (d >= 0 and d + w_l <= w_s) and not (d <= 0 and d + w_l >= w_s)]


class TInfo(object):
    """一条模板在多指令生成里要反复用的事实：操作数、寄存器对 / 列表、寻址形式、分类标签（任务书 3.1）。"""

    def __init__(self, row, rec):
        self.row, self.rec = row, rec
        self.ops = iu.operands(row)
        self.lists = iu.reg_lists(row)
        self.groups = iu.reg_groups(row)
        self.addr = iu.addressing(row)
        self.width = OrderedDict((parts[0]["name"], sum(p["width"] for p in parts)) for parts in self.groups.values())
        self.span = OrderedDict((parts[0]["name"], next((l for o, l in (self.lists or []) if o is parts[0]), 1)) for parts in self.groups.values())
        gpr = [o for o in self.ops if o["kind"] == "reg_gpr" and not o["bitfield"]["is_mem_base"] and not o["bitfield"]["is_mem_index"]]
        simd = [o for o in self.ops if o["kind"] != "reg_gpr"]
        self.r_x, self.w_x = any("R" in o["bitfield"]["access"] for o in gpr), any("W" in o["bitfield"]["access"] for o in gpr)
        self.r_v, self.w_v = any("R" in o["bitfield"]["access"] for o in simd), any("W" in o["bitfield"]["access"] for o in simd)
        self.mem = self.addr is not None
        self.base_op = next((o for o in self.ops if o["bitfield"]["is_mem_base"]), None)
        self.idx_op = next((o for o in self.ops if o["bitfield"]["is_mem_index"]), None)
        if self.addr and self.addr["form"] == "regpost":                      # 后索引寄存器形式：模板没把 Rm 标成变址，按角色找
            self.idx_op = next(o for o in self.ops if o["kind"] == "reg_gpr" and o["role"] == "m")
        mc = rec.get("mem_class") if rec else None
        labels = set()
        if not self.mem:
            if gpr and not simd:
                labels.add("int_alu")
            if simd and not gpr:
                labels.add("fp_simd")
        if self.r_x and self.w_v:
            labels.add("gp_to_v")
        if self.r_v and self.w_x:
            labels.add("v_to_gp")
        if row["semantics"]["touches_flags"]:
            labels.add("flag_set")
        if rec and rec.get("reads_nzcv"):
            labels.add("flag_use")
        mn = row["mnemonic"].upper()
        if mn in SLOW_MNEMONICS or mn.startswith(SLOW_PREFIXES) or (
                self.mem and mc in ("load", "store", "pair_load", "pair_store", "simd_ldst", "prefetch") and not (rec or {}).get("align_strict")):
            labels.add("slow_ops")
        # 普通标量访存：两个通用寄存器操作数（一个是基址，一个是数据）、立即数偏移位域、不回写、不变址
        plain = bool(self.addr and self.addr["form"] == "imm" and self.addr["field"] is not None and len(self.ops) == 2
                     and all(o["kind"] == "reg_gpr" for o in self.ops) and sum(o["bitfield"]["is_mem_base"] for o in self.ops) == 1
                     and not any(o["bitfield"]["is_mem_index"] for o in self.ops))
        if plain and mc == "store" and rec.get("real_is_store") and not rec.get("align_strict") and rec.get("access_bytes"):
            labels.add("ord_store")
        if plain and mc == "load" and rec.get("real_is_load") and not rec.get("align_strict") and rec.get("access_bytes"):
            labels.add("ord_load")
        self.labels = labels


# ---------------------------------------------------------------- 3B1 元数据用到的纯函数

def has_nzcv_reader_after_kp920(steps):
    """链里至少有一个 FJCVTZS，并且它之后的某一步读取 NZCV（flag_use）。"""
    seen = False
    for st in steps:
        if st.get("uid") in KP920_WATCH_UIDS:
            seen = True
        elif seen and "flag_use" in (st.get("labels") or []):
            return True
    return False


def tc_key(bucket_id, words, init_x, init_v, sp, nzcv, fpcr, mem_seed):
    """用例内容的确定性短哈希（sha256 前 16 hex）。不含 case_id / seq_id。"""
    payload = OrderedDict([
        ("bucket_id", bucket_id),
        ("words", ["0x%08X" % (w & 0xFFFFFFFF) for w in words]),
        ("init_x", ["0x%016X" % (x & MASK64) for x in init_x]),
        ("init_v", [["0x%016X" % (lo & MASK64), "0x%016X" % (hi & MASK64)] for lo, hi in init_v]),
        ("sp", "0x%016X" % (sp & MASK64)),
        ("nzcv", "0x%08X" % (nzcv & 0xFFFFFFFF)),
        ("fpcr", "0x%08X" % (fpcr & 0xFFFFFFFF)),
        ("mem_seed", "0x%016X" % (mem_seed & MASK64)),
    ])
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


def tc_key_from_ir(ir, bucket_id):
    return tc_key(bucket_id, ir["words"], ir["init_x"], ir["init_v"], ir["init_sp"], ir["nzcv"], ir["fpcr"], ir["mem_seed"])


def tc_key_from_testcase(c, bucket_id):
    n = c["insn_count"]
    return tc_key(bucket_id, c["code"][:n], c["init_x"], c["init_v"], c["init_sp"], c["init_nzcv"], c["init_fpcr"], c["mem_seed"])


# ---------------------------------------------------------------- 世界：模板、骨架池、桶、双池

class World(object):
    def __init__(self, args):
        self.args = args
        self.counters = Counter()
        self.info = {}

    def setup(self):
        a = self.args
        with open(a.profiles, "r", encoding="utf-8") as f:
            self.profiles = json.load(f, object_pairs_hook=OrderedDict)
        self.targets = rb.load_targets(a.targets)
        self.real_ids = [m.strip() for m in a.machines.split(",") if m.strip()] if a.machines else list(self.targets)
        bad = [m for m in self.real_ids if m not in self.profiles]
        if bad:
            sys.exit("特性档案 %s 里没有这些机器：%s" % (a.profiles, "、".join(bad)))
        keys = self.real_ids + [EMU]
        self.feats = {k: set(self.profiles[k]["feats"]) for k in keys}
        self.rows = gs.load_templates(a.templates)
        self.sem = gs.load_semantics(a.semantics)
        self.row_of = OrderedDict((r["uid"], r) for r in self.rows)
        self.pool = {}
        with open(os.path.join(a.pool_dir, "skeletons.jsonl"), "r", encoding="utf-8") as f:
            for line in f:
                x = json.loads(line, object_pairs_hook=OrderedDict)
                self.pool.setdefault(x["uid"], OrderedDict([("boundary", []), ("random", [])]))[x["slot_type"]].append(x)
        with open(os.path.join(a.pool_dir, "manifest.json"), "r", encoding="utf-8") as f:
            self.manifest = json.load(f, object_pairs_hook=OrderedDict)
        support = {}
        for k in keys:
            for r in gs.select_pool(self.rows, self.feats[k], self.sem)[0]:
                support.setdefault(r["uid"], []).append(k)
        self.support = {uid: tuple(k for k in keys if k in support.get(uid, [])) for uid in self.pool}
        self.buckets = OrderedDict()
        for uid in self.pool:
            s = self.support[uid]
            if len(s) >= a.min_machines:
                self.buckets.setdefault(s, []).append(uid)
        self.bid_of = {s: gb.bucket_hash(s) for s in self.buckets}
        have = Counter(self.bid_of[s] for s, us in self.buckets.items() for _ in us)
        want = Counter({k: v["templates"] for k, v in self.manifest["buckets"].items()})
        if not a.machines and have != want:
            sys.exit("按现在的特性档案分出来的桶与骨架池 manifest.json 对不上：现在 %s，骨架池 %s" % (dict(have), dict(want)))
        self.fp16 = {s: all("FEAT_FP16" in self.feats[k] for k in s) for s in self.buckets}
        blind = sorted(uid for uid in self.pool if uid in (self.sem.header.get("decode_undef_unparsed_with_feats") or []))
        if blind:
            sys.exit("这些模板的解码段里有带特性项却解析不了的条件，不能发：\n  %s" % "\n  ".join(blind[:20]))
        self.gates = {uid: dgl.Gates((self.sem.of(uid) or {}).get("decode_undef")) for uid in self.pool}
        # 规范解码段的条件按桶成员过滤（与 gen/run_s2_stages.py 同一做法）
        self.bpool = OrderedDict()
        for s in self.buckets:
            keep = OrderedDict()
            for uid in self.buckets[s]:
                g = self.gates[uid]
                if not g.stmts or self.row_of[uid]["group_path"][0] == "reserved":
                    keep[uid] = self.pool[uid]
                    continue
                left = OrderedDict((w, [x for x in self.pool[uid][w] if not any(g.undefined(word_of(x), self.feats[m]) for m in s)])
                                   for w in ("boundary", "random"))
                if any(left.values()):
                    keep[uid] = left
            self.bpool[s] = keep
        # 多指令主轨的过滤：去掉 UDF 与独占访问族（任务书 2.1）
        self.excluded = OrderedDict([("UDF", []), ("exclusive", [])])
        self.valid = {}
        for uid in self.pool:
            row = self.row_of[uid]
            rec = self.sem.of(uid) or {}
            if row["mnemonic"].upper() == "UDF" or row["group_path"][0] == "reserved":
                self.excluded["UDF"].append(uid)
                self.valid[uid] = False
            elif rec.get("mem_class") == "exclusive":
                self.excluded["exclusive"].append(uid)
                self.valid[uid] = False
            else:
                self.valid[uid] = True
        for uid in self.pool:
            try:
                self.info[uid] = TInfo(self.row_of[uid], self.sem.of(uid))
            except ValueError:
                self.info[uid], self.valid[uid] = None, False
                self.counters["templates_unparsable"] += 1
        self.excl, self.common = OrderedDict(), OrderedDict()
        for s in self.buckets:
            self.excl[s] = [uid for uid in self.bpool[s] if self.support[uid] == s and self.valid[uid]]
            us = []
            for s2 in self.buckets:
                if set(s) <= set(s2):
                    us += [uid for uid in self.bpool[s2] if self.valid[uid] and uid not in us]
            self.common[s] = us
        self.templates_by_uid = self.row_of
        self.semantics_by_uid = self.sem.records
        return self


# ---------------------------------------------------------------- 一条链的材料化状态

def make_roles(rng):
    """一条链的寄存器角色分区（任务书 2.3）：base_regs 2 个、idx_reg 1 个、hot_x 4 个都从 X0–X29 里抽且两两不交；hot_v 4 个从 V0–V31 里抽。"""
    xs = rng.sample(range(30), 7)
    return OrderedDict([("base_regs", xs[:2]), ("idx_reg", xs[2]), ("wb_regs", []), ("hot_x", xs[3:7]), ("hot_v", rng.sample(range(32), 4))])


class Ctx(object):
    """一条链材料化过程中的状态：寄存器角色、各步的读写记录、基址参考偏移、标志位的最近一次写入。"""

    def __init__(self, roles, idx_value, rng):
        self.roles = roles
        self.idx_value = idx_value
        self.rng = rng
        self.last_write = {"x": {}, "v": {}}
        self.written = {"x": set(), "v": set()}
        self.read_steps = {"x": {}, "v": {}}
        self.base_ref = {0: None, 1: None}
        self.base_info = {}
        self.flag_writer = None
        self.steps = []
        self.k = 0
        self.plan_len = 0

    base_regs = property(lambda o: o.roles["base_regs"])
    idx_reg = property(lambda o: o.roles["idx_reg"])
    wb_regs = property(lambda o: o.roles["wb_regs"])
    hot_x = property(lambda o: o.roles["hot_x"])
    hot_v = property(lambda o: o.roles["hot_v"])

    def locked_writes(self):
        return set(self.base_regs) | {self.idx_reg} | set(self.wb_regs) | {31}

    def new_wb(self, used):
        """给一条回写访存分一个新鲜的 wb_reg：此前没写过、不与任何角色重叠；两个名额都用完了返回 None。"""
        if len(self.wb_regs) >= 2:
            return None
        taken = set(self.base_regs) | {self.idx_reg} | set(self.wb_regs) | set(self.hot_x) | set(used["x"]) | self.written["x"]
        cands = [n for n in range(30) if n not in taken]
        return self.rng.choice(cands) if cands else None

    def expand(self, info, owner, n):
        return iu.used_numbers(info.row, owner, n, info.lists)

    def base_ok(self, b, off, align):
        """这条访存能不能用基址 b：参考偏移还没定就都能用；定了之后要求对齐的访存偏移要与参考偏移同余，且相差不超过 OFF_WINDOW。"""
        ref = self.base_ref[b]
        if ref is None:
            return True
        if align is not None and (off - ref) % align:
            return False
        return abs(off - ref) <= OFF_WINDOW

    def fits(self, info, owner, kind, n, span, used, is_write, limit):
        """编号 n 放进这个操作数合不合适：放得进位域、寄存器对是偶对且落在 X0–X28、不与同一条指令里的其他操作数撞号、写不碰受保护的寄存器。"""
        if kind == "x":
            if n == 31:
                return not is_write and not owner["allow_sp"]          # 零寄存器只能读（可以写 SP 的位域上 31 号是 SP，不取）
            if is_write:
                locked = self.locked_writes()
                if n in locked or (span > 1 and (n % 2 or n + span - 1 > 29)):
                    return False
                return not self.expand(info, owner, n) & (used["x"] | locked)
            return not self.expand(info, owner, n) & used["x"]
        if n >= limit:
            return False
        return not self.expand(info, owner, n) & used["v"]

    def pick_write(self, info, owner, kind, used, span, limit):
        """写操作数的编号：75% 热池（其中 25% 挑已写过的热寄存器造 WAW），25% 冷的可写寄存器；热池里挑不出可用的就退到冷的。"""
        hot = self.hot_x if kind == "x" else self.hot_v
        writable = lambda n: self.fits(info, owner, kind, n, span, used, True, limit)
        r = self.rng.random()
        if r < 0.75:
            c = [h for h in hot if writable(h)]
            if c:
                waw = [h for h in c if h in self.written[kind]]
                if waw and self.rng.random() < 0.25:
                    return self.rng.choice(waw)
                return self.rng.choice(c)
        cold = [n for n in range(limit) if writable(n) and n not in hot]
        pref = [n for n in cold if n not in self.written[kind]]
        c = pref if pref else cold
        return self.rng.choice(c) if c else None

    def pick_read(self, info, owner, kind, used, limit):
        """读操作数的编号：45% 近距 RAW（1–2 步前写的）、30% 跨距 RAW（3–6 步前写的）、15% 热池、10% 冷寄存器或零寄存器。
        选中的那一类挑不出可用的，按 近 → 远 → 热 → 冷 的顺序往下找。"""
        k, hot = self.k, (self.hot_x if kind == "x" else self.hot_v)
        readable = lambda n: self.fits(info, owner, kind, n, 1, used, False, limit)
        locked = self.locked_writes()

        def raw(lo, hi):
            c = [(j, r) for r, j in self.last_write[kind].items() if lo <= k - j <= hi and readable(r)]
            return max(c)[1] if c else None

        def from_hot():
            c = [h for h in hot if readable(h)]
            return self.rng.choice(c) if c else None

        def cold():
            c = [n for n in range(limit) if readable(n) and n not in hot and n not in locked and n not in self.written[kind]]
            if kind == "x" and not owner["allow_sp"] and self.rng.random() < 0.5:
                return 31
            return self.rng.choice(c) if c else None

        r = self.rng.random()
        first = "near" if r < 0.45 else "far" if r < 0.75 else "hot" if r < 0.90 else "cold"
        fns = {"near": lambda: raw(1, 2), "far": lambda: raw(3, 6), "hot": from_hot, "cold": cold}
        for which in [first] + [x for x in ("near", "far", "hot", "cold") if x != first]:
            n = fns[which]()
            if n is not None:
                return n
        return None

    def commit(self, step, base_idx, wb_new, off, strict, align):
        if wb_new is not None:
            self.wb_regs.append(wb_new)
        if base_idx is not None and self.base_ref[base_idx] is None:
            self.base_ref[base_idx] = off
            self.base_info[base_idx] = OrderedDict([("off", off), ("strict", bool(strict)), ("align", align)])
        ops = step["ops"]
        for kind, key in (("x", "writes_x"), ("v", "writes_v")):
            for r in ops[key]:
                self.last_write[kind][r] = self.k
                self.written[kind].add(r)
        for kind, key in (("x", "reads_x"), ("v", "reads_v")):
            for r in ops[key]:
                self.read_steps[kind].setdefault(r, []).append(self.k)
        if "flag_set" in step["labels"]:
            self.flag_writer = self.k
        self.steps.append(step)
        self.k += 1


def dep_stats(steps):
    """一条链的依赖密度：raw_near（距 1–2 步的 RAW）、raw_far（距 3 步以上）、waw、war 各多少条边。"""
    last_w = {"x": {}, "v": {}}
    reads_since = {"x": {}, "v": {}}
    out = OrderedDict([("raw_near", 0), ("raw_far", 0), ("waw", 0), ("war", 0)])
    for k, st in enumerate(steps):
        ops = st["ops"]
        for kind, rk, wk in (("x", "reads_x", "writes_x"), ("v", "reads_v", "writes_v")):
            for r in ops[rk]:
                if r in last_w[kind]:
                    out["raw_near" if k - last_w[kind][r] <= 2 else "raw_far"] += 1
            for r in ops[wk]:
                if r in last_w[kind]:
                    out["waw"] += 1
                if reads_since[kind].get(r):
                    out["war"] += 1
                last_w[kind][r] = k
                reads_since[kind][r] = []
            for r in ops[rk]:
                reads_since[kind].setdefault(r, []).append(k)
    return out


# ---------------------------------------------------------------- 桶内生成

class BucketGen(object):
    def __init__(self, world, members):
        self.w, self.members, self.bid = world, members, world.bid_of[members]
        self.feats, self.fp16_all, self.gates = world.feats, world.fp16[members], world.gates
        self.excl, self.common, self.info = world.excl[members], world.common[members], world.info
        self.row_of, self.sem = world.row_of, world.sem
        self._mem_cache = {}
        # common_pool 里每条模板能用的骨架：按它所属的桶（支持集合恰好等于那个桶的成员）过滤过的那一份
        self.bpools = OrderedDict((uid, world.bpool[world.support[uid]][uid]) for uid in self.common)
        self.by_label = OrderedDict()
        for uid in self.common:
            for lab in self.info[uid].labels:
                self.by_label.setdefault(lab, []).append(uid)
        # STLF 用的普通读 / 写骨架索引：每项 (uid, 骨架, 宽度, 立即数字节数)
        self.stores, self.loads, self.loads_by = [], [], {}
        for uid in self.by_label.get("ord_store", []) + self.by_label.get("ord_load", []):
            for skel in self.skeletons(uid):
                mem = self.skel_mem(uid)[id(skel)]
                if mem is None:
                    continue
                item = (uid, skel, self.sem.of(uid)["access_bytes"], mem["imm"])
                if "ord_store" in self.info[uid].labels:
                    self.stores.append(item)
                else:
                    self.loads.append(item)
                    self.loads_by.setdefault((item[2], item[3]), []).append(item)
        # STLF 链用的写：立即数是 16 的倍数、不超过 0x1000——base_0 = ea_store − imm_s，中间的访存锚点（偏移多为 0）才落在 ea_store 附近、
        # 对齐也与严格访存相容；挑不出就放宽到 |imm| ≤ OFF_WINDOW 的，再不行随便取
        self.stores_stlf = [st for st in self.stores if 0 <= st[3] <= 0x1000 and st[3] % 16 == 0] or \
            [st for st in self.stores if abs(st[3]) <= OFF_WINDOW] or self.stores
        self.wide_stores = [st for st in self.stores_stlf if st[2] >= 2] or self.stores_stlf
        # STLF 链的重叠类别与基址模式按链序号分层：每 10 条一组，4 exact / 3 sub / 3 partial，3 同基址 / 7 双基址，组内顺序按桶种子洗牌
        # （不是逐条独立抽样：桶只有 25 条 STLF 链时也正好按 40 / 30 / 30 与 30 % 分）
        srng = random.Random(sha256_u64(world.args.seed, "stlf-strata", self.bid))
        self.stlf_classes = ["exact"] * 4 + ["sub"] * 3 + ["partial"] * 3
        srng.shuffle(self.stlf_classes)
        self.stlf_same = [True] * 3 + [False] * 7
        srng.shuffle(self.stlf_same)
        self.strict_anchor = any(self.info[uid].mem and ((self.sem.of(uid) or {}).get("align_strict") or self.info[uid].addr["form"] == "literal"
                                                         or (self.sem.of(uid) or {}).get("mem_class") == "prefetch") for uid in self.excl)
        self.cons_anchor = any((not self.info[uid].mem) and self.info[uid].r_x for uid in self.excl)     # 有能放在消费步的锚点吗
        self.flag_anchor = any(self.info[uid].labels & {"flag_set", "flag_use"} for uid in self.excl)    # 有能当 flag_set / flag_use 的锚点吗
        # 锚点的洗牌轮询：洗一次牌，每次在能用的里面取用得最少的
        self.anchor_pos = OrderedDict((uid, i) for i, uid in enumerate(
            random.Random(sha256_u64(world.args.seed, "anchor-order", self.bid)).sample(self.excl, len(self.excl))))
        self.anchor_uses, self.anchor_fail = Counter(), Counter()
        self.chains, self.mode_counts = [], Counter()
        self.retries, self.env_fallbacks, self.failed = 0, 0, 0
        self.counters = Counter()
        self.quota = (0, 0, 0, 0)                                     # 四种模式各几条链（generate() 在生成前填）
        self.stlf_ordinal = None                                      # 3B1 分批生成：桶内累计 STLF 链序号；M2-a 的整桶生成保持 None

    def skeletons(self, uid):
        p = self.bpools[uid]
        return list(p["boundary"]) + list(p["random"])

    def skel_mem(self, uid):
        """这条模板全部骨架的访存信息（缓存）：{骨架对象: seq_mem 的结果或 None}。"""
        if uid not in self._mem_cache:
            row, rec = self.row_of[uid], self.sem.of(uid) or {}
            out = {}
            for skel in self.skeletons(uid):
                try:
                    out[id(skel)] = iu.seq_mem(row, word_of(skel), rec, skel.get("access_bytes"))
                except ValueError:
                    out[id(skel)] = None
            self._mem_cache[uid] = out
        return self._mem_cache[uid]

    def lit_ok(self, mem, k, L):
        """PC 相对加载 / 预取的落点：不变量 7 之外再收紧到代码页里确定不变的段落，并要求按访问宽度对齐。"""
        target, span = CODE_BASE_OFFSET + 4 * k + mem["pc_imm"], mem["span"]
        if target % span:
            return False
        return (0 <= target and target + span <= CODE_BASE_OFFSET + 4 * L + 4) or (target in LIT_POOL and target + span <= 4096)

    def skeleton_candidates(self, uid, rng, k, L, fixed=None):
        """这一步可用的骨架，按 70% boundary / 30% random 的偏好排序（没有 random 就取 boundary）；literal 的落点先按步序筛一遍。"""
        if fixed is not None:
            return [fixed]
        p = self.bpools[uid]
        pref = "boundary" if (p["boundary"] and (rng.random() < 0.7 or not p["random"])) else "random"
        out = []
        for slot in (pref, "random" if pref == "boundary" else "boundary"):
            lst = list(p[slot])
            rng.shuffle(lst)
            for s in lst:
                mem = self.skel_mem(uid)[id(s)]
                if mem is not None and mem["form"] == "literal" and not self.lit_ok(mem, k, L):
                    continue
                out.append(s)
        return out

    # ---------------- 单步：选骨架、分寄存器、编码、校验

    def assign(self, ctx, info, skel, rng, forced, force_base=None):
        """给一条骨架分寄存器。成功返回 (reg_map, 基址序号, 新分配的 wb_reg, 访存信息, 偏移, 要求对齐, 对齐字节)，失败返回 (None, 原因)：
        原因是 skeleton 表示换一组随机数也没用（基址的同余规则满足不了、回写名额用完），rng 表示重试可能成功。"""
        ops, addr = info.ops, info.addr
        mem = self.skel_mem(info.row["uid"])[id(skel)]
        used = {"x": set(), "v": set()}
        reg_map = OrderedDict()
        base_op, idx_op = info.base_op, info.idx_op
        base_idx, wb_new, off, strict, align = None, None, None, False, None
        if base_op is not None:
            if mem is None:
                return None, "skeleton"
            if mem["writeback"]:
                wb_new = ctx.new_wb(used)
                if wb_new is None:
                    return None, "skeleton"
                reg_map[base_op["bitfield"]["name"]] = wb_new
                used["x"].add(wb_new)
                off = 0
            else:
                strict = mem["strict"] or mem["envelope"]
                align = mem["align"] if strict else None
                off = mem["imm"] + ((ctx.idx_value << mem["shift"]) if mem["form"] == "regoff" else 0)
                for b in ([force_base] if force_base is not None else rng.sample((0, 1), 2)):
                    if ctx.base_ok(b, off, align):
                        base_idx = b
                        break
                if base_idx is None:
                    return None, "skeleton"
                reg_map[base_op["bitfield"]["name"]] = ctx.base_regs[base_idx]
                used["x"].add(ctx.base_regs[base_idx])
        if idx_op is not None:
            reg_map[idx_op["bitfield"]["name"]] = ctx.idx_reg
            used["x"].add(ctx.idx_reg)
        forced = dict(forced or {})
        for op in ops:
            if op is base_op or op is idx_op:
                continue
            owner = op["bitfield"]
            kind = "x" if op["kind"] == "reg_gpr" else "v"
            acc = owner["access"]
            limit = (1 << info.width[owner["name"]]) if kind == "v" else 31
            span = info.span[owner["name"]]
            if "W" in acc and forced.get("w", (None, None))[0] == kind:
                n = forced.pop("w")[1]
            elif "R" in acc and "W" not in acc and forced.get("r", (None, None))[0] == kind:
                n = forced.pop("r")[1]
            elif "W" in acc:
                n = ctx.pick_write(info, owner, kind, used, span, limit)
            else:
                n = ctx.pick_read(info, owner, kind, used, limit)
            if n is None or not ctx.fits(info, owner, kind, n, span, used, "W" in acc, limit):
                return None, "rng"
            reg_map[owner["name"]] = n
            if n != 31:
                used[kind] |= set(ctx.expand(info, owner, n))
        return (reg_map, base_idx, wb_new, mem, off, strict, align), None

    def materialize(self, ctx, uid, rng, anchor, forced=None, fixed=None, force_base=None):
        """把一条模板的一副骨架落实成一步：选骨架 → 分寄存器 → 编码 → check_insn → 解码段条件 → 记进 ctx。失败返回 None。"""
        row, rec, info = self.row_of[uid], self.sem.of(uid) or {}, self.info[uid]
        for skel in self.skeleton_candidates(uid, rng, ctx.k, ctx.plan_len, fixed):
            for _ in range(8):
                res, why = self.assign(ctx, info, skel, rng, forced, force_base)
                if res is None:
                    if why == "skeleton":
                        break
                    self.counters["assign_retry"] += 1
                    continue
                reg_map, base_idx, wb_new, mem, off, strict, align = res
                word = iu.encode_with_regs(row, word_of(skel), reg_map)
                if iu.check_insn(row, word, rec, "main"):
                    self.counters["check_insn_retry"] += 1
                    continue
                g = self.gates[uid]
                if g.stmts and row["group_path"][0] != "reserved" and any(g.undefined(word, self.feats[m]) for m in self.members):
                    self.counters["decode_undef_on_member"] += 1       # 骨架一级已经过滤过，这里应该恒为 0
                    continue
                step = OrderedDict([("uid", uid), ("mnemonic", row["mnemonic"]), ("skel", skel), ("skeleton_word", word_of(skel)),
                                    ("skeleton_idx", skel["idx"]), ("slot_type", skel["slot_type"]), ("access_bytes", skel.get("access_bytes")),
                                    ("reg_map", reg_map), ("insn_word", word), ("anchor", bool(anchor)), ("labels", sorted(info.labels)),
                                    ("ops", iu.seq_ops(row, word)), ("mem", mem), ("base", base_idx), ("off", off)])
                ctx.commit(step, base_idx, wb_new, off, strict, align)
                return step
        return None

    def fail(self, where):
        """规划没走通（换一组随机数重来之前记一笔原因）。"""
        self.counters["plan_fail:" + where] += 1
        return None

    def next_anchor(self, accept, exclude=()):
        cands = [uid for uid in self.excl if accept(uid) and uid not in exclude]
        return min(cands, key=lambda u: (self.anchor_uses[u], self.anchor_pos[u])) if cands else None

    def place_anchor(self, ctx, rng, accept, forced=None, force_base=None):
        """放一个锚点：在能放进这个槽位的独占模板里按洗牌轮询取，放不下就换下一个（放不下的计数）。"""
        tried = set()
        for _ in range(len(self.excl)):
            uid = self.next_anchor(accept, tried)
            if uid is None:
                return None
            tried.add(uid)
            step = self.materialize(ctx, uid, rng, anchor=True, forced=forced, force_base=force_base)
            if step is not None:
                self.anchor_uses[uid] += 1
                return step
            self.anchor_fail[uid] += 1
        return None

    def place_common(self, ctx, rng, accept, forced_fn=None, tries=16, force_base=None):
        """从 common_pool 里放一步普通指令：按标签挑候选，逐个试到能落实为止。"""
        uids = [uid for uid in self.common if accept(uid)]
        if not uids:
            return None
        for uid in rng.sample(uids, min(tries, len(uids))):
            step = self.materialize(ctx, uid, rng, anchor=False, forced=forced_fn(uid) if forced_fn else None, force_base=force_base)
            if step is not None:
                return step
        return None

    # ---------------- 规划、材料化、绑定

    def gen_chain(self, mode, seq_id):
        """生成一条链并绑定 8 组环境。返回 (chain, 8 个 seq_ir, 8 个回退次数)；重新规划 MAX_ATTEMPTS 次仍不行返回 None。"""
        for attempt in range(MAX_ATTEMPTS):
            rng = random.Random(sha256_u64(self.w.args.seed, "chain", self.bid, mode, seq_id, attempt))
            res = getattr(self, "plan_" + mode)(seq_id, rng)
            if res is None:
                self.retries += 1
                self.counters["plan_failed"] += 1
                continue
            chain, ctx = res
            irs, fbs = [], []
            for env_idx in range(ENVS):
                ir, fb = self.bind(chain, env_idx)
                irs.append(ir)
                fbs.append(fb)
                if ir["problems"]:
                    break
            if len(irs) == ENVS and not any(ir["problems"] for ir in irs):
                self.env_fallbacks += sum(fbs)
                chain["attempt"] = attempt
                return chain, irs, fbs
            self.retries += 1
            self.counters["bind_failed"] += 1
        self.failed += 1
        return None

    def new_ctx(self, rng, L):
        roles = make_roles(rng)
        idx_value = rng.choice(INDEX_VALUES_UNALIGNED if rng.random() < 0.25 else INDEX_VALUES)
        ctx = Ctx(roles, idx_value, rng)
        ctx.plan_len = L
        return ctx

    def finish(self, ctx, mode, seq_id, extra=None):
        steps = ctx.steps
        # 每个基址上要求对齐的访存里最大的对齐字节数：Env 4 的锚点要按它退到 boundary − align，同基址上所有严格访存才都对齐
        base_align = {0: 16, 1: 16}
        for st in steps:
            if st["mem"] is not None and st["base"] is not None and (st["mem"]["strict"] or st["mem"]["envelope"]):
                base_align[st["base"]] = max(base_align[st["base"]], st["mem"]["align"])
        chain = OrderedDict([("mode", mode), ("seq_id", seq_id), ("L", len(steps)), ("steps", steps), ("base_align", base_align),
                             ("roles", OrderedDict((k, list(v) if isinstance(v, list) else v) for k, v in ctx.roles.items())),
                             ("idx_value", ctx.idx_value), ("anchor_indices", [k for k, s in enumerate(steps) if s["anchor"]]),
                             ("base_info", OrderedDict((str(b), v) for b, v in ctx.base_info.items())), ("dep_stats", dep_stats(steps)),
                             ("contains_kp920_watch", any(s["uid"] in KP920_WATCH_UIDS for s in steps)),
                             ("has_nzcv_reader_after_kp920", has_nzcv_reader_after_kp920(steps)),
                             ("uids", list(OrderedDict.fromkeys(s["uid"] for s in steps)))])
        chain.update(extra or {})
        return chain

    def plan_general_dep(self, seq_id, rng):
        L = rng.randint(6, 16)
        ctx = self.new_ctx(rng, L)
        pos = sorted(rng.sample(range(L), 2))
        slow_done = False
        for k in range(L):
            if k in pos:
                step = self.place_anchor(ctx, rng, lambda uid: True)
                if step is None:
                    return self.fail("plan_general_dep")
                slow_done = slow_done or "slow_ops" in step["labels"]
            elif k < L // 2 and not slow_done and self.by_label.get("slow_ops"):
                step = self.place_common(ctx, rng, lambda uid: "slow_ops" in self.info[uid].labels, tries=8) \
                    or self.place_common(ctx, rng, lambda uid: True)
                slow_done = True
            else:
                step = self.place_common(ctx, rng, lambda uid: True)
            if step is None:
                return self.fail("plan_general_dep")
            step["role"] = "anchor" if k in pos else "step"
        if sum(1 for s in ctx.steps if s["anchor"]) < 2:
            return self.fail("plan_general_dep")
        return self.finish(ctx, "general_dep", seq_id), ctx

    def pick_pair(self, cls, same_base, rng):
        """按重叠类别挑 (写, 读, delta)。delta 是读相对写的偏移：exact 是 0（宽度相同；池里没有同宽的读就放宽到任意宽度），
        sub 是读落在写的范围里（0 … w_s − w），partial 是互不包含的相交（overlap_deltas）。
        同基址直连要求 imm_l − imm_s == delta：把所有能配上的 (写, 读, delta) 联合枚举出来随机挑，一类里一个都配不上才退回双基址（计数）；
        双基址时写、读各挑各的，delta 再单独挑。返回 (写, 读, delta, 是否同基址)；挑不出读时写为 None。"""
        widths = sorted({w for (w, _) in self.loads_by})

        def allowed(w_s):
            if cls == "exact":
                return OrderedDict((w, [0]) for w in ([w for w in widths if w == w_s] or widths))
            if cls == "sub":
                return OrderedDict((w, list(range(0, max(0, w_s - w) + 1))) for w in ([w for w in widths if w < w_s] or widths))
            return OrderedDict((w, overlap_deltas(w_s, w)) for w in widths if overlap_deltas(w_s, w))
        pool = self.wide_stores if cls == "partial" else self.stores_stlf     # 1 字节的写跟谁都只能是“包含”，做不成部分重叠
        if same_base:
            cands = [(st, ld, d) for st in pool for w, ds in allowed(st[2]).items() for d in ds for ld in self.loads_by.get((w, st[3] + d), ())]
            if cands:
                st, ld, d = rng.choice(cands)
                return st, ld, d, True
            self.counters["stlf_same_base_fallback"] += 1
        store = rng.choice(pool)
        for _ in range(32):
            table = allowed(store[2])
            w = rng.choice(list(table))
            items = [it for it in self.loads if it[2] == w]
            if table[w] and items:
                return store, rng.choice(items), rng.choice(table[w]), False
        return None, None, 0, False

    def plan_stlf_chain(self, seq_id, rng):
        if not self.stores or not self.loads:
            return self.fail("stlf:nopool")
        L = rng.randint(4, 8)
        ctx = self.new_ctx(rng, L)
        # 3B1 的分批生成显式携带桶内累计 STLF 序号；M2-a 的整桶生成仍按 seq_id 推算。
        k = self.stlf_ordinal if self.stlf_ordinal is not None else seq_id - self.quota[0]
        cls = self.stlf_classes[k % 10]
        wanted_same = self.stlf_same[k % 10]
        store, load, delta, same = self.pick_pair(cls, wanted_same, rng)
        if store is None:
            return self.fail("stlf:noload")
        w_s, imm_s = store[2], store[3]
        w_l, imm_l = load[2], load[3]
        has_val = rng.random() < 0.5
        rest = L - 2 - int(has_val)
        if not self.cons_anchor and rest < 2:                 # 锚点只能放在中间步（独占模板都不读通用寄存器）：L = 4 时让出写 reg_val 的那一步
            has_val, rest = False, L - 2
        n_cons = min(max(1, rng.randint(1, 3)), rest)
        n_mid = rest - n_cons
        if n_mid > 2:
            n_cons, n_mid = n_cons + (n_mid - 2), 2
        if not self.cons_anchor and n_mid < 1:
            n_cons, n_mid = rest - 1, 1
        hot = list(ctx.hot_x)
        reg_val = rng.choice(hot) if has_val else None
        free_cold = [n for n in range(30) if n not in ctx.locked_writes() and n not in hot]
        reg_ld = rng.choice([h for h in hot if h != reg_val] + free_cold[:6])
        if has_val:
            if self.place_common(ctx, rng, lambda uid: "int_alu" in self.info[uid].labels, forced_fn=lambda uid: {"w": ("x", reg_val)}) is None:
                return self.fail("stlf:val")
            ctx.steps[-1]["role"] = "val"
        st_step = self.materialize(ctx, store[0], rng, anchor=False, fixed=store[1], force_base=0,
                                   forced={"r": ("x", reg_val)} if has_val else None)
        if st_step is None:
            return self.fail("stlf:store")
        st_step["role"] = "store"
        anchor_done = False
        nonmem = lambda uid: not self.info[uid].mem
        for _ in range(n_mid):
            step = None
            if not anchor_done:
                step = self.place_anchor(ctx, rng, nonmem) or self.place_anchor(ctx, rng, lambda uid: True, force_base=0)
                anchor_done = step is not None
                if step is not None and step["mem"] is not None:
                    self.counters["stlf_anchor_is_memory"] += 1
            if step is None:
                step = self.place_common(ctx, rng, nonmem)
            if step is None:
                return self.fail("stlf:middle")
            step["role"] = "middle"
        ld_step = self.materialize(ctx, load[0], rng, anchor=False, fixed=load[1], force_base=(0 if same else 1), forced={"w": ("x", reg_ld)})
        if ld_step is None:
            return self.fail("stlf:load")
        ld_step["role"] = "load"
        load_base = ld_step["base"]
        for _ in range(n_cons):
            step = None
            if not anchor_done:
                step = self.place_anchor(ctx, rng, lambda uid: (not self.info[uid].mem) and self.info[uid].r_x, forced={"r": ("x", reg_ld)})
                anchor_done = step is not None
            if step is None:
                step = self.place_common(ctx, rng, lambda uid: (not self.info[uid].mem) and self.info[uid].r_x, forced_fn=lambda uid: {"r": ("x", reg_ld)})
            if step is None:
                return self.fail("stlf:consume")
            step["role"] = "consume"
        if not anchor_done:
            return self.fail("stlf:noanchor")
        info = OrderedDict([("overlap", cls), ("delta", delta), ("w_s", w_s), ("w_l", w_l), ("imm_s", imm_s), ("imm_l", imm_l),
                            ("base_mode", "same" if same else "dual"), ("same_base_wanted", wanted_same), ("load_base", load_base),
                            ("reg_val", reg_val), ("reg_ld", reg_ld)])
        return self.finish(ctx, "stlf_chain", seq_id, OrderedDict([("stlf", info)])), ctx

    def flag_read_forced(self, ctx, uid):
        """flag_use 的第一个读操作数 70% 接到本单元里前一条 flag_set 刚写的寄存器上（近距 RAW）。"""
        info = self.info[uid]
        if ctx.rng.random() >= 0.7 or not ctx.steps:
            return None
        writer = None
        for st in reversed(ctx.steps):
            if "flag_set" in st["labels"]:
                writer = st
                break
            if "flag_use" in st["labels"]:
                break
        if writer is None:
            return None
        for kind, key, cap in (("x", "writes_x", info.r_x), ("v", "writes_v", info.r_v)):
            regs = sorted(writer["ops"][key])
            if regs and cap:
                return {"r": (kind, ctx.rng.choice(regs))}
        return None

    def plan_flag_chain(self, seq_id, rng):
        sets, uses = self.by_label.get("flag_set"), self.by_label.get("flag_use")
        if not sets or not uses:
            return self.fail("flag:nounits")
        # 独占模板里没有能当 flag_set / flag_use 的（如只有加密指令的桶），锚点只能放在填充步里：第一个单元至少留 1 个填充步，L 就从 5 起取
        L = rng.randint(4 if self.flag_anchor else 5, 10)
        units, total = [], 0
        while total + 2 <= L:                                   # 一个单元：flag_set → 0–2 条不改标志位的指令（或 20% 的概率第 2 条 flag_set）→ flag_use
            room = L - total
            first = not units and not self.flag_anchor
            if room >= 5 and self.flag_anchor and rng.random() < 0.20:   # 第 2 条 flag_set 的单元占 3 步，要给下一个单元留出 2 步
                kind, n = "set2", 1
            else:
                kind, n = "fill", rng.randint(1 if first else 0, max(1 if first else 0, min(2, room - 4)))
            units.append([kind, n])
            total += 2 + n
        if total < L:                                           # 还差的步数补成最后几个单元里的填充指令
            left = L - total
            for u in reversed(units):
                add = min(left, max(0, 2 - u[1]))
                u[1], left = u[1] + add, left - add
                if not left:
                    break
            units[-1][1] += left
        if len(units) < 2:
            return self.fail("flag:step")
        slots = []
        for kind, n in units:
            slots.append("set")
            slots += ["set2" if kind == "set2" else "fill"] * n
            slots.append("use")
        ctx = self.new_ctx(rng, L)
        accept = {"set": lambda uid: "flag_set" in self.info[uid].labels,
                  "use": lambda uid: "flag_use" in self.info[uid].labels and "flag_set" not in self.info[uid].labels,
                  "fill": lambda uid: "flag_set" not in self.info[uid].labels}
        accept["set2"] = accept["set"]
        anchor_done = False
        for role in slots:
            step = None
            if not anchor_done:
                step = self.place_anchor(ctx, rng, accept[role])
                anchor_done = step is not None
            if step is None:
                if role == "use":
                    step = self.place_common(ctx, rng, accept["use"], forced_fn=lambda uid: self.flag_read_forced(ctx, uid))
                elif role in ("set", "set2"):
                    step = self.place_common(ctx, rng, accept["set"])
                else:
                    step = self.place_common(ctx, rng, accept["fill"])
            if step is None:
                return self.fail("flag:step")
            step["role"] = role
        if not anchor_done:
            return self.fail("flag:noanchor")
        edges, writer = 0, None
        for st in ctx.steps:
            if "flag_use" in st["labels"] and writer is not None:
                edges += 1
            if "flag_set" in st["labels"]:
                writer = st
        if edges < 2:
            return self.fail("flag:edges")
        return self.finish(ctx, "flag_chain", seq_id, OrderedDict([("flag_edges", edges)])), ctx

    def plan_cross_domain_chain(self, seq_id, rng):
        L = rng.randint(4, 10)
        ctx = self.new_ctx(rng, L)
        n1 = min(3, L - 4)
        first = ["gp_prod", "g2v"] + ["fp"] * n1 + ["v2g"] + (["gp_cons"] if L >= 5 else [])
        slots = (first + ["g2v", "fp", "v2g", "gp_cons"] * 3)[:L]
        xs = [n for n in ctx.hot_x] + [n for n in range(30) if n not in ctx.locked_writes() and n not in ctx.hot_x]
        vs = list(ctx.hot_v) + [n for n in range(32) if n not in ctx.hot_v]
        rng.shuffle(xs[len(ctx.hot_x):])
        rng.shuffle(vs[len(ctx.hot_v):])
        xr, vr = xs[:4], vs[:4]
        link1 = {"gp_prod": (None, ("x", xr[0])), "g2v": (("x", xr[0]), ("v", vr[0])), "fp": (("v", vr[0]), ("v", vr[1])),
                 "v2g": (("v", vr[1]), ("x", xr[1])), "gp_cons": (("x", xr[1]), None)}
        link2 = {"g2v": (("x", xr[1]), ("v", vr[2])), "fp": (("v", vr[2]), ("v", vr[3])), "v2g": (("v", vr[3]), ("x", xr[2])),
                 "gp_cons": (("x", xr[2]), None)}
        accept = {"gp_prod": lambda uid: self.info[uid].w_x,
                  "g2v": lambda uid: self.info[uid].r_x and self.info[uid].w_v and not self.info[uid].mem,
                  "fp": lambda uid: (self.info[uid].r_v and self.info[uid].w_v) or (self.info[uid].mem and (self.info[uid].r_v or self.info[uid].w_v)),
                  "v2g": lambda uid: self.info[uid].r_v and self.info[uid].w_x,
                  "gp_cons": lambda uid: self.info[uid].r_x}
        anchor_done = False
        for i, role in enumerate(slots):
            rd, wr = (link1 if i < len(first) else link2)[role]
            forced = OrderedDict([kv for kv in (("r", rd), ("w", wr)) if kv[1] is not None])
            step = None
            if not anchor_done:
                step = self.place_anchor(ctx, rng, accept[role], forced=forced or None)
                anchor_done = step is not None
            if step is None:
                step = self.place_common(ctx, rng, accept[role], forced_fn=(lambda uid, f=forced: dict(f)) if forced else None)
            if step is None:
                return self.fail("plan_cross_domain_chain")
            step["role"] = role
        if not anchor_done:
            return self.fail("plan_cross_domain_chain")
        cross = sum(1 for st in ctx.steps if st["role"] in ("g2v", "v2g"))
        return self.finish(ctx, "cross_domain_chain", seq_id, OrderedDict([("cross_edges", cross)])), ctx

    # ---------------- 8 组环境的绑定

    def env_data(self, chain, env_idx):
        """第 env_idx 组环境的数据：各寄存器初值、标志位、种子、访存锚点、FPCR。Env 2、3 沿用 Env 1 的数据，只换 FPCR。"""
        seq_id = chain["seq_id"]
        seed = sha256_u64(self.w.args.seed, self.bid, seq_id, env_idx)
        if env_idx in (2, 3):
            d = self.env_data(chain, 1)
        else:
            rng = random.Random(seed)
            x = [rng.getrandbits(64) for _ in range(31)]
            v = [[rng.getrandbits(64), rng.getrandbits(64)] for _ in range(32)]
            nzcv, mem_seed = rng.getrandbits(4) << 28, rng.getrandbits(64)
            if env_idx == 0:                                     # 整数极值：通用寄存器全填 INT_EDGE，向量寄存器随机
                off = rng.randrange(len(ep.INT_EDGE))
                x = [ep.INT_EDGE[(i + off) % len(ep.INT_EDGE)] for i in range(31)]
            elif env_idx == 1:                                   # 浮点四通道极值：hot_v 偶数槽 FP64 / FP32，奇数槽 FP16 / SIMD 整数
                for slot, h in enumerate(chain["roles"]["hot_v"]):
                    v[h] = ep.reg_pattern(("f64", "f16", "f32", "simd_int")[slot], rng.randrange(64))
            elif env_idx == 4:                                   # 缓存行 / 页边界 + NZCV 扫频：GP 填整数极值，V 混填浮点极值
                off = rng.randrange(len(ep.INT_EDGE))
                x = [ep.INT_EDGE[(i + off) % len(ep.INT_EDGE)] for i in range(31)]
                lanes = list(ep.FP_LANES)
                v = [ep.reg_pattern(lanes[(i + off) % 4], i + off) for i in range(32)]
                nzcv = (seq_id % 16) << 28
            if env_idx <= 3:
                anchor = 0x8000
            elif env_idx == 4:
                anchor = BOUNDARIES[seq_id % 5]
            else:
                anchor = align_down(rng.randrange(0x2000, 0xE000 + 1), 16)
            d = OrderedDict([("x", x), ("v", v), ("nzcv", nzcv), ("mem_seed", mem_seed), ("anchor", anchor)])
        if env_idx == 2:
            fpcr = (FPCR_RP, FPCR_RM, FPCR_RZ)[seq_id % 3]
        elif env_idx == 3:
            fpcr = 0x03000000 if not self.fp16_all else (0x03080000 if seq_id % 2 == 0 else 0x02080000)
        else:
            fpcr = FPCR_DEFAULT
        out = OrderedDict(d)
        out["fpcr"], out["seed"] = fpcr, seed
        return out

    def anchor_candidates(self, chain, env_idx, data):
        """绑定时各基址 / wb_reg 取值的候选（确定性的顺序）：第一个是任务书定的锚点，之后是把锚点挪到附近合法点的回退。"""
        E, seq_id = data["anchor"], chain["seq_id"]
        base_info, stlf = chain["base_info"], chain.get("stlf")
        boundary = BOUNDARIES[seq_id % 5]

        def wb_values(shift):
            vals = {}
            for st in chain["steps"]:
                mem = st["mem"]
                if mem is None or not mem["writeback"]:
                    continue
                strict = mem["strict"] or mem["envelope"]
                tw = (boundary - mem["align"] if strict else boundary) if env_idx == 4 else align_down(E, mem["align"] if strict else 1)
                tw += shift
                wb_reg = st["reg_map"][self.info[st["uid"]].base_op["bitfield"]["name"]]
                vals[wb_reg] = tw - (mem["imm"] if mem["form"] == "pre" else 0)       # 前索引：base + imm 落在锚点；后索引：base 本身是锚点
            return vals

        out = []
        if stlf:
            r0 = seq_id % 4
            if env_idx == 4:                                      # ea_store 锚到 boundary − (seq_id % 4)，跨 64 字节行或页边界；回退时向边界附近找合法点
                starts = [E - r0, E, E - 8, E - 16, E - 24, E - 32] + [E + d for d in (-2, -1, 1, 2, 3, -3, -4, 4, -5, -6, 5, 6)]
            else:
                starts = [E, align_down(E, 16), 0x8000, 0x4000, 0xC000] + [E + d for d in (-0x100, 0x100, -0x1000, 0x1000, -0x2000, 0x2000, -0x4000, 0x4000)]
            for ea_store in starts:
                bases = {}
                for b, bi in base_info.items():
                    b = int(b)
                    if b == 0:
                        bases[b] = ea_store - bi["off"]
                    elif stlf["base_mode"] == "dual" and b == stlf["load_base"]:
                        bases[b] = (ea_store + stlf["delta"]) - bi["off"]
                    else:
                        bases[b] = E - bi["off"]
                out.append(OrderedDict([("bases", bases), ("wb", wb_values(0)), ("ea_store", ea_store)]))
            return out
        base_align = chain.get("base_align", {})
        for shift in (0, -0x1000, 0x1000, -0x2000, 0x2000, -0x4000, 0x4000, -0x6000, 0x6000):
            bases = {}
            for b, bi in base_info.items():
                align = base_align.get(int(b), 16) if bi["strict"] else 1
                target = (boundary - align if bi["strict"] else boundary) if env_idx == 4 else align_down(E, align)
                bases[int(b)] = target + shift - bi["off"]
            out.append(OrderedDict([("bases", bases), ("wb", wb_values(shift)), ("ea_store", None)]))
        return out

    def bind(self, chain, env_idx):
        """把链与第 env_idx 组环境绑定：寄存器初值、FPCR、标志位、种子、访存锚点 → build_seq_ir → check_seq。返回 (seq_ir, 回退次数)。"""
        roles, steps, seq_id = chain["roles"], chain["steps"], chain["seq_id"]
        data = self.env_data(chain, env_idx)
        specs = [OrderedDict([("uid", st["uid"]), ("skeleton_word", st["skeleton_word"]), ("reg_map", st["reg_map"]), ("slot_type", st["slot_type"]),
                              ("access_bytes", st["access_bytes"]), ("anchor", st["anchor"])]) for st in steps]
        extra = OrderedDict([("seq_id", seq_id), ("mode", chain["mode"]), ("bucket_id", self.bid), ("env_idx", env_idx), ("seed", data["seed"]),
                             ("campaign_id", CAMPAIGN)])
        ir, fallback = None, 0
        for cand in self.anchor_candidates(chain, env_idx, data):
            x = list(data["x"])
            for b, value in cand["bases"].items():
                x[roles["base_regs"][b]] = (SANDBOX + value) & MASK64
            for n, value in cand["wb"].items():
                x[n] = (SANDBOX + value) & MASK64
            x[roles["idx_reg"]] = chain["idx_value"] & MASK64
            env = iu.make_env_profile("chain_" + ENV_NAMES[env_idx], x, data["v"], SANDBOX + SP_OFF, data["nzcv"], data["mem_seed"], data["fpcr"], 0)
            ir = iu.build_seq_ir(specs, roles, env, seq_id * ENVS + env_idx, self.w.templates_by_uid, self.w.semantics_by_uid, extra,
                                 code_base_offset=CODE_BASE_OFFSET)
            if not ir["problems"]:
                break
            fallback += 1
            self.counters["fallback:" + ir["problems"][0].split("：")[0]] += 1
        return ir, fallback

    # ---------------- 元数据

    def case_meta(self, chain, ir, env_idx):
        """cases_meta.jsonl 的一行：任务书 4.2 的字段，加上与单指令元数据兼容的键（gen/diff_results.py、gen/replay_diffs.py、gen/show_case.py 照常能用）。"""
        steps, roles = chain["steps"], chain["roles"]
        regs, step_rows = OrderedDict(), []
        for k, st in enumerate(steps):
            ops, info = st["ops"], self.info[st["uid"]]
            base_op, idx_op = info.base_op, info.idx_op
            xs, vs = set(ops["reads_x"]) | set(ops["writes_x"]), set(ops["reads_v"]) | set(ops["writes_v"])
            if base_op is not None and st["reg_map"][base_op["bitfield"]["name"]] != 31:
                xs.add(st["reg_map"][base_op["bitfield"]["name"]])
            if idx_op is not None:
                xs.add(st["reg_map"][idx_op["bitfield"]["name"]])
            for n in sorted(xs):
                regs["x%d" % n] = "0x%016X" % ir["init_x"][n]
            for n in sorted(vs):
                regs["v%d" % n] = "%016X%016X" % (ir["init_v"][n][1], ir["init_v"][n][0])
            mem = ir["steps"][k]["mem"]
            mrow = None
            if mem is not None:
                mrow = OrderedDict([("form", mem["form"]), ("span", mem["span"]), ("align", mem["align"]), ("strict", mem["strict"]), ("envelope", mem["envelope"])])
                if mem["form"] == "literal":
                    mrow["pc_target"] = CODE_BASE_OFFSET + 4 * k + mem["pc_imm"]
                else:
                    b = st["reg_map"][base_op["bitfield"]["name"]]
                    i = st["reg_map"][idx_op["bitfield"]["name"]] if idx_op is not None else None
                    ea, wb = iu.mem_address(mem, ir["init_x"][b], ir["init_x"][i] if i is not None else None)
                    mrow.update([("ea", "0x%016X" % ea), ("ea_off", ea - SANDBOX), ("writeback", "0x%016X" % wb if wb is not None else None),
                                 ("base_reg", "x%d" % b), ("index_reg", "x%d" % i if i is not None else None)])
            step_rows.append(OrderedDict([("index", k), ("uid", st["uid"]), ("mnemonic", st["mnemonic"]), ("encoding", "0x%08X" % st["insn_word"]),
                                          ("asm", st.get("asm", "")), ("slot_type", st["slot_type"]), ("skeleton_idx", st["skeleton_idx"]),
                                          ("skeleton_word", "0x%08X" % st["skeleton_word"]), ("access_bytes", st["access_bytes"]),
                                          ("reg_map", OrderedDict(st["reg_map"])), ("anchor", st["anchor"]), ("labels", st["labels"]), ("role", st.get("role")),
                                          ("mem", mrow), ("reads", sorted(["x%d" % n for n in ops["reads_x"]] + ["v%d" % n for n in ops["reads_v"]])),
                                          ("writes", sorted(["x%d" % n for n in ops["writes_x"]] + ["v%d" % n for n in ops["writes_v"]]))]))
        sem_of = lambda st: self.sem.of(st["uid"]) or {}
        m = OrderedDict()
        m.update([("campaign_id", CAMPAIGN), ("bucket_id", self.bid), ("case_id", ir["case_id"]), ("seq_id", chain["seq_id"]), ("mode", chain["mode"]),
                  ("env_idx", env_idx), ("env_profile", ENV_NAMES[env_idx]), ("fpcr", "0x%08X" % ir["fpcr"]),
                  ("seed", sha256_u64(self.w.args.seed, self.bid, chain["seq_id"], env_idx)), ("insn_count", chain["L"]),
                  ("uids", [st["uid"] for st in steps]), ("words", ["0x%08X" % st["insn_word"] for st in steps]),
                  ("slot_types", [st["slot_type"] for st in steps]), ("anchor_indices", chain["anchor_indices"]),
                  ("reg_roles", OrderedDict((k, list(v) if isinstance(v, list) else v) for k, v in roles.items())), ("dep_stats", chain["dep_stats"]),
                  ("stlf_info", chain.get("stlf")), ("contains_kp920_watch", chain["contains_kp920_watch"]),
                  ("flag_edges", chain.get("flag_edges")), ("cross_edges", chain.get("cross_edges")),
                  # 与单指令元数据兼容的键
                  ("kind", "chain"), ("mnemonic", steps[0]["mnemonic"]), ("top_group", "chain"), ("encoding", "0x%08X" % steps[0]["insn_word"]),
                  ("asm", " ; ".join(st.get("asm", "") for st in steps)), ("uid", " ; ".join(chain["uids"])), ("sample", None), ("shape_match", None),
                  ("required_features", sorted(set(f for st in steps for f in (self.row_of[st["uid"]].get("required_features") or [])))),
                  ("skeleton_word", "0x%08X" % steps[0]["skeleton_word"]), ("skeleton_cursor", steps[0]["skeleton_idx"]), ("slot_type", steps[0]["slot_type"]),
                  ("env_g", 0), ("data_kind", None), ("subtype", None), ("class", None), ("recipe", None), ("fields", OrderedDict()), ("regs", regs),
                  ("mem_base", OrderedDict(("x%d" % n, "0x%016X" % ir["init_x"][n]) for n in roles["base_regs"])),
                  ("mem_index", OrderedDict([("x%d" % roles["idx_reg"], "0x%016X" % ir["init_x"][roles["idx_reg"]])])),
                  ("sem", OrderedDict([("is_load", any(sem_of(st).get("real_is_load") for st in steps)), ("is_store", any(sem_of(st).get("real_is_store") for st in steps)),
                                       ("is_atomic", any(sem_of(st).get("mem_class") == "atomic" for st in steps)),
                                       ("has_writeback", any(st["mem"] is not None and st["mem"]["writeback"] for st in steps)),
                                       ("touches_flags", any("flag_set" in st["labels"] for st in steps)),
                                       ("uses_fp_simd", any(self.row_of[st["uid"]]["semantics"]["uses_fp_simd"] for st in steps)), ("memory_access_bytes", None)])),
                  ("has_decode_undef", any(self.row_of[st["uid"]]["semantics"]["has_decode_undef"] for st in steps)),
                  ("has_constrained_unpredictable", any(self.row_of[st["uid"]]["semantics"]["has_constrained_unpredictable"] for st in steps)),
                  ("has_impdef", any(self.row_of[st["uid"]]["semantics"]["has_impdef"] for st in steps)),
                  ("mem_seed", "0x%016X" % ir["mem_seed"]), ("init_nzcv", "0x%08X" % ir["nzcv"]), ("init_sp", "0x%016X" % ir["init_sp"]),
                  ("idx_value", chain["idx_value"]), ("base_offsets", OrderedDict(("x%d" % n, ir["init_x"][n] - SANDBOX) for n in roles["base_regs"])),
                  ("wb_init", OrderedDict(("x%d" % n, ir["init_x"][n] - SANDBOX) for n in roles["wb_regs"])), ("steps", step_rows)])
        return m

    def first_ea(self, chain, ir):
        """第一条访存的有效地址（literal 记录代码页落点）；没有访存返回 None。"""
        for k, st in enumerate(chain["steps"]):
            mem = ir["steps"][k]["mem"]
            if mem is None:
                continue
            if mem["form"] == "literal":
                return "0x%016X" % (tc.CODE_PAGE_ADDR + CODE_BASE_OFFSET + 4 * k + mem["pc_imm"])
            info = self.info[st["uid"]]
            base_op = info.base_op
            if base_op is None:
                continue
            b = st["reg_map"][base_op["bitfield"]["name"]]
            idx_op = info.idx_op
            i = st["reg_map"][idx_op["bitfield"]["name"]] if idx_op is not None else None
            base = ir["init_sp"] if b == 31 else ir["init_x"][b]
            ea, _ = iu.mem_address(mem, base, ir["init_x"][i] if i is not None else None)
            return "0x%016X" % ea
        return None

    def seq_meta(self, chain, batch_id, round_id):
        """seqs_meta.jsonl 的一行：每条 seq_id 只写一次，**不写反汇编文本**。"""
        steps = chain["steps"]
        return OrderedDict([
            ("batch_id", batch_id), ("round_id", round_id), ("bucket_id", self.bid), ("seq_id", chain["seq_id"]),
            ("mode", chain["mode"]), ("insn_count", len(steps)),
            ("uids", [st["uid"] for st in steps]), ("words", ["0x%08X" % st["insn_word"] for st in steps]),
            ("slot_types", [st["slot_type"] for st in steps]), ("anchor_indices", list(chain["anchor_indices"])),
            ("reg_roles", OrderedDict((k, list(v) if isinstance(v, list) else v) for k, v in chain["roles"].items())),
            ("dep_stats", chain["dep_stats"]), ("stlf_info", chain.get("stlf")),
            ("contains_kp920_watch", bool(chain["contains_kp920_watch"])),
            ("has_nzcv_reader_after_kp920", bool(chain.get("has_nzcv_reader_after_kp920"))),
        ])

    def case_meta_thin(self, chain, ir, env_idx):
        """cases_meta.jsonl 的一行：字段严格按 3B1 任务书，每行要小于 180 字节。"""
        return OrderedDict([
            ("case_id", ir["case_id"]), ("seq_id", chain["seq_id"]), ("env_idx", env_idx),
            ("env_profile", ENV_NAMES[env_idx]), ("fpcr", "0x%08X" % ir["fpcr"]),
            ("seed", sha256_u64(self.w.args.seed, self.bid, chain["seq_id"], env_idx)),
            ("ea_anchor", self.first_ea(chain, ir)), ("tc_key", tc_key_from_ir(ir, self.bid)),
        ])


def mode_quotas(n, quota):
    """按比例把 n 条链分到四种模式（和为 n）。"""
    total, out, acc = sum(quota) or 1, [], 0
    for i, q in enumerate(quota):
        if i == len(quota) - 1:
            out.append(max(0, n - acc))
        else:
            c = int(round(n * q / total))
            out.append(c)
            acc += c
    return out


def derive_asm(st, info):
    """没有 llvm-mc 时的反汇编文本：骨架池里那条骨架的 llvm-mc 文本（寄存器位是安全号）按操作数顺序换成实际的寄存器号。
    别名写法随寄存器号变的（如 add x1, xzr, #1 实际打印成 mov）这里不处理。"""
    exp = [(op, j) for op in info.ops for j in range(op["members"])]
    text = st["skel"]["asm"]
    body, tail = text.split("//", 1) if "//" in text else (text, "")
    matches, i, out, last = list(iu.TOK_RE.finditer(body)), 0, [], 0
    for m in matches:
        if i >= len(exp):
            return None
        op, j = exp[i]
        base = st["reg_map"].get(op["bitfield"]["name"])
        if base is None:
            return None
        tok = m.group(0)
        if m.group(1) is not None:                               # 向量：v1.8b、v3.s[2]，或区间 v1.8b - v2.8b
            width = 1 << info.width[op["bitfield"]["name"]]
            n0 = (base + j) % width
            tok = tok.replace("v%s." % m.group(1), "v%d." % n0, 1)
            if m.group(5) is not None:
                i += 1
                if i >= len(exp):
                    return None
                op2, j2 = exp[i]
                n1 = (st["reg_map"].get(op2["bitfield"]["name"], base) + j2) % width
                tok = tok.replace("v%s." % m.group(5), "v%d." % n1, 1)
        elif m.group(6) is not None:                             # 标量：b0 / h1 / s2 / d3 / q4
            n = (base + j) % (1 << info.width[op["bitfield"]["name"]])
            tok = m.group(6) + str(n)
        else:                                                    # 通用：x3 / w4 / sp / xzr
            letter, g = m.group(8), m.group(9)
            if g is not None and g not in ("sp", "zr"):
                n = base + j
                tok = letter + ("zr" if n == 31 else str(n))
        i += 1
        out.append(body[last:m.start()])
        out.append(tok)
        last = m.end()
    if i != len(exp):
        return None
    out.append(body[last:])
    return "".join(out).strip() + (("  //" + tail) if tail else "")


def generate(args):
    """全程：读入 → 逐桶生成（热路径，没有 llvm-mc）→ 反汇编核对 → 写桶目录与统计。返回统计字典。"""
    t0 = time.time()
    w = World(args).setup()
    wanted = [b.strip() for b in args.buckets.split(",") if b.strip()] if args.buckets else list(QUOTAS)
    by_bid = OrderedDict((w.bid_of[s], s) for s in w.buckets)
    unknown = [b for b in wanted if b not in by_bid]
    if unknown:
        sys.exit("没有这些桶：%s（现有：%s）" % ("、".join(unknown), "、".join(by_bid)))
    order = [b for b in QUOTAS if b in wanted] + sorted(b for b in wanted if b not in QUOTAS)
    os.makedirs(args.emit, exist_ok=True)
    result = OrderedDict([("kind", "chain_gen_stats"), ("campaign_id", CAMPAIGN), ("created", now_text()), ("seed", args.seed),
                          ("code_base_offset", CODE_BASE_OFFSET),
                          ("pool", OrderedDict([("templates", len(w.pool)), ("excluded", OrderedDict((k, sorted(v)) for k, v in w.excluded.items())),
                                                ("valid_active", sum(1 for v in w.valid.values() if v))])),
                          ("buckets", OrderedDict()), ("anchor_uses", OrderedDict()), ("anchor_fail", OrderedDict())])
    gens, appearance = OrderedDict(), Counter()
    for bid in order:
        s = by_bid[bid]
        n = QUOTAS[bid][0] if bid in QUOTAS else args.chains_per_bucket
        if args.scale != 1:
            n = int(round(n * args.scale))
        if args.limit_chains:
            n = min(n, args.limit_chains)
        quota = mode_quotas(n, QUOTAS[bid][1]) if bid in QUOTAS else mode_quotas(n, (n // 2 or 1, n // 4, n // 8, n))
        gen = BucketGen(w, s)
        gen.rows, gen.quota = [], quota
        seq_id = 0
        for mode, count in zip(MODES, quota):
            for _ in range(count):
                res = gen.gen_chain(mode, seq_id)
                if res is None:
                    sys.exit("桶 %s 的第 %d 条链（%s）重新规划 %d 次仍生成不出来" % (bid, seq_id, mode, MAX_ATTEMPTS))
                chain, irs, _ = res
                gen.rows.append((chain, irs))
                for uid in chain["uids"]:
                    appearance[uid] += 1
                gen.chains.append(chain)
                gen.mode_counts[mode] += 1
                seq_id += 1
        gens[bid] = gen
        print("[%s] 桶 %s：%d 条链 × %d 环境（重新规划 %d 次，环境回退 %d 次）" % (
            time.strftime("%H:%M:%S"), bid, len(gen.rows), ENVS, gen.retries, gen.env_fallbacks), flush=True)
    result["generation_seconds"] = round(time.time() - t0, 3)
    # 反汇编核对（全部生成之后才调 llvm-mc）
    words = sorted({st["insn_word"] for gen in gens.values() for chain, _ in gen.rows for st in chain["steps"]})
    texts_by_word, undecodable, asm_mismatch = {}, 0, 0
    if not args.no_llvm:
        exe = shutil.which("llvm-mc")
        if exe:
            mc = load_path("build_skeleton_pool", os.path.join(GEN_DIR, "build_skeleton_pool.py")).Mc(exe)
            t1 = time.time()
            texts_by_word = dict(zip(words, mc.disassemble(words)))
            result["llvm_seconds"], result["llvm_calls"], result["llvm_version"] = round(time.time() - t1, 3), mc.batches, mc.version
        else:
            result["llvm_missing"] = "本机没有 llvm-mc：元数据里的 asm 用骨架的反汇编文本按寄存器号推算"
    total_chains = total_cases = 0
    for bid in order:
        gen, s = gens[bid], by_bid[bid]
        for chain, irs in gen.rows:
            for st in chain["steps"]:
                text = texts_by_word.get(st["insn_word"])
                if text is None:
                    text = derive_asm(st, w.info[st["uid"]]) if result.get("llvm_missing") or args.no_llvm else None
                    undecodable += text is None or "解码不出" in text
                    if text is None:
                        text = st["skel"]["asm"] + "  // 实际编码 llvm-mc 解码不出"
                else:
                    asm_mismatch += norm_asm(text) != norm_asm(st["skel"]["asm"])
                st["asm"] = text
        blobs, metas = [], []
        for chain, irs in gen.rows:
            for env_idx, ir in enumerate(irs):
                blobs.append(iu.pack_seq_ir(ir, tc.pack_testcase, code_base_offset=CODE_BASE_OFFSET))
                metas.append(gen.case_meta(chain, ir, env_idx))
        bdir = os.path.join(args.emit, bid)
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "cases.bin"), "wb") as f:
            f.write(b"".join(blobs))
        with open(os.path.join(bdir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
            for m in metas:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        desc = OrderedDict([
            ("kind", "pool"), ("id", bid), ("created", now_text()), ("hash_key", ",".join(s)),
            ("machines", [m for m in s if m != EMU] + [QEMU]),
            ("emulators", OrderedDict([(QEMU, OrderedDict([("profile", EMU), ("cpu_model", "max")]))])),
            ("features", sorted(set().union(*[w.feats[k] for k in s]))), ("seed", args.seed), ("generator", "gen/gen_chain.py"),
            ("campaign", CAMPAIGN), ("templates", args.templates), ("templates_sha256", w.manifest["pool"]["templates_sha256"]),
            ("pool_templates", len({u for m in metas for u in m["uids"]})), ("cases", len(blobs)),
            ("templates_uids", list(OrderedDict.fromkeys(u for m in metas for u in m["uids"]))), ("chains", len(gen.rows)),
            ("mode_quotas", OrderedDict(zip(MODES, gen.quota))), ("exclusive_pool", len(gen.excl)), ("common_pool", len(gen.common)),
            ("code_base_offset", CODE_BASE_OFFSET)])
        with open(os.path.join(bdir, "bucket.json"), "w", encoding="utf-8") as f:
            json.dump(desc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        # 统计
        chains = gen.chains
        density = OrderedDict((key, round(sum(c["dep_stats"][key] for c in chains) / max(1, len(chains)), 3)) for key in ("raw_near", "raw_far", "waw", "war"))
        extra = OrderedDict()
        by_mode = OrderedDict((mode, [c for c in chains if c["mode"] == mode]) for mode in MODES)
        extra["avg_insn_count_by_mode"] = OrderedDict((mode, round(sum(c["L"] for c in cs) / len(cs), 3)) for mode, cs in by_mode.items() if cs)
        extra["dep_density_by_mode"] = OrderedDict((mode, OrderedDict((key, round(sum(c["dep_stats"][key] for c in cs) / len(cs), 3))
                                                                      for key in ("raw_near", "raw_far", "waw", "war"))) for mode, cs in by_mode.items() if cs)
        if by_mode["stlf_chain"]:
            cs = by_mode["stlf_chain"]
            extra["stlf"] = OrderedDict([("overlap", OrderedDict(Counter(c["stlf"]["overlap"] for c in cs))),
                                         ("base_mode", OrderedDict(Counter(c["stlf"]["base_mode"] for c in cs))),
                                         ("same_base_wanted", sum(1 for c in cs if c["stlf"]["same_base_wanted"])),
                                         ("mean_abs_delta", round(sum(abs(c["stlf"]["delta"]) for c in cs) / len(cs), 3))])
        if by_mode["flag_chain"]:
            extra["flag_edges_per_chain"] = round(sum(c["flag_edges"] for c in by_mode["flag_chain"]) / len(by_mode["flag_chain"]), 3)
            extra["flag_edges_min"] = min(c["flag_edges"] for c in by_mode["flag_chain"])
        if by_mode["cross_domain_chain"]:
            extra["cross_edges_per_chain"] = round(sum(c["cross_edges"] for c in by_mode["cross_domain_chain"]) / len(by_mode["cross_domain_chain"]), 3)
        result["buckets"][bid] = OrderedDict([
            ("members", list(s)), ("exclusive_pool", len(gen.excl)), ("common_pool", len(gen.common)), ("chains", len(gen.rows)), ("cases", len(blobs)),
            ("modes", OrderedDict((mode, gen.mode_counts[mode]) for mode in MODES)), ("retries", gen.retries), ("env_fallbacks", gen.env_fallbacks),
            ("failed", gen.failed), ("avg_insn_count", round(sum(c["L"] for c in chains) / max(1, len(chains)), 3)), ("dep_density", density),
            ("extra", extra), ("idx_value_counts", OrderedDict((str(v), c) for v, c in sorted(Counter(c["idx_value"] for c in chains).items()))),
            ("chains_with_kp920_watch", sum(1 for c in chains if c["contains_kp920_watch"])),
            ("anchors_per_chain_min", min((len(c["anchor_indices"]) for c in chains), default=0)),
            ("anchor_templates_used", len([u for u in gen.excl if gen.anchor_uses[u]])), ("counters", OrderedDict(sorted(gen.counters.items())))])
        result["anchor_uses"][bid] = OrderedDict((uid, gen.anchor_uses[uid]) for uid in gen.excl)
        result["anchor_fail"][bid] = OrderedDict((uid, gen.anchor_fail[uid]) for uid in gen.excl if gen.anchor_fail[uid])
        total_chains += len(gen.rows)
        total_cases += len(blobs)
    valid_uids = sorted(uid for uid, v in w.valid.items() if v)
    covered = [uid for uid in valid_uids if appearance[uid] > 0]
    result["coverage"] = OrderedDict([("active_pool", len(w.pool)), ("valid_active_pool", len(valid_uids)), ("covered", len(covered)),
                                      ("ratio", round(len(covered) / max(1, len(valid_uids)), 4)),
                                      ("uncovered_active_templates", [uid for uid in valid_uids if appearance[uid] == 0]),
                                      ("appearances", OrderedDict((uid, appearance[uid]) for uid in valid_uids))])
    result["totals"] = OrderedDict([("chains", total_chains), ("cases", total_cases), ("generation_seconds", result["generation_seconds"]),
                                    ("llvm_seconds", result.get("llvm_seconds", 0)), ("llvm_calls", result.get("llvm_calls", 0)),
                                    ("undecodable", undecodable), ("asm_mismatch", asm_mismatch),
                                    ("anchors_placed", sum(sum(d.values()) for d in result["anchor_uses"].values())),
                                    ("world_counters", OrderedDict(sorted(w.counters.items()))),
                                    ("elapsed_seconds", round(time.time() - t0, 3))])
    if args.stats != "-":
        sp = args.stats if os.path.isabs(args.stats) else os.path.join(EL0_MVP_DIR, args.stats)
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
            f.write("\n")
        result["stats_path"] = sp
    print("生成 %d 条链、%d 条用例：生成 %.3f 秒（热路径没有 llvm-mc），反汇编核对 %.3f 秒；覆盖率 %.2f%%（%d / %d）%s" % (
        total_chains, total_cases, result["generation_seconds"], result.get("llvm_seconds", 0), 100 * result["coverage"]["ratio"],
        len(covered), len(valid_uids), " → " + result["stats_path"] if args.stats != "-" else ""), flush=True)
    return result


def generate_batch(world, bucket_id, batch_dir, batch_id, round_id, seq_id_start, mode_quotas,
                   start_anchor_uses, start_stlf_ordinal):
    """3B1 的增量生成入口：只生成桶的一段连续 seq_id 流，写出双表元数据。

    world 是已 setup() 的 World；mode_quotas 必须是 4 个显式整数；start_anchor_uses / start_stlf_ordinal
    是上批结束时的状态快照。返回值里带 end_anchor_uses / end_stlf_ordinal，供调用方原子推进 state。
    热路径不调用 llvm-mc，也不写反汇编文本。
    """
    quotas = [int(q) for q in mode_quotas]
    if len(quotas) != len(MODES) or any(q < 0 for q in quotas):
        raise ValueError("mode_quotas 必须是 4 个非负整数：%r" % (mode_quotas,))
    s = next((x for x in world.buckets if world.bid_of[x] == bucket_id), None)
    if s is None:
        raise ValueError("没有桶 %s" % bucket_id)
    gen = BucketGen(world, s)
    gen.rows, gen.chains, gen.mode_counts = [], [], Counter()
    gen.quota = tuple(quotas)
    gen.anchor_uses = Counter({k: int(v) for k, v in (start_anchor_uses or {}).items() if int(v)})
    gen.stlf_ordinal = int(start_stlf_ordinal or 0)
    seq_id = int(seq_id_start)
    for mode, count in zip(MODES, quotas):
        for _ in range(count):
            res = gen.gen_chain(mode, seq_id)
            if res is None:
                raise RuntimeError("桶 %s 的第 %d 条链（%s）重新规划 %d 次仍生成不出来" % (bucket_id, seq_id, mode, MAX_ATTEMPTS))
            chain, irs, _ = res
            gen.rows.append((chain, irs))
            gen.chains.append(chain)
            gen.mode_counts[mode] += 1
            if mode == "stlf_chain":
                gen.stlf_ordinal += 1
            seq_id += 1
    os.makedirs(batch_dir, exist_ok=True)
    case_metas, tc_keys, blobs, case_no = [], [], [], 0
    for chain, irs in gen.rows:
        for env_idx, ir in enumerate(irs):
            ir["case_id"] = case_no
            case_metas.append(gen.case_meta_thin(chain, ir, env_idx))
            tc_keys.append(case_metas[-1]["tc_key"])
            blobs.append(iu.pack_seq_ir(ir, tc.pack_testcase, code_base_offset=CODE_BASE_OFFSET))
            case_no += 1
    seqs = [gen.seq_meta(chain, batch_id, round_id) for chain, _ in gen.rows]
    seqs.sort(key=lambda x: x["seq_id"])
    cases_path = os.path.join(batch_dir, "cases.bin")
    seqs_path = os.path.join(batch_dir, "seqs_meta.jsonl")
    cases_meta_path = os.path.join(batch_dir, "cases_meta.jsonl")
    with open(cases_path, "wb") as f:
        f.write(b"".join(blobs))
    with open(cases_path, "rb") as f:
        cases_sha = hashlib.sha256(f.read()).hexdigest()
    with open(seqs_path, "w", encoding="utf-8") as f:
        for x in seqs:
            json.dump(x, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
    with open(cases_meta_path, "w", encoding="utf-8") as f:
        for x in case_metas:
            json.dump(x, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
    h = hashlib.sha256()
    for key in tc_keys:
        h.update((key + "\n").encode("ascii"))
    return OrderedDict([
        ("bucket_id", bucket_id), ("batch_id", batch_id), ("round_id", round_id), ("seq_id_start", int(seq_id_start)),
        ("chains", len(gen.rows)), ("cases", len(blobs)), ("mode_quotas", OrderedDict(zip(MODES, quotas))),
        ("mode_counts", OrderedDict((m, gen.mode_counts[m]) for m in MODES)),
        ("end_seq_id", int(seq_id_start) + len(gen.rows)), ("end_anchor_uses", OrderedDict((u, n) for u, n in gen.anchor_uses.items() if n)),
        ("end_stlf_ordinal", gen.stlf_ordinal), ("retries", gen.retries), ("env_fallbacks", gen.env_fallbacks), ("failed", gen.failed),
        ("cases_sha256", cases_sha),
        ("tc_keys_sha256", h.hexdigest()), ("meta_bytes_seqs", os.path.getsize(seqs_path)),
        ("meta_bytes_cases", os.path.getsize(cases_meta_path)), ("cases_bin_bytes", os.path.getsize(cases_path)),
        ("counters", OrderedDict(sorted(gen.counters.items()))),
        ("anchor_uses_snapshot", OrderedDict((u, n) for u, n in gen.anchor_uses.items() if n)),
        ("stlf_ordinal_end", gen.stlf_ordinal),
    ])


def build_parser():
    ap = argparse.ArgumentParser(description="多指令依赖链生成器（任务七 M2-a）：按桶生成 4 种模式 × 8 组环境的用例。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--emit", required=True, help="输出目录（如 cross_campaigns/m2_chain_3a）；每个桶一个子目录")
    ap.add_argument("--buckets", default=None, help="只生成这些桶，逗号分隔；默认 QUOTAS 里的 6 个")
    ap.add_argument("--scale", type=float, default=1.0, help="按比例缩放每个桶的链数（试跑、单测用）")
    ap.add_argument("--limit-chains", type=int, default=0, help="每个桶最多生成多少条链（0 不限）")
    ap.add_argument("--chains-per-bucket", type=int, default=20, help="不在 QUOTAS 里的桶每个生成多少条链")
    ap.add_argument("--seed", type=int, default=BASE_SEED, help="全局随机种子（默认 20261225）")
    ap.add_argument("--stats", default="m2_chain/gen_stats.json", help="统计的输出路径（相对 el0_mvp/；- 表示不写）")
    ap.add_argument("--no-llvm", action="store_true", help="生成后不用 llvm-mc 核对反汇编")
    ap.add_argument("--templates", default=os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl"))
    ap.add_argument("--semantics", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl"))
    ap.add_argument("--pool-dir", default=os.path.join(EL0_MVP_DIR, "s2_boundary", "skeleton_pool"))
    ap.add_argument("--profiles", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json"))
    ap.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"))
    ap.add_argument("--min-machines", type=int, default=2, help="成员数不少于几台的桶才生成（默认 2）")
    ap.add_argument("--machines", default=None, help="只用这些机器（连接表里的代号，逗号分隔）；默认连接表里的全部真机")
    return ap


def make_args(argv=None):
    return build_parser().parse_args(argv)


if __name__ == "__main__":
    generate(make_args())
