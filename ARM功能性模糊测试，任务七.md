# 步骤 3（M2-a）任务书：多指令依赖链生成器、序列级校验与 3A 小规模排噪

## 0. 运行前提、本轮口径与边界

### 0.1 运行前提
- **SSH 凭据**：仓库不含私钥；执行任务 0 的远端 `df` 核查与 Stage 3A 远端运行前，需由用户提供 8 台真机的 SSH 凭据 / 解锁 `ssh-agent`。凭据未就绪前，可先完成本地只读预检、代码实现、单元测试及本地生成/QEMU 侧验证。

### 0.2 既有基线与本轮关键口径（略去机队常规信息）
- **鲲鹏 920 规范修订差异（已定口径）**：
  - 完整 UID：`A64/simd_dp/float2int/FJCVTZS_32D_float2int`（实测与 `2017-12` 版规范一致，与现行 `2026-06`/`2026-09` 版不一致）；
  - **用户已拍板不进白名单，也不从多指令池排除**，继续参与测试，仅在元数据与分歧汇总中用 `contains_kp920_watch` 标注；
  - 步骤 2 的白名单提案文件实际路径为 `s2_boundary/whitelist_proposals.jsonl.parked`。
- **多指令白名单策略（Stage 3A 定死）**：
  - **Stage 3A 不套用现有单指令 `cross/whitelist.jsonl`**（因多指令下 `pc_offset` 不再固定为 0，且本轮已排除 `UDF`、`exclusive`、非对齐严格访存及护栏跨页，旧 5 条规则本就不应触发）；
  - Stage 3A 中出现的所有跨机分歧一律按“未解释分歧”归类分析（拆分为含 `KP920_WATCH` 的鲲鹏 920 级联分歧 vs 其他新分歧），避免旧单指令规则误盖或错配。
- **冻结区（零改动）**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`（收尾用 `machines/cross_frozen.sha256` 复核 116/116）、`cross/whitelist.jsonl`、`cross_campaigns/all7_smoke/`、`s2_boundary/`（只读复用其骨架池）。
- **产出目录**：新代码写入 `gen/` 和 `tests/`；新数据与报告写入 `el0_mvp/m2_chain/` 和 `el0_mvp/cross_campaigns/m2_chain_3a/`。

### 0.3 本轮只做 M2-a（3 件事）与严禁越界项
- **只做**：
  1. 在 `gen/insn_utils.py` 中扩展序列级校验 `check_seq` 与多指令中间表示/打包 `build_seq_ir` / `pack_seq_ir`（保持单指令 API 与单测 100% 兼容）；
  2. 实现零 `llvm-mc` 的多指令依赖链生成器 `gen/gen_chain.py`（4 种模式：`general_dep`、`stlf_chain`、`flag_chain`、`cross_domain_chain`，每条依赖链配固定 8 组环境）；
  3. 在 8 台真机 + QEMU 上执行 **Stage 3A 小规模排噪与健康度验收**（2,000 条依赖链 × 8 组环境 = **16,000 条**用例），核验完整执行率、依赖密度、各机与 QEMU 多指令吞吐，并对分歧走 `replay_diffs.py` 定位。
- **不做**：Stage 3B 大规模放量与流式删盘（留 M2-b）、同机 `P/Q` 屏障自差分（留 M2-b）、M3 变异算子与覆盖率反馈种子池、放行 `pauth`/`mte`/SVE/SME/`pass_partial`/分支/系统指令、审计轨。

---

## 1. 任务 0：只读预检与兼容核查（动手前必做）

1. 读取 `s2_boundary/report.md`（**只看第 1–8 节，不要引用第 8 节之后的旧转录**）、`s2_boundary/skeleton_pool/manifest.json`（及骨架池文件格式）和 `s2_boundary/whitelist_proposals.jsonl.parked`：
   - 确认骨架池加载方式；核对步骤 2 是否新暴露了需要 `check_seq` 遵守的对齐、偏移或 `FPCR` 约束。
   - `KP920_WATCH_UIDS` 直接固定为 `{"A64/simd_dp/float2int/FJCVTZS_32D_float2int"}`（不必从 report 查 UID）。
2. 只读检查 `runner/runner_el0.c`：核实代码页映射大小（如 4096 字节）以及 `code[0]` 在代码页内的实际起始偏移（当前实际应为 **`8`**，核对后作为实参显式传入 `check_seq`）。
3. 只读检查 `gen/diff_results.py` 和 `gen/replay_diffs.py`：
   - 核实两者对多指令 `cases_meta.jsonl`（含 `uids` 列表）及 Stage 3A **不套用旧白名单**模式（如支持 `--no-whitelist` 或传入空路径）的兼容性；
   - 若需兼容改造，仅做最小向后兼容改动，并执行以下回归命令确认不破坏旧功能：
     - 默认回归（必跑，期望 69 项：68 通过、1 跳过）：`python3 tests/test_whitelist.py`
     - 完整回归（若本地具备临时 `cortex-a76` 结果则选跑，期望 70/70 通过）：`python3 tests/test_whitelist.py --qemu-a76-result <path>`
4. 复核 `machines/cross_frozen.sha256`（116/116）；待 SSH 凭据就绪后运行 `df -h` 核对本机与 8 台目标机磁盘余量（重点关注 `pi-4b-4`）。

---

## 2. 任务 1：多指令过滤、双池机制与 `check_seq`（扩展 `gen/insn_utils.py`）

### 2.1 多指令主轨的模板过滤规则（只用于多指令，不改单指令）
在步骤 2 的 1,113 条活跃骨架池基础上，多指令主轨仅额外过滤掉以下 **2 类**（其余全部保留，**包括 `FJCVTZS_32D_float2int`**）：
1. **`UDF` 模板**：放在序列中段会立即 `SIGILL` 截断后续指令。
2. **`mem_class == "exclusive"`（`LDXR`/`STXR` 独占族，24 条）**：多指令中前序 `LDXR` 置位监视器后，后续 `STXR` 受 `IMPDEF` 独占监视器粒度（ERG，16B–2KB）、中间访存或时钟中断影响，易产生跨机假阳性。

### 2.2 桶内双池机制与活跃模板覆盖规则
对任意动态哈希桶 $B$（成员集合 $S(B)$）：
- **`exclusive_pool(B)`**：支持集合恰好等于 $S(B)$ 的有效模板（已排除 2.1 两类）。
- **`common_pool(B)`**：被 $S(B)$ 内所有成员共同支持的有效模板交集（已排除 2.1 两类）。
- **锚点硬约束与洗牌轮询覆盖**：
  - 桶 $B$ 生成的每条依赖链必须包含来自 `exclusive_pool(B)` 的锚点指令（`general_dep` 至少 **2 条**；`stlf_chain` / `flag_chain` / `cross_domain_chain` 至少 **1 条**），其余槽位从 `common_pool(B)` 抽取。
  - **覆盖要求**：不要求覆盖已排除的 `UDF` 和 24 条 `exclusive`（不要求 1,113 全集）；对**多指令有效活跃池**（1,113 减去上述两类），各桶按**洗牌轮询（shuffled round-robin）**顺序从 `exclusive_pool(B)` 抽取锚点，目标是有效活跃池 **100%** 至少出现 1 次（验收红线 **$\ge 99\%$**；若存在极个别受规则限制未选中的模板，不硬塞，在报告中列出 `uncovered_active_templates` 及原因）。

### 2.3 寄存器角色硬隔离与 `check_seq`（写入 `gen/insn_utils.py`）
保持原有单指令 API（`build_ir` / `pack_ir` / `check_insn`）100% 向后兼容，新增以下纯函数并在 `tests/test_insn_utils.py` 补齐单测：

1. **每条依赖链的寄存器分区（硬规则，严禁隐式冲突）**：
   - `SP`（寄存器 31 作栈指针时）：**全程只读锁定**（初始 `SP = sandbox + 0xC000`，16B 对齐；禁止任何指令写 `SP`，禁止以 `SP` 作非对齐基址）。
   - `base_regs`（**2 个**，从 `X0–X29` 随机抽取且互异）：**全程只读锁定**，用作访存基址。禁止任何指令写入（含 ALU `Rd`、`LDP` 的 `Rt2`、`CASP` 的隐含配对 `Reg+1`、前/后索引回写 `Rn`）。
   - `idx_reg`（**1 个**，从剩余 `X0–X29` 随机抽取）：**全程只读锁定**，专供寄存器变址访存 `[Xn, Xm/Wm, extend #shift]`，初值固定为受控小偏移（`{0, 8, -8, 16}`；仅当该链不含严格对齐变址访存时可取 `{1, 2, 3}`）。
   - `wb_regs`（**最多 2 个**，从剩余 `X0–X29` 按需分配）：专供前索引 `[Xn, #imm]!` 或后索引 `[Xn], #imm` 回写访存。每条回写指令独占 1 个新鲜 `wb_reg`（此前步骤禁止写入，初值直接指向沙箱安全区，执行完该步后禁止被后续访存复用作基址）。
   - `hot_x`（**4 个**，剩余 `X0–X29` 抽取，与上述集合两两不交）、`hot_v`（**4 个**，`V0–V31` 抽取）：热依赖池。
   - 偶寄存器对（如 `CASP` 需 `(2k, 2k+1)`）：在 `X0–X28` 中选不与 `base_regs`/`idx_reg`/`wb_regs` 重叠的偶对（优先至少半对落入 `hot_x`）。

2. **`check_seq(seq_ir, templates_by_uid, semantics_by_uid, *, code_page_size=4096, code_base_offset)`（纯函数，返回 `(ok: bool, errors: list[str])`）**：
   - **`code_base_offset` 为必传关键字参数（禁止设默认 `0`）**，调用方必须传入任务 0 从 `runner_el0.c` 核实的实际值（当前为 `8`）。
   - 逐项校验以下 8 条不变量，任一不满足直接判失败：
     1. 长度 `1 <= len(seq_ir["steps"]) <= 16`；
     2. 每步均通过 `check_insn(tpl, word, sem, policy="main")`；
     3. 全序列不含 `UDF`、不含 `mem_class == "exclusive"`、不含 `suspend_group is not None`；
     4. 任意步骤的全部写入寄存器集合（含显式 `W`/`RW` 位域、`LDP`/`LDNP` 第二目标、`CASP` 隐含 `+1` 寄存器、前/后索引回写 `Rn`）与 `base_regs ∪ {idx_reg} ∪ {SP}` 交集为空；
     5. 每个 `wb_reg` 在其所属步骤之前不被写入，所属步骤之后不再作为访存基址或变址使用；
     6. **每条访存指令的静态地址与对齐安全**：
        - `span = sem["access_bytes"]`（若为 `None`，先按具体骨架 `size`/`Q` 精确计算；仍无法确定则取保守包络 **`span = 64`** 字节）；
        - 有效区间 `[ea, ea + span)`（前/后索引还须校验写回后地址）严格落在沙箱安全区 **`[0x0100, 0xFF00]`** 内；
        - 若 `sem["align_strict"] == True`（或走保守 `span=64` 包络），强制 **`ea % align_bytes == 0`**（保守包络按 `16` 字节对齐）；
     7. **`literal_load`（PC 相对加载）安全检查**：第 `k` 步（`0 <= k < L`）的目标偏移 `pc_target = code_base_offset + 4 * k + pc_imm` 必须满足 **`0 <= pc_target` 且 `pc_target + access_bytes <= code_page_size`**；
     8. 初始 `SP` 满足 `SP % 16 == 0` 且位于沙箱 `[0x1000, 0xF000]`。

3. **`build_seq_ir(...)` 与 `pack_seq_ir(seq_ir, pack_testcase_fn, *, code_page_size=4096, code_base_offset)`**：
   - 打包前强制调用 `check_seq`；`pack_seq_ir` 将 `final_word` 列表打包进 888 字节 `TestCase`（`code[0..L-1]` 填指令，`code[L] = 0xD4200000` `BRK #0`）。

---

## 3. 任务 2：受控多指令依赖链生成器（`gen/gen_chain.py`）

全程**只读离线骨架池 + 内存分类索引 + `encode_with_regs`**，**严禁在生成热路径调用 `llvm-mc`**。默认全局随机种子 **`--seed 20261225`**（可命令行覆盖）。

### 3.1 启动期模板分类索引（按 `common_pool(B)` 构建）
- `slow_ops`：高延迟指令（`FDIV`/`FSQRT`/`SDIV`/`UDIV`/`MUL`/`MADD`/`MSUB`/非严格访存/加密哈希等）；
- `ord_stores`：**严格仅收单寄存器、立即数偏移、非回写、非寄存器变址的普通写指令**（`mem_class == "store"` 且 `real_is_store == True` 且 `align_strict == False` 且 `access_bytes is not None`；**明确排除 `pair_store` 和 `simd_ldst`**，避免多寄存器/变宽/无立即数偏移破坏 STLF 偏移计算）；
- `ord_loads`：**严格仅收单寄存器、立即数偏移、非回写、非寄存器变址的普通读指令**（`mem_class == "load"` 且 `real_is_load == True` 且 `align_strict == False` 且 `access_bytes is not None`；**明确排除 `pair_load` 和 `simd_ldst`**）；
- `flag_set`：写入 `NZCV` 的模板（`ADDS`/`SUBS`/`ANDS`/`BICS`/`CMP`/`CMN`/`FCMP`/`FCCMP`/`CCMP`/`CCMN`/`ADCS`/`SBCS` 等）；
- `flag_use`：读取 `NZCV` 的模板（`CSEL`/`CSINC`/`CSINV`/`CSNEG`/`ADC`/`SBC`/`CCMP`/`CCMN`/`FCCMP`/`FCSEL` 等）；
- `gp_to_v`（读 GP 写 V，如 `FMOV`/`INS`/`DUP`/`SCVTF`/`UCVTF`）与 `v_to_gp`（读 V 写 GP，如 `FMOV`/`UMOV`/`SMOV`/`FCVT*`/`FJCVTZS`）；
- `int_alu`（纯 GP 算术逻辑）与 `fp_simd`（纯 V 浮点/向量运算）。

### 3.2 四种固定模式（配比与算法定死）
桶内按以下 **4 种模式**依次生成：

1. **`general_dep`（占 50%）**，长度 `L` 均匀抽自 **`[6, 16]`**：
   - 先定 **2 个**步序位置放 `exclusive_pool(B)` 锚点（轮询抽取），前半段（`step < L // 2`）强制含至少 **1 条** `slow_ops`（若桶内存在）。
   - 维护 `recent_writes_x` / `recent_writes_v`；选骨架按 `70% boundary / 30% random`（无 `random` 则取 `boundary`）。
   - 读操作数（`R`）：**45%** 近距 RAW（距 1–2 步）、**30%** 跨距 RAW（距 3–6 步）、**15%** 热池、**10%** 冷寄存器或 `XZR`/`WZR`。
   - 写操作数（`W`，硬排除 `base_regs`/`idx_reg`/`wb_regs`/`SP`）：**75%** 热池（其中 **25%** 优先选 `recent_writes` 已有寄存器造 WAW）、**25%** 冷可写寄存器。
   - 回写访存每条链最多 2 条，单步经 `encode_with_regs` + `check_insn(policy="main")` 校验，失败重试最多 8 次。

2. **`stlf_chain`（占 25%）**，长度 `L` 均匀抽自 **`[4, 8]`**：
   - **步 0（50% 概率）**：1 条 `int_alu` 写入 `reg_val`（`hot_x` 中）；
   - **Store 步**：从 `ord_stores`（单寄存器、立即数偏移、非回写、非变址）抽 1 条写入 `ea_store`（宽 `w_s`、立即数 `imm_s`）；
   - **中间间隔（`0–2` 条）**：从 `common_pool(B)` 抽非访存指令（优先放 `exclusive_pool(B)` 锚点）；
   - **Load 步**：从 `ord_loads`（单寄存器、立即数偏移、非回写、非变址）抽 1 条（宽 `w_l`、立即数 `imm_l`），按以下占比设 `delta = ea_load - ea_store`：
     - **40% 精确重合**：`delta = 0`，优先 `w_l == w_s`；
     - **30% 子宽包含**：`w_l < w_s`（若无则任意），`delta ∈ [0, max(0, w_s - w_l)]`；
     - **30% 部分重叠/跨界**：`delta ∈ {-2, -1, +1, +2, +3}` 且保证 `[ea_load, ea_load + w_l)` 与 `[ea_store, ea_store + w_s)` 至少 1 字节交集且互不包含。
     - **零 `llvm-mc` 偏移实现**：**70% 双基址别名**（`base_0` 写、`base_1` 读，`init_x[base_0] = ea_store - imm_s`、`init_x[base_1] = (ea_store + delta) - imm_l`）；**30% 同基址直连**（共用 `base_0`，抽 `imm_l - imm_s == delta` 的骨架，匹配不到则回退双基址并计入统计）。
   - **消费步（剩余 `1–3` 条）**：消费 `reg_ld`（若此前未放 `exclusive_pool(B)` 锚点，在此处放 1 条并尽量连入依赖图）。

3. **`flag_chain`（占 12.5%）**，长度 `L` 均匀抽自 **`[4, 10]`**：
   - 交替排布 `flag_set` → `0–2` 条不改 `NZCV` 的普通指令（或 20% 插入第 2 条 `flag_set` 测标志位 WAW）→ `flag_use`，保证每条链至少 **2 条 `flag_set → flag_use` 边**，且至少含 **1 条 `exclusive_pool(B)` 锚点**。

4. **`cross_domain_chain`（占 12.5%）**，长度 `L` 均匀抽自 **`[4, 10]`**：
   - 构造 GP ↔ V 往返：`int_alu`（写 `x_a`）→ `gp_to_v`（读 `x_a` 写 `v_a`）→ `1–3` 条 `fp_simd`（消费 `v_a` 写 `v_b`，优先嵌入 `exclusive_pool(B)` 锚点）→ `v_to_gp`（读 `v_b` 写 `x_b`）→ `int_alu`（消费 `x_b`）；长度允许时再往返一轮。

### 3.3 依赖链与 8 组环境的关系、编号与校验规则（全部写死）
- **1 链 × 8 环 = 8 个独立 `seq_ir`**：
  - 每条依赖链（1 个 `seq_id`）确定一套固定的 `steps`（指令编码序列与寄存器连线）；随后将该链与下方 **8 组**环境（`env_idx = 0..7`）逐一绑定，产出 **8 个完整的 `seq_ir` 实例**（对应 8 条 `TestCase`）。
  - **每组环境生成的完整 `seq_ir` 都必须独立通过 `check_seq(..., code_base_offset=8)`**（因为不同 `env_idx` 会改变 `ea_anchor`、`base_regs`/`idx_reg`/`wb_regs` 初值，必须在绑定环境后逐一静态核验地址安全与对齐；若某 `env_idx` 校验失败则按确定性回退锚点至安全区最近合法点并重验，绝不放行未过 `check_seq` 的用例）。
- **编号与排序规则**：
  - 桶内 `seq_id` 从 `0` 到 `N_bucket - 1` 连续编号，严格按固定模式顺序排布：`general_dep` → `stlf_chain` → `flag_chain` → `cross_domain_chain`；
  - 桶内 `case_id` 严格按 **`case_id = seq_id * 8 + env_idx`**（`env_idx ∈ 0..7`）升序写入 `cases.bin` 和 `cases_meta.jsonl`；
  - 每条用例的派生种子由 `sha256_u64(base_seed, bucket_id, seq_id, env_idx)` 确定性生成。
- **固定 8 组环境（复用 `gen/env_profiles.py`，5 边界 + 3 随机）**：
  - **Env 0（整数极值）**：`hot_x` 与冷读取 GP 填 `int_edge`，`V` 随机，`FPCR = 0x02000000`，`ea_anchor = 0x8000`；
  - **Env 1（浮点四通道极值）**：`hot_v` 偶数槽按 FP64/FP32、奇数槽按 FP16/SIMD 整数极值打包，`FPCR = 0x02000000`，`ea_anchor = 0x8000`；
  - **Env 2（`FPCR` 舍入模式轮换）**：沿用 Env 1 浮点极值，`FPCR` 按 `seq_id % 3` 轮换 `{0x02400000 (RP), 0x02800000 (RM), 0x02C00000 (RZ)}`；
  - **Env 3（`FPCR.FZ` / `FZ16` 轮换）**：沿用 Env 1 浮点极值；在含 `pi-4b-4` 的桶（`b_c3deb2a3`）固定 `0x03000000`（`FZ=1, RN`）；在全员支持 `FEAT_FP16` 的其余 5 个桶按 `seq_id % 2` 交替 `0x03080000`（`FZ=1, FZ16=1`）和 `0x02080000`（`FZ=0, FZ16=1`）；
  - **Env 4（缓存行/页边界 + `NZCV` 扫频）**：`ea_anchor` 按 `seq_id % 5` 轮换 `{0x4000, 0x8000, 0xC000, 0x8040, 0x4040}`（STLF 将 `ea_store` 锚到 `boundary - (seq_id % 4)` 使其跨 64B 行或 4KB/16KB 页边界；严格对齐访存对齐到 `boundary - align_bytes`），`NZCV` 按 `seq_id % 16` 覆盖全 16 档，GP/V 混填极值；
  - **Env 5、6、7（3 组纯随机对照）**：除受保护的 `base_regs`/`idx_reg`/`wb_regs`/`SP` 外，其余 GP/V、`mem_seed`、`NZCV` 均匀随机，`FPCR = 0x02000000`，`ea_anchor` 取 `[0x2000, 0xE000]` 内随机对齐点（STLF 保持精确 `delta` 不变）。

---

## 4. 任务 3：Stage 3A 小规模排噪与健康度验收（`cross_campaigns/m2_chain_3a/`）

### 4.1 固定分桶配额（合计 2,000 条依赖链 × 8 环境 = 16,000 条用例）
| 桶名 | 成员数 | 独占模板数 | 依赖链数 (`seq_id`) | 用例数 (`case_id`) | 4 模式配额（`general_dep` / `stlf_chain` / `flag_chain` / `cross_domain_chain`） |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `b_c3deb2a3` | 9 | 708 | **800** (`0..799`) | 6,400 (`0..6399`) | 400 / 200 / 100 / 100 |
| `b_ea0a20ce` | 8 | 338 | **500** (`0..499`) | 4,000 (`0..3999`) | 250 / 125 / 63 / 62 |
| `b_e7d9a61e` | 6 | 4 | **100** (`0..99`) | 800 (`0..799`) | 50 / 25 / 13 / 12 |
| `b_d1f70ac4` | 5 | 9 | **120** (`0..119`) | 960 (`0..959`) | 60 / 30 / 15 / 15 |
| `b_01a18228` | 4 | 17 | **180** (`0..179`) | 1,440 (`0..1439`) | 90 / 45 / 23 / 22 |
| `b_e7526744` | 3 | 37 | **300** (`0..299`) | 2,400 (`0..2399`) | 150 / 75 / 38 / 37 |
| **合计** | — | **1,113** | **2,000** | **16,000** | **1,000 / 500 / 251 / 249** |

### 4.2 元数据格式（严格 1:1 对齐 `cases.bin`）
每桶输出 `cases.bin` + `cases_meta.jsonl`（第 `i` 行严格对应 `case_id == i`），每行含：
`campaign_id, bucket_id, case_id, seq_id, mode, env_idx, env_profile, fpcr, seed, insn_count, uids, words, slot_types, anchor_indices, reg_roles, dep_stats, stlf_info, contains_kp920_watch`。

### 4.3 执行、无白名单对拍与闭环修复
1. **同步执行**：8 台真机（`run_buckets.py`，`tar` + `pin_cpu`）与本地 `qemu-aarch64@max`（`run_qemu.sh --dir`）均以 `--mem none, n_reps=1` 跑完全部 6 个桶，完整保留 3A 现场不删盘（总计仅约 15 MB）。
2. **无白名单对拍**：对 6 个桶执行 `diff_results.py --json-out` 且**明确不套用 `cross/whitelist.jsonl`**。
   - 将所有分歧按两类拆分统计：
     - **（a）`contains_kp920_watch == True` 且少数派为两台鲲鹏 920**：抽典型样本跑 `replay_diffs.py --mem sparse --reps 5` 验证确定性；
     - **（b）其他任何分歧**：**全部**跑 `replay_diffs.py --mem sparse --reps 5` 判定 `DETERMINISTIC` vs `FLAKY` 并输出 `replay_report.md`。
   - **闭环修复红线**：任何非预期 `SIGSEGV`/`SIGBUS`/`SIGILL` 源于生成器或 `check_seq` 漏洞（如隐式写入、回写越界、对齐或 PC 范围疏漏），必须先修好并重新生成重跑 3A。
   - **白名单红线**：严禁修改 `cross/whitelist.jsonl`；如确实发现新的合法架构差异或 QEMU 多指令缺陷，写入 `m2_chain/whitelist_proposals.jsonl`。

---

## 5. 交付物与硬验收清单

完成后写入 `el0_mvp/m2_chain/report_3a.md` 并简明汇报：
1. **Task 0 预检与单测**：`runner_el0.c` 核实的 `code_page_size` 与 `code_base_offset`（确认是否 `8`）；`diff_results.py` / `replay_diffs.py` 多指令及无白名单模式改造说明；`python3 tests/test_whitelist.py`（69 项：68 通过、1 跳过；若跑了 `--qemu-a76-result` 注明 70/70）与 `tests/test_insn_utils.py`（含新增 `check_seq` / `pack_seq_ir` 单测）通过数。
2. **生成器性能、覆盖度与健康度表**：
   - 生成 2,000 条链（16,000 条用例）总耗时（验证热路径零 `llvm-mc`）；
   - **活跃池覆盖率**：多指令有效活跃池模板总数、实际至少出现 1 次的模板数与占比（目标 100%，红线 $\ge 99\%$），列出 `uncovered_active_templates`（若有）；100% 序列含桶锚点核验；
   - **完整执行率**：按 6 桶与 4 模式汇总 `SIGTRAP` 且 `pc_offset == 4 * insn_count` 占比（红线 **$\ge 99.5\%$**，任何 `< 100%` 逐类说明信号原因）；
   - **依赖密度**：平均 `insn_count`、平均 `raw_near` / `raw_far` / `waw` / `war` 边数、STLF 三类重叠与双基址/同基址占比、`flag_edges`、`cross_edges`。
3. **吞吐基准表（供 M2-b 定批量）**：8 台真机与 `qemu-aarch64@max` 的实测总耗时与吞吐（`cases/s`），标明 QEMU 多指令 TCG 翻译耗时变化。
4. **全量分歧分类账（无旧白名单）**：各桶一致条数与分歧条数；拆分 `FJCVTZS_32D_float2int` 鲲鹏 920 级联分歧条数 vs 其他新分歧（附 `replay_diffs.py` `5/5` 确定性结论与 `replay_report.md` 摘录）；`m2_chain/whitelist_proposals.jsonl` 提案摘要（若有）。
5. **冻结区与环境收尾**：`machines/cross_frozen.sha256` 116/116 通过；`template_builder/`、`runner/`、`common/`、`cross/whitelist.jsonl`、`s2_boundary/` 零改动；8 台远端 `/tmp` 无残留，汇报 `df -h`（核对 `pi-4b-4` 余量），关闭临时 `ssh-agent`。