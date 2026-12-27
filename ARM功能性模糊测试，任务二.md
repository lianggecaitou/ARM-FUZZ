# 一、任务背景与已有资产

我在进行 **ARM AArch64 处理器功能性模糊测试（Functional Fuzzing）与差分测试**。工作目录为 `/home/asus/桌面/ARM模糊测试`，上一阶段已完成官方 2026-09 AARCHMRS JSON 的 A64 解码树展平，现有环境与文件如下（**请勿修改或覆盖上一阶段任何原始产出**）：

- Python 虚拟环境：`template_builder/.venv/bin/python`
- 反汇编工具：系统已安装 LLVM 20.1.2（含 `llvm-mc`）
- 上阶段主产出：
  - `template_builder/output/a64_templates_raw.jsonl`（4743 条记录：4429 条真实指令 `is_alias=false` + 314 条别名 `is_alias=true`，32 位覆盖率 100%）
  - `template_builder/output/selfcheck_anomalies.json`（记录了 4 类规范特例：61 条 `mnemonic_2_with_variable_Q`、52 条 `mixed_feature_field_atom`、16 条 `complex_field_constraint`、2 条 `duplicate_bitfield_name`）
  - `template_builder/output/schema_notes.md` 与 `template_builder/scripts/extract_a64_templates.py`（内含已验证的 AST 约束求值逻辑，可直接复用）
- 补充语义数据源：`ISA_A64_xml_A_profile-2026-09/`（已解压的 2026-09 官方 XML 目录，包含各指令的 `<explanations>`、Decode ASL 与 Execute ASL 伪代码）

上一阶段已确认开源 JSON 包中所有指令的 `decode` 为 `null`、`operation` 为 `"// Not specified"`，因此无法单靠 JSON 获取隐含解码约束、寄存器读写方向和 EL0/EL1 权限。

---

# 二、本轮任务目标（完成 V1.0 指令模板库封板）

本轮需依次完成 **任务 A（正式化 `llvm-mc` 实例化校验与归因）** 和 **任务 B（融合本地 XML 语义标注 + 瘦身导出 V1.0 模板库）**。本轮只面向 **4429 条真实指令（`is_alias=false`）** 生成最终 V1.0 模板（别名均是真实指令的编码子集，保留在 `raw` 文件中即可，不作为独立模糊测试模板）。

---

## 任务 A：固化 `llvm-mc` 实例化校验与失败归因
编写可复用脚本 `template_builder/scripts/validate_with_llvm.py`，输出每条真实指令的校验结果到 `template_builder/output/llvm_validation.json`。

1. **严格合规的编码采样器**：
   - 复用或重构上阶段的 AST 条件求值器，对每条真实指令（4429 条）采样 **N = 10** 个互不相同的 32 位候选编码（若所有可变位总组合数少于 10，则穷举全部合法组合）。
   - 采样时必须遵守：
     - `mask` / `fixed` 强固定位；
     - `soft_mask` / `soft_value` 软固定位（默认按 `soft_value` 填充）；
     - 所有 `status == "restrictive"` 的 `field_constraints`（含 16 条 `complex_field_constraint`）；
     - 定位位域时**必须以 `(start, width)` 为唯一键，严禁仅按 `name` 建字典**（规避 `PRFM`/`RPRFM` 中两个同名 `option` 位域覆盖）。
     - 对于 52 条 `feature_logic == "expr"` 的 SME 指令，记录当前采用的是全特性满足还是分支受限取值。
2. **批量调用 `llvm-mc`（注意性能）**：
   - 使用 `llvm-mc --disassemble --triple=aarch64 --mattr=+all`（通过管道分批喂入，例如每批数千条编码，**严禁每条指令单独启动子进程**）。
   - 助记符比对时需正确兼容已知合理差异：
     - 61 条 `mnemonic_2_with_variable_Q`：当 `Q == 0` 时，反汇编助记符不带末尾 `2`（如 `XTN` 对应 `XTN2`），判定为一致；
     - 合理别名/命名映射（如 `b.lo` / `b.cc`、`HINT` 与 `NOP`/`YIELD` 等具名 hint 共享空间），需单独标记为 `pass_alias_name`，不计为提取错误。
3. **自动归因分类**：
   - 对每条真实指令统计 `samples_tried`、`samples_decoded`、`valid_sample_rate`，并给出 `llvm_status`：
     - `pass_all`：全部样本成功反汇编且助记符合理；
     - `pass_partial`：部分成功、部分无法解码（**核心信号：存在 JSON 缺失的隐含参数约束**，如移位量不能为 0、逻辑立即数非法等）；
     - `fail_all_new_feat`：全部无法解码，且 `required_features` 包含 LLVM 20.1.2 尚未支持的新扩展（如 2025/2026 新增的 `FEAT_SVE2p2`/`SVE2p3`/`SME2p2`/`SME2p3`/`MOP4`/`LSFE`/`CPA`/`CFLT` 等）；
     - `fail_all_other`：全部无法解码且不含明显新扩展（需在报告中重点列出样例以便排查）。

---

## 任务 B：融合本地 XML 语义标注 + 瘦身导出 V1.0 模板库

### 步骤 B1：探查 XML 结构与建立 JSON-to-XML 精确映射
先编写探查/对齐逻辑（可合并或独立脚本 `scripts/probe_xml_mapping.py`），**不要凭记忆猜测 XML 标签**，基于 `ISA_A64_xml_A_profile-2026-09/` 实际文件确认：
- 如何将 4429 条 JSON 真实指令精确映射到 XML 中对应的 `<instructionsection>` / `<iclass>` / `<encoding>`（建议结合 `operation_id`、`name`、`mnemonic` 以及 32 位 `(mask, fixed)` 编码布局做多级匹配，避免错配）。
- 输出匹配覆盖率；任何未能映射到 XML 的指令必须显式记录，不得静默忽略。

### 步骤 B2：基于 80/20 实用原则提取语义与操作数角色标签
编写 `template_builder/scripts/build_v1_templates.py`，**不要试图编写完整的 ASL 编译器**，而是结合 **JSON 已有字段（`asm_template`、`asm_operands`、`top_group`、`bitfields`）** 与 **XML 的 `<explanations>`、Decode ASL、Execute ASL 文本规则扫描**，提取以下两类标签：

1. **指令级执行语义（`semantics`）**：
   - `min_el`：`"EL0"` / `"EL1+"` / `"EL_CONDITIONAL"` / `"UNKNOWN"`。扫描 Execute/Decode ASL 与分组信息中是否出现 `PSTATE.EL`、`EL1`/`EL2`/`EL3`、`CheckSystemAccess`、`AArch64.SystemAccessTrap`、`HVC`/`SMC`/`ERET`/`DC`/`IC`/`TLBI`/`AT`/`SYS` 等。注意 `MRS`/`MSR` 中部分寄存器（如 `NZCV`/`FPCR`/`FPSR`/`TPIDR_EL0`）允许 EL0 访问而多数需 EL1+，请标记为 `"EL_CONDITIONAL"`（后续 EL0 初始阶段默认保守跳过，避免误崩）。
   - 行为布尔标签：`is_memory`（含 `Mem[` / `ldst` / SVE 或 SME 访存分组）、`is_load`、`is_store`、`is_atomic`、`is_branch`（含 `BranchTo` / 写 PC）、`is_system`、`touches_flags`（修改 `PSTATE.<N,Z,C,V>`）、`uses_sve`、`uses_sme`、`uses_fp_simd`、`has_writeback`（前/后变址回写，如 `[Xn, #imm]!`）。
   - `memory_access_bytes`：对 `is_memory=true` 粗略提取访存字节数（`1`/`2`/`4`/`8`/`16`/`"scalable"`/`null`，无法确定就填 `null`）。
   - 差分风险标签（用于后续过滤假阳性）：
     - `has_decode_undef`：Decode ASL 中是否含 `UNDEFINED` / `EndOfDecode`；
     - `has_constrained_unpredictable`：是否含 `ConstrainUnpredictable`；
     - `has_impdef`：是否含 `IMPLEMENTATION_DEFINED` / `ImpDef`。

2. **位域级操作数角色（写入每个 `bitfields[i]`）**：
   - 结合 `asm_operands`（已给出占位符到字段名映射，如 `<Xd|SP>` → `Rd`、`<Zdn>` → `Zdn`）、`asm_template`（方括号 `[...]` 内的基址/变址位置）、XML `<explanations>` 及 Execute ASL 赋值左右值扫描，为每个位域标注：
     - `kind`：`"reg_gpr"`（`X`/`W`）、`"reg_simd"`（`V`/`B`/`H`/`S`/`D`/`Q`）、`"reg_sve_z"`（`Z`）、`"reg_sve_p"`（`P`）、`"reg_sme_za"`（`ZA`/`ZT`）、`"imm"`、`"cond"`、`"shift_ext"`、`"size_cfg"`、`"other"`；
     - `access`：`"R"`（只读）、`"W"`（只写）、`"RW"`（既读又写，如 SVE 破坏性 `Zdn`/`Zda`、访存回写基址 `Rn`）、`"NONE"`（立即数/配置位）、`"UNKNOWN"`；
     - `is_mem_base`：布尔值（是否为访存基址寄存器，位于 `[base, ...]` 首位置）；
     - `is_mem_index`：布尔值（是否为访存变址寄存器）；
     - `allow_sp`：布尔值（31 号编码代表 `SP` 而非 `XZR`/`WZR`，可直接优先从 `<Xd|SP>`/`<Xn|SP>` 占位符与 `<explanations>` 判断）；
     - `reg_max`：寄存器合法最大编号（例如 3-bit `Pg` 为 `7`，4-bit `Pd` 为 `15`，5-bit 为 `31`，非寄存器为 `null`）；
     - `needs_review`：布尔值（仅当规则无法明确判定时置 `true`，**严禁胡乱猜测**）。

### 步骤 B3：瘦身导出 `a64_templates_v1.jsonl` 与验收报告
1. **导出瘦身版 V1.0 模板库**：`template_builder/output/a64_templates_v1.jsonl`（4429 行，仅含真实指令）。
   - **剔除调试冗余字段**（如 `merge_events`、`condition_chain`、`asm_symbols`、`own_condition`、`declared_range`、位域内 `source`、`always_true` 类型的无效约束等），让单条 JSON 紧凑、人类可读、Fuzzer 可直接加载。
   - **保留核心字段**：
     - `uid`, `name`, `mnemonic`, `top_group`, `group_path`, `asm_template`, `xml_file`
     - `required_features`, `feature_logic`, `feature_clauses`（仅当 `feature_logic == "expr"` 时额外保留 `feature_ast`）
     - `encoding`（仅保留 `mask`, `fixed`, `soft_mask`, `soft_value`, `bitstring`）
     - `field_constraints`（仅保留 `status == "restrictive"` 的约束，含 `expr`、`ranges` 与可求值 `ast`）
     - `bitfields`（每项含 `start`, `width`, `name`, `kind`, `access`, `is_mem_base`, `is_mem_index`, `allow_sp`, `reg_max`, `needs_review`）
     - `semantics`（上述权限、行为、访存和差分风险标签）
     - `validation`（来自任务 A 的 `llvm_status`, `valid_sample_rate`）
2. **生成综合验收报告**：`template_builder/output/v1_report.md`，内容必须包含：
   - **任务 A 汇总表**：`pass_all` / `pass_partial` / `fail_all_new_feat` / `fail_all_other` 的指令数与占比；按特性归因的未解码原因分布；列出前 10 条 `pass_partial` 和全部（或前 20 条）`fail_all_other` 样本。
   - **任务 B 汇总表**：JSON-to-XML 映射成功率及未匹配样例；`EL0` / `EL1+` / `EL_CONDITIONAL` / `UNKNOWN` 数量分布；访存、分支、SVE、SME、`has_impdef`、`has_constrained_unpredictable` 统计；操作数角色标注覆盖率与 `needs_review` 占比。
   - **5 条瘦身后的 V1.0 完整 JSON 样例**：分别抽取 1 条标量整数指令、1 条带 `[Xn|SP]` 的 Load/Store 指令、1 条 SVE 谓词破坏性指令（含 `Zdn` 的 `RW` 和 3-bit `Pg`）、1 条 SME 或带 `restrictive` 约束的指令、1 条 `EL1+` 系统指令，用于人工核对。

---

# 三、执行原则
- 先跑通任务 A 并确认 `llvm_validation.json` 结果合理，再执行任务 B；每步保留清晰日志到 `template_builder/logs/`。
- 80/20 止损原则：规则解析重点保证标量、访存、SIMD 和主流 SVE 指令准确（总体角色明确率达到 85%–90%+ 即可），极少数罕见 SME/系统编码标上 `needs_review: true`，不要陷入死磕个别特例的泥潭。
- 所有脚本与产物统一保存在 `template_builder/scripts/` 和 `template_builder/output/` 下。