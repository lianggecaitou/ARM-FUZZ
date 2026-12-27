#!/usr/bin/env python3
"""任务 B1：探查 ISA_A64_xml_A_profile-2026-09 的真实结构，并建立 JSON → XML 的精确映射。

XML 是外部输入：本脚本只读，以参数接收路径，不 cd 进数据目录。标签与属性不凭记忆，全部由
脚本自己统计后打印（日志开头就是结构清单）。

映射是多级的，逐级放宽，命中的级别记进结果：
    psname+encoding_name     JSON uid（"/" 换成 "."）== regdiagram@psname，且 encoding@name 相同
    psname+asm_template      psname 相同；别名页里多个编码可共用一个 regdiagram（如 MOV 的 32/64 位），
                             用别名自己的汇编模板区分
    operation_id+encoding    JSON operation_id == instructionsection@id，且 encoding@name 相同
    operation_id+asm_template 别名：页相同且汇编模板相同（同 iclass 内共用 psname 的其余变体）
    encoding_name            encoding@name 在全库唯一
    encoding_shape           助记符相同且 (mask, fixed, soft_mask, soft_value) 相同
    unmapped                 以上都命不中（XML 发行包里没有对应页或编码）

别名页（instructionsection@type="alias"）的 psname 是 "<父 iclass 的 psname>.<别名助记符>"，与 JSON 别名 uid
同构；它的 encoding@name 写法不固定（有 "MOV_ADD_32_addsub_imm" 也有 "bic_z_zi__and_z_zi_"），不能当键用。

一致性核对（真实指令要求完全相等；别名只要求 XML 图是 JSON 模板的细化）：
mnemonic、汇编模板（JSON 的 […] 与 XML 的 {…} 统一后比较）、mask、fixed、soft_mask、soft_value。

用法:
    python -I scripts/probe_xml_mapping.py --raw output/a64_templates_raw.jsonl \
        --xml-dir <ISA_A64_xml_A_profile-2026-09 目录> --out output/xml_mapping.json
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def log(msg=""):
    print(msg, flush=True)


def load_lib():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("isa_xml", os.path.join(SCRIPTS_DIR, "isa_xml.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inventory(x, release):
    """结构清单：只打印计数，不打印全文。"""
    log("XML 文件 %d 个：%s" % (len(release.files_scanned),
                              dict(Counter(p.section_type for p in release.pages.values()))))
    types = Counter(p.section_type for p in release.pages.values())
    n_ic = sum(len(p.root.findall("classes/iclass")) for p in release.pages.values())
    log("instructionsection：%s；iclass %d 个；encoding %d 个" % (dict(types), n_ic, len(release.encodings)))
    tag, attr = Counter(), defaultdict(Counter)
    cell_text = Counter()
    sections = Counter()
    desc_tags = Counter()
    per_ic_enc = Counter()
    for p in release.pages.values():
        if p.section_type not in ("instruction", "alias"):
            continue
        for el in p.root.iter():
            tag[el.tag] += 1
            for k in el.attrib:
                attr[el.tag][k] += 1
        for ic in p.root.findall("classes/iclass"):
            encs = ic.findall("encoding")
            per_ic_enc[len(encs)] += 1
            for ps in ic.findall("ps_section/ps/pstext"):
                sections[ps.get("section")] += 1
            for b in ic.find("regdiagram").findall("box"):
                for c in b.findall("c"):
                    t = (c.text or "").strip()
                    cell_text["变量(空)" if t == "" else "软固定" if t in ("(0)", "(1)") else t if t in ("0", "1", "x", "N", "Z") else "约束文本"] += 1
        for c in (p.root.find("desc") if p.root.find("desc") is not None else []):
            if c.tag not in ("brief", "authored"):
                desc_tags[c.tag] += 1
    log("iclass 内 encoding 数分布：%s" % dict(sorted(per_ic_enc.items())))
    log("伪代码节（iclass 级）：%s" % dict(sections))
    log("页级 Execute 段数分布：%s" % dict(Counter(len(p.execute_text) for p in release.pages.values()
                                                 if p.section_type == "instruction")))
    log("regdiagram 的 <c> 文本种类：%s" % dict(cell_text))
    log("<desc> 下的结构化标记：%s" % dict(desc_tags.most_common(14)))
    for t in ("box", "encoding", "explanation", "account", "definition", "alias_list", "aliasref", "aliasto",
              "equivalent_to", "aliascond", "pstext", "ps", "ps_section", "regdiagram", "iclass"):
        log("  <%-13s> %6d  属性: %s" % (t, tag[t], ", ".join("%s(%d)" % kv for kv in attr[t].most_common(8))))
    log("共享伪代码函数 %d 个；指令页引用到的不同函数 %d 个" % (
        len(release.shared_functions),
        len({l for e in release.encodings for l in sum(e.decode_callees, []) + sum(e.postdecode_callees, [])
             + sum(e.page.execute_callees, [])})))


def enc_name_of(r):
    return str(r["name"]) if not r["is_alias"] else "%s_%s" % (r["mnemonic"], r["alias_of"])


def norm_tmpl(s):
    """汇编模板规范化后再比较：去掉所有括号和空白，只比记号内容与顺序。

    JSON 与 XML 对同一段汇编语法的记法不同：可选部分 JSON 写 […]、XML 写 {…}；选择组 JSON 写 [a|b]、
    XML 写 (a|b)；"…2" 变体 JSON 写 FCVTN2、XML 写 FCVTN{2}；个别地方 JSON 省略了可选花括号。
    """
    return re.sub(r"[{}\[\]()\s]+", "", str(s or ""))


def match_record(r, release):
    """返回 (XML Encoding 或 None, 命中级别)。别名先按 psname 找候选，再用别名自己的汇编模板区分编码。"""
    uid_key = str(r["uid"]).replace("/", ".")
    name = enc_name_of(r)
    mask, fixed = int(r["encoding"]["mask"], 16), int(r["encoding"]["fixed"], 16)
    smask, sval = int(r["encoding"]["soft_mask"], 16), int(r["encoding"]["soft_value"], 16)
    mnem = str(r["mnemonic"]).lower()

    by_psname = release.by_psname.get(uid_key, [])
    cands = [e for e in by_psname if e.name == name]
    if cands:
        return cands[0], "psname+encoding_name"
    if by_psname:
        # 同一 psname 下有多个编码（如 MOV 的 32/64 位两个别名共用一个 regdiagram）
        by_tmpl = [e for e in by_psname if norm_tmpl(e.asm_template) == norm_tmpl(r["asm_template"])]
        if len(by_tmpl) == 1:
            return by_tmpl[0], "psname+asm_template"
        if len(by_psname) == 1:
            return by_psname[0], "psname"
    by_page = [e for e in release.encodings
               if (e.page.section_id == r["operation_id"] or e.page.file[:-4] == r["operation_id"]) and e.name == name]
    if by_page:
        return by_page[0], "operation_id+encoding_name"
    if r["is_alias"]:
        # 同一 iclass 里的多个别名编码共用 psname（取第一个变体的名字），其余变型只能靠页 + 汇编模板定位
        in_page = [e for e in release.encodings
                   if e.page.section_type == "alias"
                   and (e.page.section_id == r["operation_id"] or e.page.file[:-4] == r["operation_id"])
                   and norm_tmpl(e.asm_template) == norm_tmpl(r["asm_template"])]
        if len(in_page) == 1:
            return in_page[0], "operation_id+asm_template"
    if len(release.by_encoding_name.get(name, [])) == 1:
        return release.by_encoding_name[name][0], "encoding_name"
    shape = [e for e in release.encodings if (e.page.mnemonic or "").lower() == mnem
             and (e.mask, e.fixed, e.soft_mask, e.soft_value) == (mask, fixed, smask, sval)]
    if len(shape) == 1:
        return shape[0], "encoding_shape"
    return None, "unmapped"


def check_record(r, e):
    mask, fixed = int(r["encoding"]["mask"], 16), int(r["encoding"]["fixed"], 16)
    smask, sval = int(r["encoding"]["soft_mask"], 16), int(r["encoding"]["soft_value"], 16)
    xml_mnems = {(e.page.mnemonic or "").lower(), (e.page.alias_mnemonic or "").lower(),
                 (e.docvars.get("mnemonic") or "").lower(), (e.docvars.get("alias_mnemonic") or "").lower()}
    if e.asm_template:
        xml_mnems.add(norm_tmpl(e.asm_template.split()[0]).lower())   # "…2" 变体：页面 mnemonic 写基础名，汇编模板写 FCVTN{2}
    mnem = norm_tmpl(r["mnemonic"]).lower()
    checks = {
        "mnemonic": mnem in xml_mnems,
        "asm_template": norm_tmpl(r["asm_template"]) == norm_tmpl(e.asm_template),
    }
    if r["is_alias"]:
        # 别名图把别名条件里的取值也画成了固定位，所以只要求它是 JSON 模板（继承自父指令）的细化
        checks["mask"] = (e.mask & mask) == mask
        checks["fixed"] = (e.fixed & mask) == fixed
        checks["soft_mask"] = (e.soft_mask & smask) == (smask & (e.mask | e.soft_mask))
    else:
        checks["mask"] = e.mask == mask
        checks["fixed"] = e.fixed == fixed
        checks["soft_mask"] = e.soft_mask == smask
        checks["soft_value"] = e.soft_value == sval
    return checks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, help="上一阶段产出 a64_templates_raw.jsonl（只读）")
    ap.add_argument("--xml-dir", required=True, help="ISA_A64_xml_A_profile-2026-09 解压目录（只读）")
    ap.add_argument("--out", required=True, help="输出 xml_mapping.json")
    args = ap.parse_args()

    t0 = time.time()
    x = load_lib()
    release = x.Release(args.xml_dir)
    log("[%.1fs] 已载入 XML 发行包" % (time.time() - t0))
    log("\n===== XML 结构清单 =====")
    inventory(x, release)

    with open(args.raw, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    log("\n===== JSON → XML 映射（%d 条 JSON 记录）=====" % len(records))
    out, unmatched, claimed = {}, [], {}
    level_count = Counter()
    check_fail = defaultdict(list)
    for r in records:
        e, level = match_record(r, release)
        level_count[("alias" if r["is_alias"] else "real", level)] += 1
        if e is None:
            # 未匹配的原因：XML 里连这个 operation_id 的页都没有，还是有页但没有这个编码
            has_page = bool(release.by_section_id.get(r["operation_id"])) or any(
                p.file == r["operation_id"] + ".xml" for p in release.pages.values())
            same_shape = [x for x in release.encodings
                          if x.mask == int(r["encoding"]["mask"], 16) and x.fixed == int(r["encoding"]["fixed"], 16)]
            reason = "xml_release_lacks_page" if not has_page else "xml_release_lacks_encoding"
            unmatched.append({"uid": r["uid"], "name": r["name"], "mnemonic": r["mnemonic"], "is_alias": r["is_alias"],
                              "mask": r["encoding"]["mask"], "fixed": r["encoding"]["fixed"],
                              "operation_id": r["operation_id"], "required_features": r["required_features"],
                              "reason": reason, "xml_encodings_with_same_mask_fixed": [x.name for x in same_shape][:4]})
            continue
        claimed.setdefault(id(e), []).append(r["uid"])
        checks = check_record(r, e)
        for k, ok in checks.items():
            if not ok:
                check_fail[k].append(r["uid"])
        out[r["uid"]] = dict(e.keys(), is_alias=r["is_alias"], match_level=level, checks=checks,
                             xml={"mask": "0x%08X" % e.mask, "fixed": "0x%08X" % e.fixed,
                                  "soft_mask": "0x%08X" % e.soft_mask, "soft_value": "0x%08X" % e.soft_value})
    n_real = sum(1 for r in records if not r["is_alias"])
    n_alias = len(records) - n_real
    un_real = sum(1 for u in unmatched if not u["is_alias"])
    log("匹配级别：%s" % dict(sorted(level_count.items())))
    log("映射成功：%d / %d（真实指令 %d/%d，别名 %d/%d）"
        % (len(out), len(records), n_real - un_real, n_real, n_alias - (len(unmatched) - un_real), n_alias))
    log("一致性核对不一致的记录数：%s" % ({k: len(v) for k, v in check_fail.items()} or "无"))
    if unmatched:
        log("未匹配清单（%d 条，原因：%s）：" % (len(unmatched), dict(Counter(u["reason"] for u in unmatched))))
        for u in unmatched:
            log("  %-62s mnemonic=%-9s mask=%s fixed=%s features=%s"
                % (u["uid"], u["mnemonic"], u["mask"], u["fixed"], ",".join(u["required_features"])))
    dup = {k: v for k, v in claimed.items() if len(v) > 1}
    log("被多条 JSON 记录指向的同一 XML 编码：%d 个" % len(dup))
    for v in list(dup.values())[:10]:
        log("  %s" % v)
    orphans = [e for e in release.encodings if id(e) not in claimed]
    log("没有被任何 JSON 记录对应的 XML 编码：%d 个" % len(orphans))
    for e in orphans[:40]:
        log("  %-34s %-40s psname=%s" % (e.page.file, e.name, e.psname))
    xml_real = sum(1 for e in release.encodings if e.page.section_type == "instruction")
    xml_alias = len(release.encodings) - xml_real
    log("XML 编码总数 %d = 指令页 %d + 别名页 %d；JSON 真实指令 %d，别名 %d" % (len(release.encodings), xml_real, xml_alias, n_real, n_alias))

    meta = {
        "xml_dir": args.xml_dir,
        "json_records": len(records),
        "mapped": len(out),
        "unmatched": len(unmatched),
        "match_level_counts": {"%s/%s" % k: v for k, v in sorted(level_count.items())},
        "consistency_failures": {k: v for k, v in check_fail.items()},
        "xml_encodings": len(release.encodings),
        "xml_encodings_instruction_pages": xml_real,
        "xml_encodings_alias_pages": xml_alias,
        "xml_encodings_without_json_record": [{"xml_file": e.page.file, "encoding_name": e.name, "psname": e.psname}
                                               for e in orphans],
        "shared_json_records_on_same_xml_encoding": list(dup.values()),
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "records": out, "unmatched": unmatched}, f, ensure_ascii=False, indent=1)
    log("[%.1fs] 已写出 %s" % (time.time() - t0, args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
