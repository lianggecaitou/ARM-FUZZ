#!/usr/bin/env python3
"""gen/run_chain_3b.py —— M2-b1 长跑编排器。

核心约束见《ARM功能性模糊测试，任务七（M2-b1）.md》：
  * 6 桶 × 2 轮，每批显式模式配额、全局连续 seq_id；
  * 双表元数据（seqs_meta + 薄 cases_meta）和按 words 现场反汇编的回放；
  * 批次内任意阶段可续跑、单机最多 3 次尝试、按机补跑；
  * 远端 <remote_dir>/m2_chain_3b_work/<machine>/<batch>/ 隔离，取回即远端清理；
  * 真机与全量 QEMU 分流，QEMU 异步单线程，in_flight 硬上限 W=2；
  * FJCVTZS 级联三级分类、按独立链计数的批次/全局熔断；
  * --mock-transport 供离线故障注入测试，不依赖 ssh。
"""
import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter, OrderedDict

sys.dont_write_bytecode = True
EL0_MVP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.dirname(os.path.abspath(__file__))
QEMU = "qemu-aarch64"
QEMU_BIN = "qemu-aarch64-static"
QEMU_RUNNER = os.path.join(EL0_MVP_DIR, "cross", "qemu", "runner_el0.static")
KP920 = ("kunpeng920", "firefly-9078")
SCHEMA_VERSION = 1
DEFAULT_SEED = 20261229
AUTO_PROFILE = "auto_sqrt_v1"
DEFAULT_ROUND_CHAINS = 10000
DEFAULT_MAX_BATCH_CASES = 40000
DEFAULT_MIN_BUCKET_SHARE = 0.02
DEFAULT_MAX_FLOOR_SUM = 0.40
MODE_RATIOS = (("general_dep", 0.50), ("stlf_chain", 0.25), ("flag_chain", 0.125), ("cross_domain_chain", 0.125))
GIB = 1024 ** 3
SIGNAL_KEYS = ("signo", "si_code", "pc_offset", "fault_addr")


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(GEN_DIR, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gc = load_mod("gen_chain", "gen_chain.py")
rp = load_mod("replay_diffs", "replay_diffs.py")
rb, tc, ir = rp.rb, rp.tc, rp.ir
mt = load_mod("meta_tables", "meta_tables.py")
QEMU_MEMBER = gc.EMU

PROFILES = OrderedDict([
    ("provisional_3b1", OrderedDict([
        ("rounds", 2),
        ("buckets", OrderedDict([
            ("b_c3deb2a3", OrderedDict([("chains", 1350), ("mode_quotas", [675, 338, 169, 168])])),
            ("b_ea0a20ce", OrderedDict([("chains", 900), ("mode_quotas", [450, 225, 113, 112])])),
            ("b_e7526744", OrderedDict([("chains", 300), ("mode_quotas", [150, 75, 38, 37])])),
            ("b_01a18228", OrderedDict([("chains", 210), ("mode_quotas", [105, 53, 26, 26])])),
            ("b_d1f70ac4", OrderedDict([("chains", 120), ("mode_quotas", [60, 30, 15, 15])])),
            ("b_e7d9a61e", OrderedDict([("chains", 120), ("mode_quotas", [60, 30, 15, 15])])),
        ])),
    ])),
    # 仅测试用：每桶 5 条链，四模式 2/1/1/1。不要用于正式试跑或外推。
    ("mock_small", OrderedDict([
        ("rounds", 2),
        ("buckets", OrderedDict([
            (bid, OrderedDict([("chains", 5), ("mode_quotas", [2, 1, 1, 1])]))
            for bid in ("b_c3deb2a3", "b_ea0a20ce", "b_e7526744", "b_01a18228", "b_d1f70ac4", "b_e7d9a61e")
        ])),
    ])),
    # 仅测试用：21 条链的单批，用来验证 BATCH_LIMIT 硬熔断。
    ("mock_fuse", OrderedDict([
        ("rounds", 1),
        ("buckets", OrderedDict([("b_d1f70ac4", OrderedDict([("chains", 21), ("mode_quotas", [10, 6, 3, 2])]))])),
    ])),
    # 仅测试用：每批 10 条链、3 轮，用来验证 TOTAL_LIMIT 跨批累计。
    ("mock_total", OrderedDict([
        ("rounds", 3),
        ("buckets", OrderedDict([("b_d1f70ac4", OrderedDict([("chains", 10), ("mode_quotas", [5, 3, 1, 1])]))])),
    ])),
])


def now_text():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_json_atomic(path, obj, compact=False):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_jsonl(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line, object_pairs_hook=OrderedDict))
    return rows


def write_bytes_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def compute_auto_sqrt_quotas(bucket_counts, round_chains=10000, min_share=0.02, max_floor_sum=0.40):
    """任务书 1.1 的 sqrt + Water-filling floor + Hamilton 最大余数法，原样实现。"""
    assert len(bucket_counts) > 0 and round_chains >= len(bucket_counts)
    eff_min = min(min_share, max_floor_sum / len(bucket_counts))
    raw_w = {bid: math.sqrt(max(1, n)) for bid, n in bucket_counts}

    frozen = {}
    unfrozen = set(raw_w.keys())
    while True:
        rem_share = 1.0 - sum(frozen.values())
        w_sum = sum(raw_w[bid] for bid in unfrozen)
        newly_frozen = [bid for bid in sorted(unfrozen) if rem_share * (raw_w[bid] / w_sum) < eff_min]
        if not newly_frozen:
            shares = dict(frozen)
            for bid in unfrozen:
                shares[bid] = rem_share * (raw_w[bid] / w_sum)
            break
        for bid in newly_frozen:
            frozen[bid] = eff_min
            unfrozen.remove(bid)

    exact = {bid: shares[bid] * round_chains for bid in shares}
    alloc = {bid: math.floor(exact[bid]) for bid in exact}
    rem = round_chains - sum(alloc.values())
    tie_order = sorted(exact.keys(), key=lambda bid: (-(exact[bid] - alloc[bid]), -raw_w[bid], bid))
    for bid in tie_order[:rem]:
        alloc[bid] += 1
    assert sum(alloc.values()) == round_chains
    return shares, alloc


def compute_mode_quotas(chains):
    """按任务书固定 50/25/12.5/12.5 比例，最大余数法取整；同余数按模式优先级 0→3。"""
    exact = [chains * r for _, r in MODE_RATIOS]
    alloc = [math.floor(x) for x in exact]
    rem = chains - sum(alloc)
    order = sorted(range(len(MODE_RATIOS)), key=lambda i: (-(exact[i] - alloc[i]), i))
    for i in order[:rem]:
        alloc[i] += 1
    assert sum(alloc) == chains
    return alloc


def split_chain_counts(chains, max_batch_chains):
    """超过单批链数上限时按任务书的 q,r 均匀切分：前 r 个 q+1，后 S-r 个 q。"""
    if chains <= max_batch_chains:
        return [chains]
    s = int(math.ceil(chains / float(max_batch_chains)))
    q, r = divmod(chains, s)
    return [q + 1] * r + [q] * (s - r)


def build_auto_quota_snapshot(bucket_counts, round_chains=10000, max_batch_cases=40000, min_share=0.02):
    """返回按 (-alloc, bucket_id) 排序的 computed_round_quotas 快照。"""
    max_batch_chains = max_batch_cases // 8
    shares, alloc = compute_auto_sqrt_quotas(bucket_counts, round_chains, min_share)
    counts = dict(bucket_counts)
    out = OrderedDict()
    for bid in sorted(alloc, key=lambda b: (-alloc[b], b)):
        sizes = split_chain_counts(alloc[bid], max_batch_chains)
        subs = []
        total_modes = [0] * len(MODE_RATIOS)
        multi = len(sizes) > 1
        for idx, n in enumerate(sizes):
            modes = compute_mode_quotas(n)
            for i, v in enumerate(modes):
                total_modes[i] += v
            subs.append(OrderedDict([
                ("part_idx", idx if multi else None), ("batch_id_suffix", "_p%02d" % idx if multi else ""),
                ("chains", n), ("cases", n * 8), ("mode_quotas", modes),
            ]))
        out[bid] = OrderedDict([
            ("n_exclusive", int(counts[bid])), ("share", shares[bid]),
            ("chains", alloc[bid]), ("cases", alloc[bid] * 8),
            ("sub_batches", subs), ("sub_batch_count", len(subs)), ("mode_quotas", total_modes),
        ])
    assert sum(v["chains"] for v in out.values()) == round_chains
    return out


def build_auto_round_batch_specs(round_id, computed_round_quotas):
    specs = []
    for bid, info in computed_round_quotas.items():
        multi = len(info["sub_batches"]) > 1
        for sub in info["sub_batches"]:
            batch_id = "r%04d_%s" % (round_id, bid)
            if multi:
                batch_id += sub["batch_id_suffix"]
            specs.append(OrderedDict([
                ("batch_id", batch_id), ("round_id", round_id), ("bucket_id", bid),
                ("part_idx", sub.get("part_idx")), ("chains", sub["chains"]), ("cases", sub["cases"]),
                ("mode_quotas", list(sub["mode_quotas"])),
            ]))
    return specs


def build_profile_round_batch_specs(round_id, bucket_ids, bucket_plan):
    specs = []
    for bid in bucket_ids:
        n = int(bucket_plan[bid]["chains"])
        specs.append(OrderedDict([
            ("batch_id", "r%04d_%s" % (round_id, bid)), ("round_id", round_id), ("bucket_id", bid),
            ("part_idx", None), ("chains", n), ("cases", n * 8),
            ("mode_quotas", list(bucket_plan[bid]["mode_quotas"])),
        ]))
    return specs


class CoverageTracker(object):
    """M2-b2 的覆盖位图：coverage_uids.json + coverage_pairs.bin + 轻量 coverage_state.json。"""

    SCHEMA_VERSION = 2

    def __init__(self, out_dir, active_uids):
        self.out_dir = out_dir
        os.makedirs(self.out_dir, exist_ok=True)
        self.uid_list = sorted(active_uids)
        self.M = len(self.uid_list)
        if not self.M:
            raise ValueError("活跃模板集合为空，无法建立覆盖位图")
        self.uid_index = {u: i for i, u in enumerate(self.uid_list)}
        self.uid_path = os.path.join(out_dir, "coverage_uids.json")
        self.bits_path = os.path.join(out_dir, "coverage_pairs.bin")
        self.state_path = os.path.join(out_dir, "coverage_state.json")
        self.bits_size = int(math.ceil(self.M * self.M / 8.0))
        self.state = None
        self.bits = None
        self._load_or_create()

    def _new_state(self):
        return OrderedDict([
            ("schema_version", self.SCHEMA_VERSION), ("uid_count", self.M),
            ("unique_templates_total", 0), ("unique_pairs_total", 0),
            ("template_hit_counts", [0] * self.M), ("mode_counts", OrderedDict()),
            ("stlf_overlap", OrderedDict()), ("stlf_base_mode", OrderedDict()),
            ("applied_batches", []), ("pairs_bitmap_sha256", hashlib.sha256(b"\x00" * self.bits_size).hexdigest()),
            ("updated", now_text()),
        ])

    def _write_bits_and_state(self):
        write_bytes_atomic(self.bits_path, bytes(self.bits))
        self.state["pairs_bitmap_sha256"] = hashlib.sha256(bytes(self.bits)).hexdigest()
        self.state["uid_count"] = self.M
        self.state["updated"] = now_text()
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.state_path)

    def _load_or_create(self):
        # UID 列表只写一次；如果已有，必须与运行时活跃模板集合完全一致。
        if os.path.exists(self.uid_path):
            with open(self.uid_path, "r", encoding="utf-8") as f:
                found = json.load(f)
            if found != self.uid_list:
                raise RuntimeError("coverage_uids.json 与运行时活跃模板集合不一致（%d vs %d）" % (len(found), self.M))
        else:
            write_json_atomic(self.uid_path, self.uid_list)

        if os.path.exists(self.bits_path):
            with open(self.bits_path, "rb") as f:
                bits = f.read()
            if len(bits) != self.bits_size:
                raise RuntimeError("coverage_pairs.bin 大小 %d，预期 %d" % (len(bits), self.bits_size))
            self.bits = bytearray(bits)
        else:
            self.bits = bytearray(self.bits_size)
            write_bytes_atomic(self.bits_path, bytes(self.bits))

        if os.path.exists(self.state_path):
            with open(self.state_path, "r", encoding="utf-8") as f:
                cov = json.load(f, object_pairs_hook=OrderedDict)
        else:
            cov = None

        if cov is not None and "applied_batches" not in cov and "pairs" in cov:
            # M2-b1 的旧 coverage_state：把 pairs 字符串列表迁进位图；模板计数只能按旧集合记 1。
            migrated = self._new_state()
            hits = migrated["template_hit_counts"]
            for u in cov.get("templates") or []:
                if u in self.uid_index:
                    hits[self.uid_index[u]] = 1
            for key in cov.get("pairs") or []:
                if "||" not in key:
                    continue
                a, b = key.split("||", 1)
                if a not in self.uid_index or b not in self.uid_index:
                    continue
                bit = self.uid_index[a] * self.M + self.uid_index[b]
                self.bits[bit >> 3] |= 1 << (bit & 7)
            migrated["template_hit_counts"] = hits
            migrated["unique_templates_total"] = sum(1 for x in hits if x)
            migrated["unique_pairs_total"] = sum(x.bit_count() for x in self.bits)
            migrated["mode_counts"] = OrderedDict(cov.get("mode_counts") or {})
            migrated["stlf_overlap"] = OrderedDict(cov.get("stlf_overlap") or {})
            migrated["stlf_base_mode"] = OrderedDict(cov.get("stlf_base_mode") or {})
            migrated["applied_batches"] = list(cov.get("counted_batches") or [])
            self.state = migrated
            self._write_bits_and_state()
            return

        if cov is None:
            self.state = self._new_state()
            self._write_bits_and_state()
            return

        if cov.get("schema_version") != self.SCHEMA_VERSION:
            raise RuntimeError("coverage_state.json schema_version 不对")
        hits = list(cov.get("template_hit_counts") or [])
        if len(hits) != self.M:
            raise RuntimeError("coverage_state.json 的 template_hit_counts 长度不对")
        cov["template_hit_counts"] = hits
        cov["unique_templates_total"] = sum(1 for x in hits if x)
        cov["unique_pairs_total"] = sum(x.bit_count() for x in self.bits)
        cov["uid_count"] = self.M
        self.state = cov

    @property
    def unique_pairs_total(self):
        return int(self.state.get("unique_pairs_total") or 0)

    @property
    def unique_templates_total(self):
        return int(self.state.get("unique_templates_total") or 0)

    def apply_batch(self, batch_id, seqs):
        """把一批链合并进位图；batch_id 已在 applied_batches 时不再累加。"""
        if batch_id in self.state["applied_batches"]:
            return OrderedDict([("new_templates", 0), ("new_pairs", 0), ("cum_templates", self.unique_templates_total),
                                ("cum_pairs", self.unique_pairs_total), ("already_applied", True)])
        new_templates = set()
        new_pairs = 0
        hits = self.state["template_hit_counts"]
        M = self.M
        for seq in seqs:
            us = seq.get("uids") or []
            for u in us:
                idx = self.uid_index.get(u)
                if idx is None:
                    raise ValueError("覆盖统计遇到未知模板 %s" % u)
                if hits[idx] == 0:
                    new_templates.add(u)
                hits[idx] += 1
            for a, b in zip(us, us[1:]):
                ia = self.uid_index.get(a)
                ib = self.uid_index.get(b)
                if ia is None or ib is None:
                    raise ValueError("覆盖统计遇到未知相邻模板 %s / %s" % (a, b))
                bit = ia * M + ib
                byte, mask = bit >> 3, 1 << (bit & 7)
                if not (self.bits[byte] & mask):
                    self.bits[byte] |= mask
                    new_pairs += 1
            mode = seq.get("mode")
            if mode:
                self.state["mode_counts"][mode] = int(self.state["mode_counts"].get(mode, 0)) + 1
            si = seq.get("stlf_info")
            if si:
                ov, bm = si.get("overlap"), si.get("base_mode")
                if ov:
                    self.state["stlf_overlap"][ov] = int(self.state["stlf_overlap"].get(ov, 0)) + 1
                if bm:
                    self.state["stlf_base_mode"][bm] = int(self.state["stlf_base_mode"].get(bm, 0)) + 1
        self.state["unique_templates_total"] = sum(1 for x in hits if x)
        self.state["unique_pairs_total"] = int(self.state.get("unique_pairs_total") or 0) + new_pairs
        self.state["applied_batches"].append(batch_id)
        self._write_bits_and_state()
        return OrderedDict([("new_templates", len(new_templates)), ("new_pairs", new_pairs),
                            ("cum_templates", self.state["unique_templates_total"]),
                            ("cum_pairs", self.state["unique_pairs_total"])])


def parse_stop_after(text):
    if not text:
        return None
    if ":" not in text:
        raise ValueError("--stop-after 要写成 <batch_id>:<checkpoint>")
    bid, cp = text.split(":", 1)
    if cp.startswith("partial_real:"):
        try:
            cp = "partial_real:%d" % int(cp.split(":", 1)[1])
        except ValueError:
            raise
    elif cp not in ("after_gen", "before_diff", "before_cleanup"):
        raise ValueError("不认识的 checkpoint：%s" % cp)
    return bid, cp


def file_fnv1a64(path):
    h, n = 0xCBF29CE484222325, 0x100000001B3
    with open(path, "rb") as f:
        for b in f.read():
            h ^= b
            h = (h * n) & 0xFFFFFFFFFFFFFFFF
    return h


def verify_result(path, mid, n, cases_fnv):
    header, data = tc.load_result_file(path)
    if header is None:
        raise ValueError("没有文件头")
    if header["machine_id"] != mid:
        raise ValueError("machine_id=%s，应为 %s" % (header["machine_id"], mid))
    if header["case_count"] != n or header["cases_fnv1a64"] != cases_fnv or len(data) != n * tc.TESTRESULT_SIZE:
        raise ValueError("结果头部与用例集不一致（%d 条，哈希 0x%016X）" % (header["case_count"], header["cases_fnv1a64"]))
    for i in range(n):
        rec = data[i * tc.TESTRESULT_SIZE:(i + 1) * tc.TESTRESULT_SIZE]
        if rec[:4] != tc.TESTRESULT_MAGIC or int.from_bytes(rec[8:12], "little") != i:
            raise ValueError("第 %d 条记录的 magic / case_id 不对" % i)
    return header


def run_qemu_process(batch_dir, cases_name, machine_id, cpu="max", mem="none", timeout=None):
    """单进程 QEMU（或 mock 真机的本地替身）跑一份 cases.bin，返回耗时/峰值 RSS。
    正式 48k 与 40k benchmark 都复用这个入口。"""
    qemu = shutil.which(QEMU_BIN)
    if not qemu:
        return OrderedDict([("status", "failed"), ("problems", ["本机没有 %s" % QEMU_BIN]), ("seconds", None),
                            ("peak_rss_kb", None), ("result_sha256", None)])
    if not os.access(QEMU_RUNNER, os.X_OK):
        return OrderedDict([("status", "failed"), ("problems", ["没有可执行的 %s" % QEMU_RUNNER]), ("seconds", None),
                            ("peak_rss_kb", None), ("result_sha256", None)])
    cases = os.path.join(batch_dir, cases_name)
    os.makedirs(os.path.join(batch_dir, "results"), exist_ok=True)
    out = os.path.join(batch_dir, "results", machine_id + ".bin")
    log_path = os.path.join(batch_dir, "results", machine_id + ".log")
    if os.path.exists(out):
        os.remove(out)
    run_cmd = [qemu, "-cpu", cpu, QEMU_RUNNER, "--in", cases, "--out", out, "--machine", machine_id, "--mem", mem]
    try:
        qemu_ver = subprocess.run([qemu, "--version"], capture_output=True, text=True).stdout.splitlines()[0].strip()
    except (OSError, IndexError):
        qemu_ver = "版本未知"
    cmd = ([("/usr/bin/time" if os.path.exists("/usr/bin/time") else None), "-v"] if os.path.exists("/usr/bin/time") else []) + run_cmd
    with open(log_path, "w", encoding="utf-8") as log:
        log.write("cpu: %s\nqemu: %s\ncmdline: %s\n" % (cpu, qemu_ver, " ".join(run_cmd)))
        log.flush()
    t0 = time.time()
    try:
        with open(log_path, "a", encoding="utf-8") as log:
            p = subprocess.run([x for x in cmd if x], stdout=log, stderr=subprocess.PIPE, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return OrderedDict([("status", "failed"), ("problems", ["QEMU 超时"]), ("seconds", None),
                            ("peak_rss_kb", None), ("result_sha256", None)])
    seconds = round(time.time() - t0, 3)
    with open(log_path, "a", encoding="utf-8") as log:
        log.write("\n[time -v / stderr]\n" + (p.stderr or ""))
    peak = None
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", p.stderr or "")
    if m:
        peak = int(m.group(1))
    info = OrderedDict([("status", "ok" if p.returncode == 0 and os.path.exists(out) else "failed"),
                        ("problems", [] if p.returncode == 0 else ["QEMU 退出码 %d：%s" % (p.returncode, (p.stderr or "")[-300:])]),
                        ("seconds", seconds), ("peak_rss_kb", peak),
                        ("result_sha256", sha256_file(out) if os.path.exists(out) else None),
                        ("cmdline", " ".join(cmd))])
    return info


class RealBackend(object):
    name = "real"

    def __init__(self, targets, remote_base, retry_delay=3.0):
        self.targets = targets
        self.remote_base = remote_base.strip("/")
        self.retry_delay = retry_delay
        self.mock = False

    def remote_batch_dir(self, mid, bid):
        return "%s/m2_chain_3b_work/%s/%s" % (self.remote_base, mid, bid)

    def _ssh(self, mid, nflag=True):
        t = self.targets[mid]
        cmd = ["ssh"]
        if nflag:
            cmd.append("-n")
        cmd += ["-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=20",
                "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-F", "/dev/null", "-p", str(t["port"]), t["userhost"]]
        return cmd, t

    def _cd_base(self):
        if self.remote_base.startswith("/"):
            return 'cd "%s"' % self.remote_base
        return 'cd "$HOME/%s"' % self.remote_base

    def _run_rel(self, mid, bid):
        return "m2_chain_3b_work/%s/%s" % (mid, bid)

    def run_real(self, mid, batch_dir, batch_id, n, mem="none"):
        t0 = time.time()
        info = OrderedDict([("status", "failed"), ("problems", []), ("push_s", None), ("exec_s", None), ("fetch_s", None),
                            ("push_seconds", None), ("exec_seconds", None), ("fetch_seconds", None), ("result_path", None)])
        if mid not in self.targets:
            info["problems"].append("连接表里没有 %s" % mid)
            return info
        rdir = self.remote_batch_dir(mid, batch_id)
        run_rel = self._run_rel(mid, batch_id)
        ssh, t = self._ssh(mid, nflag=False)
        t_push = time.time()
        rc, tail = rb.pipe(["tar", "-czf", "-", "-C", batch_dir, "cases.bin"],
                           ssh + ["mkdir -p '%s' && tar -xzf - -C '%s'" % (rdir, rdir)])
        info["push_s"] = info["push_seconds"] = round(time.time() - t_push, 3)
        if rc:
            info["problems"].append("推送失败：" + tail)
            return info
        script = self._remote_script(mid, run_rel, t, mem)
        t_exec = time.time()
        rc, tail = rb.run(ssh + ["sh -s"], stdin_text=script)
        info["exec_s"] = info["exec_seconds"] = round(time.time() - t_exec, 3)
        if rc:
            info["problems"].append(("连不上" if rc == 255 else "执行失败") + "：" + tail)
            return info
        t_fetch = time.time()
        part = rp.part_dir(batch_dir, mid)
        if os.path.isdir(part):
            shutil.rmtree(part)
        os.makedirs(part, exist_ok=True)
        rc, tail = rb.pipe(ssh + ["cd '%s/results' && tar -czf - '%s.bin' '%s.log'" % (rdir, mid, mid)],
                           ["tar", "-xzf", "-", "-C", part])
        info["fetch_s"] = info["fetch_seconds"] = round(time.time() - t_fetch, 3)
        if rc:
            info["problems"].append("取回失败：" + tail)
            return info
        final = os.path.join(batch_dir, "results", mid + ".bin")
        logp = os.path.join(batch_dir, "results", mid + ".log")
        os.makedirs(os.path.dirname(final), exist_ok=True)
        src = os.path.join(part, mid + ".bin")
        srclog = os.path.join(part, mid + ".log")
        if not os.path.exists(src):
            info["problems"].append("取回后没有结果文件")
            return info
        os.replace(src, final)
        if os.path.exists(srclog):
            os.replace(srclog, logp)
        rp.close_part(part)
        info["result_path"] = final
        info["status"] = "ok"
        return info

    def _remote_script(self, mid, run_rel, t, mem):
        base_cd = self._cd_base()
        pin = t.get("pin_cpu") or ""
        return """\
%s || exit 90
test -x runner/runner_el0 || { echo "没有编译好的 runner/runner_el0"; exit 91; }
mkdir -p "%s/results/.part" || exit 92
LOG="%s/results/%s.log"
if [ -n "%s" ]; then
    echo "pin_cpu: %s（连接表配置；执行时用 taskset -c %s）" > "$LOG"
    RUN() { taskset -c %s "$@"; }
else
    echo "pin_cpu: 没有配置（不绑核）" > "$LOG"
    RUN() { "$@"; }
fi
RUN sh -c 'echo "affinity: $(sed -n "s/^Cpus_allowed_list:[[:space:]]*//p" /proc/self/status)"' >> "$LOG" 2>&1
T0=$(date +%%s%%N)
RUN ./runner/runner_el0 --in "%s/cases.bin" --out "%s/results/.part/%s.bin" --machine "%s" --mem "%s" >> "$LOG" 2>&1
rc=$?
T1=$(date +%%s%%N)
echo "elapsed_ns: $((T1 - T0))" >> "$LOG"
if [ "$rc" != 0 ]; then echo "执行器退出码 $rc"; tail -5 "$LOG"; exit "$rc"; fi
mv "%s/results/.part/%s.bin" "%s/results/%s.bin" && rmdir "%s/results/.part" || exit 93
tail -4 "$LOG"
""" % (base_cd, run_rel, run_rel, mid, pin, pin, pin, pin, run_rel, run_rel, mid, mid, mem, run_rel, mid, run_rel, mid, run_rel)

    def cleanup_remote(self, mid, bid):
        if mid not in self.targets:
            return False, "连接表里没有 %s" % mid
        rdir = self.remote_batch_dir(mid, bid)
        ssh, t = self._ssh(mid)
        if self.remote_base.startswith("/"):
            full = rdir
        else:
            full = "$HOME/" + rdir
        script = ("p=\"%s\"; if [ -e \"$p\" ]; then rm -rf -- \"$p\" || exit 1; fi; "
                  "rmdir \"$(dirname \"$p\")\" 2>/dev/null; rmdir \"$(dirname \"$(dirname \"$p\")\")\" 2>/dev/null; exit 0") % full
        rc, tail = rb.run(ssh + [script])
        return rc == 0, tail

    def remote_free_bytes(self, mid, round_id=None):
        if mid not in self.targets:
            return None
        ssh, t = self._ssh(mid, nflag=True)
        if self.remote_base.startswith("/"):
            path = self.remote_base
        else:
            path = "$HOME/" + self.remote_base
        cmd = "df -PB1 \"%s\" 2>/dev/null | awk 'NR==2 {print \"DF_FREE=\" $4}'" % path
        rc, tail = rb.run(ssh + [cmd])
        if rc:
            return None
        m = re.search(r"DF_FREE=(\d+)", tail or "")
        return int(m.group(1)) if m else None

    def run_qemu(self, batch_dir, cpu="max", mem="none", delay=0.0):
        if delay:
            time.sleep(delay)
        return run_qemu_process(batch_dir, "cases.bin", QEMU, cpu, mem)


class MockBackend(object):
    """本地替身：不用 ssh；真机结果用同一份 QEMU 执行器生成（--machine 填机器代号），
    远程路径用 out_dir/_mock_remote 下的目录模拟。测试可注入失败次数。"""
    name = "mock"
    mock = True

    def __init__(self, out_dir, targets, real_delay=0.05):
        self.mock_root = os.path.join(os.path.abspath(out_dir), "_mock_remote")
        self.targets = targets
        self.real_delay = real_delay
        self.real_failures = Counter()
        self.cleanup_failures = Counter()
        self.qemu_failures = 0
        self.remote_free_gib = 5.0
        self.remote_free_gib_by_host = {}
        self.remote_free_gib_by_round = {}

    def remote_batch_dir(self, mid, bid):
        return os.path.join(self.mock_root, "m2_chain_3b_work", mid, bid)

    def run_real(self, mid, batch_dir, batch_id, n, mem="none"):
        t0 = time.time()
        info = OrderedDict([("status", "failed"), ("problems", []), ("push_s", 0.0), ("exec_s", 0.0), ("fetch_s", 0.0),
                            ("result_path", None)])
        if self.real_failures[mid] > 0:
            self.real_failures[mid] -= 1
            info["problems"].append("模拟真机失败（剩余注入 %d）" % self.real_failures[mid])
            return info
        time.sleep(self.real_delay)
        rd = self.remote_batch_dir(mid, batch_id)
        os.makedirs(rd, exist_ok=True)
        with open(os.path.join(batch_dir, "cases.bin"), "rb") as src, open(os.path.join(rd, "cases.bin"), "wb") as dst:
            shutil.copyfileobj(src, dst)
        qt = run_qemu_process(batch_dir, "cases.bin", mid, "max", mem)
        if qt["status"] != "ok":
            info["problems"] += qt["problems"]
            return info
        try:
            os.remove(os.path.join(batch_dir, "results", mid + ".log"))
        except OSError:
            pass
        info["status"] = "ok"
        info["result_path"] = os.path.join(batch_dir, "results", mid + ".bin")
        info["seconds"] = qemu_seconds(qt)
        info["peak_rss_kb"] = qt.get("peak_rss_kb")
        info["exec_s"] = info["seconds"]
        info["wall_seconds"] = round(time.time() - t0, 3)
        return info

    def remote_free_bytes(self, mid, round_id=None):
        val = None
        rv = self.remote_free_gib_by_round.get(round_id) if self.remote_free_gib_by_round else None
        if isinstance(rv, dict):
            val = rv.get(mid, rv.get("*"))
        elif rv is not None:
            val = rv
        if val is None:
            val = self.remote_free_gib_by_host.get(mid, self.remote_free_gib)
        return int(float(val) * GIB)

    def cleanup_remote(self, mid, bid):
        if self.cleanup_failures[mid] > 0:
            self.cleanup_failures[mid] -= 1
            return False, "模拟远端清理失败"
        rd = self.remote_batch_dir(mid, bid)
        if os.path.isdir(rd):
            shutil.rmtree(rd)
        parent = os.path.dirname(rd)
        for _ in range(2):
            try:
                os.rmdir(parent)
            except OSError:
                break
            parent = os.path.dirname(parent)
        return True, ""

    def run_qemu(self, batch_dir, cpu="max", mem="none", delay=0.0):
        if delay:
            time.sleep(delay)
        if self.qemu_failures > 0:
            self.qemu_failures -= 1
            return OrderedDict([("status", "failed"), ("problems", ["模拟 QEMU 失败"]), ("seconds", None),
                                ("peak_rss_kb", None), ("result_sha256", None)])
        return run_qemu_process(batch_dir, "cases.bin", QEMU, cpu, mem)


def qemu_seconds(info):
    return info.get("seconds") if isinstance(info, dict) else None


def classify_batch(batch_id, bucket_id, diff, metas, members, kp920=KP920):
    """把 diff.json 的分歧按独立链聚合，计算 Tier 1/2/3。
    metas 可以是 case_id -> meta 的字典。返回计数、链级映射、回放选样和未解释用例。
    """
    kp = set(kp920) & set(members)
    allowed_expanded = {"out_nzcv", "mem", "out_fpsr", "out_mem_hash", "mem_changed_bytes"}
    allowed_expanded |= {"x%d" % k for k in range(31)}
    allowed_expanded |= {"v%d" % k for k in range(32)}
    cases_by_chain = OrderedDict()
    case_tier = OrderedDict()
    case_fields = OrderedDict()
    case_minority = OrderedDict()
    for rec in diff.get("divergences", []):
        if rec.get("status") != "unexplained":
            continue
        case = rec["case"]
        m = metas[case]
        seq = m.get("seq_id")
        contains = bool(m.get("contains_kp920_watch"))
        has_after = bool(m.get("has_nzcv_reader_after_kp920"))
        field_set = set(rec.get("fields") or [])
        groups = rec.get("groups") or []
        minority = {x for g in groups[1:] for x in g} if not rec.get("tie") else set()
        if contains and minority == kp and field_set == {"out_nzcv"}:
            tier = 1
        elif (contains and minority == kp and has_after and field_set
              and field_set <= allowed_expanded and field_set != {"out_nzcv"}):
            tier = 2
        else:
            tier = 3
        case_tier[case] = tier
        case_fields[case] = sorted(field_set)
        case_minority[case] = sorted(minority)
        cases_by_chain.setdefault(seq, []).append(case)
    chain_tier = OrderedDict()
    for seq, cases in cases_by_chain.items():
        chain_tier[seq] = max(case_tier[c] for c in cases)
    tier_cases = {1: [], 2: [], 3: []}
    tier_chains = {1: [], 2: [], 3: []}
    for case, t in case_tier.items():
        tier_cases[t].append(case)
    for seq, t in chain_tier.items():
        tier_chains[t].append(seq)
    for t in (1, 2, 3):
        tier_cases[t].sort()
        tier_chains[t].sort()
    tier2_sample_chains = tier_chains[2][:2]
    tier2_sample_ids = sorted(c for seq in tier2_sample_chains for c in cases_by_chain[seq] if case_tier[c] == 2)
    tier3_ids = sorted(c for seq in tier_chains[3] for c in cases_by_chain[seq] if case_tier[c] == 3)
    tier2_chain_info = OrderedDict()
    for seq in tier_chains[2]:
        cs = sorted(c for c in cases_by_chain[seq] if case_tier[c] == 2)
        rep = cs[0]
        fields = sorted({x for c in cs for x in case_fields[c]})
        minority = sorted({x for c in cs for x in case_minority[c]})
        tier2_chain_info[seq] = OrderedDict([
            ("case_id", rep), ("tc_key", metas[rep].get("tc_key")),
            ("diff_fields", fields), ("minority_machines", minority),
        ])
    return OrderedDict([
        ("case_tier", case_tier), ("chain_tier", chain_tier), ("cases_by_chain", cases_by_chain),
        ("tier_cases", {t: len(v) for t, v in tier_cases.items()}),
        ("tier_chains", {t: len(v) for t, v in tier_chains.items()}),
        ("tier1_chains", len(tier_chains[1])), ("tier2_chains", len(tier_chains[2])), ("tier3_chains", len(tier_chains[3])),
        ("tier1_cases", len(tier_cases[1])), ("tier2_cases", len(tier_cases[2])), ("tier3_cases", len(tier_cases[3])),
        ("tier2_sample_chains", tier2_sample_chains), ("tier2_sample_ids", tier2_sample_ids),
        ("tier3_ids", tier3_ids), ("tier2_chain_info", tier2_chain_info),
    ])


def fuse_decision(batch_tier3, total_tier3, tier2, batch_limit=20, total_limit=50, tier2_limit=50):
    if tier2 > tier2_limit:
        return "TIER2_LIMIT"
    if batch_tier3 > batch_limit:
        return "BATCH_LIMIT"
    if total_tier3 > total_limit:
        return "TOTAL_LIMIT"
    return None


class Runner(object):
    def __init__(self, args, backend=None):
        self.args = args
        self.out_dir = os.path.abspath(args.out_dir)
        os.makedirs(self.out_dir, exist_ok=True)
        self.state_path = os.path.join(self.out_dir, "state.json")
        self.log_path = os.path.join(self.out_dir, "batch_log.jsonl")
        self.coverage_path = os.path.join(self.out_dir, "coverage_state.json")
        self.events_path = os.path.join(self.out_dir, "events.jsonl")
        self.tier2_ledger_path = os.path.join(self.out_dir, "tier2_ledger.jsonl")
        self.progress_path = os.path.join(self.out_dir, "progress_milestones.jsonl")
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.inflight = set()
        self.worker = None
        self.worker_stop = False
        self.q = queue.Queue()
        self.stop_requested = False
        self.fatal_error = None
        self.fuse_reason = None
        self.low_disk_guard = False
        self.low_disk_info = None
        self._disk_checked_rounds = set()
        self.stop_after = parse_stop_after(args.stop_after)
        self.stop_after_round = args.stop_after_round
        self.retry_delay = float(args.retry_delay)
        self.qemu_delay = float(args.qemu_delay_sec)
        self.fuse_batch_limit = int(args.fuse_batch_limit)
        self.fuse_total_limit = int(args.fuse_total_limit)
        self.started_at = now_text()
        self.targets = rb.load_targets(args.targets)
        self.whitelist = os.path.join(EL0_MVP_DIR, "m2_chain_3b", "empty_whitelist.jsonl")
        os.makedirs(os.path.dirname(self.whitelist), exist_ok=True)
        if os.path.exists(self.whitelist) and os.path.getsize(self.whitelist):
            raise SystemExit("3B 对拍不能带旧白名单：%s 不是空文件" % self.whitelist)
        open(self.whitelist, "ab").close()
        self.hashes = self._file_hashes()
        self.state = None
        self.backend = backend
        self.meta = OrderedDict()
        self.bucket_members = OrderedDict()
        self.bucket_plan = OrderedDict()
        self.round_specs = []
        self.batch_specs = OrderedDict()
        self.rounds = None
        self.bucket_ids = []
        self.seed = None
        self.quota_profile = None
        self.world = None
        self.active_uids = []
        self.auto_snapshot = None
        self.tier2_ledger_keys = set()
        self.tier2_ledger_replayed = 0
        self._preloaded_state = None

        # 先加载 world，auto_sqrt_v1 才能在创建 state 时从运行时独占池动态算配额。
        if os.path.exists(self.state_path):
            with open(self.state_path, "r", encoding="utf-8") as f:
                self._preloaded_state = json.load(f, object_pairs_hook=OrderedDict)
            self.seed = int(self._preloaded_state.get("base_seed") or DEFAULT_SEED)
        else:
            self.seed = int(args.seed if args.seed is not None else DEFAULT_SEED)
        self._prepare_world()
        self._load_or_create(args, backend)
        self._prepare_plan(args)
        self._prepare_backend()
        if os.path.exists(self.log_path):
            self.logged_ids = {m.get("batch_id") for m in read_jsonl(self.log_path)}
        else:
            self.logged_ids = set()
        self.coverage = CoverageTracker(self.out_dir, self.active_uids)
        self._load_tier2_ledger()
        self._load_milestone_rounds()
        self.max_in_flight = int(self.state.get("max_in_flight") or 0)
        for b in self.state.get("batches", {}).values():
            if b.get("phase") in ("REAL_DONE", "QEMU_QUEUED", "QEMU_RUNNING", "QEMU_DONE", "QEMU_FAILED", "DIFFED"):
                self.inflight.add(b["batch_id"])
        self.disk_groups = self._build_disk_groups()
        self.events_fp = open(self.events_path, "a", encoding="utf-8")

    def _file_hashes(self):
        files = OrderedDict([
            ("gen_chain.py", os.path.join(GEN_DIR, "gen_chain.py")),
            ("insn_utils.py", os.path.join(GEN_DIR, "insn_utils.py")),
            ("a64_templates_v1.jsonl", os.path.join(EL0_MVP_DIR, "..", "template_builder", "output", "a64_templates_v1.jsonl")),
            ("instruction_semantics_v1.jsonl", os.path.join(EL0_MVP_DIR, "data", "instruction_semantics_v1.jsonl")),
            ("hardware_profiles.json", os.path.join(EL0_MVP_DIR, "machines", "hardware_profiles.json")),
            ("skeleton_pool/manifest.json", os.path.join(EL0_MVP_DIR, "s2_boundary", "skeleton_pool", "manifest.json")),
        ])
        return OrderedDict((k, sha256_file(os.path.abspath(v))) for k, v in files.items())

    @staticmethod
    def _profile_arg(args):
        qp = getattr(args, "quota_profile", None)
        pr = getattr(args, "profile", None)
        if qp and pr and qp != pr:
            raise SystemExit("--quota-profile 与 --profile 不一致：%s / %s" % (qp, pr))
        return qp or pr

    @staticmethod
    def _rounds_arg(args):
        tr = getattr(args, "target_rounds", None)
        rr = getattr(args, "rounds", None)
        if tr is not None and rr is not None and int(tr) != int(rr):
            raise SystemExit("--target-rounds 与 --rounds 不一致")
        return tr if tr is not None else rr

    def _new_base_state(self, quota_profile, rounds, bucket_ids, bucket_plan, transport, computed=None):
        now = now_text()
        st = OrderedDict([
            ("schema_version", SCHEMA_VERSION), ("created", now), ("updated", now),
            ("campaign_started_unix", time.time()),
            ("base_seed", self.seed), ("quota_profile", quota_profile), ("rounds", rounds),
            ("bucket_ids", bucket_ids), ("bucket_plan", bucket_plan), ("transport", transport),
            ("round_chains", self.round_chains), ("max_batch_cases", self.max_batch_cases),
            ("min_bucket_share", self.min_bucket_share),
            ("tier2_batch_replay_cap", self.tier2_batch_replay_cap),
            ("tier2_global_replay_cap", self.tier2_global_replay_cap),
            ("tier2_replayed_chains_total", 0), ("tier2_global_replay_cap_reached", False),
            ("min_remote_free_gib", self.min_remote_free_gib), ("min_local_free_gib", self.min_local_free_gib),
            ("disk_check_interval_rounds", self.disk_check_interval_rounds),
            ("milestone_every", self.milestone_every),
            ("last_min_remote_free_gib_host", None), ("last_min_remote_free_gib", None),
            ("hashes", self.hashes), ("buckets", OrderedDict()), ("batches", OrderedDict()),
            ("pending_remote_cleanups", []), ("tier3_chain_keys", []), ("total_tier3_chains", 0),
            ("max_in_flight", 0), ("fuse_reason", None), ("stop_reason", None), ("finished", False),
        ])
        if computed is not None:
            st["computed_round_quotas"] = computed
        for b in bucket_ids:
            st["buckets"][b] = OrderedDict([
                ("next_seq_id", 0), ("anchor_uses", OrderedDict()), ("stlf_ordinal", 0),
                ("completed_batches", []), ("total_chains", 0), ("total_cases", 0),
            ])
        return st

    def _load_or_create(self, args, backend):
        exists = os.path.exists(self.state_path)
        special = bool(args.repair_batch or args.cleanup_pending)
        if exists and not args.resume and not special:
            raise SystemExit("%s 已有 state.json；续跑请加 --resume，补跑用 --repair-batch，补清用 --cleanup-pending" % self.out_dir)
        if not exists and (args.resume or special):
            raise SystemExit("%s 没有 state.json，不能 resume/repair/cleanup-pending" % self.out_dir)
        if exists:
            if self._preloaded_state is not None:
                self.state = self._preloaded_state
            else:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    self.state = json.load(f, object_pairs_hook=OrderedDict)
            if self.state.get("schema_version") != SCHEMA_VERSION:
                raise SystemExit("state.json schema_version 不对")
            if self.state.get("hashes") != self.hashes and not args.allow_hash_mismatch:
                diff = [k for k in self.hashes if self.state.get("hashes", {}).get(k) != self.hashes[k]]
                raise SystemExit("源码/规范/档案哈希与 state.json 不一致（%s）；确要续跑加 --allow-hash-mismatch" % "、".join(diff))
            self.quota_profile = self.state["quota_profile"]
            self.rounds = int(self.state["rounds"])
            self.bucket_ids = list(self.state["bucket_ids"])
            self.bucket_plan = OrderedDict(self.state["bucket_plan"])
            self.seed = int(self.state["base_seed"])
            if args.seed is not None and int(args.seed) != self.seed:
                raise SystemExit("resume 的 --seed 与 state 不一致")
            want_profile = self._profile_arg(args)
            if want_profile and want_profile != self.quota_profile:
                raise SystemExit("resume 的 --quota-profile/--profile 与 state 不一致")
            want_rounds = self._rounds_arg(args)
            if want_rounds is not None and int(want_rounds) != self.rounds:
                raise SystemExit("resume 的 --target-rounds/--rounds 与 state 不一致")
            if args.buckets:
                want = [b.strip() for b in args.buckets.split(",") if b.strip()]
                if want != self.bucket_ids:
                    raise SystemExit("resume 的 --buckets 与 state 不一致")

            def take(arg_name, state_key, default, cast, label):
                cur = cast(self.state.get(state_key, default))
                given = getattr(args, arg_name, None)
                if given is not None and cast(given) != cur:
                    raise SystemExit("resume 的 --%s 与 state 不一致" % label)
                return cur

            self.round_chains = take("round_chains", "round_chains", DEFAULT_ROUND_CHAINS, int, "round-chains")
            self.max_batch_cases = take("max_batch_cases", "max_batch_cases", DEFAULT_MAX_BATCH_CASES, int, "max-batch-cases")
            self.min_bucket_share = take("min_bucket_share", "min_bucket_share", DEFAULT_MIN_BUCKET_SHARE, float, "min-bucket-share")
            self.tier2_batch_replay_cap = take("tier2_batch_replay_cap", "tier2_batch_replay_cap", 2, int, "tier2-batch-replay-cap")
            self.tier2_global_replay_cap = take("tier2_global_replay_cap", "tier2_global_replay_cap", 20, int, "tier2-global-replay-cap")
            self.min_remote_free_gib = take("min_remote_free_gib", "min_remote_free_gib", 1.0, float, "min-remote-free-gib")
            self.min_local_free_gib = take("min_local_free_gib", "min_local_free_gib", 10.0, float, "min-local-free-gib")
            self.disk_check_interval_rounds = take("disk_check_interval_rounds", "disk_check_interval_rounds", 5,
                                                     int, "disk-check-interval-rounds")
            self.milestone_every = take("milestone_every", "milestone_every", 5, int, "milestone-every")
            # 补齐 M2-b1 state 没有的新字段，供后续保存/报告使用
            self.state.setdefault("campaign_started_unix", time.time())
            self.state.setdefault("round_chains", self.round_chains)
            self.state.setdefault("max_batch_cases", self.max_batch_cases)
            self.state.setdefault("min_bucket_share", self.min_bucket_share)
            self.state.setdefault("tier2_batch_replay_cap", self.tier2_batch_replay_cap)
            self.state.setdefault("tier2_global_replay_cap", self.tier2_global_replay_cap)
            self.state.setdefault("tier2_replayed_chains_total", 0)
            self.state.setdefault("tier2_global_replay_cap_reached", False)
            self.state.setdefault("min_remote_free_gib", self.min_remote_free_gib)
            self.state.setdefault("min_local_free_gib", self.min_local_free_gib)
            self.state.setdefault("disk_check_interval_rounds", self.disk_check_interval_rounds)
            self.state.setdefault("milestone_every", self.milestone_every)
            self.state.setdefault("last_min_remote_free_gib_host", None)
            self.state.setdefault("last_min_remote_free_gib", None)
            want_transport = "mock" if (backend is not None and getattr(backend, "name", "") == "mock") or args.mock_transport else \
                ("mock" if backend is not None else "real")
            if self.state.get("transport") != want_transport:
                raise SystemExit("resume 的 transport 与 state 不一致")
            self.transport = self.state["transport"]

            if self.quota_profile == AUTO_PROFILE:
                self.auto_snapshot = self.state.get("computed_round_quotas")
                if not self.auto_snapshot:
                    raise SystemExit("auto_sqrt_v1 state 缺少 computed_round_quotas")
                counts = []
                for b in self.bucket_ids:
                    n = len(self.world.excl[self.bucket_members[b]])
                    if n < 1:
                        raise SystemExit("auto_sqrt_v1 的桶 %s 已没有活跃独占模板" % b)
                    counts.append((b, n))
                recomputed = build_auto_quota_snapshot(counts, self.round_chains, self.max_batch_cases, self.min_bucket_share)
                if recomputed != self.auto_snapshot:
                    raise SystemExit("resume 时自动桶配额与 state 的 computed_round_quotas 不一致")
            else:
                self.auto_snapshot = None
        else:
            name = self._profile_arg(args) or "provisional_3b1"
            self.quota_profile = name
            self.seed = int(args.seed if args.seed is not None else DEFAULT_SEED)
            self.round_chains = int(getattr(args, "round_chains", None) or DEFAULT_ROUND_CHAINS)
            self.max_batch_cases = int(getattr(args, "max_batch_cases", None) or DEFAULT_MAX_BATCH_CASES)
            self.min_bucket_share = float(getattr(args, "min_bucket_share", None) if getattr(args, "min_bucket_share", None) is not None else DEFAULT_MIN_BUCKET_SHARE)
            self.tier2_batch_replay_cap = int(getattr(args, "tier2_batch_replay_cap", None) if getattr(args, "tier2_batch_replay_cap", None) is not None else 2)
            self.tier2_global_replay_cap = int(getattr(args, "tier2_global_replay_cap", None) if getattr(args, "tier2_global_replay_cap", None) is not None else 20)
            self.min_remote_free_gib = float(getattr(args, "min_remote_free_gib", None) if getattr(args, "min_remote_free_gib", None) is not None else 1.0)
            self.min_local_free_gib = float(getattr(args, "min_local_free_gib", None) if getattr(args, "min_local_free_gib", None) is not None else 10.0)
            self.disk_check_interval_rounds = int(getattr(args, "disk_check_interval_rounds", None) if getattr(args, "disk_check_interval_rounds", None) is not None else 5)
            self.milestone_every = int(getattr(args, "milestone_every", None) if getattr(args, "milestone_every", None) is not None else 5)
            if self.milestone_every < 1:
                raise SystemExit("--milestone-every 至少为 1")
            if self.max_batch_cases < 8:
                raise SystemExit("--max-batch-cases 至少为 8")
            want_transport = "mock" if (args.mock_transport or (backend is not None and getattr(backend, "name", "") == "mock")) else "real"
            self.transport = want_transport
            self.auto_snapshot = None
            if name == AUTO_PROFILE:
                round_arg = self._rounds_arg(args)
                self.rounds = int(round_arg if round_arg is not None else 63)
                counts = []
                for bid, s in self.bucket_members.items():
                    n = len(self.world.excl[s])
                    if n >= 1:
                        counts.append((bid, n))
                wanted = [b.strip() for b in args.buckets.split(",") if b.strip()] if args.buckets else None
                if wanted:
                    byid = dict(counts)
                    missing = [b for b in wanted if b not in byid]
                    if missing:
                        raise SystemExit("auto_sqrt_v1 里没有活跃桶：%s" % "、".join(missing))
                    counts = [(b, byid[b]) for b in wanted]
                if len(counts) == 0:
                    raise SystemExit("auto_sqrt_v1 没有活跃独占模板桶")
                if self.round_chains < len(counts):
                    raise SystemExit("--round-chains 小于活跃桶数 %d" % len(counts))
                try:
                    computed = build_auto_quota_snapshot(counts, self.round_chains, self.max_batch_cases, self.min_bucket_share)
                except AssertionError:
                    raise SystemExit("自动配额无法在 %d 个活跃桶之间分配 %d 条链" % (len(counts), self.round_chains))
                self.auto_snapshot = computed
                self.bucket_ids = list(computed)
                self.bucket_plan = OrderedDict((b, OrderedDict([
                    ("chains", int(computed[b]["chains"])), ("mode_quotas", list(computed[b]["mode_quotas"]))
                ])) for b in self.bucket_ids)
                self.state = self._new_base_state(name, self.rounds, self.bucket_ids, self.bucket_plan,
                                                   self.transport, computed=computed)
            else:
                if name not in PROFILES:
                    raise SystemExit("没有 profile：%s" % name)
                prof = PROFILES[name]
                round_arg = self._rounds_arg(args)
                self.rounds = int(round_arg if round_arg is not None else prof["rounds"])
                self.bucket_ids = [b.strip() for b in args.buckets.split(",") if b.strip()] if args.buckets else list(prof["buckets"])
                bad = [b for b in self.bucket_ids if b not in prof["buckets"]]
                if bad:
                    raise SystemExit("profile %s 里没有桶：%s" % (name, "、".join(bad)))
                self.bucket_plan = OrderedDict((b, OrderedDict([
                    ("chains", prof["buckets"][b]["chains"]), ("mode_quotas", list(prof["buckets"][b]["mode_quotas"]))
                ])) for b in self.bucket_ids)
                self.state = self._new_base_state(name, self.rounds, self.bucket_ids, self.bucket_plan, self.transport)
            for b in self.bucket_ids:
                if b not in self.bucket_members:
                    raise SystemExit("桶 %s 在骨架池/特性档案里不存在" % b)
            write_json_atomic(self.state_path, self.state, compact=True)

    def _prepare_world(self):
        wa = gc.make_args(["--emit", self.out_dir, "--seed", str(self.seed), "--no-llvm", "--stats", "-"])
        wa.targets = self.args.targets
        self.world = gc.World(wa).setup()
        self.bucket_members = OrderedDict((self.world.bid_of[s], s) for s in self.world.buckets)
        self.active_uids = sorted(u for u, ok in self.world.valid.items() if ok)

    def _prepare_plan(self, args):
        bad = [b for b in self.bucket_ids if b not in self.bucket_members]
        if bad:
            raise SystemExit("这些桶在骨架池/特性档案里不存在：%s" % "、".join(bad))
        for b in self.bucket_ids:
            if sum(self.bucket_plan[b]["mode_quotas"]) != self.bucket_plan[b]["chains"]:
                raise SystemExit("桶 %s 的模式配额之和与链数不一致" % b)
        if self.quota_profile == AUTO_PROFILE:
            self.auto_snapshot = self.state["computed_round_quotas"]
            self.round_specs = [build_auto_round_batch_specs(r, self.auto_snapshot) for r in range(self.rounds)]
        else:
            self.round_specs = [build_profile_round_batch_specs(r, self.bucket_ids, self.bucket_plan) for r in range(self.rounds)]
        self.batch_specs = OrderedDict()
        for specs in self.round_specs:
            for spec in specs:
                if spec["batch_id"] in self.batch_specs:
                    raise SystemExit("重复 batch_id：%s" % spec["batch_id"])
                self.batch_specs[spec["batch_id"]] = spec

    def _load_tier2_ledger(self):
        self.tier2_ledger_keys = set()
        self.tier2_ledger_replayed = 0
        if os.path.exists(self.tier2_ledger_path):
            for row in read_jsonl(self.tier2_ledger_path):
                key = (row.get("batch_id"), row.get("seq_id"))
                if key in self.tier2_ledger_keys:
                    continue
                self.tier2_ledger_keys.add(key)
                if row.get("replayed"):
                    self.tier2_ledger_replayed += 1
        old = int(self.state.get("tier2_replayed_chains_total") or 0)
        if old != self.tier2_ledger_replayed:
            self.state["tier2_replayed_chains_total"] = self.tier2_ledger_replayed
        self.state.setdefault("tier2_replayed_chains_total", self.tier2_ledger_replayed)

    def _load_milestone_rounds(self):
        self.milestone_rounds = set()
        if os.path.exists(self.progress_path):
            for row in read_jsonl(self.progress_path):
                try:
                    self.milestone_rounds.add(int(row.get("round_done")))
                except (TypeError, ValueError):
                    pass

    def _build_disk_groups(self):
        groups = OrderedDict()
        for mid, t in self.targets.items():
            key = (t["userhost"], t["port"])
            if key not in groups:
                groups[key] = OrderedDict([("host", "%s:%s" % (t["userhost"], t["port"])),
                                           ("userhost", t["userhost"]), ("port", t["port"]),
                                           ("machines", []), ("representative", mid)])
            groups[key]["machines"].append(mid)
        return list(groups.values())

    def _first_pending_round(self):
        for r in range(self.rounds):
            if any(self.state["batches"].get(s["batch_id"], {}).get("phase") != "CLEANED" for s in self.round_specs[r]):
                return r
        return None

    def _prepare_backend(self):
        if self.backend is not None:
            return
        if self.transport == "mock":
            self.backend = MockBackend(self.out_dir, self.targets, real_delay=self.args.mock_real_delay)
        else:
            self.backend = RealBackend(self.targets, self.args.remote_dir, self.retry_delay)

    def _save_state(self):
        with self.lock:
            self.state["updated"] = now_text()
            self.state["max_in_flight"] = max(int(self.state.get("max_in_flight") or 0), len(self.inflight))
            write_json_atomic(self.state_path, self.state, compact=True)

    def event(self, kind, **kw):
        row = OrderedDict([("time", now_text()), ("kind", kind)])
        row.update(kw)
        with self.lock:
            self.events_fp.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.events_fp.flush()
            os.fsync(self.events_fp.fileno())
        print("[%s] %s %s" % (time.strftime("%H:%M:%S"), kind, " ".join("%s=%s" % kv for kv in kw.items())), flush=True)

    def _start_worker(self):
        if self.worker:
            return
        self.worker_stop = False
        self.worker = threading.Thread(target=self._worker_loop, name="qemu-worker", daemon=True)
        self.worker.start()

    def _stop_worker(self):
        if not self.worker:
            return
        with self.lock:
            self.worker_stop = True
        self.q.put(None)
        self.worker.join(timeout=120)
        self.worker = None

    def _worker_loop(self):
        while True:
            bid = self.q.get()
            if bid is None:
                self.q.task_done()
                break
            try:
                self._process_qemu(bid)
            except Exception as ex:
                self.fatal_error = "worker: %s" % ex
                self.event("ERROR", batch=bid, error=str(ex), traceback=traceback.format_exc()[-2500:])
                try:
                    self._save_state()
                except Exception:
                    pass
            finally:
                self.q.task_done()
                with self.cond:
                    self.cond.notify_all()
            if self.worker_stop or self.fatal_error or self.fuse_reason or self.stop_requested:
                break
        with self.cond:
            self.cond.notify_all()

    def _remove_inflight(self, bid):
        with self.cond:
            self.inflight.discard(bid)
            self.cond.notify_all()

    def _wait_for_slot(self):
        paused = False
        with self.cond:
            while len(self.inflight) >= 2 and not self.stop_requested and not self.fatal_error:
                if not paused:
                    self.event("BACKPRESSURE_PAUSE", batches=sorted(self.inflight))
                    paused = True
                self.cond.wait(0.1)
            if paused:
                self.event("BACKPRESSURE_RESUME", batches=sorted(self.inflight))

    def _wait_all(self):
        with self.cond:
            while self.inflight and not self.stop_requested and not self.fatal_error:
                self.cond.wait(0.2)

    def _stop_after_matches(self, batch_id, checkpoint):
        return self.stop_after == (batch_id, checkpoint)

    def _batch_id(self, round_id, bid):
        return "r%04d_%s" % (round_id, bid)

    def _batch_dir(self, bid):
        return os.path.join(self.out_dir, "batches", bid)

    def _init_real_machines(self, b):
        real = [m for m in self.bucket_members[b["bucket_id"]] if m != QEMU_MEMBER]
        for mid in real:
            b.setdefault("real_machines", OrderedDict()).setdefault(mid, OrderedDict([
                ("status", "PENDING"), ("attempts", 0), ("remote_dir", self.backend.remote_batch_dir(mid, b["batch_id"])),
                ("result_sha256", None), ("elapsed_s", None), ("error", None), ("timings", OrderedDict()),
                ("kernel", None), ("cleanup_pending", False),
            ]))

    def _new_batch(self, spec):
        with self.lock:
            round_id, bid = spec["round_id"], spec["bucket_id"]
            batch_id = spec["batch_id"]
            now = now_text()
            b = OrderedDict([
                ("batch_id", batch_id), ("round_id", round_id), ("bucket_id", bid), ("phase", "PLANNED"),
                ("part_idx", spec.get("part_idx")), ("created", now), ("updated", now),
                ("seq_id_start", int(self.state["buckets"][bid]["next_seq_id"])),
                ("seq_count", int(spec["chains"])), ("chains", int(spec["chains"])),
                ("cases", int(spec["chains"]) * 8), ("mode_quotas", list(spec["mode_quotas"])),
                ("start_anchor_uses", OrderedDict(self.state["buckets"][bid]["anchor_uses"])),
                ("start_stlf_ordinal", int(self.state["buckets"][bid]["stlf_ordinal"])),
                ("end_anchor_uses", None), ("end_stlf_ordinal", None), ("cases_sha256", None), ("tc_keys_sha256", None),
                ("cases_fnv1a64", None), ("real_machines", OrderedDict()), ("timings", OrderedDict()),
                ("qemu_attempts", 0), ("qemu_elapsed_s", None), ("qemu_peak_rss_kb", None), ("qemu_result_sha256", None),
                ("qemu_error", None), ("tier1_chains", 0), ("tier2_chains", 0), ("tier3_chains", 0),
                ("tier1_cases", 0), ("tier2_cases", 0), ("tier3_cases", 0), ("tier2_sample", []),
                ("batch_logged", False), ("diffed_at", None), ("fuse_reason", None), ("replay", None),
                ("new_templates", 0), ("new_pairs", 0), ("cum_templates", 0), ("cum_pairs", 0),
            ])
            self._init_real_machines(b)
            self.state["batches"][batch_id] = b
            self.event("BATCH_PLANNED", batch=batch_id, round=round_id, bucket=bid)
            self._save_state()
            return b

    def _verify_generated(self, b):
        bdir = self._batch_dir(b["batch_id"])
        cases = list(tc.iter_testcases(os.path.join(bdir, "cases.bin")))
        if sha256_file(os.path.join(bdir, "cases.bin")) != b.get("cases_sha256"):
            raise ValueError("cases.bin 的 SHA-256 与 state 不一致")
        seqs = read_jsonl(os.path.join(bdir, "seqs_meta.jsonl"))
        metas = mt.load_case_metas(bdir)
        if len(cases) != b["cases"] or len(metas) != b["cases"] or len(seqs) != b["chains"]:
            raise ValueError("拆表文件条数不对（cases %d/%d, meta %d/%d, seqs %d/%d）" % (
                len(cases), b["cases"], len(metas), b["cases"], len(seqs), b["chains"]))
        if [s["seq_id"] for s in seqs] != list(range(b["seq_id_start"], b["seq_id_start"] + b["chains"])):
            raise ValueError("seqs_meta 不是按连续 seq_id 排列")
        keys = []
        for i, (c, m) in enumerate(zip(cases, metas)):
            if c["case_id"] != m["case_id"] or c["case_id"] != i or c["code"][0] != int(m["words"][0], 16):
                raise ValueError("第 %d 条 case/元数据没有对齐" % i)
            key = gc.tc_key_from_testcase(c, b["bucket_id"])
            if key != m["tc_key"]:
                raise ValueError("第 %d 条 tc_key 与 cases.bin 不一致" % i)
            keys.append(key)
        h = hashlib.sha256()
        for k in keys:
            h.update((k + "\n").encode("ascii"))
        if h.hexdigest() != b["tc_keys_sha256"]:
            raise ValueError("tc_keys_sha256 不一致")
        return cases, metas, seqs

    def _generate(self, b):
        bdir = self._batch_dir(b["batch_id"])
        os.makedirs(bdir, exist_ok=True)
        t_gen = time.time()
        res = gc.generate_batch(
            self.world, b["bucket_id"], bdir, b["batch_id"], b["round_id"], b["seq_id_start"],
            b["mode_quotas"], b["start_anchor_uses"], b["start_stlf_ordinal"],
        )
        with self.lock:
            b["cases_sha256"] = res["cases_sha256"]
            b["tc_keys_sha256"] = res["tc_keys_sha256"]
            b["cases_fnv1a64"] = "0x%016X" % file_fnv1a64(os.path.join(bdir, "cases.bin"))
            b["phase"] = "GENERATED"
            b["end_anchor_uses"] = res["end_anchor_uses"]
            b["end_stlf_ordinal"] = res["end_stlf_ordinal"]
            b["mode_counts"] = res["mode_counts"]
            b["retries"] = res["retries"]
            b["env_fallbacks"] = res["env_fallbacks"]
            b["timings"]["gen_s"] = round(time.time() - t_gen, 3)
            b["meta_bytes_seqs"] = res["meta_bytes_seqs"]
            b["meta_bytes_cases"] = res["meta_bytes_cases"]
            b["cases_bin_bytes"] = res["cases_bin_bytes"]
            b["updated"] = now_text()
            b["gen_seconds"] = res.get("generation_seconds")
            # 桶状态和批次状态在同一次 state 写盘中推进
            bk = self.state["buckets"][b["bucket_id"]]
            bk["next_seq_id"] = res["end_seq_id"]
            bk["anchor_uses"] = res["end_anchor_uses"]
            bk["stlf_ordinal"] = res["end_stlf_ordinal"]
            bk["total_chains"] += b["chains"]
            bk["total_cases"] += b["cases"]
            self._verify_generated(b)
            b["tc_keys_verified"] = True
            self.event("BATCH_GENERATED", batch=b["batch_id"], chains=b["chains"], cases=b["cases"])
            self._save_state()
            if self._stop_after_matches(b["batch_id"], "after_gen"):
                self.stop_requested = True
                self.state["stop_reason"] = "STOP_AFTER_GEN"
                self._save_state()
        return b

    def _verify_and_store_result(self, b, mid, path, kernel=None):
        header = verify_result(path, mid, b["cases"], int(b["cases_fnv1a64"], 16))
        return header

    def _cleanup_pending_once(self):
        with self.lock:
            if not self.state["pending_remote_cleanups"]:
                return
            keep = []
            for ent in list(self.state["pending_remote_cleanups"]):
                ok, tail = self.backend.cleanup_remote(ent["machine_id"], ent["batch_id"])
                if ok:
                    bb = self.state.get("batches", {}).get(ent["batch_id"])
                    if bb and ent["machine_id"] in bb.get("real_machines", {}):
                        st = bb["real_machines"][ent["machine_id"]]
                        st["status"] = "REMOTE_CLEANED"
                        st["cleanup_pending"] = False
                    self.event("REMOTE_CLEANUP_RETRY_OK", batch=ent["batch_id"], machine=ent["machine_id"])
                else:
                    keep.append(ent)
                    self.event("REMOTE_CLEANUP_RETRY_FAIL", batch=ent["batch_id"], machine=ent["machine_id"], error=tail)
            self.state["pending_remote_cleanups"] = keep
            self._save_state()

    def _mark_pending_cleanup(self, mid, bid, rdir):
        for ent in self.state["pending_remote_cleanups"]:
            if ent["machine_id"] == mid and ent["batch_id"] == bid:
                return
        self.state["pending_remote_cleanups"].append(OrderedDict([("machine_id", mid), ("batch_id", bid), ("remote_dir", rdir)]))

    def _run_one_real(self, b, mid, repair=False):
        with self.lock:
            st = b["real_machines"][mid]
            if st["status"] in ("REMOTE_CLEANED", "FETCHED") and not repair:
                return
            if repair and st["status"] == "FAILED":
                st["attempts"] = 0
            n = b["cases"]
            bdir = self._batch_dir(b["batch_id"])
            fnv = int(b["cases_fnv1a64"], 16)
        while st["attempts"] < 3:
            with self.lock:
                st["status"] = "RUNNING"
                st["attempts"] = int(st["attempts"]) + 1
                st["error"] = None
                self._save_state()
            info = self.backend.run_real(mid, bdir, b["batch_id"], n, "none")
            ok = info.get("status") == "ok"
            if ok:
                try:
                    path = info.get("result_path") or os.path.join(bdir, "results", mid + ".bin")
                    header = self._verify_and_store_result(b, mid, path)
                except Exception as ex:
                    ok = False
                    info.setdefault("problems", []).append("结果校验失败：%s" % ex)
            if ok:
                path = info.get("result_path") or os.path.join(bdir, "results", mid + ".bin")
                with self.lock:
                    st["result_sha256"] = sha256_file(path)
                    st["kernel"] = header.get("kernel")
                    st["elapsed_s"] = info.get("seconds")
                    st["timings"] = OrderedDict((k, info.get(k)) for k in ("push_s", "exec_s", "fetch_s"))
                clean_ok, clean_tail = self.backend.cleanup_remote(mid, b["batch_id"])
                with self.lock:
                    if clean_ok:
                        st["status"] = "REMOTE_CLEANED"
                        st["cleanup_pending"] = False
                    else:
                        st["status"] = "FETCHED"
                        st["cleanup_pending"] = True
                        self._mark_pending_cleanup(mid, b["batch_id"], st["remote_dir"])
                        self.event("REMOTE_CLEANUP_PENDING", batch=b["batch_id"], machine=mid, error=clean_tail)
                    self._save_state()
                return
            with self.lock:
                st["error"] = "；".join(info.get("problems") or ["执行失败"])[:500]
                st["elapsed_s"] = info.get("seconds")
                st["timings"] = OrderedDict((k, info.get(k)) for k in ("push_s", "exec_s", "fetch_s"))
                if st["attempts"] >= 3:
                    st["status"] = "FAILED"
                else:
                    st["status"] = "PENDING"
                self._save_state()
            self.event("REAL_RETRY" if st["attempts"] < 3 else "REAL_FAILED", batch=b["batch_id"], machine=mid,
                       attempts=st["attempts"], error=st["error"])
            if st["attempts"] < 3:
                time.sleep(self.retry_delay)
                continue
        return

    def _run_real(self, b, repair=False):
        with self.lock:
            real = [m for m in self.bucket_members[b["bucket_id"]] if m != QEMU_MEMBER]
            need = [m for m in real if b["real_machines"][m]["status"] not in ("REMOTE_CLEANED", "FETCHED")]
            failed = [m for m in real if b["real_machines"][m]["status"] == "FAILED"]
            if failed and not repair:
                self.fatal_error = "批次 %s 有 FAILED 机器（%s），用 --repair-batch 补跑" % (b["batch_id"], "、".join(failed))
                self.state["stop_reason"] = "REAL_FAILED"
                self._save_state()
                return
            partial = None
            if self.stop_after and self.stop_after[0] == b["batch_id"] and self.stop_after[1].startswith("partial_real:"):
                partial = int(self.stop_after[1].split(":")[1])
            todo = need
            if partial is not None:
                first = real[:partial]
                todo = [m for m in first if b["real_machines"][m]["status"] not in ("REMOTE_CLEANED", "FETCHED")]
            elif repair:
                todo = [m for m in real if b["real_machines"][m]["status"] == "FAILED" or
                        (b["real_machines"][m]["status"] == "PENDING" and int(b["real_machines"][m]["attempts"]) == 0)]
            if not todo:
                if partial is not None:
                    self.stop_requested = True
                    self.state["stop_reason"] = "STOP_AFTER_PARTIAL_REAL"
                    self._save_state()
                    return
                if any(b["real_machines"][m]["status"] == "FAILED" for m in real):
                    self.fatal_error = "批次 %s 仍有 FAILED 机器" % b["batch_id"]
                    return
                b["phase"] = "REAL_DONE"
                self._save_state()
                return
            b["phase"] = "REAL_RUNNING"
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(todo))) as ex:
            futs = [ex.submit(self._run_one_real, b, m, repair) for m in todo]
            for fut in concurrent.futures.as_completed(futs):
                fut.result()
        with self.lock:
            b["timings"]["real_wall_s"] = round(time.time() - t0, 3)
            failed = [m for m in real if b["real_machines"][m]["status"] == "FAILED"]
            if failed:
                self.fatal_error = "批次 %s 有 FAILED 机器（%s）" % (b["batch_id"], "、".join(failed))
                self.state["stop_reason"] = "REAL_FAILED"
                self._save_state()
                return
            if partial is not None:
                self.stop_requested = True
                self.state["stop_reason"] = "STOP_AFTER_PARTIAL_REAL"
                self._save_state()
                return
            ready = all(b["real_machines"][m]["status"] in ("REMOTE_CLEANED", "FETCHED") for m in real)
            if ready:
                b["phase"] = "REAL_DONE"
                self.event("BATCH_REAL_DONE", batch=b["batch_id"], wall=b["timings"]["real_wall_s"])
                self._save_state()

    def _submit_qemu(self, b):
        bid = b["batch_id"]
        with self.lock:
            if b["phase"] == "QEMU_FAILED":
                b["qemu_attempts"] = 0
                b["phase"] = "QEMU_QUEUED"
            elif b["phase"] == "REAL_DONE":
                b["phase"] = "QEMU_QUEUED"
            elif b["phase"] == "QEMU_DONE":
                pass
            elif b["phase"] in ("QEMU_QUEUED", "QEMU_RUNNING"):
                b["phase"] = "QEMU_QUEUED"
            else:
                raise RuntimeError("批次 %s 不能提交 QEMU（phase=%s）" % (bid, b["phase"]))
            self.inflight.add(bid)
            self.state["max_in_flight"] = max(int(self.state.get("max_in_flight") or 0), len(self.inflight))
            self._save_state()
        self.event("BATCH_QUEUED", batch=bid, inflight=len(self.inflight))
        self.q.put(bid)

    def _run_diff(self, b):
        bdir = self._batch_dir(b["batch_id"])
        js = os.path.join(bdir, "diff_3b.json")
        md = os.path.join(bdir, "diff_3b.md")
        cmd = [sys.executable, "-I", "-B", os.path.join(GEN_DIR, "diff_results.py"), "--cases", bdir,
               "--out", md, "--json-out", js, "--whitelist", self.whitelist]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if not os.path.exists(js):
            raise RuntimeError("diff_results.py 没有写出 JSON（退出码 %d）：%s%s" % (p.returncode, p.stdout[-300:], p.stderr[-300:]))
        with open(js, "r", encoding="utf-8") as f:
            return json.load(f, object_pairs_hook=OrderedDict)

    def _update_coverage(self, b, seqs):
        cov = self.coverage
        if b["batch_id"] in cov.state["applied_batches"]:
            return OrderedDict([("new_templates", b.get("new_templates", 0)), ("new_pairs", b.get("new_pairs", 0)),
                                ("cum_templates", cov.unique_templates_total), ("cum_pairs", cov.unique_pairs_total)])
        delta = cov.apply_batch(b["batch_id"], seqs)
        b["new_templates"] = delta["new_templates"]
        b["new_pairs"] = delta["new_pairs"]
        b["cum_templates"] = delta["cum_templates"]
        b["cum_pairs"] = delta["cum_pairs"]
        return OrderedDict([("new_templates", delta["new_templates"]), ("new_pairs", delta["new_pairs"]),
                            ("cum_templates", delta["cum_templates"]), ("cum_pairs", delta["cum_pairs"])])

    def _full_exec_rate(self, diff, carriers):
        obm = diff.get("outcome_by_machine") or {}
        ok = sum((obm.get(mid) or {}).get("ok", 0) for mid in carriers)
        all_n = sum(sum((obm.get(mid) or {}).values()) for mid in carriers)
        return round(ok / max(1, all_n), 6), all_n

    def _write_tier2_ledger(self, b, cls, selected_chains):
        """每个 Tier 2 独立链无条件入账；只有 selected_chains 标记 replayed=True。"""
        if not cls.get("tier2_chain_info"):
            return 0
        selected = set(selected_chains)
        rows = []
        new_replayed = 0
        for seq in sorted(cls["tier2_chain_info"]):
            key = (b["batch_id"], seq)
            if key in self.tier2_ledger_keys:
                continue
            info = cls["tier2_chain_info"][seq]
            replayed = bool(seq in selected)
            rows.append(OrderedDict([
                ("batch_id", b["batch_id"]), ("round_id", b["round_id"]), ("bucket_id", b["bucket_id"]),
                ("seq_id", seq), ("case_id", info["case_id"]), ("tc_key", info["tc_key"]),
                ("diff_fields", list(info["diff_fields"])), ("minority_machines", list(info["minority_machines"])),
                ("replayed", replayed),
            ]))
            self.tier2_ledger_keys.add(key)
            if replayed:
                new_replayed += 1
        if rows:
            with open(self.tier2_ledger_path, "a", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        self.tier2_ledger_replayed += new_replayed
        total = int(self.state.get("tier2_replayed_chains_total") or 0) + new_replayed
        self.state["tier2_replayed_chains_total"] = total
        cap = int(self.tier2_global_replay_cap)
        if cap >= 0 and total >= cap and not self.state.get("tier2_global_replay_cap_reached"):
            self.state["tier2_global_replay_cap_reached"] = True
            self.event("TIER2_REPLAY_CAP_REACHED", batch=b["batch_id"], cap=cap, total=total)
        return new_replayed

    def _record_diff_evidence(self, b, diff, cls, metas, members, replay_ids=None, tier2_ids=None):
        ids = sorted(replay_ids if replay_ids is not None else (set(cls.get("tier2_sample_ids") or []) | set(cls.get("tier3_ids") or [])))
        b["tier1_chains"], b["tier2_chains"], b["tier3_chains"] = cls["tier1_chains"], cls["tier2_chains"], cls["tier3_chains"]
        b["tier1_cases"], b["tier2_cases"], b["tier3_cases"] = cls["tier1_cases"], cls["tier2_cases"], cls["tier3_cases"]
        b["tier2_sample"] = list(tier2_ids if tier2_ids is not None else cls.get("tier2_sample_ids") or [])
        b["tier3_ids"] = list(cls["tier3_ids"])
        if not ids:
            return None
        edir = os.path.join(self.out_dir, "diffs", b["batch_id"])
        os.makedirs(edir, exist_ok=True)
        src_diff = os.path.join(self._batch_dir(b["batch_id"]), "diff_3b.json")
        if os.path.exists(src_diff):
            shutil.copyfile(src_diff, os.path.join(edir, "diff.json"))
        with open(os.path.join(edir, "classification.json"), "w", encoding="utf-8") as f:
            json.dump(OrderedDict([
                ("batch_id", b["batch_id"]), ("tier1_chains", cls["tier1_chains"]), ("tier2_chains", cls["tier2_chains"]),
                ("tier3_chains", cls["tier3_chains"]), ("tier1_cases", cls["tier1_cases"]), ("tier2_cases", cls["tier2_cases"]),
                ("tier3_cases", cls["tier3_cases"]), ("tier2_sample_ids", list(tier2_ids if tier2_ids is not None else cls.get("tier2_sample_ids") or [])),
                ("tier3_ids", cls["tier3_ids"]),
            ]), f, ensure_ascii=False, indent=1)
            f.write("\n")
        if self.transport == "mock":
            # --mock-transport 的测试不做跨机回放；仍按真实回放同一套 extract 写出。
            rp.extract(self._batch_dir(b["batch_id"]), ids, edir)
            with open(os.path.join(edir, "replay_report.md"), "w", encoding="utf-8") as f:
                f.write("# 差异回放报告：%s\n\n--mock-transport 下只做本地抽取，不执行跨机回放。\n" % b["batch_id"])
            b["replay"] = OrderedDict([("cases", len(ids)), ("mock_skipped", True)])
            return None
        summ = rp.replay(self._batch_dir(b["batch_id"]), ids, members, edir, reps=self.args.replay_reps,
                         mem="sparse", targets=self.targets, remote_dir=self.args.remote_dir)
        b["replay"] = OrderedDict([("cases", len(ids)), ("verdicts", summ.get("verdicts")), ("elapsed_seconds", summ.get("elapsed_seconds"))])
        return summ

    def _batch_log_row(self, b, diff, cls, cov, full_rate, all_n):
        real = b["real_machines"]
        per = OrderedDict()
        for m, st in real.items():
            if st.get("elapsed_s"):
                per[m] = round(b["cases"] / st["elapsed_s"], 1)
            elif st.get("timings", {}).get("exec_s"):
                per[m] = round(b["cases"] / st["timings"]["exec_s"], 1)
        if b.get("qemu_elapsed_s"):
            per[QEMU] = round(b["cases"] / b["qemu_elapsed_s"], 1)
        timings = b.get("timings", {})
        push = sum((b["real_machines"][m].get("timings", {}).get("push_s") or 0) for m in real)
        fetch = sum((b["real_machines"][m].get("timings", {}).get("fetch_s") or 0) for m in real)
        execute = sum((b["real_machines"][m].get("timings", {}).get("exec_s") or 0) for m in real)
        row = OrderedDict([
            ("batch_id", b["batch_id"]), ("round_id", b["round_id"]), ("bucket_id", b["bucket_id"]),
            ("chains", b["chains"]), ("cases", b["cases"]), ("full_exec_rate", full_rate),
            ("elapsed_gen_s", timings.get("gen_s")), ("elapsed_push_s", round(push, 3)),
            ("elapsed_real_s", timings.get("real_wall_s")), ("elapsed_exec_s", round(execute, 3)),
            ("elapsed_fetch_s", round(fetch, 3)),
            ("elapsed_qemu_s", b.get("qemu_elapsed_s")), ("elapsed_diff_s", timings.get("diff_s")),
            ("elapsed_clean_s", timings.get("clean_s")), ("per_machine_cases_per_s", per),
            ("meta_bytes_seqs", b.get("meta_bytes_seqs")), ("meta_bytes_cases", b.get("meta_bytes_cases")),
            ("cases_bin_bytes", b.get("cases_bin_bytes")),
            ("tier1_chains", cls["tier1_chains"]), ("tier2_chains", cls["tier2_chains"]), ("tier3_chains", cls["tier3_chains"]),
            ("tier1_cases", cls["tier1_cases"]), ("tier2_cases", cls["tier2_cases"]), ("tier3_cases", cls["tier3_cases"]),
            ("tier2_replayed", int(b.get("tier2_replayed") or 0)),
            ("tier2_replayed_total", int(self.state.get("tier2_replayed_chains_total") or 0)),
            ("new_templates", cov.get("new_templates")), ("new_pairs", cov.get("new_pairs")),
            ("cum_templates", cov.get("cum_templates")), ("cum_pairs", cov.get("cum_pairs")),
            ("mode_counts", b.get("mode_counts")),
            ("tier2_sample", cls["tier2_sample_ids"]), ("tier3_ids", cls["tier3_ids"]),
            ("fuse_reason", b.get("fuse_reason")), ("replay", b.get("replay")),
            ("recorded_at", now_text()),
        ])
        return row

    def _append_batch_log(self, row):
        if row["batch_id"] in self.logged_ids:
            return False
        with self.lock:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.logged_ids.add(row["batch_id"])
        return True

    def _update_batch_log_field(self, batch_id, field, value):
        """清理发生在 DIFFED 落 log 之后；只原位补这一个字段，不增加第二行。"""
        with self.lock:
            rows = read_jsonl(self.log_path)
            changed = False
            for r in rows:
                if r.get("batch_id") == batch_id:
                    r[field] = value
                    changed = True
                    break
            if not changed:
                return
            tmp = self.log_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.log_path)

    def _compact_batch(self, b):
        """CLEANED 后的安全瘦身：删锚点快照，只保留审计/续跑必需的批次字段。"""
        keep = {
            "batch_id", "round_id", "bucket_id", "part_idx", "phase", "seq_id_start", "seq_count",
            "chains", "cases", "mode_quotas", "cases_sha256", "real_machines", "qemu_attempts",
            "diffed_at", "cleaned_at", "tier1_chains", "tier2_chains", "tier3_chains",
            "tier1_cases", "tier2_cases", "tier3_cases", "tc_keys_verified",
        }
        b.pop("start_anchor_uses", None)
        b.pop("end_anchor_uses", None)
        for k in list(b):
            if k not in keep:
                del b[k]
        b["compacted"] = True

    def _cleanup_local(self, b):
        t0 = time.time()
        bdir = self._batch_dir(b["batch_id"])
        if os.path.isdir(bdir):
            shutil.rmtree(bdir)
        with self.lock:
            clean_s = round(time.time() - t0, 3)
            b["timings"]["clean_s"] = clean_s
            self._update_batch_log_field(b["batch_id"], "elapsed_clean_s", clean_s)
            b["phase"] = "CLEANED"
            b["cleaned_at"] = now_text()
            self._compact_batch(b)
            bk = self.state["buckets"][b["bucket_id"]]
            if b["batch_id"] not in bk["completed_batches"]:
                bk["completed_batches"].append(b["batch_id"])
            self._save_state()
            self._remove_inflight(b["batch_id"])
            self.event("BATCH_CLEANED", batch=b["batch_id"], seconds=clean_s)

    def _process_diff(self, b, members, metas):
        t_diff = time.time()
        diff = self._run_diff(b)
        case_metas = {m["case_id"]: m for m in metas}
        cls = classify_batch(b["batch_id"], b["bucket_id"], diff, case_metas, members)
        b["tier1_chains"], b["tier2_chains"], b["tier3_chains"] = cls["tier1_chains"], cls["tier2_chains"], cls["tier3_chains"]
        b["tier1_cases"], b["tier2_cases"], b["tier3_cases"] = cls["tier1_cases"], cls["tier2_cases"], cls["tier3_cases"]
        b["tier2_sample"] = list(cls["tier2_sample_ids"])
        b["tier3_ids"] = list(cls["tier3_ids"])
        # 全局 Tier 3 去重计数
        known = {tuple(x) for x in (self.state.get("tier3_chain_keys") or [])}
        for seq in cls["chain_tier"]:
            if cls["chain_tier"][seq] == 3:
                known.add((b["bucket_id"], seq))
        self.state["tier3_chain_keys"] = [list(x) for x in sorted(known)]
        self.state["total_tier3_chains"] = len(known)

        all_tier2 = sorted(cls["tier2_chain_info"])
        batch_cap = max(0, int(self.tier2_batch_replay_cap))
        global_cap = int(self.tier2_global_replay_cap)
        cur_total = int(self.state.get("tier2_replayed_chains_total") or 0)
        selected = []
        for seq in all_tier2:
            if len(selected) >= batch_cap:
                break
            if global_cap == 0:
                break
            if global_cap > 0 and cur_total + len(selected) >= global_cap:
                break
            selected.append(seq)
        selected_ids = sorted(c for seq in selected for c in cls["cases_by_chain"][seq] if cls["case_tier"][c] == 2)
        replay_ids = sorted(set(selected_ids) | set(cls["tier3_ids"]))
        b["tier2_replayed"] = len(selected)
        b["tier2_selected_chains"] = list(selected)
        if cls["tier3_chains"] or cls["tier2_chains"]:
            self._record_diff_evidence(b, diff, cls, metas, members, replay_ids=replay_ids, tier2_ids=selected_ids)
        self._write_tier2_ledger(b, cls, selected)
        cov = self._update_coverage(b, metas_to_seqs(metas))
        full_rate, all_n = self._full_exec_rate(diff, members)
        b["full_exec_rate"] = full_rate
        b["diff_summary"] = OrderedDict([("compared", diff.get("compared")), ("agree", diff.get("agree")),
                                         ("diverge", diff.get("diverge")), ("unexplained", diff.get("unexplained"))])
        b["timings"]["diff_s"] = round(time.time() - t_diff, 3)
        b["diffed_at"] = now_text()
        reason = fuse_decision(cls["tier3_chains"], self.state["total_tier3_chains"], cls["tier2_chains"],
                               self.fuse_batch_limit, self.fuse_total_limit)
        if reason:
            b["fuse_reason"] = reason
            self.state["fuse_reason"] = reason
            self.fuse_reason = reason
            self.state["stop_reason"] = reason
            self.event("FUSE", batch=b["batch_id"], reason=reason, total_tier3=self.state["total_tier3_chains"])
        row = self._batch_log_row(b, diff, cls, cov, full_rate, all_n)
        self._append_batch_log(row)
        b["batch_logged"] = True
        b["phase"] = "DIFFED"
        self._save_state()
        return cls

    def _process_qemu(self, bid):
        with self.lock:
            b = self.state["batches"][bid]
        bdir = self._batch_dir(bid)
        n = b["cases"]
        if b["phase"] == "QEMU_DONE":
            pass
        else:
            for attempt in range(int(b.get("qemu_attempts") or 0) + 1, 4):
                with self.lock:
                    b["phase"] = "QEMU_RUNNING"
                    b["qemu_attempts"] = attempt
                    b["qemu_error"] = None
                    self._save_state()
                info = self.backend.run_qemu(bdir, self.args.cpu, "none", self.qemu_delay)
                if info.get("status") == "ok":
                    try:
                        verify_result(os.path.join(bdir, "results", QEMU + ".bin"), QEMU, n, int(b["cases_fnv1a64"], 16))
                    except Exception as ex:
                        info["status"], info["problems"] = "failed", ["QEMU 结果校验失败：%s" % ex]
                if info.get("status") == "ok":
                    with self.lock:
                        b["phase"] = "QEMU_DONE"
                        b["qemu_elapsed_s"] = info.get("seconds")
                        b["qemu_peak_rss_kb"] = info.get("peak_rss_kb")
                        b["qemu_result_sha256"] = info.get("result_sha256")
                        b["qemu_error"] = None
                        self._save_state()
                    self.event("QEMU_DONE", batch=bid, attempts=attempt, seconds=b["qemu_elapsed_s"])
                    break
                with self.lock:
                    b["qemu_error"] = "；".join(info.get("problems") or ["QEMU 失败"])[:500]
                    self._save_state()
                self.event("QEMU_RETRY" if attempt < 3 else "QEMU_FAILED", batch=bid, attempt=attempt, error=b["qemu_error"])
                if attempt < 3:
                    time.sleep(self.retry_delay)
                else:
                    with self.lock:
                        b["phase"] = "QEMU_FAILED"
                        self.fatal_error = "QEMU 连续 3 次失败：%s" % b["qemu_error"]
                        self.state["stop_reason"] = "QEMU_FAILED"
                        self._save_state()
                    return
        with self.lock:
            if self.stop_after and self.stop_after == (bid, "before_diff"):
                self.stop_requested = True
                self.state["stop_reason"] = "STOP_BEFORE_DIFF"
                self._save_state()
                self.event("STOP_BEFORE_DIFF", batch=bid)
                return
            if b["phase"] in ("QEMU_DONE", "DIFFED"):
                members = [m for m in self.bucket_members[b["bucket_id"]] if m != QEMU_MEMBER] + [QEMU]
                metas = mt.load_case_metas(bdir)
                if b["phase"] != "DIFFED":
                    try:
                        self._process_diff(b, members, metas)
                    except Exception as ex:
                        self.fatal_error = "diff: %s" % ex
                        self.event("ERROR", batch=bid, error=str(ex))
                        self._save_state()
                        return
                if self.stop_after and self.stop_after == (bid, "before_cleanup"):
                    self.stop_requested = True
                    self.state["stop_reason"] = "STOP_BEFORE_CLEANUP"
                    self._save_state()
                    self.event("STOP_BEFORE_CLEANUP", batch=bid)
                    return
                if b.get("fuse_reason"):
                    self.stop_requested = True
                    self.state["stop_reason"] = b["fuse_reason"]
                    self._save_state()
                    return
                self._cleanup_local(b)

    def _recover_diffed(self):
        with self.lock:
            for bid, b in list(self.state.get("batches", {}).items()):
                if b.get("phase") == "DIFFED" and not b.get("fuse_reason"):
                    self.event("RECOVER_CLEANUP", batch=bid)
                    self._cleanup_local(b)

    def _process_batch(self, spec):
        batch_id = spec["batch_id"]
        if batch_id in self.state["batches"]:
            b = self.state["batches"][batch_id]
            phase = b["phase"]
            if phase == "CLEANED":
                return
            if phase != "PLANNED" and os.path.exists(self._batch_dir(batch_id)):
                self._verify_generated(b)
                with self.lock:
                    b["tc_keys_verified"] = True
                    self._save_state()
            if phase == "PLANNED":
                b = self._generate(b)
                if self.stop_requested:
                    return
                phase = b["phase"]
            if phase == "GENERATED":
                self._run_real(b)
                if self.stop_requested or self.fatal_error:
                    return
                phase = b["phase"]
            if phase == "REAL_RUNNING":
                self._run_real(b)
                if self.stop_requested or self.fatal_error:
                    return
                phase = b["phase"]
            if phase == "REAL_DONE":
                self._submit_qemu(b)
            elif phase in ("QEMU_QUEUED", "QEMU_RUNNING", "QEMU_DONE", "QEMU_FAILED"):
                self._submit_qemu(b)
            elif phase == "DIFFED":
                if b.get("fuse_reason"):
                    self.fuse_reason = b["fuse_reason"]
                    self.stop_requested = True
                    return
                self._cleanup_local(b)
            elif phase == "CLEANED":
                return
            else:
                raise RuntimeError("未知 phase %s" % phase)
        else:
            b = self._new_batch(spec)
            b = self._generate(b)
            if self.stop_requested:
                return
            self._run_real(b)
            if self.stop_requested or self.fatal_error:
                return
            if b["phase"] == "REAL_DONE":
                self._submit_qemu(b)

    def _all_cleaned(self):
        for batch_id in self.batch_specs:
            b = self.state["batches"].get(batch_id)
            if not b or b.get("phase") != "CLEANED":
                return False
        return True

    def _finish(self, code=0):
        with self.lock:
            self.state["finished"] = bool(self._all_cleaned() and not self.stop_requested and not self.fatal_error and not self.fuse_reason)
            if self.state["finished"]:
                self.state["stop_reason"] = None
            else:
                if self.fatal_error:
                    self.state["stop_reason"] = self.state.get("stop_reason") or self.fatal_error
                elif self.fuse_reason:
                    self.state["stop_reason"] = self.fuse_reason
            self._save_state()
        return code

    def _disk_check(self, round_id, reason):
        local_free = shutil.disk_usage(self.out_dir).free
        local_gib = local_free / float(GIB)
        remote_rows = []
        low_hosts = []
        min_host, min_gib = None, None
        any_remote_low = False
        for g in self.disk_groups:
            free = self.backend.remote_free_bytes(g["representative"], round_id)
            row = OrderedDict([("host", g["host"]), ("machines", list(g["machines"])), ("free_bytes", free)])
            if free is None:
                row["free_gib"] = None
                row["ok"] = None
            else:
                gib = round(free / float(GIB), 3)
                ok = gib >= self.min_remote_free_gib
                row["free_gib"] = gib
                row["ok"] = ok
                if not ok:
                    any_remote_low = True
                    low_hosts.append(g["host"])
                if min_gib is None or gib < min_gib:
                    min_gib, min_host = gib, g["host"]
            remote_rows.append(row)
        local_ok = local_gib >= self.min_local_free_gib
        ok = local_ok and not any_remote_low
        self.event("DISK_CHECK", round=round_id, reason=reason, local_free_gib=round(local_gib, 3),
                   min_local_free_gib=self.min_local_free_gib, min_remote_free_gib=self.min_remote_free_gib,
                   remote=remote_rows, ok=ok)
        with self.lock:
            self.state["last_min_remote_free_gib_host"] = min_host
            self.state["last_min_remote_free_gib"] = min_gib
            self._save_state()
        if not ok:
            self.event("LOW_DISK_PAUSE", round=round_id, reason=reason, local_ok=local_ok, low_hosts=low_hosts,
                       local_free_gib=round(local_gib, 3), min_local_free_gib=self.min_local_free_gib)
        return not ok

    def _drain_existing_inflight(self):
        with self.lock:
            ids = sorted(self.inflight)
        for bid in ids:
            b = self.state.get("batches", {}).get(bid)
            if not b:
                continue
            if b.get("phase") in ("REAL_DONE", "QEMU_QUEUED", "QEMU_RUNNING", "QEMU_DONE", "QEMU_FAILED"):
                self._submit_qemu(b)
            elif b.get("phase") == "DIFFED" and not b.get("fuse_reason"):
                self._cleanup_local(b)

    def _low_disk_stop(self, round_id, startup=False):
        self.low_disk_guard = True
        self.low_disk_info = {"round": round_id, "startup": startup}
        if startup:
            self._drain_existing_inflight()
        self._wait_all()
        with self.lock:
            self.stop_requested = True
            self.state["stop_reason"] = "LOW_DISK_GUARD"
            self._save_state()

    def _round_cleaned(self, r):
        return all(self.state["batches"].get(s["batch_id"], {}).get("phase") == "CLEANED" for s in self.round_specs[r])

    def _maybe_milestone(self, r):
        if r in self.milestone_rounds:
            return
        if not ((r + 1) % self.milestone_every == 0 or r == self.rounds - 1):
            return
        if not self._round_cleaned(r):
            return
        rows = read_jsonl(self.log_path)
        total_chains = sum(int(x.get("chains") or 0) for x in rows)
        total_cases = sum(int(x.get("cases") or 0) for x in rows)
        batches_cleaned = sum(1 for b in self.state.get("batches", {}).values() if b.get("phase") == "CLEANED")
        started = float(self.state.get("campaign_started_unix") or time.time())
        wall = max(0.0, time.time() - started)
        rate = total_cases / wall if wall > 0 else 0.0
        target_cases = sum(sum(s["cases"] for s in self.round_specs[x]) for x in range(self.rounds))
        window_rows = [x for x in rows if int(x.get("round_id", -1)) in range(max(0, r - 4), r + 1)]
        window_new = sum(int(x.get("new_pairs") or 0) for x in window_rows)
        window_chains = sum(int(x.get("chains") or 0) for x in window_rows)
        row = OrderedDict([
            ("round_done", r), ("total_rounds", self.rounds), ("batches_cleaned", batches_cleaned),
            ("total_chains", total_chains), ("total_cases", total_cases),
            ("wall_elapsed_s", round(wall, 1)), ("e2e_cases_per_s", round(rate, 2)),
            ("eta_s", round((target_cases - total_cases) / rate, 1) if rate > 0 and target_cases >= total_cases else 0.0),
            ("unique_pairs_total", self.coverage.unique_pairs_total),
            ("window5_new_pairs", window_new),
            ("window5_pairs_per_chain", round(window_new / window_chains, 4) if window_chains else 0.0),
            ("tier1_chains_total", sum(int(x.get("tier1_chains") or 0) for x in rows)),
            ("tier2_chains_total", sum(int(x.get("tier2_chains") or 0) for x in rows)),
            ("tier2_replayed_total", int(self.state.get("tier2_replayed_chains_total") or 0)),
            ("tier3_chains_total", int(self.state.get("total_tier3_chains") or 0)),
            ("max_in_flight_observed", int(self.state.get("max_in_flight") or 0)),
            ("min_remote_free_gib_host", self.state.get("last_min_remote_free_gib_host")),
            ("min_remote_free_gib", self.state.get("last_min_remote_free_gib")),
        ])
        with self.lock:
            with open(self.progress_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.milestone_rounds.add(r)
        print("MILESTONE " + json.dumps(row, ensure_ascii=False, separators=(",", ":")), flush=True)

    def run(self):
        if self.args.cleanup_pending:
            self._cleanup_pending_once()
            return 0
        if self.args.repair_batch:
            return self.repair()
        self._cleanup_pending_once()
        if self.state.get("finished"):
            print("这次 campaign 已经 finished；没有需要继续的批次。")
            return 0
        self._recover_diffed()
        self._start_worker()
        try:
            startup_round = self._first_pending_round()
            if startup_round is not None:
                low = self._disk_check(startup_round, "startup")
                self._disk_checked_rounds.add(startup_round)
                if low:
                    self._low_disk_stop(startup_round, startup=True)
                    return self._finish(2)
            for r in range(self.rounds):
                if self.stop_requested or self.fatal_error or self.fuse_reason or self.low_disk_guard:
                    break
                if r > 0 and r % max(1, self.disk_check_interval_rounds) == 0 and r not in self._disk_checked_rounds:
                    low = self._disk_check(r, "interval")
                    self._disk_checked_rounds.add(r)
                    if low:
                        self._low_disk_stop(r, startup=False)
                        break
                for spec in self.round_specs[r]:
                    if self.stop_requested or self.fatal_error or self.fuse_reason or self.low_disk_guard:
                        break
                    if self.state.get("pending_remote_cleanups"):
                        self._cleanup_pending_once()
                    self._wait_for_slot()
                    self._process_batch(spec)
                if self.stop_requested or self.fatal_error or self.fuse_reason or self.low_disk_guard:
                    break
                if self.stop_after_round is not None and r == self.stop_after_round:
                    self._wait_all()
                    self.stop_requested = True
                    self.state["stop_reason"] = "STOP_AFTER_ROUND"
                    self._save_state()
                    break
                if (r + 1) % self.milestone_every == 0 or r == self.rounds - 1:
                    self._wait_all()
                    if (not self.stop_requested and not self.fatal_error and not self.fuse_reason
                            and not self.low_disk_guard and self._round_cleaned(r)):
                        self._maybe_milestone(r)
            if not self.stop_requested and not self.fatal_error and not self.fuse_reason and not self.low_disk_guard:
                self._wait_all()
        finally:
            self._stop_worker()
        if self.low_disk_guard:
            return self._finish(2)
        if self.fuse_reason:
            return self._finish(3)
        if self.fatal_error:
            return self._finish(1)
        return self._finish(0)

    def repair(self):
        bid = self.args.repair_batch
        if bid not in self.state.get("batches", {}):
            raise SystemExit("state 里没有批次 %s" % bid)
        b = self.state["batches"][bid]
        self._cleanup_pending_once()
        self._start_worker()
        try:
            if b["phase"] in ("REAL_RUNNING", "REAL_DONE"):
                with self.lock:
                    for st in b["real_machines"].values():
                        if st["status"] == "FAILED":
                            st["status"] = "PENDING"
                            st["attempts"] = 0
                    self._save_state()
                self._run_real(b, repair=True)
                if b["phase"] == "REAL_DONE":
                    self._submit_qemu(b)
            elif b["phase"] == "QEMU_FAILED":
                with self.lock:
                    b["qemu_attempts"] = 0
                    b["phase"] = "QEMU_QUEUED"
                    self._save_state()
                self._submit_qemu(b)
            elif b["phase"] == "DIFFED":
                self._cleanup_local(b)
                return 0
            elif b["phase"] == "CLEANED":
                print("批次 %s 已 CLEANED" % bid)
                return 0
            else:
                spec = self.batch_specs.get(bid)
                if spec is None:
                    raise SystemExit("state 里的批次 %s 不在当前 round plan 中" % bid)
                self._process_batch(spec)
            self._wait_all()
        finally:
            self._stop_worker()
        return self._finish(1 if (self.fatal_error or self.fuse_reason) else 0)

    def cleanup_pending(self):
        self._cleanup_pending_once()

    def close(self):
        try:
            self.events_fp.close()
        except Exception:
            pass


def qemu_tcg_benchmark(args):
    """任务 4.2 的独立基准：5,000 条 b_c3deb2a3 链 × 8 环境 = 40,000 条，
    在 /tmp/el0_qemu_tcg_bench 里生成 10k/20k/40k 三档并删掉。"""
    base = "/tmp/el0_qemu_tcg_bench"
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    try:
        wa = gc.make_args(["--emit", base, "--seed", str(args.bench_seed), "--no-llvm", "--stats", "-"])
        wa.targets = args.targets
        world = gc.World(wa).setup()
        bdir = os.path.join(base, "batch")
        t_gen = time.time()
        gc.generate_batch(world, "b_c3deb2a3", bdir, "bench_3b1", 0, 0, [2500, 1250, 625, 625], {}, 0)
        gen_s = round(time.time() - t_gen, 3)
        cases_path = os.path.join(bdir, "cases.bin")
        with open(cases_path, "rb") as f:
            all_cases = f.read()
        unit = len(all_cases) // 40000
        tiers = []
        for n in (10000, 20000, 40000):
            name = "cases_%dk.bin" % (n // 1000)
            with open(os.path.join(bdir, name), "wb") as f:
                f.write(all_cases[:n * unit])
            info = run_qemu_process(bdir, name, "bench_%dk" % (n // 1000), args.cpu, "none")
            seconds = info.get("seconds")
            tiers.append(OrderedDict([
                ("cases", n), ("elapsed_s", seconds),
                ("cases_per_s", round(n / seconds, 1) if seconds else None),
                ("peak_rss_kb", info.get("peak_rss_kb")), ("status", info.get("status")),
                ("problems", info.get("problems")),
            ]))
        out = OrderedDict([("generated_chains", 5000), ("generated_cases", 40000), ("generation_s", gen_s),
                           ("tiers", tiers), ("qemu", QEMU_BIN), ("cpu", args.cpu), ("mem", "none")])
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return out
    finally:
        shutil.rmtree(base, ignore_errors=True)


def metas_to_seqs(metas):
    """从合并后的用例元数据还原按 seq_id 去重的链级视图（供覆盖统计）。"""
    out = OrderedDict()
    for m in metas:
        sid = m.get("seq_id")
        if sid in out:
            continue
        out[sid] = OrderedDict([
            ("seq_id", sid), ("mode", m.get("mode")), ("uids", m.get("uids") or []),
            ("stlf_info", m.get("stlf_info")), ("contains_kp920_watch", m.get("contains_kp920_watch")),
            ("has_nzcv_reader_after_kp920", m.get("has_nzcv_reader_after_kp920")),
        ])
    return list(out.values())


def build_parser():
    p = argparse.ArgumentParser(prog="run_chain_3b.py", description="M2-b1 长跑编排器")
    p.add_argument("--out-dir", default=os.path.join(EL0_MVP_DIR, "cross_campaigns/m2_chain_3b1"))
    p.add_argument("--profile", default=None, help="provisional_3b1（默认）、auto_sqrt_v1 或 mock_*（测试）")
    p.add_argument("--quota-profile", default=None, help="auto_sqrt_v1 等；与 --profile 等价，同时给时必须一致")
    p.add_argument("--rounds", type=int, default=None)
    p.add_argument("--target-rounds", type=int, default=None)
    p.add_argument("--round-chains", type=int, default=None, help="auto_sqrt_v1 每轮链数（默认 10000）")
    p.add_argument("--max-batch-cases", type=int, default=None, help="单批用例硬上限（默认 40000；自动切子批）")
    p.add_argument("--min-bucket-share", type=float, default=None, help="auto_sqrt_v1 保底份额（默认 0.02）")
    p.add_argument("--buckets", default=None, help="逗号分隔；默认 profile 的全部桶")
    p.add_argument("--seed", type=int, default=None, help="新 campaign 默认 20261229；resume 从 state 读")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--allow-hash-mismatch", action="store_true")
    p.add_argument("--repair-batch", default=None)
    p.add_argument("--cleanup-pending", action="store_true")
    p.add_argument("--stop-after", default=None, help="<batch_id>:after_gen|partial_real:<k>|before_diff|before_cleanup")
    p.add_argument("--stop-after-round", type=int, default=None)
    p.add_argument("--fuse-batch-limit", type=int, default=20)
    p.add_argument("--fuse-total-limit", type=int, default=50)
    p.add_argument("--tier2-batch-replay-cap", type=int, default=None, help="每批最多回放 Tier 2 独立链数（默认 2；B2 正式用 1）")
    p.add_argument("--tier2-global-replay-cap", type=int, default=None, help="Tier 2 全局回放上限；0 不回放，-1 不限（默认 20）")
    p.add_argument("--min-remote-free-gib", type=float, default=None, help="远端最低可用空间 GiB（默认 1.0）")
    p.add_argument("--min-local-free-gib", type=float, default=None, help="本地最低可用空间 GiB（默认 10.0）")
    p.add_argument("--disk-check-interval-rounds", type=int, default=None, help="每多少轮检查一次磁盘（默认 5）")
    p.add_argument("--milestone-every", type=int, default=None, help="每多少轮写一条覆盖里程碑（默认 5；最后一轮必写）")
    p.add_argument("--qemu-delay-sec", type=float, default=0.0)
    p.add_argument("--mock-transport", action="store_true")
    p.add_argument("--mock-real-delay", type=float, default=0.05)
    p.add_argument("--retry-delay", type=float, default=3.0)
    p.add_argument("--replay-reps", type=int, default=5)
    p.add_argument("--remote-dir", default="el0_mvp")
    p.add_argument("--targets", default=os.path.join(EL0_MVP_DIR, "machines", "ssh_targets.txt"))
    p.add_argument("--cpu", default="max")
    p.add_argument("--qemu-bench", action="store_true", help="任务 4.2 的 40k QEMU TCG 基准（不进长跑 state）")
    p.add_argument("--bench-seed", type=int, default=20261229)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.qemu_bench:
        qemu_tcg_benchmark(args)
        return 0
    runner = Runner(args)
    try:
        return runner.run()
    finally:
        runner.close()


if __name__ == "__main__":
    sys.exit(main())
