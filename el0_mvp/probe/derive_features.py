#!/usr/bin/env python3
"""derive_features.py —— 离线推导：探针采到的原始读数 + 声明式规则表 → 这台机器有哪些特性。

    python3 -I probe/derive_features.py --probe runs/<机器代号>/probe.json            # 打印推导结果（JSON）
    python3 -I probe/derive_features.py --probe runs/<机器代号>/probe.json --text      # 打印人读的汇总

探针（probe/probe_hw.c）只负责采集：ID 寄存器的原始值、HWCAP、核拓扑。判定全在这里做，规则变了不用重新编译、重新分发探针。
规则表 probe/feat_rules.json 由 gen_feat_rules.py 从 Arm 机读规范和 Linux 内核文档生成，分两部分：
  isa_features     模板库引用到的 FEAT_*，决定一条指令在不在
  behavior_traits  不决定指令在不在、但改变已有指令行为的特性（如 FEAT_LSE2），对拍工具按它给机器分两侧

每个特性有两个证据来源：
  ID    ：规范里该特性的定义式，例如 FEAT_LSE <=> UInt(ID_AA64ISAR0_EL1.Atomic) >= 2
  HWCAP ：Linux 文档里各 HWCAP 位对应的 ID 寄存器条件，例如 HWCAP_ATOMICS 即 Atomic >= 2

判定（与原来 probe_hw.c 里的逻辑逐条对应，结论分七类放进 isa_features）：
  supported   = both + id_only + hwcap_only      两边都说有；只有 ID 说有（内核的 HWCAP 没有声明，可能是内核太旧）；只有 HWCAP 能判定
  unsupported = no + mismatch                    两边都说没有或无从判断里有一个说没有；两边结论矛盾（不算支持，单列出来）
  unknown                                      两边都无从判断，按不支持处理
宁可漏、不可误报：没有确凿证据的特性一律不算支持；所有“只有一方证据”的情况都单独列出，供人工复核。

**EL0 读到的 ID 寄存器是内核仿真的值，不是硬件原值**：Linux 在未定义指令异常里替 EL0 仿真读系统寄存器的 `mrs`，返回全系统统一的
安全值；内核没有跟踪的编码、IMPLEMENTATION DEFINED 的字段、内核配置没有启用的特性所对应的字段，读出来都是 0（同一台机器上所有核
读到的相同，只有 MIDR 例外）。所以 ID 这边读到 0 不一定是硬件没有。现在这种情况判成“没有”而不是“未知”，已登记在 README 第 6 节
和第 12.2 节（实例：CIX P1 板上的 MTE，硅片实现了、内核没启用）。

也认旧版探针输出（schema_version 1：寄存器值在 id_registers.values 里），方便拿旧数据做回归比对。
"""
import argparse
import json
import os
import sys
from collections import OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RULES = os.path.join(EL0_MVP_DIR, "probe", "feat_rules.json")

YES, NO, UNKNOWN = 1, 0, -1
HOW_NAMES = ("both", "id_only", "hwcap_only", "mismatch", "no", "unknown")
HOW_BOTH, HOW_ID_ONLY, HOW_HWCAP_ONLY, HOW_MISMATCH, HOW_NO, HOW_UNKNOWN = range(6)
SUPPORTED_HOWS = (HOW_BOTH, HOW_ID_ONLY, HOW_HWCAP_ONLY)
HWCAP_WORDS = (0, 2, 3, 4)                  # 下标是 HWCAP 名字里的编号；对应 auxv 项 AT_HWCAP、AT_HWCAP2、AT_HWCAP3、AT_HWCAP4
HWCAP_CPUID_BIT = 11


def load_rules(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=OrderedDict)


def parse_hex(v):
    return int(v, 16) if isinstance(v, str) and v.startswith("0x") else None


class Readings:
    """一台机器的原始读数：ID 寄存器值（名字 → 整数，读不到的不在里面）、HWCAP 各字的值。"""

    def __init__(self, probe):
        self.regs = OrderedDict()
        slots = probe.get("raw_id_regs")
        if slots is not None:                                # 新版探针输出：全部槽位，值是 "0x…" / "sigill" / "no_cpuid"
            for s in slots:
                v = parse_hex(s.get("value"))
                if s.get("name") and v is not None:
                    self.regs[s["name"]] = v
        else:                                                # 旧版探针输出（schema_version 1）
            for name, v in (probe.get("id_registers") or {}).get("values", {}).items():
                v = parse_hex(v)
                if v is not None:
                    self.regs[name] = v
        self.hwcap, self.hwcap_ok = {}, {}
        for word in HWCAP_WORDS:
            key = "AT_HWCAP" if word == 0 else "AT_HWCAP%d" % word
            v = parse_hex((probe.get("hwcap") or {}).get(key))
            self.hwcap[word], self.hwcap_ok[word] = (v or 0), v is not None

    def hwcap_bit_set(self, word, bit):
        return word in self.hwcap_ok and self.hwcap_ok[word] and (self.hwcap[word] >> bit) & 1 == 1

    def hwcap_set_names(self, rules):
        return [h["name"] for h in rules["hwcap_all"] if self.hwcap_bit_set(h["word"], h["bit"])]

    def field(self, c):
        """条件 c 指的字段值（有符号的按有符号解释）；寄存器读不到返回 None。"""
        raw = self.regs.get(c["reg"])
        if raw is None:
            return None
        v = (raw >> c["shift"]) & ((1 << c["width"]) - 1)
        if c.get("signed") and (v >> (c["width"] - 1)) & 1:
            v -= 1 << c["width"]
        return v


def combine_and(a, b):
    """把两个结论按“与”合并：有一个“否”就是否；否则有一个“无从判断”就无从判断；否则是“是”。"""
    if NO in (a, b):
        return NO
    if UNKNOWN in (a, b):
        return UNKNOWN
    return YES


def same_field(a, b):
    return a["reg"] == b["reg"] and a["shift"] == b["shift"] and a["width"] == b["width"]


def id_cond_verdict(rd, c):
    if rd.regs.get(c["reg"]) is None:
        return UNKNOWN
    return YES if rd.field(c) >= c["value"] else NO


def hwcap_cond_verdict(rd, rules, c):
    """HWCAP 对某个 ID 条件（字段值 >= value）能说什么。
    内核对每个字段认识若干“阈值”，字段值达到哪个阈值就置哪个位，所以：
      有阈值 >= value 的位被置位             → 成立
      HWCAP 表里根本没有这个字段             → 无从判断（内核不认识这个字段）
      都没置位时分三种情况：
        字段值确实 < value                   → 不成立
        字段值 >= value，却没有任何位被置位  → 内核不认识这么高的取值，HWCAP 无从判断（不是“不支持”）
        读不到 ID 寄存器、无从核对字段值     → 只能相信内核认识这些位，判为不成立
    """
    yes = known = False
    for h in rules["hwcap_bits"]:
        if h["is_or"]:
            continue                                        # “或”形态的位不对应某一个具体条件
        for hc in h["conds"]:
            if same_field(hc, c):
                known = True
                if hc["value"] >= c["value"] and rd.hwcap_bit_set(h["word"], h["bit"]):
                    yes = True
    if yes:
        return YES
    if not known:
        return UNKNOWN
    if rd.regs.get(c["reg"]) is not None and rd.field(c) >= c["value"]:
        return UNKNOWN
    return NO


def judge(rd, rules, rule):
    """一条规则 → (id 结论, hwcap 结论, 最终结论, 依据类别)。"""
    if rule["conds"]:                                       # 规范里有定义式：ID 与 HWCAP 各按条件取“与”
        vid = vhw = YES
        for c in rule["conds"]:
            vid = combine_and(vid, id_cond_verdict(rd, c))
            vhw = combine_and(vhw, hwcap_cond_verdict(rd, rules, c))
    else:                                                   # 没有定义式：只看人工指定的 HWCAP 位（之间取“或”）
        manual = rule.get("manual_hwcap")
        vid = UNKNOWN
        vhw = NO if manual else UNKNOWN
        if manual:
            bit = next(h for h in rules["hwcap_all"] if h["name"] == manual[0])
            if rd.hwcap_bit_set(bit["word"], bit["bit"]):
                vhw = YES
    if vid == YES and vhw == YES:
        final, how = YES, HOW_BOTH
    elif (vid == YES and vhw == NO) or (vid == NO and vhw == YES):
        final, how = NO, HOW_MISMATCH                       # 两边矛盾：不算支持，列出来人工复核
    elif vid == YES:
        final, how = YES, HOW_ID_ONLY
    elif vhw == YES:
        final, how = YES, HOW_HWCAP_ONLY
    elif NO in (vid, vhw):
        final, how = NO, HOW_NO
    else:
        final, how = UNKNOWN, HOW_UNKNOWN
    return vid, vhw, final, how


def cond_text(rd, c):
    v = rd.field(c)
    return "%s.%s = %s" % (c["reg"], c["field"], "读不到" if v is None else ("0x%x" % v if c["width"] > 8 else str(v)))


def derive(probe, rules):
    """由探针输出与规则表推导出这台机器的特性。返回 OrderedDict：isa_features、behavior_traits、detail。"""
    rd = Readings(probe)
    groups = OrderedDict((name, []) for name in
                         ("supported", "unsupported", "unknown", "both", "id_only", "hwcap_only", "mismatch"))
    traits, detail = OrderedDict(), OrderedDict()
    for part, is_trait in (("isa_features", False), ("behavior_traits", True)):
        for rule in rules[part]:
            vid, vhw, final, how = judge(rd, rules, rule)
            word = {YES: "有", NO: "无", UNKNOWN: "?"}
            evidence = []
            if rule["conds"]:
                evidence.append("ID %s（%s）" % (word[vid], "、".join(cond_text(rd, c) + ("（有符号）" if c.get("signed") else "") + " >= %d" % c["value"]
                                                           for c in rule["conds"])))
                evidence.append("HWCAP %s（%s）" % (word[vhw], "、".join(rule["hwcap_related"]) or "没有对应的位"))
            else:
                evidence.append("ID ?（规范里没有可用的定义式）" if not rule.get("manual_hwcap") else
                                "HWCAP %s（人工指定 %s）" % (word[vhw], rule["manual_hwcap"][0]))
            if not is_trait:                                 # 行为特性不进 isa_features 的各组，只记在 behavior_traits 里
                if final == YES:
                    groups["supported"].append(rule["name"])
                elif final == NO:
                    groups["unsupported"].append(rule["name"])
                else:
                    groups["unknown"].append(rule["name"])
                if how != HOW_NO and how != HOW_UNKNOWN:   # no 归在 unsupported、unknown 归在 unknown 里，不另列
                    groups[HOW_NAMES[how]].append(rule["name"])
            detail[rule["name"]] = OrderedDict([("verdict", {YES: "yes", NO: "no", UNKNOWN: "unknown"}[final]), ("how", HOW_NAMES[how]),
                                                ("evidence", "；".join(evidence))])
            if is_trait:
                traits[rule["name"]] = OrderedDict([
                    ("value", True if final == YES else False if final == NO else None), ("how", HOW_NAMES[how]),
                    ("affects", rule["affects"]), ("evidence", "；".join(evidence))])
    return OrderedDict([
        ("machine_id", probe.get("machine_id")),
        ("isa_features", groups),
        ("behavior_traits", traits),
        ("detail", detail),
    ])


def print_text(probe, rules, d):
    rd = Readings(probe)
    print("机器：%s；ID 寄存器读到的 %d 个；HWCAP：%s" % (
        probe.get("machine_id"), len(rd.regs),
        "、".join("%s=0x%x" % ("AT_HWCAP" if k == 0 else "AT_HWCAP%d" % k, rd.hwcap[k]) for k in HWCAP_WORDS if rd.hwcap_ok[k])))
    f = d["isa_features"]
    print("指令存在的前提（isa_features）：支持 %d（both %d、id_only %d、hwcap_only %d），不支持 %d，无法判定 %d，矛盾 %d"
          % (len(f["supported"]), len(f["both"]), len(f["id_only"]), len(f["hwcap_only"]),
             len(f["unsupported"]), len(f["unknown"]), len(f["mismatch"])))
    for name in ("id_only", "hwcap_only", "mismatch", "unknown"):
        if f[name]:
            print("  %-10s %s" % (name, "、".join(f[name])))
    print("行为特性（behavior_traits）：")
    for name, t in d["behavior_traits"].items():
        print("  %-12s %-4s %-10s %s" % (name, {True: "有", False: "没有", None: "?"}[t["value"]], t["how"], t["evidence"]))
        print("  %-12s 影响：%s" % ("", t["affects"]))


def main():
    ap = argparse.ArgumentParser(description="由探针的原始读数离线推导 isa_features 与 behavior_traits。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--probe", required=True, help="probe_hw 输出的 JSON")
    ap.add_argument("--rules", default=DEFAULT_RULES, help="声明式规则表（默认 probe/feat_rules.json）")
    ap.add_argument("--text", action="store_true", help="打印人读的汇总")
    args = ap.parse_args()
    with open(args.probe, "r", encoding="utf-8") as f:
        probe = json.load(f, object_pairs_hook=OrderedDict)
    rules = load_rules(args.rules)
    d = derive(probe, rules)
    if args.text:
        print_text(probe, rules, d)
    else:
        json.dump(d, sys.stdout, ensure_ascii=False, indent=1)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
