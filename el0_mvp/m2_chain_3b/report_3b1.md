# M2-b1 长跑编排器与 48,000 条真机试跑报告

- 试跑配置：`quota_profile=provisional_3b1`，`base_seed=20261229`，2 轮 × 6 桶，共 12 批、6,000 条链、48,000 条用例。
- 最终状态：12 批全部 `CLEANED`，`finished=true`，`pending_remote_cleanups=[]`，无 `QEMU_FAILED`、无机器 `FAILED`、无硬熔断。
- 完整执行率：12 批均为 **100.00%**（共 358,560 份“用例 × 参测机器”结果记录）。
- 分歧分流：Tier 1 = **3 条独立链 / 3 条用例**；Tier 2 = **1 条独立链 / 1 条用例**；Tier 3 = **0**。唯一一条 Tier 2 抽样回放 5 遍，结论为 **DETERMINISTIC**。
- 关键机制自证：R1–R5、W=2 背压、单机重试、按机补跑、同板路径隔离、清理补救、QEMU 重试、三级分流与 `BATCH_LIMIT` / `TOTAL_LIMIT` 全部通过。

> 生产输出目录是 `el0_mvp/cross_campaigns/m2_chain_3b1/`，已由 `.gitignore` 的 `el0_mvp/cross_campaigns/m2_chain_3b*/` 忽略。报告用的 4.2 MB 小体积证据（最终 state、batch_log、coverage_state、事件/运行日志、Tier 2 回放子集）另存于 `el0_mvp/m2_chain_3b/evidence/`；原始 `cases.bin`、各机结果 `.bin` 和批次元数据均已清理。

---

## 1. 代码与测试回归

### 1.1 新增与修改文件

| 文件 | 作用 |
|---|---|
| `el0_mvp/gen/gen_chain.py` | 新增 `generate_batch()` 分批接口；累计 `stlf_ordinal`；`has_nzcv_reader_after_kp920`、`tc_key()`、`ea_anchor`；保留整桶 CLI 与旧单文件元数据路径 |
| `el0_mvp/gen/meta_tables.py` | 新增：双表自动关联读取；旧单文件元数据原样返回 |
| `el0_mvp/gen/diff_results.py` | 链级字段增加 `has_nzcv_reader_after_kp920`，元数据改由 `meta_tables` 读取；兼容旧单文件 |
| `el0_mvp/gen/replay_diffs.py` | 双表回放；按 `words` 现场反汇编；写 `mini_seqs_meta.jsonl` |
| `el0_mvp/gen/inspect_results.py` | 薄元数据没有 `asm` 时不再 `KeyError` |
| `el0_mvp/gen/run_chain_3b.py` | 新增长跑编排器：7 阶段状态机、增量生成、两段清理、异步 QEMU、三级分流、测试钩子 |
| `el0_mvp/tests/test_chain_3b.py` | 新增 58 项离线/故障注入测试；无 SSH 依赖 |
| `.gitignore` | 忽略 `el0_mvp/cross_campaigns/m2_chain_3b*/` |
| `el0_mvp/m2_chain_3b/report_3b1.md` | 本报告 |
| `el0_mvp/m2_chain_3b/qemu_tcg_benchmark_3b1.json` | 40,000 条 QEMU TCG 基准原始 JSON |
| `el0_mvp/m2_chain_3b/round1_dryrun_verify.json` | 无中断两轮 dry-run 哈希核对结果 |
| `el0_mvp/m2_chain_3b/evidence/` | 最终 state、batch_log、coverage_state、事件/运行日志与 Tier 2 回放证据 |

`.gitignore` 已生效：`git check-ignore -v el0_mvp/cross_campaigns/m2_chain_3b1/state.json` 命中第 8 行规则。当前工作区还包含用户先前已有的任务书删除/改名（旧任务七 → M2-a、M2-b1 两份任务书），本次没有改写任务文件。完成后按本次任务提交 Git（原始试跑目录仍被 `.gitignore` 忽略，不进入提交）；`git status` 中没有试跑原始 `.bin` / 大 `.jsonl`。试跑创建的小体积最终 state 和回放证据在 `m2_chain_3b/evidence/`，属于任务书允许留档的摘要与证据。

### 1.2 回归结果

| 套件 | 结果 |
|---|---|
| `tests/test_whitelist.py` | 69 项：68 通过，1 跳过，0 失败 |
| `tests/test_insn_utils.py` | 46 项：46 通过 |
| `tests/test_gen_chain.py` | 12 项：12 通过（含 2,000 链 / 16,000 条足量生成和本机 QEMU 16,000 条真跑） |
| `tests/test_replay_selfproof.py` | 13 项：13 通过 |
| `tests/test_chain_3b.py` | 58 项：58 通过，0 跳过 |
| 原有 8 套件合计 | 274 项：273 通过，1 跳过，0 失败 |

原有 8 套件明细：`test_decode_gates` 36、`test_env_profiles` 34、`test_gen_chain` 12、`test_insn_operands` 41、`test_insn_utils` 46、`test_replay_selfproof` 13、`test_skeleton_pool` 23、`test_whitelist` 69（其中 1 条依赖可选 A76 结果，跳过）。

### 1.3 断点续跑与生成一致性（R1–R5）

| 场景 | 实测结果 |
|---|---|
| **R1** `partial_real:2` | 中断时前 2 台为 `REMOTE_CLEANED`，其余 `PENDING`，批次 `REAL_RUNNING`、未完成；`--resume` 后前 2 台 `attempts` 仍为 1，其余补齐，最终 `CLEANED` |
| **R2** `before_diff` | 中断时 `QEMU_DONE`，真机与 QEMU 均已跑完、无对拍日志；`--resume` 后真机和 QEMU 均未重跑，`batch_log` 恰好 1 行，最终 `CLEANED` |
| **R3** `before_cleanup` | 中断时 `DIFFED`、日志已写、批次目录仍在；`--resume` 后 `qemu_attempts` 与 `diffed_at` 不变，`batch_log` 仍只有 1 行，仅补完本地清理 |
| **R4** 轮次边界 | Round 0 跑完停，再 `--resume` 跑 Round 1，与无中断连续两轮对照：Round 1 全部 6 个桶 `cases.bin` SHA-256 一致，最终 `anchor_uses` 与 `stlf_ordinal` 一致 |
| **R5** 切片一致性 | 同一桶同一 `seq_id` 区间，连续流切片与独立生成批次逐字节一致（`cases.bin`、`seqs_meta.jsonl`、`cases_meta.jsonl`）；`stlf_ordinal` 不因批次边界重置；模式配额严格等于 4.1 表；薄 `cases_meta` 最大 176 字节 |
| **W=2** | 4 个连续小批次、`--qemu-delay-sec 0.6`、mock 真机 0.05 s：日志出现 `BACKPRESSURE_PAUSE` 和 `BACKPRESSURE_RESUME`，全程 `max_in_flight = 2`，4 批全部 `CLEANED`，`tc_key` 校验全通过 |
| 单机重试 | 第 1 次失败、第 2 次成功，最终 `attempts == 2` |
| 按机补跑 | 单台连续 3 次失败后仅该机 `FAILED`，其余 `REMOTE_CLEANED`；`--repair-batch` 仅重跑该机并闭环 |
| 同板隔离 & 清理补救 | A720/A520 远端路径位于不同 `<machine_id>/<batch_id>`；清理 A720 不影响 A520；模拟清理失败写入 `pending_remote_cleanups`，下一轮自动补清且状态恢复 `REMOTE_CLEANED` |
| QEMU 重试 | 首次失败、第二次成功时 `qemu_attempts == 2`；连续 3 次失败进入 `QEMU_FAILED`、无对拍/无日志，`--resume` 成功重试 |
| 三级分流 | 25 Tier1 + 5 Tier2 + 20 Tier3 的独立链/用例计数全部正确；同一链 8 环境只计 1 条链；Tier2 每批最多抽 2 条链 |
| 熔断 | 单批 21 条 Tier3 触发 `BATCH_LIMIT`，状态保留本批目录、证据和 1 行日志、退出码非 0；3 批各 10 条 Tier3、`--fuse-total-limit 25` 在第 3 批触发 `TOTAL_LIMIT` |

### 1.4 任务书参数之外的实现补充

- 增加 `--stop-after-round`，用于本试跑“Round 0 跑完、检查后再 `--resume`”的实弹停机；
- 测试专用 profile：`mock_small`、`mock_fuse`、`mock_total`，仅用于 `tests/test_chain_3b.py`；
- 增加 `--qemu-bench`，独立执行 40,000 条 QEMU TCG 基准；
- 增加 `--mock-real-delay`、`--replay-reps` 等测试/试验参数。正式 48,000 条试跑只使用默认生产参数和显式 `--seed 20261229`。

---

## 2. 拆表体积与磁盘占用实测

### 2.1 元数据字段与口径

- `seqs_meta.jsonl`：每条链一行，字段为任务书规定的 15 个链级字段；不写 `asm`，也不调用 `llvm-mc` 做热路径反汇编。
- `cases_meta.jsonl`：每条用例一行，字段为 `case_id, seq_id, env_idx, env_profile, fpcr, seed, ea_anchor, tc_key`。本次实测最大单行 **176 字节**（要求 < 180），没有 `asm` / `steps`。
- `tc_key`：`(bucket_id, words, init_x, init_v, sp, nzcv, fpcr, mem_seed)` 的 canonical JSON 做 SHA-256，取前 16 个 hex 字符；不含 `case_id` / `seq_id`。M2-b1 中由 `cases.bin` 重算 `tc_key` 100% 通过，并在生成完成时写入 `tc_keys_sha256`。
- `ea_anchor`：该用例**第一条非 literal 访存**的实际有效地址，十六进制；literal 访存记其代码页落点；整条链没有访存时为 `null`。此口径用于本报告的 3B1 试跑。
- 旧单文件 `cases_meta.jsonl`（单指令、M2-a）保持原样读取，`diff_results.py`、`replay_diffs.py` 和四套旧回归测试均通过。

### 2.2 与 3A 的体积对比

3A 的 16,000 条用例有 `cases_meta.jsonl` 113,094,074 字节（107.855 MiB）、`cases.bin` 14,208,000 字节（13.55 MiB）。3B1 拆表后：

| 项目 | 3B1 48,000 条总量 | 折算到 16,000 条 | 说明 |
|---|---:|---:|---|
| `seqs_meta.jsonl` | 6,169,266 B（5.88 MiB） | 2.06 MiB | 每条链一行，不带反汇编 |
| 薄 `cases_meta.jsonl` | 8,396,874 B（8.01 MiB） | 2.67 MiB | 每条用例一行，最大 176 B |
| 两表合计 | **14,566,140 B（13.89 MiB）** | **4.63 MiB** | 相对 3A 16k 的 107.855 MiB，拆表元数据约为 **23.3 倍**压缩 |
| `cases.bin` | 42,624,000 B（40.65 MiB） | 13.55 MiB | 用例本体，与 3A 同规模一致 |

按用例数归一到 16,000 条，3B1 两表元数据为 4,855,380 字节，3A 为 113,094,074 字节；按 48,000 条等比例外推，3A 单文件约为 323.6 MiB，而 3B1 为 13.89 MiB。这个压缩不算 `cases.bin` 本体。

### 2.3 本批峰值占用

| 项目 | 实测值 | 口径 |
|---|---:|---|
| 单批峰值本地原始占用 | **93,751,534 B（89.41 MiB）** | 最大批 `r0001_b_c3deb2a3`：10,800 条用例的 `cases.bin` + 两表 + 8 台真机结果 + QEMU 结果，尚未含放大的 diff/证据 |
| 单批峰值单机远端占用 | **18,576,128 B（17.72 MiB）** | 最大批 10,800 条用例的 `cases.bin` + 该机结果文件（结果记录 832 B/条） |
| 8 台真机同批合计远端峰值 | 141.72 MiB | 8 台 × 17.72 MiB；同板 A720/A520 各自独立路径 |
| `pi-4b-4` 同批峰值 | 17.72 MiB | 该桶中最大批；实测 `pi-4b-4` 试跑后 `/home` 可用 5.4 GB |

本试跑把 12 批全部跑完后，8 台真机上的 `m2_chain_3b_work/` 均不存在，本地 `cross_campaigns/m2_chain_3b1/batches/` 为空。最终保留的是状态、日志、覆盖摘要和回放证据；`cases.bin` 与各机结果 `.bin` 均未残留。

---

## 3. 48,000 条真实试跑总表

### 3.1 总量与执行率

- 12 批、6,000 条链、48,000 条用例；各桶均为 2 轮，配额与任务书 4.1 表一致。
- 48,000 条用例按桶成员在 8 台真机和本地 QEMU 上共产生 358,560 份结果记录；每批 `full_exec_rate` 均为 **1.000000**，合计完整执行率 **100.00%**。
- 12 批的真机 `attempts` 全为 1，QEMU `qemu_attempts` 全为 1；无重试、无 `FAILED`、无 `QEMU_FAILED`、无 `pending_remote_cleanups`。
- 全部 12 批都走两段式清理和异步全量 QEMU；最终 `finished=true`。

### 3.2 12 批明细

“对拍+分流”含 diff 判定和必要回放；Tier 2 回放发生在 `r0001_b_d1f70ac4`。

| 轮/桶 | 链/用例 | 生成 s | 真机墙钟 s | QEMU s | 对拍+分流 s | 清理 s | Tier1/2/3 | 新模板对 |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| r0000_b_c3deb2a3 | 1350 / 10800 | 16.52 | 8.08 | 2.39 | 4.02 | 0.617 | 0/0/0 | 10091 |
| r0000_b_ea0a20ce | 900 / 7200 | 10.95 | 5.98 | 1.63 | 2.12 | 0.011 | 0/0/0 | 6669 |
| r0000_b_e7526744 | 300 / 2400 | 4.57 | 2.51 | 0.59 | 1.18 | 0.002 | 0/0/0 | 2119 |
| r0000_b_01a18228 | 210 / 1680 | 2.52 | 3.39 | 0.42 | 0.48 | 0.002 | 0/0/0 | 1514 |
| r0000_b_d1f70ac4 | 120 / 960 | 1.52 | 2.41 | 0.27 | 0.69 | 0.001 | 1/0/0 | 874 |
| r0000_b_e7d9a61e | 120 / 960 | 1.50 | 3.21 | 0.21 | 0.34 | 0.001 | 0/0/0 | 825 |
| r0001_b_c3deb2a3 | 1350 / 10800 | 17.07 | 8.26 | 2.37 | 7.03 | 0.026 | 0/0/0 | 9301 |
| r0001_b_ea0a20ce | 900 / 7200 | 10.93 | 6.07 | 1.60 | 2.15 | 0.010 | 0/0/0 | 6204 |
| r0001_b_e7526744 | 300 / 2400 | 4.68 | 2.46 | 0.57 | 1.06 | 0.002 | 0/0/0 | 2039 |
| r0001_b_01a18228 | 210 / 1680 | 2.57 | 3.90 | 0.41 | 0.44 | 0.003 | 0/0/0 | 1444 |
| r0001_b_d1f70ac4 | 120 / 960 | 1.92 | 1.89 | 0.35 | 1.78 | 0.001 | 2/1/0 | 819 |
| r0001_b_e7d9a61e | 120 / 960 | 2.93 | 3.88 | 0.22 | 0.36 | 0.001 | 0/0/0 | 823 |

### 3.3 分阶段耗时分解

| 阶段 | 合计 | 说明 |
|---|---:|---|
| 生成 | 77.678 s | 12 批 `generate_batch` 的计时之和 |
| 推送 | 66.463 s | 8 台真机逐机推送耗时之和（并发，非墙钟） |
| 真机阶段墙钟 | 52.026 s | 每批真机线程池从 push 到 fetch/cleanup 的墙钟之和 |
| 真机执行 | 101.601 s | 8 台真机 `elapsed_ns` 执行时间之和（机秒） |
| 取回 | 33.239 s | 8 台逐机 fetch 耗时之和 |
| 异步 QEMU | 11.029 s | 12 次全量 QEMU 子进程的墙钟/执行耗时之和 |
| 对拍+分流 | 21.661 s | 9 方 diff、分类、证据抽取及 1 条 Tier 2 回放 |
| 本地清理 | 0.677 s | 删除 12 批本地原始目录的耗时 |
| **端到端** | **138 s** | 三次实弹调用墙钟之和：Round 0 66 s + Round 1 启动（含 partial）67 s + 收尾 5 s |

阶段值不能直接相加：推送/执行/取回在 8 台真机上并发，QEMU 与下一批真机也并行；上表用于展示各阶段量与重叠关系。端到端吞吐约为 **347.83 条用例/秒**（48,000 / 138 s）。

### 3.4 两次实弹 `--resume` 与哈希核对

1. **Round 0 边界停机**：使用 `--stop-after-round 0`。完成后 state 中前 6 批全部 `CLEANED`，8 台真机远端 `m2_chain_3b_work/` 全部已清空，本地 `batches/` 下 6 批目录均不存在；状态为 `finished=false`、`stop_reason=STOP_AFTER_ROUND`，等待续跑。
2. **第一次实弹 resume（Round 1 启动）**：命令 `--resume --stop-after r0001_b_e7d9a61e:partial_real:2`。Round 1 的 5 个桶先完成，最后 `r0001_b_e7d9a61e` 中 `zgc-9079`、`firefly-9057` 两台 `REMOTE_CLEANED`、`attempts=1`；其余 `firefly-9067`、`cortex-a720-9247`、`cortex-a520-9247` 为 `PENDING`、`attempts=0`；该批 `qemu_attempts=0`，未完成。state 中一共出现 12 个批次，`stop_reason=STOP_AFTER_PARTIAL_REAL`。
3. **第二次实弹 resume（收尾）**：去掉 `--stop-after`，`--resume` 跑完剩余 3 台机器、该批 QEMU、对拍与清理，最终 12 批全部 `CLEANED`、`finished=true`。
4. **离线连续流核对**：从空状态用同一 seed、同一 profile、同一显式配额连续生成两轮 12 批，与实弹 state 对比：12 批 `cases.bin` SHA-256 全部相同，6 个桶的最终 `anchor_uses` 和 `stlf_ordinal` 也全部相同；Round 1 的 6 个 hash 全匹配。原始结果见 `m2_chain_3b/round1_dryrun_verify.json`。

Round 1 六个批次 SHA-256（实弹与离线连续生成一致）：

| 批次 | cases.bin SHA-256 |
|---|---|
| `r0001_b_c3deb2a3` | `48ab4eba42dbd312d1d74d508a482f1f6da5fa6e11dc999b24d6773a3cc99ca6` |
| `r0001_b_ea0a20ce` | `3b45ba0abf77cafbf7a540a41626bc4e4106f00f081598b6fa7bd3bfa2d7833c` |
| `r0001_b_e7526744` | `42a9e6686e856bcc461ff9e9b777c395860fb2ab9004c022af5eb7f308fc3435` |
| `r0001_b_01a18228` | `628d59e48dd0b95355dd81d3ec72e4aaf4af3abdb462b69a2bd7a11f890ad562` |
| `r0001_b_d1f70ac4` | `b649f5d08c9a9c952137e7fa1ff74a649562372b3ab4c9d61221d0b97da24ebf` |
| `r0001_b_e7d9a61e` | `5ea35dba3a92f3de519e331a867669ca40fc5d1153e0152edea7a6c31e7fdbde` |

### 3.5 W=2 队列实际观测

- 正式 48,000 条运行中 `max_in_flight = 1`，12 次 `BATCH_QUEUED` 的积压数都是 1；`BACKPRESSURE_PAUSE` / `BACKPRESSURE_RESUME` 实际出现 0 次。
- 原因不是没有 W=2 路径，而是本机 QEMU 全量执行（总耗时 11.03 s）明显快于真机阶段（52.03 s），异步 worker 通常在主线程处理下一批真机时就已经完成上批清理，没有形成 2 个在途批次。
- W=2 路径用 `tests/test_chain_3b.py` 的 4 个小批次和 `--qemu-delay-sec 0.6` 强制验证过：出现 pause/resume，全程最大积压严格为 2。实际试跑没有触碰背压是因为负载节拍未到上限，不是上限失效。

---

## 4. 同板并发与各机吞吐

### 4.1 各机实测

“结果用例数”按实际参测批次统计；除法中的执行秒取执行器日志的 `elapsed_ns`（真机）和 QEMU 进程墙钟。QEMU 的 48,000 条全量执行没有 `--mem sparse` 主运行开销。

| 机器 | 结果用例数 | 执行秒 | cases/s | 备注 |
|---|---:|---:|---:|---|
| cortex-a520-9247 | 48000 | 25.193 | 1905.3 | 每批都参测；同板 |
| cortex-a720-9247 | 48000 | 10.873 | 4414.6 | 每批都参测；同板 |
| firefly-9057 | 37920 | 9.768 | 3882.1 | 桶成员缺席的批次不执行 |
| firefly-9067 | 41280 | 16.821 | 2454.1 | 桶成员缺席的批次不执行 |
| firefly-9078 | 37920 | 11.450 | 3311.8 | 桶成员缺席的批次不执行 |
| kunpeng920 | 37920 | 10.373 | 3655.6 | 桶成员缺席的批次不执行 |
| pi-4b-4 | 21600 | 7.523 | 2871.2 | 桶成员缺席的批次不执行 |
| qemu-aarch64 | 48000 | 11.029 | 4352.2 | 本机 TCG，`-cpu max`，`--mem none` |
| zgc-9079 | 37920 | 9.600 | 3950.0 | 桶成员缺席的批次不执行 |

### 4.2 A720 / A520 同板对比

任务书给的 3A 基线为 A720 **8,433 cases/s**、A520 **2,322 cases/s**（3A 原报告 b_c3 具体行为 8,942.4 / 2,348.9）。3B1 的 `b_c3deb2a3` 两轮为：

| 轮 | A720 cases/s | 相对 3A -8,433 | A520 cases/s | 相对 3A -2,322 |
|---|---:|---:|---:|---:|
| Round 0 | 5,756.9 | -31.7% | 2,059.1 | -11.3% |
| Round 1 | 5,535.6 | -34.4% | 2,133.5 | -8.1% |
| 12 批合计 | 4,414.6 | -47.6% | 1,905.3 | -17.9% |

合计行包含大量小桶，固定开销占比更高，不能直接当作同板竞争损失；最接近 3A 负载形态的是 `b_c3deb2a3` 两轮。

**判断**：A720 在最大桶上相对 3A 基线下降约三成，A520 下降约一至一成。两者在同一块板子上并行，远端路径已经证明完全隔离，但 A720 的掉速显著大于 A520。这个对比不是同工作负载、同批大小的受控 A/B（3B1 的 b_c3 链数从 3A 的 800 条增加到 1,350 条，且同级联 QEMU/推送/取回并行），所以不能把三成降幅全部归因于同板；不过从 M2-b2 风险控制角度，**应把 A720/A520 的同板错峰传输作为默认可选策略保留，并在 M2-b2 放大到 30k–40k/批前做一次同负载 A/B（同开/错开 A520）后再定死**。在未做受控 A/B 前，建议先错峰；不要用当前数据推定“必须完全串行”，因为 A520 的降幅有限，且 A720 的最终吞吐仍高于多数其他机器。

---

## 5. 40,000 条 QEMU TCG 退化基准

基准生成 5,000 条 `b_c3deb2a3` 链 × 8 环境 = 40,000 条，临时目录 `/tmp/el0_qemu_tcg_bench/`；生成耗时 60.746 s；三档均为单进程、`qemu-aarch64-static -cpu max`、`--mem none`、`/usr/bin/time -v`。测完临时目录已删除。

| 单批大小 | 执行 s | cases/s | 相对 10k 吞吐 | 峰值 RSS |
|---:|---:|---:|---:|---:|
| 10,000 | 2.151 | 4,649.0 | — | 28,724 KB |
| 20,000 | 4.252 | 4,703.7 | +1.18% | 48,228 KB |
| 40,000 | 8.332 | 4,800.8 | +3.27% | 79,012 KB |

结论：在本机 TCG 上，`b_c3deb2a3` 从 10k 到 40k 没有出现吞吐退化；40k 峰值 RSS 约 77.2 MiB。**建议 M2-b2 的单批上限可以先按 40,000 条设计**（只覆盖 `b_c3` 的 TCG 结论，不直接外推其他桶/全部 mode；信号处理与真机阶段仍需按 M2-b2 另外压测）。正式 48k 试跑中 QEMU 的最大批 10,800 条峰值 RSS 为 26,976 KB，与基准一致增长。

---

## 6. 分歧分类账与覆盖边际数据

### 6.1 Tier 1 / Tier 2 / Tier 3 台账

| 级别 | 独立链 | 用例 | 出现批次 | 处理与结论 |
|---|---:|---:|---|---|
| Tier 1 | 3 | 3 | `r0000_b_d1f70ac4`（1 链）、`r0001_b_d1f70ac4`（2 链） | 仅 `out_nzcv`；鲲鹏 920 子集为少数派；不触发全量回放、不熔断 |
| Tier 2 | 1 | 1 | `r0001_b_d1f70ac4`（case 771，`seq_id=216`） | FJCVTZS 后存在 `flag_use` 下游，差异扩散到 `x1` + `out_nzcv`；抽 1 条链 5 遍回放，**DETERMINISTIC** |
| Tier 3 | 0 | 0 | — | 无全量回放、单批/全局计数均为 0、无硬熔断 |

- 本次实跑共 4 条独立链出现 FJCVTZS 相关差异：3 条 Tier 1 + 1 条 Tier 2；`total_tier3_chains=0`、`fuse_reason=null`。
- Tier 2 抽样链为 `FJCVTZS` → `CSEL` → `FCCMP` → `CSEL` 的 flag 链；回放 5 遍、5 台参测机器（kunpeng920、firefly-9078、A720、A520、QEMU）结果全部稳定，分组为鲲鹏 920 两台一侧、A720/A520/QEMU 另一侧，差异字段 `out_nzcv` 与 `x1`；回放结论 **DETERMINISTIC**，且每台 5 遍结果与原始对拍逐字节一致。
- 这里仍然把 `FJCVTZS` 差异按既定口径记为“现行规范与 2017-12 版本不一致”，不新增旧单指令白名单，不把它升级为“已确认厂商 bug”；Tier 2 的 `x1` 是 NZCV 的下游级联，不是新指令族，也不进入 Tier 3。
- 所有分歧处理都没有使用旧白名单；`m2_chain_3b/empty_whitelist.jsonl` 为 0 字节。

### 6.2 覆盖与边际

最终累计唯一模板 **1,088 / 1,088（100%）**，唯一相邻模板对 **42,722**。模式累计：general_dep 3,000、stlf_chain 1,502、flag_chain 752、cross_domain_chain 746。STLF 实测：exact 601、sub 452、partial 449；双基址 1,051、同基址 451。模板覆盖在 Round 0 的 `b_d1f70ac4` 结束时已经达到 1,088，Round 1 没有新增模板；后续增量都来自唯一相邻模板对。

“批耗时”采用 `生成 + 真机墙钟 + QEMU + 对拍/分流 + 清理` 的批次阶段和（真机墙钟已包含推送/取回，QEMU 与真机有重叠），用于边际效率的统一定义；对/s = 该批新增模板对 / 批耗时。

| 桶 | 链/轮 | R0 新对 | R1 新对 | Δ | R0 累计模板 | R1 累计模板 | R0 累计对 | R1 累计对 | R0 批耗时 s | R1 批耗时 s | R0 对/s | R1 对/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b_c3deb2a3 | 1350 | 10091 | 9301 | -790 | 683 | 1088 | 10091 | 31393 | 31.622 | 34.744 | 319.1 | 267.7 |
| b_ea0a20ce | 900 | 6669 | 6204 | -465 | 1021 | 1088 | 16760 | 37597 | 20.684 | 20.773 | 322.4 | 298.7 |
| b_e7526744 | 300 | 2119 | 2039 | -80 | 1081 | 1088 | 18879 | 39636 | 8.849 | 8.780 | 239.5 | 232.2 |
| b_01a18228 | 210 | 1514 | 1444 | -70 | 1086 | 1088 | 20393 | 41080 | 6.819 | 7.324 | 222.0 | 197.2 |
| b_d1f70ac4 | 120 | 874 | 819 | -55 | 1088 | 1088 | 21267 | 41899 | 4.885 | 5.935 | 178.9 | 138.0 |
| b_e7d9a61e | 120 | 825 | 823 | -2 | 1088 | 1088 | 22092 | 42722 | 5.265 | 7.391 | 156.7 | 111.4 |

- Round 0 新增 22,092 对，Round 1 新增 20,630 对，下降 1,462 对（-6.6%）。各桶 Round 1 仍保持每条约 6.8–6.9 个新对，没有出现“只重复旧对”的桶。
- 按每链产出看，Round 0 约 7.5 对/链、Round 1 约 6.9 对/链；按单位时间看，`b_c3` / `b_ea` 最高，小桶 `b_d1` / `b_e7` 较低（固定开销和 Tier 2 回放占比更高）。小桶在 48k 内仍贡献了 FJCVTZS 采样和稀疏模式覆盖，因此**不建议仅凭对/s 就裁掉 b_d1/e7**；若 M2-b2 只追求新对吞吐，可把增量向 `b_c3`/`b_ea` 倾斜，但 45/30/10/7/4/4 这一版在“新对 + 稀有覆盖”上仍然合理，至少目前的 48k 数据不支持大幅改写配额。
- `b_d1` Round 1 的批耗时包含 1.36 s Tier 2 回放，所以它的对/s 下降还包含回放成本；`b_e7` Round 1 生成较慢（2.929 s），也不是模板对产量下降。

### 6.3 200 万 / 500 万条外推

以 48,000 条实测端到端 138 s（347.83 条/秒）做线性外推；不假设 M2-b2 的批次布局会消除固定开销，也不假设新模板对产率保持不变。

| 规模 | 相对 48k 倍数 | 预计端到端 | 控制机生成数据 | 控制机结果落地 | 8 台真机远端周转量 |
|---:|---:|---:|---:|---:|---:|
| 2,000,000 条 | 41.67× | 约 1.60 h | 2.38 GB | 12.43 GB | 22.26 GB |
| 5,000,000 条 | 104.17× | 约 3.99 h | 5.96 GB | 31.08 GB | 55.64 GB |

48k 基准的对应量是：生成 57,190,140 B、控制机结果 298,330,880 B、远端周转 534,170,624 B。GB 按 10^9 字节计，是**累计周转量**，不是单批峰值；峰值仍以第 2 节的 89.41 MiB / 17.72 MiB 为准。当前控制机根分区约 607 GB 可用，`/tmp` tmpfs 约 6.1 GB 可用，5M 级试跑应把结果放本地磁盘而不是 `/tmp`。

---

## 7. 环境与基线收尾

- `machines/cross_frozen.sha256`：在 `cross/` 下 `LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → **116 / 116 OK，退出码 0**；冻结区零改动。
- 8 台目标机（含 A720/A520 共用主机）检查：`~/el0_mvp/m2_chain_3b_work/` 全部不存在；回放期间在目标机产生的 `el0_mvp/cross_campaigns/m2_chain_3b1/` 已清理；`/tmp` 下没有 `el0*` 残留；当前无 `m2_chain_3b` 运行进程。
- 目标机磁盘（`df -h /home`）：

| 目标机 | 文件系统 | 可用 | 使用率 |
|---|---|---:|---:|
| `zgc-9079` | `/dev/mmcblk0p2` | 21 GB | 25% |
| `kunpeng920` | `/dev/mapper/ubuntu--vg-ubuntu--lv` | 101 GB | 76% |
| `pi-4b-4` | `/dev/mmcblk0p2` | **5.4 GB** | **81%** |
| `firefly-9057` | `/dev/nvme0n1p2` | 460 GB | 49% |
| `firefly-9067` | `/dev/sda2` | 1.7 TB | 2% |
| `firefly-9078` | `/dev/mapper/ubuntu--vg--3-ubuntu--lv` | 73 GB | 22% |
| `cortex-a720-9247` / `cortex-a520-9247` | `/dev/root` | 20 GB | 63% |

- 本地 `/tmp/el0_qemu_tcg_bench/` 已删除；本次临时 dry-run 目录也已删除；没有再启动常驻 `ssh-agent`（每次实弹调用结束后已 `ssh-agent -k`，系统自带 keyring agent 不属于本次临时 agent）。
- 本地试跑根目录 `el0_mvp/cross_campaigns/m2_chain_3b1/` 仍保留最终 `state.json`、`batch_log.jsonl`、`coverage_state.json`、事件、两段运行日志和 Tier 2 回放目录；这些都属于任务书允许的小体积状态/证据，且目录本身被 `.gitignore` 覆盖。`batches/` 已空，原始 `cases.bin`、`seqs_meta.jsonl`、薄 `cases_meta.jsonl`、各机结果 `.bin` 无残留。
- M2-b1 只完成长跑编排器、自证、48k 真机试跑和 QEMU TCG 基准；没有启动 M2-b2、P/Q 或 M3，也没有新增指令族或恢复旧白名单。
