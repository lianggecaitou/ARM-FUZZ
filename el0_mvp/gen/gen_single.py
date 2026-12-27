#!/usr/bin/env python3
"""gen_single.py —— 读 a64_templates_v1.jsonl 和 hardware_profiles.json，负责“多机特性文档”和“单指令用例”两件事。

子命令：
    profile   把 probe_hw 的原始读数按规则表离线推导出特性，并入 machines/hardware_profiles.json / .md
              按 machine_id 增量更新（QEMU 是 machine_id@CPU 型号）：新机器追加一节，已有机器只替换它自己那一节
              探针只采集不判定；判定在 probe/derive_features.py，规则表是 probe/feat_rules.json
    gen       按机器的 FEAT_* 集合筛出 MVP 单指令池并逐条实例化（每条 1–2 个合规样本），写出
              runs/<machine_id>/cases.bin、cases_meta.jsonl、gen_info.json

a64_templates_v1.jsonl 只读，不修改 template_builder/ 里的任何文件。

gen 的实例化规则：
    · 出发点是 fixed | soft_value；位域一律按 (start, width) 定位；
    · field_constraints 引用到的位先穷举出全部合法取值，其余位按取值策略随机；
    · 封板的模板库只记了“本编码可能未定义”这个标志（has_decode_undef），没有记具体条件，所以每个候选编码
      还要交给本机的 llvm-mc 解码核对（与模板库 llvm_status 的口径一致）：解码不出、或解出来的不是本模板
      自己这个变体（助记符、向量排布、标量宽度、SIMD 操作数个数不同）的候选重抽，重抽次数如实计数。
      本机没有 llvm-mc 时跳过核对，并在 gen_info.json 里注明。

指令行为语义（data/instruction_semantics_v1.jsonl，由 gen/build_semantics.py 从 Arm 机读规范生成，这里只读不写）：
    · 筛选里的暂存队列：引用到整族挂起特性的模板（suspend_group 是 pauth / mte）在筛选的第一步就挑出来挂起
      （见 README“问题队列”一节），不进指令池，也不计入“本机特性不满足”——它们不是跑不了，是先不跑，等同类问题
      攒够了再一起做专门实验。要挂起新的一族：在 build_semantics.py 的 SUSPEND_GROUPS 里加一项、重新生成 sidecar、
      在 README 的问题队列里记一行；
    · 访存对齐：独占、原子、acquire-release 访存（sidecar 里 align_strict 为真的）的立即数偏移和变址取访问字节数的整数倍，
      规则的出处（规范伪代码里的访问描述符构造函数、AArch64.UnalignedAccessFaults()）记在 sidecar 里。

用法（在 el0_mvp/ 下执行；输入都是数据文件，路径用参数传入，用 -I 隔离模式运行）：
    python3 -I gen/gen_single.py profile --probe <probe.json> [--machine <machine_id>] \\
        --templates ../template_builder/output/a64_templates_v1.jsonl
    python3 -I gen/gen_single.py gen --machine <machine_id> --seed <整数> \\
        --templates ../template_builder/output/a64_templates_v1.jsonl
两个子命令都用 --semantics 指定 sidecar（默认 data/instruction_semantics_v1.jsonl）。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True      # 按路径载入 common/testcase.py 时不生成 __pycache__

EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEMANTICS_PATH = os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl")     # 指令行为语义 sidecar
FULL = 0xFFFFFFFF
FEAT_RE = re.compile(r"^FEAT_[A-Za-z0-9_]+$")

# CPU 型号名，只用于显示，不参与任何判定。
# 来源：Linux arch/arm64/include/asm/cputype.h，提交 17e6e84b2d0a9（2026-12-10）。
IMPLEMENTER_NAMES = {
    0x41: "Arm", 0x50: "AppliedMicro", 0x43: "Cavium", 0x42: "Broadcom", 0x51: "Qualcomm", 0x4E: "NVIDIA",
    0x46: "Fujitsu", 0x48: "HiSilicon", 0x61: "Apple", 0xC0: "Ampere", 0x6D: "Microsoft",
}
ARM_PART_NAMES = {
    0xD0F: "AEMv8", 0xD00: "Foundation", 0xD03: "Cortex-A53", 0xD04: "Cortex-A35", 0xD05: "Cortex-A55",
    0xD07: "Cortex-A57", 0xD08: "Cortex-A72", 0xD09: "Cortex-A73", 0xD0A: "Cortex-A75", 0xD0B: "Cortex-A76",
    0xD0D: "Cortex-A77", 0xD0E: "Cortex-A76AE", 0xD0C: "Neoverse-N1", 0xD40: "Neoverse-V1", 0xD41: "Cortex-A78",
    0xD42: "Cortex-A78AE", 0xD4B: "Cortex-A78C", 0xD44: "Cortex-X1", 0xD4C: "Cortex-X1C", 0xD46: "Cortex-A510",
    0xD80: "Cortex-A520", 0xD47: "Cortex-A710", 0xD4D: "Cortex-A715", 0xD48: "Cortex-X2", 0xD49: "Neoverse-N2",
    0xD4E: "Cortex-X3", 0xD4F: "Neoverse-V2", 0xD81: "Cortex-A720", 0xD82: "Cortex-X4", 0xD83: "Neoverse-V3AE",
    0xD84: "Neoverse-V3", 0xD85: "Cortex-X925", 0xD87: "Cortex-A725", 0xD89: "Cortex-A720AE", 0xD88: "Cortex-A520AE",
    0xD8E: "Neoverse-N3", 0xD8A: "Neoverse-C1-Nano", 0xD8B: "Neoverse-C1-Pro", 0xD8C: "Neoverse-C1-Ultra",
    0xD90: "Neoverse-C1-Premium",
}
OTHER_PART_NAMES = {(0x48, 0xD01): "TaiShan v110（鲲鹏 920）", (0x48, 0xD02): "HIP09", (0x48, 0xD06): "HIP12"}


# ---------------------------------------------------------------- 模板库与特性条件

def load_templates(path):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


class Unsupported(Exception):
    """表达式用到了求值器不支持的构造。"""


def pattern_match(bits, pattern):
    """ASL 的位串比较：较短者左边补 0 对齐；pattern 里的 x 匹配任意位。"""
    n = max(len(bits), len(pattern))
    return all(p == "x" or p == f for f, p in zip(bits.zfill(n), pattern.zfill(n)))


def eval_field_expr(e, word, ranges):
    """在具体的 32 位编码上求值一个约束 AST。

    位串用 '0'/'1' 字符串表示。支持 Bool、字段名、位串字面量、==、!=、<、>、IN、::、&&、||、!、UInt()。
    ranges 以字段名为键给出位区间，一律来自模板里记录的 (start, width)，不按名字猜。
    """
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


def as_bool(v):
    if isinstance(v, bool):
        return v
    raise Unsupported("需要布尔值，得到 %r" % (v,))


def is_feature_atom(e):
    """IsFeatureImplemented(FEAT_xxx) 形态的 AST.Function。"""
    return (isinstance(e, dict) and e.get("_type") == "AST.Function" and e.get("name") == "IsFeatureImplemented"
            and len(e.get("arguments") or []) == 1 and isinstance(e["arguments"][0], dict)
            and e["arguments"][0].get("_type") == "AST.Identifier")


def with_features(e, feats):
    """把特性原子替换成常量 True / False（本机是否实现了该特性）。"""
    if isinstance(e, dict):
        if is_feature_atom(e):
            return {"_type": "AST.Bool", "value": e["arguments"][0]["value"] in feats}
        return {k: with_features(v, feats) for k, v in e.items()}
    if isinstance(e, list):
        return [with_features(v, feats) for v in e]
    return e


def split_conjuncts(e):
    """把 && 链拆成合取项列表（顶层不是 && 时整体作为一项）。"""
    if isinstance(e, dict) and e.get("_type") == "AST.BinaryOp" and e.get("op") == "&&":
        return split_conjuncts(e["left"]) + split_conjuncts(e["right"])
    return [e]


def collect_refs(e, feats, fields):
    """收集表达式里引用的特性名与字段名（不深入 IsFeatureImplemented 的参数）。"""
    if isinstance(e, dict):
        if is_feature_atom(e):
            feats.append(e["arguments"][0]["value"])
        elif e.get("_type") == "AST.Identifier":
            (feats if FEAT_RE.match(str(e["value"])) else fields).append(str(e["value"]))
        else:
            for v in e.values():
                collect_refs(v, feats, fields)
    elif isinstance(e, list):
        for v in e:
            collect_refs(v, feats, fields)


def expr_feasible(row, feats):
    """feature_logic == "expr"：条件里混有位域取值与特性。本机是否存在一种位域取值使条件成立？

    把条件里引用到的位域（按 (start, width) 定位）穷举一遍，逐个求值；位域总数超过 16 位时放弃（按不成立处理）。
    """
    enc = row["encoding"]
    base = int(enc["fixed"], 16) | int(enc["soft_value"], 16)
    free = FULL & ~(int(enc["mask"], 16) | int(enc["soft_mask"], 16))
    by_name = {}
    for b in row["bitfields"]:
        by_name.setdefault(b["name"], []).append((b["start"], b["width"]))
    ranges = {name: {"start": pos[0][0], "width": pos[0][1]} for name, pos in by_name.items() if len(pos) == 1}
    asts = [with_features(src["ast"], feats) for src in row["feature_ast"]]
    e_bits = 0
    for ast in asts:
        for atom in split_conjuncts(ast):
            feats_in_atom, fields = [], []
            collect_refs(atom, feats_in_atom, fields)
            for name in fields:
                if name not in ranges:            # 同名位域不唯一，无法按 (start, width) 定位
                    return False
                e_bits |= ((1 << ranges[name]["width"]) - 1) << ranges[name]["start"]
    e_bits &= free
    pos = [b for b in range(32) if e_bits >> b & 1]
    if len(pos) > 16:
        return False
    try:
        for v in range(1 << len(pos)):
            word = base | sum(1 << b for i, b in enumerate(pos) if v >> i & 1)
            if all(eval_field_expr(ast, word, ranges) for ast in asts):
                return True
    except Unsupported:
        return False
    return False


def features_satisfied(row, feats):
    """本机特性是否满足模板的特性条件。返回 (是否满足, 缺少的特性列表)。

    feature_clauses 是 CNF：每个子句内任一特性成立即可，子句之间为合取。
    “缺少的特性列表”收的是没有成立的那些子句里的全部特性（例如子句 [SVE, SME] 两个都没有时两个都列）。
    feature_logic == "expr" 时条件里混有位域取值，只能按 feature_ast 逐个取值求值。
    """
    logic = row["feature_logic"]
    if logic == "none":
        return True, []
    if logic in ("all_of", "any_of", "mixed"):
        unsatisfied = [clause for clause in row["feature_clauses"] if not any(f in feats for f in clause)]
        return (not unsatisfied, sorted({f for clause in unsatisfied for f in clause}))
    if logic == "expr":
        ok = expr_feasible(row, feats)
        return ok, ([] if ok else sorted(set(row["required_features"]) - set(feats)))
    raise ValueError("未知 feature_logic: %r" % logic)


def load_semantics(path):
    """读指令行为语义 sidecar（data/instruction_semantics_v1.jsonl）：第一行是文件头，其后每行一条模板。"""
    with open(path, "r", encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]
    if not lines:
        sys.exit("sidecar %s 是空的：用 python3 -I gen/build_semantics.py 重新生成" % path)
    header = json.loads(lines[0], object_pairs_hook=OrderedDict)
    if header.get("kind") != "header" or header.get("schema_version") != 1:
        sys.exit("sidecar %s 的第一行不是 schema_version 1 的文件头：用 python3 -I gen/build_semantics.py 重新生成" % path)
    records = OrderedDict()
    for no, line in enumerate(lines[1:], 2):
        rec = json.loads(line, object_pairs_hook=OrderedDict)
        if not rec.get("uid"):
            sys.exit("sidecar %s 第 %d 行没有 uid" % (path, no))
        if rec["uid"] in records:
            sys.exit("sidecar %s 第 %d 行：%s 这个 uid 已经出现过" % (path, no, rec["uid"]))
        records[rec["uid"]] = rec
    return Semantics(header, records, path)


class Semantics:
    """指令行为语义 sidecar：文件头（各类取值的含义、暂存队列）加上按 uid 索引的记录。没有记录的模板按“不访存、不挂起”处理。"""

    def __init__(self, header, records, path):
        self.header, self.records, self.path = header, records, path

    def of(self, uid):
        return self.records.get(uid)

    def suspend_group(self, uid):
        rec = self.records.get(uid)
        return rec["suspend_group"] if rec else None

    def suspend_groups(self):
        """暂存队列：组名 → {family 类别, features 触发特性, reason 理由}，顺序与文件头一致。"""
        return self.header["suspend_groups"]

    def align_strict(self, uid):
        rec = self.records.get(uid)
        return bool(rec and rec["align_strict"])


def suspended_by(row, sem):
    """这条模板所在的暂存组（pauth / mte，没有就是 None）。组和触发特性来自 sidecar，这里不写任何特性名。"""
    return sem.suspend_group(row["uid"])


def select_pool(rows, feats, sem):
    """筛出 MVP 单指令池。暂存队列排在最前面，其余按任务书里的顺序逐项过滤，先不满足哪一项就记在哪一项上。
    返回 (指令池, 各项排除的条数, 因缺少特性而排除的条数, 暂存队列里各组的条数)。"""
    stats = OrderedDict([("min_el 不是 EL0", 0), ("没有 XML 页面", 0), ("本机特性不满足", 0),
                         ("分支/系统/SVE/SME 指令", 0), ("llvm_status 不是 pass_all", 0)])
    lacking, held = Counter(), Counter()
    pool = []
    for r in rows:
        s = r["semantics"]
        group = suspended_by(r, sem)
        if group:
            held[group] += 1
        elif s["min_el"] != "EL0":
            stats["min_el 不是 EL0"] += 1
        elif r["xml_file"] is None:
            stats["没有 XML 页面"] += 1
        else:
            ok, missing = features_satisfied(r, feats)
            if not ok:
                stats["本机特性不满足"] += 1
                lacking.update(missing)
            elif s["is_branch"] or s["is_system"] or s["uses_sve"] or s["uses_sme"]:
                stats["分支/系统/SVE/SME 指令"] += 1
            elif r["validation"]["llvm_status"] != "pass_all":
                stats["llvm_status 不是 pass_all"] += 1
            else:
                pool.append(r)
    return pool, stats, lacking, held


def runnable_anyway(row, feats):
    """一条被挂起的模板，除了挂起这一项之外，其余筛选条件这台机器是否都满足（记在 gen_info.json 里，供以后挑实验对象）。"""
    s = row["semantics"]
    return (s["min_el"] == "EL0" and row["xml_file"] is not None and features_satisfied(row, feats)[0]
            and not (s["is_branch"] or s["is_system"] or s["uses_sve"] or s["uses_sme"])
            and row["validation"]["llvm_status"] == "pass_all")


def cpu_name(variant):
    """一种 CPU 的型号名（只用于显示）：按 (implementer, part) 查表；对不上用 /proc/cpuinfo 的型号名，再不行写“未知型号”。"""
    def num(k):
        return int(variant[k] or "0", 16)
    impl, part = num("implementer"), num("part")
    name = (ARM_PART_NAMES.get(part) if impl == 0x41 else OTHER_PART_NAMES.get((impl, part))) \
        or variant.get("model_name") or "未知型号"
    return "%s（%s, part %s, r%dp%d）" % (name, IMPLEMENTER_NAMES.get(impl, "implementer %s" % variant["implementer"]),
                                        variant["part"], num("variant"), num("revision"))


def load_derive():
    """按路径载入 probe/derive_features.py：探针只采集，特性判定在它里面做。"""
    spec = importlib.util.spec_from_file_location("derive_features", os.path.join(EL0_MVP_DIR, "probe", "derive_features.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def profile_key(probe):
    """这台机器在 hardware_profiles.json 里的键：真机是 machine_id；在 QEMU 里跑的是 machine_id@CPU 型号。"""
    machine_id = probe.get("machine_id")
    emu = probe.get("emulator")
    if not machine_id or machine_id == "unknown":
        sys.exit("探针输出里没有 machine_id：请用 --machine 给出机器代号（探针要带 --machine-id 运行）")
    if emu and emu.get("cpu_model"):
        return "%s@%s" % (machine_id, emu["cpu_model"])
    return machine_id


def midr_variant(midr_hex):
    """MIDR 的十六进制文字 → 与 /proc/cpuinfo 的写法相同的一组字段（implementer / variant / part / revision）。"""
    m = int(midr_hex, 16)
    return {"implementer": "0x%02x" % ((m >> 24) & 0xFF), "variant": "0x%x" % ((m >> 20) & 0xF),
            "part": "0x%x" % ((m >> 4) & 0xFFF), "revision": str(m & 0xF)}


def core_name(group):
    """一种核的型号名（只用于显示）。按 MIDR 认；没有 MIDR 时按 /proc/cpuinfo 的 implementer / part 认。"""
    if group.get("midr_el1"):
        v = midr_variant(group["midr_el1"])
        v["model_name"] = group.get("model_name") or ""
        return cpu_name(v)
    return cpu_name(dict((k, group.get(k) or "0x0") for k in ("implementer", "variant", "part", "revision", "model_name")))


def check_catalog(rows, feats):
    """库里引用到、但规则表里没有的 FEAT_*：这些特性一律按不支持处理，必须列出来。"""
    known = set(feats["supported"]) | set(feats["unsupported"]) | set(feats["unknown"])
    return sorted({f for r in rows for f in r["required_features"]} - known)


def build_entry(probe, rows, rules, df, sem):
    """由新版探针输出（schema_version 2）构造这台机器在 hardware_profiles.json 里的条目。特性判定用 derive_features.py，
    暂存队列与访存语义取自 sidecar sem。"""
    if probe.get("schema_version") != 2:
        sys.exit("%s 的探针输出是旧版（schema_version %s）：新版探针只采集原始读数，判定在离线推导里做，"
                 "请用新的 probe/probe_hw.c 重跑探针" % (probe.get("machine_id"), probe.get("schema_version")))
    derived = df.derive(probe, rules)
    feats = derived["isa_features"]
    supported = set(feats["supported"])
    pool, stats, lacking, held = select_pool(rows, supported, sem)
    variants = probe["cpu"]["variants"]
    emu = probe.get("emulator")
    topo = probe["cpu_topology"]
    groups = [OrderedDict([("cpus", g["cpus"]), ("midr_el1", g["midr_el1"]), ("name", core_name(g)),
                           ("model_name", g.get("model_name") or None)]) for g in topo["groups"]]
    names = " / ".join(dict.fromkeys(g["name"] for g in groups)) or " / ".join(cpu_name(v) for v in variants) or "未知"
    if emu:
        names = "%s，-cpu %s：%s" % ((emu.get("tool") or "QEMU").split()[0], emu.get("cpu_model"), names)
    return OrderedDict([
        ("machine_id", probe["machine_id"]),
        ("kind", "emulator" if emu else "machine"),
        ("emulator", OrderedDict([("cpu_model", emu.get("cpu_model")), ("tool", emu.get("tool") or None)]) if emu else None),
        ("probed_at", probe["probed_at"]),
        ("kernel", "%s %s %s" % (probe["kernel"]["sysname"], probe["kernel"]["release"], probe["kernel"]["machine"])),
        ("board", (probe.get("kernel") or {}).get("board")),
        ("cpu", OrderedDict([("ncpu", probe["cpu"]["ncpu"]), ("name", names), ("variants", variants)])),
        ("topology", OrderedDict([("source", topo["source"]), ("present_cpus", topo["present_cpus"]),
                                  ("affinity_at_probe", topo["affinity"]), ("groups", groups)])),
        ("features_line", probe["cpu"]["features_line"]),
        ("hwcap", OrderedDict((k, v) for k, v in probe["hwcap"].items() if k.startswith("AT_"))),
        ("hwcap_bits", df.Readings(probe).hwcap_set_names(rules)),
        ("id_registers", OrderedDict((s["name"], s["value"]) for s in probe["raw_id_regs"] if s["name"])),
        ("id_slot_summary", probe["id_slot_summary"]),
        ("rule_sources", OrderedDict([("spec", rules["_sources"]["spec"]), ("linux_commit", rules["_sources"]["linux_commit"]),
                                      ("table", "probe/feat_rules.json")])),
        ("feats", feats["supported"]),
        ("feats_absent", feats["unsupported"]),
        ("feats_unknown", feats["unknown"]),
        ("feats_id_only", feats["id_only"]),
        ("feats_hwcap_only", feats["hwcap_only"]),
        ("feats_mismatch", feats["mismatch"]),
        ("feats_not_in_probe_rules", check_catalog(rows, feats)),
        ("behavior_traits", derived["behavior_traits"]),
        ("mvp", OrderedDict([
            ("pool_templates", len(pool)),
            # 暂存队列：整族挂起的特性各挂了多少条模板，其中这台机器本来能跑（其余筛选条件都满足）的有多少条
            ("suspended", OrderedDict((g, OrderedDict([
                ("family", info["family"]), ("templates", held[g]),
                ("runnable_here", sum(1 for r in rows if suspended_by(r, sem) == g and runnable_anyway(r, supported)))]))
                for g, info in sem.suspend_groups().items())),
            ("excluded", stats),
            ("blocked_by_missing_feature", lacking.most_common()),
        ])),
    ])


def md_cell(text):
    """Markdown 表格单元格：| 转义成 \\|。"""
    return str(text).replace("|", "\\|").replace("\n", " ")


def feat_list_md(names, limit=200):
    return "、".join("`%s`" % n for n in names[:limit]) + ("…" if len(names) > limit else "") if names else "无"


def render_md(profiles, rules, suspend_groups):
    """hardware_profiles.md 的人读版本。寄存器只列规则用到的；全部槽位的原值在 hardware_profiles.json 的 id_registers 里。"""
    shown = sorted({c["reg"] for r in rules["isa_features"] for c in r["conds"]} |
                   {c["reg"] for h in rules["hwcap_bits"] for c in h["conds"]})
    def view(e):
        """旧版档案条目（没有 topology 等字段）也能渲染：逐台刷新时新旧条目会混存一段时间。只补这份副本，不动档案。"""
        v = OrderedDict(e)
        v.setdefault("topology", OrderedDict([("source", "旧版档案条目"), ("present_cpus", "?"), ("affinity_at_probe", "?"), ("groups", [])]))
        v.setdefault("hwcap", OrderedDict())
        v.setdefault("id_slot_summary", OrderedDict([("slots", 0), ("readable", len(v.get("id_registers", {}))), ("sigill", 0)]))
        return v
    profiles = OrderedDict((k, view(e)) for k, e in profiles.items())        # 下面只读这份补全过的副本
    real = OrderedDict((k, e) for k, e in profiles.items() if e.get("kind") != "emulator")
    emus = OrderedDict((k, e) for k, e in profiles.items() if e.get("kind") == "emulator")
    traits = list(OrderedDict.fromkeys(t for e in profiles.values() for t in e.get("behavior_traits", {})))
    L = ["# 多机硬件特性汇总", "",
         "由 `gen/gen_single.py profile` 维护：真机以 `machine_id` 为键，QEMU 以 `machine_id@CPU 型号` 为键；已有的原地替换，新的追加在最后。", "",
         "- 探针（`probe/probe_hw.c`）**只采集**：Feature ID 空间 64 个槽位的原始值（Op0=3, Op1=0, CRn=0，CRm 与 Op2 各 0–7）、"
         "HWCAP 原始值、每个核的 MIDR_EL1。读不到的槽位记 `sigill`，不报错退出。",
         "- **支持的 FEAT_* 列表**是离线推导（`probe/derive_features.py`）按声明式规则表 `probe/feat_rules.json` 得出的结论，"
         "用两个来源交叉验证：规范里该特性的 ID 寄存器定义式，以及内核的 HWCAP 位。规则表由 `probe/gen_feat_rules.py` 从 "
         "Arm 机读规范和 Linux 内核文档生成；规则变了不用重新编译、分发探针。",
         "- **行为特性**不决定指令在不在，但改变已有指令的行为（如 `FEAT_LSE2` 改变独占/原子访存的对齐检查）；对拍工具按它给机器分两侧。",
         "- **筛出的 MVP 可用指令数**是按任务书的筛选条件从 `a64_templates_v1.jsonl` 的 4429 条模板里筛出的条数："
         "`min_el == EL0`、有 XML 页面、特性满足、排除分支/系统/SVE/SME、`llvm_status == pass_all`。",
         "- **暂存队列**：suspend_group 不是空的模板（挂起集合记在 sidecar `data/instruction_semantics_v1.jsonl` 里，现在是 %s）"
         "在筛选的第一步就挑出来，不进指令池，也不计入“排除”。队列的原因、依据和什么时候拿回来，见 `README.md`“问题队列”一节。"
         % "、".join("`%s`（%s）" % (g, info["family"]) for g, info in suspend_groups.items()),
         "- 规则来源：Arm 机读规范 %s，Linux 提交 %s；规则表共 %d 条 isa_features 规则、%d 条 behavior_traits 规则。"
         % (rules["_sources"]["spec"], rules["_sources"]["linux_commit"][:12], len(rules["isa_features"]), len(rules["behavior_traits"])),
         "", "## 行为特性", ""]
    if traits:
        L += ["| 键 | " + " | ".join("`%s`" % t for t in traits) + " |", "|---|" + "---|" * len(traits)]
        for k, e in profiles.items():
            L.append("| `%s` | %s |" % (k, " | ".join(
                {True: "**有**", False: "没有", None: "无法判定"}[e["behavior_traits"][t]["value"]] if t in e.get("behavior_traits", {}) else "—"
                for t in traits)))
        L += ["", "Arm 依据：", ""]
        for t in traits:
            r = next(x for x in rules["behavior_traits"] if x["name"] == t)
            L.append("- `%s`：%s。%s" % (t, r["affects"], r["ref"]))
    for title, group in (("真机", real), ("QEMU（参考模型）", emus)):
        if not group:
            continue
        L += ["", "## %s：总览" % title, "",
              "| 键 | CPU 信息 | 核类型（CPU 编号） | 内核 | 支持的 FEAT_* 列表 | 筛出的 MVP 可用指令数 |",
              "|---|---|---|---|---|---:|"]
        for k, e in group.items():
            cores = "；".join("%s（CPU %s）" % (g["name"], g["cpus"]) for g in e["topology"]["groups"]) or "读不到"
            L.append("| `%s` | %s，%d 核 | %s | %s | %s（%d 个） | %d |" % (
                k, md_cell(e["cpu"]["name"]), e["cpu"]["ncpu"], md_cell(cores), md_cell(e["kernel"]),
                md_cell("、".join(e["feats"])), len(e["feats"]), e["mvp"]["pool_templates"]))
        if group is emus:
            L += ["", "QEMU 的“内核”一栏是宿主机的（用户态模式把 uname 原样透传）；`/proc/cpuinfo` 是 QEMU 自己仿出来的，不代表宿主机 CPU。"]
    for k, e in profiles.items():
        head = "QEMU `-cpu %s`（%s）" % (e["emulator"]["cpu_model"], e["emulator"]["tool"] or "工具版本没记") \
            if e.get("kind") == "emulator" else "真机"
        L += ["", "## `%s`" % k, "",
              "- %s；探测时间：%s；内核：%s；机型：%s" % (head, e["probed_at"], e["kernel"], e.get("board") or "读不到"),
              "- `/proc/cpuinfo` 的 Features 行：`%s`" % e["features_line"],
              "- 核拓扑（来源 %s）：CPU %s，%d 种核；探测时允许运行在 CPU %s" % (
                  e["topology"]["source"], e["topology"]["present_cpus"], len(e["topology"]["groups"]),
                  e["topology"]["affinity_at_probe"])]
        L += ["  - %s：CPU %s，MIDR_EL1 `%s`" % (g["name"], g["cpus"], g["midr_el1"] or "读不到") for g in e["topology"]["groups"]]
        raw = "、".join("`%s = %s`" % (n, v) for n, v in e["hwcap"].items() if v is not None)
        L += ["- HWCAP 原始值：%s；置位的位：%s" % (raw or "旧版档案条目没有记录", "、".join(e["hwcap_bits"]) or "无")]
        for t, tr in e.get("behavior_traits", {}).items():
            L.append("- 行为特性 `%s`：%s（%s）" % (t, {True: "**有**", False: "没有", None: "无法判定"}[tr["value"]], tr["evidence"]))
        L += ["- **支持的 FEAT_*（%d 个）**：%s" % (len(e["feats"]), feat_list_md(e["feats"])),
              "- 不支持（%d 个）：%s" % (len(e["feats_absent"]), feat_list_md(e["feats_absent"])),
              "- 无法判定（%d 个，按不支持处理）：%s" % (len(e["feats_unknown"]), feat_list_md(e["feats_unknown"]))]
        for key, title in (("feats_id_only", "只有 ID 寄存器说有、内核 HWCAP 没有声明"),
                           ("feats_hwcap_only", "只有 HWCAP 能判定"),
                           ("feats_mismatch", "ID 寄存器与 HWCAP 结论矛盾（按不支持处理）"),
                           ("feats_not_in_probe_rules", "库里用到、但规则表没有收录的特性")):
            if e.get(key):
                L.append("- %s：%s" % (title, feat_list_md(e[key])))
        s = e["id_slot_summary"]
        if s["slots"]:
            L += ["- Feature ID 槽位：共 %d 个，读到 %d 个，读不到（SIGILL）%d 个%s。规则用到的寄存器（EL0 直接读取；"
                      "读到的全部槽位见 hardware_profiles.json 的 id_registers）：" % (
                      s["slots"], s["readable"], s["sigill"], "，内核不许读（no_cpuid）%d 个" % s["no_cpuid"] if s.get("no_cpuid") else "")]
        else:
            L += ["- ID 寄存器（EL0 直接读取，旧版探针只读规则用到的这些）："]
        L += ["", "| 寄存器 | 值 |", "|---|---|"]
        L += ["| `%s` | `%s` |" % (r, e["id_registers"][r]) for r in shown if r in e["id_registers"]]
        L += ["", "- MVP 指令池筛选：", "", "| 项目 | 条数 |", "|---|---:|"]
        for f, st in e["mvp"].get("suspended", {}).items():
            L.append("| 暂存（%s）：`%s` | %d |" % (st["family"], f, st["templates"]))
        L += ["| 排除：%s | %d |" % (k2, v) for k2, v in e["mvp"]["excluded"].items()]
        L.append("| **筛出（可用）** | **%d** |" % e["mvp"]["pool_templates"])
        runnable = "、".join("`%s` %d 条" % (f, st["runnable_here"]) for f, st in e["mvp"].get("suspended", {}).items() if st["runnable_here"])
        if runnable:
            L += ["", "  暂存队列里这台机器本来能跑的模板：" + runnable]
        if e["mvp"]["blocked_by_missing_feature"]:
            L += ["", "  因缺少特性而排除的模板数：" + "、".join("`%s` %d" % (name, n) for name, n in e["mvp"]["blocked_by_missing_feature"][:12])]
        L.append("")
    return "\n".join(L)


def cmd_profile(args):
    with open(args.probe, "r", encoding="utf-8") as f:
        probe = json.load(f, object_pairs_hook=OrderedDict)
    df = load_derive()                                      # 特性判定不在探针里，在这里按规则表离线推导
    rules = df.load_rules(args.rules)
    sem = load_semantics(args.semantics)                    # 暂存队列与访存语义来自 sidecar
    key = args.machine or profile_key(probe)
    rows = load_templates(args.templates)
    entry = build_entry(probe, rows, rules, df, sem)

    path = args.profiles
    profiles, meta = OrderedDict(), OrderedDict()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f, object_pairs_hook=OrderedDict)
        profiles = OrderedDict((k, v) for k, v in raw.items() if not k.startswith("_"))
        meta = OrderedDict((k, v) for k, v in raw.items() if k.startswith("_"))
    meta["_schema"] = 2
    meta["_note"] = "真机以 machine_id 为键，QEMU 以 machine_id@CPU 型号 为键；下划线开头的是说明性字段。由 gen/gen_single.py profile 维护，请勿手改。"
    existed = key in profiles
    profiles[key] = entry                                   # 已有的机器原地替换，新机器追加在最后
    md_text = render_md(profiles, rules, sem.suspend_groups())   # 两个文件的内容都先算好，再一起落盘，避免只写成一半
    with open(path, "w", encoding="utf-8") as f:
        json.dump(OrderedDict(list(meta.items()) + list(profiles.items())), f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(args.profiles_md, "w", encoding="utf-8") as f:
        f.write(md_text)

    print("%s %s：%s" % ("已更新" if existed else "已追加", key, path))
    print("  CPU：%s（%d 核）" % (entry["cpu"]["name"], entry["cpu"]["ncpu"]))
    print("  核拓扑（来源 %s）：%s；探测时允许运行在 CPU %s" % (
        entry["topology"]["source"], "；".join("%s → CPU %s" % (g["name"], g["cpus"]) for g in entry["topology"]["groups"]),
        entry["topology"]["affinity_at_probe"]))
    print("  Feature ID 槽位：读到 %d 个，读不到 %d 个；HWCAP 原始值：%s" % (
        entry["id_slot_summary"]["readable"], entry["id_slot_summary"]["sigill"],
        "、".join("%s=%s" % (n, v) for n, v in entry["hwcap"].items() if v is not None)))
    print("  支持的 FEAT_* %d 个：%s" % (len(entry["feats"]), "、".join(entry["feats"])))
    print("  无法判定 %d 个：%s" % (len(entry["feats_unknown"]), "、".join(entry["feats_unknown"])))
    print("  行为特性：%s" % "、".join("%s=%s" % (t, {True: "有", False: "没有", None: "?"}[tr["value"]])
                                   for t, tr in entry["behavior_traits"].items()))
    for key in ("feats_id_only", "feats_hwcap_only", "feats_mismatch", "feats_not_in_probe_rules"):
        if entry[key]:
            print("  注意 %s：%s" % (key, "、".join(entry[key])))
    suspended = "、".join("%s %d 条（这台机器本来能跑 %d 条）" % (f, s["templates"], s["runnable_here"])
                          for f, s in entry["mvp"]["suspended"].items() if s["templates"])
    print("  MVP 指令池：筛出 %d 条；暂存 %s；排除 %s" % (entry["mvp"]["pool_templates"], suspended or "无",
                                          "，".join("%s %d" % kv for kv in entry["mvp"]["excluded"].items())))
    return 0
# ---------------------------------------------------------------- 子命令 gen：实例化成单指令用例

MASK64 = (1 << 64) - 1
NOP_WORD = 0xD503201F
LLVM_FLAGS = ["--disassemble", "--triple=aarch64", "--mattr=+all"]

# 取值策略
BASE_OFFSET = 0x8000           # 基址寄存器指向沙箱正中：离两头各 32KB
SP_OFFSET = 0xC000             # SP 指向沙箱后四分之一处，16 字节对齐
INDEX_RANGE = 256              # 变址寄存器取 −256 … +256
ZR_PROB = 0.125                # 其余通用寄存器操作数取 31 号（零寄存器）的概率
SIGNED_OFFSET_WIDTHS = (7, 9)  # 7 位（LDP/STP）与 9 位（LDUR 等）的偏移是补码，12 位的是比例无符号数
SMALL_OFFSETS = (0, 1, 2, 3, 4, 7, 8, 12, 15, 16, 24, 31, 32, 48, 63, 64, 96, 127, 128, 192, 255, 256, 384, 511, 512)
NEG_OFFSETS = (-1, -2, -3, -4, -8, -16, -32, -64, -128, -256, -512)
MAX_TRIES = 200                # 每个样本最多试多少个候选编码

# 地址必须自然对齐的访存指令不在代码里列名单：看 sidecar 里这条模板的 align_strict（mem_class 是 atomic / exclusive / acq_rel
# 的才是）。依据是规范 shared_pseudocode 的 AArch64_UnalignedAccessFaults()：独占（exclusive）和原子（atomicop）访问在没有 FEAT_LSE2、
# 或者跨出单个原子性粒度时报；acquire / release（acqsc、acqpc、relsc）访问在 SCTLR_ELx.nAA == 0 且跨出 16 字节块时报（Linux 不动 nAA）；
# rcw、ls64 不对齐就报。基址固定在 16 字节对齐的地址上，所以偏移和变址都取访问大小的整数倍，地址就对齐了。
# 模板库的 is_atomic 只标了独占和原子，没标 acquire / release（LDAR、STLR、LDAPUR 都是 False），所以不能只靠它。

# 通用寄存器的边界值：0、1、2、32 位与 64 位的有符号极值、各种位宽的全 1、单个高位
GPR_SPECIALS = (
    0, 1, 2, 3, 0xFF, 0x100, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x7FFFFFFE, 0x80000000, 0x80000001, 0xFFFFFFFF,
    0x100000000, 0xFFFFFFFF00000000, 0x7FFFFFFFFFFFFFFF, 0x7FFFFFFFFFFFFFFE, 0x8000000000000000, 0x8000000000000001,
    MASK64, MASK64 - 1, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 1 << 52, 1 << 62, 1 << 63, (1 << 63) - 1,
)

# 地址空间布局：与 common/testcase.h / testcase.py 是同一组数字，load_testcase() 载入后核对
SANDBOX_ADDR = 0x10000000
CODE_PAGE_SIZE = 0x1000
CODE_TEST_OFFSET = 8


def fp_specials(exp_bits, frac_bits):
    """按 IEEE 754 的位域拼出一组特殊值的位模式：±最小非规格化数、±最小规格化数、±0.5、±1、±2、±∞、
    ±qNaN、±sNaN、全 1。半精度、单精度、双精度共用这一段，避免手写十六进制常量出错。"""
    sign = 1 << (exp_bits + frac_bits)
    inf = ((1 << exp_bits) - 1) << frac_bits
    one = ((1 << (exp_bits - 1)) - 1) << frac_bits
    pos = [0, 1, 1 << frac_bits, one >> 1, one, one << 1, inf - 1, inf, inf | (1 << (frac_bits - 1)),
           inf | (1 << (frac_bits - 1)) | 1, sign - 1]
    return pos + [v | sign for v in pos if v]


# 向量寄存器按 lane 宽度填的特殊值：8 位是整数边界值，16 / 32 / 64 位是浮点特殊值
LANE_SPECIALS = {8: [0, 1, 2, 0x40, 0x7F, 0x80, 0x81, 0xC0, 0xFF, 0x55, 0xAA],
                 16: fp_specials(5, 10), 32: fp_specials(8, 23), 64: fp_specials(11, 52)}


def load_testcase():
    """按路径载入 common/testcase.py（用 -I 运行时脚本目录不在 sys.path 里）。"""
    spec = importlib.util.spec_from_file_location("testcase", os.path.join(EL0_MVP_DIR, "common", "testcase.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in ("SANDBOX_ADDR", "CODE_PAGE_SIZE", "CODE_TEST_OFFSET"):
        assert getattr(mod, name) == globals()[name], "gen_single.py 与 testcase.py 的 %s 不一致" % name
    return mod


def scatter(pos, value):
    """把 value 的第 i 位放到 32 位字的第 pos[i] 位上。"""
    return sum(1 << b for i, b in enumerate(pos) if value >> i & 1)


def field_of(word, b):
    return (word >> b["start"]) & ((1 << b["width"]) - 1)


def gpr_value(rng):
    """通用寄存器的初始值：一半取边界值，一半随机（完全随机 64 位 / 32 位 / 小整数）。"""
    if rng.random() < 0.5:
        return rng.choice(GPR_SPECIALS)
    k = rng.random()
    return rng.getrandbits(64) if k < 0.4 else rng.getrandbits(32) if k < 0.75 else rng.getrandbits(8)


def vec_value(rng):
    """向量寄存器的初始值：七成按某种 lane 宽度（8 / 16 / 32 / 64 位）填特殊值，三成完全随机。
    返回 (低 64 位, 高 64 位)。"""
    if rng.random() < 0.3:
        return rng.getrandbits(64), rng.getrandbits(64)
    bits = rng.choice((8, 16, 32, 64))
    val = 0
    for i in range(128 // bits):
        lane = rng.choice(LANE_SPECIALS[bits]) if rng.random() < 0.8 else rng.getrandbits(bits)
        val |= lane << (i * bits)
    return val & MASK64, val >> 64


class Instantiator:
    """一条模板的实例化器。

    出发点是 fixed | soft_value，位域一律按 (start, width) 定位。自由位分三类取值：
      · 约束位：field_constraints（以及 feature_logic == "expr" 时代入本机特性后的 feature_ast）引用到的位，
        先穷举出全部合法取值，每次从中选一个；
      · 寄存器位域：取寄存器编号，同一个候选里各操作数尽量用不同的寄存器；
      · 其余（立即数、配置位）：访存模板里的地址偏移取小值，PC 相对的 label 指向可读的代码页，
        其余在边界值与随机值之间取。
    """

    def __init__(self, row, feats, sem):
        enc = row["encoding"]
        self.row = row
        self.problem = None                      # 不为 None 表示这条模板无法实例化，原因写在这里
        self.fixed = int(enc["fixed"], 16) | (int(enc["soft_value"], 16) & int(enc["soft_mask"], 16))
        self.locked = int(enc["mask"], 16) | int(enc["soft_mask"], 16)
        self.base = int(enc["fixed"], 16) | int(enc["soft_value"], 16)
        self.free = FULL & ~self.locked
        self.fields = row["bitfields"]
        self.has_base = any(b["is_mem_base"] for b in self.fields)
        self.is_label = "<label>" in row["asm_template"]
        # 地址必须对齐的访存（独占、原子、acquire-release，sidecar 里 align_strict 为真）：偏移和变址都取访问大小的整数倍。
        # 访问大小判不出（access_bytes 为 null）时按最严的 16 字节
        self.align = 1
        if sem.align_strict(row["uid"]):
            size = (sem.of(row["uid"]) or {}).get("access_bytes")
            self.align = size if isinstance(size, int) and size > 0 else 16

        # 约束：每项是 (该约束用到的位域区间, AST)。区间是模板里记下的 (start, width)，不按名字去猜
        self.cons = [(c["ranges"], c["ast"]) for c in row["field_constraints"]]
        if row["feature_logic"] == "expr":      # 混有位域取值的特性条件：代入本机特性之后也当成约束
            named = {}
            for b in self.fields:
                named.setdefault(b["name"], []).append((b["start"], b["width"]))
            named = {n: {"start": p[0][0], "width": p[0][1]} for n, p in named.items() if len(p) == 1}
            self.cons += [(named, with_features(src["ast"], feats)) for src in row["feature_ast"]]

        # 自检：位域互不重叠、都落在自由位里，合起来正好铺满自由位
        covered = 0
        for b in self.fields:
            m = ((1 << b["width"]) - 1) << b["start"]
            if covered & m or m & ~self.free:
                self.problem = "位域重叠，或者落在固定位上"
            covered |= m
        if not self.problem and covered != self.free:
            self.problem = "位域没有铺满自由位"

        # 约束位、它们的全部合法取值，以及哪些位域的取值已经由约束定死
        e_mask = 0
        for ranges, _ in self.cons:
            for r in ranges.values():
                e_mask |= ((1 << r["width"]) - 1) << r["start"]
        self.e_pos = [b for b in range(32) if e_mask >> b & 1]
        self.set_idx = [i for i, b in enumerate(self.fields) if (e_mask >> b["start"]) & ((1 << b["width"]) - 1)]
        self.var_idx = [i for i in range(len(self.fields)) if i not in self.set_idx]
        self.legal_e, self.space = [], 0
        if not self.problem and len(self.e_pos) <= 20:
            for v in range(1 << len(self.e_pos)):
                w = self.base | scatter(self.e_pos, v)
                try:
                    if all(eval_field_expr(ast, w, ranges) for ranges, ast in self.cons):
                        self.legal_e.append(v)
                except Unsupported as exc:
                    self.problem = "约束表达式无法求值：%s" % exc
                    break
            if not self.problem and not self.legal_e:
                self.problem = "没有满足全部约束的位域取值"
            self.space = len(self.legal_e) << (bin(self.free).count("1") - len(self.e_pos))

    def compliant(self, word):
        """编码是否严格合规：固定位、软固定位、全部约束。"""
        if word & self.locked != self.fixed:
            return False
        try:
            return all(eval_field_expr(ast, word, ranges) for ranges, ast in self.cons)
        except Unsupported:
            return False

    def imm_value(self, b, rng):
        width = b["width"]
        if self.is_label and width == 19:        # PC 相对的 label：让地址落进可读的代码页（指令地址 = 代码页 + 8）
            return rng.randint(-(CODE_TEST_OFFSET // 4), (CODE_PAGE_SIZE - CODE_TEST_OFFSET) // 4 - 1)
        if self.has_base and width >= 7:         # 访存偏移：取小值，让地址留在沙箱里；要求对齐的访存只取访问大小的整数倍
            if width in SIGNED_OFFSET_WIDTHS and rng.random() < 0.3:
                lo = -(1 << (width - 1))
                return rng.choice([v for v in NEG_OFFSETS if v >= lo and v % self.align == 0])
            hi = (1 << width) - 1 if width not in SIGNED_OFFSET_WIDTHS else (1 << (width - 1)) - 1
            return rng.choice([v for v in SMALL_OFFSETS if v <= hi and v % self.align == 0])
        top = (1 << width) - 1
        if rng.random() < 0.5:
            return rng.choice(sorted({0, 1, 2, top, top - 1, 1 << (width - 1), (1 << (width - 1)) - 1}))
        return rng.getrandbits(width)

    def candidate(self, rng, exclude=()):
        """生成一个满足本模板全部约束的候选编码，尽量避开 exclude 里的编码。"""
        word = self.base
        for _ in range(200):
            word = self.base | scatter(self.e_pos, rng.choice(self.legal_e))
            # 取值已经由约束定死的通用寄存器编号：其余操作数不再和它们撞号
            used = {field_of(word, self.fields[i]) for i in self.set_idx if self.fields[i]["kind"] == "reg_gpr"}
            nums = [n for n in rng.sample(range(31), 31) if n not in used]
            simd = {}
            for i in self.var_idx:
                b = self.fields[i]
                if b["kind"] == "reg_gpr":
                    v = nums.pop() if nums else rng.randrange(31)
                    if not b["is_mem_base"] and not b["is_mem_index"] and rng.random() < ZR_PROB:
                        v = 31                     # 零寄存器（个别指令是 SP）
                elif b["kind"] == "reg_simd":
                    order = simd.setdefault(b["reg_max"], rng.sample(range(b["reg_max"] + 1), b["reg_max"] + 1))
                    v = order.pop() if order else rng.randrange(b["reg_max"] + 1)
                elif b["kind"] == "imm":
                    v = self.imm_value(b, rng)
                else:
                    v = rng.getrandbits(b["width"])
                word |= (v & ((1 << b["width"]) - 1)) << b["start"]
            if word not in exclude:
                break
        return word

    def state(self, word, rng):
        """初始通用寄存器与向量寄存器。编码里出现的通用寄存器操作数按用途取值：基址寄存器 = 沙箱 + 0x8000，
        变址寄存器 = −256 … +256（要求对齐的访存只取访问大小的整数倍），其余寄存器是边界值与随机值的混合。返回 (init_x, init_v)。"""
        init_x = [gpr_value(rng) for _ in range(31)]
        init_v = [vec_value(rng) for _ in range(32)]
        for b in self.fields:
            if b["kind"] != "reg_gpr":
                continue
            num = field_of(word, b)
            if num == 31:
                continue                         # 31 号不占位置：读作零寄存器或当前 SP，写入被丢弃或落在 SP 上
            if b["is_mem_base"]:
                init_x[num] = SANDBOX_ADDR + BASE_OFFSET
            elif b["is_mem_index"]:
                span = INDEX_RANGE // self.align      # 按访问大小取整数倍之后仍在 −256 … +256 里
                init_x[num] = (rng.randint(-span, span) * self.align) & MASK64
        return init_x, init_v


def bytes_line(word):
    return "0x%02x 0x%02x 0x%02x 0x%02x" % (word & 255, word >> 8 & 255, word >> 16 & 255, word >> 24 & 255)


def llvm_disassemble(words, cmd):
    """批量交给 llvm-mc 反汇编。返回与 words 等长的列表：解码不出的编码是 None，其余是反汇编文本。
    每个编码后面跟一条 NOP 作标记：解码不出的编码不产生输出行，要靠标记行对齐。"""
    out = []
    for off in range(0, len(words), 4000):
        chunk = words[off:off + 4000]
        lines = []
        for w in chunk:
            lines += [bytes_line(w), bytes_line(NOP_WORD)]
        proc = subprocess.run(cmd, input="\n".join(lines) + "\n", capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError("llvm-mc 退出码 %d：%s" % (proc.returncode, proc.stderr[:300]))
        printed = [line.strip() for line in proc.stdout.splitlines()]
        k = 0
        for w in chunk:
            text = None
            if w == NOP_WORD:                    # 这条编码本身就是 NOP：它自己那一行也是 nop
                text, k = "nop", k + 1
            while k < len(printed) and printed[k] != "nop":
                text, k = printed[k], k + 1
            if k >= len(printed):
                raise RuntimeError("llvm-mc 的输出与输入没有对齐")
            k += 1                              # 跳过标记行
            out.append(text)
    return out


# “形状”比较用的正则：模板一侧（T_REG）与 llvm-mc 输出一侧（L_REG）各一套
T_REG = re.compile(r"(?<![A-Za-z])([BHQSD])<([a-z])>|<([BHQSDV])[a-z]?\d*(?:\+\d+)?>(?:\.(\d*[BHSD]))?")
L_REG = re.compile(r"v\d+\.\d*[bhsd](?:\s*-\s*v\d+\.\d*[bhsd])?|(?<![a-z0-9.])([bhsdq])\d+(?![a-z0-9.])")


def simd_regs_template(t):
    """模板里按出现顺序排列的 SIMD 寄存器操作数，每个记成 (写死的排布, 定宽标量的宽度字母)，没写死的是 None。
    认得出规范里的几种写法：<Vn>.16B、<Vn+1>.<T>、<Vm>.H[<index>]、<V><d>、<Dd>，以及定宽标量 D<d>、S<n>。"""
    out = []
    for m in T_REG.finditer(t):
        width, arrange = m.group(1) or m.group(3), m.group(4)
        out.append((arrange.lower() if arrange else None, width.lower() if width != "V" else None))
    return out


def simd_regs_llvm(ops):
    """llvm-mc 输出里按出现顺序排列的 SIMD 寄存器操作数，记法同上；v0.16b - v3.16b 这样的区间展开成 4 个。"""
    out = []
    for m in L_REG.finditer(ops):
        if m.group(1):
            out.append((None, m.group(1)))
        elif "-" in m.group(0):
            regs = re.findall(r"v(\d+)\.(\d*[bhsd])", m.group(0))
            out += [(regs[0][1], None)] * (int(regs[1][0]) - int(regs[0][0]) + 1)
        else:
            out.append((re.fullmatch(r"v\d+\.(\d*[bhsd])", m.group(0)).group(1), None))
    return out


def shape_matches(row, asm):
    """llvm-mc 解出来的文本是不是模板自己这个变体：助记符相同，并且两边按顺序对齐的 SIMD 寄存器操作数
    个数相同、模板里写死的排布和宽度在输出里也相同。模板里写成变量（<T>、<V>）的部分不参与比较。
    注意 <V><d>、<V><n> 里的小写字母是操作数角色（目的、源），不是寄存器宽度，所以不参与宽度比较。"""
    parts = asm.split("//")[0].split(None, 1)     # llvm-mc 的输出是“助记符 + 制表符 + 操作数”
    mnemonic, ops = parts[0], parts[1] if len(parts) > 1 else ""
    if mnemonic.lower() != row["mnemonic"].lower():
        return False
    want, got = simd_regs_template(row["asm_template"]), simd_regs_llvm(ops)
    return len(want) == len(got) and all((a is None or a == c) and (b is None or b == d)
                                         for (a, b), (c, d) in zip(want, got))


def resolve(items, llvm_cmd):
    """给每个样本项定下编码。没有 llvm-mc 时直接取第一个候选；有的话逐轮生成候选、批量解码：
    解码不出的，以及解出来不是本模板这个变体的，都重抽并各计各的次数。试满 MAX_TRIES 个仍不理想时，
    退而取“能解码但不是本变体”的候选，再不行取最后一个解码不出的候选（这两类都会如实记下来）。"""
    if llvm_cmd is None:
        for it in items:
            it.update(word=it["inst"].candidate(it["rng"], it.get("exclude") or ()), asm=None, shape=None)
        return
    for it in items:
        it.update(word=None, asm=None, shape=None, tries=0, reject_undecodable=0, reject_shape=0)
    pending = list(items)
    while pending:
        words = [it["inst"].candidate(it["rng"], it.get("exclude") or ()) for it in pending]
        for it, w, text in zip(pending, words, llvm_disassemble(words, llvm_cmd)):
            it["tries"] += 1
            if text is not None and shape_matches(it["row"], text):
                it.update(word=w, asm=text, shape=True)          # 理想候选：解码得出，而且就是本模板的变体
            else:
                it["reject_undecodable" if text is None else "reject_shape"] += 1
                if it["word"] is None or (text is not None and it["asm"] is None):   # 留档：能解码的优先于解码不出的
                    it.update(word=w, asm=text, shape=False)
        pending = [it for it in pending if not it["shape"] and it["tries"] < MAX_TRIES and it["inst"].space > 1]


def hex64(v):
    return "0x%016X" % v


def case_meta(case_id, it, mem_seed, init_nzcv):
    """cases_meta.jsonl 的一行：这条用例是谁、编码是什么、指令用到哪些寄存器及其初始值。"""
    m = OrderedDict([("case_id", case_id), ("kind", it["kind"]), ("mnemonic", it["mnemonic"]),
                     ("top_group", it["top_group"]), ("encoding", "0x%08X" % it["word"]), ("asm", it["asm"]),
                     ("shape_match", it["shape"])])
    if it["kind"] == "pool":
        m.update((k, it[k]) for k in ("uid", "sample", "required_features", "fields", "regs", "mem_base", "mem_index",
                                      "sem", "has_decode_undef"))
    m["mem_seed"], m["init_nzcv"] = hex64(mem_seed), "0x%08X" % init_nzcv
    return m


def build_cases(pool, feats, seed, llvm_cmd, tc, sem):
    """把指令池实例化成用例序列：第 0 条是显式的 UDF #0（负向测试），其后每条模板 1–2 个样本。
    返回 (cases.bin 的内容, cases_meta.jsonl 的各行, gen_info)。"""
    items = [OrderedDict(kind="negative", row=None, inst=None, idx=-1, sample=0, word=0x00000000, asm="udf #0",
                         shape=None, mnemonic="UDF", top_group="reserved")]
    insts, skipped = [], []
    for idx, row in enumerate(pool):
        inst = Instantiator(row, feats, sem)
        inst.idx = idx
        (insts if not inst.problem else skipped).append(inst)
    for sample in (0, 1):                        # 先全部解第 1 个样本，再解第 2 个（第 2 个避开第 1 个的编码）
        todo = []
        for inst in insts:
            if sample and inst.space < 2:
                continue                         # 只有一种合法编码的模板只取 1 个样本
            todo.append(OrderedDict(kind="pool", row=inst.row, inst=inst, idx=inst.idx, sample=sample,
                                    mnemonic=inst.row["mnemonic"], top_group=inst.row["top_group"],
                                    rng=random.Random("%d|%s|%d" % (seed, inst.row["uid"], sample))))
        if sample:
            first = {id(it["inst"]): it["word"] for it in items if it["kind"] == "pool" and it["sample"] == 0}
            for it in todo:
                it["exclude"] = (first[id(it["inst"])],)
        resolve(todo, llvm_cmd)
        items += todo
    items[1:] = sorted(items[1:], key=lambda it: (it["idx"], it["sample"]))

    # 不由编码决定的初始值（没被指令引用的寄存器、内存种子、NZCV）用单独的一条随机流
    fill = random.Random("%d|fill" % seed)
    blobs, metas, bad = [], [], []
    for case_id, it in enumerate(items):
        inst = it["inst"]
        if inst:
            init_x, init_v = inst.state(it["word"], fill)
            if not inst.compliant(it["word"]):
                bad.append(inst.row["uid"])
        else:
            init_x, init_v = [gpr_value(fill) for _ in range(31)], [vec_value(fill) for _ in range(32)]
        mem_seed, init_nzcv = fill.getrandbits(64), fill.getrandbits(4) << 28
        if inst:
            tsem = inst.row["semantics"]                # 模板库自己的粗粒度语义标记（不要与 sidecar 的 sem 重名）
            it["uid"], it["required_features"] = inst.row["uid"], inst.row["required_features"]
            it["has_decode_undef"] = tsem["has_decode_undef"]
            it["sem"] = OrderedDict((k, tsem[k]) for k in ("is_load", "is_store", "is_atomic", "has_writeback",
                                                           "touches_flags", "uses_fp_simd", "memory_access_bytes"))
            it["fields"] = OrderedDict(("%s@%d" % (b["name"], b["start"]), field_of(it["word"], b)) for b in inst.fields)
            regs, it["mem_base"], it["mem_index"] = OrderedDict(), OrderedDict(), OrderedDict()
            for b in inst.fields:
                num = field_of(it["word"], b)
                if b["kind"] == "reg_gpr" and num != 31:
                    regs["x%d" % num] = hex64(init_x[num])
                    if b["is_mem_base"]:
                        it["mem_base"]["x%d" % num] = hex64(init_x[num])
                    elif b["is_mem_index"]:
                        it["mem_index"]["x%d" % num] = hex64(init_x[num])
                elif b["kind"] == "reg_simd":
                    regs["v%d" % num] = "%016X%016X" % (init_v[num][1], init_v[num][0])
            it["regs"] = regs
        blobs.append(tc.pack_testcase(case_id, [it["word"]], init_x, tc.SANDBOX_ADDR + SP_OFFSET, init_v, mem_seed,
                                       init_nzcv=init_nzcv))
        metas.append(json.dumps(case_meta(case_id, it, mem_seed, init_nzcv), ensure_ascii=False))
    if bad:
        raise RuntimeError("这些模板的样本不满足模板自身的约束：%s" % "、".join(bad[:10]))

    pool_items = [it for it in items if it["kind"] == "pool"]
    info = OrderedDict([
        ("seed", seed),
        ("pool_templates", len(pool)),
        ("skipped_templates", [[i.row["uid"], i.problem] for i in skipped]),
        ("cases", len(items)),
        ("negative_cases", 1),
        ("pool_cases", len(pool_items)),
        ("single_sample_templates", sum(1 for i in insts if i.space < 2)),
        ("samples_per_template", "只有 1 个合法编码的模板取 1 个样本，其余取 2 个"),
        ("llvm", None),
        ("llvm_rejected", OrderedDict([
            ("undecodable", sum(it.get("reject_undecodable", 0) for it in pool_items)),
            ("shape_mismatch", sum(it.get("reject_shape", 0) for it in pool_items)),
            ("templates_hit_undecodable", len({it["uid"] for it in pool_items if it.get("reject_undecodable")})),
            # 逐模板记下抽到过“解码不出”的候选的次数：封板的模板库没把这些隐含条件写成约束
            ("undecodable_by_template", sorted(Counter(
                it["uid"] for it in pool_items for _ in range(it.get("reject_undecodable", 0))).items())),
        ])),
        ("fallback", OrderedDict([
            ("shape_mismatch", [[it["uid"], "0x%08X" % it["word"], it["asm"]] for it in pool_items
                                if it.get("shape") is False]),
            ("undecodable", [[it["uid"], "0x%08X" % it["word"]] for it in pool_items if it.get("asm") is None]),
        ])),
        ("init", OrderedDict([("fpcr", "0x%08X" % tc.INIT_FPCR), ("sp", hex64(tc.SANDBOX_ADDR + SP_OFFSET)),
                              ("mem_base", hex64(tc.SANDBOX_ADDR + BASE_OFFSET)),
                              ("index_range", [-INDEX_RANGE, INDEX_RANGE])])),
        # 对齐规则：指令池里有多少条地址必须对齐的访存模板，其中真正带偏移或变址、被规则改到的是哪些（哪些算“必须对齐”由 sidecar 定）
        ("alignment", OrderedDict([
            ("rule", "独占 / 原子 / acquire-release 访存（sidecar 的 align_strict）的偏移和变址取访问大小的整数倍"),
            ("strict_templates", sum(1 for r in pool if sem.align_strict(r["uid"]))),
            ("with_offset_or_index", sorted(r["uid"] for r in pool if sem.align_strict(r["uid"])
                                             and any(b["kind"] == "imm" or b["is_mem_index"] for b in r["bitfields"]))),
        ])),
    ])
    return blobs, metas, info


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def cmd_gen(args):
    tc = load_testcase()
    with open(args.profiles, "r", encoding="utf-8") as f:
        profiles = json.load(f, object_pairs_hook=OrderedDict)
    if args.machine not in profiles:
        sys.exit("hardware_profiles.json 里没有机器 %s：先运行 profile 子命令" % args.machine)
    feats = set(profiles[args.machine]["feats"])
    sem = load_semantics(args.semantics)
    rows = load_templates(args.templates)
    pool, stats, lacking, held = select_pool(rows, feats, sem)

    llvm_cmd = None
    if not args.no_llvm:
        exe = args.llvm_mc or shutil.which("llvm-mc")
        if exe:
            llvm_cmd = [exe] + LLVM_FLAGS
        else:
            print("警告：找不到 llvm-mc，候选编码不做解码核对（gen_info.json 里 llvm 记为 null）", file=sys.stderr)
    blobs, metas, info = build_cases(pool, feats, args.seed, llvm_cmd, tc, sem)
    if llvm_cmd:
        info["llvm"] = OrderedDict([
            ("cmd", " ".join(llvm_cmd)),
            ("version", subprocess.run([llvm_cmd[0], "--version"], capture_output=True, text=True).stdout.splitlines()[0]),
        ])
    info["machine"], info["templates"] = args.machine, os.path.abspath(args.templates)
    info["templates_sha256"] = sha256_of(args.templates)
    info["semantics"], info["semantics_sha256"] = os.path.abspath(args.semantics), sha256_of(args.semantics)
    # 暂存队列：这次挂起了哪些组（各多少条模板），以及其中这台机器本来能跑的具体是哪些模板（以后挑实验对象用）
    info["suspended"] = OrderedDict((g, OrderedDict([
        ("family", meta["family"]), ("templates", held[g]),
        ("runnable_here", [r["uid"] for r in rows if suspended_by(r, sem) == g and runnable_anyway(r, feats)])]))
        for g, meta in sem.suspend_groups().items() if held[g])

    out_dir = args.out_dir or os.path.join(EL0_MVP_DIR, "runs", args.machine)
    os.makedirs(out_dir, exist_ok=True)          # 三个文件的内容都先算好，再一起落盘
    with open(os.path.join(out_dir, "cases.bin"), "wb") as f:
        f.write(b"".join(blobs))
    with open(os.path.join(out_dir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join(metas) + "\n")
    with open(os.path.join(out_dir, "gen_info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("已写入 %s：%d 条用例（UDF #0 负向测试 1 条 + %d 条模板的 %d 个样本），每条 %d 字节"
          % (out_dir, info["cases"], info["pool_templates"], info["pool_cases"], tc.TESTCASE_SIZE))
    if info["skipped_templates"]:
        print("  无法实例化的模板 %d 条：%s" % (len(info["skipped_templates"]),
                                          "；".join("%s（%s）" % kv for kv in info["skipped_templates"][:5])))
    if llvm_cmd:
        r, fb = info["llvm_rejected"], info["fallback"]
        print("  解码核对：%s" % info["llvm"]["version"])
        print("  重抽：解码不出 %d 个候选（涉及 %d 条模板）；解出来不是本模板变体 %d 个候选"
              % (r["undecodable"], r["templates_hit_undecodable"], r["shape_mismatch"]))
        print("  退路：试满之后仍不是本变体的样本 %d 个，仍解码不出的样本 %d 个"
              % (len(fb["shape_mismatch"]), len(fb["undecodable"])))
    else:
        print("  没有做解码核对（未使用 llvm-mc）")
    print("  初始状态：FPCR=%s，SP=%s，基址寄存器=%s，变址寄存器取值 %d…%d"
          % (info["init"]["fpcr"], info["init"]["sp"], info["init"]["mem_base"], -INDEX_RANGE, INDEX_RANGE))
    if info["suspended"]:
        print("  暂存队列（不进指令池）：%s" % "；".join("%s %d 条，这台机器本来能跑 %d 条" % (f, s["templates"], len(s["runnable_here"]))
                                                       for f, s in info["suspended"].items()))
    print("  对齐规则：指令池里 %d 条独占 / 原子 / acquire-release 模板，带偏移或变址、按访问大小对齐的 %d 条"
          % (info["alignment"]["strict_templates"], len(info["alignment"]["with_offset_or_index"])))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile", help="把探针结果并入 machines/hardware_profiles.json / .md")
    p.add_argument("--machine", default=None,
                   help="档案里的键；不给就用探针输出里的（真机是 machine_id，QEMU 是 machine_id@CPU 型号）")
    p.add_argument("--probe", required=True, help="新版 probe_hw 输出的 JSON（schema_version 2）")
    p.add_argument("--rules", default=os.path.join(EL0_MVP_DIR, "probe", "feat_rules.json"), help="声明式规则表")
    p.add_argument("--semantics", default=SEMANTICS_PATH, help="指令行为语义 sidecar（暂存队列在这里）")
    p.add_argument("--templates", required=True, help="a64_templates_v1.jsonl（只读）")
    p.add_argument("--profiles", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json"))
    p.add_argument("--profiles-md", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.md"))
    p.set_defaults(func=cmd_profile)
    p = sub.add_parser("gen", help="筛选并实例化单指令用例，写出 runs/<machine_id>/cases.bin 等")
    p.add_argument("--machine", required=True, help="机器代号（machine_id）")
    p.add_argument("--templates", required=True, help="a64_templates_v1.jsonl（只读）")
    p.add_argument("--seed", type=int, default=20261211, help="随机种子；同一个种子生成同一批用例")
    p.add_argument("--profiles", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json"))
    p.add_argument("--semantics", default=SEMANTICS_PATH, help="指令行为语义 sidecar（暂存队列与访存对齐规则在这里）")
    p.add_argument("--out-dir", default=None, help="输出目录，默认 runs/<machine_id>")
    p.add_argument("--llvm-mc", default=None, help="llvm-mc 的路径，默认到 PATH 里找")
    p.add_argument("--no-llvm", action="store_true", help="不用 llvm-mc 做解码核对")
    p.set_defaults(func=cmd_gen)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
