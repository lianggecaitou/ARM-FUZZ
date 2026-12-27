"""gen_buckets.py —— 以模板为中心的多机分桶：每条模板看它被哪些成员支持，支持集合相同的模板合成一个桶，
每个桶生成一份共用的 cases.bin，交给 gen/run_buckets.py 分发到成员真机执行、cross/qemu/run_qemu.sh 跑模拟器、
gen/diff_results.py 多方对拍。

    python3 -I gen/gen_buckets.py --out-dir cross_campaigns/<名字>                          # ssh_targets.txt 里的全部机器
    python3 -I gen/gen_buckets.py --out-dir cross_campaigns/<名字> --emulator qemu-aarch64@max
    python3 -I gen/gen_buckets.py --out-dir <目录> --machines zgc-9079,kunpeng920
    python3 -I gen/gen_buckets.py --out-dir <目录> --min-machines 1                         # 只有一台成员的桶也出包（默认要 ≥ 2）
    python3 -I gen/gen_buckets.py --out-dir cross --naming number                           # 旧的编号方式，只用来重写冻结的旧基线

输出在 --out-dir 下。分桶是无状态的：目录里的内容只由参与的成员、它们的特性档案、模板库、指令行为语义 sidecar 和随机种子决定。
    campaign.json         这次分桶的输入：参与的成员（模拟器带 CPU 型号）、绑核配置、种子、模板库 / 档案 / sidecar 的哈希
    buckets.md            桶的索引：桶名、成员、模板数、特性交集、各成员与各桶多出来的特性
    faults/               23 条故障用例（gen/fault_cases.py），每个成员都跑
    b_<8 位十六进制>/      支持集合不同的模板各一个桶：bucket.json、cases.bin、cases_meta.jsonl、gen_info.json

桶名是成员集合的哈希：把成员排序后用逗号连起来，取 SHA-1 的前 8 位十六进制。同样的成员集合永远是同一个桶名；
加一台机器、给模拟器换一个 CPU 型号，都是另一个桶。不维护任何编号状态。目录里已有的、这次不再出现的旧桶原样保留
（里面的结果不删），在 buckets.md 里列出来。el0_mvp/cross 是冻结的旧基线（b01–b05、faults），默认不往里写。

成员有两种。真机的代号来自 machines/ssh_targets.txt，特性来自它在 machines/hardware_profiles.json 里的条目。
模拟器用 --emulator 给出它档案里的键（如 qemu-aarch64@max）：它照样参与分桶——按档案里的特性算支持集合、参与特性交集，
所以成员里有它的桶里每条用例它也支持；它的结果不由 gen/run_buckets.py 分发，而是用
cross/qemu/run_qemu.sh --dir <输出目录> --cpu <型号> 在本机跑。

一个模板是否被某个成员支持，用的就是 gen_single.py 给单机筛指令池的那套判断（select_pool），
所以每个桶里的模板在它的每台成员机器上都在各自的指令池里。暂存队列（哪些模板整族挂起、不参与分桶）和
访存对齐规则都读自指令行为语义 sidecar（data/instruction_semantics_v1.jsonl，--semantics），这里和 gen_single.py 里都不写名单。
实例化时会用到机器特性（少数模板的特性条件里混着位域取值），所以桶用成员特性的交集来生成，
保证同一份用例在每台成员机器上都是合法编码。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))


def load_gen_single():
    """按路径载入 gen_single.py（用 -I 运行时脚本目录不在 sys.path 里），复用它筛指令池与实例化的代码。"""
    spec = importlib.util.spec_from_file_location("gen_single", os.path.join(GEN_DIR, "gen_single.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_targets(path):
    """读 machines/ssh_targets.txt：机器代号 → {userhost, port, pin_cpu}。一行是

        机器代号  登录名@主机  端口  [key=value …]  说明

    可选项写在端口之后（可以不写，只有前三项的旧写法照样认）：pin_cpu=<CPU 列表> 表示这台机器上的东西一律先用
    taskset -c <CPU 列表> 绑核再跑。以 # 开头的行是注释或暂不参与的机器；# 之后、以及可选项之后的文字只是说明。"""
    targets = OrderedDict()
    if not os.path.exists(path):
        return targets
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.split("#", 1)[0].split()
            if len(parts) < 3:
                continue
            t = OrderedDict([("userhost", parts[1]), ("port", parts[2]), ("pin_cpu", None)])
            for tok in parts[3:]:
                if "=" not in tok:
                    break                                   # 说明文字从这儿开始
                k, _, v = tok.partition("=")
                if k != "pin_cpu" or not v.strip():
                    sys.exit("%s：%s 那一行不认识可选项 %s（现在只认 pin_cpu=<CPU 列表>）" % (path, parts[0], tok))
                t["pin_cpu"] = v.strip()
            targets[parts[0]] = t
    return targets


def bucket_hash(members):
    """桶名：成员排序后用逗号连起来，取 SHA-1 的前 8 位十六进制。同样的成员集合永远是同一个桶名。"""
    return "b_" + hashlib.sha1(",".join(sorted(members)).encode("utf-8")).hexdigest()[:8]


def existing_ids(out_dir):
    """目录里已有的桶名（有 bucket.json 的子目录），不含 faults。"""
    if not os.path.isdir(out_dir):
        return set()
    return {name for name in os.listdir(out_dir)
            if name != "faults" and os.path.exists(os.path.join(out_dir, name, "bucket.json"))}


def key_of_member(x):
    """算桶名时这个成员算什么：真机是代号，模拟器是它档案里的键（带 CPU 型号）。"""
    return x["key"] if x["emulator"] else x["id"]


def member_name(x):
    """索引里成员的写法：真机是 `代号`，模拟器是 `代号@型号`（算桶名用的就是后者）。"""
    return "`%s`" % (x["key"] if x["emulator"] else x["id"])


def emulators_of(members, ids):
    """这批成员里的模拟器：机器代号 → {profile: 档案键, cpu_model: CPU 型号}。"""
    return OrderedDict((x["id"], OrderedDict([("profile", x["key"]), ("cpu_model", x["emulator"]["cpu_model"])]))
                       for x in members if x["emulator"] and x["id"] in ids)


def md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(md_cell(x) for x in row) + " |" for row in rows]
    return out


def feature_counts(pool):
    c = Counter(f for r in pool for f in sorted(set(r["required_features"])))
    return c


def main():
    gs = load_gen_single()                       # 默认参数里要用 gen_single 的常量，所以先载入
    ap = argparse.ArgumentParser(description="以模板为中心的多机分桶出包（桶名是成员集合的哈希）。",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--out-dir", required=True,
                    help="输出目录，一次对拍一个（如 cross_campaigns/all7_smoke）；el0_mvp/cross 是冻结的旧基线，默认不往里写")
    ap.add_argument("--naming", choices=("hash", "number"), default="hash",
                    help="桶怎么起名：hash（默认）是成员集合的哈希 b_xxxxxxxx；number 是旧的 b01、b02 顺次编号")
    ap.add_argument("--emulator", action="append", default=[], metavar="档案键",
                    help="参与分桶的模拟器，写成它档案里的键（如 qemu-aarch64@max），可以重复；它的结果由 run_qemu.sh 在本机跑")
    ap.add_argument("--machines", help="参与的真机代号，逗号分隔；默认是 ssh_targets.txt 里没被注释掉的机器")
    ap.add_argument("--min-machines", type=int, default=2, help="成员数少于这个值的桶不出包（默认 2；模拟器也算成员）")
    ap.add_argument("--seed", type=int, default=20261211, help="随机种子（默认 20261211）")
    ap.add_argument("--templates", default=os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl"))
    ap.add_argument("--profiles", default=os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json"))
    ap.add_argument("--semantics", default=gs.SEMANTICS_PATH, help="指令行为语义 sidecar（暂存队列与访存对齐规则在这里）")
    ap.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"))
    ap.add_argument("--llvm-mc", default=None, help="llvm-mc 的路径；默认在 PATH 里找")
    ap.add_argument("--no-llvm", action="store_true", help="不做解码核对")
    args = ap.parse_args()

    frozen = os.path.realpath(os.path.join(EL0_MVP_DIR, "cross"))
    out_dir = os.path.realpath(args.out_dir)
    if out_dir == frozen:
        if args.naming != "number":
            sys.exit("el0_mvp/cross 是冻结的旧基线（b01–b05、faults），动态分桶不往里写：用 --out-dir 指到别的目录"
                     "（如 cross_campaigns/<名字>）。确实要按旧的编号方式重写它，显式写 --out-dir cross --naming number")
    elif out_dir.startswith(frozen + os.sep):
        sys.exit("el0_mvp/cross 是冻结的旧基线，不在它里面建子目录：换一个 --out-dir（如 cross_campaigns/<名字>）")

    tc = gs.load_testcase()
    with open(args.profiles, "r", encoding="utf-8") as f:
        profiles = json.load(f, object_pairs_hook=OrderedDict)
    targets = load_targets(args.targets)
    real_ids = [m.strip() for m in args.machines.split(",") if m.strip()] if args.machines else \
        [m for m in targets if isinstance(profiles.get(m), dict) and profiles[m].get("kind") != "emulator"]
    members = []                                   # 每个成员：id（结果文件用的机器代号）、key（档案里的键）、pin_cpu
    for m in real_ids:
        if m not in profiles or profiles[m].get("kind") == "emulator":
            sys.exit("hardware_profiles.json 里没有真机 %s：先用 README 第 5 节的一键流程跑一遍它" % m)
        members.append(OrderedDict([("id", m), ("key", m), ("emulator", None), ("pin_cpu", (targets.get(m) or {}).get("pin_cpu"))]))
    for key in args.emulator:
        e = profiles.get(key)
        if not isinstance(e, dict) or e.get("kind") != "emulator":
            sys.exit("--emulator %s：hardware_profiles.json 里没有这个模拟器的档案。先用 cross/qemu/run_probe.sh --cpu <型号> --profile 生成"
                     "（键是 qemu-aarch64@<CPU 型号>）" % key)
        if e["machine_id"] in [x["id"] for x in members]:
            sys.exit("--emulator %s：%s 既是真机又是模拟器的代号" % (key, e["machine_id"]))
        members.append(OrderedDict([("id", e["machine_id"]), ("key", key), ("emulator", e["emulator"]), ("pin_cpu", None)]))
    ids = [x["id"] for x in members]
    if len(members) < 2:
        sys.exit("至少要有两个成员才能对拍（真机，或者真机加 --emulator）")
    feats = {x["id"]: set(profiles[x["key"]]["feats"]) for x in members}
    rows = gs.load_templates(args.templates)
    templates_sha = gs.sha256_of(args.templates)
    sem = gs.load_semantics(args.semantics)      # 暂存队列与访存对齐规则来自 sidecar
    semantics_sha = gs.sha256_of(args.semantics)

    # 每条模板的支持集合
    support = {r["uid"]: [] for r in rows}
    for x in members:
        pool = gs.select_pool(rows, feats[x["id"]], sem)[0]
        for r in pool:
            support[r["uid"]].append(x["id"])
    buckets = OrderedDict()                      # 成员代号元组 → 模板列表，保持模板库里的顺序
    single, nobody = Counter(), []
    suspended = Counter()                        # 暂存队列：整族挂起的模板不参与分桶，也不算“没有人支持”
    for r in rows:
        group = gs.suspended_by(r, sem)
        if group:
            suspended[group] += 1
            continue
        s = tuple(m for m in ids if m in support[r["uid"]])
        if not s:
            nobody.append(r)
        elif len(s) < args.min_machines:
            single[(s, tuple(sorted(set(r["required_features"]))))] += 1     # 成员不足的模板：不出包，在索引里单独说明
        else:
            buckets.setdefault(s, []).append(r)

    # 桶名。哈希方式：成员集合（按档案里的键）的哈希，不需要任何状态；编号方式：按“成员多的在前”顺次编号
    os.makedirs(out_dir, exist_ok=True)
    order = sorted(buckets, key=lambda s: (-len(s), s))
    name_of = OrderedDict()
    if args.naming == "hash":
        for s in order:
            name_of[s] = bucket_hash(key_of_member(x) for x in members if x["id"] in s)
        if len(set(name_of.values())) != len(name_of):
            sys.exit("两个不同的成员集合算出了同一个桶名（前 8 位哈希撞了）：%s" % "、".join(name_of.values()))
    else:
        by_set, used = existing_buckets(out_dir)
        next_no = 1
        for s in order:
            if frozenset(s) not in by_set:
                while "b%02d" % next_no in used:
                    next_no += 1
                by_set[frozenset(s)] = "b%02d" % next_no
                used.add("b%02d" % next_no)
            name_of[s] = by_set[frozenset(s)]

    llvm_cmd = None
    if not args.no_llvm:
        exe = args.llvm_mc or shutil.which("llvm-mc")
        if exe:
            llvm_cmd = [exe] + gs.LLVM_FLAGS
        else:
            print("警告：找不到 llvm-mc，候选编码不做解码核对", file=sys.stderr)
    llvm_info = None
    if llvm_cmd:
        llvm_info = OrderedDict([
            ("cmd", " ".join(llvm_cmd)),
            ("version", subprocess.run([llvm_cmd[0], "--version"], capture_output=True, text=True).stdout.splitlines()[0]),
        ])

    # 各桶出包
    index = []
    for members_b in order:
        bid = name_of[members_b]
        bdir = os.path.join(out_dir, bid)
        os.makedirs(bdir, exist_ok=True)
        feats_b = set.intersection(*(feats[m] for m in members_b))
        pool = buckets[members_b]
        blobs, metas, info = gs.build_cases(pool, feats_b, args.seed, llvm_cmd, tc, sem)
        info["llvm"] = llvm_info
        info["templates"] = os.path.abspath(args.templates)
        info["templates_sha256"] = templates_sha
        info["semantics"], info["semantics_sha256"] = os.path.abspath(args.semantics), semantics_sha
        old = os.path.join(bdir, "bucket.json")
        created = time.strftime("%Y-%m-%dT%H:%M:%S")
        if os.path.exists(old):
            with open(old, "r", encoding="utf-8") as f:
                created = json.load(f, object_pairs_hook=OrderedDict).get("created", created)
        desc = OrderedDict([
            ("kind", "pool"),
            ("id", bid),
            ("created", created),
            ("hash_key", ",".join(sorted(key_of_member(x) for x in members if x["id"] in members_b))),   # 算桶名用的成员集合
            ("machines", list(members_b)),
            ("not_members", [m for m in ids if m not in members_b]),
            ("emulators", emulators_of(members, members_b)),
            ("features", sorted(feats_b)),                      # 成员特性的交集，实例化时用的就是它
            ("seed", args.seed),
            ("templates", os.path.abspath(args.templates)),
            ("templates_sha256", templates_sha),
            ("pool_templates", len(pool)),
            ("cases", info["cases"]),
            ("by_feature", OrderedDict(feature_counts(pool).most_common())),
            ("templates_uids", [r["uid"] for r in pool]),
        ])
        with open(os.path.join(bdir, "cases.bin"), "wb") as f:
            f.write(b"".join(blobs))
        with open(os.path.join(bdir, "cases_meta.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(metas) + "\n")
        with open(os.path.join(bdir, "gen_info.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
            f.write("\n")
        with open(old, "w", encoding="utf-8") as f:
            json.dump(desc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        index.append(desc)
        print("桶 %s：成员 %d 个（%s），%d 条模板，%d 条用例 → %s"
              % (bid, len(members_b), "、".join(members_b), len(pool), info["cases"], os.path.relpath(bdir, EL0_MVP_DIR)))

    # 故障用例桶：每台机器都跑；元数据里补上每条指令所需的特性（按编码在模板库里反查），对拍时才能把
    # “这台机器本来就不支持这条指令”归为预期中的差异
    fdir = os.path.join(out_dir, "faults")
    subprocess.run([sys.executable, "-I", os.path.join(GEN_DIR, "fault_cases.py"), "--out-dir", fdir], check=True)
    meta_path = os.path.join(fdir, "cases_meta.jsonl")
    with open(meta_path, "r", encoding="utf-8") as f:
        fmetas = [json.loads(line, object_pairs_hook=OrderedDict) for line in f]
    unfound = []
    for m in fmetas:
        # 模板库的位串里除了 0/1/x，还用字母标记随变体变化的位（例如 32 位与 64 位变体不同的那几位），一律当通配
        bits = format(int(m["encoding"], 16), "032b")
        hits = [r for r in rows if r["mnemonic"] == m["mnemonic"]
                and all(p not in "01" or p == b for b, p in zip(bits, r["encoding"]["bitstring"]))]
        if hits:
            m["required_features"] = sorted({f for r in hits for f in r["required_features"]})
            m["feature_logic"] = "all_of" if all(r["feature_logic"] == "all_of" for r in hits) else (
                "none" if all(r["feature_logic"] == "none" for r in hits) else "mixed")
            m["template"] = sorted({r["uid"] for r in hits})
        else:
            unfound.append("%d %s" % (m["case_id"], m["asm"].replace("\t", " ")))
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(m, ensure_ascii=False) for m in fmetas) + "\n")
    fdesc_path = os.path.join(fdir, "bucket.json")
    created = time.strftime("%Y-%m-%dT%H:%M:%S")
    if os.path.exists(fdesc_path):
        with open(fdesc_path, "r", encoding="utf-8") as f:
            created = json.load(f, object_pairs_hook=OrderedDict).get("created", created)
    with open(fdesc_path, "w", encoding="utf-8") as f:
        json.dump(OrderedDict([("kind", "faults"), ("id", "faults"), ("created", created), ("machines", list(ids)),
                               ("not_members", []),
                               ("emulators", emulators_of(members, ids)),
                               ("source", "gen/fault_cases.py"),
                               ("cases", len(fmetas)),
                               ("required_features_by_case", OrderedDict(
                                   ("%d" % m["case_id"], m.get("required_features", [])) for m in fmetas
                                   if m.get("required_features")))]),
                  f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("桶 faults：成员 %d 个，%d 条故障用例%s" % (len(ids), len(fmetas),
          "；模板库里没找到 %d 条的所需特性" % len(unfound) if unfound else ""))

    # 这次分桶的输入记在目录里：后来的人不用猜这些桶是按什么分出来的
    campaign = OrderedDict([
        ("created", time.strftime("%Y-%m-%dT%H:%M:%S")),
        ("naming", args.naming),
        ("min_machines", args.min_machines),
        ("seed", args.seed),
        ("templates", os.path.abspath(args.templates)),
        ("templates_sha256", templates_sha),
        ("profiles", os.path.abspath(args.profiles)),
        ("profiles_sha256", gs.sha256_of(args.profiles)),
        ("semantics", os.path.abspath(args.semantics)),
        ("semantics_sha256", semantics_sha),
        ("suspended", OrderedDict((g, OrderedDict([("family", meta["family"]), ("templates", suspended[g])]))
                                  for g, meta in sem.suspend_groups().items())),
        ("members", [OrderedDict([
            ("id", x["id"]), ("profile", x["key"]), ("kind", "emulator" if x["emulator"] else "machine"),
            ("cpu_model", x["emulator"]["cpu_model"] if x["emulator"] else None),
            ("tool", x["emulator"].get("tool") if x["emulator"] else None),
            ("pin_cpu", x["pin_cpu"]),
            ("kernel", profiles[x["key"]].get("kernel")),
            ("cpu", profiles[x["key"]]["cpu"]["name"]),
            ("feats", len(feats[x["id"]])),
            ("behavior_traits", OrderedDict((k, v["value"]) for k, v in (profiles[x["key"]].get("behavior_traits") or {}).items())),
        ]) for x in members]),
        ("buckets", [OrderedDict([("id", d["id"]), ("machines", d["machines"]), ("pool_templates", d["pool_templates"]),
                                  ("cases", d["cases"])]) for d in index] +
                    [OrderedDict([("id", "faults"), ("machines", list(ids)), ("pool_templates", None), ("cases", len(fmetas))])]),
    ])
    with open(os.path.join(out_dir, "campaign.json"), "w", encoding="utf-8") as f:
        json.dump(campaign, f, ensure_ascii=False, indent=1)
        f.write("\n")

    # 索引
    all_common = set.intersection(*(feats[m] for m in ids))
    L = ["# 多机对拍：桶的索引（`%s`）" % os.path.relpath(out_dir, EL0_MVP_DIR), "",
         "由 `gen/gen_buckets.py` 维护，输入记在同目录的 `campaign.json`。以模板为中心：每条模板看它被哪些成员支持"
         "（判断方法与单机筛指令池相同），支持集合相同的模板合成一个桶，共用一份 `cases.bin`，只在成员之间对拍。"]
    if args.naming == "hash":
        L += ["桶名是成员集合的哈希（成员排序后用逗号连起来，取 SHA-1 前 8 位；模拟器算它档案里的键）：同样的成员集合永远是同一个桶，"
              "不维护编号状态；目录里这次不再出现的旧桶原样保留。"]
    else:
        L += ["桶名是顺次编号（`--naming number`，旧方式）。"]
    L += ["成员不少于 `--min-machines`（这次是 %d，模拟器也算成员）的桶才出包。" % args.min_machines,
          "模板库 `%s` 的 SHA-256：`%s`；随机种子：%d" % (os.path.basename(args.templates), templates_sha, args.seed), "",
          "## 参与的成员（%d 个）" % len(members), ""]
    L += table(["成员", "类型", "CPU", "绑核（pin_cpu）", "内核", "支持的 FEAT_*（个）", "比全体交集多出的特性（个）"],
               [(x["id"], "QEMU，-cpu %s" % x["emulator"]["cpu_model"] if x["emulator"] else "真机",
                 profiles[x["key"]]["cpu"]["name"], x["pin_cpu"] or "不绑", profiles[x["key"]].get("kernel", ""),
                 len(feats[x["id"]]), len(feats[x["id"]] - all_common)) for x in members])
    L += ["", "全体成员的特性交集（%d 个）：%s" % (len(all_common), "、".join(sorted(all_common))), "",
          "各成员比全体交集多出的特性：" if len(members) > 1 else "", ""]
    for x in members:
        extra = sorted(feats[x["id"]] - all_common)
        if extra:
            L += ["- %s：%s" % (member_name(x), "、".join("`%s`" % f for f in extra))]
    L += ["", "## 桶", ""]
    L += table(["桶", "成员", "成员数", "特性交集（个）", "比全体交集多出的特性", "模板数", "用例数", "所需特性（模板数）"],
               [(d["id"], "、".join(member_name(next(x for x in members if x["id"] == m)) for m in d["machines"]),
                 len(d["machines"]), len(d["features"]), "、".join(sorted(set(d["features"]) - all_common)) or "无",
                 d["pool_templates"], d["cases"], "、".join("%s %d" % kv for kv in d["by_feature"].items()) or "无") for d in index])
    L += ["", "`faults` 桶是 23 条故障用例，每个成员都跑；对拍时“这台机器不支持该指令”按预期中的差异处理。", ""]
    emus = [x for x in members if x["emulator"]]
    if emus:
        L += ["模拟器的结果不在目标机上跑：" + "；".join(
            "`bash cross/qemu/run_qemu.sh --dir %s --cpu %s`" % (os.path.relpath(out_dir, EL0_MVP_DIR), x["emulator"]["cpu_model"])
            for x in emus) + "。", ""]
    if single:
        L += ["## 成员不足 %d 个、这次没有出包的模板" % args.min_machines, "",
              "它们没有足够的成员可对拍（要和模拟器比时加 `--emulator`，或者加 `--min-machines 1`）。", ""]
        L += table(["成员", "所需特性", "模板数"],
                   [("、".join(member_name(next(x for x in members if x["id"] == m)) for m in s), "、".join(f) or "无", n)
                    for (s, f), n in sorted(single.items(), key=lambda kv: (-kv[1], kv[0]))])
        L.append("")
    if nobody:
        feat = Counter(f for r in nobody for f in sorted(set(r["required_features"])))
        L += ["## 没有任何一个成员支持的模板：%d 条" % len(nobody), "",
              "缺得最多的特性：" + "、".join("%s %d" % kv for kv in feat.most_common(12)), ""]
    if suspended:
        L += ["## 暂存队列（整族挂起，不参与分桶）", "",
              "、".join("`%s` %d 条（%s）" % (g, suspended[g], sem.suspend_groups()[g]["family"])
                        for g in sem.suspend_groups() if suspended[g]) +
              "。挂起集合记在 sidecar `data/instruction_semantics_v1.jsonl` 里（suspend_group）；它们不是没人支持，是先不跑；"
              "原因和什么时候拿回来见 `README.md`“问题队列”一节。", ""]
    stale = sorted(existing_ids(out_dir) - {d["id"] for d in index})
    if stale:
        L += ["## 目录里已有的、这次不再出现的桶（保留不动，里面的结果没删）", "",
              "、".join("`%s`" % x for x in stale) + "。成员或档案变了，它们就不是这次分桶的结果了；要清掉请手动删。", ""]
    with open(os.path.join(out_dir, "buckets.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("已写入 %s" % os.path.relpath(os.path.join(out_dir, "buckets.md"), EL0_MVP_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
