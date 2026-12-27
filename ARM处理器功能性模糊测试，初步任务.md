# 一、环境检查与基础工具预装

当前操作系统为较新的 Ubuntu，基本是干净环境（尚未安装完整的 Python 开发环境、编译器及 LLVM 工具链）。请先检查并安装以下基础依赖（如已存在则跳过，安装过程不要破坏系统默认环境）：

1. 基础命令行与解压工具：`tar`, `gzip`, `jq`, `tree`
2. Python 运行与包管理环境：`python3`, `python3-pip`, `python3-venv`
3. 后续编译与反汇编校验预备工具（本次先装好备用）：`build-essential`, `llvm`（确保包含 `llvm-mc`）

建议在工作目录 `/home/asus/桌面/ARM模糊测试` 下建立一个干净的项目子目录（例如 `template_builder/`）和 Python 虚拟环境（`.venv`），**不要修改或删除任何原始压缩包及原始目录**。

---

# 二、任务背景与现有资源

我正在开展 **ARM AArch64 处理器功能性模糊测试（Functional Fuzzing）与差分测试** 研究。整个工程的第一阶段是依据 Arm 官方 2026-09 机读规范，构建一套静态的 **A64 指令集模板库（Instruction Template DB）**，供后续 Fuzzer 动态实例化指令序列（重点覆盖 SVE/SME、复杂逻辑、数据依赖和特权边界，当前阶段先保留全部 A64 指令，不做任何指令剔除）。

工作目录 `/home/asus/桌面/ARM模糊测试` 中已有以下文件：
- `AARCHMRS_OPENSOURCE_A_profile_FAT-2026-09.tar.gz`：**本次任务的主数据源**（Arm 官方 AARCHMRS 机读 JSON 规范包）。
- `ISA_A64_xml_A_profile-2026-09/`：已解压的官方 XML 目录，**本次仅作辅助查错参考，不要去解析 XML**。
- `asli` 与 `mra_tools` 相关压缩包：**本次不需要使用，直接忽略**。

---

# 三、本次具体任务（仅完成前两步，不要越界做后续步骤）

本次任务只需完成 **“步骤一：解压与 Schema 探查”** 和 **“步骤二：A64 解码树展平、掩码合并与统计输出”**。**不要**在本轮编写 `llvm-mc` 校验脚本或复杂的寄存器读写角色标注逻辑。

## 步骤一：解压 AARCHMRS 包并探查真实 JSON Schema
1. 将 `AARCHMRS_OPENSOURCE_A_profile_FAT-2026-09.tar.gz` 解压到独立子目录（如 `aarchmrs_2026_09/`），列出解压后的主要文件及大小（重点定位 `Instructions.json` 和 `Features.json`）。
2. **严禁直接用 `cat` 或打印全文的方式查看几百 MB 的 `Instructions.json`**。请编写一个轻量 Python 探针脚本（如 `scripts/inspect_schema.py`），以程序方式探查并确认：
   - 顶层有哪些指令集（注意这是 FAT 包，需区分 A64 与 A32/T32，**后续提取仅针对 A64**）。
   - A64 解码树的层级节点类型（如 `InstructionSet` / `InstructionGroup` / `Instruction` / `InstructionAlias` 等实际 `_type` 名称）。
   - 编码位集合（`encodeset` / `values` / `Range` / `Field` / `Bits` / `should_be_mask` 或 `(0)`/`(1)` 软固定位）在 2026-09 版本中的**真实字段名和数据结构**。
   - 架构特性依赖（`FEAT_*` 条件字段）、汇编模板字段以及关联解码/执行操作 ID 的真实结构。
3. 将探查确认后的真实 Schema 摘要写入 `template_builder/output/schema_notes.md`。**必须基于真实探查结果写步骤二的代码，严禁凭记忆猜测 JSON 字段名。**

## 步骤二：A64 解码树展平与掩码合并
编写主提取脚本 `template_builder/scripts/extract_a64_templates.py`，对 A64 指令树做递归 DFS 遍历，合并从根节点到叶子编码节点的所有位约束，导出扁平化的指令模板库 `template_builder/output/a64_templates_raw.jsonl`（每条具体编码占一行 JSON）。

每条导出记录需包含以下核心信息：
1. **身份与分类**：
   - `uid`（全局唯一标识，如路径名 + 编码名）
   - `name` / `mnemonic`（指令名/助记符）
   - `is_alias`（布尔值，严格区分真实指令 `Instruction` 与别名 `InstructionAlias`，**两者都保留，不删除**）
   - `group_path`（从根到当前节点的分组路径列表，便于后续按 SVE / SME / FPSIMD / General / System 等分类）
   - `required_features`（从条件字段中提取出的 `FEAT_*` 列表，同时保留原始条件表达式结构以便后续精确求值）
2. **合并后的 32 位编码骨架（核心要求）**：
   - 合并父子节点全部编码约束，计算以下 32-bit 字段（以 8 位十六进制字符串输出，如 `"0xFFE0E000"`，同时保留必要位域信息）：
     - `mask`：所有**强固定位**（`0` 或 `1`）对应位为 `1`，其余为 `0`。
     - `fixed`：在 `mask == 1` 的位置上填入对应的固定值 `0` 或 `1`，其余位为 `0`。
     - `soft_mask` 与 `soft_value`：如果存在软固定位（如 `(0)`、`(1)` 或 `should_be_mask`），单独记录在此，**不要丢弃，也不要与强固定位混为一谈**。
     - `bitfields`：所有可变位域列表，每项包含 `name`、位起始位置与宽度（如 `start`/`hibit`、`width`），以及该位域自带的局部禁用/约束值（如有，如 `!= 11111` 等）。
3. **原始关联信息保留（供下一阶段打标签用）**：
   - 汇编展示模板原文（`asm_template`）
   - 对应的操作/解码逻辑引用 ID 或关联文本键（如有）

## 强制自检与验收报告
脚本运行完成后，必须自动执行以下一致性检查，并生成一份清晰可读的 Markdown 报告 `template_builder/output/stats_report.md`：
1. **32 位比特完整性检查**：验证每条提取出的 A64 编码是否满足：
   - 强固定位 `mask` 与各个 `bitfields` 之间无异常覆盖冲突（若父子节点存在合法细化覆盖需正确处理，非法冲突必须报警计数）；
   - `mask | soft_mask | all_bitfields_mask` 是否覆盖完整的 `0xFFFFFFFF`（32 位），统计覆盖完整率，并列出任何未完整覆盖的异常样例供人工排查。
2. **数据规模与分布统计**：
   - A64 总编码条数、基础指令（`is_alias=false`）条数、别名（`is_alias=true`）条数；
   - 按顶层分组/指令族（特别是 SVE、SVE2、SME、SIMD/FP、标量整数、系统指令）的分布统计表；
   - 出现频率最高的 `FEAT_*` 特性列表。
3. **典型样本展示**：从生成的 `.jsonl` 中抽取 **3 条完整样例**（1 条普通标量整数指令、1 条访存指令、1 条 SVE 指令）贴入报告末尾，用于人工肉眼核对掩码与位域准确性。

---

# 四、执行原则
- 先跑通步骤一并确认字段，再写步骤二，步步验证。
- 遇到无法确定的边界编码情况，不要静默吞掉或硬编码跳过，请在日志和 `stats_report.md` 中明确记录数量和示例。
- 所有输出文件统一放在 `template_builder/output/` 下。