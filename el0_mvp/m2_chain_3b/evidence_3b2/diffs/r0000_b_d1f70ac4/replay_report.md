# 差异回放报告：r0000_b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3b2/batches/r0000_b_d1f70ac4`；回放目录：`cross_campaigns/m2_chain_3b2/diffs/r0000_b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.014 | 369 | - |
| firefly-9078 | ok | 0.017 | 300 | - |
| cortex-a720-9247 | ok | 0.026 | 194 | - |
| cortex-a520-9247 | ok | 0.039 | 127 | - |
| qemu-aarch64 | ok | 0.060 | 83 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 3155：`fjcvtzs w2, d4 ; csel w23, w2, w20, gt ; ccmp x23, #12, #15, ne ; cmle d6, d2, #0 ; adc w2, w23, w20 ; fccmpe s6, s27, #1, hs ; sbc w24, w23, w2 ; sbcs w4, w29, w2 ; fmov h4, w15 ; csinv x15, x4, x24, hi`

编码 `0x1E7E0082`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSEL_32_condsel ; A64/dpreg/condcmp_imm/CCMP_64_condcmp_imm ; A64/simd_dp/asisdmisc/CMLE_asisdmisc_Z ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/simd_dp/floatccmp/FCCMPE_S_floatccmp ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/addsub_carry/SBCS_32_addsub_carry ; A64/simd_dp/float2int/FMOV_H32_float2int ; A64/dpreg/condsel/CSINV_64_condsel`，所需特性：无。风险标签：无。
环境：batch_id = r0000_b_d1f70ac4；bucket_id = b_d1f70ac4；seed = 11889911013198815927；env_profile = fpcr_fz；env_idx = 3；fpcr = 0x03080000；seq_id = 394；mode = flag_chain；insn_count = 10；anchor_indices = [0]；contains_kp920_watch = True。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 841991b5 | 841991b5 841991b5 841991b5 841991b5 841991b5 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 841991b5 | 841991b5 841991b5 841991b5 841991b5 841991b5 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 9d683b2d | 9d683b2d 9d683b2d 9d683b2d 9d683b2d 9d683b2d | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | 9d683b2d | 9d683b2d 9d683b2d 9d683b2d 9d683b2d 9d683b2d | 是 | 是 | 2 | 正常结束 |
| qemu-aarch64 | 9d683b2d | 9d683b2d 9d683b2d 9d683b2d 9d683b2d 9d683b2d | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| out_fpsr | 129 | 128 |
| out_nzcv | 536870912 | 2415919104 |
| x2（执行前 0xC95CFCA31D2C4923） | 0x000000002F2C6F8D | 0x00000000979637C6 |
| x4（执行前 0xE888CA60D0B0D473） | 0x000000000FAC6E2D | 0x00000000A742A5F3 |
| x15（执行前 0x18E83F284207B706） | 0x000000000FAC6E2D | 0xFFFFFFFF979637C6 |
| x23（执行前 0x728CD576F8D8F61F） | 0x00000000979637C6 | 0x0000000000000000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w2, d4 ; csel w23, w2, w20, gt ; ccmp x23, #12, #15, ne ; cmle d6, d2, #0 ; adc w2, w23, w20 ; fccmpe s6, s27, #1, hs ; sbc w24, w23, w2 ; sbcs w4, w29, w2 ; fmov h4, w15 ; csinv x15, x4, x24, hi
    编码      0x1E7E0082
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 394、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSEL_32_condsel ; A64/dpreg/condcmp_imm/CCMP_64_condcmp_imm ; A64/simd_dp/asisdmisc/CMLE_asisdmisc_Z ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/simd_dp/floatccmp/FCCMPE_S_floatccmp ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/addsub_carry/SBCS_32_addsub_carry ; A64/simd_dp/float2int/FMOV_H32_float2int ; A64/dpreg/condsel/CSINV_64_condsel；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0082  fjcvtzs	w2, d4  ← 第 1 步（锚点）
        2000000C  1A94C057  csel	w23, w2, w20, gt  ← 第 2 步
        20000010  FA4C1AEF  ccmp	x23, #12, #15, ne  ← 第 3 步
        20000014  7EE09846  cmle	d6, d2, #0  ← 第 4 步
        20000018  1A1402E2  adc	w2, w23, w20  ← 第 5 步
        2000001C  1E3B24D1  fccmpe	s6, s27, #1, hs  ← 第 6 步
        20000020  5A0202F8  sbc	w24, w23, w2  ← 第 7 步
        20000024  7A0203A4  sbcs	w4, w29, w2  ← 第 8 步
        20000028  1EE701E4  fmov	h4, w15  ← 第 9 步
        2000002C  DA98808F  csinv	x15, x4, x24, hi  ← 第 10 步
        20000030  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  B8DF9719D6E72527  字面量池：init_x[16]
        20000FF8  64573B1D00ECD627  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x457FFCC4D1F09E47 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 40。测试指令执行完，PC 停在收尾的 BRK #0 上
        x2    0xC95CFCA31D2C4923 → 0x000000002F2C6F8D
        x4    0xE888CA60D0B0D473 → 0x000000000FAC6E2D
        x15   0x18E83F284207B706 → 0x000000000FAC6E2D
        x23   0x728CD576F8D8F61F → 0x00000000979637C6
        x24   0xDFC0254E4ED41AFF → 0x000000006869C839
        v4    1FC00000008000000000000100000000
            → 0000000000000000000000000000B706
        v6    AB40AF12B5C1B1D132EA55BE13532BE5
            → 0000000000000000FFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC505DEA1FD8138FE
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w2, d4 ; csel w23, w2, w20, gt ; ccmp x23, #12, #15, ne ; cmle d6, d2, #0 ; adc w2, w23, w20 ; fccmpe s6, s27, #1, hs ; sbc w24, w23, w2 ; sbcs w4, w29, w2 ; fmov h4, w15 ; csinv x15, x4, x24, hi
    编码      0x1E7E0082
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 394、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSEL_32_condsel ; A64/dpreg/condcmp_imm/CCMP_64_condcmp_imm ; A64/simd_dp/asisdmisc/CMLE_asisdmisc_Z ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/simd_dp/floatccmp/FCCMPE_S_floatccmp ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/addsub_carry/SBCS_32_addsub_carry ; A64/simd_dp/float2int/FMOV_H32_float2int ; A64/dpreg/condsel/CSINV_64_condsel；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0082  fjcvtzs	w2, d4  ← 第 1 步（锚点）
        2000000C  1A94C057  csel	w23, w2, w20, gt  ← 第 2 步
        20000010  FA4C1AEF  ccmp	x23, #12, #15, ne  ← 第 3 步
        20000014  7EE09846  cmle	d6, d2, #0  ← 第 4 步
        20000018  1A1402E2  adc	w2, w23, w20  ← 第 5 步
        2000001C  1E3B24D1  fccmpe	s6, s27, #1, hs  ← 第 6 步
        20000020  5A0202F8  sbc	w24, w23, w2  ← 第 7 步
        20000024  7A0203A4  sbcs	w4, w29, w2  ← 第 8 步
        20000028  1EE701E4  fmov	h4, w15  ← 第 9 步
        2000002C  DA98808F  csinv	x15, x4, x24, hi  ← 第 10 步
        20000030  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  B8DF9719D6E72527  字面量池：init_x[16]
        20000FF8  64573B1D00ECD627  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x457FFCC4D1F09E47 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 40。测试指令执行完，PC 停在收尾的 BRK #0 上
        x2    0xC95CFCA31D2C4923 → 0x00000000979637C6
        x4    0xE888CA60D0B0D473 → 0x00000000A742A5F3
        x15   0x18E83F284207B706 → 0xFFFFFFFF979637C6
        x23   0x728CD576F8D8F61F → 0x0000000000000000
        x24   0xDFC0254E4ED41AFF → 0x000000006869C839
        v4    1FC00000008000000000000100000000
            → 0000000000000000000000000000B706
        v6    AB40AF12B5C1B1D132EA55BE13532BE5
            → 0000000000000000FFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=1   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC505DEA1FD8138FE
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 13545859
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 16681226
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 25834718
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 39442181
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/m2_chain_3b2/diffs/r0000_b_d1f70ac4/mini_cases.bin --out cross_campaigns/m2_chain_3b2/diffs/r0000_b_d1f70ac4/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
