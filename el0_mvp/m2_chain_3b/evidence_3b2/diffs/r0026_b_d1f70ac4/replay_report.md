# 差异回放报告：r0026_b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3b2/batches/r0026_b_d1f70ac4`；回放目录：`cross_campaigns/m2_chain_3b2/diffs/r0026_b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.012 | 428 | - |
| firefly-9078 | ok | 0.015 | 343 | - |
| cortex-a720-9247 | ok | 0.021 | 237 | - |
| cortex-a520-9247 | ok | 0.035 | 142 | - |
| qemu-aarch64 | ok | 0.058 | 86 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 3283：`fjcvtzs w5, d1 ; csinc w20, w5, w4, le ; fcmpe h25, h16 ; ld2r { v0.4h, v1.4h }, [x24] ; csinc x4, x20, x5, ge`

编码 `0x1E7E0025`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSINC_32_condsel ; A64/simd_dp/floatcmp/FCMPE_H_floatcmp ; A64/ldst/asisdlso/LD2R_asisdlso_R2 ; A64/dpreg/condsel/CSINC_64_condsel`，所需特性：无。风险标签：无。
环境：batch_id = r0026_b_d1f70ac4；bucket_id = b_d1f70ac4；seed = 6641653688430040673；env_profile = fpcr_fz；env_idx = 3；fpcr = 0x03080000；seq_id = 13462；mode = flag_chain；insn_count = 5；anchor_indices = [0]；contains_kp920_watch = True。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 28590514 | 28590514 28590514 28590514 28590514 28590514 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 28590514 | 28590514 28590514 28590514 28590514 28590514 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 14edf4bd | 14edf4bd 14edf4bd 14edf4bd 14edf4bd 14edf4bd | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | 14edf4bd | 14edf4bd 14edf4bd 14edf4bd 14edf4bd 14edf4bd | 是 | 是 | 2 | 正常结束 |
| qemu-aarch64 | 14edf4bd | 14edf4bd 14edf4bd 14edf4bd 14edf4bd 14edf4bd | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| x4（执行前 0x713247745ED93A48） | 0x0000000000000000 | 0x000000005ED93A49 |
| x20（执行前 0xA946CCFF2951B056） | 0x0000000000000000 | 0x000000005ED93A49 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w5, d1 ; csinc w20, w5, w4, le ; fcmpe h25, h16 ; ld2r { v0.4h, v1.4h }, [x24] ; csinc x4, x20, x5, ge
    编码      0x1E7E0025
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 13462、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSINC_32_condsel ; A64/simd_dp/floatcmp/FCMPE_H_floatcmp ; A64/ldst/asisdlso/LD2R_asisdlso_R2 ; A64/dpreg/condsel/CSINC_64_condsel；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0025  fjcvtzs	w5, d1  ← 第 1 步（锚点）
        2000000C  1A84D4B4  csinc	w20, w5, w4, le  ← 第 2 步
        20000010  1EF02330  fcmpe	h25, h16  ← 第 3 步
        20000014  0D60C700  ld2r	{ v0.4h, v1.4h }, [x24]  ← 第 4 步
        20000018  9A85A684  csinc	x4, x20, x5, ge  ← 第 5 步
        2000001C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  17848D966884463F  字面量池：init_x[16]
        20000FF8  5CCEB1772AC806B0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x2222C25FB699D7FF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 20。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x713247745ED93A48 → 0x0000000000000000
        x5    0x7636A324E9802E17 → 0x0000000000000000
        x20   0xA946CCFF2951B056 → 0x0000000000000000
        v0    FF807F010081AA55FF807F010081AA55
            → 00000000000000004BB44BB44BB44BB4
        v1    1FC00000008000000000000100000000
            → 0000000000000000C6AFC6AFC6AFC6AF
        NZCV      N=1 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x35C4EBA8B1FBF038
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w5, d1 ; csinc w20, w5, w4, le ; fcmpe h25, h16 ; ld2r { v0.4h, v1.4h }, [x24] ; csinc x4, x20, x5, ge
    编码      0x1E7E0025
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 13462、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/dpreg/condsel/CSINC_32_condsel ; A64/simd_dp/floatcmp/FCMPE_H_floatcmp ; A64/ldst/asisdlso/LD2R_asisdlso_R2 ; A64/dpreg/condsel/CSINC_64_condsel；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0025  fjcvtzs	w5, d1  ← 第 1 步（锚点）
        2000000C  1A84D4B4  csinc	w20, w5, w4, le  ← 第 2 步
        20000010  1EF02330  fcmpe	h25, h16  ← 第 3 步
        20000014  0D60C700  ld2r	{ v0.4h, v1.4h }, [x24]  ← 第 4 步
        20000018  9A85A684  csinc	x4, x20, x5, ge  ← 第 5 步
        2000001C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  17848D966884463F  字面量池：init_x[16]
        20000FF8  5CCEB1772AC806B0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x2222C25FB699D7FF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 20。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x713247745ED93A48 → 0x000000005ED93A49
        x5    0x7636A324E9802E17 → 0x0000000000000000
        x20   0xA946CCFF2951B056 → 0x000000005ED93A49
        v0    FF807F010081AA55FF807F010081AA55
            → 00000000000000004BB44BB44BB44BB4
        v1    1FC00000008000000000000100000000
            → 0000000000000000C6AFC6AFC6AFC6AF
        NZCV      N=1 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x35C4EBA8B1FBF038
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 11675497
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 14560161
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 21066610
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 35321274
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/m2_chain_3b2/diffs/r0026_b_d1f70ac4/mini_cases.bin --out cross_campaigns/m2_chain_3b2/diffs/r0026_b_d1f70ac4/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
