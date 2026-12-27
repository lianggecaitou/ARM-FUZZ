# 步骤 2 后半段任务书：离线 4 字节骨架池 + 单指令边界压测（任务 3–6）

## 0. 当前基线与严守边界

### 0.1 已就绪基线（任务 0–2 已完成）
- **机队（8 台真机 + QEMU 参考端）**：`zgc-9079`、`kunpeng920`、`pi-4b-4`、`firefly-9057`、`firefly-9067`、`firefly-9078`、`cortex-a720-9247`（`pin_cpu=0,5-11`）、`cortex-a520-9247`（`pin_cpu=1-4`）以及本地 `qemu-aarch64@max`（`qemu-aarch64-static` 9.2.1）。
  - **口径说明**：`cortex-a520-9247` 与 `cortex-a720-9247` 在当前内核下的 **EL0 可见能力集合一致**（Linux EL0 读 ID 寄存器走内核仿真全系统安全视图），因此动态分桶时落入相同桶；这不代表两者隐藏硬件特性完全相同。
  - **8 台真机 + QEMU 的 6 个动态哈希桶**（并集共 **1,113 条**模板，每个桶均有 `|S_real| >= 2`）：
    - `b_c3deb2a3`（9 成员，708 模板）、`b_ea0a20ce`（8 成员，338 模板）、`b_e7d9a61e`（6 成员，4 模板）、`b_d1f70ac4`（5 成员，9 模板）、`b_01a18228`（4 成员，17 模板）、`b_e7526744`（3 成员：A720/A520/QEMU，37 模板）。
- **语义 Sidecar 与纯函数模块（直接复用，不重写）**：
  - `data/instruction_semantics_v1.jsonl`（1,570 条；1,113 条并集按 `mem_class` 分布：`none` 604、`atomic` 160、`simd_ldst` 202、`acq_rel` 25、`load` 48、`exclusive` 24、`store` 21、`pair_load` 11、`pair_store` 8、`literal_load` 6、`prefetch` 4、`unknown` 0）。
  - 挂起集合维持不变：`pauth`（48 条）与 `mte`（25 条，含 22 条 `FEAT_MTE` 与 3 条 `FEAT_MTE2`；本轮均不进骨架池和压测）。
  - `gen/insn_utils.py`：复用 `skeleton_of`、`encode_with_regs`（已处理 16 条按元素 SIMD 的 `Rm+M` 拆位域）、`check_insn(policy="main")`、`build_ir`、`pack_ir`。
- **磁盘约束**：`pi-4b-4` 家目录仅剩 **5.9 GB**（8 台里最紧），所有大批量运行必须严格执行每轮本地与远端同步流式清理。
- **冻结区（零改动）**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`（收尾复核 `machines/cross_frozen.sha256` 116/116）、`cross/whitelist.jsonl`（本轮新增差异只写提案文件，不直接改它）、`cross_campaigns/all7_smoke/`、`runs/cortex-a520-9247/mte_probe/`。

### 0.2 本轮不做（严禁越界）
- 不做多指令依赖链（`insn_count` 固定为 `1`）与同机 `P/Q` 屏障自差分；
- 不做 M3 反馈循环与变异接口；
- 不放行 MTE 25 条（22 条 `FEAT_MTE` 和 3 条 `FEAT_MTE2` 均不进本轮）、不放行 PAuth/SVE/SME/`pass_partial`/分支/系统指令；
- 不改探针、不改 `FEAT_MTE` 可见值、不重跑旧基线。

---

## 1. 任务 3：离线 4 字节骨架池（`gen/build_skeleton_pool.py`）

输出目录：`el0_mvp/s2_boundary/skeleton_pool/`

### 1.1 纳入范围与轻量化格式
- **范围**：当前 8 台真机 + `qemu-aarch64@max` 并集里的 **1,113 条**模板（EL0、非分支、非系统、`!uses_sve`、`!uses_sme`、`pass_all`、`suspend_group is None`）。
- **骨架定义**：仅固化**非寄存器位域**，调用 `insn_utils.skeleton_of(template, word)` 将寄存器位域清零后的 `uint32` 编码。严禁存成 888 字节 `TestCase`。
- **存储格式**：`skeletons.jsonl`（或紧凑二进制 + 索引），每条记录 `uid`、`word`（`uint32` 十六进制）、`slot_type`（`"boundary"` | `"random"`）。

### 1.2 分类抽样、耦合位域与上限规则（全部定死）
先将每条模板按“非寄存器可变位域总组合空间 $C$”分为三类：
1. **纯寄存器模板（可变非寄存器位 = 0）**：
   - 仅存 **1 条** `slot_type="boundary"` 骨架，**0 条** `random` 骨架。
2. **小位宽独立空间（$1 < C \le 64$，如 4 位通道号、5/6 位移位量）**：
   - **100% 全枚举**，全部过约束与 `llvm-mc`，合法结果全部标 `slot_type="boundary"`（上限 $\le 64$ 条），**0 条** `random` 骨架。
3. **大位宽或耦合位域空间（$C > 64$）**：
   - **固定边界槽位（`slot_type="boundary"`，单模板上限 64 条）**：
     - 独立立即数/移位字段：对每个字段生成 `0`、`1`、`2`、`max`、`max-1`、`half`（`1 << (w-1)`）、`half-1` 及 2 的幂相邻点；多独立字段时用“一字段取边界 + 其余字段取默认/0”的单因素展开（避免笛卡尔积爆炸），总量超过 64 时按确定性步长均匀截取至 **64 条**。
     - **耦合位域**（如逻辑立即数 `N:immr:imms`、浮点 `imm8` 或标记 `has_decode_undef == true` 的模板）：
       * 对逻辑立即数模板，优先构造一组典型合法位掩码（单比特 `1`、低位全 1 掩码 `0xFF`/`0xFFFF`/`0xFFFFFFFF`、交替 `0x5555...`/`0xAAAA...`、符号位 `0x8000...`、`-2` 等，可由标准 `(N, immr, imms)` 公式或 `llvm-mc --assemble` 辅助反算）作为 `boundary` 候选；
       * 对其他耦合位域（如 `imm8` 或复杂 `has_decode_undef`），先用确定性边界值试探，再与随机过抽样结果一起过 `llvm-mc`，把前 `min(16, valid)` 个（优先保留极端/边缘编码）标为 `boundary`，并在 `manifest.json` 中注明耦合覆盖取舍。
   - **随机合法槽位（`slot_type="random"`）**：
     - `--random-per-tpl 200` 明确指 **过滤后目标合法骨架数 = 200 条**（非尝试次数），且与 `boundary` 去重。
     - **收敛上限**：单模板最多尝试 **`max_attempts = 2000`** 个候选（分最多 3 轮批量过抽样送 `llvm-mc` 管道）；若 2,000 次尝试后仍不足 200 条，保留全部已得合法骨架并在 `manifest.json` 的 `underfilled_templates` 中记录原因与实际条数。
     - 若任何模板最终合法骨架总数（`boundary + random`）为 **0**，必须在报告中高亮报错，不得静默跳过。

### 1.3 管道批量 `llvm-mc` 校验规则（彻底踢出压测热路径）
- 校验候选编码时，给各寄存器位域依次填入确定性安全号 **`1, 2, 3, 4, ...`**（避开 `0` 和 `31`；遇偶寄存器对自动对齐偶数 `2, 4, ...`；遇 `Rm+M` 拆位域通过 `encode_with_regs` 整体写入），先过 `check_insn(..., policy="main")`，再按 **每批 10,000 条**经 stdin 管道一次性喂给 `llvm-mc 20.1.2 --disassemble` 校验（判定沿用 M1 标准：无 stderr 报错且输出非未知 `.inst`）。
- 输出 `skeleton_pool/manifest.json`（总模板数、三类分布、总 `boundary`/`random` 骨架数、约束拒绝数、`llvm-mc` 拒绝数、`underfilled_templates`、0 骨架告警、文件大小、耗时、固定种子与 `llvm-mc` 版本）。

---

## 2. 任务 4：结构化多环境画像与精准地址引擎（`gen/env_profiles.py`）

### 2.1 五类模板路由表与两套固定环境配方（消除 8/4 与 60/40 混写）
按优先级自上而下匹配每条模板，严格使用两套固定整数配方：
- **配方 I（`12` 组 = `8` 边界 + `4` 随机，精确 `66.7% / 33.3%`）**：用于 **Stage 2A**、**Stage 2B Phase 1（边界打底）** 以及 **QEMU 异步浓缩子集**。
- **配方 II（`10` 组 = `6` 边界混合 + `4` 纯随机，精确 `60% / 40%`）**：用于 **Stage 2B Phase 2（随机长尾）**。

| 模板类别（自上而下首次命中） | 判定依据（模板库 + sidecar） | 配方 I（12 组 = 8 边界 + 4 随机） | 配方 II（10 组 = 6 边界 + 4 随机） |
| :--- | :--- | :--- | :--- |
| **A. 严格对齐访存** | `mem_class ∈ {atomic, exclusive, acq_rel, unknown}` | `4` `mem_aligned_boundary` + `2` 数据极值* + `2` `nzcv_sweep` + `4` `random` | `3` `mem_aligned_boundary` + `2` 数据极值* + `1` `nzcv_sweep` + `4` `random` |
| **B. 普通标量/SIMD 访存** | `mem_class ∈ {load, store, pair_load, pair_store, simd_ldst}` | `3` `mem_aligned_boundary` + `3` `mem_unaligned_boundary` + `2` 数据极值* + `4` `random` | `2` `mem_aligned_boundary` + `2` `mem_unaligned_boundary` + `2` 数据极值* + `4` `random` |
| **C. 非访存浮点 / SIMD** | `mem_class == none` 且（`uses_fp == true` 或含向量寄存器操作数） | `4` `fp_edge`（固定 RN/FZ=0）+ `4` `fpcr_sweep` + `4` `random` | `3` `fp_edge` + `3` `fpcr_sweep` + `4` `random` |
| **D. 读标志位整数** | `mem_class == none`、非 C 类、且读取 `NZCV`（如 `CSEL`/`ADC`/`SBC`/`CCMP` 等） | `4` `int_edge` + `4` `nzcv_sweep` + `4` `random` | `3` `int_edge` + `3` `nzcv_sweep` + `4` `random` |
| **E. 通用整数及其他** | 其余所有模板（**明确包含 `literal_load` 6 条与 `prefetch` 4 条**） | `6` `int_edge` + `2` `nzcv_sweep` + `4` `random` | `4` `int_edge` + `2` `nzcv_sweep` + `4` `random` |

*\*数据极值路由规则（不留歧义）*：
- **A 类**：若模板 `uses_fp == true`（如 `FPAtomicOp`），2 组数据极值用 `fp_edge`；否则用 `int_edge`（当前 1,113 池若无 `FPAtomicOp`，在报告中写明数量为 0）。
- **B 类**：若 `mem_class == "simd_ldst"` 或 `uses_fp == true` 或含向量寄存器操作数，2 组数据极值用 `fp_edge`（1 组 FP32/FP64 魔鬼值 + 1 组 SIMD 整数极值）；否则用 `int_edge`。
- **源操作数填充原则**：`int_edge` / `fp_edge` 画像中，**指令实际读取的源寄存器 100% 填入极值（或“极值 + 随机”对）**，其余无关寄存器填均匀随机值（顺带验证无关寄存器零污染）。

### 2.2 浮点与 `FPCR` 精确排期（C 类 100% 可核对）
- 主轨保持 `DN=1`（bit `[25]`）、`AH=0`（bit `[1]`）、`FIZ=0`（bit `[0]`）、异常使能位为 `0`。
- **配方 I 中 C 类 4 组 `fp_edge`（全用默认 `FPCR = 0x02000000`，即 `DN=1, FZ=0, RMode=RN`）**：
  1. `fp_edge_f64`（2 通道 FP64：`±0.0, ±Inf, min/max subnormal, min/max normal, ±1.0, .5/.25, qNaN, sNaN`）
  2. `fp_edge_f32`（4 通道 FP32 同类极值）
  3. `fp_edge_f16`（8 通道 FP16 同类极值）
  4. `fp_edge_simd_int`（8/16/32/64 位打包整数极值 `0, -1, INT_MIN, INT_MAX, 0x55/0xAA`）
- **配方 I 中 C 类 4 组 `fpcr_sweep`（均配 `fp_edge` 数据，按骨架序号轮换 F64/F32/F16 打包）**：
  5. `0x02400000`（`DN=1, FZ=0, RMode=RP`）
  6. `0x02800000`（`DN=1, FZ=0, RMode=RM`）
  7. `0x02C00000`（`DN=1, FZ=0, RMode=RZ`）
  8. **无 `FEAT_FP16` 的桶**（如含 `pi-4b-4` 的 `b_c3deb2a3`）：`0x03000000`（`DN=1, FZ=1, RMode=RN`）；
     **全员支持 `FEAT_FP16` 的桶**：第 1 个骨架用 `0x03080000`（`DN=1, FZ=1, FZ16=1, RMode=RN`，同时覆盖单/双精度 `FZ` 与半精度 `FZ16`），第 2 个骨架用 `0x02080000`（`DN=1, FZ=0, FZ16=1, RMode=RN`），确保 `RMode` 4 档、`FZ=1`、`FZ16=1` 全部独立可核对。
- **配方 II 中 C 类 3 组 `fpcr_sweep`**：按骨架游标循环轮换 `{0x02400000, 0x02800000, 0x02C00000, 0x03000000, 0x03400000, 0x03800000, 0x03C00000}`（全员支持 FP16 的桶额外加入 `0x02080000` 与 `0x03080000`）。

### 2.3 精准访存边界、SP 对齐红线与 `access_bytes == null` 处理
1. **沙箱安全区**：所有访存有效区间 `[ea_min, ea_max)` 必须严格落在 64KB 沙箱内 `[0x0100, 0xFF00]`（不碰上下护栏页）。
2. **SP 16 字节对齐红线（执行前后均强制）**：
   - 对于 `SP` 作基址、写回 `SP` 或 sidecar 标有 `sp_write_capable` 的模板：**执行前的初始 `SP` 与执行后的结果 `SP` 都必须满足 16 字节对齐（`% 16 == 0`）且位于 `[0x1000, 0xF000]`**。
   - 在 `mem_unaligned_boundary` 中**禁止选择 `SP` 作基址**（一律选 `X0–X30`）。
   - 对于 `sp_write_capable`（如 `ADD/SUB imm` 写 `SP`），若当前骨架的立即数导致写入后 `SP % 16 != 0`，生成器不得将目标寄存器设为 31 号（改为 `X0–X30`），不得生成后再看是否出 `SIGBUS`。
3. **`access_bytes == null`（当前活跃池中为 70 条 SIMD 多寄存器/`LDnR` 模板）**：
   - 优先按具体骨架的 `size`/`Q`/寄存器个数算出精确访问字节数；若仍无法唯一确定，统一采用保守安全包络 **`span = 64` 字节**（`LD4`/`ST4` 架构最大值），对齐按 **`align_bytes = 16`** 检查，确保 `[target_ea, target_ea + 64) ⊆ [0x0100, 0xFF00]`，并在报告里列出走了保守包络的模板数。
4. **反推基址与寻址模式适用规则**：
   - `align_bytes` 检查的是**有效访问地址 `target_ea`**（仅当基址为 `SP` 时额外要求 `base % 16 == 0`）。
   - 确定性候选边界点序列：`[0x4000, 0x8000, 0xC000, 0x8040, 0x4040]`（对应沙箱内 4KB/16KB 逻辑页边界与 64B 缓存行边界）。
     - `mem_aligned_boundary`：令 `target_ea = boundary - align_bytes`（紧贴边界前最后一个合法对齐位）或 `boundary`；
     - `mem_unaligned_boundary`（仅 B 类，避开 `SP` 基址）：令 `target_ea = boundary - k`，其中 `k ∈ {1, 2, 3}`（如 3 组分别取 `k=1, 2, 3`，保证访存跨过 64B 行或 4KB/16KB 页边界）。
   - 按寻址模式反推：
     - **普通立即数偏移 / 前索引 `[Xn, #imm]!`**：`base = target_ea - imm`，验证 `base` 与 `[target_ea, target_ea + span)` 均在安全区（前索引写回值即 `target_ea`）。
     - **后索引 `[Xn], #imm`**：有效访问发生在 `base`，故 `base = target_ea`，验证 `[target_ea, target_ea + span)` 且写回后的 `base + imm` 落在安全区（若基址为 `SP` 则 `imm % 16 == 0`）。
     - **寄存器变址 `[Xn, Xm/Wm, extend #shift]`**：将变址寄存器 `Rm` 固定设为受控小偏移（`{0, 8, -8, 16}`；非对齐 B 类可用 `{1, 2, 3}`），算出 `eff_offset = extend_shift(Rm)`，再反推 `base = target_ea - eff_offset`。
     - **`literal_load`（6 条）与 `prefetch`（4 条）**：不走 `mem_boundary`，已路由至 E 类（`prefetch` 仅需常规安全对齐基址）。
   - **确定性回退**：依次尝试上述 5 个候选边界点，若均因骨架偏移过大无法落入安全区，则确定性回退到安全区内最近合法点 `align_down(0x8000 - eff_offset, align_bytes)`（若仍越界则钳位至 `[0x1000, 0xE000]` 内首个满足对齐与范围的点，严禁随机乱选）。

---

## 3. 任务 5：差异按需回放与重复复核工具（`gen/replay_diffs.py`）

1. **`gen/diff_results.py` 增加 `--json-out <path>`**（保持现有 CLI 与 `diff.md` 完全兼容），输出每条分歧的 `case_id`、`template_uid`、签名分组、多数/少数派、白名单命中状态、风险标签（`has_decode_undef`/`has_constrained_unpredictable`/`has_impdef`）。
2. **`gen/replay_diffs.py` 实现**：
   - 输入：`cases.bin` + 配套 `cases_meta.jsonl` + `diff.json`（或 `--case-ids`）+ 参与机器列表（含本地 `qemu-aarch64@max`）。
   - 抽取差异用例生成迷你 `mini_cases.bin` 及 `mini_cases_meta.jsonl`；
   - 在全部参与机器上（走 `tar` 分发 + `pin_cpu` 绑核 + 本地 QEMU）以 `--mem sparse` 模式执行 **`--reps 5`**（可配置）；
   - 核对每台机器 `5/5` 结果是否逐字节一致（`5/5` 相同标 **`DETERMINISTIC`**，否则高亮标 **`FLAKY`**）；
   - 输出 `replay_report.md`：反汇编、环境元数据（`env_profile`、`fpcr`、`mem_base`、`target_ea`、`slot_type`、`seed`）、差异字段、**改动内存逐字节对比**、风险标签提示。
3. **强制工具自证**：临时构造 1 份篡改 1 bit（1 条寄存器 + 1 条沙箱内存字节）的 `results.bin` 副本，验证 `diff_results.py --json-out` + `replay_diffs.py` 能准确抓出 `case_id`、跑完 `5/5` 自稳并打印精确字节差异，测完清理临时文件。

---

## 4. 任务 6：两阶段单指令边界压测（`cross_campaigns/s2_boundary/`）

### 4.1 阶段 2A：小规模排噪试跑（必过红线，全部数字定死）
- **抽样规模**：覆盖全部 6 个动态桶共 **1,113 条**模板，每条模板固定抽：
  - `min(2, len(boundary))` 条 `boundary` 骨架（若 `len >= 2` 取第 `0` 条和最后一条，确定性）
  - `+ min(1, len(random))` 条 `random` 骨架（第 `0` 条）
  - × **配方 I 的 12 组环境（8 边界 + 4 随机）**。
  - **总用例上限 = `1,113 × 3 × 12 = 40,068` 条**（因纯寄存器模板只有 1 条骨架、小位宽无 random，实际约 2.5 万–3.8 万条）。
- **执行与对拍**：在全部 **8 台真机 + `qemu-aarch64@max`** 上以 `--mem none`、`n_reps=1` 跑完，立刻执行 `diff_results.py --json-out`。
- **必过红线**：
  - 所有未解释分歧一律走 `replay_diffs.py`（`--mem sparse`、`--reps 5`）复核定位；
  - 查清全部非 `UDF` 的 `SIGILL` 以及意外 `SIGBUS`/`SIGSEGV`：属生成器/地址引擎/sidecar 缺口的必须立即修好重跑 Stage 2A；
  - 新发现的合法架构差异或新 QEMU 缺陷，**不直接改动 `cross/whitelist.jsonl`**，先写入 `s2_boundary/whitelist_proposals.jsonl`（严格遵循 `rule_type` + `status` + `version_scope` + 两侧预期 + Arm/源码依据）。
  - 仅当 Stage 2A 达到 **0 条生成器引发的异常信号、100% 分歧已查明定性** 后，方可进入 Stage 2B。

### 4.2 阶段 2B：正式压测（总墙钟硬上限 45 分钟，或累计 4,000,000 条先到即停）
- **真机与 QEMU 彻底解耦**：
  1. **QEMU 异步浓缩子集（独立执行，不拖慢真机）**：
     - 覆盖全部 1,113 条模板，每条取 **`min(2, len(boundary))` 条 `boundary` 骨架 × 配方 I 的 12 组环境**（总上限 **`1,113 × 2 × 12 = 26,712` 条**，与 Stage 2A 的 boundary 子集口径完全一致；若有 `|S_real| == 1` 桶则全量跑 QEMU）。在后台独立运行并与对应真机结果比对。
  2. **8 台真机互拍（覆盖全部 6 个桶，`|S_real| >= 2`）**：
     - **Phase 1（固定边界全量打底）**：
       - 跑完每条模板的**全部 `boundary` 骨架**（单模板 $\le 64$ 条）× **配方 I 的 12 组环境（8 边界 + 4 随机）**。
       - 理论绝对上限 `1,113 × 64 × 12 = 854,784` 条（实际预计 20 万–50 万条，必然远小于 400 万条上限）；按桶切分成每个文件 **`<= 50,000` 条**的批次执行。
     - **Phase 2（随机骨架轮转长尾，精确轮转规则）**：
       - 采用**按轮（round）推进**，每轮覆盖全部 6 个桶，每条模板固定生成 **`K = 5` 条骨架 × 配方 II 的 `10` 组环境（6 边界 + 4 随机） = `50` 条用例**；
       - 单轮全机队总规模 = **`1,113 × 50 = 55,650` 条**（最大桶 `b_c3deb2a3` 为 `708 × 50 = 35,400` 条，单文件仅 ~31 MB，确保 `pi-4b-4` 5.9 GB 空间绝对充裕）。
       - **精确轮转伪代码（必须按此实现并持久化 `s2_boundary/state.json`）**：
         ```python
         # 每条模板 t 维护独立单调递增游标 cursor[t.uid]（初值 0，跨轮持久化）
         for round_id in itertools.count(0):
             if elapsed_seconds() >= 45 * 60 or total_real_cases >= 4_000_000:
                 break
             for bucket in buckets:
                 cases, metas = [], []
                 for t in bucket.templates:
                     pool = t.random_skeletons if len(t.random_skeletons) > 0 else t.boundary_skeletons
                     for j in range(5):  # K = 5 skeletons per template per round
                         cur = cursor[t.uid]
                         skel = pool[cur % len(pool)]  # 200 条用完后自动回绕，epoch = cur // len(pool)
                         cursor[t.uid] = cur + 1
                         for env_idx in range(10):  # 配方 II: 6 boundary + 4 random
                             # 种子含完整单调 cur，确保回绕后寄存器分配与环境取值全部刷新、不重复
                             seed = sha256_u64(base_seed, "phase2", round_id, t.uid, cur, env_idx)
                             ir = instantiate_case(t, skel, env_idx, seed)
                             cases.append(pack_ir(ir))
                             metas.append(meta_record(batch_id, round_id, "phase2", bucket.id, len(cases)-1, ir, cur, seed))
                 run_and_diff_and_cleanup(bucket, cases, metas)
             save_state_json(cursor, round_id, total_real_cases)
         ```
       - 若预算（45 分钟或 400 万条）在 Phase 1 意外先到，则在当前批次结束处平稳停止并记录 `stopped_in_phase` 和剩余游标。

### 4.3 元数据对齐、流式删盘与熔断规则（严守执行）
1. **严格 1:1 元数据**：每批同时生成 `cases.bin` 和 `cases_meta.jsonl`（第 `i` 行严格对应 `case_id == i`），字段含：`batch_id, round_id, phase, bucket_id, case_id, uid, skeleton_word, slot_type, skeleton_cursor, seed, env_profile, fpcr, mem_base, target_ea`。
2. **流式删盘（本地 + 8 台远端同步清）**：
   - 常规批次一律 `--mem none`、`n_reps=1`；
   - 每批跑完立刻执行 `diff_results.py --json-out`：
     - **0 未解释分歧**：只向 `s2_boundary/batch_log.jsonl` 追加一行统计，**立即删除本地和全部远端目标机上本批的 `cases.bin`、`cases_meta.jsonl`、`results.bin`**；
     - **有未解释分歧**：先仅抽取分歧的 `case_id` 对应二进制记录与元数据永久存至 `s2_boundary/diffs/<batch_id>/`，立刻对该子集跑 `replay_diffs.py --mem sparse --reps 5` 生成 `replay_report.md`，完成后再删掉本批剩余原始大文件。
3. **硬熔断规则**：任意单桶单批出现 **`> 20` 条未解释分歧**（不论是否同模式），立即终止后续批次，保留该批现场和 `replay_report.md` 汇报定位。

---

## 5. 交付物与收尾验收

完成后将完整实验汇总追加写入 `s2_boundary/report.md`（补齐第 3、4、5 节留白）并汇报：
1. **骨架池摘要**：`manifest.json` 关键指标（1,113 模板三类分布、`boundary`/`random` 总数、耦合位域处理说明、`underfilled_templates`、0 骨架告警、`llvm-mc` 拒绝数、耗时与体积）。
2. **`replay_diffs.py` 1-bit 篡改自证结果**（寄存器 + 内存各 1 条，验证后已删临时文件）。
3. **Stage 2A & 2B 实验总表**：
   - 各桶累计用例数、Phase 1/Phase 2 完成轮数与总耗时、各机实测吞吐（cases/s，对比 `A720` vs `A520`）、QEMU 浓缩子集规模与耗时；
   - 按 A/B/C/D/E 五类路由、6 类画像及 `FPCR` 各档（含 `RMode` 4 档、`FZ=1`、`FZ16=1`）触发统计；走保守 64B 包络的 SIMD 模板数及 A 类 `FPAtomicOp` 数量；
   - 异常与差异结论：非 `UDF` `SIGILL`、意外 `SIGBUS`/`SIGSEGV` 数；白名单命中数；`s2_boundary/whitelist_proposals.jsonl` 逐条摘要；以及任何**未解释的确定性或偶发分歧**（附 `replay_report.md` 摘录）。
4. **收尾与磁盘复核**：`cross_frozen.sha256` 116/116 通过；`cross/whitelist.jsonl` 未被擅改；本地及 8 台远端目标机大体积批次文件已清空（附 `df -h`，特别核对 `pi-4b-4`）；临时 `ssh-agent` 已关闭，各机 `/tmp` 无残留。





Deepseek的补充说明：负责执行的人或者AI/agent看着来
我读了 [任务六（2）.md](</home/asus/桌面/毕设——ARM模糊测试/ARM功能性模糊测试，任务六（2）.md>).

**总体结论：这版比原来清楚多了，任务 3–6 基本可以执行，我同意发。** 之前的几个关键点已经补上：

- Stage 2A 改为 `min(2,boundary) + min(1,random)` × 12 组环境，不再是一个模糊范围；上限 40,068，实际由骨架池决定，规则明确。
- 环境配方 I（8/4，12 组）和 II（6/4，10 组）分开，60/40 终于有明确落点。
- 2B 的 50k/批、45 分钟或 400 万、20 条熔断、K=5、游标、种子、state.json、元数据和删盘规则都写清楚了。
- SP 写回、`access_bytes == null`、literal/prefetch、确定性回退都补上了。
- A520/A720 的“EL0 可见能力一致，不是硬件完全相同”写对了。
- MTE 25 条继续挂起、不进本轮、A720/A520 MTE 证据基线都保留。
- A520 加入后 8 台真机、6 个动态桶、37 条 A720 独有变 A720+A520+QEMU、QEMU 子集 26,712 条，这些数字自洽。
- 旧基线、白名单、MTE 证据、all7_smoke 都列为冻结/不改，没有越界。

## 仍然建议补的 4 个点

### 1. D 类“读取 NZCV”目前没有可用的判定字段（这个要修）

任务 4 的路由表里，D 类判定条件是：

> `mem_class == none` 且“读取 NZCV”，如 `CSEL`、`ADC`、`SBC`、`CCMP`

但目前：

- `data/instruction_semantics_v1.jsonl` 没有 `reads_nzcv` 这类字段；
- 模板库 `semantics` 里只有 `touches_flags`，而 `CSEL`、`ADC` 的 `touches_flags` 都是 false；
- 当前 `state_note` 对 `CSEL`、`ADC` 也是空。

所以按现有字段，“读取 NZCV”无法稳定判定；执行者要么自己猜，要么把这些模板全归到 E 类，丢掉 `nzcv_sweep`。

建议二选一：

- 在 sidecar 增加 `reads_nzcv` 字段，由 XML/条件码/语义生成，重建 sidecar；
- 或者明确一份基于 `group_path`/助记符的确定性分类表，并在报告中说明。

否则 D 类的环境配方无法实现。这个不需要重跑旧测试，但要在任务 4 前解决。

### 2. 2B 的 45 分钟 / 400 万硬上限只在每轮开头检查，会超出

伪代码是：

```python
for round_id in itertools.count(0):
    if elapsed_seconds() >= 45 * 60 or total_real_cases >= 4_000_000:
        break
    for bucket in buckets:
        ...
```

检查点在 `round` 开头。一个 Phase 2 轮次有 55,650 条，可能超过 4M 约 55,650 条，也可能超过 45 分钟一整个轮次，和“硬上限/先到即停”不一致。

建议：

- 在每个 bucket/每个 batch 开始前检查时间和累计数；
- 达到上限时在当前 batch 结束处停；
- 每个 bucket 后保存 `cursor`、`total_real_cases`、`round_id`、`phase`；
- 这样中途停止也能准确续跑，不会重跑或漏跑。

另外建议写清：“45 分钟、400 万条”是 8 台真机侧的上限，QEMU 异步子集不计入，避免歧义。

### 3. “k=1,2,3 保证跨过边界”对 1/2/3 字节访问不成立

任务 4 的 B 类非对齐访存写：

> `target_ea = boundary - k`，`k ∈ {1,2,3}`，保证访存跨过 64B 行或 4KB/16KB 页边界。

但：

- `access_bytes = 1` 时，`boundary - 1` 访问不跨过边界；
- `access_bytes = 2` 时，`k=2,3` 不跨边界；
- `access_bytes = 3` 时，`k=3` 不跨边界；
- 只有 `k < access_bytes` 才真正跨过。

建议改成：

- 根据骨架的 `access_bytes` 选 `k`，要求 `1 ≤ k < access_bytes`；
- 1 字节访问明确“只测非对齐，不保证跨边界”；
- 如果目标是跨边界优先，就先筛选 `access_bytes >= 4` 的模板，或在报告中区分两类。

这是一个小的正确性缺口；不修会看到“标称跨边界”但实际没跨的样本。

### 4. C 类全 FP16 桶的 FPCR 映射还不完全明确

任务 4 里 C 类 Recipe I 只有 4 组 `fpcr_sweep`（RP、RM、RZ、FZ 组），但全 FP16 桶的第 8 组写了：

> 第 1 个骨架用 `0x03080000`，第 2 个骨架用 `0x02080000`。

这里没定义：

- “第 1 个和第 2 个骨架”是指 Stage 2A 的 boundary 骨架序号，还是 Phase 1 的全部 boundary 骨架序号；
- 同一模板有 3 个及以上骨架时，第 3 个骨架用哪一个 FPCR；
- 4 个 `fpcr_sweep` 槽位和这两个变体怎么一一对应；
- 全 FP16 桶里是否有 `FZ=1, FZ16=0` 的独立档；如果没有，“FZ=1、FZ16=1 独立可核对”就不能完全成立。

建议改成按骨架序号循环的明确表，或把第 8 组拆成两个确定的 FPCR 槽位；如果确实只需要跨桶总体覆盖，就在报告中说明“全 FP16 桶不单独提供 FZ=1/FZ16=0”。

## 建议顺手确认的两点

- **B 类 `simd_ldst` 的 FP 数据极值**：现在 B 类 `fp_edge` 是“1 组 FP32/FP64 + 1 组 SIMD 整数极值”，没有 FP16 包。如果 202 条 `simd_ldst` 里有 FP16 访存，会少掉 FP16 数据边界；可以先在骨架/模板统计里确认，没有就写“0 条”。
- **`uses_fp` 的来源**：任务 4 使用了 `uses_fp`，但 sidecar 里主要字段没有这句话；实现时要明确从模板库 `uses_fp_simd` 还是侧表推导，别出现两套口径。

## 结论

- **这版可以发，但建议把第 1、2 项先改掉，第 3、4 项写清楚后再发。**
- 第 1 项不加 `reads_nzcv`，任务 4 的 D 类环境就落不了地；
- 第 2 项不改，2B 的“硬上限”约束不成立；
- 第 3、4 项是覆盖精度问题，不修不会导致系统错误，但会让实验报告的解释不严谨。

不需要再重写整套任务书；以上都是小补丁。旧基线、MTE、A520、白名单等这版已经处理正确，不需要重来。