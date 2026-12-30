
# 步骤 3（M2-b2）任务书：长跑编排器 500 万级加固、自动配额与 504 万条正式压测

## 0. 本阶段目的、核心参数与严格边界

### 0.1 本阶段目的
M2-b1 的 48,000 条真实机队试跑与 58 项故障注入测试已全部通过（完整执行率 100.00%、拆表压缩 23.3 倍、40,000 条单进程 QEMU TCG 吞吐无退化、实弹 `--resume` 逐字节一致）。本轮（M2-b2）只做两件事：
1. **对 `gen/run_chain_3b.py` 做 4 项面向 500 万级规模的精准加固与自动配额改造**（并补齐离线单测 + 全量回归）；
2. **执行正式 5,040,000 条（63 整轮 × 80,000 条/轮 = 630,000 条独立依赖链 × 8 组环境）的跨机多指令长跑压测**，产出最终分歧台账、覆盖率增长曲线与轻量归档证据。

### 0.2 已拍板锁定的生产配置（严禁擅自更改）
- **环境数**：保持每条依赖链固定 **8 组环境**（与 M2-a / M2-b1 完全一致，不做 4 组轮换）。
- **QEMU 策略**：保持 **异步全量 QEMU**（每批独立子进程 `qemu-aarch64-static -cpu max --mem none`，有界队列 `W = 2` 背压）。
- **A720 / A520 同板策略**：**保持并行执行 + 远端路径 `<machine_id>/<batch_id>` 隔离**，不做同板串行错峰（B1 推测 A520 是同板墙钟瓶颈，并行总耗时反而短于串行）。
- **规模与轮次**：固定按数量推进，**不设时间上限、不做自动早停**。每轮固定 **`round_chains = 10,000`** 条链（**`80,000`** 条用例），跑满 **`63` 整轮 = `630,000` 条独立链 = `5,040,000` 条用例**（单批硬上限 `max_batch_cases = 40,000`，超限自动切分）。
- **新种子与输出目录**：`--seed 20261230`；输出目录固定为 **`el0_mvp/cross_campaigns/m2_chain_3b2/`**（位于本地 607 GB 根分区，严禁使用 6.1 GB 的 `/tmp`；已被 `.gitignore` 的 `el0_mvp/cross_campaigns/m2_chain_3b*/` 忽略）。
- **SSH 凭据前提**：仓库不含私钥；本地改造、单测与回归可先行完成，启动 63 轮真机长跑前需用户解锁 `ssh-agent`（且**不可设短超时**，确保覆盖起码约 3.5–4.5 小时（估计）无人值守运行）。
- **冻结区（零改动）**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`（开跑前与收尾均用 `machines/cross_frozen.sha256` 复核 116/116）、`cross/whitelist.jsonl`、`cross_campaigns/all7_smoke/`、`cross_campaigns/m2_chain_3a/`、`s2_boundary/`（只读复用骨架池）。
- **本轮不做**：不引入 `P/Q` 屏障自差分（留 M2-c）、不做 M3 结构化变异与覆盖率反馈种子池、不放行 `UDF`/`exclusive`/`pauth`/`mte`/SVE/SME、不恢复旧单指令白名单（继续使用空 `empty_whitelist.jsonl`）。

---

## 1. 任务 1：面向 500 万级长跑的 4 项精准加固（修改 `gen/run_chain_3b.py`）

所有新增功能必须保持对 M2-b1 已有 CLI 参数和 `tests/test_chain_3b.py` 全部 58 项测试 **100% 向后兼容**。

### 1.1 自动桶配额算法与超限子批切分（`--quota-profile auto_sqrt_v1`）
取代手工写死桶哈希的 `provisional_3b1`（保留 `provisional_3b1` 仅供历史兼容与测试）。新增 `--quota-profile auto_sqrt_v1`（并配合 `--round-chains 10000`、`--max-batch-cases 40000`、`--min-bucket-share 0.02`），**完全根据运行时各动态桶的活跃独占模板数动态计算，不出现任何硬编码桶名**：

1. **输入**：运行时动态分桶得到的活跃桶列表 `[(bucket_id, n_i)]`，其中 `n_i = len(exclusive_pool[bucket_id])`（已剔除 `UDF` 与 `exclusive` 后的多指令有效独占模板数），且只纳入 `n_i >= 1` 的桶。设桶总数 `B = len(buckets)`，单轮总链数 `R = round_chains`（默认 `10,000`）。
2. **精确计算步骤（必须严格按以下伪代码实现，确保零浮点/破平歧义）**：
   ```python
   def compute_auto_sqrt_quotas(
       bucket_counts: list[tuple[str, int]],
       round_chains: int = 10000,
       min_share: float = 0.02,
       max_floor_sum: float = 0.40,
   ) -> tuple[dict[str, float], dict[str, int]]:
       assert len(bucket_counts) > 0 and round_chains >= len(bucket_counts)
       # 防止桶数极多时保底之和超过 max_floor_sum
       eff_min = min(min_share, max_floor_sum / len(bucket_counts))
       raw_w = {bid: math.sqrt(max(1, n)) for bid, n in bucket_counts}

       # 迭代保底截断（Water-filling floor）
       frozen: dict[str, float] = {}
       unfrozen: set[str] = set(raw_w.keys())
       while True:
           rem_share = 1.0 - sum(frozen.values())
           w_sum = sum(raw_w[bid] for bid in unfrozen)
           newly_frozen = [
               bid for bid in sorted(unfrozen)
               if rem_share * (raw_w[bid] / w_sum) < eff_min
           ]
           if not newly_frozen:
               shares = dict(frozen)
               for bid in unfrozen:
                   shares[bid] = rem_share * (raw_w[bid] / w_sum)
               break
           for bid in newly_frozen:
               frozen[bid] = eff_min
               unfrozen.remove(bid)

       # 最大余数法（Hamilton Method）精确取整至 round_chains
       exact = {bid: shares[bid] * round_chains for bid in shares}
       alloc = {bid: math.floor(exact[bid]) for bid in exact}
       rem = round_chains - sum(alloc.values())
       # 确定性破平：小数余数降序 -> 原始权重降序 -> bucket_id 字典序升序
       tie_order = sorted(
           exact.keys(),
           key=lambda bid: (-(exact[bid] - alloc[bid]), -raw_w[bid], bid),
       )
       for bid in tie_order[:rem]:
           alloc[bid] += 1
       assert sum(alloc.values()) == round_chains
       return shares, alloc



3. **4 种模式精确取整（同样采用最大余数法）**：
* 对任意批次链数 `C`，按固定目标比例 `[("general_dep", 0.50), ("stlf_chain", 0.25), ("flag_chain", 0.125), ("cross_domain_chain", 0.125)]` 计算 `exact_m = C * ratio`，先向下取整，余数 `C - sum(floors)` 按 `(小数余数降序, 模式优先级索引 0→3 升序)` 逐个 `+1`，保证 4 模式之和严格等于 `C`。


4. **桶遍历顺序（固定确定性）**：每轮内按 `(-alloc[bid], bid)` 降序依次调度各桶（大桶先跑，小桶后跑，同链数按 `bucket_id` 升序）。
5. **超限子批自动切分规则（`max_batch_cases = 40,000`）**：
* 设 `max_batch_chains = max_batch_cases // 8`（默认 `5,000` 链）。
* 若某桶本轮分配 `alloc[bid] <= max_batch_chains`：生成 **1 个批次**，沿用原命名 `batch_id = f"r{round_id:04d}_{bid}"`。
* 若某桶本轮分配 `alloc[bid] > max_batch_chains`（例如未来机队结构变化导致单桶超限）：均匀切分为 `S = math.ceil(alloc[bid] / max_batch_chains)` 个子批；令 `q, r = divmod(alloc[bid], S)`，前 `r` 个子批各分 `q + 1` 链，后 `S - r` 个子批各分 `q` 链；命名固定为 `batch_id = f"r{round_id:04d}_{bid}_p{part_idx:02d}"`（`part_idx = 0..S-1`），每个子批独立调用 4 模式取整函数，并共享同一桶的连续递增 `next_seq_id`、`anchor_uses` 和 `stlf_ordinal`。


6. **在 `state.json` 固化计算快照**：初始化时将计算出的 `computed_round_quotas`（含各桶 `n_exclusive`、`share`、`chains`、`cases`、`sub_batches`、`mode_quotas`）写入 `state.json`，`--resume` 时校验一致性。
7. **当前 6 桶示例算例（仅供参考核对，实际运行严格以运行时 `len(exclusive_pool)` 计算为准）**：
若运行时 6 桶活跃独占模板数为 `(683, 338, 37, 17, 9, 4)`，`round_chains=10000` 时：
* `b_c3deb2a3`: `43.76%` → `4,376` 链 / `35,008` 用例（`2188/1094/547/547`，≤ 40,000，不切子批）
* `b_ea0a20ce`: `30.78%` → `3,078` 链 / `24,624` 用例（`1539/769/385/385`）
* `b_e7526744`: `10.18%` → `1,019` 链 / `8,152` 用例（`510/255/127/127`）
* `b_01a18228`: `6.90%` → `690` 链 / `5,520` 用例（`345/173/86/86`）
* `b_d1f70ac4`: `5.02%` → `502` 链 / `4,016` 用例（`251/125/63/63`）
* `b_e7d9a61e`: `3.35%` → `335` 链 / `2,680` 用例（`167/84/42/42`）
* 合计 `10,000` 链 / `80,000` 用例；63 整轮合计 `378` 批 / `630,000` 链 / `5,040,000` 用例。



### 1.2 `coverage_state` 位图化与 `state.json` 瘦身（解决 378 批 JSON 膨胀）

1. **固定体积相邻模板对位图（~145 KiB 封顶，替代 JSON 字符串对列表）**：
* 初始化时将所有多指令活跃模板按字典序固化为 `uid_list = sorted(all_active_uids)`（长度 `M`，当前 `1,088`），写入一次 **`coverage_uids.json`**（后续永不重写），并在内存中建立 `uid_to_idx: dict[str, int]`。
* 用紧凑二进制位图文件 **`coverage_pairs.bin`** 存储所有已见相邻模板对 `(uid_a, uid_b)`：总字节数 `math.ceil(M * M / 8)`（`M=1088` 时恒定 **`147,968` 字节 ≈ 144.5 KiB**）；位置映射为 `bit_idx = idx_a * M + idx_b`，字节下标 `bit_idx >> 3`，掩码 `1 << (bit_idx & 7)`。
* 每次批次进入 `DIFFED` 时，先检查 `batch_id not in coverage_state["applied_batches"]`（**幂等保护**，防止异常重入重复累加）：
* 统计本批从 `0` 翻转为 `1` 的比特数记为 `new_unique_pairs`，更新 `unique_pairs_total`、`template_hit_counts`、`mode_counts`、`stlf_counts`，并将 `batch_id` 加入 `applied_batches`；
* 原子写 `coverage_pairs.bin`（写 `.tmp` → `fsync` → `os.replace`）与轻量 `coverage_state.json`（只存标量、1,088 长度的模板命中计数、模式/STLF 统计、`applied_batches` 列表和 `pairs_bitmap_sha256`，体积始终 `< 50 KB`）。




2. **`state.json` 的 `CLEANED` 批次安全瘦身**：
* 在 378 批下，每个批次对象里最占空间的是 `start_anchor_uses` 和 `end_anchor_uses`（每份含数百条完整 UID 字符串，两份 × 378 批会膨胀到数十 MB）。
* **安全瘦身规则**：当某批次状态推进至 **`CLEANED`** 时，将其中的 `start_anchor_uses` 与 `end_anchor_uses` 删除（或置为 `null`），并标记 `"compacted": true`；**完整保留 `status`、`round_id`、`bucket_id`、`seq_id_start`、`seq_count`、`cases_sha256`、`real_machines`（含各机 `attempts`/`status`/`result_sha256`）、`qemu_attempts`、`diffed_at`、`cleaned_at` 及 `tier1/2/3` 计数**，既把 378 批后的 `state.json` 控制在 `< 1 MB`，又不破坏任何既有单测对 `attempts`/`diffed_at`/`cases_sha256` 的断言。



### 1.3 Tier 2 全局回放上限 + 远端/本地低盘保护

1. **Tier 2 回放双上限与台账（防止上百条雷同 `FJCVTZS` 下游级联塞满 `diffs/`）**：
* 新增 CLI 参数：`--tier2-batch-replay-cap`（默认 `2` 兼容 B1 单测；B2 正式命令显式传 **`1`**）和 `--tier2-global-replay-cap`（默认 **`20`**；`0` 表示不回放，`-1` 表示不限）。
* 在 `state.json` 持久化 `tier2_replayed_chains_total`（初值 `0`）；每次出现 Tier 2 独立链，**无论是否回放，均无条件计入 `tier2_chains` 并向 `tier2_ledger.jsonl` 追加一行轻量记录**（`batch_id, round_id, bucket_id, seq_id, case_id, tc_key, diff_fields, minority_machines, replayed`）。
* 仅当 `batch_tier2_replayed < tier2_batch_replay_cap` **且** `tier2_replayed_chains_total < tier2_global_replay_cap` 时，才抽提至 `diffs/<batch_id>/` 执行 `replay_diffs.py --mem sparse --reps 5` 并递增 `tier2_replayed_chains_total`；达到全局上限时往 `events.jsonl` 记录一次 `TIER2_REPLAY_CAP_REACHED`，后续 Tier 2 照常计数入账且仍受 `tier2_batch_limit=50` 异常监控保护。


2. **远端与本地低盘保护（守护 `pi-4b-4` 当前仅剩 5.4 GB 空间）**：
* 新增 CLI 参数：`--min-remote-free-gib 1.0`、`--min-local-free-gib 10.0`、`--disk-check-interval-rounds 5`。
* **检查时机**：(a) 开跑 Round 0 前；(b) 每次 `--resume` 启动时；(c) 每满 `disk_check_interval_rounds` 轮（第 5、10、15…轮开跑前）。
* **采集口径**：本地用 `shutil.disk_usage(out_dir).free`；远端按唯一 SSH 主机去重（A720 与 A520 同主机只查一次），执行 `df -PB1 <remote_base>` 解析第 4 列可用字节数，将结果写入 `events.jsonl`（事件 `DISK_CHECK`）。
* **触发动作**：若任意目标主机可用空间 `< min_remote_free_gib * 1024**3` 或本地可用空间 `< min_local_free_gib * 1024**3`：记录 `LOW_DISK_PAUSE`，等待当前在途 `in_flight_qemu` 队列全部推进至 `CLEANED`，将 `state.json` 的 `stop_reason` 置为 `"LOW_DISK_GUARD"` 并原子落盘，优雅退出返回 **退出码 `2`**（区别于一般异常码 `1` 与熔断退出码 `3`；若原熔断退出码有单测断言为非 0，保持非 0 即可）。清出空间后可直接 `--resume` 无缝继续。



### 1.4 每 5 轮滚动里程碑日志（便于 4 小时运行期随时巡检）

* 每完成 `5` 整轮（Round 4, 9, 14, ..., 59 及最终 Round 62），向 `progress_milestones.jsonl` 追加一行并打印单行摘要到 stdout：
`round_done, total_rounds, batches_cleaned, total_chains, total_cases, wall_elapsed_s, e2e_cases_per_s, eta_s, unique_pairs_total, window5_new_pairs, window5_pairs_per_chain, tier1_chains_total, tier2_chains_total, tier2_replayed_total, tier3_chains_total, max_in_flight_observed, min_remote_free_gib_host, min_remote_free_gib`

---

## 2. 任务 2：新增离线自证测试与全量回归（扩展 `tests/test_chain_3b.py`）

**必须全部通过后，方可启动任务 3 的 504 万条真实长跑。** 在 `tests/test_chain_3b.py` 中补充以下 4 组离线测试（均无 SSH 依赖）和一个全量回归，验证前面的新增能力：

1. **自动配额与子批切分测试**：
* 验证当前 6 桶算例 `(683, 338, 37, 17, 9, 4)` 在 `round_chains=10000` 下精确得出 `4376 / 3078 / 1019 / 690 / 502 / 335`（总和 10,000）及对应 4 模式之和 100% 精确；
* 验证极端微桶保底：如 `(900, 200, 1)` 与 25 个均等小桶（触发 `max_floor_sum = 0.40` 缩放），断言占比严格满足 `eff_min` 且总和精确等于 `round_chains`；
* 验证超限子批切分：构造单桶分配 `6,500` 链（`52,000` 用例 > `max_batch_cases=40,000`），断言自动切成 `_p00`（`3,250` 链）与 `_p01`（`3,250` 链）两个子批，`seq_id`、`anchor_uses`、`stlf_ordinal` 跨子批连续且不重置。


2. **位图等价性与幂等续跑测试**：
* 拿随机生成的 200 条链分别用 Python `set` 与 `coverage_pairs.bin` 位图计算唯一相邻模板对，断言结果 100% 相等且文件大小严格为 `ceil(M * M / 8)` 字节；
* 结合 `--stop-after <b0>:before_cleanup` 与 `--resume`，验证 `applied_batches` 阻止重复计数、`unique_pairs_total` 与连续运行完全一致；
* 验证进入 `CLEANED` 后 `start_anchor_uses` / `end_anchor_uses` 已被清理、`compacted == True`，而 `real_machines` / `attempts` / `cases_sha256` 保持完整。


3. **Tier 2 全局回放上限测试**：
* 构造 5 个连续模拟批次，每批注入 3 条 Tier 2 独立链，设 `--tier2-batch-replay-cap 1 --tier2-global-replay-cap 3`：断言 `tier2_chains_total == 15`、`tier2_ledger.jsonl` 恰好 15 行、实际执行回放且落盘 `diffs/` 的链数严格等于 **`3`**，且日志中出现 `TIER2_REPLAY_CAP_REACHED`。


4. **低盘保护与恢复测试**：
* 在 mock 后端中设 --target-rounds 3 --disk-check-interval-rounds 2：
    Round 0 启动前 mock 远端剩余 5.0 GiB：正常记录启动 DISK_CHECK 并跑完 Round 0；
    Round 1 不命中检查间隔（1 % 2 != 0）：不触发 DISK_CHECK，正常跑完 Round 1；
    Round 2 启动前（命中间隔 2 % 2 == 0）将 mock 某目标机剩余空间调为 0.8 GiB（< 1.0 GiB）：断言触发 DISK_CHECK 与 LOW_DISK_PAUSE，等待在途批全部 CLEANED、写入 stop_reason == "LOW_DISK_GUARD" 并以退出码 2 退出；
    随后将 mock 剩余空间调回 5.0 GiB 执行 --resume：断言 --resume 入口再次记录 DISK_CHECK，且无遗漏跑完 Round 2 收尾。

5. **全量回归必过**：
* `python3 tests/test_chain_3b.py`（原 58 项 + 新增项全部通过，0 失败）；
* 原有 8 套件全部复跑（`test_whitelist` 68 通过/1 跳过，其余全过）；
* `cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` 复核 116/116 OK。



---

## 3. 任务 3：5,040,000 条正式跨机多指令长跑（`m2_chain_3b2`）

### 3.1 正式启动命令参数（写死）

```bash
python3 el0_mvp/gen/run_chain_3b.py \
  --out-dir el0_mvp/cross_campaigns/m2_chain_3b2 \
  --quota-profile auto_sqrt_v1 \
  --round-chains 10000 \
  --max-batch-cases 40000 \
  --target-rounds 63 \
  --seed 20261230 \
  --fuse-batch-limit 20 \
  --fuse-total-limit 50 \
  --tier2-batch-replay-cap 1 \
  --tier2-global-replay-cap 20 \
  --min-remote-free-gib 1.0 \
  --min-local-free-gib 10.0 \
  --disk-check-interval-rounds 5

```

### 3.2 长跑期间的异常处理与熔断处置规范（严禁临场乱猜）

1. **单机偶发 SSH 断线/超时**：由编排器自动重试（最多 2 次）；若某台机器连续 3 次失败致某批暂停，先排查目标机状态并仅用 `--repair-batch <batch_id>` 补跑该机，随后 `--resume` 继续剩余轮次，严禁删掉已完成的轮次重来。
2. **若触发 `LOW_DISK_GUARD`（退出码 `2`）**：立即检查并汇报各机 `df -h` 与残留目录，待确认安全后恢复 `--resume`。
3. **若触发 Tier 3 硬熔断（`BATCH_LIMIT` 或 `TOTAL_LIMIT`）或 `tier2_batch_limit`（单批 > 50 条 Tier 2）**：
* **立即尊重熔断停机，严禁擅自调高阈值强行继续跑！**
* 保留触发熔断的批次完整现场与全部 `replay_report.md`，直接按第 4 节生成阶段报告并重点分析全部 Tier 3 确定性/偶发分歧，交由用户定性后再决定下一步。


4. **若出现少量 Tier 3（未达熔断上限，如 1–50 条）**：编排器会自动完成全部 Tier 3 的 `replay_diffs.py --mem sparse --reps 5` 留档并继续跑满 63 轮；收尾报告必须对**每一条唯一 Tier 3 链**（或按差异签名去重后的每一类）给出完整汇编、差异字段、多数/少数派分组与 5 遍回放确定性结论。

---

## 4. 交付物、证据归档与环境收尾

完成后将完整报告写入 **`el0_mvp/m2_chain_3b/report_3b2.md`**，并将小体积证据归档至 **`el0_mvp/m2_chain_3b/evidence_3b2/`**（仅复制：最终瘦身版 `state.json`、`batch_log.jsonl`、`coverage_uids.json`、`coverage_state.json`、`coverage_pairs.bin`、`progress_milestones.jsonl`、`tier2_ledger.jsonl`、`events.jsonl` 及全部 `diffs/` 目录；**严禁复制任何原始 `batches/` 大文件入库**），汇报以下 7 项：

1. **代码升级与回归**：改动文件列表；`tests/test_chain_3b.py`（含新增 4 组测试）与原有 8 套件全量回归结果；`.gitignore` 复核（确认 `m2_chain_3b2/` 未被跟踪、`git status` 无大文件）。
2. **自动配额实际结果**：打印运行时各桶实际 `len(exclusive_pool)`、计算出的占比、每轮链数/用例数、是否触发子批切分、以及 63 轮实跑总批数/总链数/总用例数（若因熔断提前停止，明确标明停止轮次与 `stop_reason`）。
3. **504 万条长跑总表与稳定性**：
* 总体完整执行率（目标 100%）、总墙钟耗时、端到端平均吞吐（`cases/s`）；
* 8 台真机 + 异步全量 QEMU 的累计执行用例数与平均 `cases/s`（对比 B1 48k 基准，观察大批量下吞吐提升与 `W=2` 背压实际触发次数）；
* 故障与恢复记录：全长跑期间的单机重试次数、`FAILED` / `--repair-batch` 次数、`pending_remote_cleanups` 补清次数、`state.json` 最终体积与 `coverage_pairs.bin` 体积。


4. **覆盖率增长曲线（每 5 轮里程碑表）**：
* 列出 Round 0→62 每 5 轮的累计独立链数、累计唯一模板数、累计唯一相邻模板对数、近 5 轮新增模板对数与“新对/链”边际变化趋势；
* 汇总 4 种模式、STLF 三类重叠（exact/sub/partial）与双基址/同基址总计数。


5. **全量分歧台账（核心成果）**：
* Tier 1（纯 `out_nzcv`）、Tier 2（下游 `NZCV` 级联，含累计链数、实际回放链数与确定性汇总）、**Tier 3（真正新未解释分歧）** 的精确独立链与用例总数；
* **若 Tier 3 > 0**：按差异签名/指令特征分组，逐类附上最小关键信息（`batch_id`、`seq_id`、`case_id`、`tc_key`、完整反汇编序列、环境/FPCR、差异字段、多数/少数派机器、5 遍回放 `DETERMINISTIC` vs `FLAKY` 结论与 `replay_report.md` 路径）；
* **若 Tier 3 == 0**：明确报告“63 整轮 5,040,000 条跨 8 真机 + QEMU 零新分歧，完整覆盖与执行率全部达标”（同样是完整有效的阶段结论）。


6. **磁盘与环境收尾**：
* `machines/cross_frozen.sha256` 复核 **116/116 OK**；冻结区零改动；
* 检查 8 台目标机 `~/el0_mvp/m2_chain_3b_work/` 与 `/tmp/el0*` 均无残留，汇报收尾时 8 台 `df -h /home`（特别核对 `pi-4b-4`）及本地 `m2_chain_3b2/batches/` 已清空；
* 关闭本次临时 `ssh-agent`（不碰系统自带 agent）。

