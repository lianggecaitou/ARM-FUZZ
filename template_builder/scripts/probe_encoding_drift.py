#!/usr/bin/env python3
"""任务 A 的只读交叉检查：全失败指令是不是因为“规范与 LLVM 的编码不一致”。

llvm_validation.json 里 llvm_status == fail_all_new_feat 的指令，在 200 个合规样本上 LLVM 都解不出来。
这里换一个角度核实：把模板的固定位（含软固定位）翻转 1~2 位，看 LLVM 会不会在“邻近编码”上解出
助记符相同、操作数限定符也相同的指令。如果会，而且该邻近编码在 2026-09 JSON 里没有被别的模板占用，
说明规范改过编码而 LLVM 还按旧编码实现——这是“缺特性”之外另一种需要单独列出的失败原因。

只读取已有产出，不修改任何文件；除了 llvm-mc 不调用其他外部程序。

用法（数据是外部输入，用 -I 隔离模式运行，并以参数传路径）:
    python -I scripts/probe_encoding_drift.py --raw output/a64_templates_raw.jsonl \
        --validation output/llvm_validation.json --out output/encoding_drift_check.json
"""
import argparse
import importlib.util
import itertools
import json
import os
import re
import sys
import time

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
QUAL = re.compile(r"\.[0-9]*[a-z]+[0-9]*")
GENERIC_TYPE = re.compile(r"\.t[a-z0-9]?")       # <T> / <Ta> / <Tb> 这类泛型类型，LLVM 会写成具体类型


def log(msg=""):
    print(msg, flush=True)


def load_validator():
    sys.dont_write_bytecode = True
    path = os.path.join(SCRIPTS_DIR, "validate_with_llvm.py")
    spec = importlib.util.spec_from_file_location("validate_with_llvm", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def shape_of_operands(body):
    """操作数串 -> 每个操作数的限定符列表（如 "z0.h, [x0, z1.s, sxtw]" -> [['h'], [], ['s'], []]）。"""
    return [QUAL.findall(o) for o in body]


def template_shape(t):
    t = re.sub(r"(?<=\.)<[^<>]*>", "t", t)      # "<Zd>.<T>" 里的泛型类型 -> ".t"（通配）
    t = re.sub(r"<[^<>]*>", "R", t).lower()
    m = re.match(r"[^\s\[]*", t)                 # 助记符：开头到第一个空白或方括号
    return m.group(0), shape_of_operands(t[m.end():]) if t[m.end():].strip() else []


def llvm_shape(text):
    body = re.sub(r"#[^,\]\s]+", "#imm", text.split("//")[0].strip()).replace("\t", " ").lower()
    parts = body.split(None, 1)
    return parts[0], shape_of_operands(parts[1]) if len(parts) > 1 else []


def same_shape(want, got):
    wm, wq = want
    gm, gq = got
    if wm != gm or len(wq) != len(gq):
        return False
    for a, b in zip(wq, gq):
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if GENERIC_TYPE.fullmatch(x) or GENERIC_TYPE.fullmatch(y):
                continue
            if x != y:
                return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, help="a64_templates_raw.jsonl（只读）")
    ap.add_argument("--validation", required=True, help="llvm_validation.json（只读）")
    ap.add_argument("--out", default=None, help="结果写到这个 JSON（可选）")
    ap.add_argument("--batch", type=int, default=4000, help="每个 llvm-mc 子进程处理的编码数")
    args = ap.parse_args()

    t0 = time.time()
    v = load_validator()
    with open(args.raw, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    with open(args.validation, "r", encoding="utf-8") as f:
        validation = json.load(f)
    by_uid = {r["uid"]: r for r in records}
    shapes = [(r["uid"], int(r["encoding"]["mask"], 16), int(r["encoding"]["fixed"], 16)) for r in records]
    targets = [it for it in validation["instructions"] if it["llvm_status"] == "fail_all_new_feat"]

    cands = []                                   # (uid, word, 翻转的位, 填充方式)
    for it in targets:
        enc = by_uid[it["uid"]]["encoding"]
        mask, fixed = int(enc["mask"], 16), int(enc["fixed"], 16)
        smask, sval = int(enc["soft_mask"], 16), int(enc["soft_value"], 16)
        base = fixed | (sval & smask)
        varbits = v.FULL & ~(mask | smask)
        fills = [("zero", 0), ("first_sample", int(it["samples"][0]["word"], 16) & varbits)]
        fpos = v.positions(mask | smask)
        for fill_name, fill in fills:
            base_fill = base | fill
            for b in fpos:
                cands.append((it["uid"], base_fill ^ (1 << b), [b], fill_name))
            for b1, b2 in itertools.combinations(fpos, 2):
                cands.append((it["uid"], base_fill ^ (1 << b1) ^ (1 << b2), [b1, b2], fill_name))
    log("[%.1fs] 全失败指令 %d 条；邻近候选编码 %d 个（固定位单位翻转 + 两位翻转 × 2 种变量位填充）"
        % (time.time() - t0, len(targets), len(cands)))

    results, _, n_batches = v.run_llvm_mc([c[1] for c in cands], args.batch)
    log("[%.1fs] llvm-mc 子进程 %d 个" % (time.time() - t0, n_batches))

    hits = {}
    for (uid, word, bits, fill), res in zip(cands, results):
        if not res["decoded"] or not same_shape(template_shape(by_uid[uid]["asm_template"]), llvm_shape(res["text"])):
            continue
        covered = [u.split("/")[-1] for u, m, f in shapes if u != uid and word & m == f]
        hits.setdefault(uid, {}).setdefault((res["text"], tuple(bits)), {"covered_by_json": covered[:6], "fill": fill})

    drift = {uid: h for uid, h in hits.items()
             if any(not e["covered_by_json"] for e in h.values())}
    print("\n== 同助记符且同操作数限定符的邻近编码（全部被其他 JSON 模板占用 = 不是编码漂移）==")
    for it in targets:
        h = hits.get(it["uid"])
        if not h:
            continue
        print("  %-44s [%s]" % (it["name"], ",".join(it["features_not_proven_supported"])))
        for (text, bits), e in sorted(h.items(), key=lambda kv: (len(kv[0][1]), kv[0][1]))[:3]:
            print("      翻转位 %-9s -> %-38s JSON 占用: %s" % (",".join(map(str, bits)), text, e["covered_by_json"]))
    print("\n== 未被 2026-09 JSON 占用的邻近编码（编码漂移候选）==")
    for uid, h in drift.items():
        print("  %s" % by_uid[uid]["name"])
        for (text, bits), e in sorted(h.items(), key=lambda kv: (len(kv[0][1]), kv[0][1]))[:5]:
            print("      翻转位 %-9s -> %-38s JSON 占用: %s" % (",".join(map(str, bits)), text, e["covered_by_json"]))
    if not drift:
        print("  （无）")

    summary = {
        "validation": args.validation,
        "fail_all_new_feat_instructions": len(targets),
        "candidate_encodings": len(cands),
        "n_batches": n_batches,
        "instructions_with_neighbour_same_shape": len(hits),
        "encoding_drift_candidates": sorted(by_uid[u]["name"] for u in drift),
        "neighbours": {by_uid[u]["name"]: [{"llvm_text": t, "flipped_bits": list(b), "covered_by_json": e["covered_by_json"]}
                                            for (t, b), e in h.items()] for u, h in hits.items()},
    }
    log("\n结论：有“同助记符且同限定符”邻近编码的指令 %d 条；其中邻近编码未被 JSON 占用的（编码漂移候选）%d 条"
        % (len(hits), len(drift)))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
        log("已写出 %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
