# M2-b2 长跑加固与 5,040,000 条真机/QEMU 跨机多指令长跑报告

- 任务书：`ARM功能性模糊测试，任务七（M2-b2）.md`
- 日期：2026-12-30
- 正式输出：`el0_mvp/cross_campaigns/m2_chain_3b2/`
- 证据目录：`el0_mvp/m2_chain_3b/evidence_3b2/`
- 配置：`quota_profile=auto_sqrt_v1`，`base_seed=20261230`，`round_chains=10000`，`target_rounds=63`，`max_batch_cases=40000`，
  `fuse_batch_limit=20`，`fuse_total_limit=50`，`tier2_batch_replay_cap=1`，`tier2_global_replay_cap=20`，
  `min_remote_free_gib=1.0`，`min_local_free_gib=10.0`，`disk_check_interval_rounds=5`。
- 正式运行命令严格按任务书 3.1 的写死参数；任务书 3.1 没有显式传 `--min-bucket-share` 和 `--milestone-every`，
  本次使用其默认值 `0.02` / `5`（代码支持显式传入；见第 7 节）。
- 运行起始：**2026-12-30 17:00:57 CST**；结束：**2026-12-30 21:48:07 CST**。
  全过程连续墙钟 **17,229.1 s（4 h 47 min 09 s）**，端到端 **292.53 cases/s**。
- 结果：**63 整轮、378 批、630,000 条链、5,040,000 条用例**全部完成；`finished=true`、`stop_reason=null`、`fuse_reason=null`。
  全量完整执行率 **100.00%**，8 台真机 + QEMU 合计产生 **37,469,880** 份结果记录。
- 分歧：Tier 1 **210 链 / 210 用例**，Tier 2 **41 链 / 41 用例**（实际回放 **20 链**，全部 DETERMINISTIC），
  Tier 3 **1 链 / 8 用例**（唯一链，QEMU 单侧少数派，8 个用例各 5 遍全部 DETERMINISTIC）。
  **Tier 3 不为 0**；该链不含 `FJCVTZS`，不是旧白名单/旧已知差异，详见第 5.4 节。
- 熔断：未触发 `BATCH_LIMIT` / `TOTAL_LIMIT` / `TIER2_LIMIT`；未触发 `LOW_DISK_GUARD`。
- 故障恢复：A520 在 Round 43 遇到 DNS 瞬断，2 次自动重试后 `REAL_FAILED`，按规范用 `--repair-batch` 补跑该机后 `--resume`；
  未删除任何已完成轮次。详见第 3.6 节。

## 1. 代码升级与回归

### 1.1 改动文件

本次任务在 Git 工作区新增/修改：

| 文件 | 说明 |
|---|---|
| `el0_mvp/gen/run_chain_3b.py` | 4 项加固主实现（+856 / -120 行） |
| `el0_mvp/tests/test_chain_3b.py` | 原 58 项保留，新增 5 组 40 项（+338 / -3 行） |
| `el0_mvp/m2_chain_3b/report_3b2.md` | 本报告 |
| `el0_mvp/m2_chain_3b/evidence_3b2/` | 8 个小体积证据文件 + 全部 `diffs/` |
| `el0_mvp/README.md` | 现状块、目录树、第 16 节（本任务收尾更新） |

没有改动冻结区、没有新增指令族、没有恢复旧白名单、没有启动 M2-c / P/Q / M3。

### 1.2 四项精准加固

1. **`auto_sqrt_v1` 动态配额与子批**
   - 新增 `--quota-profile auto_sqrt_v1`；`--profile` 仍兼容 M2-b1 的 `provisional_3b1` 与测试 profile。
   - `compute_auto_sqrt_quotas()` 从运行时 `len(exclusive_pool[bucket_id])` 取 `n_i`，不硬编码桶名；只纳入 `n_i >= 1` 的桶。
   - 严格实现 `eff_min = min(min_bucket_share, 0.40 / B)`、`raw_w = sqrt(max(1, n_i))`、Water-filling 保底冻结、
     `round_chains` 上的最大余数法（Hamilton）取整；余数破平顺序为余数降序 → `raw_w` 降序 → `bucket_id` 字典序升序。
   - 4 模式 `general_dep / stlf_chain / flag_chain / cross_domain_chain` 按 50 / 25 / 12.5 / 12.5 用最大余数法取整。
   - 单批超过 `max_batch_cases / 8` 链时按 `q,r` 切成 `p00, p01, ...`，每个子批独立做模式取整；`seq_id`、`anchor_uses`、
     `stlf_ordinal` 跨子批连续。state 新增 `computed_round_quotas`，`--resume` 时用当前运行时的 `n_i` 重新计算并与 state 校验。
   - 本次 63 轮的实际最大桶为 4,376 链（35,008 用例；4,376 ≤ 5,000），因此**未触发子批切分**，378 = 63 × 6 批。
2. **覆盖位图化与 state 瘦身**
   - 新增 `coverage_uids.json`：按字典序固化全部活跃多指令模板，当前 `M = 1088`。
   - 新增 `coverage_pairs.bin`：`M × M` 位图，位索引 `idx_a * M + idx_b`，大小 `ceil(1088²/8) = 147,968 B`，原子写入并记 SHA-256。
   - `coverage_state.json` 改为轻量版：`unique_templates_total`、`unique_pairs_total`、`template_hit_counts[M]`、
     `mode_counts`、`stlf_overlap`、`stlf_base_mode`、`applied_batches`、`pairs_bitmap_sha256` 等；不再保存 `templates` / `pairs` 大列表。
     `applied_batches` 保证同一批次重复应用幂等；旧 M2-b1 coverage 可迁移。
   - 批次进入 `CLEANED` 后删除 `start_anchor_uses` / `end_anchor_uses`，标记 `compacted=true`，并去掉不再需要的阶段耗时、
     QEMU 明细、生成中间字段等；保留 `phase / round_id / bucket_id / seq_id_start / seq_count / cases_sha256 / real_machines
     （含各机 attempts/status/result_sha256）/ qemu_attempts / diffed_at / cleaned_at / tier1-3` 及测试需要的 `tc_keys_verified`。
     `state.json` 用紧凑 JSON 原子写入。
   - 实测最终 `state.json` **916,011 B（< 1 MB）**；`coverage_state.json` **13,169 B（< 50 KB）**；`coverage_pairs.bin` **147,968 B**。
3. **Tier 2 分段回放上限、ledger 与低盘保护**
   - 新增 `--tier2-batch-replay-cap`（默认 2，正式 1）与 `--tier2-global-replay-cap`（默认 20；0 不回放，-1 不限）。
   - 所有 Tier 2 独立链都写入 `tier2_ledger.jsonl`（含 `batch_id / round_id / bucket_id / seq_id / case_id / tc_key /
     diff_fields / minority_machines / replayed`）；是否回放只影响 `replayed` 与 `diffs/`。
   - 全局回放数达到上限时，`events.jsonl` 只写一次 `TIER2_REPLAY_CAP_REACHED`，不熔断；state 持久化
     `tier2_replayed_chains_total`、`tier2_global_replay_cap_reached`。ledger 按 `(batch_id, seq_id)` 幂等。
   - 新增 `--min-remote-free-gib` / `--min-local-free-gib` / `--disk-check-interval-rounds`。启动/每次 `--resume` 入口、以及每满
     interval 轮检查 local + 唯一 SSH 主机远端磁盘（A720/A520 同主机只查一次）；每次写 `DISK_CHECK`。低盘写 `LOW_DISK_PAUSE`，
     等待当前 in-flight 全部推进到 `CLEANED`，`stop_reason=LOW_DISK_GUARD`，退出码 **2**。
   - 退出码：正常 0；一般错误/QEMU 失败 1；低盘保护 2；Tier 3 硬熔断 3。
4. **每 5 轮覆盖里程碑**
   - 新增 `--milestone-every`（默认 5）。每完成 5 整轮（Round 4, 9, ..., 59）及最终 Round 62 追加
     `progress_milestones.jsonl` 并打印单行 `MILESTONE`；字段为任务书 1.4 的 18 个字段。
   - 续跑按已写 `round_done` 去重；最终轮前等待在途批次全部 `CLEANED` 再写。

### 1.3 测试与全量回归

- `tests/test_chain_3b.py`：**98 / 98 通过，0 跳过、0 失败**。
  - 原 M2-b1 的 58 项全部保留并通过。
  - 新增 5 组 40 项：`scenario_auto_quota`（13）、`scenario_coverage_bitmap`（11）、`scenario_slim_state`（4）、
    `scenario_tier2_caps`（6）、`scenario_low_disk_guard`（6）。覆盖自动配额/保底/破平/模式配额/6500 链子批/跨子批连续性、
    200 链 set ↔ 位图等价/幂等/续跑不重复、378 批合成 state 体积、Tier 2 5 批 × 3 链 cap/ledger/事件、低盘退出 2 与 resume。
- 原有 8 套件全部复跑：

| 套件 | 结果 |
|---|---|
| `test_decode_gates.py` | 36 通过 |
| `test_env_profiles.py` | 34 通过 |
| `test_gen_chain.py` | 12 通过 |
| `test_insn_operands.py` | 41 通过 |
| `test_insn_utils.py` | 46 通过 |
| `test_replay_selfproof.py` | 13 通过 |
| `test_skeleton_pool.py` | 23 通过 |
| `test_whitelist.py` | 68 通过 / 1 跳过 |

  合计 **273 通过 / 1 跳过 / 0 失败**；加 `test_chain_3b.py` 为 **371 通过 / 1 跳过 / 0 失败**。
  说明：原 58 项测试的运行 helper 增加了 `--min-local-free-gib 0`，避免测试临时目录所在的 `/tmp` tmpfs（约 6 GiB）小于生产阈值
  10 GiB 而误触发本地低盘；生产默认值仍是 10.0，正式运行的控制机根分区约 607 GiB。测试断言没有放宽。
- 冻结区：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → **116 / 116 OK**，退出码 0。
- `.gitignore`：保留 `el0_mvp/cross_campaigns/m2_chain_3b*/`，本次正式原始输出 `m2_chain_3b2/` 不被跟踪；证据只归档小体积文件，
  未复制任何原始 `batches/`（运行时批次目录进入 `CLEANED` 后删除，最终为空）。
- `git status` 不含大文件；详见收尾后的 git 状态。

## 2. 自动配额实际结果

运行时桶顺序与 `computed_round_quotas`（64 位浮点 `share` 原值在 state 中）：

| 桶 | `len(exclusive_pool)` | 占比 | 每轮链数 | 每轮用例数 | 子批 | 模式配额 general / stlf / flag / cross |
|---|---:|---:|---:|---:|---|---|
| `b_c3deb2a3` | 683 | 43.76% | 4,376 | 35,008 | 1（不切） | 2,188 / 1,094 / 547 / 547 |
| `b_ea0a20ce` | 338 | 30.78% | 3,078 | 24,624 | 1（不切） | 1,539 / 769 / 385 / 385 |
| `b_e7526744` | 37 | 10.18% | 1,019 | 8,152 | 1（不切） | 510 / 255 / 127 / 127 |
| `b_01a18228` | 17 | 6.90% | 690 | 5,520 | 1（不切） | 345 / 173 / 86 / 86 |
| `b_d1f70ac4` | 9 | 5.02% | 502 | 4,016 | 1（不切） | 251 / 125 / 63 / 63 |
| `b_e7d9a61e` | 4 | 3.35% | 335 | 2,680 | 1（不切） | 167 / 84 / 42 / 42 |
| **合计** | 1,088 | 100.00% | **10,000** | **80,000** | 6 批/轮 | 5,000 / 2,500 / 1,250 / 1,250 |

- 6 桶的 `n_i` 与任务书算例完全一致，`chains` 精确命中 4376 / 3078 / 1019 / 690 / 502 / 335；`share` 与任务书示例的百分比一致。
- 最大桶 4,376 链 = 35,008 用例 ≤ 40,000，因此 63 轮全部是 6 个单批/轮，**没有子批**：
  **63 × 6 = 378 批、630,000 链、5,040,000 用例**。
- 状态 `finished=true`、`stop_reason=null`、`fuse_reason=null`；全部 378 批 `CLEANED`。
- 子批路径未在本次正式运行触发；由离线测试的 6,500 链合成算例（切 `_p00`/`_p01` 各 3,250）及 10 链小规模实生成验证通过。

## 3. 5,040,000 条长跑总表与稳定性

### 3.1 总量、执行率、墙钟

- 378 批、630,000 条链、5,040,000 条用例；378 批 `full_exec_rate` **全部为 1.000000**，加权完整执行率 **100.00%**。
- 每条用例按桶成员在 8 台真机和本地 QEMU 上执行，合计 **37,469,880** 份结果记录：
  - 8 台真机：**32,429,880** 份；
  - 本地 QEMU：**5,040,000** 份。
- 连续墙钟 **17,229.1 s（4 h 47 min 09 s）**；端到端平均吞吐 **292.53 cases/s**。
  - 正式第一次启动 17:00:57，因 A520 DNS 故障在 20:08:35 退出（运行 11,258 s）；
  - 修复后第二次 `--resume` 20:13:32 启动，21:48:07 结束（5,675 s）；
  - 中间故障排查/修复/重启空档约 297 s；活跃运行合计约 16,933 s（4 h 42 min 13 s），按活跃时间计约 297.6 cases/s。
- QEMU 全部成功（378 批、`qemu_attempts` 全为 1，无 `QEMU_FAILED`）；真机最终状态 1,827 条机器记录全部 `REMOTE_CLEANED`，
  `attempts` 最终全为 1（A520 故障批在补跑时重置并成功，事件历史见 3.6）；`pending_remote_cleanups` 最终为空。
- Tier 3 硬熔断未触发；低盘保护未触发；旧白名单未恢复（`empty_whitelist.jsonl` 为 0 字节）。

### 3.2 与 B1 48k 基准对照

| 指标 | B1 48,000 条 | B2 5,040,000 条 | 观察 |
|---|---:|---:|---|
| 批数 / 链 / 用例 | 12 / 6,000 / 48,000 | 378 / 630,000 / 5,040,000 | 105× 用例量 |
| 结果记录（真机+QEMU） | 358,560 | 37,469,880 | 104.5× |
| 完整执行率 | 100.00% | 100.00% | 持平 |
| 总墙钟 | 138 s | 17,229.1 s | 4 h 47 min |
| 端到端吞吐 | 347.83 cases/s | 292.53 cases/s | 本次稍低，见下 |
| 真机累计执行 | 310,560 份 / 101.601 s | 32,429,880 份 / 9,002.575 s | 平均 3,056.66 → **3,602.29 cases/s（+17.85%）** |
| QEMU 累计执行 | 48,000 份 / 11.029 s | 5,040,000 份 / 1,083.300 s | 平均 4,352.16 → **4,652.45 cases/s（+6.90%）** |
| 最大在途批次 | 1 | 1 | W=2 均未触发 |
| 真机重试 / FAILED / repair | 0 / 0 / 0 | 2 / 1 / 1 | A520 DNS 瞬断（3.6） |
| 最终 state 体积 | 269,577 B（非紧凑） | 916,011 B（紧凑，378 批） | < 1 MB |
| 唯一模板对 | 42,722 | 1,056,585 | 位图化累计 |

**吞吐判断**：单机执行层是提升的（真机整体 +17.85%，QEMU +6.90%，8 台真机中多数提升 7%–41%）；端到端却低于 B1，
主要因为 B2 的串行生成占比更高（生成合计 9,332.7 s，占连续墙钟 54.2%）、主机在 Round 10 出现一次 I/O/内存压力尖峰
（第 3.6 节与第 7 节），以及 A520 的 DNS 故障和约 5 min 修复空档。不能把这解释为“大批量本身跑得更快”；准确说法是：
**执行器在更大批量下的单位机秒吞吐更好，但生成/编排占据了更大的总墙钟，端到端没有超过 B1 的 48k 短跑基准。**

### 3.3 分阶段耗时合计

| 阶段 | 合计秒 | 说明 |
|---|---:|---|
| 生成 | 9,332.663 | 378 批 `generate_batch` 计时之和（串行主线程） |
| 推送 | 5,202.261 | 8 台真机逐批 push 耗时之和（并发） |
| 真机阶段墙钟 | 7,044.756 | 每批真机线程池墙钟之和 |
| 真机执行 | 9,002.575 | 各机执行器 `elapsed_ns` 之和（机秒） |
| 取回 | 2,069.004 | 逐机 fetch 耗时之和 |
| 异步 QEMU | 1,083.300 | 378 次全量 QEMU 子进程墙钟之和 |
| 对拍+分流+回放 | 1,518.471 | diff、分类、抽取和 Tier 2/Tier 3 回放 |
| 本地清理 | 71.942 | 删除 378 批本地批次目录 |

阶段和不能直接相加；推送/执行/取回并发，QEMU 与下一批真机并行。生成、真机阶段、异步 QEMU 之间有大量重叠，
但生成仍是串行主线程的主要长尾。

### 3.4 各机实测与 B1 对照

“结果用例数”按最终有效结果计；执行秒取真机执行器 `elapsed_ns` 和 QEMU 进程墙钟。A520 故障批在修复后只有一次有效结果计入，
失败的传输/重跑不重复计入最终结果记录。

| 机器 | B2 结果用例数 | B2 执行秒 | B2 cases/s | B1 cases/s | 变化 |
|---|---:|---:|---:|---:|---:|
| zgc-9079 | 3,925,656 | 964.140 | 4,071.67 | 3,950.0 | +3.1% |
| kunpeng920 | 4,009,824 | 896.268 | 4,473.91 | 3,655.6 | +22.4% |
| pi-4b-4 | 2,205,504 | 715.207 | 3,083.73 | 2,871.2 | +7.4% |
| firefly-9057 | 3,925,656 | 856.487 | 4,583.44 | 3,882.1 | +18.1% |
| firefly-9067 | 4,273,416 | 1,326.097 | 3,222.55 | 2,454.1 | +31.3% |
| firefly-9078 | 4,009,824 | 1,031.121 | 3,888.80 | 3,311.8 | +17.4% |
| cortex-a720-9247 | 5,040,000 | 809.872 | 6,223.21 | 4,414.6 | +41.0% |
| cortex-a520-9247 | 5,040,000 | 2,403.383 | 2,097.04 | 1,905.3 | +10.1% |
| qemu-aarch64 | 5,040,000 | 1,083.300 | 4,652.45 | 4,352.2 | +6.9% |
| **真机合计** | **32,429,880** | **9,002.575** | **3,602.29** | **3,056.66** | **+17.85%** |

A720/A520 保持同板并行、远端 `<machine_id>/<batch_id>` 隔离；本次没有同板错峰。A720 每批都参测（378/378 批），
A520 因 r0043 故障重跑一次；A520 在最终状态里只计一次有效结果。

### 3.5 W=2 背压实际观测

- 最终 `max_in_flight = 1`；378 次 `BATCH_QUEUED` 的 `inflight` 全为 1；`BACKPRESSURE_PAUSE` / `BACKPRESSURE_RESUME` 实际 **0 次**。
- 这是负载节拍而非 W=2 失效：每批 QEMU 全量耗时约 0.6–7.6 s，而下一批真机阶段常为几十秒；主线程还在为下一批生成时，
  上一批 QEMU/清理通常已经完成。W=2 路径仍由 `tests/test_chain_3b.py` 的 `W2` 场景（`--qemu-delay-sec 0.6`）强制验证，最大在途严格为 2。
- 因此本次“实际触发次数”应如实记为 **0**，不能把测试触发的 W2 算成正式运行触发。

### 3.6 故障、重试、repair 与主机负载异常

1. **A520 DNS 瞬断（唯一一次真机失败）**：
   - 20:08:28 `r0043_b_e7526744` 的 `cortex-a520-9247` 第 1 次尝试取回失败（gzip `unexpected end of file`）；
   - 20:08:31 第 2 次尝试推送失败（`ssh: Could not resolve hostname cpufuzz.ddns.net: Temporary failure in name resolution`）；
   - 20:08:35 第 3 次尝试同样 DNS 失败；`REAL_FAILED`，批次仍在 `REAL_RUNNING`，`stop_reason=REAL_FAILED`，进程退出码 1；
   - 20:12 前排查：DNS 已恢复，`cortex-a520-9247` 可登录，`/home` 20 GiB 可用，远端只残留该批该机的 `cases.bin` 和 `results/`，
     A720 已完成并 `REMOTE_CLEANED`；没有磁盘或执行器故障；
   - 20:13:15–20:13:26 使用 **`--repair-batch r0043_b_e7526744`** 只补 A520：A520 重置 attempt 后成功，推送/执行/取回/清理闭环，
     批次 `CLEANED`；A720 的 `attempts=1` 和结果未被重跑；随后 `--resume` 从 Round 43 继续到 Round 62。
   - 最终状态里失败批的 A520 显示 `attempts=1, REMOTE_CLEANED`（修复时按代码重置）；事件历史完整保留 2 次 `REAL_RETRY` 和 1 次 `REAL_FAILED`。
   - 任务书要求的“连续 3 次失败后先排查、`--repair-batch`、再 `--resume`”全部执行；没有删除已完成轮次。
2. **QEMU / 清理**：无 QEMU 重试、无 `QEMU_FAILED`、无 `REMOTE_CLEANUP_PENDING` 补清、无 `pending_remote_cleanups`。
3. **主机负载尖峰**：Round 10 的 `r0010_b_c3deb2a3` 生成耗时 **664 s**（其余轮同批量通常 56–64 s）；当时主机 load average 一度
   达 77、swap 使用约 3.8 GiB，之后恢复。该次多耗时约 10 min，是实际墙钟高于任务书 3.5–4.5 h 估算的原因之一；不是生成器或
   状态机报错。剔除这次主机尖峰（约 604 s）和 A520 故障空档（约 297 s），其余墙钟约 4 h 32 min，仍在估算区间内。
4. **续跑磁盘检查**：`--resume` 从 Round 43 入口开始时，除启动入口 `DISK_CHECK round=43 startup` 外，主循环重走了已完成轮次的
   interval 检查（Round 5–40 的只读 `DISK_CHECK`；随后照常 Round 45/50/55/60）。这些检查均 `ok=true`，没有触发低盘，也没有修改状态；
   这是当前实现的一个可优化点（续跑时可跳过已完成轮次的历史 interval 检查），不影响本次结果与安全。

### 3.7 状态与文件体积

| 文件 | 最终大小 | 说明 |
|---|---:|---|
| `state.json` | 916,011 B | 378 批全 `CLEANED`、锚点快照已清、紧凑 JSON；< 1 MB |
| `batch_log.jsonl` | 396,738 B | 378 行；含阶段耗时、模式、Tier、回放和覆盖增量 |
| `coverage_uids.json` | 47,735 B | 1,088 个模板 UID，字典序；只写一次 |
| `coverage_state.json` | 13,169 B | 轻量标量 + hit counts + applied_batches；< 50 KB |
| `coverage_pairs.bin` | 147,968 B | `ceil(1088²/8)`；最终 SHA-256 `aae722fe…bd1db38` |
| `progress_milestones.jsonl` | 5,988 B | 13 行（Round 4…59 + 62） |
| `tier2_ledger.jsonl` | 10,028 B | 41 行；20 条 `replayed=true` |
| `events.jsonl` | 276,625 B | 完整事件（含重试、修复前后、磁盘检查） |
| `diffs/` | 约 6.2 MB | 21 个回放目录（20 Tier 2 + 1 Tier 3） |
| `batches/` | 空 | 378 批原始目录全部在 `CLEANED` 后清理 |

## 4. 覆盖率增长曲线（每 5 轮里程碑）

模板在 **Round 0 结束时已经达到 1,088 / 1,088**；随后没有新增模板，所有增量来自唯一相邻模板对。
下表累计模板数取自 `batch_log.jsonl` 的 `cum_templates`（里程碑文件本身只落任务书要求的 18 个字段），其余字段直接取自
`progress_milestones.jsonl`。

| Round | 累计链 | 累计模板 | 累计唯一模板对 | 近 5 轮新增对 | 新对/链 | 近 5 轮新增模板 | E2E cases/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 50,000 | 1,088 | 273,813 | 273,813 | 5.4763 | 1,088 | 367.99 |
| 9 | 100,000 | 1,088 | 455,616 | 181,803 | 3.6361 | 0 | 340.12 |
| 14 | 150,000 | 1,088 | 589,500 | 133,884 | 2.6777 | 0 | 277.85 |
| 19 | 200,000 | 1,088 | 692,614 | 103,114 | 2.0623 | 0 | 285.03 |
| 24 | 250,000 | 1,088 | 773,750 | 81,136 | 1.6227 | 0 | 292.31 |
| 29 | 300,000 | 1,088 | 838,502 | 64,752 | 1.2950 | 0 | 299.68 |
| 34 | 350,000 | 1,088 | 891,031 | 52,529 | 1.0506 | 0 | 309.49 |
| 39 | 400,000 | 1,088 | 934,163 | 43,132 | 0.8626 | 0 | 314.22 |
| 44 | 450,000 | 1,088 | 969,806 | 35,643 | 0.7129 | 0 | 301.88 |
| 49 | 500,000 | 1,088 | 999,365 | 29,559 | 0.5912 | 0 | 298.21 |
| 54 | 550,000 | 1,088 | 1,024,443 | 25,078 | 0.5016 | 0 | 295.15 |
| 59 | 600,000 | 1,088 | 1,045,455 | 21,012 | 0.4202 | 0 | 293.69 |
| 62 | 630,000 | 1,088 | 1,056,585 | 19,063 | 0.3813 | 0 | 292.53 |

- 最终唯一模板 **1,088 / 1,088（100%）**；唯一相邻模板对 **1,056,585**；`coverage_pairs.bin` 最终 SHA-256
  `aae722fea6b658a7c68a15c80ac400c3cf1a63491ee2028a44d7b21fcbd1db38`。
- 边际新对/链从 Round 4 的 5.48 单调降到 Round 62 的 0.38；Round 0–4 的下降主要来自模板/常见相邻对快速饱和，后段是长尾稀疏对。
- 4 种模式累计（链数）：`general_dep 315,000`、`stlf_chain 157,500`、`flag_chain 78,750`、`cross_domain_chain 78,750`；
  比例精确为 50 / 25 / 12.5 / 12.5。
- STLF 累计：**exact 62,999**、**sub 47,253**、**partial 47,248**（合计 157,500）；**双基址 110,248**、**同基址 47,252**。
- 逐桶新增模板对：`b_ea0a20ce 415,051`、`b_c3deb2a3 327,448`、`b_e7526744 140,339`、`b_01a18228 82,806`、
  `b_d1f70ac4 56,226`、`b_e7d9a61e 34,715`。`b_ea` 在本轮最长尾阶段贡献了最多新对；`b_c3` 的绝对链数最大但相邻对空间更早饱和。
- 覆盖数据与 B1 对照：B1 唯一模板 1,088、唯一对 42,722、旧 `coverage_state` 约 3.6 MB；B2 唯一对 **1,056,585**，
  `coverage_state` **13,169 B** + 位图 **147,968 B**，模板集合相同。

## 5. 全量分歧台账

### 5.1 汇总

| 级别 | 独立链 | 用例 | 分布 | 处理 |
|---|---:|---:|---|---|
| Tier 1 | **210** | **210** | `b_d1f70ac4` 的 62/63 个批次（每批 1–11 条；r0031 为 0） | 仅 `out_nzcv`；不触发回放、不熔断 |
| Tier 2 | **41** | **41** | 全部 `b_d1f70ac4`，34 个批次（7 个批次各 2 条） | 全 41 条入 ledger；实际回放 **20 链**；20/20 DETERMINISTIC |
| Tier 3 | **1** | **8** | `r0020_b_ea0a20ce`（`b_ea0a20ce`，`seq_id=62749`） | 全 8 个用例各 5 遍回放；8/8 DETERMINISTIC；不熔断 |
| **合计** | **252** | **259** | — | 未使用旧白名单；无硬熔断 |

- 所有 Tier 1 / Tier 2 都在 `b_d1f70ac4`，都带 `contains_kp920_watch=true`，少数派均为鲲鹏 920 子集（`kunpeng920`、`firefly-9078`）。
  本次 `Tier 1 210`、`Tier 2 41`，远低于 `--fuse-batch-limit 20`/`--fuse-total-limit 50` 的 Tier 3 熔断口径；Tier 2 单批最多 2 条，
  远低于 `tier2_batch_limit=50`。
- 与 B1 对照：B1 为 Tier 1 3 / Tier 2 1 / Tier 3 0；B2 的 FJCVTZS 采样面扩大到 630,000 条链后，Tier 1/2 相应增加，
  同时出现了 **1 条新的 Tier 3（8 个环境用例）**。

### 5.2 Tier 1

- 210 条独立链、210 个用例；全部满足 `contains_kp920_watch=true`、少数派严格为鲲鹏 920 子集、字段严格只有 `{"out_nzcv"}`。
- 只计数，不触发 Tier 2 回放；无 `FUSE`。
- 逐批精确计数在 `batch_log.jsonl` 的 `tier1_chains`，总计 210；全量 `diffs/` 不归档 Tier 1（它们没有回放现场）。

### 5.3 Tier 2（41 链；20 链回放）

- `tier2_ledger.jsonl` **41 行**，覆盖全部 41 条 Tier 2 独立链；每行含 `batch_id / round_id / bucket_id / seq_id / case_id /
  tc_key / diff_fields / minority_machines / replayed`。
- 实际回放 **20 条独立链 / 20 个用例**（`replayed=true`），全部 **DETERMINISTIC**（每条在 8 台机器上各 5 遍）。
  `diffs/` 中 Tier 2 回放目录 20 个；证据中保留了 `classification.json`、`diff.json`、`replay.json`、`replay_report.md` 等。
- 限制与事件：
  - 每批最多 1 条（`--tier2-batch-replay-cap 1`），全局最多 20 条（`--tier2-global-replay-cap 20`）；
  - 在 `r0038_b_d1f70ac4`（19:46:19）达到全局 20，写 **一次** `TIER2_REPLAY_CAP_REACHED`（`cap=20, total=20`），未熔断；
  - 其余 21 条 Tier 2 只入 ledger、`replayed=false`；其中既有同批第 2 条被 batch cap 挡住，也有达到全局 20 后的新链。
  - 最终 `tier2_replayed_chains_total=20`、`tier2_global_replay_cap_reached=true`。

回放的 20 条 Tier 2 链（全部 DETERMINISTIC）：

| batch | seq | case | tc_key | 差异字段 |
|---|---:|---:|---|---|
| `r0000_b_d1f70ac4` | 394 | 3155 | `f80b4ad3a52be8f9` | out_fpsr, out_nzcv, x15, x2, x23, x4 |
| `r0002_b_d1f70ac4` | 1422 | 3347 | `d5e1d186c100efea` | out_nzcv, x26 |
| `r0005_b_d1f70ac4` | 2924 | 3315 | `1faebe4b35c522c3` | v3 |
| `r0006_b_d1f70ac4` | 3402 | 3123 | `e098ee3389560a4f` | out_nzcv, v5, x10 |
| `r0007_b_d1f70ac4` | 3920 | 3251 | `9b356b034748af74` | x14 |
| `r0011_b_d1f70ac4` | 5942 | 3363 | `f3bae0b0c30e2c5f` | x4, x9 |
| `r0014_b_d1f70ac4` | 7460 | 3459 | `a28d9190d597d424` | v1, x12 |
| `r0016_b_d1f70ac4` | 8456 | 3395 | `334ca7e21de2d7a6` | out_nzcv, x10 |
| `r0017_b_d1f70ac4` | 8928 | 3155 | `9b83551711077dc9` | out_nzcv, x27 |
| `r0018_b_d1f70ac4` | 9450 | 3315 | `a47db2940ef67569` | out_nzcv, x27, x6 |
| `r0019_b_d1f70ac4` | 9930 | 3139 | `bdcb47848323a741` | x12, x25 |
| `r0021_b_d1f70ac4` | 10952 | 3283 | `156102e17d8bbdf0` | out_fpsr, out_nzcv, v14 |
| `r0023_b_d1f70ac4` | 11926 | 3043 | `a218a97e2ff507b0` | out_nzcv, v24, x6 |
| `r0024_b_d1f70ac4` | 12450 | 3219 | `22bf2383c79f1427` | x18, x26 |
| `r0025_b_d1f70ac4` | 12962 | 3299 | `73fcfad3cb869aaf` | v12 |
| `r0026_b_d1f70ac4` | 13462 | 3283 | `b6e8a73dcfff0af7` | x20, x4 |
| `r0035_b_d1f70ac4` | 18006 | 3491 | `15dd427a39e8e17b` | x2 |
| `r0036_b_d1f70ac4` | 18460 | 3107 | `2d5a7a232a06e4e1` | x18, x26 |
| `r0037_b_d1f70ac4` | 19012 | 3507 | `6055ae21ef23b79f` | v14, v16 |
| `r0038_b_d1f70ac4` | 19470 | 3155 | `dd4bd1040dcfa0bb` | x3, x4 |

- 这 20 条回放的 `replay.json` 中 `verdicts` 均为 `{"DETERMINISTIC": 1}`；20 条合计 `DETERMINISTIC 20`，
  无 `FLAKY`、无原始结果与回放不一致。

### 5.4 Tier 3：1 条新未解释链（8 个环境用例，8/8 DETERMINISTIC）

**结论：Tier 3 不为 0。** 出现 **1 条唯一 Tier 3 独立链**，覆盖 **8 个用例**（8 个环境的同一 `seq_id`）。该链不带
`FJCVTZS`、`contains_kp920_watch=false`，与 B1 的鲲鹏 920 旧差异不是同一类；未写白名单，需用户定性。

- `batch_id`：`r0020_b_ea0a20ce`（Round 20）
- `bucket_id`：`b_ea0a20ce`
- `seq_id`：`62749`
- `mode`：`general_dep`；`insn_count=16`；`anchor_indices=[14,15]`
- 唯一性：`state.total_tier3_chains=1`，`tier3_chain_keys=[["b_ea0a20ce", 62749]]`；`tier3_chains=1`、`tier3_cases=8`
- 回放：8 个用例在 8 台机器（7 台真机 + QEMU）各 5 遍；`replay.json.verdicts = {"DETERMINISTIC": 8}`，无 `FLAKY`
- 回放报告：`m2_chain_3b2/diffs/r0020_b_ea0a20ce/replay_report.md`（证据：`m2_chain_3b/evidence_3b2/diffs/r0020_b_ea0a20ce/replay_report.md`）
- 回放原始 JSON/结果：`m2_chain_3b2/diffs/r0020_b_ea0a20ce/replay.json`、`results/`

**完整反汇编序列（16 步）**：

```
st1 { v9.1d, v10.1d, v11.1d }, [x1], #24
ldrsh x29, [x11, #-55]!
fcvtzs w21, s1
fcvtau w29, s19
fcmp h11, #0.0
fcvtzs x29, s9
prfm pldl1keep, [x26, #520]
fmov s9, #4.25000000
fcmge v29.4h, v9.4h, v13.4h
movi v29.16b, #255
ldurb w20, [x0, #255]
bit v29.16b, v9.16b, v1.16b
crc32w w22, w20, w17
fcvtas x20, s29
sha256h2 q3, q29, v1.4s
ldadda x20, x25, [x26]
```

**8 个用例 / 环境 / FPCR / tc_key**：

| case_id | env_profile | FPCR | tc_key | 5 遍回放 |
|---:|---|---|---|---|
| 9512 | int_edge | `0x02000000` | `787c94e694924294` | DETERMINISTIC |
| 9513 | fp_edge | `0x02000000` | `86b3a808c012ddd0` | DETERMINISTIC |
| 9514 | fpcr_rmode | `0x02800000` | `371ece79dc58c602` | DETERMINISTIC |
| 9515 | fpcr_fz | `0x02080000` | `08c013751dd477f4` | DETERMINISTIC |
| 9516 | boundary_nzcv | `0x02000000` | `4dcb6b4665254d00` | DETERMINISTIC |
| 9517 | random_5 | `0x02000000` | `aea389c0b3510605` | DETERMINISTIC |
| 9518 | random_6 | `0x02000000` | `2c9a0290fd00ce1d` | DETERMINISTIC |
| 9519 | random_7 | `0x02000000` | `a9ec972c4a7c5851` | DETERMINISTIC |

**多数派 / 少数派与差异字段**：

- 每个用例都是 **7 台真机组成多数派**（`zgc-9079`、`kunpeng920`、`firefly-9057`、`firefly-9067`、`firefly-9078`、
  `cortex-a720-9247`、`cortex-a520-9247`），**QEMU 单独为少数派**（`qemu-aarch64`）。
- 差异字段：每个用例均为 `mem`、`x20`、`v3`、`v29`（`diff.json` 中 `fields=["mem","x20","v3","v29"]`）。
- 以 case 9512 为例（回放报告第一遍）：

| 字段 | 7 台真机（zgc-9079 代表） | QEMU |
|---|---|---|
| x20（执行前 `0x000000007FFFFFFE`） | `0x7FFFFFFFFFFFFFFF` | `0x0000000000000000` |
| v3（执行前 `EBD99270C8DA65344EC62308C13444D5`） | `45A1ACB8CF82240EFBF73EED69336223` | `1FC272D3AD4C8DB20EABACC591EB02C2` |
| v29（执行前 `0B1F44098DF63DDA224DF81C44A4CE90`） | `25DF39E46830FA0953B7B1636C8BDE36` | `FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF` |
| out_mem_hash | `0x8D2A8752A120057C` | `0xA8814BEEBE489193` |
| mem_changed_bytes | `0x1A`（26） | `0x18`（24） |
| 沙箱 + 0x7df8 / 0x7dff | `2F` / `65` | `30` / `E5` |

**定位线索（供用户定性，当前不写结论/不写白名单）**：

- 8 个用例的 QEMU `v29` 全部是 `FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF`，而 7 台真机的 `v29` 各不相同；
- 对 case 9512，按 TestCase 的初始 `v1=0xDA20C61B97CF05F6AC484E9C937C21C9` 和 `bit v29.16b, v9.16b, v1.16b`
  的指令语义手算，`v29` 恰为真机值 `25DF39E46830FA0953B7B1636C8BDE36`；回放结束状态里 QEMU 与真机的 `v1` 值相同；
- `x20`（随后经 `fcvtas`/`ldadda`）、`v3`（经 `sha256h2` 使用 `q29`）和内存差异与 `v29` 的级联一致；
- 该链不含 FJCVTZS，7 台不同微架构真机一致，QEMU 9.2.1 单独偏离，因此优先怀疑 QEMU 侧 `BIT`/`v1` 路径或该环境的
  QEMU 语义差异，而不是某台真机或旧 FJCVTZS 问题。**这是线索，不是定性结论；尚未做最小化定向实验，用户定性前不写入白名单。**

### 5.5 熔断与白名单

- `--fuse-batch-limit 20` / `--fuse-total-limit 50`：最大单批 Tier 3 为 1，累计唯一 Tier 3 为 1，均未触发；
  `fuse_reason` 最终为 `null`，没有 `FUSE` 事件。
- Tier 2 单批最多 2（远低于 50），没有 `TIER2_LIMIT`。
- 全程未恢复旧白名单；`m2_chain_3b/empty_whitelist.jsonl` 保持 0 字节。Tier 3 证据原样保留，未删现场。

## 6. 磁盘与环境收尾

### 6.1 冻结区与本地输出

- `machines/cross_frozen.sha256` 在 `cross/` 下复核：**116 / 116 OK**，退出码 0；冻结区零改动。
- 本地 `cross_campaigns/m2_chain_3b2/batches/` 最终为空（378 批原始目录全部在 `CLEANED` 后删除）。
- `m2_chain_3b2/` 中只保留状态/日志/覆盖/里程碑/ledger/`diffs/` 文件；未把原始 `cases.bin`、结果 `.bin`、批次元数据入库。
- 小体积证据已归档到 `m2_chain_3b/evidence_3b2/`，共 **8.0 MB**：`state.json`、`batch_log.jsonl`、`coverage_uids.json`、
  `coverage_state.json`、`coverage_pairs.bin`、`progress_milestones.jsonl`、`tier2_ledger.jsonl`、`events.jsonl` 及全部 `diffs/`。
  未复制任何 `batches/` 大文件。
- 本地 `/tmp/el0_dryrun_3b1.py`（M2-b1 留下的旧脚本）已清理，`/tmp` 下无 `el0*` 残留；所有正式结果都在磁盘根分区下。
- 控制机根分区最终约 **607 GB 可用**；未使用 `/tmp` 存正式结果。

### 6.2 8 台目标机收尾与磁盘

最终检查（2026-12-30 21:50 左右）：

| 目标机 | `~/el0_mvp/m2_chain_3b_work/` | `/tmp/el0*` | `df -h /home` |
|---|---|---|---|
| zgc-9079 | 无 | 无 | 29G 总量 / 21G 可用 / 26% |
| kunpeng920 | 无 | 无 | 437G / 102G 可用 / 76% |
| pi-4b-4 | 无 | 无 | **29G / 5.3G 可用 / 81%** |
| firefly-9057 | 无 | 无 | 938G / 460G 可用 / 49% |
| firefly-9067 | 无 | 无 | 1.8T / 1.7T 可用 / 2% |
| firefly-9078 | 无 | 无 | 98G / 73G 可用 / 22% |
| cortex-a720-9247 | 无 | 无 | 54G / 20G 可用 / 63% |
| cortex-a520-9247 | 无 | 无 | 54G / 20G 可用 / 63% |

- A720/A520 同板各自的远端目录均已清理；最终无 `m2_chain_3b_work/`、无 `/tmp/el0*`。
- pi-4b-4 全程最低约 **5.253 GiB**（高于 1.0 GiB 阈值），没有触发低盘；其余主机均远高于阈值。
- 运行期间所有 `DISK_CHECK` 结果均为 `ok=true`；无 `LOW_DISK_PAUSE`。

### 6.3 临时 ssh-agent

- 本次使用独立临时 agent：`/home/asus/.cache/dsh_ssh_agent_m2b2.sock`，密钥只经 `ssh-add - < /home/asus/id_ed25519` 载入，
  未复制、未打印私钥；收尾已关闭该 agent，未触碰系统自带的 gcr / keyring agent。
- 运行期间使用 `systemd-inhibit --what=idle:sleep` 防止主机休眠；运行已结束并退出。

## 7. 结论、偏差与后续

### 7.1 结论

- M2-b2 的 4 项加固全部落地并通过离线自证；正式 63 整轮 **5,040,000 条用例、630,000 条链、378 批**全部完成，
  `finished=true`、无熔断、无低盘、无旧白名单，完整执行率 **100.00%**。
- 单机执行吞吐相对 B1 提升（真机 +17.85%，QEMU +6.90%）；端到端为 292.53 cases/s，低于 B1 的 348 cases/s，
  原因是串行生成占比、主机负载尖峰和 A520 故障修复空档；报告未把它包装成“端到端提升”。
- 分歧结构：Tier 1 210 / Tier 2 41 / Tier 3 1（8 用例）。**Tier 3 不是零**，新增 1 条确定性 QEMU 单侧少数派链；
  这条链不含 FJCVTZS，未写白名单，已按任务书要求完整留档，交用户定性。
- 所有 20 条实际回放的 Tier 2 链和 Tier 3 的 8 个用例均 `DETERMINISTIC`，没有 FLAKY。

### 7.2 与任务书/预期的偏差和说明

1. **正式命令参数**：严格按任务书 3.1 的写死命令运行；它没有显式给出 `--min-bucket-share` 与 `--milestone-every`，
   本次使用默认 0.02 / 5（与任务书 1.1/1.4 的期望值一致）；代码支持显式传参。
2. **墙钟大于 3.5–4.5 h 估算**：实际连续 4 h 47 min。已定位两类额外开销：Round 10 主机 I/O/内存压力尖峰约 10 min；
   A520 DNS 瞬断及修复/重启空档约 5 min。剔除两者约 4 h 32 min。主机尖峰不是代码/目标机报错，但它是本次实测的一部分。
3. **A520 故障与恢复**：单机 3 次失败、`REAL_FAILED` 后，按要求先排查再用 `--repair-batch` 只补 A520，再 `--resume`；
   未删除已完成轮次。最终 state 的 attempts 被修复逻辑重置为 1，历史在 `events.jsonl`（2 次 `REAL_RETRY`、1 次 `REAL_FAILED`）。
4. **resume 的尾随磁盘检查**：`--resume` 会按既有轮次重新走 interval 检查，导致额外记录 Round 5–40 的只读 `DISK_CHECK`；
   均正常，不影响结果。建议后续版本在 resume 时跳过已完成轮次的历史 interval 检查。
5. **Tier 2 全局 cap**：实际达到 20，写了一次 `TIER2_REPLAY_CAP_REACHED`；其余 21 条 Tier 2 只入 ledger，不回放；
   这是 `--tier2-global-replay-cap 20` 的预期行为，不应解释为 Tier 2 链缺失。
6. **测试环境**：`test_chain_3b.py` 的 helper 显式加 `--min-local-free-gib 0` 以避免 `/tmp` 6 GiB tmpfs 触发低盘；
   生产默认 10.0 未变，正式运行实际根分区约 607 GiB。原始 58 项断言未改动，新增 40 项。
7. **B1 兼容**：`provisional_3b1`、`mock_*`、旧 CLI 与旧 8 套件全部通过；旧的单文件元数据、旧 B1 coverage 迁移路径保留。
8. **交付物编号**：任务书第 4 节正文列出 1–6 项；本报告按“1 代码/回归、2 自动配额、3 长跑、4 覆盖、5 分歧、6 环境、7 结论与偏差”组织，
   覆盖正文全部要求。

### 7.3 后续建议

1. **先定性新的 Tier 3**：由用户确认 QEMU `bit v29.16b, v9.16b, v1.16b`/`v1` 路径是否存在语义差异，或做最小化定向实验
   （单独 `BIT`/`v1` 链、QEMU 版本对照）。在定性前保持未解释状态，不写白名单，不把它和鲲鹏 FJCVTZS 混为一类。
2. **FJCVTZS 口径不变**：Tier 1/2 仍按“现行 Arm ARM 与 2017-12 版差异”记录，不称已确认厂商 bug，不恢复旧白名单。
3. 若继续做 M2-c / P/Q / M3，需另发任务书；本轮没有启动这些阶段。
4. 若要压缩 500 万级墙钟，优先优化串行生成（当前占总墙钟 54.2%），并在续跑时跳过已完成轮次的历史磁盘检查。

---

证据与复现：

- 完整精简数据：`m2_chain_3b/evidence_3b2/`（8.0 MB）
- 正式输出（已被 `.gitignore` 忽略）：`cross_campaigns/m2_chain_3b2/`
- 测试：`python3 -I -B tests/test_chain_3b.py` → 98 / 98；
  旧 8 套件 → 273 通过 / 1 跳过。
- 冻结：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → 116 / 116 OK。
