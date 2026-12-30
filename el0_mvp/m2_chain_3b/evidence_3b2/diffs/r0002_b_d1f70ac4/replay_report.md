# 差异回放报告：r0002_b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3b2/batches/r0002_b_d1f70ac4`；回放目录：`cross_campaigns/m2_chain_3b2/diffs/r0002_b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.012 | 409 | - |
| firefly-9078 | ok | 0.013 | 398 | - |
| cortex-a720-9247 | ok | 0.024 | 209 | - |
| cortex-a520-9247 | ok | 0.033 | 152 | - |
| qemu-aarch64 | ok | 0.063 | 79 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 3347：`fjcvtzs w0, d30 ; fminnm v30.8h, v28.8h, v1.8h ; movi v30.2d, #0xff00000000ff0000 ; adc w2, w0, w26 ; ccmp w0, w2, #14, ne ; fneg v30.4h, v1.4h ; adc x26, x2, x0`

编码 `0x1E7E03C0`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/simd_dp/asimdsamefp16/FMINNM_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_D2_d ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/dpreg/condcmp_reg/CCMP_32_condcmp_reg ; A64/simd_dp/asimdmiscfp16/FNEG_asimdmiscfp16_R ; A64/dpreg/addsub_carry/ADC_64_addsub_carry`，所需特性：无。风险标签：无。
环境：batch_id = r0002_b_d1f70ac4；bucket_id = b_d1f70ac4；seed = 16416943986974118676；env_profile = fpcr_fz；env_idx = 3；fpcr = 0x03080000；seq_id = 1422；mode = flag_chain；insn_count = 7；anchor_indices = [0]；contains_kp920_watch = True。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | e074eac9 | e074eac9 e074eac9 e074eac9 e074eac9 e074eac9 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | e074eac9 | e074eac9 e074eac9 e074eac9 e074eac9 e074eac9 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 811693f8 | 811693f8 811693f8 811693f8 811693f8 811693f8 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | 811693f8 | 811693f8 811693f8 811693f8 811693f8 811693f8 | 是 | 是 | 2 | 正常结束 |
| qemu-aarch64 | 811693f8 | 811693f8 811693f8 811693f8 811693f8 811693f8 | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| out_nzcv | 3758096384 | 0 |
| x26（执行前 0x51583B9D869A68CB） | 0x00000000869A68CC | 0x00000000869A68CB |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w0, d30 ; fminnm v30.8h, v28.8h, v1.8h ; movi v30.2d, #0xff00000000ff0000 ; adc w2, w0, w26 ; ccmp w0, w2, #14, ne ; fneg v30.4h, v1.4h ; adc x26, x2, x0
    编码      0x1E7E03C0
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 1422、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/simd_dp/asimdsamefp16/FMINNM_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_D2_d ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/dpreg/condcmp_reg/CCMP_32_condcmp_reg ; A64/simd_dp/asimdmiscfp16/FNEG_asimdmiscfp16_R ; A64/dpreg/addsub_carry/ADC_64_addsub_carry；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E03C0  fjcvtzs	w0, d30  ← 第 1 步（锚点）
        2000000C  4EC1079E  fminnm	v30.8h, v28.8h, v1.8h  ← 第 2 步
        20000010  6F04E49E  movi	v30.2d, #0xff00000000ff0000  ← 第 3 步
        20000014  1A1A0002  adc	w2, w0, w26  ← 第 4 步
        20000018  7A42100E  ccmp	w0, w2, #14, ne  ← 第 5 步
        2000001C  2EF8F83E  fneg	v30.4h, v1.4h  ← 第 6 步
        20000020  9A00005A  adc	x26, x2, x0  ← 第 7 步
        20000024  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8EE9A01F683D3ABF  字面量池：init_x[16]
        20000FF8  13C33506A022269B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1D43DAD29597D09B 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 28。测试指令执行完，PC 停在收尾的 BRK #0 上
        x0    0x667FCDB7B1709737 → 0x0000000000000000
        x2    0x885595308F5740B4 → 0x00000000869A68CB
        x26   0x51583B9D869A68CB → 0x00000000869A68CC
        v30   00100000000000000000000000000001
            → 000000000000000080002AAAD5557FFF
        NZCV      N=1 Z=0 C=1 V=1 → N=1 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xF771626DD1FA83A5
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w0, d30 ; fminnm v30.8h, v28.8h, v1.8h ; movi v30.2d, #0xff00000000ff0000 ; adc w2, w0, w26 ; ccmp w0, w2, #14, ne ; fneg v30.4h, v1.4h ; adc x26, x2, x0
    编码      0x1E7E03C0
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 1422、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/simd_dp/asimdsamefp16/FMINNM_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_D2_d ; A64/dpreg/addsub_carry/ADC_32_addsub_carry ; A64/dpreg/condcmp_reg/CCMP_32_condcmp_reg ; A64/simd_dp/asimdmiscfp16/FNEG_asimdmiscfp16_R ; A64/dpreg/addsub_carry/ADC_64_addsub_carry；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E03C0  fjcvtzs	w0, d30  ← 第 1 步（锚点）
        2000000C  4EC1079E  fminnm	v30.8h, v28.8h, v1.8h  ← 第 2 步
        20000010  6F04E49E  movi	v30.2d, #0xff00000000ff0000  ← 第 3 步
        20000014  1A1A0002  adc	w2, w0, w26  ← 第 4 步
        20000018  7A42100E  ccmp	w0, w2, #14, ne  ← 第 5 步
        2000001C  2EF8F83E  fneg	v30.4h, v1.4h  ← 第 6 步
        20000020  9A00005A  adc	x26, x2, x0  ← 第 7 步
        20000024  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8EE9A01F683D3ABF  字面量池：init_x[16]
        20000FF8  13C33506A022269B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1D43DAD29597D09B 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 28。测试指令执行完，PC 停在收尾的 BRK #0 上
        x0    0x667FCDB7B1709737 → 0x0000000000000000
        x2    0x885595308F5740B4 → 0x00000000869A68CB
        x26   0x51583B9D869A68CB → 0x00000000869A68CB
        v30   00100000000000000000000000000001
            → 000000000000000080002AAAD5557FFF
        NZCV      N=1 Z=0 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xF771626DD1FA83A5
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 12222277
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 12563597
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 23891104
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 32993063
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/m2_chain_3b2/diffs/r0002_b_d1f70ac4/mini_cases.bin --out cross_campaigns/m2_chain_3b2/diffs/r0002_b_d1f70ac4/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
