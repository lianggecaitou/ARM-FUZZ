# template_builder

ARM 模糊测试项目的隔离工作目录。所有新增内容都在本目录内；原始压缩包和
`ISA_A64_xml_A_profile-2026-09/` 目录均未修改。

## 当前状态

template_builder 阶段（步骤一、步骤二、任务 A、任务 B）已经全部完成，V1.0 指令模板库封板：

- 最终模板库：`output/a64_templates_v1.jsonl`（4429 行，只保留真实指令）
- 最终报告：`output/v1_report.md`
- 上一阶段的 raw 模板：`output/a64_templates_raw.jsonl`（4743 行 = 4429 条真实指令 + 314 条别名）

后续 `el0_mvp` 阶段以 `a64_templates_v1.jsonl` 为只读输入；本目录中的上阶段产出不应再修改。

## 整体流程

```text
AARCHMRS 2026-09 的 Instructions.json / Features.json
  │
  ├─ inspect_schema.py（步骤一：只读探查）
  │      └─ stdout ──► logs/inspect_schema.log
  │      └─ 探查结论整理为 output/schema_notes.md
  │
  └─ extract_a64_templates.py（步骤二：展平 A64 解码树）
         ├─► output/a64_templates_raw.jsonl        4743 行
         ├─► output/stats_report.md
         └─► output/selfcheck_anomalies.json

raw.jsonl 之后分三路使用（都不修改 raw）：
  ├─ validate_with_llvm.py ──► output/llvm_validation.json
  │      └─ probe_encoding_drift.py ──► output/encoding_drift_check.json
  │
  ├─ probe_xml_mapping.py（+ XML 解压目录）──► output/xml_mapping.json
  │
  └─ build_v1_templates.py（raw + validation + mapping + XML [+ drift]）
         ├─► output/a64_templates_v1.jsonl         4429 行
         └─► output/v1_report.md

ISA_A64_xml_A_profile-2026-09 解压目录
  └─ isa_xml.py（共享 XML 读取库，被 probe_xml_mapping.py 和 build_v1_templates.py 使用）
```

## 各阶段与脚本

### 步骤一：`scripts/inspect_schema.py`

只读探查 `aarchmrs_2026_09/Instructions.json` 和 `Features.json` 的真实结构，包括
顶层键、A32/T32/A64 三套指令集、节点类型与数量、`encoding` 条目、`condition`、
`assembly_rules`、`operations` 和 `FEAT_*` 参数表等。输出的是聚合统计和截断样例，
不打印数据全文。

脚本本身只向终端打印，不写文件；实际日志由命令行用 `tee logs/inspect_schema.log` 保存。
探查结果随后整理成 `output/schema_notes.md`，作为步骤二实现的设计依据。

### 步骤二：`scripts/extract_a64_templates.py`

这是“从官方机器可读规范中机械抽取解码模板”的一步：以 `A64` 节点为根做 DFS，把路径上
各层的 `encoding` 和 `condition` 合并成每条指令一行记录。

主要处理：

- 解码树展平：`InstructionSet` → `InstructionGroup` → `Instruction` → `InstructionAlias`。
  别名没有自己的 `encoding`，继承父指令的合并结果，再叠加自己的 `condition`。
- 32 位状态机：强固定位 `0/1`、软固定位 `s0/s1`（来自 `should_be_mask`）、变量位。
  深层节点可以细化、重命名或固定祖先的变量位；冲突会记录为异常。字段名不能作为
  合并键，最终以位区间 `(start, width)` 为准。
- 条件解析：纯特性表达式转换为 CNF 子句并计算 `feature_logic`；纯位域表达式转换为
  `field_constraints`；特性和位域混合的表达式保留原始 AST，记为 `feature_logic = "expr"`。
- 生成记录：`encoding`（`mask`/`fixed`/`soft_mask`/`soft_value`/`unspecified_mask`/
  `bitstring`）、`bitfields`、`required_features`、`feature_clauses`、`field_constraints`、
  `asm_template`、`mnemonic`、`asm_operands`、`operation_id` 等。
- 约束求值：在具体编码上有限枚举约束涉及的变量位，把约束标为 `always_true`、
  `restrictive`、`always_false` 或 `unknown`。
- 自动自检：单条记录的位覆盖、掩码与位域互斥关系、32 位完整性、别名与父指令编码一致、
  `uid` 唯一、`FEAT_*` 名称存在、特性子句与原 AST 等价、JSONL 回读等。
- 模板重叠分析：两两比较真实指令的编码空间，区分被位域约束分开和约束后仍相交的情况。
  结果在 `stats_report.md` 里，`--skip-overlap` 可跳过这一步。

产出 `a64_templates_raw.jsonl`、`stats_report.md` 和 `selfcheck_anomalies.json`。
这一步不调用 LLVM、不读 XML，也不标注寄存器读写角色；它处理的是 JSON 解码树层面的
编码与约束。脚本退出码为 0 只表示流程跑完，是否有问题要看日志最后一行的“硬性异常”
数量以及 `stats_report.md` 的 2.1 节。

### 任务 A：`scripts/validate_with_llvm.py`

用 LLVM 20.1.2 的 `llvm-mc --disassemble --triple=aarch64 --mattr=+all` 检查 raw
模板能不能被实例化成 LLVM 认可的编码。

- 对 4429 条真实指令严格按 `mask`/`fixed`、`soft_value` 和全部 `restrictive`
  `field_constraints` 采样，首轮每条 10 个，随机种子由 `uid` 决定，结果可复现。
- 采样器复用 `extract_a64_templates.py` 的 AST 约束求值器，所以两边的约束语义一致。
- 编码分批喂给 `llvm-mc`，不逐条启动子进程。助记符比对兼容 `…2`/Q 变体、可变后缀、
  合理别名等命名差异。
- 首轮 0 个有效样本的指令会自动追加采样，默认最多到 200 个，再判断是
  `pass_all`、`pass_partial` 还是 `fail_all_*`。`pass_partial` 是“JSON 缺失的隐含参数约束”
  的直接信号。
- 输出每条指令的 `samples_tried`、`samples_decoded`、`samples_valid`、
  `valid_sample_rate`、逐样本判定、`llvm_status` 和归因，以及特性支持推断和操作数
  个数一致性检查。

产出 `llvm_validation.json`；它不修改 raw，也不会生成 v1 模板。

### 任务 A 交叉检查：`scripts/probe_encoding_drift.py`

读取 raw 和 `llvm_validation.json`，针对 131 条 `fail_all_new_feat` 指令，把模板固定位
（含软固定位）翻转 1~2 位，再用 `llvm-mc` 看邻近编码上能否解出同助记符、同操作数
限定符的指令。若存在这样的邻近编码且未被 2026-09 JSON 的其它模板占用，就说明可能发生了
“规范改了编码、LLVM 仍按旧编码实现”的编码漂移。

实际结果是 0 条候选；这一步是任务 A 的辅助归因，产出 `encoding_drift_check.json`。

### 任务 B1：`scripts/probe_xml_mapping.py` 与 `scripts/isa_xml.py`

`probe_xml_mapping.py` 读取 raw 和 XML 发行包，先清点 XML 的真实结构（指令页、别名页、
`iclass`、`encoding`、伪代码段、`regdiagram`、`<explanations>` 等），再建立 JSON 模板到
XML 编码的多级映射：

1. `psname + encoding_name`
2. `psname + asm_template`（主要给别名用）
3. `operation_id + encoding_name`
4. `operation_id + asm_template`（别名）
5. `encoding_name`、`encoding_shape` 等更宽松的级别
6. 都命不中记为 `unmapped`

映射后核对助记符、汇编模板、`mask`/`fixed`/`soft_mask`/`soft_value`，并检查是否有两条
JSON 记录指向同一个 XML 编码、是否有 XML 编码无人对应。未匹配的条目会带原因列出
（本次 61 条，原因是 XML 发行包里没有对应页面）。产出 `xml_mapping.json`。

`isa_xml.py` 是这两步共用的只读库：解析指令/别名页面、`regdiagram`、编码级 `box`、
`<explanations>`、Decode/Postdecode/Execute 伪代码和 `shared_pseudocode.xml` 里的共享函数。
它没有 `main`，不是单独的一个阶段。

### 任务 B2/B3：`scripts/build_v1_templates.py`

这是 V1.0 的组装脚本，读取：

- `a64_templates_raw.jsonl`（只取 4429 条真实指令）
- `llvm_validation.json`（填入 `validation`，并用于报告的任务 A 汇总）
- `xml_mapping.json`（定位每条指令的 XML 页面和编码）
- XML 发行包（取 `<explanations>` 和伪代码文本）
- 可选的 `encoding_drift_check.json` 和 `Instructions.json`（报告的数据版本及漂移检查段落）

它按 80/20 的规则做文本扫描（不是 ASL 编译器）：提取 `min_el`、访存/分支/系统/SVE/SME/
FP-SIMD/标志位等语义标签、差分风险标签、`memory_access_bytes`，以及每个位域的
`kind`、`access`、`is_mem_base`、`is_mem_index`、`allow_sp`、`reg_max`、`needs_review`。
无法从证据判定的内容用 `UNKNOWN`/`null`/`needs_review` 保留，不做猜测。

最后按任务书做瘦身（去掉 `merge_events`、`condition_chain`、`asm_symbols`、`own_condition`
等调试字段），写出 `a64_templates_v1.jsonl` 和 `v1_report.md`。

注意：`v1_report.md` 虽然由这个脚本写出，但其中任务 A 的校验数据来自
`validate_with_llvm.py` 和 `probe_encoding_drift.py`，任务 B1 的映射数据来自
`probe_xml_mapping.py`；本脚本自己计算的是 B2 的语义标签、位域角色和最终瘦身结果。
`build_v1_templates.py` 不调用 `llvm-mc`，也不重新生成 XML 映射。

### 环境与辅助脚本

- `env.sh`：把项目 `.venv/bin` 放到 `PATH` 前面，设置 `TB_ROOT`、`VIRTUAL_ENV`、
  `PYTHONNOUSERSITE`。
- `scripts/verify.sh`：检查 apt 工具、命令路径、GCC/G++/make、`llvm-mc` 的 AArch64
  编码/反汇编和 venv。
- `scripts/install_system_deps.sh`：换机器或重装系统后重新安装系统级依赖（需要 root）。

本项目所有 Python 脚本只使用标准库，不需要额外 pip 安装。

## 主要产出文件

| 文件 | 生成者 | 内容 |
| --- | --- | --- |
| `logs/inspect_schema.log` | `inspect_schema.py` 的输出（由 `tee` 保存） | 真实 JSON 结构探查日志 |
| `output/schema_notes.md` | 根据步骤一结果整理 | Schema 探查笔记和步骤二设计依据 |
| `output/a64_templates_raw.jsonl` | `extract_a64_templates.py` | 4743 行原始模板（4429 真实指令 + 314 别名） |
| `output/stats_report.md` | `extract_a64_templates.py` | 步骤二自检、覆盖、约束、重叠分析和分布统计 |
| `output/selfcheck_anomalies.json` | `extract_a64_templates.py` | 全部异常与边界情况明细 |
| `output/llvm_validation.json` | `validate_with_llvm.py` | 每条指令的 LLVM 采样校验、归因和样本明细 |
| `output/encoding_drift_check.json` | `probe_encoding_drift.py` | 全失败指令的编码漂移交叉检查 |
| `output/xml_mapping.json` | `probe_xml_mapping.py` | JSON→XML 映射、一致性检查和未匹配清单 |
| `output/a64_templates_v1.jsonl` | `build_v1_templates.py` | 4429 行 V1.0 模板（语义标签、位域角色、validation 字段） |
| `output/v1_report.md` | `build_v1_templates.py` | 任务 A/B 综合验收报告（数据来自上述全部阶段） |

## 复现命令

以下命令在项目目录改名为 `毕设——ARM模糊测试` 后的当前路径下可以直接使用。XML 目录按本机
实际解压层级给出；如果换机器后解压层级不同，修改 `XML_DIR` 即可。

```bash
cd "/home/asus/桌面/毕设——ARM模糊测试/template_builder"
source env.sh

# 步骤一：只读探查（只打印，日志用 tee 保存）
.venv/bin/python -I scripts/inspect_schema.py \
    --instructions aarchmrs_2026_09/Instructions.json \
    --features     aarchmrs_2026_09/Features.json \
    | tee logs/inspect_schema.log

# 步骤二：展平 A64 解码树，生成 raw 模板和自检报告
.venv/bin/python -I scripts/extract_a64_templates.py \
    --instructions aarchmrs_2026_09/Instructions.json \
    --features     aarchmrs_2026_09/Features.json \
    --isa A64 --out-dir output \
    | tee logs/extract_a64_templates.log

# 任务 A：LLVM 实例化校验
.venv/bin/python -I scripts/validate_with_llvm.py \
    --raw output/a64_templates_raw.jsonl \
    --out output/llvm_validation.json \
    | tee logs/validate_with_llvm.log

# 任务 A：编码漂移交叉检查
.venv/bin/python -I scripts/probe_encoding_drift.py \
    --raw output/a64_templates_raw.jsonl \
    --validation output/llvm_validation.json \
    --out output/encoding_drift_check.json \
    | tee logs/probe_encoding_drift.log

# 任务 B1：JSON → XML 映射
XML_DIR="../ISA_A64_xml_A_profile-2026-09/ISA_A64_xml_A_profile-2026-09"
.venv/bin/python -I scripts/probe_xml_mapping.py \
    --raw output/a64_templates_raw.jsonl \
    --xml-dir "$XML_DIR" \
    --out output/xml_mapping.json \
    | tee logs/probe_xml_mapping.log

# 任务 B2/B3：生成 V1.0 模板库和综合报告
.venv/bin/python -I scripts/build_v1_templates.py \
    --raw output/a64_templates_raw.jsonl \
    --validation output/llvm_validation.json \
    --mapping output/xml_mapping.json \
    --xml-dir "$XML_DIR" \
    --out output/a64_templates_v1.jsonl \
    --report output/v1_report.md \
    --instructions aarchmrs_2026_09/Instructions.json \
    --drift output/encoding_drift_check.json \
    | tee logs/build_v1_templates.log
```

`build_v1_templates.py` 的 `--instructions` 和 `--drift` 是可选参数；要完整复现当前
`v1_report.md` 的数据版本和漂移检查段落时应带上。

## 使用 V1 之前必须知道的局限

1. **模板只包含解码树层面的约束。** 移位量不能为 0、逻辑立即数必须合法等隐含操作数
   约束写在指令解码伪代码里，而开源 JSON 的 `decode` 字段全为 `null`，所以不在模板库中。
   变量位域随意取值可能得到未分配编码；`valid_sample_rate` 越低，说明这种隐含约束越强。
2. **LLVM 版本影响校验结果。** 131 条全失败指令归因于 LLVM 20.1.2 尚未支持的扩展；
   换一个 LLVM 版本，`pass_all`/`fail_all_new_feat` 的计数可能变化。
3. **60 条真实指令没有 XML 页面。** 它们在 V1 中的 `xml_file` 为 `null`，`min_el` 有
   6 条为 `UNKNOWN`，访存标签只能按分组推断，位域读写为 `UNKNOWN`。使用前先检查
   `xml_file`。
4. **系统指令的具体 EL0 权限不在这些发行包中。** 8 条 `MRS`/`MSR`/`MRRS`/`MSRR`/
   `SYS`/`SYSL`/`SYSP` 家族通用模板标为 `EL_CONDITIONAL`，具体能否在 EL0 执行取决于
   寄存器编码，后续应保守跳过。
   `MOPS`/`FPMR`/`CFLT` 等还要内核先打开使能位。
5. **`feature_logic == "expr"` 的 52 条记录**在 `condition` 中混有字段取值，`required_features`
   只是“提及的特性”，精确可用性必须按 `feature_ast` 求值。
6. **同名的位域不能用名字当键。** 例如 `PRFM`/`RPRFM` 有两个 `option` 位域；定位约束和
   位域必须以 `(start, width)` 为准。
7. 61 条 `mnemonic_2_with_variable_Q` 记录把基础形式（Q=0）和 `…2` 形式（Q=1）合并成
   一个模板，`asm_template` 只展示 `…2` 形式；77 条记录含软固定位，实例化时默认取
   `soft_value`。

完整细节和复核清单见 `stats_report.md` 第 2.7 节、`schema_notes.md` 第 13 节和
`v1_report.md` 的任务 A/B 各节。

## 基础工具

已通过 `apt` 完成系统级安装，所有请求的工具都在 `/usr` 下，可直接使用，
不需要先激活项目环境。

| 工具 | 版本 | 系统路径 |
| --- | --- | --- |
| tar | 1.35 | `/usr/bin/tar` |
| gzip | 1.13 | `/usr/bin/gzip` |
| jq | 1.7.1 | `/usr/bin/jq` |
| tree | 2.1.1 | `/usr/bin/tree` |
| Python | 3.13.3 | `/usr/bin/python3` |
| pip | 25.0 | `/usr/bin/pip3` |
| GCC | 14.2.0 | `/usr/bin/gcc` |
| G++ | 14.2.0 | `/usr/bin/g++` |
| GNU Make | 4.4.1 | `/usr/bin/make` |
| LLVM / llvm-mc | 20.1.2 | `/usr/bin/llvm-mc` |

之前为了在无 sudo 密码时先跑通流程而建立的 `toolchain/` 隔离副本已经删除，
避免同一套工具存在两份、后续管理混乱。现在统一使用系统 apt 版本。

## Python 虚拟环境

项目内的 `.venv` 用系统的 `python3 -m venv` 创建，只提供项目自己的 Python 入口；
本目录的脚本只用标准库，不需要额外安装包。

激活方式：

```bash
cd "/home/asus/桌面/毕设——ARM模糊测试/template_builder"
source env.sh
```

也可以直接调用 `.venv/bin/python -I <script>`。退出虚拟环境用 `deactivate`。

> 如果整个项目目录被重命名或移动，`.venv/bin/pip` 这种带 shebang 的入口可能仍指向
> 旧路径。本项目不依赖 pip；需要时可使用 `.venv/bin/python -m pip`，或重新创建 `.venv`。
> 目录改名后 `scripts/verify.sh` 可能在 pip 检查处失败，但所有模板构建脚本用
> `.venv/bin/python` 运行不受影响。

## 验证环境

```bash
cd "/home/asus/桌面/毕设——ARM模糊测试/template_builder"
bash scripts/verify.sh
```

脚本会检查 apt 包状态、命令路径、C/C++/Make 编译运行、`llvm-mc` 的 AArch64 编码与
反汇编，以及 venv 隔离性。正常时输出 `ALL CHECKS PASSED`。

## 目录

```text
template_builder/
├── .venv/                     # Python 3.13 虚拟环境
├── env.sh                     # 便捷激活 .venv
├── aarchmrs_2026_09/          # 从官方 tar.gz 解压出的原始 JSON 数据（未改动）
│   ├── Instructions.json      #   A64 / A32 / T32 指令树
│   ├── Features.json          #   FEAT_* 参数表
│   ├── Registers.json         #   本阶段未使用
│   ├── schema/                #   官方 JSON Schema
│   └── docs/                  #   渲染版 schema 与用户指南
├── logs/                      # 各步骤终端日志（apt 安装日志 + 各脚本 tee 输出）
├── output/                    # 模板库、自检报告、校验结果、映射和验收报告
└── scripts/
    ├── inspect_schema.py      # 步骤一：只读探查 JSON 结构
    ├── extract_a64_templates.py  # 步骤二：展平解码树、生成 raw 模板并自检
    ├── validate_with_llvm.py  # 任务 A：llvm-mc 实例化校验
    ├── probe_encoding_drift.py  # 任务 A：编码漂移交叉检查
    ├── isa_xml.py             # XML 只读访问库（被 B1 和 B2/B3 共用）
    ├── probe_xml_mapping.py   # 任务 B1：JSON → XML 映射
    ├── build_v1_templates.py  # 任务 B2/B3：语义/位域角色标注、瘦身导出、报告
    ├── verify.sh              # 无副作用环境自检
    └── install_system_deps.sh # 换机器时安装系统依赖
```

XML 发行包在 `../ISA_A64_xml_A_profile-2026-09/` 下；本机实际解压出的 XML 目录是
`../ISA_A64_xml_A_profile-2026-09/ISA_A64_xml_A_profile-2026-09/`，外层还包含
2026-06 对比版和 PDF 文件。

## 备注

- apt 安装日志在 `logs/apt-update.log` 和 `logs/apt-install.log`。
- `build-essential` 提供 GCC、G++、make、libc 开发头文件等。
- `llvm` 元包提供 `/usr/bin/llvm-mc`，实际版本为 LLVM 20.1.2。
- 原始压缩包、`aarchmrs_2026_09/` 和 XML 发行包均未修改；V1 阶段也没有改动 raw、
  `stats_report.md`、`schema_notes.md` 和提取脚本。
- 核对编码时以 `llvm-mc -show-encoding` 的实际结果为准，不要凭记忆手写参照值：
  本轮有两条凭印象录入的参照编码是错的，都被实际编码纠正了。
