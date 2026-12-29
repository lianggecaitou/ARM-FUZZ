"""gen/meta_tables.py —— 3B1 双表元数据的只读读取与兼容合并。

M2-b1 起，一批的元数据拆成：
  * seqs_meta.jsonl：每条链 1 行（uids / words / 锚点 / STLF / 是否含 FJCVTZS 等）；
  * cases_meta.jsonl：每条用例 1 行（case_id / seq_id / env / fpcr / seed / ea_anchor / tc_key）。

旧流程（单指令、M2-a）仍只有一个厚 cases_meta.jsonl。本模块让对拍、回放和测试按目录
自动识别两种布局；若只有旧文件则原样返回。
"""
import json
import os
from collections import OrderedDict


def read_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line, object_pairs_hook=OrderedDict))
    return rows


def load_case_metas(cases_dir):
    """读 cases_meta；如果旁边有 seqs_meta，就把链级字段合并进每条用例。

    返回值顺序与 cases.bin 的 case_id 顺序一致。旧单文件布局返回的行保持原样，
    不添加双表专属字段。
    """
    case_path = os.path.join(cases_dir, "cases_meta.jsonl")
    if not os.path.exists(case_path):
        raise FileNotFoundError(case_path)
    cases = read_jsonl(case_path)
    seq_path = os.path.join(cases_dir, "seqs_meta.jsonl")
    if not os.path.exists(seq_path):
        return cases
    seqs = read_jsonl(seq_path)
    seq_map = OrderedDict()
    for s in seqs:
        sid = s.get("seq_id")
        if sid in seq_map:
            raise ValueError("%s 里 seq_id %r 重复" % (seq_path, sid))
        seq_map[sid] = s
    merged = []
    for m in cases:
        sid = m.get("seq_id")
        if sid not in seq_map:
            raise ValueError("%s 里找不到 seq_id %r（%s）" % (seq_path, sid, case_path))
        s = seq_map[sid]
        x = OrderedDict(s)
        x.update(m)                       # 用例级字段（env、seed、tc_key 等）优先
        words = x.get("words") or []
        x["kind"] = x.get("kind") or "chain"
        if words:
            x["encoding"] = words[0]
        x["mnemonic"] = x.get("mnemonic") or "chain"
        x["uid"] = x.get("uid") or " ; ".join(x.get("uids") or [])
        # 热路径不写反汇编；对拍只需一个可读占位。回放会按 words 现场反汇编。
        x.setdefault("asm", "chain seq_id=%s (%d steps)" % (sid, int(x.get("insn_count") or 0)))
        merged.append(x)
    return merged


def load_seq_metas(cases_dir):
    p = os.path.join(cases_dir, "seqs_meta.jsonl")
    return read_jsonl(p) if os.path.exists(p) else []


def write_jsonl(path, rows, compact=False):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            json.dump(row, f, ensure_ascii=False, separators=(",", ":") if compact else None)
            f.write("\n")
