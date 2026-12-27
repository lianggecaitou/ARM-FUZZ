# A64 指令模板库自检与验收报告

- 生成时间：2026-12-04 01:34:20
- 数据源：`aarchmrs_2026_09/Instructions.json`
  sha256 `ef75f3ec02df1b9b9c0612f4ea259d6710ac3de686b097d8f9c83d1d97aa800a`
- 数据版本：AARCHMRS_OPENSOURCE_A_profile_FAT-2026-09；仅提取 `A64` 指令集
- 提取脚本：`scripts/extract_a64_templates.py`；探查依据：`output/schema_notes.md`
- 输出文件：`output/a64_templates_raw.jsonl`（4743 行）

## 1. 总览

| 项目 | 数值 |
| --- | --- |
| A64 总编码条数 | 4743 |
| 真实指令 `is_alias=false` | 4429 |
| 别名 `is_alias=true` | 314 |
| 遍历的节点数（InstructionSet / InstructionGroup / Instruction / InstructionAlias） | 1 / 789 / 4429 / 314 |
| 不同的 (mask, fixed) 形态数（仅真实指令） | 4429 |
| 含软固定位的记录数（真实指令 + 别名） / 软固定位总数（真实指令） | 77 / 515 |
| 含 `FEAT_*` 依赖的记录数 | 4346 |
| 含位域约束的记录数 / 其中有实际约束力的 | 469 / 404 |
| 真实指令的 bitfield 总数 | 16246 |

## 2. 32 位比特完整性检查

### 2.1 单条记录内部一致性

| 检查项 | 结果 |
| --- | --- |
| `mask`、`fixed`、`soft_mask`、`soft_value`、`unspecified_mask` 均为 8 位十六进制 | 通过（0 个异常） |
| `mask & soft_mask == 0`（强固定与软固定不重叠） | 通过（0 个异常） |
| `fixed & ~mask == 0`（fixed 只落在 mask 上） | 通过（0 个异常） |
| `soft_value & ~soft_mask == 0`（soft_value 只落在 soft_mask 上） | 通过（0 个异常） |
| 各 `bitfields` 互不重叠 | 通过（0 个异常） |
| `bitfields` 与 `mask` 不重叠（强固定位与位域无覆盖冲突） | 通过（0 个异常） |
| `bitfields` 与 `soft_mask` 不重叠 | 通过（0 个异常） |
| `bitfields` 的 start/width/hibit 自洽且在 0..31 内 | 通过（0 个异常） |
| `unspecified_mask` 等于未被覆盖的位 | 通过（0 个异常） |
| `bitstring` 与掩码一致 | 通过（0 个异常） |
| `uid` 全局唯一 | 通过（0 个异常） |
| 每条别名都有真实指令作父节点，且编码字段与父节点完全相同 | 通过（0 个异常） |
| `required_features` 都存在于 `Features.json` | 通过（0 个异常） |
| `feature_clauses` 与保留的原始特性 AST 语义等价（穷举特性实现组合） | 通过（0 个异常） |
| `operation_id` 都能在 `operations` 中找到 | 通过（0 个异常） |
| 回读 JSONL：行数一致、必需键齐全、`is_alias` 为布尔值 | 通过（0 个异常） |

### 2.2 父子节点合并（合法细化已正确处理，非法冲突报警）

| 合并事件（按真实指令统计） | 次数 | 说明 |
| --- | --- | --- |
| 冗余重述 | 94035 | 子节点与祖先位值相同 |
| 细化：未定 → 强固定 / 软固定 | 0 / 0 | 合法细化；本数据中为 0，因为根节点和各分组层先把大块位声明成变量字段（op0、op1 …），每个位都是先成为变量位，再在更深层被固定或改名 |
| 细化：未定 → 变量位 | 141728 | 合法细化 |
| 变量位被更深层字段重新命名 | 136267 | 合法，取最深层的字段名 |
| 变量位被更深层固定为强固定 / 软固定 | 76394 / 515 | 合法细化 |
| 软固定升级为强固定 | 0 | 合法细化 |
| **冲突：父子固定值不一致** | 0 | **非法，已报警** |
| **子节点写 x 但祖先已固定** | 0 | **异常，已报警** |

### 2.3 覆盖完整率（`mask | soft_mask | all_bitfields_mask`）

- 覆盖完整（32/32 位）的记录：**4743 / 4743**，完整率 **100.00%**
- 存在未定义位（`unspecified_mask != 0`）的记录：0
- 未完整覆盖的异常样例：**无**。每条编码沿路径合并后 32 位全部被显式定义。

### 2.4 位域约束（来自 `condition`）

| 约束状态 | 条数 | 含义 |
| --- | --- | --- |
| always_true | 172 | 在当前模板的所有编码上恒成立（已被固定位满足，无约束力） |
| restrictive | 496 | 真正排除了一部分编码，实例化时必须遵守 |
| always_false | 0 | 与固定位矛盾，模板不可满足（已报警） |
| unknown | 0 | 求值器不支持的构造，保留原始 AST 供后续处理（本数据中为 0） |

- 按记录：无约束 4274，约束可满足 469，不可满足 0，无法完全求值 0

### 2.5 模板间重叠（信息性，不计入异常）

- 4429 条真实指令模板两两比较，编码空间相交的组合：199（其中 `mask`、`fixed` 完全相同的 0 组）
- 判定结果：被位域约束**完全分开** 165 组；约束后**仍相交** 34 组；无法判断 0 组
- “被约束分开”指一条模板用 `!=`、`IN` 等约束排除掉的取值，恰好是另一条模板所占的子空间（见下方样例）。这正说明实例化时必须遵守 `field_constraints`，否则会生成落入其他指令的编码。
- “仍相交”的 34 组按特性条件分：7 组双方都没有特性条件（无条件重叠）；27 组只有一方带特性条件；0 组双方都有特性条件且名字不相交；0 组特性名有交集。它们是否构成真实的译码冲突，取决于两条模板的特性条件能否同时成立，本阶段只列出、不下结论。
- 参与仍相交组合最多的模板（名称：出现次数）：HINT_HM_hints：34，NOP_HI_hints：1，YIELD_HI_hints：1，WFE_HI_hints：1，WFI_HI_hints：1，SEV_HI_hints：1，SEVL_HI_hints：1，DGH_HI_hints：1
- 相交组合按顶层分组：control / control=74，ldst / ldst=57，sme / sme=26，simd_dp / simd_dp=24，sve / sve=18
- 仍相交组合按顶层分组：control / control=34
- 仍相交：双方都没有特性条件（最多 8 组）：
  - `control/hints/NOP_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/YIELD_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/WFE_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/WFI_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/SEV_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/SEVL_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/CSDB_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`true` / `true`；约束：无 / 无；公共编码：1
- 仍相交：只有一方带特性条件（最多 8 组）：
  - `control/hints/DGH_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_DGH)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/XPACLRI_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_PAuth)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/PACIA1716_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_PAuth)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/PACIB1716_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_PAuth)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/AUTIA1716_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_PAuth)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/AUTIB1716_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_PAuth)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/ESB_HI_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_RAS)` / `true`；约束：无 / 无；公共编码：1
  - `control/hints/PSB_HC_hints` ⟷ `control/hints/HINT_HM_hints`
    - 特性：`IsFeatureImplemented(FEAT_SPE)` / `true`；约束：无 / 无；公共编码：1
- 被位域约束分开（最多 8 组）：
  - `sve/sve_perm_unpred_d/sve_int_perm_dup_r/dup_z_r_bhs_` ⟷ `sve/sve_perm_unpred_d/sve_int_perm_dup_r/dup_z_r_d_`
    - 特性：`(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))` / `(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))`；约束：["(size != '11')"] / 无；公共编码：0
  - `sve/sve_perm_pred/sve_int_perm_cpy_r/cpy_z_p_r_bhs_` ⟷ `sve/sve_perm_pred/sve_int_perm_cpy_r/cpy_z_p_r_d_`
    - 特性：`(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))` / `(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))`；约束：["(size != '11')"] / 无；公共编码：0
  - `sve/sve_intx_cons_widening/sve_intx_cons_mul_long/pmullb_z_zz_q` ⟷ `sve/sve_intx_cons_widening/sve_intx_cons_mul_long/pmullb_z_zz_`
    - 特性：`IsFeatureImplemented(FEAT_SVE_PMULL128)` / `(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE2))`；约束：无 / ["(size != '00')"]；公共编码：0
  - `sve/sve_intx_cons_widening/sve_intx_cons_mul_long/pmullt_z_zz_q` ⟷ `sve/sve_intx_cons_widening/sve_intx_cons_mul_long/pmullt_z_zz_`
    - 特性：`IsFeatureImplemented(FEAT_SVE_PMULL128)` / `(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE2))`；约束：无 / ["(size != '00')"]；公共编码：0
  - `sve/sve_fp_clamp/sve_fp_clamp/fclamp_z_zz_` ⟷ `sve/sve_fp_clamp/sve_fp_clamp/bfclamp_z_zz_`
    - 特性：`(IsFeatureImplemented(FEAT_SME2) || IsFeatureImplemented(FEAT_SVE2p1))` / `IsFeatureImplemented(FEAT_SVE_B16B16)`；约束：["(size != '00')"] / 无；公共编码：0
  - `sve/sve_fp_unpred/sve_fp_3op_u_zd/fadd_z_zz_` ⟷ `sve/sve_fp_unpred/sve_fp_3op_u_zd/bfadd_z_zz_`
    - 特性：`(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))` / `IsFeatureImplemented(FEAT_SVE_B16B16)`；约束：["(size != '00')"] / 无；公共编码：0
  - `sve/sve_fp_unpred/sve_fp_3op_u_zd/fsub_z_zz_` ⟷ `sve/sve_fp_unpred/sve_fp_3op_u_zd/bfsub_z_zz_`
    - 特性：`(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))` / `IsFeatureImplemented(FEAT_SVE_B16B16)`；约束：["(size != '00')"] / 无；公共编码：0
  - `sve/sve_fp_unpred/sve_fp_3op_u_zd/fmul_z_zz_` ⟷ `sve/sve_fp_unpred/sve_fp_3op_u_zd/bfmul_z_zz_`
    - 特性：`(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))` / `IsFeatureImplemented(FEAT_SVE_B16B16)`；约束：["(size != '00')"] / 无；公共编码：0

### 2.6 全部异常与边界情况

所有未静默处理的边界情况都记录在 `output/selfcheck_anomalies.json`。
| 类别 | 内部名 | 数量 | 首个样例 |
| --- | --- | --- | --- |
| 助记符以 2 结尾但 Q 位是变量域（基础形式与 …2 形式被合并成一个模板） | mnemonic_2_with_variable_Q | 61 | {"uid": "A64/simd_dp/asimdsame2/FCVTN_asimdsame2_H", "mnemonic": "FCVTN2"} |
| 同一合取项混有特性与位域取值，整条按原始 AST 求值 | mixed_feature_field_atom | 52 | {"uid": "A64/sme/mortlach_multi_array_1a/mortlach_multi2_zz_za_mla_long_long_sm/smlall_za_zzv_2x1", "expr": "((sz == '0') \|\| IsFeatureImplemented(FEAT |
| 无法结构化的复杂位域约束（保留原始 AST） | complex_field_constraint | 16 | {"uid": "A64/control/pstate/MSR_SI_pstate", "expr": "!((op1 == '000') && (op2 IN {'00x', '010'}))"} |
| 同一条记录内有同名但不相邻的位域（数据本身如此） | duplicate_bitfield_name | 2 | {"uid": "A64/ldst/ldst_regoff/PRFM_P_ldst_regoff", "names": {"option": 2}, "ranges": [["option", 13, 1], ["option", 15, 1]]} |

### 2.7 已知局限（使用模板库之前必须知道）

1. **模板只包含解码树层面的约束。** 各指令隐含的操作数合法性规则（移位量不能为 0、窄化/加宽指令的元素大小组合、立即数编码必须合法等）写在指令的解码伪代码里，而本开源包中 `decode` 字段全为 null，所以这些规则**不在**模板库中。在模板的变量位域里随意取值，可能得到体系结构上未分配的编码。后续阶段用 `llvm-mc` 之类的工具做实例化校验时必须处理这一点。
2. `feature_logic == "expr"` 的记录（52 条）：`condition` 里混有位域取值（如 `(sz == '0') || FEAT_xxx`），`required_features` 只是“提及的特性”，精确的可用性必须按 `feature_ast` 里的原始 AST 求值。
3. 77 条记录含软固定位：这些位不参与译码（`mask` 中为 0），实例化时应取 `soft_value` 的值。
4. 开源包不含执行伪代码：`operations[*].operation` 全是 `"// Not specified"`，寄存器读写角色需要下一阶段另行标注。
5. 2 条记录内有两个同名但不相邻的位域（`PRFM`/`RPRFM` 寄存器偏移形式的两个 `option`），引用位域时请用 `start`/`width` 而不是只用名字。
6. 61 条记录的助记符以 `2` 结尾但 Q 位是变量域：数据把基础形式（Q=0）与 `…2` 形式（Q=1）合并成了一个模板，`asm_template` 只展示了 `…2` 形式。

## 3. 数据规模与分布统计

### 3.1 按顶层分组

| 顶层分组 | 指令族 | 真实指令 | 别名 | 合计 | 占比 | 含 FEAT 依赖 |
| --- | --- | --- | --- | --- | --- | --- |
| sve | SVE | 1346 | 35 | 1381 | 29.1% | 1381 |
| ldst | 访存 | 1015 | 76 | 1091 | 23.0% | 951 |
| simd_dp | SIMD / 浮点 | 867 | 9 | 876 | 18.5% | 876 |
| sme | SME | 842 | 30 | 872 | 18.4% | 872 |
| control | 系统 / 控制 / 异常 | 163 | 71 | 234 | 4.9% | 189 |
| dpreg | 标量整数（寄存器） | 151 | 50 | 201 | 4.2% | 63 |
| dpimm | 标量整数（立即数） | 44 | 43 | 87 | 1.8% | 14 |
| reserved | 永久未定义 | 1 | 0 | 1 | 0.0% | 0 |

### 3.2 SVE / SME 分组内按特性依赖划分

签名为该记录 `required_features` 的排序拼接；`any_of` 表示其中任一特性成立即可（见记录的 `feature_logic` / `feature_clauses`）。

| 分组 | 特性签名 | 真实指令数 |
| --- | --- | --- |
| sve | FEAT_SME\|FEAT_SVE | 551 |
| sve | FEAT_SME\|FEAT_SVE2 | 254 |
| sve | FEAT_SVE | 178 |
| sve | FEAT_SME2p2\|FEAT_SVE2p2 | 88 |
| sve | FEAT_SME2p1\|FEAT_SVE2p1 | 41 |
| sve | FEAT_SME2\|FEAT_SVE2p1 | 37 |
| sve | FEAT_SVE2 | 23 |
| sve | FEAT_SME2p3\|FEAT_SVE2p3 | 22 |
| sve | FEAT_SVE_B16B16 | 16 |
| sve | FEAT_FPv2\|FEAT_SME2p3\|FEAT_SVE2p3 | 14 |
| sve | FEAT_FP8FMA\|FEAT_SSVE_FP8FMA\|FEAT_SVE2 | 12 |
| sve | FEAT_FP8\|FEAT_SME2\|FEAT_SVE2 | 12 |
| sve | FEAT_SVE_AES2 | 10 |
| sve | FEAT_SVE2p1 | 10 |
| sme | FEAT_SME2 | 344 |
| sme | FEAT_SME_MOP4 | 72 |
| sme | FEAT_SME2\|FEAT_SVE2p1 | 64 |
| sme | FEAT_SME2\|FEAT_SME_I16I64 | 58 |
| sme | FEAT_SME | 39 |
| sme | FEAT_SME_I16I64\|FEAT_SME_MOP4 | 32 |
| sme | FEAT_SME2p1 | 27 |
| sme | FEAT_SME_B16B16 | 18 |
| sme | FEAT_SME2\|FEAT_SVE_B16B16 | 18 |
| sme | FEAT_SME_F8F32 | 17 |
| sme | FEAT_SME_F8F16 | 16 |
| sme | FEAT_SME_F16F16 | 16 |
| sme | FEAT_SME2\|FEAT_SME_F64F64 | 16 |
| sme | FEAT_FP8\|FEAT_SME2 | 16 |

### 3.3 按二级分组

- **sve**（1381）：sve_memcld=122，sve_mem64=82，sve_intx_by_indexed_elem=71，sve_mem32=66，sve_countelt=62，sve_fp_zeroing_unary=50，sve_fp_unary=50，sve_intx_predicated=44，sve_intx_narrowing=42，sve_fp_pred=32，sve_int_pred_un=30，sve_intx_cons_widening=30，sve_perm_pred=28，sve_intx_muladd_unpred=24，sve_int_pred_bin=22，sve_memst_si=22，sve_fp_unary_unpred=20，sve_while_pn=19，sve_int_pred_red=18，sve_int_pred_shift=18，sve_intx_acc=18，sve_perm_unpred_d=17，sve_intx_crypto=17，sve_cmpvec=16，sve_pred_count_b=16，sve_memcst_nt=16，sve_pred_gen_a=15，sve_intx_constructive=15，sve_memst_cs=15，sve_wideimm_unpred=14，sve_memst_ss2=14，sve_cmpgpr=12，sve_fp_fma_w_by_indexed_elem=12，sve_fp_fma_w=12，sve_memst_ss=12，sve_int_unpred_logical=11，sve_fp_unpred=11，sve_fp_fma=10，sve_perm_predicates=9，sve_pred_gen_d=9，sve_int_unpred_arit=8，sve_int_unpred_arit_b=8，sve_intx_histseg_lut=8，sve_fp_fma_by_indexed_elem=8，sve_memsst_nt=8，sve_fp_cmpvev=7，sve_int_unpred_shift=6，sve_alloca=6，sve_perm_inter_long=6，sve_perm_inter=6，sve_cmpsimm=6，sve_pred_gen_c=6，sve_fp_fcvt2z=6，sve_fp_pred_maxmin=6，sve_fp_fcvt2=6，sve_fp_fastreduce_1=6，sve_fp8_fma_w=6，sve_fp_cmpzero=6，sve_perm_quads_b=5，sve_fp_pairwise=5，sve_fp_fastreduceq=5，sve_fp_fastreduce=5，sve_int_muladd_pred=4，sve_index=4，sve_maskimm=4，sve_cmpuimm=4，sve_pred_gen_b=4，sve_pred_count_a=4，sve_fp_fmul_by_indexed_elem=4，sve_fp8_fma_ww_by_indexed_elem=4，sve_fp_fmmla=4，sve_int_adr=3，sve_int_unpred_misc=3，sve_wideimm_pred=3，sve_perm_extract=2，sve_perm_quads_a=2，sve_perm_unpred_b=2，sve_pred_wrffr=2，sve_intx_clamp=2，sve_intx_dot2=2，sve_intx_dot2_by_indexed_elem=2，sve_ptr_muladd_unpred=2，sve_abal=2，sve_intx_string=2，sve_fp_fcmla_by_indexed_elem=2，sve_fp_clamp=2，sve_fp8_fma_w_by_indexed_elem=2，sve_fp8_fmmla=2，sve_fp_fmmla_nw=2，sve_perm_unpred_a=1，sve_perm_unpred_c=1，sve_perm_quads_c=1，sve_int_select=1，sve_pred_dup=1，sve_intx_histcnt=1，sve_fp_fcmla=1，sve_fp_fcadd=1，sve_fp_slowreduce=1
- **ldst**（1091）：memop=300，memcms=120，asisdlsop=72，asisdlso=38，memop_128=36，memop_unpriv=32，ldst_regoff=31，asisdlsep=28，ldst_unscaled=24，ldst_pos=24，ldst_immpost=23，ldst_immpre=23，ldsttags=16，ldstexclr=16，ldstord=16，comswap=16，ldstpair_post=16，ldstpair_off=16，ldstpair_pre=16，asisdlse=14，ldstnapair_offs=14，ldapstl_unscaled=13，ldst_unpriv=13，memset_go=12，ldiappstilp=11，ldapstl_simd=10，comswappr=8，rcwcomswap=8，rcwcomswappr=8，ldstexclp=8，ldstexclr_unpriv=8，loadlit=7，comswappr_unpriv=4，comswap_unpriv=4，ldapstl_writeback=4，ldst_pac=4，ldst_gcs=2
- **simd_dp**（876）：float2int=131，asimdsame=84，asimdmisc=71，floatdp1=48，floatdp2=45，asimdelem=44，asisdmisc=35，asisdsame=31，asimdmiscfp16=29，asimdsame2=28，asimdshf=28，asimdsamefp16=27，asimddiff=26，asisdshf=24，float2fix=24，asisdmiscfp16=20，floatcmp=18，asimdimm=16，asisdelem=15，asimdall=15，asimdtbl=12，floatdp3=12，asisdpair=11，asisdsamefp16=9，asimdins=8，cryptosha3=7，cryptosha512_3=7，asimdperm=6，floatccmp=6，cryptoaes=4，crypto3_imm2=4，cryptosha2=3，asisddiff=3，crypto4=3，floatimm=3，floatsel=3，asisdsame2=2，cryptosha512_2=2，asisdone=1，asimdext=1，crypto3_imm6=1
- **sme**（872）：mortlach2_prod4=96，mortlach_multi_mem_ctg=64，mortlach_multi_mem_nctg=64，mortlach_multi_sve_4=51，mortlach_multi_indexed_2=47，mortlach_multi_array_1a=47，mortlach_multi_indexed_3=46，mortlach2_64bit_prod4=40，mortlach_multi_array_2a=40，mortlach_multi_array_2b=40，mortlach_multi_array_1b=36，mortlach_ext=30，mortlach_multi_sve_3=21，mortlach_multi_indexed_1=20，mortlach_multi_sve_2a=18，mortlach_multi_sve_2b=18，mortlach_multi_sve_2c0=18，mortlach_multi_sve_2d0=18，mortlach_ins=15，mortlach_mem=14，mortlach2_ss_prod=13，mortlach_32bit_int_prod=12，mortlach_64bit_prod=10，mortlach2_misc_prod=9，mortlach_zt_expand_ctg=9，mortlach_multizero=8，mortlach_32bit_fp_prod=7，mortlach_zt_expand_nctg=6，mortlach_hvadd=4，mortlach_multi_sve_5a=4，mortlach_multi_sve_5b=4，mortlach_mov_zt=3，mortlach_multivec_scaled_idx=2，mortlach_multi_sve_1=2，mortlach_multi_sve_6=2，mortlach_zero=1，mortlach_zero_zt=1，mortlach_multi_sve_2c1=1，mortlach_multi_sve_2d1=1
- **control**（234）：hints=35，branch_reg=20，compbranch_regs2=12，compbranch_regs=12，compfault_imm=12，compfault_regs=12，compbranch_imm=12，exception=10，barriers=6，pstate=4，compbranch=4，condbranch=2，miscbranch=2，systeminstrswithreg=2，systeminstrs=2，systemmove=2，systemmovepr=2，tchange_reg=2，tchange_imm=2，branch_imm=2，testfault=2，testbranch=2，syspairinstrs=1，extendedhints=1
- **dpreg**（201）：dp_1src=45，dp_2src=33，log_shift=16，dp_3src=12，addsub_shift=8，addsub_ext=8，addsub_carry=8，condsel=8，condcmp_reg=4，condcmp_imm=4，addsub_pt=2，setf=2，rmif=1
- **dpimm**（87）：addsub_imm=8，minmax_imm=8，log_imm=8，movewide=6，bitfield=6，dp_1src_imm=2，extract=2，pcreladdr=2，addsub_immtags=2
- **reserved**（1）：perm_undef=1

### 3.4 出现频率最高的 FEAT_*

| 排名 | FEAT_* | 引用它的记录数 | 其中真实指令 |
| --- | --- | --- | --- |
| 1 | FEAT_SME | 909 | 862 |
| 2 | FEAT_SVE | 787 | 752 |
| 3 | FEAT_AdvSIMD | 638 | 629 |
| 4 | FEAT_SME2 | 604 | 584 |
| 5 | FEAT_SVE2 | 314 | 314 |
| 6 | FEAT_FP | 237 | 237 |
| 7 | FEAT_LSE | 232 | 168 |
| 8 | FEAT_FP16 | 168 | 168 |
| 9 | FEAT_SVE2p1 | 156 | 156 |
| 10 | FEAT_SME_MOP4 | 136 | 136 |
| 11 | FEAT_MOPS | 120 | 120 |
| 12 | FEAT_LSFE | 120 | 120 |
| 13 | FEAT_SME_I16I64 | 100 | 100 |
| 14 | FEAT_SME2p2 | 93 | 93 |
| 15 | FEAT_SVE2p2 | 89 | 89 |
| 16 | FEAT_LSUI | 76 | 64 |
| 17 | FEAT_SME2p1 | 69 | 69 |
| 18 | FEAT_THE | 64 | 64 |
| 19 | FEAT_CMPBR | 60 | 36 |
| 20 | FEAT_PAuth | 48 | 48 |
| 21 | FEAT_FPRCVT | 48 | 48 |
| 22 | FEAT_MTE | 47 | 46 |
| 23 | FEAT_CFLT | 47 | 27 |
| 24 | FEAT_SME2p3 | 41 | 41 |
| 25 | FEAT_FPv2 | 38 | 38 |
| 26 | FEAT_SVE2p3 | 37 | 37 |
| 27 | FEAT_FP8 | 36 | 36 |
| 28 | FEAT_SVE_B16B16 | 34 | 34 |
| 29 | FEAT_D128 | 32 | 32 |
| 30 | FEAT_SME_F16F16 | 29 | 29 |

共出现 125 个不同的 `FEAT_*`。按 `feature_logic` 统计记录数：`all_of` 3126（列出的特性全部需要），`any_of` 1108（单组任一特性即可），`mixed` 60（多组子句合取），无特性依赖 397，`expr` 52（条件里混有位域取值，`required_features` 只是“提及的特性”，精确可用性必须按 `feature_ast` 求值）。

## 4. 典型样本

三条完整记录，`layout` 行是把掩码和位域按 Arm ARM 习惯还原的编码图，`对照` 行是人工录入的 Arm ARM 编码。
### 4.1 标量整数：`A64/dpimm/addsub_imm/ADD_64_addsub_imm`

- 类别：标量整数；Arm ARM：ADD (immediate), 64-bit
- `layout`：`100100010 sh imm12 Rn Rd`
- 对照：`sf=1 op=0 S=0 100010 sh imm12 Rn Rd`，期望 mask `0xFF800000` fixed `0x91000000` → **一致**

```json
{
  "uid": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
  "isa": "A64",
  "node_type": "Instruction.Instruction",
  "is_alias": false,
  "name": "ADD_64_addsub_imm",
  "mnemonic": "ADD",
  "group_path": [
    "dpimm",
    "addsub_imm"
  ],
  "top_group": "dpimm",
  "depth": 3,
  "parent_uid": null,
  "alias_of": null,
  "required_features": [],
  "feature_logic": "none",
  "feature_clauses": [],
  "feature_expr": "true",
  "feature_ast": [],
  "own_condition": {
    "expr": "true",
    "ast": {
      "_type": "AST.Bool",
      "value": true
    }
  },
  "condition_chain": [
    {
      "source": "A64",
      "node_type": "Instruction.InstructionSet",
      "expr": "true"
    },
    {
      "source": "A64/dpimm",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/dpimm/addsub_imm",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
      "node_type": "Instruction.Instruction",
      "expr": "true"
    }
  ],
  "field_constraints": [],
  "encoding": {
    "mask": "0xFF800000",
    "fixed": "0x91000000",
    "soft_mask": "0x00000000",
    "soft_value": "0x00000000",
    "unspecified_mask": "0x00000000",
    "bitstring": "100100010xxxxxxxxxxxxxxxxxxxxxxx",
    "soft_bits": []
  },
  "bitfields": [
    {
      "name": "Rd",
      "start": 0,
      "width": 5,
      "hibit": 4,
      "declared_range": {
        "start": 0,
        "width": 5
      },
      "source": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
      "constraints": []
    },
    {
      "name": "Rn",
      "start": 5,
      "width": 5,
      "hibit": 9,
      "declared_range": {
        "start": 5,
        "width": 5
      },
      "source": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
      "constraints": []
    },
    {
      "name": "imm12",
      "start": 10,
      "width": 12,
      "hibit": 21,
      "declared_range": {
        "start": 10,
        "width": 12
      },
      "source": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
      "constraints": []
    },
    {
      "name": "sh",
      "start": 22,
      "width": 1,
      "hibit": 22,
      "declared_range": {
        "start": 22,
        "width": 1
      },
      "source": "A64/dpimm/addsub_imm/ADD_64_addsub_imm",
      "constraints": []
    }
  ],
  "asm_template": "ADD <Xd|SP>, <Xn|SP>, #<imm>[, <shift>]",
  "asm_symbols": [
    {
      "lit": "ADD"
    },
    {
      "rule": "SPACE"
    },
    {
      "rule": "XdSP_option"
    },
    {
      "rule": "COMMA"
    },
    {
      "rule": "XnSP_option__3"
    },
    {
      "rule": "COMMA"
    },
    {
      "rule": "hash"
    },
    {
      "rule": "imm__17"
    },
    {
      "rule": "optional_shift"
    }
  ],
  "asm_operands": [
    {
      "placeholder": "<Xd|SP>",
      "fields": [
        "Rd"
      ]
    },
    {
      "placeholder": "<Xn|SP>",
      "fields": [
        "Rn"
      ]
    },
    {
      "placeholder": "<imm>",
      "fields": [
        "imm12"
      ]
    },
    {
      "placeholder": "<shift>",
      "fields": [
        "sh"
      ]
    }
  ],
  "operation_id": "ADD_addsub_imm",
  "operation_type": "Operation",
  "base_operation_id": "ADD_addsub_imm",
  "preferred": null,
  "merge_events": {
    "refine_variable": 32,
    "variable_to_strong": 9,
    "rename_variable": 28,
    "redundant": 9
  }
}
```

### 4.2 访存：`A64/ldst/ldst_pos/LDR_64_ldst_pos`

- 类别：访存；Arm ARM：LDR (immediate, unsigned offset), 64-bit
- `layout`：`1111100101 imm12 Rn Rt`
- 对照：`size=11 111 V=0 01 opc=01 imm12 Rn Rt`，期望 mask `0xFFC00000` fixed `0xF9400000` → **一致**

```json
{
  "uid": "A64/ldst/ldst_pos/LDR_64_ldst_pos",
  "isa": "A64",
  "node_type": "Instruction.Instruction",
  "is_alias": false,
  "name": "LDR_64_ldst_pos",
  "mnemonic": "LDR",
  "group_path": [
    "ldst",
    "ldst_pos"
  ],
  "top_group": "ldst",
  "depth": 3,
  "parent_uid": null,
  "alias_of": null,
  "required_features": [],
  "feature_logic": "none",
  "feature_clauses": [],
  "feature_expr": "true",
  "feature_ast": [],
  "own_condition": {
    "expr": "true",
    "ast": {
      "_type": "AST.Bool",
      "value": true
    }
  },
  "condition_chain": [
    {
      "source": "A64",
      "node_type": "Instruction.InstructionSet",
      "expr": "true"
    },
    {
      "source": "A64/ldst",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/ldst/ldst_pos",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/ldst/ldst_pos/LDR_64_ldst_pos",
      "node_type": "Instruction.Instruction",
      "expr": "true"
    }
  ],
  "field_constraints": [],
  "encoding": {
    "mask": "0xFFC00000",
    "fixed": "0xF9400000",
    "soft_mask": "0x00000000",
    "soft_value": "0x00000000",
    "unspecified_mask": "0x00000000",
    "bitstring": "1111100101xxxxxxxxxxxxxxxxxxxxxx",
    "soft_bits": []
  },
  "bitfields": [
    {
      "name": "Rt",
      "start": 0,
      "width": 5,
      "hibit": 4,
      "declared_range": {
        "start": 0,
        "width": 5
      },
      "source": "A64/ldst/ldst_pos/LDR_64_ldst_pos",
      "constraints": []
    },
    {
      "name": "Rn",
      "start": 5,
      "width": 5,
      "hibit": 9,
      "declared_range": {
        "start": 5,
        "width": 5
      },
      "source": "A64/ldst/ldst_pos/LDR_64_ldst_pos",
      "constraints": []
    },
    {
      "name": "imm12",
      "start": 10,
      "width": 12,
      "hibit": 21,
      "declared_range": {
        "start": 10,
        "width": 12
      },
      "source": "A64/ldst/ldst_pos/LDR_64_ldst_pos",
      "constraints": []
    }
  ],
  "asm_template": "LDR <Xt>, [<Xn|SP>[, #<pimm>]]",
  "asm_symbols": [
    {
      "lit": "LDR"
    },
    {
      "rule": "SPACE"
    },
    {
      "rule": "XtOrXZR__11"
    },
    {
      "rule": "COMMA"
    },
    {
      "lit": "["
    },
    {
      "rule": "XnSP_option"
    },
    {
      "rule": "imm12_option__8"
    },
    {
      "lit": "]"
    }
  ],
  "asm_operands": [
    {
      "placeholder": "<Xn|SP>",
      "fields": [
        "Rn"
      ]
    },
    {
      "placeholder": "<Xt>",
      "fields": [
        "Rt"
      ]
    },
    {
      "placeholder": "<pimm>",
      "fields": [
        "imm12"
      ]
    }
  ],
  "operation_id": "LDR_imm_gen",
  "operation_type": "Operation",
  "base_operation_id": "LDR_imm_gen",
  "preferred": null,
  "merge_events": {
    "refine_variable": 32,
    "rename_variable": 42,
    "variable_to_strong": 10,
    "redundant": 7
  }
}
```

### 4.3 SVE：`A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_`

- 类别：SVE；Arm ARM：ADD (vectors, predicated)
- `layout`：`00000100 size 000000000 Pg Zm Zdn`
- 对照：`00000100 xx000000 xxx000 Pt2 M:Zm Pg Zdn`，期望 mask `0xFF3FE000` fixed `0x04000000` → **一致**

```json
{
  "uid": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
  "isa": "A64",
  "node_type": "Instruction.Instruction",
  "is_alias": false,
  "name": "add_z_p_zz_",
  "mnemonic": "ADD",
  "group_path": [
    "sve",
    "sve_int_pred_bin",
    "sve_int_bin_pred_arit_0"
  ],
  "top_group": "sve",
  "depth": 4,
  "parent_uid": null,
  "alias_of": null,
  "required_features": [
    "FEAT_SME",
    "FEAT_SVE"
  ],
  "feature_logic": "any_of",
  "feature_clauses": [
    [
      "FEAT_SME",
      "FEAT_SVE"
    ]
  ],
  "feature_expr": "(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))",
  "feature_ast": [
    {
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "expr": "(IsFeatureImplemented(FEAT_SME) || IsFeatureImplemented(FEAT_SVE))",
      "ast": {
        "_type": "AST.BinaryOp",
        "left": {
          "_type": "AST.Function",
          "arguments": [
            {
              "_type": "AST.Identifier",
              "value": "FEAT_SVE"
            }
          ],
          "name": "IsFeatureImplemented",
          "parameters": []
        },
        "op": "||",
        "right": {
          "_type": "AST.Function",
          "arguments": [
            {
              "_type": "AST.Identifier",
              "value": "FEAT_SME"
            }
          ],
          "name": "IsFeatureImplemented",
          "parameters": []
        }
      }
    }
  ],
  "own_condition": {
    "expr": "(IsFeatureImplemented(FEAT_SVE) || IsFeatureImplemented(FEAT_SME))",
    "ast": {
      "_type": "AST.BinaryOp",
      "left": {
        "_type": "AST.Function",
        "arguments": [
          {
            "_type": "AST.Identifier",
            "value": "FEAT_SVE"
          }
        ],
        "name": "IsFeatureImplemented",
        "parameters": []
      },
      "op": "||",
      "right": {
        "_type": "AST.Function",
        "arguments": [
          {
            "_type": "AST.Identifier",
            "value": "FEAT_SME"
          }
        ],
        "name": "IsFeatureImplemented",
        "parameters": []
      }
    }
  },
  "condition_chain": [
    {
      "source": "A64",
      "node_type": "Instruction.InstructionSet",
      "expr": "true"
    },
    {
      "source": "A64/sve",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/sve/sve_int_pred_bin",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0",
      "node_type": "Instruction.InstructionGroup",
      "expr": "true"
    },
    {
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "node_type": "Instruction.Instruction",
      "expr": "(IsFeatureImplemented(FEAT_SVE) || IsFeatureImplemented(FEAT_SME))"
    }
  ],
  "field_constraints": [],
  "encoding": {
    "mask": "0xFF3FE000",
    "fixed": "0x04000000",
    "soft_mask": "0x00000000",
    "soft_value": "0x00000000",
    "unspecified_mask": "0x00000000",
    "bitstring": "00000100xx000000000xxxxxxxxxxxxx",
    "soft_bits": []
  },
  "bitfields": [
    {
      "name": "Zdn",
      "start": 0,
      "width": 5,
      "hibit": 4,
      "declared_range": {
        "start": 0,
        "width": 5
      },
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "constraints": []
    },
    {
      "name": "Zm",
      "start": 5,
      "width": 5,
      "hibit": 9,
      "declared_range": {
        "start": 5,
        "width": 5
      },
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "constraints": []
    },
    {
      "name": "Pg",
      "start": 10,
      "width": 3,
      "hibit": 12,
      "declared_range": {
        "start": 10,
        "width": 3
      },
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "constraints": []
    },
    {
      "name": "size",
      "start": 22,
      "width": 2,
      "hibit": 23,
      "declared_range": {
        "start": 22,
        "width": 2
      },
      "source": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
      "constraints": []
    }
  ],
  "asm_template": "ADD <Zdn>.<T>, <Pg>/M, <Zdn>.<T>, <Zm>.<T>",
  "asm_symbols": [
    {
      "lit": "ADD"
    },
    {
      "rule": "SPACE"
    },
    {
      "rule": "Zdn"
    },
    {
      "lit": "."
    },
    {
      "rule": "T__3"
    },
    {
      "rule": "COMMA"
    },
    {
      "rule": "Pg"
    },
    {
      "lit": "/M"
    },
    {
      "rule": "COMMA"
    },
    {
      "rule": "Zdn"
    },
    {
      "lit": "."
    },
    {
      "rule": "T__3"
    },
    {
      "rule": "COMMA"
    },
    {
      "rule": "Zm"
    },
    {
      "lit": "."
    },
    {
      "rule": "T__3"
    }
  ],
  "asm_operands": [
    {
      "placeholder": "<Pg>",
      "fields": [
        "Pg"
      ]
    },
    {
      "placeholder": "<T>",
      "fields": [
        "size"
      ]
    },
    {
      "placeholder": "<Zdn>",
      "fields": [
        "Zdn"
      ]
    },
    {
      "placeholder": "<Zm>",
      "fields": [
        "Zm"
      ]
    }
  ],
  "operation_id": "add_z_p_zz",
  "operation_type": "Operation",
  "base_operation_id": "add_z_p_zz",
  "preferred": null,
  "merge_events": {
    "refine_variable": 32,
    "rename_variable": 30,
    "variable_to_strong": 17,
    "redundant": 30
  }
}
```

## 5. 复现

```bash
cd "/home/asus/桌面/ARM模糊测试/template_builder"
.venv/bin/python -I scripts/extract_a64_templates.py \
    --instructions aarchmrs_2026_09/Instructions.json \
    --features     aarchmrs_2026_09/Features.json \
    --isa A64 --out-dir output
```
