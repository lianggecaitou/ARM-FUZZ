# AARCHMRS 2026-09 真实 Schema 探查笔记（步骤一）

> 数据源：`AARCHMRS_OPENSOURCE_A_profile_FAT-2026-09.tar.gz`，解压于 `template_builder/aarchmrs_2026_09/`。
> 本文档中的每个字段名和数字都来自 `scripts/inspect_schema.py` 对真实数据的探查
> （完整日志见 `logs/inspect_schema.log`），并用包内自带的 `schema/` JSON Schema 文档交叉核对。
> 没有依赖对旧版 MRS 格式的记忆。探查日期：2026-12-04。

## 1. 包内容

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `Instructions.json` | 116,678,333 B（111.3 MiB） | A64 / A32 / T32 指令树，**主数据源** |
| `Features.json` | 1,293,514 B（1.2 MiB） | 架构特性（FEAT_*）参数表 |
| `Registers.json` | 96,661,049 B（92.2 MiB） | 寄存器，本阶段不用 |
| `schema/` | 170 个小 JSON | 官方 JSON Schema（draft-04），字段含义的权威说明 |
| `docs/` | 202 个文件 | 渲染版 schema 与用户指南 |

`Instructions.json` 用 CPython `json.load` 读取约 1.4 秒、峰值内存约 313 MB，**可以整文件读入**，
不需要流式解析。

## 2. 顶层结构（`Instructions.json`）

```text
_type            : "Instruction.Instructions"
_meta            : {license, ...}
instructions     : list，3 项 —— InstructionSet: "A32"(read_width=32) / "T32"(read_width=16) / "A64"(read_width=32)
assembly_rules   : dict，3215 项，键为 rule_id
operations       : dict，2920 项，键为 operation_id
```

这是 FAT 包，三套指令集并列在 `instructions[]` 里。**提取 A64 的方法：取 `name == "A64"` 的那个
`InstructionSet`，只遍历它的 `children`，不碰 A32/T32。**

## 3. A64 解码树的节点类型（真实 `_type`）

| `_type` | 数量 | 所在深度 | 子节点类型 |
| --- | --- | --- | --- |
| `Instruction.InstructionSet` | 1 | 0 | `InstructionGroup` × 8 |
| `Instruction.InstructionGroup` | 789 | 1–3 | `InstructionGroup` × 781、`Instruction` × 4429 |
| `Instruction.Instruction` | 4429 | 3–4 | **仅** `InstructionAlias` × 314 |
| `Instruction.InstructionAlias` | 314 | 4–5 | 无（叶子） |

合计 **4743 条具体编码**（4429 真实指令 + 314 别名）。树的最大深度为 5。

A64 的 8 个顶层分组（`InstructionSet.children` 的 `name`）：
`sve`、`sme`、`reserved`、`dpimm`、`control`、`ldst`、`dpreg`、`simd_dp`。

各节点类型的键（键频率统计，所有同类节点的键集合完全一致）：

```text
InstructionSet     : _type name read_width encoding condition operation_id children
InstructionGroup   : _type name title encoding condition operation_id children
Instruction        : _type name encoding operation_id assembly condition preferred children
                     _meta decode assemble disassemble assertions properties operational_note title
InstructionAlias   : _type name operation_id assembly condition preferred _meta
```

**与任务书预设不同、需要特别注意的事实：**

- `InstructionAlias` **没有 `encoding` 键**，它复用父 `Instruction` 的全部编码；别名对编码的收窄
  （例如 `MOV` 要求 `sh == '0' && imm12 == 0`）全部写在它自己的 `condition` 里。
- A64 树里**没有** `InstructionInstance`，也没有“子指令”（`Instruction` 下挂 `Instruction`）的情况。
- `Instruction` 的 `decode` / `assemble` / `disassemble` / `assertions` / `operational_note` / `title`
  在 4429 条里**全为 null**，`properties` 全为空字典。开源包不含执行伪代码：
  `operations[*].operation` 2695 条全是字符串 `"// Not specified"`。
- 唯一有信息量的附属数据是 `_meta.encoded_in`（4429 条里 4379 条有，另 50 条没有）：
  `{ "<汇编操作数占位符>": [ {"_type":"AST.Identifier","value":"<编码字段名>"}, ... ], ... }`，
  例如 `{"<Pg>": [Identifier "Pg"], "<T>": [Identifier "size"], ...}`。

## 4. 编码位集合：`encoding`（Encodeset）

每个非别名节点都有 `encoding`，A64 共 5219 个，`width` **全部为 32**：

```json
{
  "_type": "Instruction.Encodeset.Encodeset",
  "width": 32,
  "values": [ <Bits 或 Field>, ... ]
}
```

`values[]` 的条目只有两种真实类型（schema 里还有 `ShouldBeBits`，但已被标记 deprecated，
真实数据中**出现 0 次**）：

| `_type` | 数量 | 键 |
| --- | --- | --- |
| `Instruction.Encodeset.Bits` | 28,135 | `_type range value should_be_mask` |
| `Instruction.Encodeset.Field` | 38,199 | `_type name range value should_be_mask` |

- `range`：`{"_type": "Range", "start": <最低位号>, "width": <位数>}`，覆盖位 `start+width-1 : start`。
- `value`：`{"_type": "Values.Value", "value": "'0101'", "meaning": null}`。
  真实数据里位串**只有**单引号二进制一种写法（`'0101'` 46,172 个、含 `x` 的 `'01x1'` 20,162 个），
  schema 允许的 `0b` / `0x` 前缀写法**出现 0 次**。位串最高位在前，对应 `range` 的最高位。
- `should_be_mask`：同样是 `Values.Value` 位串，`'1'` 表示该位是 **should-be（软固定）位**。
  schema 原文：*"The value given is what the individual bits should hold, architecturally, but the actual
  value present may differ."* 即对应 Arm 手册里的 `(0)` / `(1)` 写法——不参与译码，但软件应按要求取值。
- 所有 66,334 个条目的位串长度都等于 `range.width`，无一例外。

### 4.1 一个条目里每个位的语义

| `value` 位 | `should_be_mask` 位 | 含义 |
| --- | --- | --- |
| `0`/`1` | `0` | **强固定位**（参与译码） |
| `0`/`1` | `1` | **软固定位**（should-be，记入 `soft_mask`/`soft_value`） |
| `x` | 任意 | **变量位**（只有 `Field` 会出现 `x`，`Bits` 从不含 `x`） |

`Field` 的值形态（38,199 个）：全 `x` 20,002 个；全固定 17,933 个（**带名字的固定域，同样产生强固定位**，
如 `sf='1'`）；混合 160 个（如 `op2` 15:10 = `'000xxx'`，高 3 位固定、低 3 位变量）；
全固定且 `should_be_mask` 含 1 的 104 个（如 `SMULH` 的 `Ra='11111'`、`LDXP` 的 `Rs='11111'`、
`FCMP` 的 `Rm='00000'`）。

含软固定位的条目共 **105** 个：104 个 `Field` + 1 个 `Bits`（`control/exception/TENTER`，位 16:12）。

### 4.2 父子合并的真实情况（按位模拟，每个节点相对祖先的已合并状态）

| 事件 | 次数 |
| --- | --- |
| 冗余重述（子节点与祖先位值相同） | 60,824 |
| 细化：未定 → 强固定 0 / 1 | 14,656 / 12,128 |
| 细化：未定 → 软固定 s0 / s1 | 65 / 450 |
| **冲突**（强固定值不一致） | **0** |
| 子节点写 `x` 但祖先已固定 | **0** |
| 软 → 硬升级 / 硬 → 软降级 | **0** |
| 同一节点内部两个条目位重叠 | **0** |

结论：数据非常干净，父子之间只有“冗余重述”和“细化”两种关系。

### 4.3 字段名不能作为合并键（关键）

同一个字段名在不同层级指向完全不同的位区间。例如：

```text
A64 根           : op0 = 31:31        op1 = 28:25
sve              : op0 = 31:29        Bits 28:25='0010'      op1 = 24:17     op2 = 15:10     op3 = 4:4
sve_int_pred_bin : op0 = 20:18        op2 = 15:10 = '000xxx'
..._arit_0       : size = 23:22  opc = 18:16  Pg = 12:10  Zm = 9:5  Zdn = 4:0
```

因此合并必须**按位**进行；变量位的名字取**最深层**（最具体）命名它的 `Field`。
`UDF` 里甚至有一个叫 `op1` 的 Field 占据 24:16，与根节点的 `op1`(28:25) 毫无关系。

4429 条 `Instruction` 叶子的显式覆盖（沿路径被任何条目触及的位）**全部是 32/32**，
即不存在“从未被定义”的位。

## 5. 条件字段 `condition`（FEAT_* 与位域约束）

`condition` 出现在 `InstructionSet`(1) / `InstructionGroup`(789) / `Instruction`(4429) /
`InstructionAlias`(314) 上，**没有 null**。它是 AST 表达式，真实出现过的节点类型：

| AST `_type` | 键 | 出现次数 |
| --- | --- | --- |
| `AST.Identifier` | `value` | 7576（字段名或 `FEAT_*` 名） |
| `AST.Function` | `name arguments parameters` | 6803 |
| `AST.BinaryOp` | `left op right` | 3251 |
| `AST.Bool` | `value` | 863 |
| `Values.Value` | `value meaning` | 705（如 `'11'`） |
| `AST.UnaryOp` | `op expr` | 23（`!`） |
| `AST.Set` | `values` | 22（配合 `IN`） |
| `AST.Integer` | `value` | 10 |
| `AST.SquareOp` | `var arguments` | 4（`opc[1]` 取字段内某一位） |

运算符：`||` 1473、`&&` 1041、`==` 418、`!=` 282、`IN` 22、`!` 23、`<` 8、`>` 1、`>=` 2、`+` 2、`::` 2。
函数名：`IsFeatureImplemented` 6753，其余（`UInt`、`BitCount`、`BFXPreferred`、`MoveWidePreferred`、
`SVEMoveMaskPreferred`、`IsZero`、`IsOnes`、`SysOp*`）只出现在别名的 `preferred` 里。

### 5.1 `condition` 的两类内容

| 节点类型 | 常量 `true` | 仅特性 | 特性 + 位域约束 |
| --- | --- | --- | --- |
| `Instruction` | 295 | 3860 | **274** |
| `InstructionGroup` | 285 | 492 | **12** |
| `InstructionAlias` | 25 | 106 | **183** |
| `InstructionSet` | 1 | 0 | 0 |

**特性原子**：`IsFeatureImplemented(FEAT_X)`，可用 `&&` / `||` 组合，典型形式如
`(IsFeatureImplemented(FEAT_SVE) || IsFeatureImplemented(FEAT_SME))`（顶层为 `||` 的节点有 1270 个）。
A64 条件里共引用 **125 个不同的 `FEAT_*`**，全部能在 `Features.json` 的 `parameters` 里找到。
**没有**取反的特性原子（`!IsFeatureImplemented(...)` 出现 0 次）。

**位域约束**：以编码字段名为左值的比较，是对编码空间的进一步限制，例如：

```text
sve/sve_int_log_imm           (InstructionGroup)   (FEAT_SVE || FEAT_SME) && (opc != '11')
.../sve_int_bin_pred_arit_0/dup_z_r_bhs_          (FEAT_SVE || FEAT_SME) && (size != '11')
.../cpy_z_p_i_/fmov_z_p_0_    (Alias)             (FEAT_SVE || FEAT_SME) && (imm8 == '00000000') && (sh == '0')
control/pstate/MSR_SI_pstate                      !((op1 == '000') && (op2 IN {'00x', '010'}))
dpimm/addsub_imm/ADD_64/MOV    (Alias)             (sh == '0') && (imm12 == '000000000000')
```

分组上的位域约束对该分组下所有后代生效；别名上的位域约束是别名成立的前提（相对父指令进一步收窄编码）。

`preferred` 只在 `InstructionAlias` 上非 null（314 个，全部非空），是“反汇编时是否优先显示该别名”的
条件，**不是编码约束**；`Instruction.preferred` 4429 个全为 null。

## 6. 汇编层

`Instruction` 与 `InstructionAlias` 都有 `assembly`（4743 个）：

```json
{"_type": "Instruction.Assembly",
 "description": {"_type": "Description", "before": null, "after": null},
 "symbols": [ {"_type": "Instruction.Symbols.Literal", "value": "ADD"},
              {"_type": "Instruction.Symbols.RuleReference", "rule_id": "SPACE"}, ... ]}
```

`description.before/after` 全为 null。所有节点的首符号都是 `Literal`（即助记符），共 1689 种，只含字母数字。

`RuleReference.rule_id` 指向顶层 `assembly_rules[rule_id]`，共引用 903 个不同规则，**全部能找到**。
规则有三种真实类型：

| `_type` | 数量 | 键 | 渲染方式 |
| --- | --- | --- | --- |
| `Instruction.Rules.Token` | 7 | `_type default pattern` | 用 `default`（`SPACE`→`"  "`，`COMMA`→`", "`） |
| `Instruction.Rules.Rule` | 2488 | `_type display symbols assemble disassemble condition description` | `display` 为字符串(918 个)时直接用；为 null(1570 个)时递归渲染 `symbols.symbols` |
| `Instruction.Rules.Choice` | 720 | `_type choices display description` | `display` 为字符串(493 个，如 `"<Xd|SP>"`)时直接用；为 null(227 个)时按 `[候选1|候选2]` 渲染 |

规则的 `assemble` / `disassemble` 全为 null；`Rule.condition` 2174 个为 `true`、314 个为其他表达式。

## 7. 操作层

- 每条 `Instruction` / `InstructionAlias` 都有 `operation_id`，**全部**能在顶层 `operations` 里找到。
- `operations` 2920 条：`Instruction.Operation` 2695 个（键 `_type brief decode description operation title`，
  `decode` 为 null，`operation` 为 `"// Not specified"`）；`Instruction.OperationAlias` 225 个
  （键 `_type brief description operation_id title`，其 `operation_id` 指回真正的 `Operation`）。
- `InstructionSet` / `InstructionGroup` 的 `operation_id` 全为 null。

## 8. `Features.json`

```text
_type       : "Features"
_meta       : {license, ...}
constraints : list，1 项
parameters  : list，430 项，全部为 Parameters.Boolean
              键: _type configured_by constraints description name title values
```

`parameters[*].name` 即 `FEAT_*` 名；`constraints` 是 `FEAT_A ==> FEAT_B` 之类的 `AST.BinaryOp` 链，
本阶段只用来校验 A64 引用的特性名是否存在。

## 9. 任务书中的名称与真实字段的对应

| 任务书里的提法 | 2026-09 版真实结构 |
| --- | --- |
| `InstructionSet` / `InstructionGroup` / `Instruction` / `InstructionAlias` | 名称完全一致（命名空间 `Instruction.`） |
| `encodeset` / `values` / `Range` / `Field` / `Bits` | `node.encoding.values[]`，条目 `_type` 为 `Instruction.Encodeset.Bits` / `.Field`，`range` 为 `{"_type":"Range","start","width"}` |
| `should_be_mask` | 真实存在，是 `Bits`/`Field` 的必备键，值为 `Values.Value` 位串 |
| `(0)` / `(1)` 软固定位 | 就是 `should_be_mask='1'` 且 `value` 为 `0`/`1` 的位 |
| `FEAT_*` 条件字段 | `node.condition`（AST），特性原子为 `AST.Function` `IsFeatureImplemented` |
| 位域“局部禁用/约束值” | 不在 encodeset 里，而在 `condition` 中以字段名比较的形式出现 |
| 汇编模板字段 | `node.assembly.symbols` + 顶层 `assembly_rules` + `node._meta.encoded_in` |
| 关联解码/执行操作 ID | `node.operation_id` → 顶层 `operations` |

## 10. 由以上事实确定的步骤二设计

1. **只遍历 `name == "A64"` 的 `InstructionSet`**，递归 DFS；带 `encoding` 的节点按位合并，
   `InstructionAlias` 不合并编码，直接继承父指令的合并结果。
2. **按位状态机**（32 个位，每位取 `未定 / 强0 / 强1 / 软0 / 软1 / 变量`）：
   祖先未定 → 取子节点；祖先与子节点同值 → 冗余；强固定值不一致 → 记为冲突并报警（探查结果为 0）；
   子节点写 `x` 而祖先已固定 → 保留祖先值并记录（探查结果为 0）。
3. `mask` / `fixed` 只收强固定位（`Bits` 和全固定 `Field` 一视同仁）；`soft_mask` / `soft_value`
   只收 `should_be_mask='1'` 的位；二者严格分开。
4. `bitfields` 由合并后的变量位按“最深层字段名 + 连续位”切分，区间取变量位的实际范围。
5. `condition` 沿路径做合取：拆 `&&` 后，纯特性的合取项归入特性部分，其余以字段名为左值的合取项归入
   `field_constraints`（保留 `expr` 字符串和原始 AST），并按“提出该约束的节点”当时的字段视图解析出位区间。
   无法解析的记入异常，不静默丢弃。约束在具体编码上由通用 AST 求值器判定
   （支持 `!`、`&&`、`||`、`==`、`!=`、`IN`、`::`、`UInt()`），本数据中 668 条约束全部可求值。
6. 特性部分输出三样东西：`required_features`（出现过的全部 `FEAT_*`）、`feature_clauses`（CNF 子句，
   每个子句内任一特性成立即可，子句间为合取；`(A && B) || C` 这类表达式按分配律机械展开）、
   `feature_ast`（各来源节点的原始特性 AST）。`feature_logic` 取 `all_of` / `any_of` / `mixed` / `none` / `expr`；
   `expr` 表示条件里混有位域取值（如 `(sz == '0') || FEAT_SME_I16I64`），无法拆成“特性 AND 位域”，
   必须按 `feature_ast` 求值。脚本会穷举特性实现组合，验证 `feature_clauses` 与原始 AST 等价。
7. `asm_template` 按 §6 的渲染规则生成并压缩空白（`Choice` 无 `display` 时渲染为 `[候选1|候选2]`）；
   `mnemonic` 取渲染后模板开头的连续字母数字；同时保留原始 `asm_symbols` 和 `asm_operands`
   （来自 `_meta.encoded_in`）。
8. `uid` 直接用全局唯一的路径（探查确认全路径无重复）。

## 11. 复现

```bash
cd "/home/asus/桌面/ARM模糊测试/template_builder"
.venv/bin/python -I scripts/inspect_schema.py \
    --instructions aarchmrs_2026_09/Instructions.json \
    --features      aarchmrs_2026_09/Features.json | tee logs/inspect_schema.log
```

## 12. 输出记录格式（`a64_templates_raw.jsonl`，每行一条）

一条记录对应一个具体的编码模板：`Instruction`（`is_alias=false`）或 `InstructionAlias`（`is_alias=true`）。

| 字段 | 含义 |
| --- | --- |
| `uid` | 全局唯一路径，如 `A64/dpimm/addsub_imm/ADD_64_addsub_imm`；别名是父路径再加别名名 |
| `isa` / `node_type` / `is_alias` / `name` / `depth` | 身份信息；`name` 是节点名，通常形如 `ADD_64_addsub_imm` |
| `mnemonic` | 渲染后汇编模板开头的连续字母数字，如 `ADD`、`FCVTN2` |
| `group_path` / `top_group` | 从顶层分组到父分组的名字列表；`top_group` 即 `group_path[0]`（`sve` / `sme` / `dpimm` / …） |
| `parent_uid` / `alias_of` | 别名才有：父指令的 `uid` 和名字 |
| `required_features` | 条件中出现的全部 `FEAT_*`（排序去重） |
| `feature_logic` | `all_of` / `any_of` / `mixed` / `none` / `expr`（含义见 §10 第 6 点） |
| `feature_clauses` | CNF 子句列表；`feature_logic == "expr"` 时为 `null` |
| `feature_expr` | 特性条件的可读字符串 |
| `feature_ast` | `[{source, expr, ast}]`：各来源节点保留的原始特性 AST（已去重） |
| `own_condition` | 本节点自身的 `condition`（`expr` 与原始 `ast`） |
| `condition_chain` | 从 ISA 根到本节点每一级的 `{source, node_type, expr}` |
| `field_constraints` | 位域约束列表，见下表 |
| `encoding.mask` / `fixed` | 强固定位掩码与取值（8 位十六进制） |
| `encoding.soft_mask` / `soft_value` | 软固定位（should-be）掩码与取值，与 `mask` 不重叠 |
| `encoding.unspecified_mask` | 沿路径从未被定义的位；本数据中全为 0 |
| `encoding.bitstring` | 31→0 的 32 字符串：`0`/`1` 强固定、`s` 软固定、`x` 变量、`?` 未定义 |
| `encoding.soft_bits` | `[{bit, value}]`，软固定位的逐位列表 |
| `bitfields` | `[{name, start, width, hibit, declared_range, source, constraints}]`；`constraints` 是 `field_constraints` 的下标 |
| `asm_template` / `asm_symbols` / `asm_operands` | 汇编模板字符串、原始符号流、`_meta.encoded_in` 给出的操作数→字段映射 |
| `operation_id` / `operation_type` / `base_operation_id` | 关联的 `Operation` / `OperationAlias`；别名的 `base_operation_id` 指回真正的操作 |
| `preferred` | 别名的“优先反汇编”条件（`expr` + `ast`），不是编码约束；真实指令为 `null` |
| `merge_events` | 本条路径上按位合并事件的计数 |

`field_constraints[i]` 的字段：

| 字段 | 含义 |
| --- | --- |
| `kind` | `cmp`（`字段 == / != 位串`）、`in`（`字段 IN {位串…}`）或 `expr`（其他表达式） |
| `expr` / `ast` | 可读字符串与原始 AST |
| `fields` / `ranges` | 引用到的字段名，以及提出该约束的节点处解析出的位区间 |
| `range` | `cmp` / `in` 时左值字段的位区间 |
| `source` / `node_type` | 提出该约束的节点（分组上的约束会被所有后代继承） |
| `attached_bitfields` | 与该约束位区间有重叠的本条记录的位域名 |
| `status` | `restrictive`（真正排除了取值）/ `always_true`（已被固定位满足，无约束力）/ `always_false` / `unknown` |

## 13. 已知局限与数据特点（步骤二实现和验证时确认）

1. **模板不含隐含的操作数合法性规则。** JSON 只描述解码树：固定位、变量位域、`condition` 里显式的
   `==` / `!=` / `IN`。而“移位量不能为 0”“窄化/加宽指令的元素大小组合”“立即数编码必须合法”
   这类规则写在各指令的解码伪代码里，开源包的 `decode` 字段全为 null，所以不在模板库中。
   在变量位域里随意取值可能得到未分配编码，下一阶段的实例化校验必须处理。
2. **`feature_logic == "expr"` 的 52 条记录**（都在 `sme` 分组）：可用性依赖位域取值与特性的组合。
3. **`HINT #<imm>` 与具名 hint 重叠。** `control/hints/HINT_HM_hints` 的编码空间包含 `NOP`、`YIELD`、
   `WFE`、`DGH` 等具名 hint，这是体系结构本身的设计（通用形式覆盖全部 hint 编码）。
   做差分测试时同一个编码会匹配两条模板。
4. **位域约束不可省略。** 4429 条真实指令两两比较有 199 组编码空间相交，其中 165 组完全靠
   `field_constraints` 分开（例如 SVE 的 `FADD` 用 `size != '00'` 让出 BFloat16 变体 `BFADD` 的编码）。
5. **`…2` 形式与基础形式合并。** 61 条 AdvSIMD 模板（`XTN2`、`ADDHN2`、`SADDL2` …）的 Q 位是变量域：
   Q=0 是基础形式（`XTN`），Q=1 才是 `…2` 形式，而 `asm_template` 只展示了 `…2`。
6. **同名位域。** `PRFM` / `RPRFM`（寄存器偏移形式）各有两个叫 `option` 的位域（位 15 和位 13），
   引用位域要同时用 `start` / `width`。
7. **没有执行伪代码。** `operations[*].operation` 全是 `"// Not specified"`，寄存器读写角色无法从本包得到。
8. **人工核对时不要凭记忆写参照编码。** 本轮两条参照编码（SVE `ADD` 谓词形式、SVE 逻辑立即数）的
   位布局都与印象不同，最后以 `llvm-mc -show-encoding` 的实际编码为准。
