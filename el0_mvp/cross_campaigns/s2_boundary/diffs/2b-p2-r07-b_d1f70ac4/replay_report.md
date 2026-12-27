# 差异回放报告：b_d1f70ac4

- 用例目录：`cross_campaigns/s2_boundary/b_d1f70ac4`；回放目录：`cross_campaigns/s2_boundary/diffs/2b-p2-r07-b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 4 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.015 | 668 | - |
| firefly-9078 | ok | 0.017 | 587 | - |
| cortex-a720-9247 | ok | 0.029 | 345 | - |
| cortex-a520-9247 | ok | 0.040 | 253 | - |

## 结论

回放 2 条用例：DETERMINISTIC 2 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 434：`fjcvtzs w25, d22`

编码 `0x1E7E02D9`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r07-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 38；seed = 15212966876847064433；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 4；env_g = 1；data_kind = fp_edge；subtype = f16；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xE0000000；mem_seed = 0x7C2CB9051AFF4768。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 03918248 | 03918248 03918248 03918248 03918248 03918248 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 03918248 | 03918248 03918248 03918248 03918248 03918248 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | e3531aa2 | e3531aa2 e3531aa2 e3531aa2 e3531aa2 e3531aa2 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | e3531aa2 | e3531aa2 e3531aa2 e3531aa2 e3531aa2 e3531aa2 | 是 | 是 | 2 | 正常结束 |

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
    指令      fjcvtzs w25, d22
    编码      0x1E7E02D9
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=25  Rn@5=22
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E02D9  fjcvtzs w25, d22  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  E1FEAB2FEF6FFD9B  字面量池：init_x[16]
        20000FF8  FE98A17207CA4DF9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x25 = 0x1D4549AB8EE59FEF
        v22 = 3C001E00040000010000FFFFFE01FE00
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000E  N=1 Z=1 C=1 V=0
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x7C2CB9051AFF4768 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x25   0x1D4549AB8EE59FEF → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=0 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x32825A35B97FBD8F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w25, d22
    编码      0x1E7E02D9
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=25  Rn@5=22
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E02D9  fjcvtzs w25, d22  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  E1FEAB2FEF6FFD9B  字面量池：init_x[16]
        20000FF8  FE98A17207CA4DF9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x25 = 0x1D4549AB8EE59FEF
        v22 = 3C001E00040000010000FFFFFE01FE00
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000E  N=1 Z=1 C=1 V=0
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x7C2CB9051AFF4768 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x25   0x1D4549AB8EE59FEF → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=0 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x32825A35B97FBD8F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 435：`fjcvtzs w9, d19`

编码 `0x1E7E0269`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r07-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 38；seed = 15910516969230579601；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f16；fpcr = 0x03400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x50000000；mem_seed = 0x0843E246358D3D69。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 17430649 | 17430649 17430649 17430649 17430649 17430649 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 17430649 | 17430649 17430649 17430649 17430649 17430649 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | f25e9b99 | f25e9b99 f25e9b99 f25e9b99 f25e9b99 f25e9b99 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | f25e9b99 | f25e9b99 f25e9b99 f25e9b99 f25e9b99 f25e9b99 | 是 | 是 | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| out_nzcv | 1073741824 | 0 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      fjcvtzs w9, d19
    编码      0x1E7E0269
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=9  Rn@5=19
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0269  fjcvtzs w9, d19  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  2EFC3B694AA7FEB4  字面量池：init_x[16]
        20000FF8  F35DA6ABDC41A1A9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x9  = 0x366DFE6285271BF6
        v19 = 78003C001E00040000010000FFFFFE01
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000005  N=0 Z=1 C=0 V=1
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0843E246358D3D69 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x9    0x366DFE6285271BF6 → 0x0000000000000000
        NZCV      N=0 Z=1 C=0 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xDC58FC1A878B158C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      fjcvtzs w9, d19
    编码      0x1E7E0269
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=9  Rn@5=19
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0269  fjcvtzs w9, d19  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  2EFC3B694AA7FEB4  字面量池：init_x[16]
        20000FF8  F35DA6ABDC41A1A9  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x9  = 0x366DFE6285271BF6
        v19 = 78003C001E00040000010000FFFFFE01
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000005  N=0 Z=1 C=0 V=1
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0843E246358D3D69 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x9    0x366DFE6285271BF6 → 0x0000000000000000
        NZCV      N=0 Z=1 C=0 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xDC58FC1A878B158C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 14975065
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 17043613
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 28992161
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 2 条用例：SIGTRAP 2；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 39514764
