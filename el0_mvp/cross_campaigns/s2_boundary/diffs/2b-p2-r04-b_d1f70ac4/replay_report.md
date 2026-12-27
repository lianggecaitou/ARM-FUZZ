# 差异回放报告：b_d1f70ac4

- 用例目录：`cross_campaigns/s2_boundary/b_d1f70ac4`；回放目录：`cross_campaigns/s2_boundary/diffs/2b-p2-r04-b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 4 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.014 | 361 | - |
| firefly-9078 | ok | 0.012 | 431 | - |
| cortex-a720-9247 | ok | 0.020 | 256 | - |
| cortex-a520-9247 | ok | 0.030 | 168 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 414：`fjcvtzs w29, d20`

编码 `0x1E7E029D`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r04-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 21；seed = 1918645076972490266；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 4；env_g = 1；data_kind = fp_edge；subtype = f64；fpcr = 0x03400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x00000000；mem_seed = 0x1D730FF6DB9AE20A。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 61a8de0d | 61a8de0d 61a8de0d 61a8de0d 61a8de0d 61a8de0d | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 61a8de0d | 61a8de0d 61a8de0d 61a8de0d 61a8de0d 61a8de0d | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | a1318a03 | a1318a03 a1318a03 a1318a03 a1318a03 a1318a03 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | a1318a03 | a1318a03 a1318a03 a1318a03 a1318a03 a1318a03 | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| out_nzcv | 1073741824 | 0 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w29, d20
    编码      0x1E7E029D
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=29  Rn@5=20
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E029D  fjcvtzs w29, d20  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  0D67BD86F941D949  字面量池：init_x[16]
        20000FF8  0F6C3B9546228BC7  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x29 = 0xAB27EF3A4BAAB2EB
        v20 = 00100000000000000000000000000001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1D730FF6DB9AE20A 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x29   0xAB27EF3A4BAAB2EB → 0x0000000000000000
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xB488F758F1E54113
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w29, d20
    编码      0x1E7E029D
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=29  Rn@5=20
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E029D  fjcvtzs w29, d20  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  0D67BD86F941D949  字面量池：init_x[16]
        20000FF8  0F6C3B9546228BC7  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x29 = 0xAB27EF3A4BAAB2EB
        v20 = 00100000000000000000000000000001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1D730FF6DB9AE20A 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x29   0xAB27EF3A4BAAB2EB → 0x0000000000000000
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xB488F758F1E54113
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 13849581
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 11602156
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 19555050
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 29754057
