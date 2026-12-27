"""gen/env_profiles.py —— 结构化多环境画像与精准地址引擎（任务六任务 4）。

纯函数模块：不读写数据文件、不起进程、不联网；载入时按路径取 gen/insn_utils.py 与 common/testcase.py 的函数和常量。
输入是一条模板、它在指令行为语义 sidecar 里的记录、骨架池里的一条骨架（gen/build_skeleton_pool.py 的输出）、
用哪套配方、第几组环境、随机种子；输出是打包前的中间表示（insn_utils.build_ir 的返回值）和给元数据用的说明。

五类路由（自上而下首次命中；uses_fp 只取模板库的 semantics.uses_fp_simd）：
  A  严格对齐访存    mem_class ∈ {atomic, exclusive, acq_rel, unknown}
  B  普通标量/SIMD   mem_class ∈ {load, store, pair_load, pair_store, simd_ldst}
  C  非访存浮点/SIMD mem_class == none 且 uses_fp
  D  读标志位整数    mem_class == none、不是 C、sidecar 的 reads_nzcv 为真（CSEL / CCMP / ADC 一族）
  E  通用整数及其他  其余（含 literal_load 与 prefetch）
数据极值：A 类用 fp_edge（uses_fp）或 int_edge；B 类 mem_class 是 simd_ldst、或 uses_fp、或含向量寄存器操作数的用 fp_edge，否则 int_edge。
A 类里用 fp_edge 的（FPAtomicOp）现在池里是 0 条。

两套固定配方（名字就是 env_profile）：
  配方 I  12 组 = 8 边界 + 4 random：A  4 mem_aligned_boundary + 2 数据极值 + 2 nzcv_sweep + 4 random
                                      B  3 mem_aligned_boundary + 3 mem_unaligned_boundary + 2 数据极值 + 4 random
                                      C  4 fp_edge + 4 fpcr_sweep + 4 random
                                      D  4 int_edge + 4 nzcv_sweep + 4 random
                                      E  6 int_edge + 2 nzcv_sweep + 4 random
  配方 II 10 组 = 6 边界 + 4 random：A  3 + 2 + 1 + 4；B  2 + 2 + 2 + 4；C  3 fp_edge + 3 fpcr_sweep + 4；
                                      D  3 int_edge + 3 nzcv_sweep + 4；E  4 int_edge + 2 nzcv_sweep + 4

浮点状态：主轨固定 DN=1、AH=0、FIZ=0、不开异常陷阱。C 类的 fp_edge 用默认 FPCR 0x02000000（DN=1, FZ=0, RN）；
fpcr_sweep 的值见 FPCR_* 常量，RMode 四档、FZ=1、FZ16=1 各自独立可核对。全员支持 FEAT_FP16 的桶才写 FZ16；
这类桶里配方 I 的第 4 组 fpcr_sweep 按骨架序号循环 0x03080000（FZ=1、FZ16=1）、0x02080000（FZ=0、FZ16=1）、
0x03000000（FZ=1、FZ16=0）。random 组的 FPCR 在主轨约束内随机取 RMode、FZ（、FZ16）。

地址引擎（偏移都是相对 64KB 沙箱起点的字节数）：
  · 有效访问区间 [target, target + span) 必须落在安全区 [0x0100, 0xFF00) 里；反推出来的基址、前 / 后索引写回的值也要在安全区里。
  · 候选边界点 0x4000、0x8000、0xC000、0x8040、0x4040（4KB / 16KB 逻辑页边界与 64 字节缓存行边界）。
    mem_aligned_boundary：target = 边界 − 对齐字节数（紧贴边界前最后一个合法对齐位）或边界本身，按序号交替；
    mem_unaligned_boundary（只有 B 类）：target = 边界 − k，k 取 1 ≤ k < 访问字节数（保证真的跨过边界；1 字节访问只贴边界、不跨，标 unaligned_only），
    基址一律用 X0–X30、不用 SP。
  · 寻址模式：普通立即数 / 前索引 base = target − 偏移；后索引 base = target，写回 base + 偏移；
    寄存器变址把变址寄存器固定成受控小偏移（0、8、−8、16；非对齐的 B 类用 1、2、3；Wm 形式只取非负），再反推 base。
  · 都不满足时确定性回退：先试 5 个候选边界点，再取安全区里最近的合法对齐点，最后在 [0x1000, 0xE000] 里按对齐步长找第一个满足的点，不随机乱选。
  · SP 红线：SP 作基址、写回 SP 时，执行前后的 SP 都要 16 字节对齐且在 [0x1000, 0xF000] 里；不满足就用普通寄存器。
    写 SP 的目标寄存器（sp_write_capable）这一轮一律不取 31 号。所有通用寄存器操作数都不取 31 号（llvm-mc 对 31 号常打印成别名写法，
    操作数个数会变，骨架池里记的反汇编文本就对不上了）。
  · access_bytes 判不出的（这一轮骨架池里已经没有）：span 按 64 字节、对齐按 16 字节的保守包络处理，并标 envelope。
数据极值：指令实际读取的源寄存器都填极值（int_edge 的第 2 种轮换是“第一个源极值、其余随机”）；访存要读内存的，
把 target 处的那个 64 位字也填成极值——用例格式里没有内存补丁，沙箱镜像由 mem_seed 经 SplitMix64 展开，
SplitMix64 的混合是可逆的，这里反解出让该字等于指定值的种子（SplitMix 反解，common/testcase.py 的 golden_bytes 可核对）。
"""
import importlib.util
import os
import random
import re
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


iu = _load("insn_utils", os.path.join(EL0_MVP_DIR, "gen", "insn_utils.py"))
tc = _load("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))

MASK64 = (1 << 64) - 1
SANDBOX_ADDR, SANDBOX_SIZE = tc.SANDBOX_ADDR, tc.SANDBOX_SIZE
SAFE = (0x0100, 0xFF00)                 # 沙箱安全区 [下限, 上限)，两头各留 256 字节不碰护栏页
SP_RANGE = (0x1000, 0xF000)             # SP 作基址 / 写回 SP 时，执行前后 SP 都要落在这里（闭区间）且 16 字节对齐
SP_DEFAULT = 0xC000                     # 平时的 SP：沙箱后四分之一处，16 字节对齐（与 gen_single.py 相同）
BOUNDARIES = (0x4000, 0x8000, 0xC000, 0x8040, 0x4040)
DEFAULT_TARGET = 0x8020                 # 数据极值、nzcv_sweep 用的普通位置：沙箱正中偏一条缓存行
RANDOM_RANGE = (0x2000, 0xE000)         # random 组的 target 均匀取值范围
INDEX_VALUES = (0, 8, -8, 16)           # 寄存器变址的受控小偏移
INDEX_VALUES_UNALIGNED = (1, 2, 3)
ENVELOPE_SPAN, ENVELOPE_ALIGN = 64, 16  # access_bytes 判不出时的保守包络（LD4 / ST4 的架构最大值）

FPCR_DEFAULT = tc.INIT_FPCR             # 0x02000000：DN=1、FZ=0、RN
FPCR_RP, FPCR_RM, FPCR_RZ = 0x02400000, 0x02800000, 0x02C00000
FPCR_FZ, FPCR_FZ16 = 0x03000000, 0x00080000
FPCR_SWEEP_I = [FPCR_RP, FPCR_RM, FPCR_RZ]                  # 配方 I 的 C 类前 3 组 fpcr_sweep；第 4 组见 fpcr_slot4()
FPCR_SWEEP_II = [0x02400000, 0x02800000, 0x02C00000, 0x03000000, 0x03400000, 0x03800000, 0x03C00000]
FPCR_SWEEP_II_FP16 = FPCR_SWEEP_II + [0x02080000, 0x03080000]

RECIPES = ("I", "II")
CLASSES = ("A", "B", "C", "D", "E")
ENV_NAMES = ("mem_aligned_boundary", "mem_unaligned_boundary", "int_edge", "fp_edge", "fpcr_sweep", "nzcv_sweep", "random")

# 各类的配方：(配方, 类别) → 环境名列表
PLANS = OrderedDict([
    (("I", "A"), ("mem_aligned_boundary",) * 4 + ("data",) * 2 + ("nzcv_sweep",) * 2 + ("random",) * 4),
    (("I", "B"), ("mem_aligned_boundary",) * 3 + ("mem_unaligned_boundary",) * 3 + ("data",) * 2 + ("random",) * 4),
    (("I", "C"), ("fp_edge",) * 4 + ("fpcr_sweep",) * 4 + ("random",) * 4),
    (("I", "D"), ("int_edge",) * 4 + ("nzcv_sweep",) * 4 + ("random",) * 4),
    (("I", "E"), ("int_edge",) * 6 + ("nzcv_sweep",) * 2 + ("random",) * 4),
    (("II", "A"), ("mem_aligned_boundary",) * 3 + ("data",) * 2 + ("nzcv_sweep",) * 1 + ("random",) * 4),
    (("II", "B"), ("mem_aligned_boundary",) * 2 + ("mem_unaligned_boundary",) * 2 + ("data",) * 2 + ("random",) * 4),
    (("II", "C"), ("fp_edge",) * 3 + ("fpcr_sweep",) * 3 + ("random",) * 4),
    (("II", "D"), ("int_edge",) * 3 + ("nzcv_sweep",) * 3 + ("random",) * 4),
    (("II", "E"), ("int_edge",) * 4 + ("nzcv_sweep",) * 2 + ("random",) * 4),
])

# 通用寄存器的边界值（与 gen_single.py 的 GPR_SPECIALS 相同）：0、1、2、32 位与 64 位的有符号极值、各种位宽的全 1、单个高位
INT_EDGE = (
    0, 1, 2, 3, 0xFF, 0x100, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x7FFFFFFE, 0x80000000, 0x80000001, 0xFFFFFFFF,
    0x100000000, 0xFFFFFFFF00000000, 0x7FFFFFFFFFFFFFFF, 0x7FFFFFFFFFFFFFFE, 0x8000000000000000, 0x8000000000000001,
    MASK64, MASK64 - 1, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 1 << 52, 1 << 62, 1 << 63, (1 << 63) - 1,
)


def fp_specials(exp_bits, frac_bits):
    """按 IEEE 754 的位域拼出一组特殊值：±0、±最小非规格化数、±最小 / 最大规格化数、±∞、±qNaN、±sNaN、±1、±0.5、±2（与 gen_single.py 相同）。"""
    sign = 1 << (exp_bits + frac_bits)
    inf = ((1 << exp_bits) - 1) << frac_bits
    one = ((1 << (exp_bits - 1)) - 1) << frac_bits
    pos = [0, 1, 1 << frac_bits, one >> 1, one, one << 1, inf - 1, inf, inf | (1 << (frac_bits - 1)),
           inf | (1 << (frac_bits - 1)) | 1, sign - 1]
    return pos + [v | sign for v in pos if v]


FP_SPECIALS = {2: fp_specials(5, 10), 4: fp_specials(8, 23), 8: fp_specials(11, 52)}    # FP16 / FP32 / FP64
SIMD_INT = {                                                                                        # 打包整数极值
    1: [0, 1, 0x7F, 0x80, 0xFF, 0x55, 0xAA, 0x81],
    2: [0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x5555, 0xAAAA],
    4: [0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x55555555, 0xAAAAAAAA],
    8: [0, 1, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, MASK64, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA],
}
FP_LANES = OrderedDict([("f64", 8), ("f32", 4), ("f16", 2), ("simd_int", 0)])      # C 类 fp_edge 的四种数据（simd_int 的宽度按序号轮换）


# ---------------------------------------------------------------- 路由与配方

def route(tsem, sem_rec):
    """这条模板属于 A–E 哪一类。tsem 是模板库自己的 semantics 标记，sem_rec 是 sidecar 的记录。"""
    mc = sem_rec.get("mem_class")
    if mc in ("atomic", "exclusive", "acq_rel", "unknown"):
        return "A"
    if mc in ("load", "store", "pair_load", "pair_store", "simd_ldst"):
        return "B"
    if mc == "none" and tsem["uses_fp_simd"]:
        return "C"
    if mc == "none" and sem_rec.get("reads_nzcv") is True:
        return "D"
    return "E"


def data_kind(cls, tsem, sem_rec):
    """数据极值用哪一种：fp_edge 或 int_edge。"""
    if cls == "A":
        return "fp_edge" if tsem["uses_fp_simd"] else "int_edge"
    return "fp_edge" if (sem_rec.get("mem_class") == "simd_ldst" or tsem["uses_fp_simd"]) else "int_edge"


def plan_envs(cls, recipe, kind):
    """这套配方下各类环境的顺序表：[{name, g}]，name 是 env_profile，g 是同名环境里的序号；返回长度 12（配方 I）或 10（配方 II）。"""
    names = PLANS[(recipe, cls)]
    out, count = [], Counter()
    for n in names:
        n = kind if n == "data" else n
        count[n] += 1
        out.append(OrderedDict([("name", n), ("g", count[n] - 1)]))
    return out


def fpcr_slot4(skel_idx, fp16_all):
    """配方 I 的 C 类第 4 组 fpcr_sweep。"""
    if not fp16_all:
        return FPCR_FZ
    return (0x03080000, 0x02080000, 0x03000000)[skel_idx % 3]


# ---------------------------------------------------------------- SplitMix64 反解

def _unxorshift(y, s):
    x = y
    while True:                          # x ^ (x >> s) = y：从高位往低位迭代，最多 64 / s 步
        nx = y ^ (x >> s)
        if nx == x:
            return x
        x = nx


_INV1 = pow(0xBF58476D1CE4E5B9, -1, 1 << 64)
_INV2 = pow(0x94D049BB133111EB, -1, 1 << 64)


def seed_for_word(index, value):
    """要让沙箱初始镜像的第 index 个 64 位字（从 0 数起）等于 value，mem_seed 该取多少（SplitMix64 的逐步反解）。"""
    state = _unxorshift(value, 31)
    state = (state * _INV2) & MASK64
    state = _unxorshift(state, 27)
    state = (state * _INV1) & MASK64
    state = _unxorshift(state, 30)
    return (state - (index + 1) * tc.SPLITMIX_GOLDEN) & MASK64


def mem_seed_for(target, value, nbytes):
    """让 [target, target + nbytes) 里的字节等于 value 的低 nbytes 个字节（小端）的 mem_seed。
    做法是控制 target 所在的那个 64 位字；跨到下一个字的部分控制不了（随机）。返回 (mem_seed, 这个字的序号)。"""
    wi, shift = target // 8, (target % 8) * 8
    room = min(nbytes, 8 - target % 8)
    word = (value & ((1 << (room * 8)) - 1)) << shift
    return seed_for_word(wi, word), wi


# ---------------------------------------------------------------- 数据

def fill_lanes(lane_bytes, values, offset):
    """128 位值 [低 64 位, 高 64 位]：按 lane_bytes 分通道，各通道依次取 values 里从 offset 起的值。"""
    val = 0
    mask = (1 << (lane_bytes * 8)) - 1
    for i in range(16 // lane_bytes):
        val |= (values[(offset + i) % len(values)] & mask) << (i * lane_bytes * 8)
    return [val & MASK64, val >> 64]


def reg_pattern(subtype, idx):
    """一个 128 位寄存器在 fp_edge 的某种数据下的值：f64 / f32 / f16 是对应精度的浮点特殊值，simd_int 按 8 / 16 / 32 / 64 位轮换的打包整数极值。"""
    if subtype == "simd_int":
        w = (1, 2, 4, 8)[idx % 4]
        return fill_lanes(w, SIMD_INT[w], idx // 4)
    return fill_lanes(FP_LANES[subtype], FP_SPECIALS[FP_LANES[subtype]], idx)


def lane_specials(esize):
    """某种元素宽度下的特殊值：16 / 32 / 64 位用浮点特殊值，8 位用整数字节极值。"""
    return FP_SPECIALS.get(esize, SIMD_INT[esize])


def is_source(op):
    return "R" in op["bitfield"]["access"]


def is_addr(op):
    return op["bitfield"]["is_mem_base"] or op["bitfield"]["is_mem_index"]


# ---------------------------------------------------------------- 寄存器分配

def alloc_regs(ops, rng, widths=None):
    """各操作数分配互不相同的寄存器编号：通用寄存器从 0–30 里取（31 号这一轮不取），向量寄存器从 0–31 里取；
    连用的几个寄存器连后面的号一起占住。widths 是 {位域名: 这个寄存器一共几位}（编号被拆成两个位域的按合计宽度算），
    不足 5 位的向量寄存器只在它放得下的范围里取（如按元素的半精度 SIMD 指令的 Rm 只有 4 位）。返回 {位域名: 编号}。"""
    used, reg_map = set(), OrderedDict()
    gpr = iter(rng.sample(range(31), 31))
    simd = iter(rng.sample(range(32), 32))
    for op in ops:
        if op["bitfield"]["name"] in reg_map:
            continue
        if op["kind"] == "reg_gpr":
            n = next(x for x in gpr if x + op["members"] <= 31 and not used & {x + m for m in range(op["members"])})
            used |= {n + m for m in range(op["members"])}
        else:
            size = 1 << (widths or {}).get(op["bitfield"]["name"], 5)
            n = next(x for x in simd if x < size and not used & {(x + m) % size for m in range(op["members"])})
            used |= {(n + m) % size for m in range(op["members"])}
        reg_map[op["bitfield"]["name"]] = n
    return reg_map


# ---------------------------------------------------------------- 地址引擎

def align_down(x, a):
    return x & ~(a - 1)


def address_engine(addr, word, access, sem_rec, name, g, k, rng, index_width=8, shift=0):
    """给一条访存 / 预取骨架定 target、基址、变址。返回 OrderedDict：
        target、span、align、eff（偏移字节数，带符号）、base（基址在沙箱里的偏移）、index（变址寄存器的值或 None）、
        writeback（写回的值或 None）、sp_ok（能不能改用 SP 作基址）、envelope、unaligned_only、fallback（是不是走了确定性回退）"""
    form = addr["form"]
    mc = sem_rec.get("mem_class")
    span = access if access else (0 if mc == "prefetch" else ENVELOPE_SPAN)
    envelope = access is None and span == ENVELOPE_SPAN
    strict = bool(sem_rec.get("align_strict"))
    align = (sem_rec.get("align_bytes") or access or ENVELOPE_ALIGN) if strict else min(access or ENVELOPE_ALIGN, 16)
    index = None
    if form in ("regoff", "regpost"):
        choices = INDEX_VALUES_UNALIGNED if name == "mem_unaligned_boundary" else INDEX_VALUES
        if index_width == 4:                                  # Wm 形式：只取非负，免得按 32 位扩展成一个巨大的偏移
            choices = tuple(c for c in choices if c >= 0)
        index = choices[(g + k) % len(choices)]
        eff = index << shift
    elif form == "literal":
        eff = 0
    else:
        eff = iu.offset_bytes(addr, iu.field_of(word, addr["field"]), access) if addr["field"] else addr["fixed"]

    def layout(target):
        """在 target 处访问时的基址与写回值（沙箱内的偏移）。"""
        base = target if form == "post" else target - eff
        wb = target if form == "pre" else (base + eff if form == "post" else None)
        return base, wb

    def ok(target):
        base, wb = layout(target)
        return SAFE[0] <= base < SAFE[1] and SAFE[0] <= target and target + span <= SAFE[1] and (wb is None or SAFE[0] <= wb < SAFE[1])

    info = OrderedDict([("target", None), ("span", span), ("align", align), ("eff", eff), ("base", None), ("index", index),
                        ("writeback", None), ("sp_ok", False), ("envelope", envelope), ("unaligned_only", False), ("fallback", False)])
    if form == "literal":
        return info
    if name == "mem_aligned_boundary":
        cands = []
        for i in range(len(BOUNDARIES)):
            b = BOUNDARIES[(g + k + i) % len(BOUNDARIES)]
            cands += [b - align, b] if (g + k + i) % 2 == 0 else [b, b - align]
    elif name == "mem_unaligned_boundary":
        kk = 1 + (g + k) % min(3, span - 1) if span > 1 else 1      # 1 ≤ k < 访问字节数，保证真的跨过边界
        info["unaligned_only"] = span <= 1
        cands = [BOUNDARIES[(g + k + i) % len(BOUNDARIES)] - kk for i in range(len(BOUNDARIES))]
    elif name == "random":
        lo, hi = RANDOM_RANGE[0] + max(eff, 0), RANDOM_RANGE[1] + min(eff, 0)   # 基址 = target − 偏移，也要落在随机区间里
        t = rng.randrange(lo, max(lo + 1, hi))
        cands = [align_down(t, align) if strict or rng.random() < 0.5 else t]
    else:                                                    # 数据极值、nzcv_sweep：沙箱正中附近的一个普通位置
        cands = [align_down(DEFAULT_TARGET, align)]
    for t in cands:
        if ok(t):
            info["target"] = t
            break
    if info["target"] is None:                               # 确定性回退：正中最近的对齐点 → 钳位区间里按步长找
        info["fallback"] = True
        start = align_down(0x8000 - (0 if form == "post" else eff), align)
        probe = [start] + [start + i * align for i in range(1, (0xE000 - start) // align + 1)] + \
                [start - i * align for i in range(1, (start - 0x1000) // align + 1)]
        probe += [align_down(0x1000, align) + i * align for i in range((0xE000 - 0x1000) // align + 1)]
        for t in probe:
            if ok(t):
                info["target"] = t
                break
    if info["target"] is None:
        raise ValueError("地址引擎找不到可行的 target：form=%s eff=%d span=%d align=%d" % (form, eff, span, align))
    base, wb = layout(info["target"])
    info["base"], info["writeback"] = base, wb
    info["sp_ok"] = form != "regpost" and base % 16 == 0 and SP_RANGE[0] <= base <= SP_RANGE[1] \
        and (wb is None or (wb % 16 == 0 and SP_RANGE[0] <= wb <= SP_RANGE[1]))
    return info


# ---------------------------------------------------------------- 实例化

def instantiate(template, sem_rec, skel, env_idx, recipe, seed, case_id, fp16_all=True, cursor=0, slot_type=None):
    """把一条骨架在一个环境组里实例化。
    skel 是骨架池里的一条记录（word 是 32 位整数或 "0x%08X" 形式的字符串，asm 是填安全号时的反汇编文本，access_bytes 是确切访问字节数或 None）；
    cursor 是这条模板的骨架游标（Phase 2 里跨轮单调递增；别处就用骨架序号），同名环境里按它轮换取值。
    返回 (中间表示, 说明)：中间表示是 insn_utils.build_ir 的返回值，problems 一定为空（不为空就抛 ValueError）；
    说明是给 cases_meta.jsonl 和统计用的字段（也放在中间表示的 info 键里，case_meta 从那里取）。"""
    tsem = template["semantics"]
    cls = route(tsem, sem_rec)
    kind = data_kind(cls, tsem, sem_rec)
    plan = plan_envs(cls, recipe, kind)
    if not 0 <= env_idx < len(plan):
        raise ValueError("env_idx 要在 0 到 %d 之间（%s 类、配方 %s）" % (len(plan) - 1, cls, recipe))
    env, g = plan[env_idx]["name"], plan[env_idx]["g"]
    k = cursor
    rng = random.Random("%d|%s|%d|%d" % (seed, template["uid"], env_idx, cursor))
    word = int(skel["word"], 16) if isinstance(skel["word"], str) else skel["word"]
    asm = skel["asm"]
    ops = iu.operands(template)
    # 反汇编文本里的寄存器记号，按操作数展开后的顺序对齐（寄存器列表连后面的成员一起算）
    toks = iu.reg_tokens(asm)
    exp = [(op, j) for op in ops for j in range(op["members"])]
    if len(toks) != len(exp):
        raise ValueError("%s：反汇编文本 %r 里的寄存器与模板操作数对不上（%d 对 %d）" % (template["uid"], asm, len(toks), len(exp)))
    addr = iu.addressing(template)
    mc = sem_rec.get("mem_class")
    access = skel.get("access_bytes")
    if access is None and mc == "simd_ldst":
        access = iu.ldst_bytes(asm)

    # ---- 地址
    a, idx_op, idx_tok, shift = None, None, None, 0
    if addr and addr["form"] != "literal":
        if addr["form"] in ("regoff", "regpost"):               # 变址寄存器：模板里的 Rm（后索引寄存器形式没有 is_mem_index 标记，按角色找）
            idx_op = next(op for op in ops if op["kind"] == "reg_gpr" and op["role"] == "m")
            idx_tok = toks[[op for op, _ in exp].index(idx_op)]
            m = re.search(r"lsl\s+#(\d+)", asm)
            shift = int(m.group(1)) if m else 0
        a = address_engine(addr, word, access, sem_rec, env, g, k, rng, idx_tok["esize"] if idx_tok else 8, shift)
    can_sp = any(op["bitfield"]["is_mem_base"] and op["can_sp"] for op in ops)
    sp_base = bool(a and a["sp_ok"] and can_sp and env != "mem_unaligned_boundary" and
                   ((k + g) % 2 == 1 if env == "mem_aligned_boundary" else rng.random() < 0.25))
    widths = {g[0]["name"]: sum(b["width"] for b in g) for g in iu.reg_groups(template).values()}     # 每个寄存器一共几位
    reg_map = alloc_regs(ops, rng, widths)
    if sp_base:
        reg_map[next(op["bitfield"]["name"] for op in ops if op["bitfield"]["is_mem_base"])] = 31

    def reg_num(op, j):
        """第 op 个操作数的第 j 个成员所在的寄存器号（寄存器列表连着排，向量寄存器按位宽回绕）。"""
        base = reg_map[op["bitfield"]["name"]] + j
        return base if op["kind"] == "reg_gpr" else base % (1 << widths[op["bitfield"]["name"]])

    # ---- 数据
    init_x, init_v = [rng.getrandbits(64) for _ in range(31)], [[rng.getrandbits(64), rng.getrandbits(64)] for _ in range(32)]
    edge = env != "random"                                     # 除 random 组外，源操作数都按极值填
    subtype = None
    if kind == "fp_edge" and env != "random":
        if cls == "C":
            # C 类 fp_edge 配方 I 的 4 组固定是 f64、f32、f16、simd_int（配方 II 的 3 组按骨架序号把四种轮着来）；
            # fpcr_sweep 也配 fp_edge 数据，按骨架序号轮换 F64 / F32 / F16
            subtype = list(FP_LANES)[g if (env == "fp_edge" and recipe == "I") else (k % 3 if env == "fpcr_sweep" else (g + k) % 4)]
        else:
            # A / B 类的 fp_edge：1 组 FP32 / FP64 魔鬼值加 1 组 SIMD 整数极值（FP16 寄存器形式的访存用 FP16 值），按序号交替
            subtype = "f16" if any(t["kind"] == "reg_simd" and t["esize"] == 2 for t in toks) else ("f64" if (g + k) % 2 == 0 else "simd_int")
    pair_mode = env == "int_edge" and (g + k) % 2 == 1           # int_edge 的另一种轮换：只有第一个源是极值，其余随机
    si = 0
    for (op, j), tok in zip(exp, toks):
        n = reg_num(op, j)
        if op is idx_op:
            continue
        if not is_source(op) or is_addr(op):
            continue
        if op["kind"] == "reg_gpr":
            if not pair_mode or si == 0:                          # 通用寄存器的源：整数的极值表（32 位的操作只看低 32 位，表里两档都有）
                init_x[n] = INT_EDGE[(g + k + si) % len(INT_EDGE)]
        elif edge and kind == "fp_edge":
            if tok["indexed"]:                                   # 通道形式（按元素的 SIMD）：整个寄存器都填这种元素宽度的特殊值
                init_v[n] = fill_lanes(tok["esize"], lane_specials(tok["esize"]), g + k + si)
            else:
                init_v[n] = reg_pattern(subtype, g + k + si)
        si += 1
    nzcv, fpcr = rng.getrandbits(4) << 28, FPCR_DEFAULT
    if env == "nzcv_sweep":
        nzcv = ((k + g * 8) % 16) << 28
    if cls == "C":
        if env == "fpcr_sweep":
            if recipe == "I":
                fpcr = FPCR_SWEEP_I[g] if g < 3 else fpcr_slot4(k, fp16_all)
            else:
                lst = FPCR_SWEEP_II_FP16 if fp16_all else FPCR_SWEEP_II
                fpcr = lst[(k + g) % len(lst)]
        elif env == "random":
            fpcr = FPCR_DEFAULT | (rng.getrandbits(2) << 22) | (FPCR_FZ & ~FPCR_DEFAULT if rng.random() < 0.5 else 0) | \
                (FPCR_FZ16 if fp16_all and rng.random() < 0.5 else 0)
    mem_seed, seed_word = rng.getrandbits(64), None
    reads_mem = bool(a) and bool(sem_rec.get("real_is_load")) and mc != "prefetch"
    if reads_mem and env != "random":                            # 读内存的：target 处的字填极值
        value = INT_EDGE[(g + k) % len(INT_EDGE)] if kind == "int_edge" else reg_pattern(subtype or "f64", g + k)[0]
        mem_seed, seed_word = mem_seed_for(a["target"], value, access or 8)
    if idx_op is not None and not idx_op["bitfield"]["is_mem_index"]:        # 后索引寄存器形式：模板没把它标成变址，值要自己放进去
        init_x[reg_map[idx_op["bitfield"]["name"]]] = a["index"] & MASK64
    init_sp = tc.SANDBOX_ADDR + (a["base"] if sp_base else SP_DEFAULT)
    env_profile = iu.make_env_profile(env, init_x, init_v, init_sp, nzcv, mem_seed, fpcr, 0)
    mem_base = tc.SANDBOX_ADDR + a["base"] if a else 0
    mem_index = (a["index"] & MASK64) if a and a["index"] is not None and idx_op["bitfield"]["is_mem_index"] else 0
    ir = iu.build_ir(template, word, reg_map, env_profile, slot_type or skel.get("slot_type") or "boundary", case_id, mem_base, mem_index,
                     sem_rec, "main")
    if idx_op is not None and not idx_op["bitfield"]["is_mem_index"]:
        ir["mem_index"] = OrderedDict([("x%d" % reg_map[idx_op["bitfield"]["name"]], a["index"] & MASK64)])
    if ir["problems"]:
        raise ValueError("case %d（%s）的编码不合规：%s" % (case_id, template["uid"], "；".join(ir["problems"])))
    regs = OrderedDict()                                       # 指令操作数（含寄存器列表的各个成员）的初始值，给 cases_meta.jsonl 用
    for op, j in exp:
        if op["kind"] == "reg_gpr":
            n = reg_map[op["bitfield"]["name"]] + j
            if n != 31:
                regs["x%d" % n] = "0x%016X" % ir["init_x"][n]
        else:
            n = reg_num(op, j)
            regs["v%d" % n] = "%016X%016X" % (ir["init_v"][n][1], ir["init_v"][n][0])
    ir["regs"] = regs
    info = OrderedDict([
        ("class", cls), ("recipe", recipe), ("access_bytes", access), ("env_profile", env), ("env_idx", env_idx), ("env_g", g), ("data_kind", kind),
        ("subtype", subtype), ("skeleton_cursor", cursor), ("seed", seed), ("sp_base", sp_base),
        ("fpcr", "0x%08X" % fpcr), ("nzcv", "0x%08X" % nzcv),
        ("mem_base", "0x%016X" % mem_base if a else None), ("base_off", a["base"] if a else None),
        ("target_ea", "0x%016X" % (tc.SANDBOX_ADDR + a["target"]) if a else None), ("target_off", a["target"] if a else None),
        ("span", a["span"] if a else None), ("align", a["align"] if a else None), ("eff_offset", a["eff"] if a else None),
        ("index_value", a["index"] if a else None), ("writeback", a["writeback"] if a else None),
        ("envelope", a["envelope"] if a else False), ("unaligned_only", a["unaligned_only"] if a else False),
        ("fallback", a["fallback"] if a else False), ("seed_word", seed_word),
        ("writeback_ea", "0x%016X" % (tc.SANDBOX_ADDR + a["writeback"]) if a and a["writeback"] is not None else None),
    ])
    ir["info"] = info
    return ir, info


def case_meta(ir, template, skel, asm, shape_match, extras=None):
    """cases_meta.jsonl 的一行。
    与 gen_single.case_meta 的键兼容（kind、mnemonic、encoding、asm、uid、fields、regs、mem_base、mem_index、sem、has_decode_undef、
    mem_seed、init_nzcv），gen/diff_results.py 与 gen/show_case.py 照常能用；另带任务六要的骨架与环境字段（skeleton_word、slot_type、
    skeleton_cursor、seed、env_profile、fpcr、target_ea …）。skel 是骨架池里的那条记录；asm 是这条用例实际编码的反汇编文本
    （寄存器号是实际的，不是骨架池里填安全号的那份）；shape_match 是它和骨架的 asm 是不是同一个写法；extras 是批次说明
    （batch_id、round_id、phase、bucket_id），原样并进来。"""
    tsem = template["semantics"]
    m = OrderedDict(extras or ())
    m["case_id"] = ir["case_id"]
    m.update([("kind", "pool"), ("mnemonic", template["mnemonic"]), ("top_group", template["top_group"]),
              ("encoding", "0x%08X" % ir["insn_word"]), ("asm", asm), ("shape_match", bool(shape_match)),
              ("uid", template["uid"]), ("sample", skel["idx"]), ("required_features", template.get("required_features") or []),
              ("skeleton_word", "0x%08X" % (int(skel["word"], 16) if isinstance(skel["word"], str) else skel["word"])),
              ("slot_type", ir["slot_type"]), ("skeleton_cursor", ir["info"]["skeleton_cursor"]), ("seed", ir["info"]["seed"]),
              ("env_profile", ir["info"]["env_profile"]), ("env_idx", ir["info"]["env_idx"]), ("env_g", ir["info"]["env_g"]),
              ("data_kind", ir["info"]["data_kind"]), ("subtype", ir["info"]["subtype"]), ("fpcr", ir["info"]["fpcr"]),
              ("class", ir["info"]["class"]), ("recipe", ir["info"]["recipe"])])
    m.update([("fields", ir["fields"]), ("regs", ir["regs"]),
              ("mem_base", OrderedDict((k, "0x%016X" % v) for k, v in ir["mem_base"].items())),
              ("mem_index", OrderedDict((k, "0x%016X" % v) for k, v in ir["mem_index"].items())),
              ("sem", OrderedDict((k, tsem[k]) for k in ("is_load", "is_store", "is_atomic", "has_writeback", "touches_flags",
                                                         "uses_fp_simd", "memory_access_bytes"))),
              ("has_decode_undef", tsem["has_decode_undef"]), ("has_constrained_unpredictable", tsem["has_constrained_unpredictable"]),
              ("has_impdef", tsem["has_impdef"]), ("mem_seed", "0x%016X" % ir["mem_seed"]), ("init_nzcv", "0x%08X" % ir["nzcv"])])
    m.update((k, ir["info"][k]) for k in ("base_off", "target_ea", "target_off", "span", "access_bytes", "align", "eff_offset",
                                          "index_value", "writeback", "writeback_ea", "sp_base", "envelope", "unaligned_only", "fallback"))
    return m
