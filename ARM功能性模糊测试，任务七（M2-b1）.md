# 步骤 3（M2-b1）任务书：长跑编排器实现、故障注入自证与 48,000 条试跑

## 0. 本阶段目的、运行前提与严格边界

### 0.1 本阶段目的
本轮（M2-b1）在直接复用 M2-a 的链生成语义（4 种模式、固定 8 组环境、`check_seq`、6 个动态哈希桶、无旧单指令白名单）基础上，完成两件事：
1. **构建并自证生产级长跑编排器**（`gen/run_chain_3b.py`）：解决元数据体积膨胀、两段式双端清理、同板双核远端路径隔离、有界异步全量 QEMU（`W=2` 背压）、批次内细粒度 `--resume`、单机断线重试/按机补跑、`FJCVTZS` 三级自动分流与硬熔断；
2. **用 48,000 条真实机队试跑 + 40,000 条单进程 QEMU 基准采集实测数据**：为下一阶段（M2-b2 数百万条正式长跑）决定最终桶配额、单批大小、QEMU 并发策略以及 200 万 / 500 万目标规模提供量化依据。

### 0.2 运行前提与严守红线
- **SSH 凭据前提**：仓库不含私钥；本地开发、元数据拆表、离线/故障注入自证及 40,000 条本地 QEMU 基准可先行完成；远端真实试跑与 `df -h` 需等待用户提供 SSH 凭据 / 解锁 `ssh-agent`。
- **Git 体积红线**：本轮第一步即将 `el0_mvp/cross_campaigns/m2_chain_3b*/` 加入 `.gitignore`，**严禁向 Git 提交任何试跑原始 `.bin`、`.jsonl` 大文件**（Git 仅保留代码、测试、报告、小体积差异子集及回放证据）。
- **冻结区（零改动）**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`（收尾用 `machines/cross_frozen.sha256` 复核 116/116）、`cross/whitelist.jsonl`、`cross_campaigns/all7_smoke/`、`cross_campaigns/m2_chain_3a/`、`s2_boundary/`（只读复用骨架池）。
- **本轮不做**：不改 8 组环境配方（不做 4 组轮换）、不开启数百万条正式长跑（留 M2-b2）、不引入 `P/Q` 屏障自差分（留 M2-c）、不做 M3 变异与覆盖率反馈种子池、不放行 `UDF`/`exclusive`/`pauth`/`mte`/SVE/SME。

---

## 1. 任务 1：元数据拆表与工具向后兼容

解决 M2-a 单文件 `cases_meta.jsonl` 将同链步骤重复写 8 遍并嵌入反汇编导致体积达 108 MiB 的问题：

1. **双表结构（写入每个批次目录 `batches/<batch_id>/`）**：
   - **`seqs_meta.jsonl`**（每条 `seq_id` 仅 1 行，严格按 `seq_id` 升序）：
     `batch_id, round_id, bucket_id, seq_id, mode, insn_count, uids, words, slot_types, anchor_indices, reg_roles, dep_stats, stlf_info, contains_kp920_watch, has_nzcv_reader_after_kp920`
     - **热路径严禁写入反汇编文本**（反汇编仅在命中分歧执行 `replay_diffs.py` 时按需生成）。
     - `has_nzcv_reader_after_kp920`（bool）：仅当 `contains_kp920_watch == True` 且该链中**位于 `A64/simd_dp/float2int/FJCVTZS_32D_float2int` 之后的任意步骤属于 `flag_use`（读取 `NZCV`）集合**时为 `True`（直接复用 `gen_chain.py` 的 `flag_use` 判定逻辑，确保与生成器口径一致）。
   - **`cases_meta.jsonl`**（每条 `case_id` 1 行，与 `cases.bin` 严格 1:1 顺序对应，目标单行 `< 180` 字节）：
     `case_id, seq_id, env_idx, env_profile, fpcr, seed, ea_anchor, tc_key`
     - `tc_key`：该用例内容的确定性 16 字节十六进制短哈希（`sha256` 前 16 hex），输入为 `(bucket_id, words, init_x, init_v, sp, nzcv, fpcr, mem_seed)`（不含 `case_id`/`seq_id`），用于跨端结果核对与差异去重，防止比错链。
2. **生成侧改造（`gen/gen_chain.py`）**：
   - 新增/封装可分批调用的生成入口：输入 `seq_id_start`、本批显式 `mode_quotas`、`start_anchor_uses` 和累计 `stlf_ordinal`，按桶内全局 `seq_id` 与累计模式序号生成批次，并产出上述 `seqs_meta.jsonl`、薄 `cases_meta.jsonl`、`cases.bin`；
   - `has_nzcv_reader_after_kp920` 与 `tc_key` 由生成侧按本任务书定义计算；默认整桶 CLI 输出仍保留，不能破坏 M2-a 的单文件元数据读取路径。
3. **工具兼容改造**：
   - 更新 `gen/diff_results.py` 与 `gen/replay_diffs.py`：当批次目录同时存在 `seqs_meta.jsonl` 与薄 `cases_meta.jsonl` 时，自动按 `seq_id` 关联读取，且 `replay_diffs.py` 在输出 `replay_report.md` 时现场反汇编 `words`；同时 **100% 保持对旧单文件 `cases_meta.jsonl`（单指令与 M2-a）的向后兼容**。
   - 回归必过：`tests/test_whitelist.py`、`tests/test_insn_utils.py`、`tests/test_gen_chain.py`、`tests/test_replay_selfproof.py`；默认全量回归（当前 8 个旧套件合计 274 项：273 通过、1 跳过）也要通过，不能只看新增脚本。
4. **更新 `.gitignore`**：添加 `el0_mvp/cross_campaigns/m2_chain_3b*/`（及临时工作区），确保 `git status` 干净。

---

## 2. 任务 2：长跑编排器 `gen/run_chain_3b.py` 核心设计

产出目录根路径（可通过 `--out-dir` 指定）：默认 `el0_mvp/cross_campaigns/m2_chain_3b1/`，持久化文件包括：
- `state.json`（原子写：写 `.tmp` → `fsync` → `os.replace`）
- `batch_log.jsonl`（每批完成 `DIFFED` 时仅追加 1 行，严禁续跑重复追加）
- `diffs/<batch_id>/`（仅存留档的分歧子集 `mini_cases.bin`、`mini_seqs_meta.jsonl`、`mini_cases_meta.jsonl`、`diff.json`、`replay_report.md`）
- `batches/<batch_id>/`（临时工作目录，进入 `CLEANED` 后删除原始大文件）

### 2.1 批次粒度与细粒度状态机（支撑批次中间任意点 `--resume`）
每轮遍历 6 个动态桶，每个 `(round_id, bucket_id)` 对应 1 个独立批次：`batch_id = f"r{round_id:04d}_{bucket_id}"`。

`state.json` 必须持久化：
- **全局与版本防呆字段**：`schema_version`, `base_seed`, `quota_profile`（标明 `"provisional_3b1"`）, `hashes`（`gen_chain.py`、`insn_utils.py`、`a64_templates_v1.jsonl`、`instruction_semantics_v1.jsonl`、`hardware_profiles.json`、`skeleton_pool/manifest.json` 的 SHA-256；`--resume` 时任一哈希变化直接报错退出，除非显式传 `--allow-hash-mismatch`）；
- **每桶确定性生成状态 `buckets[bucket_id]`**：`next_seq_id`（int）、`anchor_uses`（dict：`uid -> int`，精确保存锚点洗牌轮询计数状态）、`stlf_ordinal`（int，累计已生成的 STLF 链数，供 STLF 分层和续跑延续）、`completed_batches`、`total_chains`、`total_cases`；
- **待清理重试队列 `pending_remote_cleanups`**：记录清理失败的 `(machine_id, remote_batch_dir)`，后续每次循环和 `--resume` 启动时自动优先补清；
- **每个活跃/历史批次的状态对象 `batches[batch_id]`**，严格按以下 7 阶段单调推进：
  1. `PLANNED`：记录 `round_id, bucket_id, seq_id_start, seq_count, mode_quotas, start_anchor_uses, start_stlf_ordinal`（快照生成前锚点与 STLF 累计序号）。
  2. `GENERATED`：`cases.bin`、`seqs_meta.jsonl`、`cases_meta.jsonl` 写盘完成并记录 `cases_sha256`、`tc_keys_sha256`、`end_anchor_uses` 和 `end_stlf_ordinal`；**同一时刻原子推进 `buckets[bucket_id].next_seq_id`、`anchor_uses` 与 `stlf_ordinal`**。（若在 `PLANNED` 阶段未落盘即中断，`--resume` 从 `start_anchor_uses` / `start_stlf_ordinal` 重生，结果逐字节一致；若已进入 `GENERATED`，`--resume` 校验 `cases_sha256` 后直接复用，绝不重生成。）
  3. `REAL_RUNNING`：记录每台真机子状态 `real_machines[m]`：`{status: PENDING|RUNNING|FETCHED|REMOTE_CLEANED|FAILED, attempts: int, remote_dir: str, result_sha256: str|None, elapsed_s: float|None, error: str|None}`。
     - 每台机器成功取回 `results.bin` 并校验头魔数 `TRH6` + `cases_sha256` + 记录数完整后置为 `FETCHED`，随即执行远端目录清理，成功后置为 `REMOTE_CLEANED` 并落盘 `state.json`。
     - `--resume` 遇到 `REAL_RUNNING` 时，**跳过所有已 `FETCHED`/`REMOTE_CLEANED` 的机器**（对 `FETCHED` 机器仅补清远端目录），只跑 `PENDING`/`RUNNING`/`FAILED` 的机器。
  4. `REAL_DONE`：该桶所有真机成员均为 `REMOTE_CLEANED`（且本地 `results/<m>.bin` 完整存在）。
  5. `QEMU_QUEUED` → `QEMU_RUNNING` → `QEMU_DONE` / `QEMU_FAILED`：异步 QEMU 线程消费该批，独立拉起一次 `qemu-aarch64-static` 进程执行完毕，校验结果完整后记 `qemu_result_sha256`、`qemu_elapsed_s`、`qemu_peak_rss_kb` 并置 `QEMU_DONE`。进程异常、超时或结果截断/校验失败时，记录 `qemu_attempts` 和错误，按 2.3 重试；重试用尽则置 `QEMU_FAILED` 并暂停该批，不能进入 `DIFFED`。（`--resume` 遇到 `QEMU_DONE` 不重跑；遇到 `QEMU_QUEUED` / `QEMU_RUNNING` / `QEMU_FAILED` 按 2.3 重试或报错。）
  6. `DIFFED`：执行 9 方（全部真机 + QEMU）无白名单对拍 → 执行 2.4 三级分流与必要回放 → **幂等检查 `batch_log.jsonl` 中尚无该 `batch_id` 后追加 1 行** → 置 `DIFFED` 落盘 `state.json`。
  7. `CLEANED`：删除本地 `batches/<batch_id>/` 下原始 `cases.bin`、`seqs_meta.jsonl`、`cases_meta.jsonl` 和 `results/*.bin` → 置 `CLEANED` 落盘 `state.json`。

#### 2.1.1 增量生成契约（必须实现，不能只落 `anchor_uses`）

- **`seq_id` 桶内全局连续**：同一桶跨轮次、跨批次继续递增，不能每批从 0 重开；`next_seq_id` 是续跑的一部分。
- **模式配额必须显式传入**：使用任务 4.1 表里的精确整数 `mode_quotas`；不得用现行 `gen_chain.mode_quotas(n, (50,25,12.5,12.5))` 的自动比例取整代替。现行实现的取整结果与任务书表格并不完全一致（例如 b_ea0a20ce 的 900 条会得到 450/225/112/113，而不是表中的 450/225/113/112），否则 8 台机器的精确链数与模式分布会变。
- **STLF 分层用累计序号**：`plan_stlf_chain` 当前按 `k = seq_id - self.quota[0]` 计算 STLF 链序号；分批后不能拿批内局部 quota 直接复用，否则 STLF 的 exact/sub/partial 与同基址/双基址分层会在批次边界重置或偏移。批次入口必须显式接收累计 `stlf_ordinal`（或等价的全局 STLF 序号），每次只在本批 STLF 范围内递增。
- **批次生成必须是连续流的切片**：`gen_chain.py` 的批入口应按上述状态生成，使“从空状态逐批生成”和“中断后 `--resume` 继续”逐字节一致；实现方式可以是重构生成器状态、持久化累计模式序号，或提供一个只接受这些显式状态的纯函数接口，不能简单为每批新建一个局部 quota 的 `BucketGen`。
- **验证钩子**：任务 3 的 R5 必须验证分批生成与连续流的切片一致，并检查 STLF 分层计数不因批次边界重置；R4 的“连续跑 vs 中断续跑”不能替代这一条。

### 2.2 同板双核路径隔离、两段式清理与 `W=2` 有界异步 QEMU 流水线
1. **远端路径硬隔离（防 A720/A520 同板撞车）**：
   - 远端每批路径必须精确包含机器代号与批次号：**`<remote_base>/m2_chain_3b_work/<machine_id>/<batch_id>/`**（例如 `.../cortex-a720-9247/r0000_b_c3deb2a3/` 与 `.../cortex-a520-9247/r0000_b_c3deb2a3/` 完全隔离）。
   - 每台机器清理时**只能 `rm -rf` 自己那一层 `<machine_id>/<batch_id>/`**，确保幂等且绝不误删同板另一核正在读写的文件。
2. **两段式清理 + 有界队列 `W=2`**：
   - **第一段（远端立即清理）**：任意真机拉回结果并验完 `TRH6` + `cases_sha256` + 记录数后，立刻删其远端 `<machine_id>/<batch_id>/`，不等其他机器也不等 QEMU。
   - **第二段（本地延迟清理 + 背压上限 `W=2`）**：
     - 定义当前在途本地批次集合 `in_flight_qemu` = 状态处于 `REAL_DONE`、`QEMU_QUEUED`、`QEMU_RUNNING`、`QEMU_DONE`、`QEMU_FAILED`、`DIFFED`（即真机已完、尚未 `CLEANED`）的批次数；`QEMU_FAILED` 在重试/人工处理前同样占用本地队列名额。
     - 异步工作线程从队列取 `REAL_DONE` 批次，依次完成：`QEMU 执行（每批独立子进程）` → `全员对拍与分流回放` → `本地清理进入 CLEANED`。
     - **背压硬约束**：主线程在派发下一批给真机前，若 `len(in_flight_qemu) >= 2`，必须记录结构化事件 `BACKPRESSURE_PAUSE`（含时间戳、当前积压 `batch_id` 列表）并阻塞等待，直到异步线程将至少 1 批推进到 `CLEANED` 后记录 `BACKPRESSURE_RESUME` 再继续发新批。
     - 进程退出前（正常结束或触发熔断前）等待异步线程处理完当前已提交的 `in_flight_qemu` 批次或安全落盘状态。

### 2.3 故障恢复与单机补跑
- **单机自动重试**：任一真机在推送、远端执行或拉回阶段发生 SSH 超时、非 0 退出或 `results.bin` 截断/哈希不匹配，自动重试最多 **`2` 次**（共 3 次尝试，间隔 3 秒），仍失败则将该机标为 `FAILED` 并记录错误。
- **不整批重跑**：某批存在 `FAILED` 机器时，保留该批本地 `cases.bin` 和其余已成功机器的 `results.bin`（已成功机器的远端目录照常已清理），暂停该批进入 `REAL_DONE` 并报错/记录；支持运行 **`python3 gen/run_chain_3b.py --out-dir <dir> --repair-batch <batch_id>`**，**仅对 `FAILED`/`PENDING` 的机器重新推送并执行**，补齐后自动接续完成 QEMU、对拍和清理。
- **远端清理补救**：若某机远端 `rm -rf` 因断线失败，将 `(machine_id, remote_dir)` 写入 `state.json["pending_remote_cleanups"]`（不阻塞本地对拍），并在后续批次或 `--cleanup-pending` 时自动补清直至成功移除。
- **QEMU 失败重试**：本地 QEMU 进程异常退出、超时或结果截断/校验失败，自动重试最多 **`2` 次**（共 3 次尝试，间隔 3 秒），每次记录 `qemu_attempts`；重试用尽仍失败，置 `QEMU_FAILED`、写清错误与当前批号，暂停该批的后续对拍/清理并允许 `--resume` 重试。不得把缺失 QEMU 结果当成 9 方对拍的“已完整”状态。

### 2.4 `FJCVTZS` 三级自动分流与 20 条硬熔断（按独立链计数）
对拍继续采用 **无旧单指令白名单** 口径；对每批出现的全部跨机分歧，先按 `(bucket_id, seq_id)` 聚合（避免同一条链的 8 组环境被重复计成 8 次发现），并按以下三级精确分类：

1. **Tier 1（已知纯 `out_nzcv` 差异 — 不进熔断）**：
   - 满足全部 3 条：`contains_kp920_watch == True` **且** 少数派机器集合严格等于 `{kunpeng920, firefly-9078}`（或该桶中实际参测的鲲鹏 920 子集） **且** 差异字段集合严格等于 `{"out_nzcv"}`（寄存器 `X/V/SP/FPSR`、信号、`pc_offset` 与 `out_mem_hash` 全一致）。
   - 处理：记入 `tier1_kp920_nzcv_chains` 计数与轻量摘要，**不触发全量回放，不计入熔断**。
2. **Tier 2（疑似 `FJCVTZS` 下游 `NZCV` 级联 — 独立宽松阈值）**：
   - 满足全部 3 条：`contains_kp920_watch == True` **且** 少数派严格为鲲鹏 920 **且** 差异扩散到 `X/V/mem/FPSR` **且** `has_nzcv_reader_after_kp920 == True`。
   - 处理：记入 `tier2_kp920_cascade_chains`；每批最多抽样 **2 条**独立链留档并跑 `replay_diffs.py --mem sparse --reps 5`；不计入主熔断，但设独立宽松上限 **`50` 条独立链/批**（超过则停机人工抽查）。
3. **Tier 3（真正新未解释分歧 — 全量回放 + 双阈值硬熔断）**：
    - 凡不满足 Tier 1 和 Tier 2 的一切分歧均归入 Tier 3（包括：不含 FJCVTZS；或任意第三台非鲲鹏机器加入少数派；或 FJCVTZS 之后 has_nzcv_reader_after_kp920 == False 却出现 X/V/mem/信号 差异）。
    - 处理：全部抽提至 diffs/<batch_id>/ 并立即执行 replay_diffs.py --mem sparse --reps 5；维护两个明确计数器：
    - 单批计数器 batch_tier3_chains：本批内按唯一 seq_id 去重后的 Tier 3 链数（不跨批累计），默认上限 --fuse-batch-limit 20；
    - 全局累计计数器 total_tier3_chains：跨批按唯一 (bucket_id, seq_id) 累计的 Tier 3 链总数（持久化于 state.json），默认上限 --fuse-total-limit 50。
    - 只要满足 batch_tier3_chains > fuse_batch_limit 或 total_tier3_chains > fuse_total_limit，立即触发硬熔断，在 state.json 记明触发原因（BATCH_LIMIT / TOTAL_LIMIT），保留当前批完整现场（不删本批本地文件），停止派发新批次并返回非 0 退出码。

### 2.5 轻量覆盖统计（写入 `batch_log.jsonl`）
每批在 `DIFFED` 阶段仅记录轻量指标（不构建 M3 反馈引擎）：
- `batch_id, round_id, bucket_id, chains, cases, full_exec_rate, elapsed_gen_s, elapsed_push_s, elapsed_real_s, elapsed_fetch_s, elapsed_qemu_s, elapsed_diff_s, elapsed_clean_s, per_machine_cases_per_s, meta_bytes_seqs, meta_bytes_cases, cases_bin_bytes, tier1_chains, tier2_chains, tier3_chains`；
- 轻量累计覆盖（跨批持久化于 `coverage_state.json` 或增量摘要）：累计唯一 `seq_id`、累计命中的唯一模板数、累计唯一**相邻模板对 `(uid_i, uid_{i+1})`** 数量及本批新增数、4 种模式计数、STLF 三类重叠（exact/sub/partial）与双基址/同基址计数。

### 2.6 确定性测试钩子（仅供测试脚本调用，默认关闭）
在 `run_chain_3b.py` 中提供以下显式命令行参数，用于任务 3 的确定性自动化验证：
- `--stop-after <batch_id>:<checkpoint>`：支持 `after_gen`、`partial_real:<k>`（完成前 `k` 台真机后立即模拟异常退出）、`before_diff`（真机与 QEMU 全完但未对拍前退出）、`before_cleanup`（`DIFFED` 写完日志后、删本地文件前退出）；
- `--qemu-delay-sec <float>`：在异步 QEMU 线程每批执行前人工休眠指定秒数（默认 `0`），用于强制制造 QEMU 落后以真实触发 `W=2` 背压；
- `--mock-transport`（或可注入执行后端）：允许 `tests/test_chain_3b.py` 在本地无 SSH 依赖下对状态机、重试、补跑、背压、三级分流执行全自动单测。

---

## 3. 任务 3：离线 / 故障注入专项自证（`tests/test_chain_3b.py`）

**必须全部通过后，方可启动任务 4 的真实机队试跑。** 新建 `el0_mvp/tests/test_chain_3b.py`，覆盖以下 4 大类共至少 12 个场景：

1. **断点续跑与生成一致性 5 场景全覆验（逐字节一致性）**：
   - **R1（批次中间：生成完 + 部分机器执行完后强退）**：用 `--stop-after <b0>:partial_real:2` 中断，校验 `state.json` 中仅前 2 台为 `REMOTE_CLEANED`、其余为 `PENDING` 且批次未标记完成；`--resume` 后验证前 2 台**执行次数仍为 1（绝不重跑）**，其余机器补齐，最终状态正常推进至 `CLEANED`。
   - **R2（批次中间：取回全部结果后、对拍前强退）**：用 `--stop-after <b0>:before_diff` 中断；`--resume` 后验证真机与 QEMU **均不重跑**，直接完成对拍、`batch_log.jsonl` 写入恰好 1 行、本地清理完成。
   - **R3（批次中间：对拍完后、本地清理前强退）**：用 `--stop-after <b0>:before_cleanup` 中断；`--resume` 后验证**不重跑、不重对拍、`batch_log.jsonl` 仍只有 1 行（无重复追加）**，仅补完本地清理并置 `CLEANED`。
   - **R4（轮次边界续跑 + `anchor_uses` 确定性）**：Round 0 跑完停 → `--resume` 跑 Round 1，与“无中断连续跑 2 轮”的对照组比对：**Round 1 全部 6 个桶生成的 `cases.bin` SHA-256 与最终 `anchor_uses` 必须 100% 逐字节相同**。
   - **R5（分批生成与连续流切片一致）**：对同一桶生成同一 `seq_id` 区间，比较“从空状态按连续流逐批生成”和“单独生成其中一批”的 `cases.bin`、`seqs_meta.jsonl`、`cases_meta.jsonl`、锚点计数和 STLF 分层；必须逐字节一致，且 `stlf_ordinal` 不因批次边界重置。另核对每批模式配额严格等于 4.1 表的显式整数，而不是自动比例取整的结果。
2. **`W=2` 背压路径真实触发验证**：
   - 构造至少 **4 个**连续小批次，设 `--qemu-delay-sec 0.6`（真机模拟耗时 `0.05s`），运行编排器并断言：
     - 日志中明确出现 **`BACKPRESSURE_PAUSE`** 和 **`BACKPRESSURE_RESUME`** 事件；
     - 运行全程观测到的最大 `len(in_flight_qemu)` **严格 $\le 2$**；
     - 4 批全部完成对拍且 `tc_key` 100% 对应，无批次丢失、无错位比对、最终全部 `CLEANED`。
3. **故障恢复与同板隔离验证**：
   - **单机超时重试**：模拟单台机器第 1 次失败、第 2 次成功 → 自动重试过关且记录 `attempts == 2`。
   - **按机补跑 `--repair-batch`**：模拟单台机器连续 3 次失败（结果截断/超时） → 其余机器已 `REMOTE_CLEANED` 且不重跑；执行 `--repair-batch` 并恢复该机后，断言**仅该故障机重新执行**、全批顺利闭环。
   - **同板双核路径隔离 & 清理补救**：验证 `cortex-a720-9247` 与 `cortex-a520-9247` 的远端路径位于不同 `<machine_id>/<batch_id>` 子目录，A720 清理后 A520 路径完好无损；模拟某机清理失败写入 `pending_remote_cleanups` 后，下一轮自动补清成功。
   - **QEMU 失败重试**：模拟 QEMU 进程第 1 次退出失败、第 2 次成功，断言自动重试过关、`qemu_attempts == 2`、批次不被误标为 `QEMU_DONE`；再模拟连续 3 次失败，断言进入 `QEMU_FAILED`、不进行 9 方对拍、`state.json` 保留错误，`--resume` 可重试。
4. **`FJCVTZS` 三级分流与 20 条熔断验证**：
   - 构造包含 Tier 1（仅 `out_nzcv`）、Tier 2（有下游 `flag_use` 扩散至 `out_x`）、Tier 3（无 `FJCVTZS` / 第三机参与 / 无下游 `flag_use` 却 `out_x` 不同）的模拟分歧批次，断言三类归属 100% 准确；
   - 构造单批 25 条 Tier 1 + 5 条 Tier 2 + 20 条 Tier 3（断言不熔断）与单批 21 条 Tier 3（断言触发 BATCH_LIMIT 硬熔断、保留现场并返非 0）；另用 --fuse-total-limit 25 连续构造 3 批、每批 10 条 Tier 3（单批均未超 20），断言第 3 批累计达 30 时触发TOTAL_LIMIT 硬熔断。
---

## 4. 任务 4：48,000 条真实机队试跑与 40,000 条 QEMU TCG 基准

### 4.1 48,000 条真实机队试跑规格（锁死参数）
- **环境配方**：保持每链固定 **8 组环境**（与 M2-a 完全一致）。
- **主运行内存参数**：真机与 QEMU 主运行统一使用 `--mem none`（与 3A 一致；`out_mem_hash`、`mem_changed_bytes` 仍采集）；Tier 2 / Tier 3 回放继续使用 `--mem sparse`。这样主运行不保存每字节内存记录，差异回放仍能定位具体写入。
- **试跑临时桶配额（明确标为 `provisional_3b1`，仅供本轮验证与采数，不作为 M2-b2 最终写死比例）**：共跑 **2 轮 × 6 桶 = 12 批**，总计 **6,000 条独立链 × 8 环境 = 48,000 条用例**，默认种子 `--seed 20261229`：

| 桶名 | 试跑临时占比 | 单轮链数 / 用例数（×8） | 单轮 4 模式精确整数配额（`gen`/`stlf`/`flag`/`cross`） | 2 轮合计（链 / 用例） |
| :--- | :---: | :---: | :---: | :---: |
| `b_c3deb2a3` | 45% | 1,350 / 10,800 | `675 / 338 / 169 / 168` | 2,700 / 21,600 |
| `b_ea0a20ce` | 30% | 900 / 7,200 | `450 / 225 / 113 / 112` | 1,800 / 14,400 |
| `b_e7526744` | 10% | 300 / 2,400 | `150 / 75 / 38 / 37` | 600 / 4,800 |
| `b_01a18228` | 7% | 210 / 1,680 | `105 / 53 / 26 / 26` | 420 / 3,360 |
| `b_d1f70ac4` | 4% | 120 / 960 | `60 / 30 / 15 / 15` | 240 / 1,920 |
| `b_e7d9a61e` | 4% | 120 / 960 | `60 / 30 / 15 / 15` | 240 / 1,920 |
| **合计** | **100%** | **3,000 / 24,000** | **`1,500 / 751 / 376 / 373`** | **6,000 / 48,000** |

- **真实机队中必须执行的 2 次实弹 `--resume` 验证**：
  1. **实弹轮次边界续跑**：Round 0（前 6 批，24,000 条）跑完后停止进程；检查 8 台远端工作目录已全清、本地前 6 批已 `CLEANED`；然后执行 `--resume` 启动 Round 1。
  2. **实弹批次中间续跑**：Round 1 启动时加 `--stop-after r0001_b_e7d9a61e:partial_real:2`（在该小桶完成前 2 台真机后停机），核查 `state.json` 后去掉该参数再次 `--resume` 跑完剩余全部批次；结束后用离线“无中断连续生成 2 轮”的 dry-run 核对 Round 1 生成的 `cases.bin` 哈希与实弹跑完全一致。
- **异步全量 QEMU**：全部 12 批均启用两段式清理 + 异步全量 QEMU（`W=2`），完整记录各批排队积压情况、A720/A520 同板并发实测吞吐与全部 12 批的分歧分流结果。

### 4.2 40,000 条单进程 QEMU TCG 退化基准（独立本地测，测完即删）
为判断 M2-b2 单批能否放大到 3 万–4 万条而不引发 TCG 翻译缓存退化：
- 在本地临时目录（如 `/tmp/el0_qemu_tcg_bench/`）生成 1 份 **40,000 条**（5,000 条 `b_c3deb2a3` 链 × 8 环境）的单一 `cases.bin`；
- 用单个 `qemu-aarch64-static -cpu max` 进程一次跑完，同时拆成 **4 份连续 10,000 条**（或若不改 runner，按 `10,000 / 20,000 / 40,000` 三档单进程分别计时并记录 `/usr/bin/time -v` 的 `Maximum resident set size` 与平均 `cases/s`），对比不同单批规模下的吞吐衰减百分比与内存峰值；
- 测完记录数字后**立即删除 `/tmp/el0_qemu_tcg_bench/`**。
- 该基准只覆盖 `b_c3deb2a3`（而该桶在 3B1 占 45% 配额），结论只用于判断“单进程 TCG 随批大小/连续不同序列的退化趋势”，不能直接外推到其他桶或所有模式。

---

## 5. 交付物与 M2-b2 定参数据汇总（写入 `el0_mvp/m2_chain_3b/report_3b1.md`）

完成后将完整数据写入 `el0_mvp/m2_chain_3b/report_3b1.md` 并汇报以下 7 项：
1. **代码与测试回归**：新增/修改文件清单；`.gitignore` 已生效且 `git status` 无大文件；`tests/test_whitelist.py`（69 项）、`tests/test_insn_utils.py`、`tests/test_gen_chain.py`、`tests/test_replay_selfproof.py`、`tests/test_chain_3b.py` 全部通过；逐项列出 R1–R5 续跑/生成一致、`W=2` 背压、真机与 QEMU 重试/补跑、同板隔离、`FJCVTZS` 三级分流与熔断结果。
2. **拆表体积与磁盘占用实测**：对比 3A（16,000 条，元数据 108 MiB）与 3B1 拆表后的 `seqs_meta.jsonl`、`cases_meta.jsonl` 与 `cases.bin` 体积及压缩倍数；汇报单批峰值本地占用、单批峰值远端占用（重点核对 `pi-4b-4`）以及跑完后双端残留检查（应为 0）。
3. **48,000 条真实试跑总表**：完整执行率（目标 100%）、2 次实弹 `--resume` 验证结果与哈希核对、分阶段耗时分解（生成 / 推送 / 8 机执行 / 取回 / 异步 QEMU / 对拍 / 清理）以及 `W=2` 队列实际积压观测。
4. **同板并发与各机吞吐表**：8 台真机 + QEMU 实测 `cases/s`，重点对比 `cortex-a720-9247` 与 `cortex-a520-9247` 并发执行时的吞吐相对 3A（8,433 / 2,322 cases/s）是否掉速，判断 M2-b2 是否需要同板错峰传输。
5. **40,000 条 QEMU TCG 退化基准**：`10k / 20k / 40k` 单进程吞吐（`cases/s`）与峰值 RSS，给出 M2-b2 单批上限建议。
6. **分歧分类账与覆盖边际数据（供 M2-b2 定配额与目标规模）**：
   - Tier 1 / Tier 2 / Tier 3 独立链与用例计数，以及所有 Tier 2 抽样 / Tier 3 全量的 `replay_diffs.py` 结论；
   - 分桶给出：单批耗时、累计唯一模板覆盖、累计唯一相邻模板对 `(uid_i, uid_{i+1})` 及 **Round 0 → Round 1 的新增对数变化**、单位时间新增模板对效率（用于重新评估 45/30/10/7/4/4 临时配额）；
   - 按实测端到端吞吐外推 **200 万条 vs 500 万条** 的预计总耗时与控制机/远端磁盘周转量。
7. **环境与基线收尾**：`machines/cross_frozen.sha256` 复核 116/116 通过；冻结区零改动；8 台远端 `/tmp` 与 `m2_chain_3b_work/` 无残留（附 `df -h`，核对 `pi-4b-4`）；本地 `/tmp/el0_qemu_tcg_bench/` 已删；临时 `ssh-agent` 已关闭。

注意：写报告时要清晰可懂，杜绝为了炫技和过度凝练而影响阅读体验
