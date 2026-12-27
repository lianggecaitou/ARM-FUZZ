# 步骤 2 任务书：语义 Sidecar 收口 + 离线 4 字节骨架池 + 单指令边界压测（≤ 1 小时）

## 0. 对上一轮（步骤 1.5）待定项的拍板与当前基线

### 0.1 对步骤 1.5 选择项的决定（顺手执行）
1. **删除退役文件**：删除 `probe/feat_rules.h` 和 `probe/read_ids.c`（确认全仓无代码引用）；`README.md` 相应处保持“已退役删除”说明即可。
2. **保留 `machines/cross_frozen.sha256`**：以后每轮收尾继续用它复核冻结的 116 个 `cross/` 基线文件。
3. **显式挂起 MTE 标签指令（25 条）**：不要只靠 `|S| < 2` 隐式挡在门外，本轮在新建的 `instruction_semantics_v1.jsonl` sidecar 中统一打标挂起（与 `PAuth` 同属有状态/配置依赖指令）。
4. **不动 `AXFLAG`/`XAFLAG`/`CFINV`**：暂保持现状，记入 V2 队列。
5. **QEMU `probe_hw` 退出码 1**：按“未复现、新版已通过”结案，不再排查。
6. **新增 A520 小核独立档案**（`cortex-a520-9247`）：复用现有 `cortex-a720-9247` 开发板 SSH 连接，新增 `pin_cpu=1-4`（`MIDR 0x410fd801`），走现有 `probe_hw` + `derive_features.py` 自动入档；**不改任何筛选/执行/对拍代码**（同时验证“加核类型零改代码”）。

### 0.2 当前已验证基线（面向未看过历史对话的读者）
- **项目目标**：闭源量产 ARM64 处理器的 EL0 用户态跨硬件差分功能模糊测试系统（`el0_mvp/`），通过比对多台真机与 QEMU 参考端执行后的架构状态（信号、`pc_offset`、`X0–X30`、`SP`、`NZCV`、`V0–V31`、`FPSR`、沙箱内存哈希/改动字节）发现硅片功能缺陷。
- **规范与模板库（只读）**：`template_builder/output/a64_templates_v1.jsonl`（4,429 条真实指令模板，源自 AARCHMRS 2026-09，`llvm-mc 20.1.2` 校验）。`gen/gen_single.py` 已修复 `any_of`/`mixed` 子句判定。
- **探测与离线推导层（步骤 1.5 已完成）**：`probe/probe_hw.c` 全量导出 `Op0=3/Op1=0/CRn=0` 全部 64 个标准 ID 槽位（7 台真机可读 51 个，QEMU 可读 35 个）、原始 `HWCAP` 和核拓扑；`probe/feat_rules.json` + `probe/derive_features.py` 离线推导指令特性与行为特性（`FEAT_LSE2` 自动得出：A720 与 `qemu-aarch64@max` 为 true，其余 6 台真机及 `qemu-aarch64@cortex-a76` 为 false）。手工 `cross/traits.json` 已删除。
- **机队与动态分桶**：7 台真机（`zgc-9079`、`kunpeng920`、`pi-4b-4`、`firefly-9057`、`firefly-9067`、`firefly-9078`、`cortex-a720-9247`（`pin_cpu=0,5-11`））+ 本轮新增 `cortex-a520-9247`（`pin_cpu=1-4`）+ QEMU 参考端（`qemu-aarch64@max`，`qemu-aarch64-static` 9.2.1）。`run_buckets.py` 默认走 `tar` over SSH 并支持 `pin_cpu`；`gen_buckets.py` 支持 `--out-dir` 与 `--naming hash`（桶名 `b_<sha1_8>`）。
  - 当前 `all7_smoke` 基线（1,113 条模板、2,232 条指令池用例 + 23 条故障用例）：`b_8a9d31e3`（708）、`b_90d19185`（338）、`b_146a182e`（4）、`b_fd028415`（9）、`b_f1292126`（17，原 FTC862 独占已升级为 FTC862 + A720 两台真机）、`b_2d9ef37c`（37，A720 独有），全部 0 未解释分歧。
- **二进制格式（本轮冻结，不改结构体）**：`TestCase` 888 字节（`code[17]` 含最多 16 条指令 + `BRK #0`）；`results.bin` = 128 字节 `TRH6` 头 + 每条 832 字节 `TRA6` 记录（含 `out_mem_hash`）；伴随 `<结果名>_mem.bin`（`--mem sparse|none|full`，默认 `sparse` 上限 64 块 / 8,192B）。
- **冻结区（严禁修改）**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`（以 `machines/cross_frozen.sha256` 核对 116/116）。**本轮所有压测数据写入新目录 `el0_mvp/s2_boundary/` 和 `el0_mvp/cross_campaigns/s2_boundary/`。**

### 0.3 本轮不做（严禁越界）
- 不做多指令依赖链（`insn_count` 本轮固定为 `1`）与同机 `P/Q` 屏障自差分；
- 不做 M3 反馈循环与变异接口（不要预留空的 `mutate_*` 函数或同族替换表）；
- 不做复杂白名单 DSL/通用表达式引擎（只做轻量的元数据补全和语义字段引用）；
- 不做 `SVE/SME` 状态保存（维持 `!uses_sve`、`!uses_sme`）、不做 `pass_partial` 回收、不做分支/EL0 系统指令/缺 XML 60 条指令、不做 `PAuth`/`MTE` 配对测试；
- 不做审计轨（故意撞号 `Rt == Rn` / `LDP Rt == Rt2`、`has_impdef` 行为指纹、QEMU 128 位跨页写条文查证）。

---

## 1. 任务 0：只读预检与 A520 档案入网

1. 读取现有 `machines/hardware_profiles.json`、`machines/ssh_targets.txt`、`probe/feat_rules.json`、`cross/whitelist.jsonl`、`gen/gen_single.py`、`gen/diff_results.py`、`gen/gen_buckets.py`、`gen/run_buckets.py`、`cross/qemu/run_qemu.sh`：
   - 核对 `hardware_profiles.json` 中是否已明确区分指令前提特性与行为特性（`behavior_traits`），以及无法判定/EL0 读不到的能力是否记为 `UNKNOWN`（不要默认写 `false`）；顺便检查 A720 的 `raw_id_regs["ID_AA64PFR1_EL1"]` 中 MTE 字段原值，记录一句“硅片本身是否实现 MTE vs 内核 `AT_HWCAP2` 未暴露”。
   - 检查 52 条 `feature_ast` 复杂表达式模板中是否有落入当前 8 台真机范围且可能被误判的条目（仅汇报清单）。
   - 执行 `df -h` 确认本机与各目标机磁盘余量（**特别留意远端 `~/el0_mvp/cross_campaigns/`**）。
2. 按 `0.1` 执行清理（删 `probe/feat_rules.h`、`probe/read_ids.c`），并在 `ssh_targets.txt` 中新增 `cortex-a520-9247`（`pin_cpu=1-4`），跑新版 `probe_hw` + `derive_features.py` 将其写入 `machines/hardware_profiles.json/.md`。验证未改动任何 Python/C 主流程代码即可识别该机器（报告它归入哪个支持集合哈希桶）。

---

## 2. 任务 1：轻量指令行为语义 Sidecar（`data/instruction_semantics_v1.jsonl`）

不修改只读的 `template_builder/output/a64_templates_v1.jsonl`，新增一份按 `uid` 索引的独立 sidecar 文件（附 `schema_version` 与生成脚本 `gen/build_semantics.py`，确保可复现、有 Arm 依据）：

1. **覆盖范围**：至少覆盖当前所有 EL0、非 SVE/SME、非分支、非系统、`pass_all` 候选模板（含已挂起的 `PAuth` 48 条和 `MTE` 25 条，总计覆盖所有可能进入当前机队或 QEMU 的模板）。
2. **字段设计（只收真正影响生成和判定的字段，按 80/20 提取并注明依据）**：
   - `uid`、`mnemonic`；
   - `mem_class`：`none` / `load` / `store` / `atomic` / `exclusive` / `acq_rel` / `pair_load` / `pair_store` / `simd_ldst` / `literal_load` / `prefetch` / `mte_tag` / `unknown`；
   - `real_is_load` / `real_is_store`（解决 V1 按 XML 整页粗打标导致 `LD1`/`ST1` 同时为真的问题）；
   - `access_bytes`（精确单次/总访存字节宽度，无法确切判定的标 `null` 并在报告中列出清单）、`align_bytes`（自然对齐字节数）、`affected_by_lse2`（bool，按访问描述符构造函数依据核定，与现有 502 条规则对齐）；
   - `suspend_group`：`null` | `"pauth"`（48 条） | `"mte"`（25 条）；另对 `pauth` 记录简明角色 `pauth_role`（`sign`/`auth`/`strip`/`auth_load`、`uses_process_key`、`requires_valid_pac`、`affected_by_fpac`）；
   - `state_note`：简明标注特殊确定性语义（如 `exclusive_store` 在单指令下因 `AArch64_ExceptionReturn()` 调用 `ClearExclusiveLocal()` 必走失败路径；`sp_base_capable` / `sp_write_capable` 标出可触碰 SP 的模板；`literal_load` 等）。
3. **重构引用点（消除代码硬编码）**：
   - `gen/gen_single.py` 和 `gen/gen_buckets.py` 改为读取该 sidecar 决定挂起集合（`PAuth` + `MTE`）与访存对齐要求，不再在 `.py` 里硬编码助记符清单或 17 个指令组。
   - **回归核验**：确认重新生成的 `all7_smoke` 对应桶 `cases.bin` 与步骤 1.5 的版本**逐字节一致**（`MTE` 本来就没出包，所以对现有 7 台真机结果应零影响）。

---

## 3. 任务 2：白名单轻量规范化 + 纯函数校验模块（`gen/insn_utils.py`）

### 3.1 白名单轻量收口（不做复杂 DSL）
1. 在 `cross/whitelist.jsonl`（现有 5 条）中补充轻量治理字段并保持 `tests/test_whitelist.py` 全过（同步更新测试）：
   - `rule_type`：`"feature_rule"`（纯架构/能力差异，**严禁出现机器名**） vs `"machine_exception"`（已知模拟器 bug / 芯片勘误 / 未决规范问题，允许点名机器）；
   - `status`：`"expected"` | `"known_bug"` | `"pending_spec"`；
   - `version_scope`（例如 `"qemu <= 9.2.1"` 或 `"all"`）；
   - 能引用 sidecar 语义字段（如 `mem_class`、`aligned`、`same_16b_block`）替代长助记符清单的地方顺手替掉，保持可读。
2. 对 `gen/` 下主流程脚本执行一次 grep 检查，确认没有新增 `machine == ...` / `"a720"` / `"qemu"` 等硬编码分支（如有既有历史引用，在报告中列出并区分是否属例外）。

### 3.2 纯函数校验与编码模块（`gen/insn_utils.py`）
为步骤 3（多指令依赖链）直接复用而设计的无 I/O 纯函数：
- `encode_with_regs(template, skeleton_word, reg_map)`：按 `bitfields[]` 的 `(start, width)` 只覆写寄存器位域，保持操作码、立即数、移位、通道号等不变。
- `check_insn(template, insn_word, semantics, policy="main")`：校验 `mask`/`fixed`、`field_constraints`、`reg_max`、31 号是否允许 `SP`、偶寄存器对（如 `CASP`）、`suspend_group is None`；`policy="main"` 时拦截主轨应避开的同指令**同类**寄存器撞号（回写 `Rt == Rn`、`LDP`/`STP` `Rt == Rt2`、`STXR` `Ws == Xn/Xt` 等）。注意：**按 `bitfields[]` 寄存器类型判重叠**（`ld1 {v3}, [x3]` 不算重叠；双 `XZR`/`WZR` 不算重叠）。
- 打包 888 字节 `TestCase` 前先构建结构化 dict/list 中间表示（含 `template_uid`、`skeleton_word`、`slot_type`、`reg_map`、`env_profile`、`mem_base`、`fpcr`）。

---

中间被大改，见下一份

---

## 8. 交付物与收尾验收

完成后请输出简明汇报（同步写入 `s2_boundary/report.md`）：
1. **Task 0 汇总**：`feat_rules.h`/`read_ids.c` 已删、`cross_frozen.sha256` 复核 116/116；A720 `ID_AA64PFR1_EL1` 中 MTE 原始值核对；52 条 `feature_ast` 复核结论；`cortex-a520-9247` 入档结果与所属哈希桶。
2. **Sidecar 与治理收口**：`instruction_semantics_v1.jsonl` 分类计数（含 `PAuth` 48 / `MTE` 25 / `exclusive` 24 / `unknown` 宽度清单）、回归验证 `all7_smoke` 逐字节不变、白名单字段更新及 `tests/test_whitelist.py` 通过条数、主流程 `machine == ...` grep 核对结论。
3. **骨架池摘要**：`manifest.json` 关键数字（模板数、纯寄存器/小位宽/大位宽分布、`boundary`/`random` 骨架数、约束与 `llvm-mc` 拒绝数、0 骨架告警、体积、耗时）。
4. **`replay_diffs.py` 1-bit 篡改自证结果**（测完已清理临时文件）。
5. **Stage 2A & 2B 实验总表**：分桶累计用例数、总耗时、各机吞吐（cases/s，特别对比 A720 vs A520）、QEMU 浓缩子集规模与耗时；按 6 类画像及 `FPCR` 各档触发统计；非 `UDF` `SIGILL`/意外 `SIGBUS`/`SIGSEGV` 数；命中白名单数、`s2_boundary/whitelist_proposals.jsonl` 逐条摘要、以及任何**真正未解释的确定性或偶发分歧**（附 `replay_report.md` 摘录）。
6. **环境清理**：确认 `cross/`、`template_builder/`、`runner/`、`common/` 零改动；本地与远端大体积批次文件已清（附 `df -h`）；临时 `ssh-agent` 已关闭，各机 `/tmp` 无残留。
