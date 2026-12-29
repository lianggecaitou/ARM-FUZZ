"""diff_results.py —— 多机对拍：同一份用例在多台机器上的结果，逐条比较，按快照签名分组。

    python3 -I gen/diff_results.py --cases cross/b01                       # 默认取该目录 results/ 下的全部 *.bin，文件名就是机器代号
    python3 -I gen/diff_results.py --cases cross/b01 --result a=/路径/a.bin --result b=/路径/b.bin
    python3 -I gen/diff_results.py --cases DIR --out -                      # 报告只打到标准输出

比较的是 struct TestResult 的全部字段：结束方式（信号、si_code、PC 偏移、出错地址）、执行后的 X0–X30、SP、
V0–V31、FPCR、FPSR、NZCV、沙箱哈希与改动字节数。每条用例把机器按“结果是否逐字节相同”分组：只有一组就是一致；
出现两组以上就是分歧，并标出少数派（与人数最多的组不同的机器）。机器可以任意多台。有未解释的分歧时退出码为 1。

结果文件带文件头时（执行器第 2 版起）先核对三件事，任何一件不对就直接退出：文件头里的机器代号与命令行给的一致、
用例集哈希与本目录 cases.bin 的一致、用例条数一致。结果文件旁边有内存记录文件（<结果名>_mem.bin）时，
分歧明细里逐字节列出执行后内存不同的地方（没有内存记录的旧结果只能比哈希与改动字节数）。

“预期中的差异”单独统计，不算分歧：
  · 机器本来就不支持这条指令。特性档案说这台机器没有该用例所需的特性时，结果就必须是“未定义指令”：
    SIGILL、si_code = 1、PC 停在这条指令上、寄存器和沙箱都没动。这样的结果不参与分组，支持它的机器之间照常比较。
    指令池的桶（bucket.json 里 kind == pool）的成员按定义全都支持桶里的每条用例，不做这项判断。
  · 报告里列出操作数寄存器重叠的用例。规范把这些组合标为 CONSTRAINED UNPREDICTABLE，允许实现自选结果
    （条件取自各指令页面里的 ConstrainUnpredictable）。生成器让寄存器号互不相同，预期是 0 条；有的话，
    它们如果出现分歧，要先按这一条甄别。

白名单（--whitelist，默认 cross/whitelist.jsonl；没有这个文件或文件是空的，就是没有白名单）：
一行一个 JSON 对象，记一条已经查明原因的合法差异——它是什么性质的（治理字段）、在什么用例上出现（筛选条件）、把机器分成哪两侧、每一侧的结果应该是什么样：
    {"id": "条目的名字", "rule_type": "feature_rule", "status": "expected", "version_scope": "all",
     "sem": {"mem_class": ["atomic", "exclusive", "acq_rel"]},
     "where": {"unaligned": true, "same_16_block": true},
     "sides": {"by": "FEAT_LSE2",
               "yes": {"signo": 5, "si_code": 1, "pc_offset": "end"},
               "no":  {"signo": 7, "si_code": 1, "pc_offset": 0, "state": "unchanged", "mem_changed": 0}},
     "reason": "为什么允许不同", "evidence": "依据：规范出处或实测记录"}
  · 治理字段每条必填。rule_type 是 feature_rule（纯架构 / 能力差异：按特性分两侧 sides.by，条目里任何文字都不许出现机器或
    模拟器的代号——各机在哪一侧只查特性档案）或 machine_exception（已知模拟器 bug / 芯片勘误 / 未决的规范问题：按机器分两侧
    sides.by_machine，可以点名机器）。status 是 expected（架构或平台本来就允许的不同）、known_bug（已知缺陷，修好之前照此解释）、
    pending_spec（规范没有明文，待查）。version_scope 是 all 或“工具 版本范围”，如 "qemu <= 9.2.1"；按机器分的条目如果点名的
    模拟器这次跑的版本超出了范围，报告里给出注意（仍然照常对拍，不自动作废）。
  · 筛选条件 mnemonic / uid / case / what / where / sem 都是可选的，不填就是任意。mnemonic 是助记符，uid 是模板，case 是用例编号，
    what 匹配故障用例说明里的子串。where 是对访存操作数的结构化条件：unaligned（地址没按访问字节数对齐）、
    same_16_block（整次访问在同一个 16 字节块内）、past_sandbox_end（访问跨过沙箱末尾）、access_bytes（访问字节数）；
    访存操作数判不出来的用例（没有单一基址寄存器、字节数认不出）不算命中。
  · sem 按指令行为语义 sidecar（--semantics，默认 data/instruction_semantics_v1.jsonl，由 gen/build_semantics.py 从 Arm 机读规范生成）
    里这条用例所属模板的字段筛：mem_class（none / load / store / atomic / exclusive / acq_rel / …）、real_is_load、real_is_store、
    access_bytes、align_bytes、align_strict、align_rule、affected_by_lse2、suspend_group。值写成单个值，或者列表（命中其中任何一个即可）。
    用它代替长助记符清单：“所有原子、独占、acquire-release 访存”比逐个列助记符更能表达规则的本来意思。用例在 sidecar 里查不到
    模板就不算命中。
  · sides 说明机器怎么分成两侧：按特性分（by，特性名；各机的取值查特性档案 --profiles 里各机的 behavior_traits，
    它由 probe/derive_features.py 按声明式规则表 probe/feat_rules.json 从探针的原始读数离线推导，不手写），或者按机器分
    （by_machine 列出的机器是一侧，其余机器是另一侧）。
  · 每一侧一份预期结果。signo、si_code、pc_offset 必填（pc_offset 写整数，或者写 "end" 表示指令后面那条 BRK）；
    state: "unchanged" 表示所有寄存器都与初始值相同，或者改用 changed: [...] 列出允许与初始值不同的寄存器（二者写一个）；
    mem_changed 是沙箱改动的字节数。state / changed 与 mem_changed 可以不写，不写就是不约束。when: {"FEAT_LSE2": false}
    限定这一侧只适用于具有（或不具有）某特性的机器——按机器分两侧的条目要给“其余机器”一侧加上它，免得本该照常执行的
    机器报了故障，也被这条解释掉。
一条分歧要算“被解释”，必须有一条条目：筛选条件命中这条用例；每一组的机器都在同一侧，不同的组在不同的侧；
每台机器的结果都符合所在那一侧的预期。缺了任何一样都算未解释（退出码 1）。被解释的分歧不影响退出码，但报告里逐条列出
用了哪条白名单；条目命中了筛选条件却对不上的，报告里写明卡在哪。白名单写坏了直接报错，不会悄悄生效：治理字段缺失或取值
不合法、feature_rule 却按机器分两侧或文字里带着机器代号、machine_exception 却按特性分两侧，都算写坏了。

QEMU 的防呆：QEMU 的特性和行为特性随 -cpu 型号变。QEMU 的结果文件旁边必须有 run_qemu.sh 写的 .log，里面记着 -cpu 型号
（第一行 cpu: <型号>；新版还有命令行 cmdline: … -cpu <型号> … 和 QEMU 版本），两处型号要一致；型号还要与特性档案里的
qemu-aarch64@<型号> 这一条对得上（它来自 cross/qemu/run_probe.sh 用同一个 -cpu 型号跑的探针）。对拍时逐台核对，
缺 .log、型号对不上、档案里没有这个型号，任何一件都直接报错，不会按别的型号的特性去解释分歧。

报告默认写到 <用例目录>/diff.md；分歧明细里附上那条用例的完整视图（与 gen/show_case.py 相同）。

--json-out <路径>（任务五、任务六用）另外写一份 JSON 给 gen/replay_diffs.py 与 gen/run_s2_stages.py 用，diff.md 与退出码都不变：
  · divergences：每条分歧（已解释的与未解释的都在）一条——case、模板、编码、签名分组（多数派 / 少数派 / 平票）、各组之间不同的字段、
    用到的白名单条目、风险标签（模板的 has_decode_undef / has_constrained_unpredictable / has_impdef）、操作数寄存器重叠的说明，
    以及元数据里带着的任务六字段（批次、阶段、桶、骨架、环境组、FPCR、访存地址 …）；
  · non_ok：只要有任何一台机器不是“正常结束”（撞上结尾的 BRK #0），就列一条——每台机器的结束方式（类别、信号、si_code、
    PC 偏移、出错地址、沙箱改动字节数）与各机是否一致。各机一致的故障在对拍里算“一致”，不算分歧，但任务六的红线要把它们逐条查清；
  · 统计数字与白名单命中数。
--more-whitelist <路径>（可以重复）追加白名单文件（如 s2_boundary/whitelist_proposals.jsonl）：与 --whitelist 的条目一起参与解释，
  写法与校验完全相同，条目 id 在所有文件之间不能重复；报告里写明每个条目来自哪个文件。冻结的 cross/whitelist.jsonl 本身不动。
元数据里带 target_ea 与 access_bytes 的用例（任务六的生成器记的）按它们判访存操作数：寄存器变址、前后索引这些写法也能套 where 条件。

多指令序列（任务七 M2-a，gen/gen_chain.py 生成，元数据 kind == "chain"）：元数据的 encoding 是第一步的编码（与 cases.bin 的 code[0] 对齐），
words / uids 是全部各步的；正常结束的判据是 pc_offset == 4 × insn_count（gen/inspect_results.py 的 outcome）；操作数重叠检查只对单指令做，
这类用例计入“没有模板信息、无法检查”。Stage 3A 不套旧白名单：--whitelist 指向一个空文件即可（所有分歧按未解释处理）。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import struct
import sys
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))

# 独占存储一族：状态寄存器 Rs 与数据或基址重叠时，规范允许实现自选结果
EXCLUSIVE_STORES = ("stxr", "stxrb", "stxrh", "stlxr", "stlxrb", "stlxrh", "stxp", "stlxp")

# 结果里逐项比较的字段名：TestResult 的各字段（寄存器按 x0…x30、v0…v31、sp），外加 mem（沙箱哈希与改动字节数）
FIELD_NAMES = (["signo", "si_code", "pc_offset", "fault_addr", "out_fpcr", "out_fpsr", "out_nzcv", "out_sp", "mem",
                "out_mem_hash", "mem_changed_bytes"] + ["x%d" % k for k in range(31)] + ["v%d" % k for k in range(32)])
# 执行后可能与初始值不同的寄存器：白名单的 changed 可以写的名字（顺序与 changed_regs 的输出一致）
REG_NAMES = ["x%d" % k for k in range(31)] + ["v%d" % k for k in range(32)] + ["sp", "nzcv", "fpsr", "fpcr"]


def load_mod(name, filename):
    """按路径载入同目录的脚本（用 -I 运行时脚本目录不在 sys.path 里）。"""
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def supported(meta, feats, clauses):
    """这台机器（特性集合 feats）是否支持这条用例的指令。判断与 gen_single.features_satisfied 一致：
    模板的特性条件是 CNF（子句内任一特性成立即可，子句之间合取）。查不到模板的条件时（负向用例、模板库里没有的指令）、
    或者条件里混有位域取值的 expr 模板（这里不求值），退回“元数据里记的所需特性都要有”。宁可判得严一点：
    把一台其实支持它的机器当成不支持，会出现“预期不支持却不是未定义指令”，会被列出来，不会被悄悄放过。"""
    for uid in [meta.get("uid")] + list(meta.get("template") or []):
        if uid in clauses:
            cls = clauses[uid][1]
            if cls:
                return all(any(f in feats for f in clause) for clause in cls)
            break
    return all(f in feats for f in (meta.get("required_features") or []))


def unsupported_ok(r, c):
    """“这台机器不支持这条指令”时应有的结果：SIGILL / ILL_ILLOPC，PC 停在这条指令上，寄存器与沙箱都没动。"""
    return (r["signo"] == 4 and r["si_code"] == 1 and r["pc_offset"] == 0
            and r["out_x"] == c["init_x"] and r["out_sp"] == c["init_sp"] and r["out_v"] == c["init_v"]
            and r["out_nzcv"] == c["init_nzcv"] and r["out_fpsr"] == c["init_fpsr"] and r["out_fpcr"] == c["init_fpcr"]
            and r["mem_changed_bytes"] == 0)


def overlaps(m, kinds):
    """操作数寄存器重叠：规范标为 CONSTRAINED UNPREDICTABLE 的组合。返回说明列表，空列表表示没有；没有模板信息时返回 None。

    kinds 是这条用例的模板里各字段的类型，只有通用寄存器之间才谈得上重叠（ld1 {v3}, [x3] 的 Rt 是向量寄存器，不算）；
    寄存器号 31 是零寄存器，也不参与比较。
    """
    if not kinds:
        return None
    sem = m.get("sem") or {}
    f = {k.split("@")[0]: v for k, v in (m.get("fields") or {}).items() if kinds.get(k) == "reg_gpr"}
    gpr = lambda name: (f.get(name) if f.get(name) not in (None, 31) else None)
    t, t2, n, s = gpr("Rt"), gpr("Rt2"), gpr("Rn"), gpr("Rs")
    out, mn = [], m["mnemonic"].lower()
    if t2 is not None and t == t2 and sem.get("is_load"):
        out.append("load pair 的两个目标寄存器相同（Rt == Rt2）")
    if n is not None and m.get("mem_base"):
        if sem.get("has_writeback") and n in (t, t2):
            out.append("带回写的访存，目标寄存器与基址寄存器相同（Rn == Rt 或 Rt2）")
        if mn in ("stlr", "stlrb", "stlrh") and t == n:
            out.append("STLR 的数据寄存器与基址寄存器相同（Rn == Rt）")
    if mn in EXCLUSIVE_STORES and s is not None:
        if s == t or (mn in ("stxp", "stlxp") and s == t2):
            out.append("独占存储的状态寄存器与数据寄存器相同（Rs == Rt 或 Rt2）")
        if n is not None and s == n:
            out.append("独占存储的状态寄存器与基址寄存器相同（Rs == Rn）")
    return out


def diff_names(a, b):
    """两条结果之间不同的字段名（规范名）：signo、si_code、…、x0…x30、out_sp、v0…v31。内存部分另见 mem_changed。"""
    out = [name for name in ("signo", "si_code", "pc_offset", "out_fpcr", "out_fpsr", "out_nzcv") if a[name] != b[name]]
    if a["fault_addr"] != b["fault_addr"]:
        out.append("fault_addr")
    out += ["x%d" % k for k in range(31) if a["out_x"][k] != b["out_x"][k]]
    if a["out_sp"] != b["out_sp"]:
        out.append("out_sp")
    out += ["v%d" % k for k in range(32) if a["out_v"][k] != b["out_v"][k]]
    return out


def mem_changed(a, b):
    """两条结果的内存部分（沙箱哈希、改动字节数）是否不同。"""
    return a["out_mem_hash"] != b["out_mem_hash"] or a["mem_changed_bytes"] != b["mem_changed_bytes"]


def mem_rows(ma, mb, image):
    """两台机器执行后的内存逐字节不同的地方：[(偏移, a 的字节, b 的字节)]。没有改动的位置就是初始镜像 image 里的字节。"""
    expand = lambda md: {off + k: b for off, data in md["chunks"] for k, b in enumerate(data)}
    ba, bb = expand(ma), expand(mb)
    return [(off, ba.get(off, image[off]), bb.get(off, image[off])) for off in sorted(set(ba) | set(bb))
            if ba.get(off, image[off]) != bb.get(off, image[off])]


def scope_text(e):
    """白名单条目的适用范围，一格文字。"""
    parts = ["%s %s" % (label, e["mnemonic_text"] if key == "mnemonic" else "、".join(str(x) for x in e[key]))
             for key, label in (("mnemonic", "助记符"), ("uid", "模板"), ("case", "case"), ("what", "故障用例说明")) if key in e]
    if "sem" in e:
        parts.append("、".join("%s 是 %s" % (k, " / ".join(str(x) for x in v) if isinstance(v, list) else str(v)) for k, v in e["sem"].items()))
    if "where" in e:
        w = e["where"]
        if "unaligned" in w:
            parts.append("地址没按访问字节数对齐" if w["unaligned"] else "地址对齐")
        if "same_16_block" in w:
            parts.append("整次访问在同一个 16 字节块内" if w["same_16_block"] else "访问跨 16 字节块")
        if "past_sandbox_end" in w:
            parts.append("访问跨过沙箱末尾" if w["past_sandbox_end"] else "访问不跨沙箱末尾")
        if "access_bytes" in w:
            parts.append("访问 %d 字节" % w["access_bytes"])
    return "；".join(parts) or "任意用例"


def field_diffs(a, b, c, ir):
    """两条结果之间不同的字段：[(字段, a 的值, b 的值)]。a、b 是 unpack_result 的返回，c 是用例。"""
    out = []
    for name in ("signo", "si_code", "pc_offset", "out_fpcr", "out_fpsr", "out_nzcv"):
        if a[name] != b[name]:
            out.append((name, "%d" % a[name], "%d" % b[name]))
    if a["fault_addr"] != b["fault_addr"]:
        out.append(("fault_addr", "0x%016X" % a["fault_addr"], "0x%016X" % b["fault_addr"]))
    for k in range(31):
        if a["out_x"][k] != b["out_x"][k]:
            out.append(("x%d（执行前 %s）" % (k, ir.hx(c["init_x"][k])), ir.hx(a["out_x"][k]), ir.hx(b["out_x"][k])))
    if a["out_sp"] != b["out_sp"]:
        out.append(("sp（执行前 %s）" % ir.hx(c["init_sp"]), ir.hx(a["out_sp"]), ir.hx(b["out_sp"])))
    for k in range(32):
        if a["out_v"][k] != b["out_v"][k]:
            out.append(("v%d（执行前 %s）" % (k, ir.hxv(c["init_v"][k])), ir.hxv(a["out_v"][k]), ir.hxv(b["out_v"][k])))
    for name in ("out_mem_hash", "mem_changed_bytes"):
        if a[name] != b[name]:
            out.append((name, "0x%016X" % a[name], "0x%016X" % b[name]))
    return out


def outcome_text(r, m, ir):
    """一条结果的结束方式，一行文字。"""
    cat = ir.outcome({"m": m, "c": None, "r": r})
    sig = "%s（si_code = %d），pc_offset = %d" % (ir.SIGNAL_NAMES.get(r["signo"], "信号 %d" % r["signo"]), r["si_code"],
                                              r["pc_offset"])
    return sig if cat in ("ok", "segv", "bus") else "%s：%s" % (ir.CATS[cat], sig)


def table(header, rows):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
           ["| " + " | ".join(cell(x) for x in row) + " |" for row in rows]


# ---------------------------------------------------------------- 行为特性

# ---------------------------------------------------------------- 特性档案、行为特性与 QEMU 的 CPU 型号

def log_fields(path):
    """结果文件旁边的 .log（run_qemu.sh 写的）里与 QEMU 有关的三样：第一行的 cpu:（-cpu 型号）、命令行里的 -cpu、QEMU 版本。
    没有 .log 返回 None。旧日志只有第一行，后两样是 None。"""
    log = os.path.splitext(path)[0] + ".log"
    if not os.path.exists(log):
        return None
    out = {"path": log, "cpu": None, "cmd_cpu": None, "qemu": None}
    with open(log, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("cpu:") and out["cpu"] is None:
                out["cpu"] = line[4:].strip()
            m = re.search(r"(?:^|\s)-cpu\s+(\S+)", line)
            if line.startswith("cmdline:") and m:
                out["cmd_cpu"] = m.group(1)
            if line.startswith("qemu:") and out["qemu"] is None:
                out["qemu"] = line[5:].strip()
    return out


def load_profiles(path):
    """读特性档案 machines/hardware_profiles.json：真机以 machine_id 为键；QEMU 以 machine_id@CPU 型号 为键（kind == emulator）。
    返回 ({真机代号: 条目}, {QEMU 代号: {CPU 型号: 条目}}, 档案路径)；没有这个文件就是两个空表。"""
    real, emulators = OrderedDict(), OrderedDict()
    if not os.path.exists(path):
        return real, emulators
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f, object_pairs_hook=OrderedDict)
    except ValueError as ex:
        sys.exit("特性档案 %s 不是合法的 JSON：%s" % (path, ex))
    for k, v in data.items():
        if k.startswith("_") or not isinstance(v, dict):
            continue
        if v.get("kind") == "emulator":
            emulators.setdefault(v.get("machine_id") or k.split("@")[0], OrderedDict())[v.get("emulator", {}).get("cpu_model")] = v
        else:
            real[k] = v
    return real, emulators


def trait_maps(e, key):
    """档案条目里的 behavior_traits → ({特性: 取值}（无法判定的不在里面）, {特性: 依据})。
    取值只能是 true、false、null（无法判定），写坏了直接报错——白名单按它给机器分两侧，不能悄悄把别的值当成真。"""
    who = e.get("machine_id") or key
    values, evidence = OrderedDict(), OrderedDict()
    for feat, t in (e.get("behavior_traits") or {}).items():
        if not isinstance(t, dict) or not isinstance(t.get("value"), (bool, type(None))):
            sys.exit("特性档案里 %s 的行为特性 %s 要写成 {\"value\": true、false 或 null, \"evidence\": …}，现在的 value 是 %r"
                     % (who, feat, None if not isinstance(t, dict) else t.get("value")))
        if t["value"] is None:
            continue
        if not str(t.get("evidence") or "").strip():
            sys.exit("特性档案里 %s 的行为特性 %s 没有依据（evidence 是空的）" % (who, feat))
        values[feat], evidence[feat] = t["value"], t["evidence"]
    return values, evidence


def resolve_machine(mid, path, real, emulators, prof_rel):
    """参与对拍的一台机器：用档案里的哪个条目、是不是 QEMU 的结果。
    返回 (档案键, {特性: 取值}, {特性: 依据}, 支持的 FEAT_* 集合或 None（档案里没有这台机器）, QEMU 的 -cpu 型号或 None, .log 的信息)。
    QEMU 的特性与行为特性随 -cpu 型号变：结果必须带着记有型号的 .log，型号还要在档案里找得到，否则直接报错。"""
    log = log_fields(path)
    if mid in real:                                        # 真机
        if log and log["cpu"]:
            sys.exit("%s 的 %s 是在 QEMU 的 -cpu %s 下跑出来的（%s 第一行），但特性档案 %s 里 %s 是真机："
                     "QEMU 的结果要用它自己的机器代号（如 qemu-aarch64）" % (mid, path, log["cpu"], os.path.basename(log["path"]), prof_rel, mid))
        values, evidence = trait_maps(real[mid], mid)
        return mid, values, evidence, set(real[mid].get("feats") or []), None, log
    if mid not in emulators and not (log and log["cpu"]):  # 档案里没有这台机器，也不是 QEMU 的结果
        return None, {}, {}, None, None, log
    if log is None or not log["cpu"]:
        sys.exit("%s 的 %s 是 QEMU 的结果，但它旁边没有记着 -cpu 型号的 .log：QEMU 的特性随 CPU 型号变，"
                 "不知道型号就没法核对白名单的前提（run_qemu.sh 写的 .log 第一行是 cpu: <型号>）" % (mid, path))
    model = log["cpu"]
    if log["cmd_cpu"] is not None and log["cmd_cpu"] != model:
        sys.exit("%s 的 %s：第一行记的是 -cpu %s，命令行里记的是 -cpu %s，两处对不上" % (mid, os.path.basename(log["path"]), model, log["cmd_cpu"]))
    e = emulators.get(mid, {}).get(model)
    key = "%s@%s" % (mid, model)
    if e is None:
        sys.exit("%s 的 %s 是 QEMU 在 -cpu %s 下跑出来的，但特性档案 %s 里没有 %s（现有：%s）："
                 "先跑 bash cross/qemu/run_probe.sh --cpu %s --profile" % (
                     mid, os.path.basename(log["path"]), model, prof_rel, key,
                     "、".join("%s@%s" % (mid, x) for x in emulators.get(mid, {})) or "没有", model))
    values, evidence = trait_maps(e, key)
    return key, values, evidence, set(e.get("feats") or []), model, log


# ---------------------------------------------------------------- 白名单

EXPECT_KEYS = ("when", "signo", "si_code", "pc_offset", "state", "changed", "mem_changed")
WHERE_KEYS = ("unaligned", "same_16_block", "past_sandbox_end", "access_bytes")
# 治理字段：条目的性质、状态、适用的版本范围
RULE_TYPES = OrderedDict([("feature_rule", "纯架构 / 能力差异，不许出现机器代号"),
                          ("machine_exception", "模拟器 bug / 芯片勘误 / 未决的规范问题，可以点名机器")])
STATUSES = OrderedDict([("expected", "本来就允许的不同"), ("known_bug", "已知缺陷"), ("pending_spec", "规范没有明文，待查")])
VERSION_SCOPE_RE = re.compile(r"^(all|[A-Za-z0-9][A-Za-z0-9_.+-]* (?:<=|>=|=|<|>) \d+(?:\.\d+)*)$")
# sem 筛选条件可以引用的 sidecar 字段（data/instruction_semantics_v1.jsonl 每条记录里的键）
SEM_FIELDS = ("mem_class", "real_is_load", "real_is_store", "access_bytes", "align_bytes", "align_strict", "align_rule",
              "affected_by_lse2", "suspend_group", "reads_nzcv")
# feature_rule 的条目里除特性档案里的代号之外，还不许出现的字样：按特性分两侧的规则不该点名任何一种实现
GENERIC_MACHINE_WORDS = ("qemu",)
# 风险标签：模板库 semantics 里标的三类实现自选项（写进 --json-out 的每条记录）
RISK_KEYS = ("has_decode_undef", "has_constrained_unpredictable", "has_impdef")
# 任务六的生成器写进 cases_meta.jsonl 的批次、骨架与环境字段（--json-out 原样带出来，别处的用例没有这些键）
S2_KEYS = ("batch_id", "round_id", "phase", "bucket_id", "skeleton_word", "slot_type", "skeleton_cursor", "seed", "class", "recipe",
           "env_profile", "env_idx", "env_g", "data_kind", "subtype", "fpcr", "mem_base", "target_ea", "target_off", "span", "access_bytes",
           "align", "eff_offset", "index_value", "writeback", "sp_base")
# 任务七的多指令依赖链生成器（gen/gen_chain.py）写进 cases_meta.jsonl 的字段，同样原样带出来
CHAIN_KEYS = ("campaign_id", "seq_id", "mode", "insn_count", "uids", "words", "slot_types", "anchor_indices", "reg_roles", "dep_stats",
              "stlf_info", "contains_kp920_watch")


def load_sem(path):
    """读指令行为语义 sidecar → {模板 uid: 记录}（跳过第一行的文件头）。没有这个文件就是空表。"""
    sem = {}
    if not os.path.exists(path):
        return sem
    with open(path, "r", encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line, object_pairs_hook=OrderedDict)
            except ValueError as ex:
                sys.exit("指令行为语义 sidecar %s 第 %d 行不是合法的 JSON：%s" % (path, no, ex))
            if rec.get("kind") == "header" or "uid" not in rec:
                continue
            sem[rec["uid"]] = rec
    return sem


def sem_holds(cond, m, sem):
    """sem 筛选条件对这条用例是否成立：用例所属的模板（uid，或按编码反查出的 template 列表）在 sidecar 里的记录，每一条都要满足
    写了的每个字段。列表表示命中其中任何一个即可；查不到任何一条记录就不算命中。"""
    uids = list(OrderedDict.fromkeys([m.get("uid")] + list(m.get("template") or [])))
    recs = [sem[u] for u in uids if u in sem]
    if not recs:
        return False
    for rec in recs:
        for field, want in cond.items():
            got, wants = rec.get(field), (want if isinstance(want, list) else [want])
            if not any(type(got) is type(w) and got == w for w in wants):
                return False
    return True


def parse_tool_version(text):
    """run_qemu.sh 的 .log 里 qemu: 一行（或档案里模拟器的 tool）的文字，如 "qemu-aarch64 version 9.2.1" → (工具名, 版本号)。
    认不出来返回 (None, None)。"""
    m = re.match(r"^\s*(\S+)(?:\s+version\s+(\S+))?", text or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def version_in_scope(scope, tool, version):
    """version_scope（如 "qemu <= 9.2.1"）是否覆盖某个工具的某个版本；工具对不上、或者版本号认不出来时返回 None。
    范围里写的工具名是这次运行用的工具名的前缀也算对上（范围写 qemu，运行的是 qemu-aarch64）。"""
    if scope == "all":
        return True
    m = re.match(r"^(\S+) (<=|>=|=|<|>) (\d+(?:\.\d+)*)$", scope)
    v = re.match(r"^(\d+(?:\.\d+)*)$", version or "")
    if not m or not v or not (tool == m.group(1) or (tool or "").startswith(m.group(1) + "-")):
        return None
    key = lambda s: tuple(int(x) for x in s.split("."))
    a, b = key(m.group(3)), key(v.group(1))
    return {"<=": a >= b, ">=": a <= b, "=": a == b, "<": a > b, ">": a < b}[m.group(2)]


def as_list(v, path, no, key):
    """白名单筛选条件的值：字符串或非空字符串列表 → 列表。"""
    if isinstance(v, str):
        return [v]
    if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        return list(v)
    sys.exit("白名单 %s 第 %d 行：%s 要写成字符串或非空的字符串列表" % (path, no, key))


def as_int(v, what, path, no, key):
    """非负整数（bool 在 Python 里也是 int，要排除）。"""
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        sys.exit("白名单 %s 第 %d 行：%s 要写成%s" % (path, no, key, what))
    return v


def load_expect(v, path, no, where):
    """sides 里一侧的预期结果：读进来并核对写法。"""
    if not isinstance(v, dict) or not v:
        sys.exit("白名单 %s 第 %d 行：%s要写成一个对象" % (path, no, where))
    unknown = [k for k in v if k not in EXPECT_KEYS]
    if unknown:
        sys.exit("白名单 %s 第 %d 行：%s里有不认识的键 %s（可以写：%s）" % (path, no, where, "、".join(unknown), "、".join(EXPECT_KEYS)))
    missing = [k for k in ("signo", "si_code", "pc_offset") if k not in v]
    if missing:
        sys.exit("白名单 %s 第 %d 行：%s缺少必填的 %s" % (path, no, where, "、".join(missing)))
    exp = OrderedDict()
    for k in ("signo", "si_code"):
        exp[k] = as_int(v[k], "非负整数", path, no, where + "里的 " + k)
    if v["pc_offset"] == "end":
        exp["pc_offset"] = "end"
    else:
        exp["pc_offset"] = as_int(v["pc_offset"], "非负整数，或者 \"end\"（指令后面那条 BRK 的位置）", path, no, where + "里的 pc_offset")
    if "state" in v and "changed" in v:
        sys.exit("白名单 %s 第 %d 行：%s里的 state（寄存器全不变）与 changed（允许变的寄存器）只能写其中一个" % (path, no, where))
    if "state" in v:
        if v["state"] != "unchanged":
            sys.exit("白名单 %s 第 %d 行：%s里的 state 只能写 \"unchanged\"" % (path, no, where))
        exp["state"] = "unchanged"
    elif "changed" in v:
        ch = [v["changed"]] if isinstance(v["changed"], str) else v["changed"]
        if not isinstance(ch, list) or not ch:
            sys.exit("白名单 %s 第 %d 行：%s里的 changed 要写成寄存器名或寄存器名的列表" % (path, no, where))
        unknown = [x for x in ch if x not in REG_NAMES]
        if unknown:
            sys.exit("白名单 %s 第 %d 行：%s里的 changed 里有不认识的寄存器 %s（可以写：x0…x30、v0…v31、sp、nzcv、fpsr、fpcr）"
                     % (path, no, where, "、".join(unknown)))
        exp["changed"] = list(OrderedDict.fromkeys(ch))
    if "mem_changed" in v:
        exp["mem_changed"] = as_int(v["mem_changed"], "非负整数（沙箱改动的字节数）", path, no, where + "里的 mem_changed")
    if "when" in v:
        w = v["when"]
        if not isinstance(w, dict) or not w or not all(isinstance(k, str) and k and isinstance(x, bool) for k, x in w.items()):
            sys.exit("白名单 %s 第 %d 行：%s里的 when 要写成 {特性名: true 或 false}，限定这一侧只适用于具有（或不具有）该特性的机器"
                     % (path, no, where))
        exp["when"] = OrderedDict(w)
    return exp


def load_whitelist(path, machine_ids=()):
    """读白名单：一行一个 JSON 对象。没有这个文件或文件是空的，返回空列表；写坏了直接报错。
    每条整理成 {id, rule_type, status, version_scope, mnemonic?, uid?, case?, what?, where?, sem?, sides, reason, evidence}；
    sides 整理成 {kind: feature|machine, key: 特性名或机器列表, <一侧标签>: 预期结果, <另一侧标签>: 预期结果}。
    machine_ids 是特性档案里的机器与模拟器代号：feature_rule 的条目里出现任何一个都算写坏了。"""
    entries, first_line = [], {}
    if not os.path.exists(path):
        return entries
    bad = lambda msg: sys.exit("白名单 %s 第 %d 行：%s" % (path, no, msg))
    with open(path, "r", encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line, object_pairs_hook=OrderedDict)
            except ValueError as ex:
                sys.exit("白名单 %s 第 %d 行不是合法的 JSON：%s" % (path, no, ex))
            if not isinstance(e, dict):
                sys.exit("白名单 %s 第 %d 行不是一个 JSON 对象" % (path, no))
            old = [k for k in ("machine", "field") if k in e]
            if old:
                sys.exit("白名单 %s 第 %d 行还是旧写法（%s）。现在每条写筛选条件加 sides（两侧各一份预期结果）："
                         "按特性分两侧用 sides.by，写死机器的用 sides.by_machine；格式见 diff_results.py 开头的说明" % (path, no, "、".join(old)))
            missing = [k for k in ("id", "rule_type", "status", "version_scope", "reason", "evidence", "sides") if not e.get(k)]
            if missing:
                sys.exit("白名单 %s 第 %d 行缺少必填字段：%s（每条都要写明 id、rule_type、status、version_scope、sides、reason、evidence）"
                         % (path, no, "、".join(missing)))
            unknown = [k for k in e if k not in ("id", "rule_type", "status", "version_scope", "reason", "evidence", "sides",
                                                "mnemonic", "uid", "case", "what", "where", "sem")]
            if unknown:
                sys.exit("白名单 %s 第 %d 行有不认识的键：%s" % (path, no, "、".join(unknown)))
            if e["rule_type"] not in RULE_TYPES:
                bad("rule_type 要写成 %s（%s 是纯架构 / 能力差异，按特性分两侧；%s 是模拟器 bug / 芯片勘误 / 未决的规范问题，按机器分两侧）"
                    % (" 或 ".join('"%s"' % k for k in RULE_TYPES), *RULE_TYPES))
            if e["status"] not in STATUSES:
                bad("status 要写成 %s" % " 或 ".join('"%s"' % k for k in STATUSES))
            if not isinstance(e["version_scope"], str) or not VERSION_SCOPE_RE.match(e["version_scope"]):
                bad("version_scope 要写成 \"all\" 或 \"工具 版本范围\"（如 \"qemu <= 9.2.1\"），现在是 %r" % (e["version_scope"],))
            entry = OrderedDict([("id", e["id"]), ("rule_type", e["rule_type"]), ("status", e["status"]),
                                 ("version_scope", e["version_scope"]), ("reason", e["reason"]), ("evidence", e["evidence"])])
            for key in ("uid", "what"):
                if key in e:
                    entry[key] = as_list(e[key], path, no, key)
            if "mnemonic" in e:
                entry["mnemonic"] = [s.lower() for s in as_list(e["mnemonic"], path, no, "mnemonic")]
                entry["mnemonic_text"] = "、".join(e["mnemonic"]) if isinstance(e["mnemonic"], list) else e["mnemonic"]   # 显示用，保留原来的大小写
            if "case" in e:
                cases = [e["case"]] if isinstance(e["case"], int) else e["case"]
                if not isinstance(cases, list) or not cases or not all(isinstance(x, int) for x in cases):
                    sys.exit("白名单 %s 第 %d 行：case 要写成用例编号或编号的列表" % (path, no))
                entry["case"] = cases
            if "sem" in e:
                w = e["sem"]
                if not isinstance(w, dict) or not w:
                    bad("sem 要写成非空的对象 {sidecar 字段: 值或值的列表}")
                unknown = [k for k in w if k not in SEM_FIELDS]
                if unknown:
                    bad("sem 里有不认识的字段 %s（可以写：%s）" % ("、".join(unknown), "、".join(SEM_FIELDS)))
                for k, v in w.items():
                    vals = v if isinstance(v, list) else [v]
                    if isinstance(v, list) and not v:
                        bad("sem 里的 %s 是空列表" % k)
                    if not all(x is None or type(x) in (str, int, bool) for x in vals):
                        bad("sem 里的 %s 要写成单个值或值的列表（字符串、整数、true / false、null）" % k)
                entry["sem"] = OrderedDict(w)
            if "where" in e:
                w = e["where"]
                if not isinstance(w, dict) or not w:
                    sys.exit("白名单 %s 第 %d 行：where 要写成非空的对象" % (path, no))
                unknown = [k for k in w if k not in WHERE_KEYS]
                if unknown:
                    sys.exit("白名单 %s 第 %d 行：where 里有不认识的键 %s（可以写：%s）" % (path, no, "、".join(unknown), "、".join(WHERE_KEYS)))
                for k in ("unaligned", "same_16_block", "past_sandbox_end"):
                    if k in w and not isinstance(w[k], bool):
                        sys.exit("白名单 %s 第 %d 行：where 里的 %s 要写 true 或 false" % (path, no, k))
                if "access_bytes" in w and not as_int(w["access_bytes"], "正整数", path, no, "where 里的 access_bytes"):
                    sys.exit("白名单 %s 第 %d 行：where 里的 access_bytes 要写正整数" % (path, no))
                entry["where"] = OrderedDict(w)
            s = e["sides"]
            if not isinstance(s, dict) or ("by" in s) == ("by_machine" in s):
                sys.exit("白名单 %s 第 %d 行：sides 里 by（按特性分两侧）与 by_machine（按机器分两侧）要写、且只写其中一个" % (path, no))
            if "by" in s:
                if not isinstance(s["by"], str):
                    sys.exit("白名单 %s 第 %d 行：sides.by 要写特性名" % (path, no))
                key, names = s["by"], ("yes", "no")
            else:
                key, names = as_list(s["by_machine"], path, no, "sides.by_machine"), ("listed", "others")
            if [k for k in s if k not in (("by",) if "by" in s else ("by_machine",)) + names]:
                sys.exit("白名单 %s 第 %d 行：sides 里只能写 by 或 by_machine，再加上 %s 两份预期结果" % (path, no, " 与 ".join(names)))
            missing = [n for n in names if n not in s]
            if missing:
                sys.exit("白名单 %s 第 %d 行：sides 里缺少 %s 这一侧的预期结果" % (path, no, "、".join(missing)))
            sides = OrderedDict([("kind", "feature" if "by" in s else "machine"), ("key", key)])
            for n in names:
                sides[n] = load_expect(s[n], path, no, "sides.%s 这一侧的预期结果" % n)
            entry["sides"] = sides
            # 性质与分侧的方式要一致：feature_rule 按特性分两侧、文字里不许出现机器或模拟器的代号；machine_exception 按机器分两侧
            if e["rule_type"] == "feature_rule" and sides["kind"] != "feature":
                bad("rule_type 是 feature_rule（纯架构 / 能力差异），就要按特性分两侧：sides 里写 by，不写 by_machine")
            if e["rule_type"] == "machine_exception" and sides["kind"] != "machine":
                bad("rule_type 是 machine_exception，就要按机器分两侧：sides 里写 by_machine，不写 by")
            if e["rule_type"] == "feature_rule":
                named = [w for w in list(machine_ids) + list(GENERIC_MACHINE_WORDS) if re.search(re.escape(w), line, re.I)]
                if named:
                    bad("rule_type 是 feature_rule，条目里不许出现机器或模拟器的代号（出现了 %s）：哪台机器在哪一侧只查特性档案，"
                        "不写进白名单" % "、".join(sorted(set(named))))
            if e["id"] in first_line:
                sys.exit("白名单 %s 第 %d 行：%s 这个 id 已经出现过（第一次在第 %d 行）" % (path, no, e["id"], first_line[e["id"]]))
            first_line[e["id"]] = no
            entries.append(entry)
    return entries


# 访存操作数：汇编文本里数据寄存器的字母 → 字节数；{ vN.排列 } 的排列 → 字节数
REG_BYTES = {"b": 1, "h": 2, "w": 4, "s": 4, "x": 8, "d": 8, "q": 16}
ARR_BYTES = {"8b": 8, "16b": 16, "4h": 8, "8h": 16, "2s": 8, "4s": 16, "1d": 8, "2d": 16}


def access_bytes(m):
    """这条用例的访存指令访问多少字节；判不出来返回 None。
    先看元数据里生成器按模板记的 sem.memory_access_bytes（故障用例是 null）；没有的话看汇编文本的第一个操作数：
    w0 → 4、x0 → 8、q0 → 16，{ v0.16b } → 16，casp 固定 16。成对的 ldp / stp / ldnp / stnp 与多个向量寄存器的写法不认。"""
    if isinstance(m.get("access_bytes"), int) and m["access_bytes"] > 0:      # 任务六的生成器记的确切访问字节数
        return m["access_bytes"]
    size = (m.get("sem") or {}).get("memory_access_bytes")
    if isinstance(size, int) and size > 0:
        return size
    parts = str(m.get("asm") or "").split(None, 1)
    if len(parts) < 2:
        return None
    mn, ops = parts[0].lower(), [s.strip() for s in parts[1].split(",")]
    if mn == "casp":
        return 16
    if mn in ("ldp", "stp", "ldnp", "stnp", "ldpsw"):
        return None
    first = ops[0]
    if len(first) >= 2 and first[0] in REG_BYTES and first[1:].isdigit():
        return REG_BYTES[first[0]]
    arr = re.match(r"^\{ v\d+\.(\d+[bhsd]) \}$", first)
    return ARR_BYTES.get(arr.group(1)) if arr else None


def memory_operand(m):
    """这条用例访存操作数的（有效地址, 访问字节数），给白名单的 where 条件用；判不出来返回 None。
    只认 mem_base 里只有一个基址寄存器、mem_index 为空的用例，地址 = 基址寄存器的值 + 方括号里的立即数
    （[x20]、[x4, #-1]、[x4, #-8]!）。回写在方括号外面的（[x19], #-3）不改访问地址。"""
    size = access_bytes(m)
    if m.get("target_ea") and size is not None:                 # 任务六的生成器直接记了有效地址（含变址、前后索引的写法）
        return int(m["target_ea"], 16), size
    base = m.get("mem_base") or {}
    if size is None or len(base) != 1 or (m.get("mem_index") or {}):
        return None
    reg, val = next(iter(base.items()))
    br = re.search(r"\[([^\]]*)\]", str(m.get("asm") or ""))
    if not br:
        return None
    items = [s.strip() for s in br.group(1).split(",")]
    if items[0] != reg:
        return None
    imm = 0
    if len(items) == 2:
        if not re.match(r"^#(0[xX][0-9a-fA-F]+|-?\d+)$", items[1]):
            return None
        imm = int(items[1][1:], 0)
    elif len(items) != 1:
        return None
    return (int(val, 16) if isinstance(val, str) else val) + imm, size


def where_holds(w, m, tc):
    """where 条件对这条用例是否成立；写了的每一项都要满足。"""
    if not w:
        return True
    op = memory_operand(m)
    if op is None:
        return False
    addr, size = op
    end = tc.SANDBOX_ADDR + tc.SANDBOX_SIZE
    if "access_bytes" in w and size != w["access_bytes"]:
        return False
    if "unaligned" in w and (addr % size != 0) != w["unaligned"]:
        return False
    if "same_16_block" in w and (addr // 16 == (addr + size - 1) // 16) != w["same_16_block"]:
        return False
    if "past_sandbox_end" in w and (addr < end <= addr + size) != w["past_sandbox_end"]:
        return False
    return True


def entry_matches(e, m, case_id, tc, sem=None):
    """这条白名单条目是否适用于这条用例。写了的筛选条件都要满足。"""
    if "mnemonic" in e and str(m.get("mnemonic", "")).lower() not in e["mnemonic"]:
        return False
    if "uid" in e and not ({m.get("uid")} | set(m.get("template") or [])) & set(e["uid"]):
        return False
    if "case" in e and case_id not in e["case"]:
        return False
    # what：只对 gen/fault_cases.py 构造的故障用例有意义（它们的元数据里带一行说明，例如“LDADD W 非对齐”）
    if "what" in e and not any(w.lower() in str(m.get("what", "")).lower() for w in e["what"]):
        return False
    # sem：按这条用例所属模板在 sidecar 里的语义字段筛
    if "sem" in e and not sem_holds(e["sem"], m, sem or {}):
        return False
    return where_holds(e.get("where"), m, tc)


def side_names(e):
    """两侧的 [(标签, 显示文字), …]。"""
    s = e["sides"]
    if s["kind"] == "machine":
        return [("listed", "、".join(s["key"])), ("others", "其余机器")]
    return [("yes", "有 %s" % s["key"]), ("no", "没有 %s" % s["key"])]


def side_label(e, mid, traits):
    """这台机器在条目的哪一侧（标签）；按特性分、而这台机器的取值没有登记时返回 None。"""
    s = e["sides"]
    if s["kind"] == "machine":
        return "listed" if mid in s["key"] else "others"
    v = traits.get(mid, {}).get(s["key"])
    return None if v is None else ("yes" if v else "no")


def changed_regs(r, c):
    """执行后与初始值不同的寄存器（名字同 REG_NAMES）。"""
    out = ["x%d" % k for k in range(31) if r["out_x"][k] != c["init_x"][k]]
    out += ["v%d" % k for k in range(32) if r["out_v"][k] != c["init_v"][k]]
    out += [name for name in ("sp", "nzcv", "fpsr", "fpcr") if r["out_" + name] != c["init_" + name]]
    return out


def expect_problems(r, c, exp):
    """这条结果与一侧的预期结果对不上的地方，一条一项；空列表就是符合。"""
    out = []
    if r["signo"] != exp["signo"]:
        out.append("结束方式是信号 %d（si_code = %d），预期信号 %d" % (r["signo"], r["si_code"], exp["signo"]))
    elif r["si_code"] != exp["si_code"]:
        out.append("si_code = %d，预期 %d" % (r["si_code"], exp["si_code"]))
    pc = c["insn_count"] * 4 if exp["pc_offset"] == "end" else exp["pc_offset"]
    if r["pc_offset"] != pc:
        out.append("pc_offset = %d，预期 %d%s" % (r["pc_offset"], pc, "（指令后面的 BRK）" if exp["pc_offset"] == "end" else ""))
    ch = changed_regs(r, c)
    if exp.get("state") == "unchanged" and ch:
        out.append("预期寄存器都不变，实际变了 %s" % "、".join(ch))
    if "changed" in exp:
        extra = [x for x in ch if x not in exp["changed"]]
        if extra:
            out.append("预期只有 %s 可能变，实际还变了 %s" % ("、".join(exp["changed"]), "、".join(extra)))
    if "mem_changed" in exp and r["mem_changed_bytes"] != exp["mem_changed"]:
        out.append("沙箱改动 %d 字节，预期 %d 字节" % (r["mem_changed_bytes"], exp["mem_changed"]))
    return out


def explain(order, c, entries, m, case_id, traits, tc, sem=None):
    """这条分歧能不能被白名单解释，返回 (用到的条目或 None, 备注)。order 是按人数排好的各组 [(结果记录, [机器…]), …]。
    按文件里的顺序找第一条能解释的：筛选条件命中；每一组的机器都在同一侧，不同的组在不同的侧；每台机器的结果都符合所在一侧的预期。
    备注是 [(条目 id, [对不上的地方…])]，记下筛选条件命中、却对不上的条目，给报告用。"""
    notes = []
    for e in entries:
        if not entry_matches(e, m, case_id, tc, sem):
            continue
        names = dict(side_names(e))
        # 每台机器在哪一侧。取值没登记、或者不满足这一侧的 when 限定时算“定不了”，原因记在 why 里
        lab, why = {}, OrderedDict()
        for _, members in order:
            for mid in members:
                l, bad = side_label(e, mid, traits), []
                if l is None:
                    bad.append("%s 的 %s 取值无法判定（特性档案里是未知）" % (mid, e["sides"]["key"]))
                else:
                    for feat, want in (e["sides"][l].get("when") or {}).items():
                        v = traits.get(mid, {}).get(feat)
                        if v is None:
                            bad.append("%s 的 %s 取值无法判定（特性档案里是未知）" % (mid, feat))
                        elif v != want:
                            bad.append("%s %s %s，而“%s”一侧只适用于%s %s 的机器"
                                       % (mid, "有" if v else "没有", feat, names[l], "有" if want else "没有", feat))
                lab[mid], why[mid] = (None if bad else l), bad
        problems = list(OrderedDict.fromkeys(b for mid in why for b in why[mid]))
        for gi, (rec, members) in enumerate(order):
            labels = {lab[x] for x in members}
            if len(labels) != 1:
                if not any(why[x] for x in members):
                    by = OrderedDict()
                    for x in members:
                        by.setdefault(names[lab[x]], []).append(x)
                    problems.append("组 %d（%s）的机器不在同一侧：%s" % (
                        gi + 1, "、".join(members),
                        "，".join("%s 一侧 %s" % (name, "%d 台" % len(xs) if len(xs) > 2 else "、".join(xs)) for name, xs in by.items())))
                continue
            l = labels.pop()
            if l is None:                 # 整组都定不了侧：原因已经在上面并进 problems 了
                continue
            problems += ["组 %d（%s，%s）：%s" % (gi + 1, "、".join(members), names[l], p)
                         for p in expect_problems(tc.unpack_result(rec), c, e["sides"][l])]
        sides = [{lab[x] for x in members} for _, members in order]
        if all(len(s) == 1 and None not in s for s in sides) and len(set().union(*sides)) != len(order):
            same = sorted((names[list(s)[0]], "组 %d" % (gi + 1)) for gi, s in enumerate(sides))
            problems.append("有两组在“%s”这一侧、结果却不同：%s" % (same[0][0], "、".join(g for _, g in same)))
        if not problems:
            return e, notes
        notes.append((e["id"], problems))
    return None, notes


def expect_text(exp, ir):
    """一侧的预期结果，一格文字。"""
    pc = "PC 在指令上" if exp["pc_offset"] == 0 else ("PC 在结尾的 BRK 上" if exp["pc_offset"] == "end" else "PC 偏移 %d" % exp["pc_offset"])
    parts = ["%s，si_code = %d" % (ir.SIGNAL_NAMES.get(exp["signo"], "信号 %d" % exp["signo"]), exp["si_code"]), pc]
    if exp.get("state") == "unchanged":
        parts.append("寄存器全不变")
    elif "changed" in exp:
        parts.append("只有 %s 可能变" % "、".join(exp["changed"]))
    if "mem_changed" in exp:
        parts.append("沙箱改动 %d 字节" % exp["mem_changed"])
    if exp.get("when"):
        parts.append("只适用于%s的机器" % "、".join("%s %s" % ("有" if want else "没有", feat) for feat, want in exp["when"].items()))
    return "，".join(parts)


def main():
    ap = argparse.ArgumentParser(description="多机对拍：同一份用例在多台机器上的结果逐条比较、按签名分组。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--cases", required=True, help="用例目录，里面要有 cases.bin 与 cases_meta.jsonl")
    ap.add_argument("--result", action="append", default=[], metavar="机器代号=results.bin",
                    help="可以重复、任意多个；默认取 <用例目录>/results/*.bin，文件名就是机器代号")
    ap.add_argument("--out", default=None, help="报告的输出路径；默认 <用例目录>/diff.md，- 表示只打到标准输出")
    ap.add_argument("--max-details", type=int, default=20, help="分歧明细最多列多少条（默认 20）")
    ap.add_argument("--profiles", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json"),
                    help="特性档案：各机支持的 FEAT_* 与行为特性（behavior_traits）；QEMU 的条目按 CPU 型号区分")
    ap.add_argument("--templates", default=os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl"),
                    help="模板库，判寄存器重叠与特性支持时查")
    ap.add_argument("--whitelist", default=os.path.join(EL0_MVP_DIR, "cross", "whitelist.jsonl"),
                    help="白名单文件（JSON Lines）；没有这个文件就是没有白名单")
    ap.add_argument("--semantics", default=os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl"),
                    help="指令行为语义 sidecar；白名单条目的 sem 筛选条件按它查")
    ap.add_argument("--json-out", default=None, metavar="路径",
                    help="另写一份 JSON：逐条分歧、各机非正常结束的用例、统计数字（给 gen/replay_diffs.py、gen/run_s2_stages.py 用）；不影响 diff.md 与退出码")
    ap.add_argument("--more-whitelist", action="append", default=[], metavar="路径",
                    help="追加的白名单文件（如 s2_boundary/whitelist_proposals.jsonl），可以重复；与 --whitelist 的条目一起参与解释，id 不能重复")
    args = ap.parse_args()

    ir = load_mod("inspect_results", "inspect_results.py")
    sc = load_mod("show_case", "show_case.py")
    tc = ir.load_testcase()
    cdir = args.cases
    with open(os.path.join(cdir, "cases_meta.jsonl"), "r", encoding="utf-8") as f:
        metas = [json.loads(line, object_pairs_hook=OrderedDict) for line in f]
    cases = list(tc.iter_testcases(os.path.join(cdir, "cases.bin")))
    n = len(cases)
    if len(metas) != n:
        sys.exit("两份文件的条数不一致：cases_meta.jsonl %d，cases.bin %d" % (len(metas), n))
    for i, (m, c) in enumerate(zip(metas, cases)):
        if not m["case_id"] == c["case_id"] == i or int(m["encoding"], 16) != c["code"][0]:
            sys.exit("第 %d 条的 case_id 或编码没有对齐" % i)
    with open(os.path.join(cdir, "cases.bin"), "rb") as f:
        cases_bytes = f.read()
    cases_fnv = tc.fnv1a64(cases_bytes)
    bucket = None
    if os.path.exists(os.path.join(cdir, "bucket.json")):
        with open(os.path.join(cdir, "bucket.json"), "r", encoding="utf-8") as f:
            bucket = json.load(f, object_pairs_hook=OrderedDict)
    real, emulators = load_profiles(args.profiles)
    prof_rel = os.path.relpath(os.path.abspath(args.profiles), EL0_MVP_DIR)
    if prof_rel.startswith(".."):
        prof_rel = os.path.abspath(args.profiles)
    ids = set(real) | set(emulators)
    whitelist = load_whitelist(args.whitelist, ids)
    wl_files = [(args.whitelist, len(whitelist))]                 # [(文件, 条数)]：报告里写明每个条目来自哪个文件
    wl_src = OrderedDict((e["id"], args.whitelist) for e in whitelist)
    for path in args.more_whitelist:
        more = load_whitelist(path, ids)
        dup = sorted({e["id"] for e in more} & set(wl_src))
        if dup:
            sys.exit("追加的白名单 %s 里有与别的文件重复的条目 id：%s（所有白名单文件合在一起要唯一）" % (path, "、".join(dup)))
        wl_files.append((path, len(more)))
        whitelist += more
        wl_src.update((e["id"], path) for e in more)
    sem = load_sem(args.semantics)
    if not sem and any("sem" in e for e in whitelist):
        sys.exit("白名单 %s 里有带 sem 筛选条件的条目，但指令行为语义 sidecar %s 里没有记录：用 python3 -I gen/build_semantics.py "
                 "重新生成，或者用 --semantics 指到它（否则这些条目一条用例都命中不了）" % (args.whitelist, args.semantics))
    wl_by_id = {e["id"]: e for e in whitelist}
    # 参与对拍的各台机器：支持的 FEAT_*（指令存在的前提）与行为特性（白名单按它分两侧）；QEMU 的结果按 .log 里的 -cpu 型号去找档案
    feats, traits, trait_evidence = OrderedDict(), OrderedDict(), OrderedDict()
    profile_of, cpu_model, log_info = OrderedDict(), OrderedDict(), OrderedDict()

    # 读入各台机器的结果。带文件头的先核对：机器代号、用例集哈希、条数，任何一件不对都不是这份用例集跑出来的
    paths = OrderedDict()
    for item in args.result:
        mid, sep, path = item.partition("=")
        if not sep or not path:
            sys.exit("--result 的写法是 机器代号=路径")
        paths[mid] = path
    if not paths:
        rdir = os.path.join(cdir, "results")
        if not os.path.isdir(rdir):
            sys.exit("%s 下没有 results/ 目录；或者用 --result 指定各台机器的结果文件" % cdir)
        for name in sorted(os.listdir(rdir)):
            if name.endswith(".bin") and not name.endswith("_mem.bin") and not name.endswith("_full.bin"):
                paths[name[:-4]] = os.path.join(rdir, name)      # *_mem.bin / *_full.bin 是内存记录，不是结果
    if len(paths) < 2:
        sys.exit("至少要有两台机器的结果才能对拍（现在 %d 台）" % len(paths))
    machines, raw, digest, headers, mems = list(paths), {}, {}, {}, {}
    size = tc.TESTRESULT_SIZE
    for mid, path in paths.items():
        header, data = tc.load_result_file(path)
        if header is not None:
            if header["machine_id"] != mid:
                sys.exit("%s 的 %s：文件头里的机器代号是 %r，与给它的代号 %r 不同，结果文件放错位置了"
                         % (mid, path, header["machine_id"], mid))
            if header["cases_fnv1a64"] != cases_fnv:
                sys.exit("%s 的 %s：文件头记的用例集哈希 0x%016X 与本目录 cases.bin 的 0x%016X 不同，不是这份用例跑出来的"
                         % (mid, path, header["cases_fnv1a64"], cases_fnv))
            if header["case_count"] != n:
                sys.exit("%s 的 %s：文件头记了 %d 条用例，本目录有 %d 条" % (mid, path, header["case_count"], n))
        headers[mid] = header
        if len(data) != n * size:
            sys.exit("%s 的 %s 长度是 %d 字节，应该是 %d 条 × %d 字节（用例集与结果不配套，或者没跑完）"
                     % (mid, path, len(data), n, size))
        raw[mid] = [data[i * size:(i + 1) * size] for i in range(n)]
        for i, rec in enumerate(raw[mid]):
            if rec[:4] != tc.TESTRESULT_MAGIC or struct.unpack_from("<I", rec, 8)[0] != i:
                sys.exit("%s 的 %s 第 %d 条记录的 magic 或 case_id 不对" % (mid, path, i))
        digest[mid] = hashlib.sha256(data).hexdigest()[:16]
        key, values, evidence, have, model, log = resolve_machine(mid, path, real, emulators, prof_rel)
        if have is not None:
            feats[mid], traits[mid], trait_evidence[mid] = have, values, evidence
        profile_of[mid], cpu_model[mid], log_info[mid] = key, model, log
        mem_file = tc.mem_path(path)
        if os.path.exists(mem_file):
            mm = tc.memdiffs_by_case(mem_file)
            if len(mm) != n or any(i not in mm for i in range(n)):
                sys.exit("%s 的 %s 有 %d 条记录，与结果文件的 %d 条对不上" % (mid, mem_file, len(mm), n))
            mems[mid] = mm
    unknown = [m for m in machines if m not in feats and not (bucket and bucket.get("kind") == "pool" and m in bucket["machines"])]
    by_construction = set(bucket["machines"]) if bucket and bucket.get("kind") == "pool" else set()

    # 模板库里各字段的类型（判寄存器重叠用）、特性条件（判是否支持用）、风险标签（写 JSON 用）；查不到的用例不检查重叠、单独计数
    kinds, clauses, risk = {}, {}, {}
    if os.path.exists(args.templates):
        with open(args.templates, "r", encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                kinds[row["uid"]] = {("%s@%d" % (b["name"], b["start"])): b["kind"] for b in row["bitfields"]}
                clauses[row["uid"]] = (row.get("feature_logic"), row.get("feature_clauses") or [])
                risk[row["uid"]] = OrderedDict((k, (row.get("semantics") or {}).get(k)) for k in RISK_KEYS)

    def risk_of(m):
        for uid in [m.get("uid")] + list(m.get("template") or []):
            if uid in risk:
                return risk[uid]
        return OrderedDict()

    def env_of(m):
        """元数据里任务六的字段（批次、骨架、环境组、FPCR、访存地址）和任务七的多指令字段；旧用例没有这些键就是空对象。"""
        return OrderedDict((k, m[k]) for k in S2_KEYS + CHAIN_KEYS if k in m)

    def kinds_of(m):
        if m.get("kind") == "pool" and m.get("uid") in kinds:
            return kinds[m["uid"]]
        for uid in m.get("template") or []:
            if uid in kinds:
                return kinds[uid]
        return None

    # 逐条分组
    agree = diverge = 0
    divergent, explained, no_peer, anomalies, overlap_hits, mem_bad = [], [], [], [], [], []
    non_ok, div_fields, notes_by_case, cat_count = [], {}, {}, OrderedDict((mid, Counter()) for mid in machines)
    near_miss = []                       # 没解释掉、但有筛选条件命中的白名单条目的分歧：[(case, [(条目 id, [对不上的地方…])])]
    unchecked = 0
    chain_n = 0                           # 多指令序列：不做单指令的操作数重叠检查（寄存器分区由 gen/insn_utils.py 的 check_seq 把关）
    unsupported, minority, tie = Counter(), Counter(), Counter()
    wl_hits = Counter()
    for i in range(n):
        m, c = metas[i], cases[i]
        groups, present = OrderedDict(), 0
        for mid in machines:
            rec = raw[mid][i]
            if mid not in by_construction and mid in feats and not supported(m, feats[mid], clauses):
                if unsupported_ok(tc.unpack_result(rec), c):
                    unsupported[mid] += 1
                else:
                    anomalies.append((i, mid))
                    groups.setdefault(rec, []).append(mid)
                    present += 1
            else:
                groups.setdefault(rec, []).append(mid)
                present += 1
            rec_u = tc.unpack_result(rec)
            if mid in mems:
                md = mems[mid][i]
                if not (md["flags"] & tc.MEM_DIFF_TRUNCATED) \
                        and tc.memdiff_changed(c["mem_seed"], md["chunks"]) != rec_u["mem_changed_bytes"]:
                    mem_bad.append((i, mid))
        cats = [ir.outcome({"m": m, "c": c, "r": tc.unpack_result(raw[mid][i])}) for mid in machines]   # 各机的结束方式类别
        for mid, cat in zip(machines, cats):
            cat_count[mid][cat] += 1
        if any(cat != "ok" for cat in cats):                       # 任务六的红线：非正常结束的用例逐条记下来
            non_ok.append(i)
        chain_n += m.get("kind") == "chain"
        hits = overlaps(m, kinds_of(m))
        if hits is None:
            unchecked += 1
        elif hits:
            overlap_hits.append((i, hits))
        if present >= 2 and len(groups) == 1:
            agree += 1
        elif len(groups) >= 2:
            diverge += 1
            order = sorted(groups.items(), key=lambda kv: (-len(kv[1]), machines.index(kv[1][0])))
            maj = order[0][1] if len(order[0][1]) > len(order[1][1]) else None
            if maj:
                minority.update(x for g in order[1:] for x in g[1])
            else:
                tie.update(x for g in order[1:] for x in g[1])
            fields_all = set()
            for gi in range(len(order)):
                for gj in range(gi + 1, len(order)):
                    a, b = tc.unpack_result(order[gi][0]), tc.unpack_result(order[gj][0])
                    fields_all |= set(diff_names(a, b))
                    if mem_changed(a, b):
                        fields_all.add("mem")
            div_fields[i] = sorted(fields_all, key=FIELD_NAMES.index)
            # 白名单：要有一条适用的条目，能把各组分到两侧、且每台机器的结果都符合所在一侧的预期，这条分歧才算被解释
            entry, notes = explain(order, c, whitelist, m, i, traits, tc, sem)
            if notes:
                notes_by_case[i] = notes
            if entry is not None:
                explained.append((i, order, entry["id"], div_fields[i]))
                wl_hits[entry["id"]] += 1
            else:
                divergent.append((i, order, maj))
                if notes:
                    near_miss.append((i, notes))
        else:
            no_peer.append(i)

    # 报告
    compared = agree + diverge
    L = ["# 多机对拍报告：%s" % os.path.basename(os.path.abspath(cdir)), "",
         "- 用例目录：`%s`；用例 %d 条；`cases.bin` 的 SHA-256 前 16 位 `%s`，FNV-1a 64 `0x%016X`"
         % (os.path.relpath(os.path.abspath(cdir), EL0_MVP_DIR), n,
            hashlib.sha256(cases_bytes).hexdigest()[:16], cases_fnv),
         "- 参与的机器（%d 台）：%s" % (len(machines), "、".join(machines))]
    if bucket:
        L.append("- 桶：%s（%s；成员 %s）" % (bucket["id"], {"pool": "指令池样本，成员按定义全都支持",
                                                      "faults": "故障用例"}.get(bucket.get("kind"), bucket.get("kind", "")),
                                          "、".join(bucket["machines"])))
    if unknown:
        L.append("- 注意：特性档案里没有 %s，没法判断它们是否支持各条用例，一律当作支持参与比较" % "、".join(unknown))
    # 白名单里按特性分两侧的条目引用到的特性；参与的机器里取值没登记的，相关的分歧没法解释
    need = list(OrderedDict.fromkeys(e["sides"]["key"] for e in whitelist if e["sides"]["kind"] == "feature"))
    for x in machines:
        if cpu_model.get(x):
            L.append("- `%s` 是 QEMU 的结果：`-cpu %s`（`%s` 记录），特性取档案 `%s` 里的 `%s`" % (
                x, cpu_model[x], os.path.relpath(os.path.abspath(log_info[x]["path"]), EL0_MVP_DIR), prof_rel, profile_of[x]))
            tool = (emulators.get(x, {}).get(cpu_model[x], {}).get("emulator") or {}).get("tool")
            if log_info[x]["qemu"] and tool and log_info[x]["qemu"] != tool:
                L.append("- 注意：`%s` 是在 %s 下跑的，档案是按 %s 探的，QEMU 版本不同" % (x, log_info[x]["qemu"], tool))
    for k in need:
        missing = [x for x in machines if traits.get(x, {}).get(k) is None]
        if missing:
            L.append("- 注意：%s 的 %s 取值无法判定（%s 的 behavior_traits 里是未知），按这个特性分两侧的白名单条目解释不了它们的分歧"
                     % ("、".join(missing), k, prof_rel))
    no_header = [x for x in machines if headers[x] is None]
    if no_header:
        L.append("- 没有文件头的结果文件（执行器第 1 版写的）：%s。核对不了它们的机器代号与用例集哈希" % "、".join(no_header))
    no_mem = [x for x in machines if x not in mems]
    if no_mem:
        L.append("- 没有内存记录的结果：%s。它们的内存只能比哈希与改动字节数，比不了改动的字节" % "、".join(no_mem))
    L += ["", "## 结论", "",
          "**有效对拍 %d 条：一致 %d 条，分歧 %d 条%s。**" % (compared, agree, diverge,
                                                       "（其中白名单解释 %d 条，未解释 %d 条）" % (len(explained), len(divergent))
                                                       if diverge else "")]
    if unsupported:
        L.append("")
        L.append("预期中的未定义指令（机器不支持该指令）%d 次：%s。" % (
            sum(unsupported.values()), "、".join("%s %d 条" % kv for kv in sorted(unsupported.items()))))
    if no_peer:
        L.append("")
        L.append("无法对拍的用例 %d 条：这台机器集合里支持它的不足两台。" % len(no_peer))
    if anomalies:
        L.append("")
        L.append("**预期不支持却不是未定义指令的 %d 条**（见下文）。" % len(anomalies))
    if mem_bad:
        L.append("")
        L.append("**内存记录与结果文件对不上的 %d 处**（见下文）。" % len(mem_bad))
    L += ["", ]
    L += table(["机器代号", "记录部分的 SHA-256（前 16 位）", "文件头（内核）", "内存记录", "属于少数派的条数", "平票的条数",
                "预期中的未定义指令"],
               [(m, digest[m], headers[m]["kernel"] if headers[m] else "无", "有" if m in mems else "无",
                 minority.get(m, 0), tie.get(m, 0), unsupported.get(m, 0)) for m in machines])
    L.append("")

    def pair_detail(i, m, c, order):
        """各组与组 1 之间不同的字段，以及两边都有内存记录时执行后内存逐字节不同的地方。"""
        out = []
        ref_mid, ref = order[0][1][0], tc.unpack_result(order[0][0])
        for gj, (rec, members) in enumerate(order[1:], 2):
            other = tc.unpack_result(rec)
            diffs = field_diffs(ref, other, c, ir)
            out.append("组 1 与组 %d 不同的字段（共 %d 项）：" % (gj, len(diffs)))
            out.append("")
            out += table(["字段", "组 1（%s）" % ref_mid, "组 %d（%s）" % (gj, members[0])], diffs)
            out.append("")
            if mem_changed(ref, other) and ref_mid in mems and members[0] in mems:
                ma, mb = mems[ref_mid][i], mems[members[0]][i]
                rows = mem_rows(ma, mb, tc.sandbox_image(c["mem_seed"]))
                out.append("执行后内存逐字节不同的地方（偏移相对沙箱起点；共 %d 处%s）：%s"
                           % (len(rows), "，下面列出前 64 处" if len(rows) > 64 else "",
                              "注意：有内存记录被截断，只比了记录下来的部分"
                              if (ma["flags"] | mb["flags"]) & tc.MEM_DIFF_TRUNCATED else ""))
                out.append("")
                out += table(["沙箱内偏移", "组 1（%s）执行后" % ref_mid, "组 %d（%s）执行后" % (gj, members[0])],
                             [("沙箱 + %#x" % off, "%02X" % a, "%02X" % b) for off, a, b in rows[:64]])
                out.append("")
        return out

    if divergent:
        L += ["## 分歧明细（%d 条%s）" % (len(divergent), "，下面列出前 %d 条" % min(args.max_details, len(divergent))
                                    if len(divergent) > args.max_details else ""), ""]
        for i, order, maj in divergent[:args.max_details]:
            m, c = metas[i], cases[i]
            L += ["### case %d：`%s`" % (i, ir.asm_text(m).replace("\t", " ")), "",
                  "编码 `%s`，模板 `%s`，所需特性：%s。" % (m["encoding"], ir.uid_short(m.get("uid") or ""),
                                                        "、".join(m.get("required_features") or []) or "无"), ""]
            for gi, (rec, members) in enumerate(order):
                label = "多数派" if maj and members is order[0][1] else ("少数派" if maj else "平票")
                L.append("- 组 %d（%s，%d 台）：%s" % (gi + 1, label, len(members), "、".join(members)))
            L.append("")
            L += pair_detail(i, m, c, order)
            L.append("用例视图（组 1 的 %s）：" % order[0][1][0])
            L.append("")
            L += ["    " + line for line in sc.render({"m": m, "c": c, "r": tc.unpack_result(order[0][0]),
                                                       "mem": mems.get(order[0][1][0], {}).get(i)}, ir, tc, False)]
            L.append("")

    if anomalies:
        L += ["## 预期不支持却不是未定义指令", "",
              "特性档案说这台机器没有该用例所需的特性，但它没有得到“未定义指令”的结果：" , ""]
        L += table(["case", "指令", "机器", "实际结束方式"],
                   [(i, ir.asm_text(metas[i]).replace("\t", " "), mid, outcome_text(tc.unpack_result(raw[mid][i]), metas[i], ir))
                    for i, mid in anomalies])
        L.append("")
    if mem_bad:
        L += ["## 内存记录与结果文件对不上", "",
              "内存记录的改动块里真正改动的字节数与 results.bin 记的改动字节数不同（两份文件不是同一次运行写出来的，或者执行器有问题）：", ""]
        L += table(["case", "指令", "机器", "results.bin 记的改动字节数", "内存记录里改动的字节数"],
                   [(i, ir.asm_text(metas[i]).replace("\t", " "), mid, tc.unpack_result(raw[mid][i])["mem_changed_bytes"],
                     tc.memdiff_changed(cases[i]["mem_seed"], mems[mid][i]["chunks"])) for i, mid in mem_bad[:args.max_details]])
        L.append("")
    if need:
        L += ["## 行为特性", "",
              "白名单里按特性分两侧的条目（`sides.by`）按下表的取值分。取值不手写：`probe/derive_features.py` 按声明式规则表 "
              "`probe/feat_rules.json`（由 `probe/gen_feat_rules.py` 从 Arm 机读规范与 Linux 内核文档生成）从各机探针的原始读数"
              "离线推导，记在 `%s` 各机条目的 `behavior_traits` 里；QEMU 的条目按 -cpu 型号区分，每一条都带依据。" % prof_rel, ""]
        L += table(["机器代号"] + need,
                   [(x,) + tuple("未知" if k not in traits.get(x, {}) else ("有" if traits[x][k] else "没有") for k in need)
                    for x in machines])
        L.append("")
        L += table(["机器代号", "特性", "依据"],
                   [(x, k, trait_evidence[x][k]) for x in machines for k in need if k in trait_evidence.get(x, {})])
        L += ["", ]
    L += ["## 白名单", ""]
    wl_rel = os.path.relpath(os.path.abspath(args.whitelist), EL0_MVP_DIR)
    if wl_rel.startswith(".."):
        wl_rel = os.path.abspath(args.whitelist)
    more = len(args.more_whitelist) > 0
    if not whitelist:
        L.append("`%s` 里没有条目：所有分歧都按未解释处理。" % wl_rel)
    elif more:
        L += ["白名单共 %d 条：" % len(whitelist) + "，".join(
            "`%s`（%d 条）" % (os.path.relpath(os.path.abspath(pth), EL0_MVP_DIR) if not os.path.relpath(
                os.path.abspath(pth), EL0_MVP_DIR).startswith("..") else os.path.abspath(pth), k) for pth, k in wl_files)
              + "；这次命中 %d 条，解释掉分歧 %d 条。" % (len(wl_hits), len(explained)), ""]
    else:
        L += ["白名单 `%s` 共 %d 条；这次命中 %d 条，解释掉分歧 %d 条。" % (wl_rel, len(whitelist), len(wl_hits), len(explained)),
              ""]
        L += ["性质：" + "；".join("`%s`（%s）" % kv for kv in RULE_TYPES.items()) + "。状态：" + "；".join("`%s`（%s）" % kv for kv in STATUSES.items())
              + "。feature_rule 按特性分两侧、条目里不出现机器代号；machine_exception 按机器分两侧。", ""]
        L += table(["条目", "性质", "状态", "版本范围", "适用范围", "两侧", "各侧的预期结果", "原因", "依据", "解释掉的分歧"],
                   [(e["id"] + ("（追加文件）" if more and wl_src[e["id"]] != args.whitelist else ""), e["rule_type"], e["status"],
                     e["version_scope"], scope_text(e),
                     " / ".join(text for _, text in side_names(e)),
                     "；".join("%s：%s" % (text, expect_text(e["sides"][lab], ir)) for lab, text in side_names(e)),
                     e["reason"], e["evidence"], wl_hits.get(e["id"], 0))
                    for e in whitelist])
        # 版本范围：按机器分的条目如果点名了这次参与的模拟器，核对它这次跑的版本在不在 version_scope 里；不在也照常对拍，只给出注意
        for e in whitelist:
            if e["sides"]["kind"] != "machine":
                continue
            for mid in machines:
                if mid not in e["sides"]["key"] or not cpu_model.get(mid):
                    continue
                # 这次运行用的模拟器和版本：以结果旁边 .log 里的 qemu: 一行为准，旧日志没写版本时退回档案里探针记的
                tool, ver = parse_tool_version(log_info[mid]["qemu"])
                p_tool, p_ver = parse_tool_version((emulators.get(mid, {}).get(cpu_model[mid], {}).get("emulator") or {}).get("tool"))
                in_scope = version_in_scope(e["version_scope"], tool or p_tool, ver or p_ver)
                if in_scope is False:
                    L.append("")
                    L.append("- 注意：条目 `%s` 点名了 `%s`，它的 version_scope 是 `%s`，而 `%s` 这次是在 %s 下跑的，超出了范围。"
                             "这条仍然参与解释；新版本里问题是否还在没有验证过，要作废或改范围请改白名单。" % (
                                 e["id"], mid, e["version_scope"], mid, log_info[mid]["qemu"]))

    def groups_text(eid, order):
        """被解释的分歧里各组的机器与所在的一侧，一格文字。"""
        names = dict(side_names(wl_by_id[eid]))
        out = []
        for _, members in order:
            labs = {side_label(wl_by_id[eid], x, traits) for x in members}
            out.append("%s（%s，%d 台）" % ("、".join(members), names.get(next(iter(labs)), "取值未知") if len(labs) == 1 else "不在同一侧",
                                         len(members)))
        return "；".join(out)

    if explained:
        L += ["", "被白名单解释的分歧 %d 条%s：" % (len(explained), "，下面列出前 %d 条" % min(args.max_details, len(explained))
                                                if len(explained) > args.max_details else ""), ""]
        L += table(["case", "指令", "各组的机器（所在一侧）", "用到的条目", "两侧不同的字段"],
                   [(i, ir.asm_text(metas[i]).replace("\t", " "), groups_text(eid, order), eid, "、".join(fields))
                    for i, order, eid, fields in explained[:args.max_details]])
    if near_miss:
        L += ["", "## 白名单条目适用、却没解释掉的分歧", "",
              "这些分歧有筛选条件命中的条目，但两侧对不上，所以按未解释处理。逐条看卡在哪：是机器的特性取值没登记、"
              "条目的预期结果写窄了，还是出现了新的差异类型。", ""]
        L += table(["case", "指令", "条目", "哪里对不上"],
                   [(i, ir.asm_text(metas[i]).replace("\t", " "), eid, "；".join(ps))
                    for i, notes in near_miss[:args.max_details] for eid, ps in notes])
    L += ["", "## 寄存器重叠检查", "",
          "操作数寄存器重叠（规范允许实现自选结果的组合）的用例：%d 条；没有模板信息、无法检查的 %d 条（负向用例、模板库里没有的指令，"
          "以及多指令序列 %d 条——序列的寄存器分区由 gen/insn_utils.py 的 check_seq 把关，每步也过了 check_insn）。"
          % (len(overlap_hits), unchecked, chain_n)]
    if overlap_hits:
        L.append("")
        L += table(["case", "指令", "说明"], [(i, ir.asm_text(metas[i]).replace("\t", " "), "；".join(h)) for i, h in overlap_hits])
    L += ["", "## 无法对拍的用例", "", "%d 条。" % len(no_peer)]
    if no_peer:
        L.append("")
        L += table(["case", "指令", "所需特性"],
                   [(i, ir.asm_text(metas[i]).replace("\t", " "), "、".join(metas[i].get("required_features") or []) or "无")
                    for i in no_peer[:args.max_details]])
    L.append("")

    if args.json_out:
        def rec_common(i):
            m = metas[i]
            return OrderedDict([("case", i), ("asm", ir.asm_text(m)), ("mnemonic", m.get("mnemonic")), ("uid", m.get("uid")),
                                ("encoding", m.get("encoding")), ("risk", risk_of(m)), ("env", env_of(m))])
        divs = []
        for status, lst in (("explained", explained), ("unexplained", divergent)):
            for item in lst:
                i, order = item[0], item[1]
                maj = order[0][1] if len(order[0][1]) > len(order[1][1]) else None
                rec = rec_common(i)
                rec.update([("status", status), ("majority", list(maj) if maj else []), ("tie", maj is None),
                            ("groups", [list(members) for _, members in order]),
                            ("fields", item[3] if status == "explained" else div_fields[i]),
                            ("whitelist", item[2] if status == "explained" else None),
                            ("near_miss", [[eid, list(ps)] for eid, ps in notes_by_case.get(i, [])]),
                            ("overlap", [h for j, h in overlap_hits if j == i])])
                divs.append(rec)
        nok = []
        for i in non_ok:
            m, c = metas[i], cases[i]
            rec = rec_common(i)
            outs = OrderedDict()
            for mid in machines:
                r = tc.unpack_result(raw[mid][i])
                outs[mid] = OrderedDict([("cat", ir.outcome({"m": m, "c": c, "r": r})), ("signo", r["signo"]), ("si_code", r["si_code"]),
                                         ("pc_offset", r["pc_offset"]), ("fault_addr", "0x%016X" % r["fault_addr"]),
                                         ("mem_changed_bytes", r["mem_changed_bytes"])])
            rec.update([("outcomes", outs), ("consistent", len({raw[mid][i] for mid in machines}) == 1)])
            nok.append(rec)
        j = OrderedDict([
            ("cases_dir", os.path.relpath(os.path.abspath(cdir), EL0_MVP_DIR)), ("cases", n), ("machines", list(machines)),
            ("bucket", bucket["id"] if bucket else None),
            ("cases_fnv1a64", "0x%016X" % cases_fnv), ("cases_sha256_16", hashlib.sha256(cases_bytes).hexdigest()[:16]),
            ("result_sha256_16", digest), ("kernel", OrderedDict((mid, headers[mid]["kernel"] if headers[mid] else None) for mid in machines)),
            ("compared", compared), ("agree", agree), ("diverge", diverge), ("explained", len(explained)), ("unexplained", len(divergent)),
            ("no_peer", len(no_peer)), ("anomalies", len(anomalies)), ("mem_bad", len(mem_bad)), ("overlap", len(overlap_hits)),
            ("unchecked", unchecked), ("chains", chain_n), ("unsupported", sum(unsupported.values())),
            ("outcome_by_machine", OrderedDict((mid, OrderedDict(sorted(cat_count[mid].items()))) for mid in machines)),
            ("whitelist_files", [OrderedDict([("path", pth), ("entries", k)]) for pth, k in wl_files]),
            ("whitelist_hits", OrderedDict(wl_hits)), ("divergences", divs), ("non_ok", nok),
            ("anomaly_cases", [[i, mid] for i, mid in anomalies]), ("mem_bad_cases", [[i, mid] for i, mid in mem_bad]),
        ])
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(j, f, ensure_ascii=False, indent=1)
            f.write("\n")

    text = "\n".join(L)
    out = args.out or os.path.join(cdir, "diff.md")
    if out == "-":
        print(text)
    else:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        rel = os.path.relpath(os.path.abspath(out), EL0_MVP_DIR)
        print("%s：%d 台机器，有效对拍 %d 条，一致 %d，分歧 %d%s%s%s%s → %s"
              % (os.path.basename(os.path.abspath(cdir)), len(machines), compared, agree, diverge,
                 "（白名单解释 %d 条）" % len(explained) if explained else "",
                 "，预期中的未定义指令 %d 次" % sum(unsupported.values()) if unsupported else "",
                 "，异常 %d 条" % len(anomalies) if anomalies else "",
                 "，内存记录对不上 %d 处" % len(mem_bad) if mem_bad else "",
                 rel if not rel.startswith("..") else os.path.abspath(out)))
    return 1 if divergent or anomalies or mem_bad else 0


if __name__ == "__main__":
    sys.exit(main())
