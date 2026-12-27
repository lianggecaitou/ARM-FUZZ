
# A64 指令模板库 V1.0 报告

数据：Arm A-profile 2026-09 机读规范（JSON：AARCHMRS "version": { "architecture": "vFATAp2-A", "build": "868", "ref": "2026-09_rel", "schema": "2.9.6", "timestamp": "2026-09-21 13:58:23" }；XML：ISA_A64_xml_A_profile-2026-09，v9Ap8，commit cc56ae7ae76b）。

校验工具：Ubuntu LLVM version 20.1.2，`llvm-mc --disassemble --triple=aarch64 --mattr=+all`。

本报告由 `scripts/build_v1_templates.py` 生成，数字全部来自脚本对实际数据的统计；表格之外的判断性文字都注明了依据。


## 一、任务 A：llvm-mc 实例化校验

对 4429 条真实指令各采样 10 个严格合规的编码（掩码、固定位、软固定位、全部 restrictive 约束），分批交给 llvm-mc 反汇编并比对助记符。首轮 10 个样本全部无效的指令自动追加采样到 200 个再下结论。

样本总数 72020（其中追加采样 150 条指令），llvm-mc 子进程 19 个，用时在脚本日志里。

| llvm_status | 指令数 | 占比 | 含义 |
|---|---|---|---|
| pass_all | 3547 | 80.1% | 全部样本与 LLVM 一致（含合理别名） |
| pass_partial | 751 | 17.0% | 部分样本 LLVM 无法解码：存在 JSON 里缺失的隐含参数约束 |
| fail_all_new_feat | 131 | 3.0% | 全部样本失败，且 LLVM 未能证明支持其所需特性 |
| fail_all_other | 0 | 0.0% | 全部样本失败，且原因不能归于特性 |

样本级判定：fail_mismatch 200，fail_undecoded 31617，pass 39239，pass_alias_name 735，pass_q_variant 209，pass_suffix_variant 20。

- `pass`：助记符完全一致；`pass_q_variant`：`XTN2` 这类 `…2` 变体在 Q=0 时 LLVM 写基础名；`pass_suffix_variant`：`BFMLAL<bt>` 这类助记符带可变后缀。
- `pass_alias_name`：LLVM 写出的是别名或条件码形式（如 `MOV`/`BFI`、`b.lo`、具名 hint）。判定不靠人工别名表：要求 JSON 里存在另一个合法占用该编码的助记符相同的模板，或它是同一真实指令的别名。
- `fail_mismatch` 200 个，全部是 `HINTE`（LLVM 20.1.2 把这段编码按旧的 MSR/MRS 系统寄存器空间解码）。

追加采样把 20 条首轮全失败的指令救回为 `pass_partial`（它们的合法取值只占一小部分，10 个样本很容易全落空）：

| 指令 | 组 | 有效/总数 | 有效率 |
|---|---|---|---|
| CPYPWTN_CPY_memcms | ldst | 26/200 | 13.0% |
| CPYETRN_CPY_memcms | ldst | 33/200 | 16.5% |
| CPYFETN_CPY_memcms | ldst | 34/200 | 17.0% |
| CPYFERT_CPY_memcms | ldst | 38/200 | 19.0% |
| CPYERTN_CPY_memcms | ldst | 38/200 | 19.0% |
| CPYETN_CPY_memcms | ldst | 38/200 | 19.0% |
| CPYFMRTN_CPY_memcms | ldst | 39/200 | 19.5% |
| CPYMTN_CPY_memcms | ldst | 39/200 | 19.5% |
| CPYFMRN_CPY_memcms | ldst | 40/200 | 20.0% |
| CPYPT_CPY_memcms | ldst | 41/200 | 20.5% |
| CPYFMWTWN_CPY_memcms | ldst | 42/200 | 21.0% |
| CPYFERN_CPY_memcms | ldst | 42/200 | 21.0% |
| CPYPWTWN_CPY_memcms | ldst | 42/200 | 21.0% |
| CPYPRN_CPY_memcms | ldst | 42/200 | 21.0% |
| CASPALT_CP64_comswappr_unpriv | ldst | 44/200 | 22.0% |
| CASPA_CP64_comswappr | ldst | 45/200 | 22.5% |
| CPYMWT_CPY_memcms | ldst | 45/200 | 22.5% |
| BFM_32M_bitfield | dpimm | 46/200 | 23.0% |
| PMUL_asimdsame_only | simd_dp | 46/200 | 23.0% |
| UDOT_asimdelem_D | simd_dp | 51/200 | 25.5% |


### 1.1 fail_all 的原因分布

`fail_all_other`：0 条。

| 未能证明支持的特性 | 指令数 |
|---|---:|
| FEAT_CFLT | 27 |
| FEAT_FPv2 | 24 |
| FEAT_SME2p3, FEAT_SVE2p3 | 22 |
| FEAT_FPv2, FEAT_SME2p3, FEAT_SVE2p3 | 14 |
| FEAT_MOPS_GO | 12 |
| FEAT_SME2p3 | 5 |
| FEAT_SME_F16F8F16 | 4 |
| FEAT_S1POE2 | 4 |
| FEAT_LSC64B | 4 |
| FEAT_LSCP | 3 |
| FEAT_SVE_LRCPC | 2 |
| FEAT_TEV | 2 |
| FEAT_F16F32DOT | 2 |
| FEAT_SVE2p3 | 1 |
| FEAT_F16MM, FEAT_SVE2p2 | 1 |
| FEAT_SVE_B16MM | 1 |
| FEAT_HINTE | 1 |
| FEAT_F16MM | 1 |
| FEAT_F16F32MM | 1 |

失败形态：decoded_as_other 1，undecoded 130。

特性支持情况由数据推断，没有硬编码特性名：如果某特性是某条指令**必然需要**的（单元素特性子句），而那条指令出现过与 LLVM 一致的样本，就认为 LLVM 认识这个特性。结果：96 个已证明支持，16 个没有任何有效证据，1 个证据不足（`FEAT_SVE2p2`）。

| 特性 | 必然需要它的指令 | 全失败指令 | 其中只缺它一个 |
|---|---:|---:|---:|
| FEAT_CFLT | 27 | 27 | 27 |
| FEAT_F16F32DOT | 2 | 2 | 2 |
| FEAT_F16F32MM | 1 | 1 | 1 |
| FEAT_F16MM | 2 | 2 | 1 |
| FEAT_FPv2 | 38 | 38 | 24 |
| FEAT_HINTE | 1 | 1 | 1 |
| FEAT_LSC64B | 4 | 4 | 4 |
| FEAT_LSCP | 3 | 3 | 3 |
| FEAT_MOPS_GO | 12 | 12 | 12 |
| FEAT_S1POE2 | 4 | 4 | 4 |
| FEAT_SME2p3 | 5 | 5 | 5 |
| FEAT_SME_F16F8F16 | 4 | 4 | 4 |
| FEAT_SVE2p3 | 1 | 1 | 1 |
| FEAT_SVE_B16MM | 1 | 1 | 1 |
| FEAT_SVE_LRCPC | 2 | 2 | 2 |
| FEAT_TEV | 2 | 2 | 2 |
| FEAT_SVE2p2 | 1 | 1 | 0 |

证据不足的 `FEAT_SVE2p2`：唯一必然需要它的指令 `fmmla_z_zzz_h` 同时需要 `FEAT_F16MM`，所以不能单独判定 SVE2p2 是否被支持。


### 1.2 有效率最低的 pass_partial（前 10）

| 指令 | 助记符 | 组 | 有效/总数 | 有效率 |
|---|---|---|---:|---:|
| CASPLT_CP64_comswappr_unpriv | CASPLT | ldst | 1/10 | 10.0% |
| CASPL_CP32_comswappr | CASPL | ldst | 1/10 | 10.0% |
| CASPL_CP64_comswappr | CASPL | ldst | 1/10 | 10.0% |
| CASP_CP64_comswappr | CASP | ldst | 1/10 | 10.0% |
| CPYERT_CPY_memcms | CPYERT | ldst | 1/10 | 10.0% |
| CPYEWTWN_CPY_memcms | CPYEWTWN | ldst | 1/10 | 10.0% |
| CPYE_CPY_memcms | CPYE | ldst | 1/10 | 10.0% |
| CPYFERTRN_CPY_memcms | CPYFERTRN | ldst | 1/10 | 10.0% |
| CPYFET_CPY_memcms | CPYFET | ldst | 1/10 | 10.0% |
| CPYFEWN_CPY_memcms | CPYFEWN | ldst | 1/10 | 10.0% |

`pass_partial` 按组：simd_dp 258，sve 236，ldst 197，sme 26，dpreg 24，dpimm 7，control 3。有效率已写入每条指令的 `validation.valid_sample_rate`，可作为实例化时的优先级提示；失败样本是“JSON 缺失的隐含约束”的直接证据。


### 1.3 feature_logic == expr 的采样

52 条指令的特性条件里混有位域取值。采样时把决定分支的位域纳入穷举位，并按“所有特性都满足”与“受分支限制”两类交替取样，LLVM 使用 `-mattr=+all`（全部特性开启）：

| 项目 | 数量 |
|---|---|
| 成功分层 | 52 / 52 |
| 全特性满足分支 样本/有效 | 260 / 260 |
| 分支受限 样本/有效 | 260 / 260 |
| llvm_status | pass_all 52 |


### 1.4 两项附加的健全性检查

- **操作数个数一致性**：助记符完全一致的 4225 条指令里，LLVM 输出的操作数个数全部落在 JSON 汇编模板的范围内（不一致 0 条；另有 204 条没有助记符完全一致的样本，未检查）。同一助记符下常有多个变体，如果模板丢了固定位，采样会落到别的变体上，操作数个数就会对不上——这项检查从另一个角度确认了上一阶段的提取结果。
- **编码漂移交叉检查**（`scripts/probe_encoding_drift.py`）：对 131 条全失败指令，把固定位翻转 1~2 位，看 LLVM 会不会在邻近编码上解出同助记符、同操作数限定符的指令。结果：编码漂移候选 0 条，即全部失败都归于 LLVM 20.1.2 没有实现这些指令，而不是规范改过编码。

样本最多的别名/命名映射（JSON 助记符 → LLVM 写法）：`MOVA→mov`(300)，`DUP→mov`(47)，`CPY→mov`(46)，`BFM→bfxil`(36)，`MOVN→mov`(20)，`MOVZ→mov`(20)，`BFM→bfi`(20)，`LSLV→lsl`(20)，`LSRV→lsr`(20)，`ASRV→asr`(20)，`RORV→ror`(20)，`INS→mov`(20)，`UMOV→mov`(11)，`NOT→mvn`(10)，`DUPM→mov`(9)，`FCPY→fmov`(9)，`FDUP→fmov`(7)，`UBFM→ubfiz`(7)，`UBFM→ubfx`(6)，`SBFM→sbfiz`(6)，`SBFM→sbfx`(5)，`SEL→mov`(3)，`B→b.ls`(3)，`BC→bc.eq`(3)。


## 二、任务 B1：JSON → XML 映射

XML 结构由 `scripts/probe_xml_mapping.py` 统计得出（清单见 `logs/probe_xml_mapping.log` 开头）：2322 个 XML 里 2315 个指令页（2134 条指令 + 180 个别名页），3525 个 `iclass`，4682 个 `encoding`；每个 `iclass` 一个 `regdiagram`（`box`/`c` 给出位图），一个 `iclass` 可含多个 `encoding`，靠编码级 `box` 区分；Decode/Postdecode 在 `iclass` 级，Execute 在页级，另有页级的 “Shared Decode” 段定义 `datasize` 这类共享变量。

| 类别 | 已匹配 | 总数 | 成功率 |
|---|---:|---:|---:|
| 真实指令 | 4369 | 4429 | 98.6% |
| 别名（只保留在 raw 里） | 313 | 314 | 99.7% |

映射是多级的，逐级放宽，命中的级别记在 `xml_mapping.json` 的 `match_level` 里：真实指令 `psname+encoding_name` 3325、`operation_id+encoding_name` 1044；别名 `psname+encoding_name` 136、`psname+asm_template` 64、`operation_id+encoding_name` 110、`operation_id+asm_template` 3。

一致性核对：已匹配的 4682 条里，助记符、汇编模板（JSON 用 `[…]`/`[a|b]`，XML 用 `{…}`/`(a|b)`/`FCVTN{2}`，统一后比较）、`mask`/`fixed`/`soft_mask`/`soft_value`（真实指令要求完全相等，别名只要求是父模板的细化）全部一致，不一致 0 项；对应是一一对应的：没有两个 JSON 记录指向同一个 XML 编码，也没有 XML 编码无人对应。

**未匹配 61 条（真实指令 60、别名 1），全部列出**：原因都是 `xml_release_lacks_page`——XML 发行包里没有这些页面。两个包虽然都标 2026-09，内容并不同步。这些指令的语义标签和位域角色只能由 JSON 字段推断，相应条目已用 `needs_review` / `UNKNOWN` 标出。

| 所需特性 | 条数 | 指令 |
|---|---:|---|
| FEAT_FPv2 | 24 | FCMTL_S_floatcmp、FCMTLMG_S_floatcmp、FCMTL_D_floatcmp、FCMTLMG_D_floatcmp、FCMTL_H_floatcmp、FCMTLMG_H_floatcmp、FMAXINM_S_floatdp2、FMININM_S_floatdp2、FMAXMG_S_floatdp2、FMINMG_S_floatdp2、FMAXMGINM_S_floatdp2、FMINMGINM_S_floatdp2、FMAXINM_D_floatdp2、FMININM_D_floatdp2、FMAXMG_D_floatdp2、FMINMG_D_floatdp2、FMAXMGINM_D_floatdp2、FMINMGINM_D_floatdp2、FMAXINM_H_floatdp2、FMININM_H_floatdp2、FMAXMG_H_floatdp2、FMINMG_H_floatdp2、FMAXMGINM_H_floatdp2、FMINMGINM_H_floatdp2 |
| FEAT_FPv2,FEAT_SME2p3,FEAT_SVE2p3 | 14 | fmaxinm_z_p_zz_、fmininm_z_p_zz_、fmaxmginm_z_p_zz_、fminmginm_z_p_zz_、fmaxmg_z_p_zz_、fminmg_z_p_zz_、fmaxinmv_v_p_z_、fmininmv_v_p_z_、fmaxmginmv_v_p_z_、fminmginmv_v_p_z_、fmaxmgv_v_p_z_、fminmgv_v_p_z_、fcmtl_p_zz_、fcmtlmg_p_zz_ |
| FEAT_MOPS_GO,FEAT_MTE | 12 | SETGOP_memset_go、SETGOPT_memset_go、SETGOPN_memset_go、SETGOPTN_memset_go、SETGOM_memset_go、SETGOMT_memset_go、SETGOMN_memset_go、SETGOMTN_memset_go、SETGOE_memset_go、SETGOET_memset_go、SETGOEN_memset_go、SETGOETN_memset_go |
| FEAT_S1POE2 | 5 | PLBI、TCHANGEB_tc_reg、TCHANGEF_tc_reg、TCHANGEB_tc_imm、TCHANGEF_tc_imm |
| FEAT_SME_F16F8F16 | 4 | fmopab_za16_zz8z、fmopat_za16_zz8z、fdot_za16_zz8i_2xi、fvdot_za16_zz8i_2xi |
| FEAT_TEV | 2 | TENTER_te_exception、TEXIT_te_branch_reg |

映射的一个边界：两个发行包里都没有 `DC`/`IC`/`TLBI`/`AT` 这些系统指令和各个系统寄存器的独立页面（XML 的 4682 个编码全部对应到了 JSON 记录，没有多余的），JSON 里对应的只是通用模板 `SYS`/`SYSL`/`SYSP`/`MRS`/`MSR`/`MRRS`/`MSRR`。所以具体哪一个编码在 EL0 可用，这里的资料回答不了。


## 三、任务 B2：语义标签

| 标签 | 为 true 的指令数 | 占比 | 含义 |
|---|---:|---:|---|
| is_memory | 1481 | 33.4% | 会读写内存（预取不算） |
| is_load | 1138 | 25.7% | 从内存取数 |
| is_store | 924 | 20.9% | 向内存写数（原子操作两个都为 true） |
| is_atomic | 436 | 9.8% | LSE 原子、独占、RCW、FP 原子 |
| has_writeback | 328 | 7.4% | 模板里是前/后变址，基址被改写 |
| is_branch | 68 | 1.5% | 改变 PC 的分支 |
| is_system | 99 | 2.2% | 系统类（提示、屏障、异常、MSR/MRS/SYS…） |
| touches_flags | 328 | 7.4% | 改写 PSTATE.NZCV |
| uses_sve | 1444 | 32.6% | 用 SVE 向量 / 谓词寄存器 |
| uses_sme | 867 | 19.6% | 用 ZA / 流动向量 |
| uses_fp_simd | 1251 | 28.2% | 用 SIMD&FP 寄存器 |
| has_decode_undef | 1131 | 25.5% | 操作数取值可能导致 UNDEFINED |
| has_constrained_unpredictable | 901 | 20.3% | 含 CONSTRAINED UNPREDICTABLE |
| has_impdef | 150 | 3.4% | 含实现定义行为 |

`min_el`：EL0 4409，EL1+ 6，EL_CONDITIONAL 8，UNKNOWN 6。

`memory_access_bytes`（1481 条访存指令）：`1` 103，`2` 161，`4` 155，`8` 222，`16` 140，`scalable` 469，`null` 231。

| 访存字节数的来源 | 指令数 | 说明 | 例子 |
|---|---:|---|---|
| evaluated | 692 | 按本编码的位求出了伪代码里 `Mem{N}` 的尺寸 | `LDR ZA[<Wv>, <offs>], [<Xn\|SP>[, #<offs>, MUL VL]]`、`STR ZA[<Wv>, <offs>], [<Xn\|SP>[, #<offs>, MUL VL]]`、`CASP <Ws>, <W(s+1)>, <Wt>, <W(t+1)>, [<Xn\|SP>[, #0]]`　共 692 种模板 |
| vl_dependent | 469 | SVE/SME：字节数随向量长度变化，记 `scalable` | `LD1SB { <Zt>.S }, <Pg>/Z, [<Xn\|SP>, <Zm>.S, <mod>]`、`LD1SH { <Zt>.S }, <Pg>/Z, [<Xn\|SP>, <Zm>.S, <mod>]`、`LD1W { <Zt>.S }, <Pg>/Z, [<Xn\|SP>, <Zm>.S, <mod>]`　共 469 种模板 |
| no_mem_call | 116 | `null`：字节数在寄存器里（MOPS 的 `<Xn>` 给出长度） | `CPYFP [<Xd>]!, [<Xs>]!, <Xn>!`、`CPYFPWT [<Xd>]!, [<Xs>]!, <Xn>!`、`CPYFPRT [<Xd>]!, [<Xs>]!, <Xn>!`　共 116 种模板 |
| template_arrangement | 68 | 伪代码的尺寸表达式求不出，但模板写明了排列（如 `LD2 { <Vt>.H, <Vt2>.H }`），按“排列字节数 × 寄存器个数”算 | `ST1 { <Vt>.B }[<index>], [<Xn\|SP>]`、`ST1 { <Vt>.H }[<index>], [<Xn\|SP>]`、`ST1 { <Vt>.S }[<index>], [<Xn\|SP>]`　共 68 种模板 |
| outside_value_set | 49 | `null`：字节数是定值但不在取值范围 1/2/4/8/16 里（LD3/ST3 是 3、6、12、24；一对 `Qt` 是 32；`STZ2G` 是 32） | `ST3 { <Vt>.B, <Vt2>.B, <Vt3>.B }[<index>], [<Xn\|SP>]`、`ST3 { <Vt>.H, <Vt2>.H, <Vt3>.H }[<index>], [<Xn\|SP>]`、`ST3 { <Vt>.S, <Vt2>.S, <Vt3>.S }[<index>], [<Xn\|SP>]`　共 49 种模板 |
| operand_dependent | 42 | `null`：同一条模板覆盖几种排列（`LD4 { <Vt>.<T>, … }`），字节数随操作数变化 | `ST4 { <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T>, <Vt4>.<T> }, [<Xn\|SP>]`、`ST1 { <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T>, <Vt4>.<T> }, [<Xn\|SP>]`、`ST3 { <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T> }, [<Xn\|SP>]`　共 42 种模板 |
| tag_granule | 21 | MTE 标签读写：以 16 字节标签粒度为单位 | `STG <Xt\|SP>, [<Xn\|SP>], #<simm>`、`STG <Xt\|SP>, [<Xn\|SP>[, #<simm>]]`、`STG <Xt\|SP>, [<Xn\|SP>, #<simm>]!`　共 21 种模板 |
| unknown_size | 12 | `null`：`LD<n>R { <Vt>.<T> }`，排列由操作数决定，表达式没求出来 | `LD1R { <Vt>.<T> }, [<Xn\|SP>]`、`LD3R { <Vt>.<T>, <Vt2>.<T>, <Vt3>.<T> }, [<Xn\|SP>]`、`LD2R { <Vt>.<T>, <Vt2>.<T> }, [<Xn\|SP>]`　共 12 种模板 |
| no_xml | 12 | `null`：没有 XML 页面（`SETGO*`） | `SETGOP [<Xd>]!, <Xn>!`、`SETGOPT [<Xd>]!, <Xn>!`、`SETGOPN [<Xd>]!, <Xn>!`　共 12 种模板 |

访存字节数取伪代码里一次 `Mem{N}` 访问的总位数除以 8（成对访存是一次 `2*datasize` 的访问，所以 `LDP <Xt1>, <Xt2>` 是 16）。取值严格限定在任务书给的 1/2/4/8/16/`scalable`/`null` 之内：定值超出范围的（见上表）记 `null`，没有自造取值。

`min_el` 不是 `EL0` 的指令共 20 条，全部列出以便复核：

| min_el | 指令 |
|---|---|
| EL1+ | `HVC_EX_exception`、`SMC_EX_exception`、`ERET_64E_branch_reg`、`ERETAA_64E_branch_reg`、`ERETAB_64E_branch_reg`、`DRPS_64E_branch_reg` |
| EL_CONDITIONAL | `MSR_SI_pstate`、`SYS_CR_systeminstrs`、`SYSL_RC_systeminstrs`、`MSR_SR_systemmove`、`MRS_RS_systemmove`、`SYSP_CR_syspairinstrs`、`MSRR_SR_systemmovepr`、`MRRS_RS_systemmovepr` |
| UNKNOWN | `TENTER_te_exception`、`TEXIT_te_branch_reg`、`TCHANGEB_tc_reg`、`TCHANGEF_tc_reg`、`TCHANGEB_tc_imm`、`TCHANGEF_tc_imm` |

判定依据：`EL1+` 来自伪代码里无条件的 `if PSTATE.EL == EL0 then Undefined()`（`HVC`/`SMC`/`ERET` 家族；`DRPS` 同样）。`EL_CONDITIONAL` 给了 `MRS`/`MSR`/`MRRS`/`MSRR`/`SYS`/`SYSL`/`SYSP` 这 8 条通用模板：它们的编码空间里既有 EL0 可访问的成员（如 `NZCV`、`FPCR`），也有只能 EL1+ 访问的，具体规则不在这两个发行包里，后续 EL0 阶段应保守跳过。`UNKNOWN` 的 6 条没有 XML 页面。

一个需要说明的取舍：`MOPS`、`FPMR`、`CFLT` 这些扩展在伪代码里有 “EL0 且相应使能位为 0 则 Undefined” 的检查（`SCTLR_EL1.MSCEn`、`EnFPM`、`SCTLR2_EL1.EnCF0`）。它们和 `CPACR_EL1.FPEN` 对 SIMD&FP 的作用是同一类——特性使能，而不是特权级限制（EL1 同样受对应使能位管），所以没有计入 `min_el`。用户态 fuzzer 需要内核打开对应使能位，这是 `min_el` 之外的前提。

访存标签与分组的关系：

| 组 | 指令数 | is_memory | is_load | is_store | is_atomic | has_writeback |
|---|---:|---:|---:|---:|---:|---:|
| sve | 1346 | 329 | 242 | 87 | 0 | 0 |
| ldst | 1015 | 1010 | 825 | 766 | 436 | 328 |
| simd_dp | 867 | 0 | 0 | 0 | 0 | 0 |
| sme | 842 | 142 | 71 | 71 | 0 | 0 |
| control | 163 | 0 | 0 | 0 | 0 | 0 |
| dpreg | 151 | 0 | 0 | 0 | 0 | 0 |
| dpimm | 44 | 0 | 0 | 0 | 0 | 0 |
| reserved | 1 | 0 | 0 | 0 | 0 | 0 |

访存但既非 load 也非 store 的 0 条（应当为 0）。`is_atomic` 含 LSE 原子读写、独占访问、RCW 和浮点原子操作。

风险标签的口径：

- `has_decode_undef`：Decode/Postdecode 里存在本编码**可能**执行到的 `EndOfDecode(Decode_UNDEF)`，即操作数取值或配置可能导致的未定义。判定按控制流走一遍：`case` 的选择子能按本编码的位求值时只看命中的分支，`if` 的条件恒假时跳过；纯特性闸门（`if !IsFeatureImplemented(FEAT_X) then …`）不算，特性由 `required_features` 表达。脚本同时检查了 Decode 无条件走到 UNDEFINED 的编码（即模板本身就是未定义的）：`UDF_only_perm_undef`，共 1 条，正常应当只有 `UDF`。
- `has_constrained_unpredictable`：本指令的伪代码、说明或 `<encodingnotes>` 里出现 `ConstrainUnpredictable`、`UNPREDICTABLE`、`UNKNOWN`、`ARBITRARY`（标注为 Irrelevant 的不算）。MOVPRFX 前缀规则属于指令组合的约束，出现在 1400 多个 SVE/SME 页面上，不计入。
- `has_impdef`：说明文字或伪代码里的 IMPLEMENTATION DEFINED / `impdef`，以及自身声明为 `impdef func` 的被调函数（如 MOPS 的分块大小、独占监视器的状态）。包里标成 `Unimplemented()` 的存根不算。

| 组 | has_decode_undef | has_constrained_unpredictable | has_impdef |
|---|---:|---:|---:|
| sve | 308 | 284 | 0 |
| ldst | 336 | 477 | 149 |
| simd_dp | 341 | 0 | 0 |
| sme | 91 | 138 | 0 |
| control | 4 | 2 | 1 |
| dpreg | 32 | 0 | 0 |
| dpimm | 18 | 0 | 0 |
| reserved | 1 | 0 | 0 |


## 四、任务 B2：位域角色

位域共 16246 个，全部含变量位（上一阶段的 raw 模板只列出有变量位的位域，固定位不在其中），每个都要判定角色。

| kind | 位域数 | R | W | RW | NONE | UNKNOWN |
|---|---:|---:|---:|---:|---:|---:|
| reg_gpr | 4009 | 2731 | 624 | 622 | 0 | 32 |
| reg_sve_z | 3920 | 2582 | 744 | 556 | 0 | 38 |
| reg_simd | 2518 | 1394 | 585 | 467 | 0 | 72 |
| imm | 2460 | 0 | 0 | 0 | 2460 | 0 |
| size_cfg | 1728 | 0 | 0 | 0 | 1728 | 0 |
| reg_sve_p | 1217 | 1085 | 114 | 4 | 0 | 14 |
| reg_sme_za | 229 | 14 | 10 | 203 | 0 | 2 |
| shift_ext | 137 | 0 | 0 | 0 | 137 | 0 |
| cond | 28 | 0 | 0 | 0 | 28 | 0 |

**操作数角色覆盖率**：11893 个寄存器类位域里 11735 个的读写得到了明确判定（98.7%）；有 XML 页面的指令上是 100.0%，判不出的 158 个全部来自没有 XML 页面的 60 条指令。`needs_review` 共 206 个，占全部位域的 1.3%。

`needs_review` 的两类来源：

| 来源 | 位域数 | 说明 |
|---|---:|---|
| 没有 XML 页面 | 158 | 只能按位域名 / 占位符分寄存器类别，读写没有伪代码可查，记 `UNKNOWN`（`Rn`(38)、`Rd`(34)、`Rm`(24)、`Zm`(12)、`Pg`(12)、`Zn`(12)、`Zdn`(6)、`Vd`(6)） |
| 一位两用的编码位 | 48 | AdvSimD 按元素指令（`FMLA <V><d>, <V><n>, <Vm>.<Ts>[<index>]` 这类）的 `M`(23)、`size`(23)、`imm5`(2)：取值表里既说它是寄存器编号的一部分，又说它是元素下标或尺寸。按配置位 / 下标处理（`access=NONE`），是否当寄存器位用需要人工确认 |

读写判定的依据：

| 依据 | 位域数 |
|---|---:|
| 说明文字与伪代码一致 | 8712 |
| 说明没给读写（或只说 “to be transferred”），或说明只说 destination / source 而伪代码里既读又写（累加、合并、按位插入）：按伪代码记 | 2542 |
| 说明只说是基址 / 源，但模板带回写（`!`）且伪代码确认读写：按回写记 RW | 396 |
| 没有 XML 页面，无法判定（`UNKNOWN`） | 158 |
| 只有说明文字：寄存器在被调函数里访问，本段伪代码里看不到 | 85 |

“只有说明文字”的 85 个（按组：dpreg 40，ldst 30，simd_dp 8，control 7），寄存器是在 `ShiftReg(n, …)`、`ExtendReg(m, …)` 这类被调函数里访问的，或者是系统指令的操作数，所以本段伪代码里找不到对应的寄存器访问。这几类已逐类核对：系统指令的 `Rt`、寄存器变址访存的 `Rm`、整数指令的 `Rn`/`Rm`、AdvSimD 标量按元素指令的 `M`，读写都与指令含义一致。

规则（都只做文本扫描，不是 ASL 编译器）：

- **kind** 依次看三层。先看 XML `<explanations>`：`<account encodedin=…>` 的说明文字说这是寄存器，就按措辞分 general-purpose / SIMD&FP / scalable vector / scalable predicate / ZA；不是寄存器的按关键词分 imm / cond / shift_ext / size_cfg（先看是不是数值，再看条件码、移位类型、尺寸说明，全部整词匹配）。`encodedin` 是组合式时（`tszh::tszl::imm3`、`T::Zt`）每个成分套用同一条说明。说明里没有的，看汇编模板里引用它的占位符（`<Vd>` 是 SIMD 寄存器，`#<imm>` 是立即数，`<Xn|SP>` 是通用寄存器）；再没有才看位域名的习惯命名。
- **access** 先看说明文字（destination → W，source / base register / governing → R，source and destination → RW）；说明没给或只说 “to be transferred” 的，看伪代码：把变量映射到位域（`t = UInt(Rt)`、`tt = (t + r) MOD 32`、`t = UInt(T::'0'::Zt)`），再看 `X{..}(t)` / `Z{VL}(t)` / `ZAtile{..}(da, esize)` 这类访问是否出现在赋值左边。
- 说明和伪代码不一致时按证据强弱裁定：模板里带 `!` 的操作数是回写，记 RW；伪代码里既读又写而说明只说 destination 的，是累加（`MLA`）、合并（`FMLA <Vd>`）或按位插入（`MOVK`、`BFM`）这类操作，按数据依赖记 RW；不带回写的访存，基址一定只读。裁定不了的保留说明的结论并标 `needs_review`，本次运行有 0 个。
- 立即数、配置位的 `access` 记 `NONE`；`reg_max` 是该位域自身取值的上限（3 位 `Pg` 是 7，5 位是 31，非寄存器是 `null`）。
- `is_mem_base` / `is_mem_index`：汇编模板里 `[…]` 操作数中的第一个寄存器是基址，其后的寄存器是变址寄存器。`allow_sp`：占位符是 `<Xn|SP>` / `<Wd|WSP>`，或说明里写了 “or stack pointer”。
- `has_writeback`（指令级）看模板：`[…, #imm]!` 是前变址，内存操作数之后还有操作数的是后变址。伪代码里的 `wback` 变量是不回写、前变址、后变址几个编码共用的，按编码分不开，所以没有用它。

几处需要知道的约定：`Rv`（向量选择寄存器 w8-w11）和 SME `MOVA` 的 `Rs`（W12-W15）是带固定偏移的寄存器编号，`reg_max` 是位域自身取值的上限；SME2 多向量指令里 `Zdn`、`Zm` 是 4 位域，`<Zdn1>`、`<Zdn2>` 共用同一个位域；`LD1B { <Zt1>.B-<Zt2>.B }` 这类用 `Zt::'0'` 或 `T::'0'::Zt` 拼出寄存器号，`Zt`、`T` 各自成一个位域条目。

没有 XML 页面的真实指令 60 条：`min_el` 为 `UNKNOWN` 的 6 条（`control` 组，其余按 `EL0`）；访存类标签只有分组可依据（`ldst` 组的 `SETGO*` 记为只写内存），风险标签全为 false（没有伪代码可查）；位域按名字 / 占位符分类，读写 `UNKNOWN`。这些缺省值在数据里不另行标注，使用时请先看 `xml_file` 是否为 `null`。


## 五、V1.0 瘦身后的完整样例


### 标量整数指令：`ADDS_64_addsub_shift`

人工核对的要点：`Rd` 只写，`Rn`/`Rm` 只读；`shift` 是移位类型、`imm6` 是移位量；改标志位；移位量有 JSON 没写的隐含约束，所以 LLVM 有效率不是 100%。

```json
{
 "uid": "A64/dpreg/addsub_shift/ADDS_64_addsub_shift",
 "name": "ADDS_64_addsub_shift",
 "mnemonic": "ADDS",
 "top_group": "dpreg",
 "group_path": [
  "dpreg",
  "addsub_shift"
 ],
 "asm_template": "ADDS <Xd>, <Xn>, <Xm>[, <shift> #<amount>]",
 "xml_file": "adds_addsub_shift.xml",
 "required_features": [],
 "feature_logic": "none",
 "feature_clauses": [],
 "encoding": {
  "mask": "0xFF200000",
  "fixed": "0xAB000000",
  "soft_mask": "0x00000000",
  "soft_value": "0x00000000",
  "bitstring": "10101011xx0xxxxxxxxxxxxxxxxxxxxx"
 },
 "field_constraints": [],
 "bitfields": [
  {
   "start": 0,
   "width": 5,
   "name": "Rd",
   "kind": "reg_gpr",
   "access": "W",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 5,
   "width": 5,
   "name": "Rn",
   "kind": "reg_gpr",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 10,
   "width": 6,
   "name": "imm6",
   "kind": "imm",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  },
  {
   "start": 16,
   "width": 5,
   "name": "Rm",
   "kind": "reg_gpr",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 22,
   "width": 2,
   "name": "shift",
   "kind": "shift_ext",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  }
 ],
 "semantics": {
  "uses_sve": false,
  "uses_sme": false,
  "uses_fp_simd": false,
  "is_branch": false,
  "is_system": false,
  "is_memory": false,
  "is_load": false,
  "is_store": false,
  "is_atomic": false,
  "has_writeback": false,
  "touches_flags": true,
  "min_el": "EL0",
  "has_decode_undef": true,
  "has_constrained_unpredictable": false,
  "has_impdef": false,
  "memory_access_bytes": null
 },
 "validation": {
  "llvm_status": "pass_partial",
  "valid_sample_rate": 0.8
 }
}
```


### 带 [Xn|SP] 的 Load/Store：`LDR_64_ldst_regoff`

人工核对的要点：`Rn` 是基址且允许 SP（31 号编码是 SP 不是 XZR），`Rm` 是变址寄存器，`option`/`S` 是扩展方式和移位量；一次访问 8 字节；不带回写。

```json
{
 "uid": "A64/ldst/ldst_regoff/LDR_64_ldst_regoff",
 "name": "LDR_64_ldst_regoff",
 "mnemonic": "LDR",
 "top_group": "ldst",
 "group_path": [
  "ldst",
  "ldst_regoff"
 ],
 "asm_template": "LDR <Xt>, [<Xn|SP>, [<Wm>|<Xm>][, <extend>[ <amount>]]]",
 "xml_file": "ldr_reg_gen.xml",
 "required_features": [],
 "feature_logic": "none",
 "feature_clauses": [],
 "encoding": {
  "mask": "0xFFE00C00",
  "fixed": "0xF8600800",
  "soft_mask": "0x00000000",
  "soft_value": "0x00000000",
  "bitstring": "11111000011xxxxxxxxx10xxxxxxxxxx"
 },
 "field_constraints": [],
 "bitfields": [
  {
   "start": 0,
   "width": 5,
   "name": "Rt",
   "kind": "reg_gpr",
   "access": "W",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 5,
   "width": 5,
   "name": "Rn",
   "kind": "reg_gpr",
   "access": "R",
   "is_mem_base": true,
   "is_mem_index": false,
   "allow_sp": true,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 12,
   "width": 1,
   "name": "S",
   "kind": "imm",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  },
  {
   "start": 13,
   "width": 3,
   "name": "option",
   "kind": "shift_ext",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  },
  {
   "start": 16,
   "width": 5,
   "name": "Rm",
   "kind": "reg_gpr",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": true,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  }
 ],
 "semantics": {
  "uses_sve": false,
  "uses_sme": false,
  "uses_fp_simd": false,
  "is_branch": false,
  "is_system": false,
  "is_memory": true,
  "is_load": true,
  "is_store": false,
  "is_atomic": false,
  "has_writeback": false,
  "touches_flags": false,
  "min_el": "EL0",
  "has_decode_undef": true,
  "has_constrained_unpredictable": false,
  "has_impdef": false,
  "memory_access_bytes": 8
 },
 "validation": {
  "llvm_status": "pass_partial",
  "valid_sample_rate": 0.7
 }
}
```


### SVE 谓词破坏性指令：Zdn 读写、3 位 Pg：`add_z_p_zz_`

人工核对的要点：`Zdn` 既读又写（破坏性目标），`Pg` 是 3 位谓词寄存器（上限 7）；不访问内存、不改标志位。

```json
{
 "uid": "A64/sve/sve_int_pred_bin/sve_int_bin_pred_arit_0/add_z_p_zz_",
 "name": "add_z_p_zz_",
 "mnemonic": "ADD",
 "top_group": "sve",
 "group_path": [
  "sve",
  "sve_int_pred_bin",
  "sve_int_bin_pred_arit_0"
 ],
 "asm_template": "ADD <Zdn>.<T>, <Pg>/M, <Zdn>.<T>, <Zm>.<T>",
 "xml_file": "add_z_p_zz.xml",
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
 "encoding": {
  "mask": "0xFF3FE000",
  "fixed": "0x04000000",
  "soft_mask": "0x00000000",
  "soft_value": "0x00000000",
  "bitstring": "00000100xx000000000xxxxxxxxxxxxx"
 },
 "field_constraints": [],
 "bitfields": [
  {
   "start": 0,
   "width": 5,
   "name": "Zdn",
   "kind": "reg_sve_z",
   "access": "RW",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 5,
   "width": 5,
   "name": "Zm",
   "kind": "reg_sve_z",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 10,
   "width": 3,
   "name": "Pg",
   "kind": "reg_sve_p",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 7,
   "needs_review": false
  },
  {
   "start": 22,
   "width": 2,
   "name": "size",
   "kind": "size_cfg",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  }
 ],
 "semantics": {
  "uses_sve": true,
  "uses_sme": false,
  "uses_fp_simd": false,
  "is_branch": false,
  "is_system": false,
  "is_memory": false,
  "is_load": false,
  "is_store": false,
  "is_atomic": false,
  "has_writeback": false,
  "touches_flags": false,
  "min_el": "EL0",
  "has_decode_undef": false,
  "has_constrained_unpredictable": false,
  "has_impdef": false,
  "memory_access_bytes": null
 },
 "validation": {
  "llvm_status": "pass_all",
  "valid_sample_rate": 1.0
 }
}
```


### SME 指令：`fmopa_za_pp_zz_32`

人工核对的要点：`ZAda` 是 ZA tile（累加，既读又写），`Pn`/`Pm` 是谓词，`Zn`/`Zm` 只读；uses_sme 为 true。

```json
{
 "uid": "A64/sme/mortlach_32bit_fp_prod/mortlach_f32f32_prod/fmopa_za_pp_zz_32",
 "name": "fmopa_za_pp_zz_32",
 "mnemonic": "FMOPA",
 "top_group": "sme",
 "group_path": [
  "sme",
  "mortlach_32bit_fp_prod",
  "mortlach_f32f32_prod"
 ],
 "asm_template": "FMOPA <ZAda>.S, <Pn>/M, <Pm>/M, <Zn>.S, <Zm>.S",
 "xml_file": "fmopa_za_pp_zz.xml",
 "required_features": [
  "FEAT_SME"
 ],
 "feature_logic": "all_of",
 "feature_clauses": [
  [
   "FEAT_SME"
  ]
 ],
 "encoding": {
  "mask": "0xFFE0001C",
  "fixed": "0x80800000",
  "soft_mask": "0x00000000",
  "soft_value": "0x00000000",
  "bitstring": "10000000100xxxxxxxxxxxxxxxx000xx"
 },
 "field_constraints": [],
 "bitfields": [
  {
   "start": 0,
   "width": 2,
   "name": "ZAda",
   "kind": "reg_sme_za",
   "access": "RW",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 3,
   "needs_review": false
  },
  {
   "start": 5,
   "width": 5,
   "name": "Zn",
   "kind": "reg_sve_z",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  },
  {
   "start": 10,
   "width": 3,
   "name": "Pn",
   "kind": "reg_sve_p",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 7,
   "needs_review": false
  },
  {
   "start": 13,
   "width": 3,
   "name": "Pm",
   "kind": "reg_sve_p",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 7,
   "needs_review": false
  },
  {
   "start": 16,
   "width": 5,
   "name": "Zm",
   "kind": "reg_sve_z",
   "access": "R",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": 31,
   "needs_review": false
  }
 ],
 "semantics": {
  "uses_sve": false,
  "uses_sme": true,
  "uses_fp_simd": false,
  "is_branch": false,
  "is_system": false,
  "is_memory": false,
  "is_load": false,
  "is_store": false,
  "is_atomic": false,
  "has_writeback": false,
  "touches_flags": false,
  "min_el": "EL0",
  "has_decode_undef": false,
  "has_constrained_unpredictable": false,
  "has_impdef": false,
  "memory_access_bytes": null
 },
 "validation": {
  "llvm_status": "pass_all",
  "valid_sample_rate": 1.0
 }
}
```


### EL1+ 的系统指令：`HVC_EX_exception`

人工核对的要点：min_el 为 EL1+：伪代码里 `if PSTATE.EL == EL0 then Undefined()`；只有一个立即数操作数。

```json
{
 "uid": "A64/control/exception/HVC_EX_exception",
 "name": "HVC_EX_exception",
 "mnemonic": "HVC",
 "top_group": "control",
 "group_path": [
  "control",
  "exception"
 ],
 "asm_template": "HVC #<imm>",
 "xml_file": "hvc.xml",
 "required_features": [],
 "feature_logic": "none",
 "feature_clauses": [],
 "encoding": {
  "mask": "0xFFE0001F",
  "fixed": "0xD4000002",
  "soft_mask": "0x00000000",
  "soft_value": "0x00000000",
  "bitstring": "11010100000xxxxxxxxxxxxxxxx00010"
 },
 "field_constraints": [],
 "bitfields": [
  {
   "start": 5,
   "width": 16,
   "name": "imm16",
   "kind": "imm",
   "access": "NONE",
   "is_mem_base": false,
   "is_mem_index": false,
   "allow_sp": false,
   "reg_max": null,
   "needs_review": false
  }
 ],
 "semantics": {
  "uses_sve": false,
  "uses_sme": false,
  "uses_fp_simd": false,
  "is_branch": false,
  "is_system": true,
  "is_memory": false,
  "is_load": false,
  "is_store": false,
  "is_atomic": false,
  "has_writeback": false,
  "touches_flags": false,
  "min_el": "EL1+",
  "has_decode_undef": false,
  "has_constrained_unpredictable": false,
  "has_impdef": false,
  "memory_access_bytes": null
 },
 "validation": {
  "llvm_status": "pass_all",
  "valid_sample_rate": 1.0
 }
}
```


## 六、字段说明与用法

- `a64_templates_v1.jsonl`：4429 行，每行一条真实指令；别名只保留在上一阶段的 raw 文件里。
- `encoding`：`mask`/`fixed` 是强固定位；`soft_mask`/`soft_value` 是“应为”位，实例化时默认按 `soft_value` 填充；`bitstring` 里 `0/1` 固定、`x` 变量、`?` 未指定。
- `field_constraints`：只含 `status == "restrictive"` 的约束，`ranges` 以位域的 (start, width) 定位——同名位域可能不止一个，不能用名字当键。
- `bitfields[]`：`kind` 取 reg_gpr / reg_simd / reg_sve_z / reg_sve_p / reg_sme_za / imm / cond / shift_ext / size_cfg / other；`access` 取 R / W / RW / NONE / UNKNOWN；`needs_review` 为 true 的条目需要人工确认。
- `semantics.memory_access_bytes`：单次访存字节数（1/2/4/8/16）、`"scalable"` 或 null，null 的原因见第三节的表。
- `validation.valid_sample_rate`：LLVM 能正确解码的合规样本比例，越低说明隐含约束越强。
- `xml_file` 为 null 的 60 条没有 XML 语义来源，使用前先读第四节的说明。
- 重新生成：`python -I scripts/build_v1_templates.py --raw output/a64_templates_raw.jsonl --validation output/llvm_validation.json --mapping output/xml_mapping.json --xml-dir <XML 目录> --out output/a64_templates_v1.jsonl --report output/v1_report.md`。
- 上一阶段的产出（raw 文件、统计报告、探查笔记、README、提取脚本）本阶段没有改动。
