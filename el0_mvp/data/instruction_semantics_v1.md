# 指令行为语义 sidecar 摘要（`data/instruction_semantics_v1.jsonl`）

由 `gen/build_semantics.py` 维护，与 JSONL 一起重新生成；字段含义见脚本开头的说明。规范依据：Arm 机读规范 ISA_A64_xml_A_profile-2026-09；模板库 `a64_templates_v1.jsonl` 的 SHA-256 前 16 位 `f60ef39c3c57e76c`。

- 覆盖模板 1570 条（EL0、有 XML 页面、非分支 / 系统 / SVE / SME、llvm_status 是 pass_all 的模板，加上暂存队列里整族挂起的模板）。
- 与模板库 V1 的 `is_load` / `is_store` 不一致的 81 条：V1 按 XML 整页粗记（例如 LD1 与 ST1 同时为真、独占加载也算成写），这里以规范伪代码为准。

## mem_class

| mem_class | 模板数 | access_bytes 为 null | affected_by_lse2 | 挂起 |
|---|---:|---:|---:|---|
| `none` | 771 | 771 | 0 | `mte` 6、`pauth` 44 |
| `load` | 52 | 0 | 0 | `pauth` 4 |
| `store` | 23 | 0 | 0 | — |
| `atomic` | 368 | 0 | 322 | — |
| `exclusive` | 32 | 0 | 32 | — |
| `acq_rel` | 57 | 0 | 57 | — |
| `pair_load` | 15 | 0 | 0 | — |
| `pair_store` | 12 | 0 | 0 | — |
| `simd_ldst` | 210 | 70 | 0 | — |
| `literal_load` | 6 | 0 | 0 | — |
| `prefetch` | 5 | 5 | 0 | — |
| `mte_tag` | 19 | 3 | 0 | `mte` 19 |

`none` 里有 6 条是 MTE 的纯寄存器指令（ADDG / SUBG / IRG / GMI / SUBP / SUBPS，不访存，只为整族挂起才收进来）。

## align_rule

| align_rule | 模板数 | 含义 |
|---|---:|---|
| `none` | 1094 | 普通访存，非对齐地址不报对齐故障 |
| `lse2` | 354 | 独占 / 原子访问（accdesc.exclusive || accdesc.atomicop）：!IsFeatureImplemented(FEAT_LSE2) || !AllInSCAGranule(address, size) |
| `block16` | 57 | 带 acquire / release 语义的访问（acqsc / acqpc / relsc）：SCTLR_ELx.nAA == 0 时每个寄存器的访问要落在同一个 16 字节块里。规范字面与 FEAT_LSE2 无关；实测没有 LSE2 的机器上 LDAR / STLR 在 16 字节块内不对齐也报 SIGBUS，有 LSE2 的照常执行 |
| `always` | 48 | rcw、ls64 或 AccessType_GCS 的访问：不对齐就报 |
| `tag16` | 17 | MTE 标签存储：AArch64.MemTagWrite() 要求地址按 16 字节粒度（TAG_GRANULE）对齐；标签读取（MemTagRead）不要求，地址向下取整 |

对齐要求严格（`align_strict`：单指令生成器据此把偏移和变址取访问字节数的整数倍）的模板 459 条。
伪代码按哪一级匹配到页面里的段：不访存 773、同组 268、同组同助记符 157、整页 172、精确 200。

## 暂存队列

| suspend_group | 类别 | 触发特性 | 范围 | 模板数 | 理由 |
|---|---|---|---|---:|---|
| `pauth` | 有状态 / 配对指令 | `FEAT_PAuth` | 整族（含分支 / 提示 / 非 EL0） | 48 | 结果依赖每个进程随机的密钥；实现了 FEAT_FPAC 的机器上校验类指令校验失败必报异常（Authenticate() 里调 AArch64_PACFailException()） |
| `mte` | 有状态 / 配对指令 | `FEAT_MTE`、`FEAT_MTE2`、`FEAT_MTE3` | 只算结构候选里的模板 | 25 | 行为依赖标签内存和内核的标签检查配置；标签指令要配成“写标签 → 读标签”的序列才有可比性 |

PAuth 各角色：`sign` 14 条、`auth` 26 条、`strip` 3 条、`auth_load` 4 条、`generate` 1 条（角色的含义见 JSONL 文件头的 `pauth_role_values`）。

## state_note

| 标签 | 模板数 | 含义 |
|---|---:|---|
| `exclusive_store` | 16 | 独占存储。单条指令的用例里只走得到“失败”路径：每条用例末尾的 BRK → 信号返回走 AArch64_ExceptionReturn()，里面有 ClearExclusiveLocal()，本地监视器在下一条用例之前已被清掉 |
| `exclusive_load` | 16 | 独占加载。读取本身总是成功，监视器在下一条用例之前被清（同 exclusive_store） |
| `sp_base_capable` | 792 | 访存基址可以用 SP（基址位域 allow_sp） |
| `sp_write_capable` | 197 | 结果寄存器或回写可以落到 SP 上（reg_gpr 位域 allow_sp 且访问含 W） |
| `literal_load` | 6 | PC 相对的字面量加载：地址 = 指令地址 + 19 位偏移 × 4 |
| `prefetch_no_result` | 5 | 预取：没有架构上可见的结果寄存器或内存变化 |
| `gcs_access` | 2 | 访问类型是 AccessType_GCS（Guarded Control Stack 的内存页），非对齐即报对齐故障 |
| `mte_config_dependent` | 25 | MTE 标签指令：行为依赖标签内存和内核的标签检查配置（README 第 12 节） |

## reads_nzcv

执行时要读 NZCV 的模板 33 条（依据：执行时要不要读 NZCV：Operation 伪代码里有 ConditionHolds(cond)，或者读了 PSTATE.N / Z / C / V（赋值不算）；null 表示没有 XML 页面或找不到伪代码。依据写在 reads_nzcv_basis 里）：`ADC` 2、`ADCS` 2、`CCMN` 4、`CCMP` 4、`CSEL` 2、`CSINC` 2、`CSINV` 2、`CSNEG` 2、`FCCMP` 3、`FCCMPE` 3、`FCSEL` 3、`SBC` 2、`SBCS` 2。判不出的 0 条。

## 解码段的 UNDEFINED 条件（decode_undef）

规范解码段里 if … then EndOfDecode(Decode_UNDEF) 的全部条件，嵌套的 if 展平成合取；位域位置取自规范页的寄存器图。骨架池与 gen/run_s2_stages.py 用它逐条编码判断：在某个特性集下未定义的编码不发给缺那个特性的机器。状态：none 186、ok 1312、unparsed 72；有条件的模板 1312 条；规范页写死的位与模板库的 mask / fixed 对不上的 0 条；有解析不了的条件的 72 条。

只对一部分位域取值才要求的特性（feats_part）涉及 1 条模板。其中模板库的 required_features 里没有这个特性的 1 条要留意：这样的模板会分到缺这个特性的机器所在的桶，只有逐条编码判断才能把在它上面未定义的取值挡住。

| 模板 | feats_part | 其中不在 required_features 里的 |
|---|---|---|
| `simd_dp/asisdshf/FCVTZS_asisdshf_C` | `FEAT_FP16` | `FEAT_FP16` |



## access_bytes 无法确切判定的清单（73 条）

| 模板 | 指令 | mem_class | 原因 |
|---|---|---|---|
| `ldst/asisdlse/ST1_asisdlse_R4_4v` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/ST1_asisdlse_R3_3v` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/ST1_asisdlse_R1_1v` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/ST2_asisdlse_R2` | ST2 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/ST1_asisdlse_R2_2v` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/LD1_asisdlse_R4_4v` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/LD1_asisdlse_R3_3v` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/LD1_asisdlse_R1_1v` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/LD2_asisdlse_R2` | LD2 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlse/LD1_asisdlse_R2_2v` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_R4_r4` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST3_asisdlsep_R3_r` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_R3_r3` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_R1_r1` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST2_asisdlsep_R2_r` | ST2 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_R2_r2` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_I4_i4` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_I3_i3` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_I1_i1` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/ST1_asisdlsep_I2_i2` | ST1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_R4_r4` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_R3_r3` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_R1_r1` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_R2_r2` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_I4_i4` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_I3_i3` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_I1_i1` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsep/LD1_asisdlsep_I2_i2` | LD1 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/ST3_asisdlso_B3_3b` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/ST3_asisdlso_H3_3h` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/ST3_asisdlso_S3_3s` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/ST3_asisdlso_D3_3d` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/ST4_asisdlso_D4_4d` | ST4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD3_asisdlso_B3_3b` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD3_asisdlso_H3_3h` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD3_asisdlso_S3_3s` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD3_asisdlso_D3_3d` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD1R_asisdlso_R1` | LD1R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD3R_asisdlso_R3` | LD3R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD4_asisdlso_D4_4d` | LD4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD2R_asisdlso_R2` | LD2R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlso/LD4R_asisdlso_R4` | LD4R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_BX3_r3b` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_HX3_r3h` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_SX3_r3s` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_DX3_r3d` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_B3_i3b` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_H3_i3h` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_S3_i3s` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST3_asisdlsop_D3_i3d` | ST3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST4_asisdlsop_DX4_r4d` | ST4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/ST4_asisdlsop_D4_i4d` | ST4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_BX3_r3b` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_HX3_r3h` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_SX3_r3s` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_DX3_r3d` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD1R_asisdlsop_RX1_r` | LD1R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3R_asisdlsop_RX3_r` | LD3R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_B3_i3b` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_H3_i3h` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_S3_i3s` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3_asisdlsop_D3_i3d` | LD3 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD1R_asisdlsop_R1_i` | LD1R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD3R_asisdlsop_R3_i` | LD3R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD4_asisdlsop_DX4_r4d` | LD4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD2R_asisdlsop_RX2_r` | LD2R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD4R_asisdlsop_RX4_r` | LD4R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD4_asisdlsop_D4_i4d` | LD4 | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD2R_asisdlsop_R2_i` | LD2R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/asisdlsop/LD4R_asisdlsop_R4_i` | LD4R | `simd_ldst` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/ldsttags/STZGM_64bulk_ldsttags` | STZGM | `mte_tag` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/ldsttags/STGM_64bulk_ldsttags` | STGM | `mte_tag` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |
| `ldst/ldsttags/LDGM_64bulk_ldsttags` | LDGM | `mte_tag` | 大小随变体（size / Q 位）或运行时的系统寄存器而定，模板库里是 null |

## 判定不了、需要人看的（54 条）

- `A64/ldst/memop_128/SWPP_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.SWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSWPP_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSETP_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSETP_128_memop_128）
- `A64/ldst/memop_128/LDCLRPL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.LDCLRP_128_memop_128）
- `A64/ldst/memop_128/RCWSWPPL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSETPL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSETP_128_memop_128）
- `A64/ldst/memop_128/LDCLRPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.LDCLRP_128_memop_128）
- `A64/ldst/memop_128/LDSETPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.LDSETP_128_memop_128）
- `A64/ldst/memop_128/SWPPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.SWPP_128_memop_128）
- `A64/ldst/memop_128/RCWCLRPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWCLRP_128_memop_128）
- `A64/ldst/memop_128/RCWSWPPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSETPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSETP_128_memop_128）
- `A64/ldst/memop_128/SWPPAL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.SWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSWPPAL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSCLRP_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSCLRP_128_memop_128）
- `A64/ldst/memop_128/RCWSSETP_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSSETP_128_memop_128）
- `A64/ldst/memop_128/RCWSSWPPL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSSWPP_128_memop_128）
- `A64/ldst/memop_128/RCWSSETPA_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSSETP_128_memop_128）
- `A64/ldst/memop_128/RCWSCLRPAL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>   EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSCLRP_128_memop_128）
- `A64/ldst/memop_128/RCWSSWPPAL_128_memop_128`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.memop_128.RCWSSWPP_128_memop_128）
- `A64/ldst/ldstexclr_unpriv/STTXR_SR32_ldstexclr_unpriv`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstexclr_unpriv.STTXR_SR32_ldstexclr_unpriv）
- `A64/ldst/ldstexclr_unpriv/STLTXR_SR32_ldstexclr_unpriv`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstexclr_unpriv.STLTXR_SR32_ldstexclr_unpriv）
- `A64/ldst/ldstexclr_unpriv/STTXR_SR64_ldstexclr_unpriv`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstexclr_unpriv.STTXR_SR32_ldstexclr_unpriv）
- `A64/ldst/ldstexclr_unpriv/STLTXR_SR64_ldstexclr_unpriv`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstexclr_unpriv.STLTXR_SR32_ldstexclr_unpriv）
- `A64/ldst/ldapstl_writeback/STLR_32S_ldapstl_writeback`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.ldst.ldapstl_writeback.STLR_32S_ldapstl_writeback）
- `A64/ldst/ldapstl_writeback/LDAPR_32L_ldapstl_writeback`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.ldst.ldapstl_writeback.LDAPR_32L_ldapstl_writeback）
- `A64/ldst/ldapstl_writeback/STLR_64S_ldapstl_writeback`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.ldst.ldapstl_writeback.STLR_32S_ldapstl_writeback）
- `A64/ldst/ldapstl_writeback/LDAPR_64L_ldapstl_writeback`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.ldst.ldapstl_writeback.LDAPR_32L_ldapstl_writeback）
- `A64/ldst/ldstnapair_offs/LDTNP_64_ldstnapair_offs`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstnapair_offs.LDTNP_64_ldstnapair_offs）
- `A64/ldst/ldstnapair_offs/LDTNP_Q_ldstnapair_offs`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：;     
        when Constraint_UNDEF =>      EndOfDecode(Decode_UNDEF);
        when Constraint_NOP =>（A64.ldst.ldstnapair_offs.LDTNP_Q_ldstnapair_offs）
- `A64/ldst/ldst_pac/LDRAA_64_ldst_pac`：解码段里有带特性项的条件没能解析：不认识的条件写法：boolean = FALSE;
if wback && n == t && n != 31（A64.ldst.ldst_pac.LDRAA_64_ldst_pac）
- `A64/ldst/ldst_pac/LDRAA_64W_ldst_pac`：解码段里有带特性项的条件没能解析：不认识的条件写法：boolean = FALSE;
if wback && n == t && n != 31（A64.ldst.ldst_pac.LDRAA_64_ldst_pac）
- `A64/ldst/ldst_pac/LDRAB_64_ldst_pac`：解码段里有带特性项的条件没能解析：不认识的条件写法：boolean = FALSE;
if wback && n == t && n != 31（A64.ldst.ldst_pac.LDRAA_64_ldst_pac）
- `A64/ldst/ldst_pac/LDRAB_64W_ldst_pac`：解码段里有带特性项的条件没能解析：不认识的条件写法：boolean = FALSE;
if wback && n == t && n != 31（A64.ldst.ldst_pac.LDRAA_64_ldst_pac）
- `A64/dpreg/dp_1src/PACIA_64P_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACIA_64P_dp_1src）
- `A64/dpreg/dp_1src/PACIB_64P_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACIB_64P_dp_1src）
- `A64/dpreg/dp_1src/PACDA_64P_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACDA_64P_dp_1src）
- `A64/dpreg/dp_1src/PACDB_64P_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACDB_64P_dp_1src）
- `A64/dpreg/dp_1src/PACIZA_64Z_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACIA_64P_dp_1src）
- `A64/dpreg/dp_1src/PACIZB_64Z_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACIB_64P_dp_1src）
- `A64/dpreg/dp_1src/PACDZA_64Z_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACDA_64P_dp_1src）
- `A64/dpreg/dp_1src/PACDZB_64Z_dp_1src`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：31（A64.dpreg.dp_1src.PACDB_64P_dp_1src）
- `A64/simd_dp/asimdins/UMOV_asimdins_W_w`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：64（A64.simd_dp.asimdins.UMOV_asimdins_W_w）
- `A64/simd_dp/asimdins/UMOV_asimdins_X_x`：解码段里有带特性项的条件没能解析：比较的不是位串字面量：64（A64.simd_dp.asimdins.UMOV_asimdins_W_w）
- `A64/simd_dp/float2int/FMOV_32S_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_S32_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_32H_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_H32_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_64D_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_D64_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_64VX_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_V64I_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_64H_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
- `A64/simd_dp/float2int/FMOV_H64_float2int`：解码段里有带特性项的条件没能解析：UNDEFINED 写在 case 或循环体里：&& fltsize != intsize then EndOfDecode(Decode_UNDEF); end;
        op =（A64.simd_dp.float2int.FMOV_32H_float2int）
