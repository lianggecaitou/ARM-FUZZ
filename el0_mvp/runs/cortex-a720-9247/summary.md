# 单指令执行汇总：`cortex-a720-9247`

由 `gen/inspect_results.py` 生成，数字全部来自 `cases.bin`、`cases_meta.jsonl`、`results.bin` 三份文件的逐条比对。

## 一、总览

| 项目 | 数值 |
|---|---|
| 用例总数 | 2227 |
| 其中：指令池样本 | 2226 条样本，来自 1113 条模板 |
| 其中：显式负向用例（UDF #0） | 1 |
| 其中：显式故障用例（gen/fault_cases.py） | 0 |
| 执行的指令 | 每条用例 1 条指令，之后紧跟 BRK #0 |
| 初始状态 | FPCR = 0x0000000002000000，SP = 0x000000001000C000，基址寄存器 = 沙箱 + 0x8000 |
| 结果文件头 | 机器 `cortex-a720-9247`，内核 `6.1.44-cix-build-generic`，执行器版本 2，页大小 4096，开始于 2026-12-24 14:34:29；用例集（cases.bin）的 FNV-1a 64 `0xEE165B7D0903AD1F` |
| 内存记录文件 | `results_mem.bin`，改动过内存的用例 461 条 |

模板库 `a64_templates_v1.jsonl` 的 SHA-256：`f60ef39c3c57e76c89d30f0dff3e1c17c20804902e9b78eabe238664d85e954a`；随机种子：20261211

结束方式：

| 结束方式 | 条数 | 其中不在指令池里的用例 |
|---|---|---|
| 正常结束 | 2224 | 0 |
| UDF（预期中的 SIGILL） | 3 | 1 |

**结论：非 UDF 却触发 SIGILL 的指令 0 条；SIGSEGV / SIGBUS 0 条；其他异常 0 条。**

## 二、top_group × 信号

| top_group | 正常结束 | UDF（预期中的 SIGILL） | 非 UDF 的 SIGILL | SIGSEGV | SIGBUS | SIGFPE | 其他 / 异常 | 合计 |
|---|---|---|---|---|---|---|---|---|
| dpimm | 50 |  |  |  |  |  |  | 50 |
| dpreg | 152 |  |  |  |  |  |  | 152 |
| ldst | 1018 |  |  |  |  |  |  | 1018 |
| reserved |  | 3 |  |  |  |  |  | 3 |
| simd_dp | 1004 |  |  |  |  |  |  | 1004 |
| **合计** | 2224 | 3 |  |  |  |  |  | 2227 |

## 三、非 UDF 却触发 SIGILL 的指令（完整列出）

没有。全部 3 条 SIGILL 都来自 UDF（显式的 UDF #0 与 UDF 模板的样本）。

## 四、SIGSEGV / SIGBUS 原因分析

归类规则（信号与 si_code 是实测值）：

- SIGBUS + si_code 1（BUS_ADRALN）：对齐错误。普通 load / store 在 AArch64 Linux 上允许非对齐；原子指令（CAS、SWP、LDADD、LDSET 一类）、独占访问（LDXR / STXR）、acquire-release（LDAR / STLR / LDAPR）要求按访问宽度自然对齐，否则出错，且出错地址就是那条没有对齐的访问地址。
- SIGSEGV + si_code 2（SEGV_ACCERR）：地址已经映射但没有权限。沙箱前后各有一页 PROT_NONE 的护栏页，代码页只读可执行。一次访问跨越沙箱末尾时，出错地址是落进护栏页的那一页的地址，而不是访问的起点。
- SIGSEGV + si_code 1（SEGV_MAPERR）：地址没有映射，也就是偏移大到越过了沙箱和护栏页：比例立即数偏移、变址寄存器的大数值，或者 32 位变址寄存器里存着负数、按无符号数扩展再移位。

本次运行没有出现 SIGSEGV / SIGBUS。生成阶段把基址寄存器统一设在沙箱正中、地址偏移取小值，正常样本都落在沙箱内，所以这几类故障没有自然出现。上面三条规则的每一条都用 `gen/fault_cases.py` 构造的故障用例在真机上验证过，结果见同目录下的 `faults/summary.md`（没有这个目录就还没有跑过）。

## 五、状态变化统计

| 项目（只统计指令池样本） | 用例数 | 备注 |
|---|---|---|
| 沙箱内存有改动 | 461 | 改动字节合计 3532，单条最多 64 |
| 指令用到的 X 寄存器有变化 | 1025 |  |
| 指令用到的 V 寄存器有变化 | 1035 |  |
| SP 有变化 | 0 |  |
| NZCV 有变化 | 78 |  |
| FPSR 有变化 | 366 | 浮点运算设置了异常标志位 |
| FPCR 有变化 | 0 |  |

| 检查项（全部用例） | 结果 |
|---|---|
| FPCR 保持初始值（指令池里没有写 FPCR 的指令） | 全部 2227 条通过 |
| 每次都从信号现场读到了 FPSIMD 记录（读出的 FPCR 不是 0） | 全部 2227 条通过 |
| 出信号时 PC 在测试指令区内 | 全部 2227 条通过 |
| 结果文件头里的机器代号与这次汇总的机器代号（cortex-a720-9247）一致 | 全部 2227 条通过 |
| 内存记录（results_mem.bin）与 results.bin 逐条对齐，改动字节数一致 | 全部 2227 条通过 |

## 六、5 条正常样例

挑选规则固定（先满足类别条件，再偏向更典型的，最后取 case_id 最小的），同一批结果每次挑出同样的样例。
“执行前”取自 cases.bin，“执行后”取自 results.bin；X 寄存器按 64 位显示，V 寄存器按 128 位显示、高 64 位在前。

### 整数：`extr w26, w8, w18, #1`

case 3，编码 `0x1392051A`，模板 `EXTR_32_extract`。

| 寄存器 / 状态 | 执行前 | 执行后 | 变化 |
|---|---|---|---|
| x26 | 0x7FFFFFFFFFFFFFFE | 0x000000000AF066C5 | 变了 |
| x8 | 0x0000000080000000 | 0x0000000080000000 |  |
| x18 | 0xB413ECFB15E0CD8B | 0xB413ECFB15E0CD8B |  |
| NZCV | 0000000D | 0000000D |  |
| FPSR | 00000000 | 00000000 |  |

- 沙箱改动了 **0** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0x3EC3B5C8CEC4883C`。

### 浮点 / SIMD：`fmulx h1, h8, h10`

case 1251，编码 `0x5E4A1D01`，模板 `FMULX_asisdsamefp16_only`。

| 寄存器 / 状态 | 执行前 | 执行后 | 变化 |
|---|---|---|---|
| v1 | 00000001C72ADA623EC63CB2FFC00000 | 00000000000000000000000000008000 | 变了 |
| v8 | 00000000000000011FF8000000000000 | 00000000000000011FF8000000000000 |  |
| v10 | C30E08848168D10F77B78EDFDC98D5D0 | C30E08848168D10F77B78EDFDC98D5D0 |  |
| NZCV | 00000003 | 00000003 |  |
| FPSR | 00000000 | 00000000 |  |

- 沙箱改动了 **0** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0xCB5658D9E80B9AC1`。

### Load：`ldr w0, [x18, #8]`

case 1053，编码 `0xB9400A40`，模板 `LDR_32_ldst_pos`。

| 寄存器 / 状态 | 执行前 | 执行后 | 变化 |
|---|---|---|---|
| x0 | 0x000000009FA46C39 | 0x0000000023E3B2EC | 变了 |
| x18 | 0x0000000010008000 | 0x0000000010008000 |  |
| NZCV | 00000002 | 00000002 |  |
| FPSR | 00000000 | 00000000 |  |

- 访存地址：基址 x18 = 0x0000000010008000 + 8 = 0x0000000010008008（沙箱内偏移 0x8008）
- 初始镜像里从该地址起的 16 字节（按地址从低到高）：`ECB2E32358002DB1E5BF7FCA16B98568`
- 核对：x0 执行后的值 与初始镜像该处起 4 字节（小端）完全一致
- 沙箱改动了 **0** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0x7A550CB7C1A2BE92`。

### Store：`str x0, [x14, #32]`

case 1061，编码 `0xF90011C0`，模板 `STR_64_ldst_pos`。

| 寄存器 / 状态 | 执行前 | 执行后 | 变化 |
|---|---|---|---|
| x0 | 0x4D50C3F1D3CF8E4D | 0x4D50C3F1D3CF8E4D |  |
| x14 | 0x0000000010008000 | 0x0000000010008000 |  |
| NZCV | 00000001 | 00000001 |  |
| FPSR | 00000000 | 00000000 |  |

- 访存地址：基址 x14 = 0x0000000010008000 + 32 = 0x0000000010008020（沙箱内偏移 0x8020）
- 初始镜像里从该地址起的 16 字节（按地址从低到高）：`3AB3986420B1CCD3C7443B3B54577D65`
- 沙箱改动了 **8** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0x6683DF27E270DE30`。
- 改动前后的字节（来自 `results_mem.bin`，偏移相对沙箱起点，按地址从低到高）：
  - 沙箱 + 0x8020，长 8：执行前 `3AB3986420B1CCD3`，执行后 `4D8ECFD3F1C3504D`

### 修改标志位：`adds w0, w12, #651, lsl #12`

case 13，编码 `0x314A2D80`，模板 `ADDS_32S_addsub_imm`。

| 寄存器 / 状态 | 执行前 | 执行后 | 变化 |
|---|---|---|---|
| x0 | 0x0000000000000001 | 0x000000009C3B085B | 变了 |
| x12 | 0x1B3F4FB89C12585B | 0x1B3F4FB89C12585B |  |
| NZCV | 0000000E | 00000008 | 变了 |
| FPSR | 00000000 | 00000000 |  |

- 沙箱改动了 **0** 个字节；执行后整块沙箱的 FNV-1a 64 哈希是 `0x014AAE05A5CF1A24`。

## 七、生成阶段的记录（来自 gen_info.json）

解码核对工具：Ubuntu LLVM version 20.1.2（`/usr/bin/llvm-mc --disassemble --triple=aarch64 --mattr=+all`）。候选编码先满足模板自身的约束，再交给 llvm-mc 反汇编：解码不出、或解出来不是本模板这个变体的候选重抽。

| 项目 | 数值 |
|---|---|
| 重抽：解码不出 | 63 个候选，涉及 8 条模板 |
| 重抽：解出来不是本模板的变体 | 6902 |
| 最终仍解码不出的样本 | 0 |
| 最终走了退路（能解码，但 LLVM 打印的不是模板自己的助记符）的样本 | 34 |

抽到过“解码不出”的候选的模板。封板的模板库只记了“可能未定义”的标志，没有记具体条件，这些就是没写成约束的隐含条件（每条模板的两个最终样本都通过了核对）：

| 模板 | 被重抽的候选数 |
|---|---|
| ORR_32_log_imm | 1 |
| INS_asimdins_IR_r | 22 |
| INS_asimdins_IV_v | 34 |
| FNEG_asimdmisc_R | 1 |
| NEG_asimdmisc_R | 1 |
| SUQADD_asimdmisc_R | 1 |
| UZP1_asimdperm_only | 1 |
| SSHL_asimdsame_only | 2 |

走退路的样本：LLVM 对这些编码总是打印别名（例如把 LSLV 打印成 lsl、把 INS 打印成 mov），试满次数也等不到模板自己的助记符。编码合法、能解码，照常上机执行：

| 模板 | 编码 | LLVM 反汇编 |
|---|---|---|
| SBFM_64M_bitfield | 0x937F33B6 | sbfiz	x22, x29, #1, #13 |
| SBFM_64M_bitfield | 0x935FFABE | sbfx	x30, x21, #31, #32 |
| BFM_64M_bitfield | 0xB37F7BDB | bfi	x27, x30, #1, #31 |
| BFM_64M_bitfield | 0xB340338C | bfxil	x12, x28, #0, #13 |
| UBFM_64M_bitfield | 0xD34280A2 | ubfx	x2, x5, #2, #31 |
| UBFM_64M_bitfield | 0xD360E63F | ubfx	xzr, x17, #32, #26 |
| LSLV_32_dp_2src | 0x1ACB22EC | lsl	w12, w23, w11 |
| LSLV_32_dp_2src | 0x1AD7230C | lsl	w12, w24, w23 |
| LSRV_32_dp_2src | 0x1AD2251D | lsr	w29, w8, w18 |
| LSRV_32_dp_2src | 0x1ACD27A7 | lsr	w7, w29, w13 |
| ASRV_32_dp_2src | 0x1ADF2BDF | asr	wzr, w30, wzr |
| ASRV_32_dp_2src | 0x1ACC2A77 | asr	w23, w19, w12 |
| RORV_32_dp_2src | 0x1AD12FF6 | ror	w22, wzr, w17 |
| RORV_32_dp_2src | 0x1ADD2F2D | ror	w13, w25, w29 |
| LSLV_64_dp_2src | 0x9AC720C9 | lsl	x9, x6, x7 |
| LSLV_64_dp_2src | 0x9AC22070 | lsl	x16, x3, x2 |
| LSRV_64_dp_2src | 0x9AD324E9 | lsr	x9, x7, x19 |
| LSRV_64_dp_2src | 0x9AD1279F | lsr	xzr, x28, x17 |
| ASRV_64_dp_2src | 0x9AC52AE8 | asr	x8, x23, x5 |
| ASRV_64_dp_2src | 0x9AD12B5B | asr	x27, x26, x17 |
| RORV_64_dp_2src | 0x9AD62D72 | ror	x18, x11, x22 |
| RORV_64_dp_2src | 0x9ACF2F1F | ror	xzr, x24, x15 |
| INS_asimdins_IR_r | 0x4E1F1FEA | mov	v10.b[15], wzr |
| INS_asimdins_IR_r | 0x4E1C1E0F | mov	v15.s[3], w16 |
| UMOV_asimdins_X_x | 0x4E183DC5 | mov	x5, v14.d[1] |
| UMOV_asimdins_X_x | 0x4E183CB9 | mov	x25, v5.d[1] |
| INS_asimdins_IV_v | 0x6E0715A2 | mov	v2.b[3], v13.b[2] |
| INS_asimdins_IV_v | 0x6E1865B4 | mov	v20.d[1], v13.d[1] |
| BFMLAL_asimdsame2_F_ | 0x2ED2FDF5 | bfmlalb	v21.4s, v15.8h, v18.8h |
| BFMLAL_asimdsame2_F_ | 0x2ED5FC7D | bfmlalb	v29.4s, v3.8h, v21.8h |
| NOT_asimdmisc_R | 0x6E205905 | mvn	v5.16b, v8.16b |
| NOT_asimdmisc_R | 0x2E205A7E | mvn	v30.8b, v19.8b |
| BFMLAL_asimdelem_F | 0x4FE5F0EE | bfmlalt	v14.4s, v7.8h, v5.h[2] |
| BFMLAL_asimdelem_F | 0x4FE8F9C2 | bfmlalt	v2.4s, v14.8h, v8.h[6] |

## 八、已知局限

- 模板库里的 `is_load` / `is_store` 等语义标记是按 XML 页面记的，覆盖同页的多种指令（例如 LD1 与 ST1 在同一页），所以样例挑选时区分 load 与 store 用的是反汇编出来的助记符。
- 执行器第 1 版写的结果文件没有文件头，也没有内存记录（`results_mem.bin`），对这样的旧结果 Store 样例只能给出改动字节数，给不出改后的字节；第 2 版起的结果给出改动前后的字节。
- 单条指令只取 2 个样本，寄存器与立即数是随机的，样本覆盖不到一条指令的全部取值空间。
