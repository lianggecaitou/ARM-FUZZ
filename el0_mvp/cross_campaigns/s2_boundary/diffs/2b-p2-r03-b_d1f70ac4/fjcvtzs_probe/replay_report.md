# 差异回放报告：_fjcvtzs_probe_cases

- 用例目录：`cross_campaigns/s2_boundary/diffs/_fjcvtzs_probe_cases`；回放目录：`cross_campaigns/s2_boundary/diffs/2b-p2-r03-b_d1f70ac4/fjcvtzs_probe`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.033 | 1968 | - |
| firefly-9078 | ok | 0.036 | 1783 | - |
| cortex-a720-9247 | ok | 0.049 | 1327 | - |
| cortex-a520-9247 | ok | 0.087 | 747 | - |
| qemu-aarch64 | ok | 0.097 | 670 | - |

## 结论

回放 13 条用例：DETERMINISTIC 2 条、NOT_REPRODUCED 11 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 0：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | d0e98e18 d0e98e18 d0e98e18 d0e98e18 d0e98e18 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | d0e98e18 d0e98e18 d0e98e18 d0e98e18 d0e98e18 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 16584ce9 16584ce9 16584ce9 16584ce9 16584ce9 | 是 | - | 2 | 正常结束 |
| cortex-a520-9247 | - | 16584ce9 16584ce9 16584ce9 16584ce9 16584ce9 | 是 | - | 2 | 正常结束 |
| qemu-aarch64 | - | 16584ce9 16584ce9 16584ce9 16584ce9 16584ce9 | 是 | - | 2 | 正常结束 |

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
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 1：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 15be710c 15be710c 15be710c 15be710c 15be710c | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 15be710c 15be710c 15be710c 15be710c 15be710c | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 15be710c 15be710c 15be710c 15be710c 15be710c | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 15be710c 15be710c 15be710c 15be710c 15be710c | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 15be710c 15be710c 15be710c 15be710c 15be710c | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 2：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 0f011b29 0f011b29 0f011b29 0f011b29 0f011b29 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 0f011b29 0f011b29 0f011b29 0f011b29 0f011b29 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 0f011b29 0f011b29 0f011b29 0f011b29 0f011b29 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 0f011b29 0f011b29 0f011b29 0f011b29 0f011b29 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 0f011b29 0f011b29 0f011b29 0f011b29 0f011b29 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 2
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000008000000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 3：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | dc74b1dd dc74b1dd dc74b1dd dc74b1dd dc74b1dd | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | dc74b1dd dc74b1dd dc74b1dd dc74b1dd dc74b1dd | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | dc74b1dd dc74b1dd dc74b1dd dc74b1dd dc74b1dd | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | dc74b1dd dc74b1dd dc74b1dd dc74b1dd dc74b1dd | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | dc74b1dd dc74b1dd dc74b1dd dc74b1dd dc74b1dd | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 3
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 4：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 7f5b967d 7f5b967d 7f5b967d 7f5b967d 7f5b967d | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 7f5b967d 7f5b967d 7f5b967d 7f5b967d 7f5b967d | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 7f5b967d 7f5b967d 7f5b967d 7f5b967d 7f5b967d | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 7f5b967d 7f5b967d 7f5b967d 7f5b967d 7f5b967d | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 7f5b967d 7f5b967d 7f5b967d 7f5b967d 7f5b967d | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 4
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000008000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 5：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x01000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 52f2cbf8 52f2cbf8 52f2cbf8 52f2cbf8 52f2cbf8 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 52f2cbf8 52f2cbf8 52f2cbf8 52f2cbf8 52f2cbf8 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 36d4f279 36d4f279 36d4f279 36d4f279 36d4f279 | 是 | - | 2 | 正常结束 |
| cortex-a520-9247 | - | 36d4f279 36d4f279 36d4f279 36d4f279 36d4f279 | 是 | - | 2 | 正常结束 |
| qemu-aarch64 | - | 36d4f279 36d4f279 36d4f279 36d4f279 36d4f279 | 是 | - | 2 | 正常结束 |

组 1（kunpeng920）与组 2（cortex-a720-9247）第 1 遍结果不同的字段：

| 字段 | kunpeng920 | cortex-a720-9247 |
|---|---|---|
| out_nzcv | 1073741824 | 0 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | kunpeng920 执行后 | cortex-a720-9247 执行后 |
|---|---|---|

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x01000000（置位：FZ；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000000000100000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x01000000（置位：FZ；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IDC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 6：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 712de514 712de514 712de514 712de514 712de514 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 712de514 712de514 712de514 712de514 712de514 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 712de514 712de514 712de514 712de514 712de514 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 712de514 712de514 712de514 712de514 712de514 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 712de514 712de514 712de514 712de514 712de514 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 6
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000000010000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 7：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 de5f3bc5 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 7
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000007FF8000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 8：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | b8f12fce b8f12fce b8f12fce b8f12fce b8f12fce | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | b8f12fce b8f12fce b8f12fce b8f12fce b8f12fce | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | b8f12fce b8f12fce b8f12fce b8f12fce b8f12fce | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | b8f12fce b8f12fce b8f12fce b8f12fce b8f12fce | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | b8f12fce b8f12fce b8f12fce b8f12fce b8f12fce | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 8
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC000000080000041E0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000080000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 9：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | a84d496c a84d496c a84d496c a84d496c a84d496c | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | a84d496c a84d496c a84d496c a84d496c a84d496c | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | a84d496c a84d496c a84d496c a84d496c a84d496c | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | a84d496c a84d496c a84d496c a84d496c a84d496c | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | a84d496c a84d496c a84d496c a84d496c a84d496c | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 9
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000003FE0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 10：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 102583a0 102583a0 102583a0 102583a0 102583a0 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 102583a0 102583a0 102583a0 102583a0 102583a0 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 102583a0 102583a0 102583a0 102583a0 102583a0 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 102583a0 102583a0 102583a0 102583a0 102583a0 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 102583a0 102583a0 102583a0 102583a0 102583a0 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 10
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC0000000800000BFE0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 11：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | 758645a6 758645a6 758645a6 758645a6 758645a6 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | 758645a6 758645a6 758645a6 758645a6 758645a6 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | 758645a6 758645a6 758645a6 758645a6 758645a6 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | 758645a6 758645a6 758645a6 758645a6 758645a6 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | 758645a6 758645a6 758645a6 758645a6 758645a6 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 11
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC00000008000003FF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x0000000000000001
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 12：`fjcvtzs w21, d0`

编码 `0x1E7E0015`，模板 `A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。风险标签：无。
环境：batch_id = 2b-p2-r03-b_d1f70ac4；phase = phase2；bucket_id = b_d1f70ac4；skeleton_word = 0x1E7E0000；slot_type = boundary；skeleton_cursor = 19；seed = 5226421044195893184；class = C；recipe = II；env_profile = fpcr_sweep；env_idx = 5；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x1CB3D014815760FD。

**结论：NOT_REPRODUCED（回放时各机结果一致，分歧没有再现）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | - | fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 | 是 | - | 1 | 正常结束 |
| firefly-9078 | - | fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 | 是 | - | 1 | 正常结束 |
| cortex-a720-9247 | - | fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 | 是 | - | 1 | 正常结束 |
| cortex-a520-9247 | - | fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 | 是 | - | 1 | 正常结束 |
| qemu-aarch64 | - | fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 fa4e31b4 | 是 | - | 1 | 正常结束 |

用例视图（组 1 的 kunpeng920，第 1 遍）：

    ==============================================================================
    用例 12
    ------------------------------------------------------------------------------
    指令      fjcvtzs w21, d0
    编码      0x1E7E0015
    模板      A64/simd_dp/float2int/FJCVTZS_32D_float2int（样本 0；所需特性：FEAT_JSCVT）
    位域      Rd@0=21  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  1E7E0015  fjcvtzs w21, d0  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6B1BAEC21865E6FC  字面量池：init_x[16]
        20000FF8  2CD8D0D56ADF833B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x21 = 0x38E9CF95787E8E18
        v0  = 1FC0000000800000BFF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1CB3D014815760FD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        x21   0x38E9CF95787E8E18 → 0x00000000FFFFFFFF
        NZCV      N=1 Z=1 C=1 V=1 → N=0 Z=1 C=0 V=0   变了
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC36884138921A7D7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 33028033
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 36457408
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 49000987
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 87007529
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/s2_boundary/diffs/2b-p2-r03-b_d1f70ac4/fjcvtzs_probe/mini_cases.bin --out cross_campaigns/s2_boundary/diffs/2b-p2-r03-b_d1f70ac4/fjcvtzs_probe/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 13 条用例：SIGTRAP 13；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
