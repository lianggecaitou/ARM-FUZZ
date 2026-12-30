# 差异回放报告：r0037_b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3b2/batches/r0037_b_d1f70ac4`；回放目录：`cross_campaigns/m2_chain_3b2/diffs/r0037_b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.013 | 393 | - |
| firefly-9078 | ok | 0.010 | 481 | - |
| cortex-a720-9247 | ok | 0.021 | 237 | - |
| cortex-a520-9247 | ok | 0.032 | 155 | - |
| qemu-aarch64 | ok | 0.059 | 85 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 3507：`fjcvtzs w15, d14 ; ldnp d14, d16, [x3, #-72] ; fcsel d14, d19, d16, ne ; bics x15, x4, x20, lsl #7 ; sbc w4, w15, w26 ; ccmn x4, #7, #8, pl ; abs v16.4h, v14.4h ; sbc x26, x4, x15`

编码 `0x1E7E01CF`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/ldst/ldstnapair_offs/LDNP_D_ldstnapair_offs ; A64/simd_dp/floatsel/FCSEL_D_floatsel ; A64/dpreg/log_shift/BICS_64_log_shift ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/condcmp_imm/CCMN_64_condcmp_imm ; A64/simd_dp/asimdmisc/ABS_asimdmisc_R ; A64/dpreg/addsub_carry/SBC_64_addsub_carry`，所需特性：无。风险标签：无。
环境：batch_id = r0037_b_d1f70ac4；bucket_id = b_d1f70ac4；seed = 11003005154683687347；env_profile = fpcr_fz；env_idx = 3；fpcr = 0x03080000；seq_id = 19012；mode = flag_chain；insn_count = 8；anchor_indices = [0]；contains_kp920_watch = True。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | bff63532 | bff63532 bff63532 bff63532 bff63532 bff63532 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | bff63532 | bff63532 bff63532 bff63532 bff63532 bff63532 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | d2d8fe37 | d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | d2d8fe37 | d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 | 是 | 是 | 2 | 正常结束 |
| qemu-aarch64 | d2d8fe37 | d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 d2d8fe37 | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| v14（执行前 800000007FFFFFFF0000000100000000） | 0000000000000000BE2B2EFB31B45EFA | 00000000000000007F0000003F800000 |
| v16（执行前 BC009E00840080017FFF7E017E007C00） | 000000000000000041D52EFB31B45EFA | 00000000000000007F0000003F800000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w15, d14 ; ldnp d14, d16, [x3, #-72] ; fcsel d14, d19, d16, ne ; bics x15, x4, x20, lsl #7 ; sbc w4, w15, w26 ; ccmn x4, #7, #8, pl ; abs v16.4h, v14.4h ; sbc x26, x4, x15
    编码      0x1E7E01CF
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 19012、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/ldst/ldstnapair_offs/LDNP_D_ldstnapair_offs ; A64/simd_dp/floatsel/FCSEL_D_floatsel ; A64/dpreg/log_shift/BICS_64_log_shift ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/condcmp_imm/CCMN_64_condcmp_imm ; A64/simd_dp/asimdmisc/ABS_asimdmisc_R ; A64/dpreg/addsub_carry/SBC_64_addsub_carry；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E01CF  fjcvtzs	w15, d14  ← 第 1 步（锚点）
        2000000C  6C7BC06E  ldnp	d14, d16, [x3, #-72]  ← 第 2 步
        20000010  1E701E6E  fcsel	d14, d19, d16, ne  ← 第 3 步
        20000014  EA341C8F  bics	x15, x4, x20, lsl #7  ← 第 4 步
        20000018  5A1A01E4  sbc	w4, w15, w26  ← 第 5 步
        2000001C  BA475888  ccmn	x4, #7, #8, pl  ← 第 6 步
        20000020  0E60B9D0  abs	v16.4h, v14.4h  ← 第 7 步
        20000024  DA0F009A  sbc	x26, x4, x15  ← 第 8 步
        20000028  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6AB41C829EDB613B  字面量池：init_x[16]
        20000FF8  163DD97C5A8DBDB9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0D2379063FD89F35 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 32。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x2A98FC9F941AC83B → 0x00000000C64356D0
        x15   0x7A2696F7A7C2F83D → 0x228014839402003B
        x26   0x0CE8FE4CCDBEA96A → 0xDD7FEB7D32415694
        v14   800000007FFFFFFF0000000100000000
            → 0000000000000000BE2B2EFB31B45EFA
        v16   BC009E00840080017FFF7E017E007C00
            → 000000000000000041D52EFB31B45EFA
        NZCV      N=1 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xA55BA3A62B055DB1
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w15, d14 ; ldnp d14, d16, [x3, #-72] ; fcsel d14, d19, d16, ne ; bics x15, x4, x20, lsl #7 ; sbc w4, w15, w26 ; ccmn x4, #7, #8, pl ; abs v16.4h, v14.4h ; sbc x26, x4, x15
    编码      0x1E7E01CF
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = flag_chain、seq_id = 19012、env_profile = fpcr_fz、env_idx = 3；模板 A64/simd_dp/float2int/FJCVTZS_32D_float2int ; A64/ldst/ldstnapair_offs/LDNP_D_ldstnapair_offs ; A64/simd_dp/floatsel/FCSEL_D_floatsel ; A64/dpreg/log_shift/BICS_64_log_shift ; A64/dpreg/addsub_carry/SBC_32_addsub_carry ; A64/dpreg/condcmp_imm/CCMN_64_condcmp_imm ; A64/simd_dp/asimdmisc/ABS_asimdmisc_R ; A64/dpreg/addsub_carry/SBC_64_addsub_carry；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E01CF  fjcvtzs	w15, d14  ← 第 1 步（锚点）
        2000000C  6C7BC06E  ldnp	d14, d16, [x3, #-72]  ← 第 2 步
        20000010  1E701E6E  fcsel	d14, d19, d16, ne  ← 第 3 步
        20000014  EA341C8F  bics	x15, x4, x20, lsl #7  ← 第 4 步
        20000018  5A1A01E4  sbc	w4, w15, w26  ← 第 5 步
        2000001C  BA475888  ccmn	x4, #7, #8, pl  ← 第 6 步
        20000020  0E60B9D0  abs	v16.4h, v14.4h  ← 第 7 步
        20000024  DA0F009A  sbc	x26, x4, x15  ← 第 8 步
        20000028  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6AB41C829EDB613B  字面量池：init_x[16]
        20000FF8  163DD97C5A8DBDB9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0D2379063FD89F35 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 32。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x2A98FC9F941AC83B → 0x00000000C64356D0
        x15   0x7A2696F7A7C2F83D → 0x228014839402003B
        x26   0x0CE8FE4CCDBEA96A → 0xDD7FEB7D32415694
        v14   800000007FFFFFFF0000000100000000
            → 00000000000000007F0000003F800000
        v16   BC009E00840080017FFF7E017E007C00
            → 00000000000000007F0000003F800000
        NZCV      N=1 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xA55BA3A62B055DB1
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 12724898
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 10404045
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 21085320
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 32246292
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/m2_chain_3b2/diffs/r0037_b_d1f70ac4/mini_cases.bin --out cross_campaigns/m2_chain_3b2/diffs/r0037_b_d1f70ac4/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
