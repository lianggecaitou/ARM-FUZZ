# 差异回放报告：b_c3deb2a3

- 用例目录：`cross_campaigns/s2_boundary/b_c3deb2a3`；回放目录：`cross_campaigns/s2_boundary/diffs/2b-p1-b_c3deb2a3-01`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 8 台：zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| zgc-9079 | ok | 0.045 | 2684 | - |
| kunpeng920 | ok | 0.048 | 2485 | - |
| pi-4b-4 | ok | 0.073 | 1644 | - |
| firefly-9057 | ok | 0.075 | 1594 | - |
| firefly-9067 | ok | 0.119 | 1005 | - |
| firefly-9078 | ok | 0.060 | 2009 | - |
| cortex-a720-9247 | ok | 0.063 | 1892 | - |
| cortex-a520-9247 | ok | 0.113 | 1060 | - |

## 结论

回放 24 条用例：DETERMINISTIC 24 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 30340：`fcvtzs h24, h6, #16`

编码 `0x5F10FCD8`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 0；env_g = 0；data_kind = fp_edge；subtype = f64；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x80000000；mem_seed = 0x064E78EB0F0EC8C0。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | ffe9584d | ffe9584d ffe9584d ffe9584d ffe9584d ffe9584d | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 39d21d3f | 39d21d3f 39d21d3f 39d21d3f 39d21d3f 39d21d3f | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v24（执行前 00100000000000000000000000000001） | 00000000000000000000000000000000 | 00100000000000000000000000000001 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fcvtzs h24, h6, #16
    编码      0x5F10FCD8
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=24  Rn@5=6  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FCD8  fcvtzs h24, h6, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  909C9A52A2A708D5  字面量池：init_x[16]
        20000FF8  786988DE10DDA5A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v24 = 00100000000000000000000000000001
        v6  = 1FF80000000000000010000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x064E78EB0F0EC8C0 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v24   00100000000000000000000000000001
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x51FF3DE2989249C0
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      fcvtzs h24, h6, #16
    编码      0x5F10FCD8
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=24  Rn@5=6  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FCD8  fcvtzs h24, h6, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  909C9A52A2A708D5  字面量池：init_x[16]
        20000FF8  786988DE10DDA5A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v24 = 00100000000000000000000000000001
        v6  = 1FF80000000000000010000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x064E78EB0F0EC8C0 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x51FF3DE2989249C0
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30341：`fcvtzs h4, h19, #16`

编码 `0x5F10FE64`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 1；env_g = 1；data_kind = fp_edge；subtype = f32；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x10000000；mem_seed = 0x1A331C7DDE154E58。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | e1019890 | e1019890 e1019890 e1019890 e1019890 e1019890 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | e2b70948 | e2b70948 e2b70948 e2b70948 e2b70948 e2b70948 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v4（执行前 7F0000003F8000001FC0000000800000） | 00000000000000000000000000000000 | 7F0000003F8000001FC0000000800000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      fcvtzs h4, h19, #16
    编码      0x5F10FE64
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=4  Rn@5=19  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE64  fcvtzs h4, h19, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  F3ADABA74EED36BA  字面量池：init_x[16]
        20000FF8  D899BFC3B4E8CEDB  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v4  = 7F0000003F8000001FC0000000800000
        v19 = 7F7FFFFF7F0000003F8000001FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000001  N=0 Z=0 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1A331C7DDE154E58 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v4    7F0000003F8000001FC0000000800000
            → 00000000000000000000000000000000
        NZCV      N=0 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x7522A404D6BD468A
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      fcvtzs h4, h19, #16
    编码      0x5F10FE64
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=4  Rn@5=19  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE64  fcvtzs h4, h19, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  F3ADABA74EED36BA  字面量池：init_x[16]
        20000FF8  D899BFC3B4E8CEDB  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v4  = 7F0000003F8000001FC0000000800000
        v19 = 7F7FFFFF7F0000003F8000001FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000001  N=0 Z=0 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1A331C7DDE154E58 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x7522A404D6BD468A
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30342：`fcvtzs h17, h4, #16`

编码 `0x5F10FC91`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 2；env_g = 2；data_kind = fp_edge；subtype = f16；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x60000000；mem_seed = 0x940E3F53841DC9AB。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | bc96a732 | bc96a732 bc96a732 bc96a732 bc96a732 bc96a732 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 3c269dac | 3c269dac 3c269dac 3c269dac 3c269dac 3c269dac | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v17（执行前 7FFF7E017E007C007BFF78003C001E00） | 00000000000000000000000000007FFF | 7FFF7E017E007C007BFF78003C001E00 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 2
    ------------------------------------------------------------------------------
    指令      fcvtzs h17, h4, #16
    编码      0x5F10FC91
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=17  Rn@5=4  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FC91  fcvtzs h17, h4, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  451036FC55735B1B  字面量池：init_x[16]
        20000FF8  5B4F39FDE14B33BA  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v17 = 7FFF7E017E007C007BFF78003C001E00
        v4  = 80017FFF7E017E007C007BFF78003C00
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x940E3F53841DC9AB 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v17   7FFF7E017E007C007BFF78003C001E00
            → 00000000000000000000000000007FFF
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x1F633B3DBB534AEB
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 2
    ------------------------------------------------------------------------------
    指令      fcvtzs h17, h4, #16
    编码      0x5F10FC91
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=17  Rn@5=4  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FC91  fcvtzs h17, h4, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  451036FC55735B1B  字面量池：init_x[16]
        20000FF8  5B4F39FDE14B33BA  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v17 = 7FFF7E017E007C007BFF78003C001E00
        v4  = 80017FFF7E017E007C007BFF78003C00
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x940E3F53841DC9AB 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x1F633B3DBB534AEB
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30343：`fcvtzs h30, h9, #16`

编码 `0x5F10FD3E`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 3；env_g = 3；data_kind = fp_edge；subtype = simd_int；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x60000000；mem_seed = 0x3A2B84487A5D1862。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | c3f5ad62 | c3f5ad62 c3f5ad62 c3f5ad62 c3f5ad62 c3f5ad62 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 211b5210 | 211b5210 211b5210 211b5210 211b5210 211b5210 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 16 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v30（执行前 0081AA55FF807F010081AA55FF807F01） | 00000000000000000000000000000000 | 0081AA55FF807F010081AA55FF807F01 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 3
    ------------------------------------------------------------------------------
    指令      fcvtzs h30, h9, #16
    编码      0x5F10FD3E
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=30  Rn@5=9  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FD3E  fcvtzs h30, h9, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  02E7339BD3271906  字面量池：init_x[16]
        20000FF8  163386F38AF3A1F0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v30 = 0081AA55FF807F010081AA55FF807F01
        v9  = 00010000AAAA5555FFFF80007FFF0001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x3A2B84487A5D1862 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v30   0081AA55FF807F010081AA55FF807F01
            → 00000000000000000000000000000000
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x5EAD746C8C6AAD91
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 3
    ------------------------------------------------------------------------------
    指令      fcvtzs h30, h9, #16
    编码      0x5F10FD3E
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=30  Rn@5=9  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FD3E  fcvtzs h30, h9, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  02E7339BD3271906  字面量池：init_x[16]
        20000FF8  163386F38AF3A1F0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v30 = 0081AA55FF807F010081AA55FF807F01
        v9  = 00010000AAAA5555FFFF80007FFF0001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x3A2B84487A5D1862 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x5EAD746C8C6AAD91
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30344：`fcvtzs h26, h28, #16`

编码 `0x5F10FF9A`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 4；env_g = 0；data_kind = fp_edge；subtype = f32；fpcr = 0x02400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x00000000；mem_seed = 0x3FC34EA3972CE391。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 17551fac | 17551fac 17551fac 17551fac 17551fac 17551fac | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 53157a22 | 53157a22 53157a22 53157a22 53157a22 53157a22 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v26（执行前 3F8000001FC000000080000000000001） | 00000000000000000000000000000000 | 3F8000001FC000000080000000000001 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 4
    ------------------------------------------------------------------------------
    指令      fcvtzs h26, h28, #16
    编码      0x5F10FF9A
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=26  Rn@5=28  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FF9A  fcvtzs h26, h28, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  09B0EA2840E18204  字面量池：init_x[16]
        20000FF8  D91AFBAD814CC7A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v26 = 3F8000001FC000000080000000000001
        v28 = 7F0000003F8000001FC0000000800000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x3FC34EA3972CE391 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v26   3F8000001FC000000080000000000001
            → 00000000000000000000000000000000
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8823E976C6297BD4
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 4
    ------------------------------------------------------------------------------
    指令      fcvtzs h26, h28, #16
    编码      0x5F10FF9A
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=26  Rn@5=28  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FF9A  fcvtzs h26, h28, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  09B0EA2840E18204  字面量池：init_x[16]
        20000FF8  D91AFBAD814CC7A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v26 = 3F8000001FC000000080000000000001
        v28 = 7F0000003F8000001FC0000000800000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x3FC34EA3972CE391 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8823E976C6297BD4
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30345：`fcvtzs h28, h20, #16`

编码 `0x5F10FE9C`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 5；env_g = 1；data_kind = fp_edge；subtype = f32；fpcr = 0x02800000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xB0000000；mem_seed = 0x41BFBD7EEA73E9AB。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | ec588051 | ec588051 ec588051 ec588051 ec588051 ec588051 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 3fe07ad9 | 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 3fe07ad9 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v28（执行前 7F0000003F8000001FC0000000800000） | 00000000000000000000000000000000 | 7F0000003F8000001FC0000000800000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h20, #16
    编码      0x5F10FE9C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=20  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE9C  fcvtzs h28, h20, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  4828AB73B05D6097  字面量池：init_x[16]
        20000FF8  284830B416E62FF6  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7F0000003F8000001FC0000000800000
        v20 = 7F7FFFFF7F0000003F8000001FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x41BFBD7EEA73E9AB 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v28   7F0000003F8000001FC0000000800000
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=1 V=1 → N=1 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x0D9BFEBB468A99BA
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h20, #16
    编码      0x5F10FE9C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=20  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE9C  fcvtzs h28, h20, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  4828AB73B05D6097  字面量池：init_x[16]
        20000FF8  284830B416E62FF6  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7F0000003F8000001FC0000000800000
        v20 = 7F7FFFFF7F0000003F8000001FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x41BFBD7EEA73E9AB 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=1 V=1 → N=1 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x0D9BFEBB468A99BA
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30346：`fcvtzs h28, h23, #16`

编码 `0x5F10FEFC`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 6；env_g = 2；data_kind = fp_edge；subtype = f32；fpcr = 0x02C00000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x80000000；mem_seed = 0x8A76781986E9A406。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | a72de842 | a72de842 a72de842 a72de842 a72de842 a72de842 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | c144552f | c144552f c144552f c144552f c144552f c144552f | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v28（执行前 7F7FFFFF7F0000003F8000001FC00000） | 00000000000000000000000000000000 | 7F7FFFFF7F0000003F8000001FC00000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 6
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h23, #16
    编码      0x5F10FEFC
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=23  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FEFC  fcvtzs h28, h23, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  72898DC0C2854D3C  字面量池：init_x[16]
        20000FF8  E811CD13F833C178  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7F7FFFFF7F0000003F8000001FC00000
        v23 = 7F8000007F7FFFFF7F0000003F800000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x8A76781986E9A406 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v28   7F7FFFFF7F0000003F8000001FC00000
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xB0D516FC5C16BD6F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 6
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h23, #16
    编码      0x5F10FEFC
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=23  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FEFC  fcvtzs h28, h23, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  72898DC0C2854D3C  字面量池：init_x[16]
        20000FF8  E811CD13F833C178  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7F7FFFFF7F0000003F8000001FC00000
        v23 = 7F8000007F7FFFFF7F0000003F800000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x8A76781986E9A406 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xB0D516FC5C16BD6F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30347：`fcvtzs h23, h20, #16`

编码 `0x5F10FE97`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 7；env_g = 3；data_kind = fp_edge；subtype = f32；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x30000000；mem_seed = 0xF531C692660EBECE。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 7ee34d13 | 7ee34d13 7ee34d13 7ee34d13 7ee34d13 7ee34d13 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 81cf5eb6 | 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 81cf5eb6 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v23（执行前 7F8000007F7FFFFF7F0000003F800000） | 00000000000000000000000000000000 | 7F8000007F7FFFFF7F0000003F800000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 7
    ------------------------------------------------------------------------------
    指令      fcvtzs h23, h20, #16
    编码      0x5F10FE97
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=23  Rn@5=20  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE97  fcvtzs h23, h20, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  24E64C8A05A97785  字面量池：init_x[16]
        20000FF8  17ED1FB7140E55FF  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v23 = 7F8000007F7FFFFF7F0000003F800000
        v20 = 7FC000007F8000007F7FFFFF7F000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xF531C692660EBECE 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v23   7F8000007F7FFFFF7F0000003F800000
            → 00000000000000000000000000000000
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xABA27A9139DEB78B
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 7
    ------------------------------------------------------------------------------
    指令      fcvtzs h23, h20, #16
    编码      0x5F10FE97
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=23  Rn@5=20  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE97  fcvtzs h23, h20, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  24E64C8A05A97785  字面量池：init_x[16]
        20000FF8  17ED1FB7140E55FF  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v23 = 7F8000007F7FFFFF7F0000003F800000
        v20 = 7FC000007F8000007F7FFFFF7F000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xF531C692660EBECE 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xABA27A9139DEB78B
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30348：`fcvtzs h10, h18, #16`

编码 `0x5F10FE4A`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 8；env_g = 0；data_kind = fp_edge；subtype = None；fpcr = 0x02C00000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x90000000；mem_seed = 0xBBBDFE54B424F6FA。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | d96cb026 | d96cb026 d96cb026 d96cb026 d96cb026 d96cb026 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 2a18be64 | 2a18be64 2a18be64 2a18be64 2a18be64 2a18be64 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v10（执行前 C2146CD9D7D8595DCF21F7136BBD858C） | 00000000000000000000000000007FFF | C2146CD9D7D8595DCF21F7136BBD858C |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 8
    ------------------------------------------------------------------------------
    指令      fcvtzs h10, h18, #16
    编码      0x5F10FE4A
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=10  Rn@5=18  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE4A  fcvtzs h10, h18, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8697E40074E25E41  字面量池：init_x[16]
        20000FF8  FFECD2A58A896880  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v10 = C2146CD9D7D8595DCF21F7136BBD858C
        v18 = 4D5EB6287159FE0568D2529D1D3C5699
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xBBBDFE54B424F6FA 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v10   C2146CD9D7D8595DCF21F7136BBD858C
            → 00000000000000000000000000007FFF
        NZCV      N=1 Z=0 C=0 V=1 → N=1 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9A1F3BB92F82B952
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 8
    ------------------------------------------------------------------------------
    指令      fcvtzs h10, h18, #16
    编码      0x5F10FE4A
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=10  Rn@5=18  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FE4A  fcvtzs h10, h18, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8697E40074E25E41  字面量池：init_x[16]
        20000FF8  FFECD2A58A896880  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v10 = C2146CD9D7D8595DCF21F7136BBD858C
        v18 = 4D5EB6287159FE0568D2529D1D3C5699
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xBBBDFE54B424F6FA 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=1 → N=1 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9A1F3BB92F82B952
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30349：`fcvtzs h10, h7, #16`

编码 `0x5F10FCEA`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 9；env_g = 1；data_kind = fp_edge；subtype = None；fpcr = 0x02400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xC0000000；mem_seed = 0x62DEA539A68F49CD。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | ae6e7c33 | ae6e7c33 ae6e7c33 ae6e7c33 ae6e7c33 ae6e7c33 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 0d9ca133 | 0d9ca133 0d9ca133 0d9ca133 0d9ca133 0d9ca133 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v10（执行前 84D1EDA72266965A3543ED57C4B2054A） | 00000000000000000000000000007FFF | 84D1EDA72266965A3543ED57C4B2054A |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 9
    ------------------------------------------------------------------------------
    指令      fcvtzs h10, h7, #16
    编码      0x5F10FCEA
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=10  Rn@5=7  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FCEA  fcvtzs h10, h7, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8FC5D622570FF371  字面量池：init_x[16]
        20000FF8  E9EC2D97CCB76268  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v10 = 84D1EDA72266965A3543ED57C4B2054A
        v7  = 29962C3AD1C41954B4DCC426D6EC51F0
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000C  N=1 Z=1 C=0 V=0
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x62DEA539A68F49CD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v10   84D1EDA72266965A3543ED57C4B2054A
            → 00000000000000000000000000007FFF
        NZCV      N=1 Z=1 C=0 V=0 → N=1 Z=1 C=0 V=0
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x6D2D18DE875F6AAD
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 9
    ------------------------------------------------------------------------------
    指令      fcvtzs h10, h7, #16
    编码      0x5F10FCEA
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=10  Rn@5=7  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FCEA  fcvtzs h10, h7, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  8FC5D622570FF371  字面量池：init_x[16]
        20000FF8  E9EC2D97CCB76268  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v10 = 84D1EDA72266965A3543ED57C4B2054A
        v7  = 29962C3AD1C41954B4DCC426D6EC51F0
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000C  N=1 Z=1 C=0 V=0
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x62DEA539A68F49CD 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=0 V=0 → N=1 Z=1 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x6D2D18DE875F6AAD
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30350：`fcvtzs h2, h11, #16`

编码 `0x5F10FD62`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 10；env_g = 2；data_kind = fp_edge；subtype = None；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x70000000；mem_seed = 0xDF205C7788CDA14E。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 03e8abd5 | 03e8abd5 03e8abd5 03e8abd5 03e8abd5 03e8abd5 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 9b21c2eb | 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb 9b21c2eb | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 16 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v2（执行前 69D80A66BC716BF09FEC49900C63364A） | 0000000000000000000000000000FFC1 | 69D80A66BC716BF09FEC49900C63364A |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 10
    ------------------------------------------------------------------------------
    指令      fcvtzs h2, h11, #16
    编码      0x5F10FD62
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=2  Rn@5=11  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FD62  fcvtzs h2, h11, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6756A200D5D2A891  字面量池：init_x[16]
        20000FF8  C0E5659B0D718B2D  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v2  = 69D80A66BC716BF09FEC49900C63364A
        v11 = 42445B7BAD49895456D2A857EB4D93E4
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000007  N=0 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xDF205C7788CDA14E 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v2    69D80A66BC716BF09FEC49900C63364A
            → 0000000000000000000000000000FFC1
        NZCV      N=0 Z=1 C=1 V=1 → N=0 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8CC34DA1B5CA57A7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 10
    ------------------------------------------------------------------------------
    指令      fcvtzs h2, h11, #16
    编码      0x5F10FD62
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=2  Rn@5=11  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FD62  fcvtzs h2, h11, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  6756A200D5D2A891  字面量池：init_x[16]
        20000FF8  C0E5659B0D718B2D  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v2  = 69D80A66BC716BF09FEC49900C63364A
        v11 = 42445B7BAD49895456D2A857EB4D93E4
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000007  N=0 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xDF205C7788CDA14E 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=1 → N=0 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8CC34DA1B5CA57A7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30351：`fcvtzs h3, h29, #16`

编码 `0x5F10FFA3`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F10FC00；slot_type = boundary；skeleton_cursor = 1；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 11；env_g = 3；data_kind = fp_edge；subtype = None；fpcr = 0x03C00000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0x77B142BE6907269B。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | b6940c4c | b6940c4c b6940c4c b6940c4c b6940c4c b6940c4c | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 5faec76b | 5faec76b 5faec76b 5faec76b 5faec76b 5faec76b | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v3（执行前 1C906D53EFF26FD226967377765C4323） | 000000000000000000000000000019F4 | 1C906D53EFF26FD226967377765C4323 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 11
    ------------------------------------------------------------------------------
    指令      fcvtzs h3, h29, #16
    编码      0x5F10FFA3
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=3  Rn@5=29  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FFA3  fcvtzs h3, h29, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  7865860E25D09A7C  字面量池：init_x[16]
        20000FF8  EF173D58D1A98330  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v3  = 1C906D53EFF26FD226967377765C4323
        v29 = 5F9354B194AC1D0528DA695430BD2E7D
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03C00000（置位：FZ、DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x77B142BE6907269B 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v3    1C906D53EFF26FD226967377765C4323
            → 000000000000000000000000000019F4
        NZCV      N=1 Z=1 C=1 V=1 → N=1 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x7C61C8B90B8860F1
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 11
    ------------------------------------------------------------------------------
    指令      fcvtzs h3, h29, #16
    编码      0x5F10FFA3
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 1；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=3  Rn@5=29  immb@16=0  immh@19=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F10FFA3  fcvtzs h3, h29, #16  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  7865860E25D09A7C  字面量池：init_x[16]
        20000FF8  EF173D58D1A98330  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v3  = 1C906D53EFF26FD226967377765C4323
        v29 = 5F9354B194AC1D0528DA695430BD2E7D
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x03C00000（置位：FZ、DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x77B142BE6907269B 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=1 V=1 → N=1 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x7C61C8B90B8860F1
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30400：`fcvtzs h5, h1, #8`

编码 `0x5F18FC25`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 0；env_g = 0；data_kind = fp_edge；subtype = f64；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x80000000；mem_seed = 0x9906E12C15A74CD3。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 4ab13e79 | 4ab13e79 4ab13e79 4ab13e79 4ab13e79 4ab13e79 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | d9b78807 | d9b78807 d9b78807 d9b78807 d9b78807 d9b78807 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v5（执行前 7FF00000000000007FEFFFFFFFFFFFFF） | 00000000000000000000000000000000 | 7FF00000000000007FEFFFFFFFFFFFFF |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 12
    ------------------------------------------------------------------------------
    指令      fcvtzs h5, h1, #8
    编码      0x5F18FC25
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=5  Rn@5=1  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC25  fcvtzs h5, h1, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  FD52E6F08AA1A3F3  字面量池：init_x[16]
        20000FF8  3119EFBCF1504341  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v5  = 7FF00000000000007FEFFFFFFFFFFFFF
        v1  = 7FF80000000000007FF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x9906E12C15A74CD3 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v5    7FF00000000000007FEFFFFFFFFFFFFF
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x89F4C0C53BEA4E6F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 12
    ------------------------------------------------------------------------------
    指令      fcvtzs h5, h1, #8
    编码      0x5F18FC25
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=5  Rn@5=1  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC25  fcvtzs h5, h1, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  FD52E6F08AA1A3F3  字面量池：init_x[16]
        20000FF8  3119EFBCF1504341  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v5  = 7FF00000000000007FEFFFFFFFFFFFFF
        v1  = 7FF80000000000007FF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x9906E12C15A74CD3 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x89F4C0C53BEA4E6F
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30401：`fcvtzs h28, h11, #8`

编码 `0x5F18FD7C`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 1；env_g = 1；data_kind = fp_edge；subtype = f32；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xD0000000；mem_seed = 0xD987D72D7E8B6613。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 5c9d8b52 | 5c9d8b52 5c9d8b52 5c9d8b52 5c9d8b52 5c9d8b52 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 85540279 | 85540279 85540279 85540279 85540279 85540279 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v28（执行前 7FFFFFFF7FC000017FC000007F800000） | 00000000000000000000000000000000 | 7FFFFFFF7FC000017FC000007F800000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 13
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h11, #8
    编码      0x5F18FD7C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=11  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD7C  fcvtzs h28, h11, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  70C70FB1257E54BD  字面量池：init_x[16]
        20000FF8  53106D93799CD842  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7FFFFFFF7FC000017FC000007F800000
        v11 = 800000017FFFFFFF7FC000017FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xD987D72D7E8B6613 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v28   7FFFFFFF7FC000017FC000007F800000
            → 00000000000000000000000000000000
        NZCV      N=1 Z=1 C=0 V=1 → N=1 Z=1 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xBB2C6416684BCB9D
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 13
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h11, #8
    编码      0x5F18FD7C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=11  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD7C  fcvtzs h28, h11, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  70C70FB1257E54BD  字面量池：init_x[16]
        20000FF8  53106D93799CD842  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = 7FFFFFFF7FC000017FC000007F800000
        v11 = 800000017FFFFFFF7FC000017FC00000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xD987D72D7E8B6613 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=0 V=1 → N=1 Z=1 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xBB2C6416684BCB9D
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30402：`fcvtzs h12, h9, #8`

编码 `0x5F18FD2C`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 2；env_g = 2；data_kind = fp_edge；subtype = f16；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x60000000；mem_seed = 0x1BA9C396F72C8865。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | bc70bd9f | bc70bd9f bc70bd9f bc70bd9f bc70bd9f bc70bd9f | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | d18ba48e | d18ba48e d18ba48e d18ba48e d18ba48e d18ba48e | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v12（执行前 F800BC009E00840080017FFF7E017E00） | 00000000000000000000000000000000 | F800BC009E00840080017FFF7E017E00 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 14
    ------------------------------------------------------------------------------
    指令      fcvtzs h12, h9, #8
    编码      0x5F18FD2C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=12  Rn@5=9  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD2C  fcvtzs h12, h9, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  9E9F008C8BC385A4  字面量池：init_x[16]
        20000FF8  8970C804F89DCB24  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v12 = F800BC009E00840080017FFF7E017E00
        v9  = FBFFF800BC009E00840080017FFF7E01
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1BA9C396F72C8865 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v12   F800BC009E00840080017FFF7E017E00
            → 00000000000000000000000000000000
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xCCA47347CB00DE06
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 14
    ------------------------------------------------------------------------------
    指令      fcvtzs h12, h9, #8
    编码      0x5F18FD2C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=12  Rn@5=9  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD2C  fcvtzs h12, h9, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  9E9F008C8BC385A4  字面量池：init_x[16]
        20000FF8  8970C804F89DCB24  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v12 = F800BC009E00840080017FFF7E017E00
        v9  = FBFFF800BC009E00840080017FFF7E01
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000006  N=0 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x1BA9C396F72C8865 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=0 → N=0 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xCCA47347CB00DE06
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30403：`fcvtzs h1, h8, #8`

编码 `0x5F18FD01`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fp_edge；env_idx = 3；env_g = 3；data_kind = fp_edge；subtype = simd_int；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x10000000；mem_seed = 0xC22AAC373D377916。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 1905835a | 1905835a 1905835a 1905835a 1905835a 1905835a | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 7c37c8d1 | 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 7c37c8d1 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v1（执行前 7FFF00010000AAAA5555FFFF80007FFF） | 00000000000000000000000000000000 | 7FFF00010000AAAA5555FFFF80007FFF |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 15
    ------------------------------------------------------------------------------
    指令      fcvtzs h1, h8, #8
    编码      0x5F18FD01
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=1  Rn@5=8  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD01  fcvtzs h1, h8, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  47D01960CA34F16A  字面量池：init_x[16]
        20000FF8  271A4F820DEFBA55  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v1  = 7FFF00010000AAAA5555FFFF80007FFF
        v8  = 55555555FFFFFFFF800000007FFFFFFF
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000001  N=0 Z=0 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xC22AAC373D377916 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v1    7FFF00010000AAAA5555FFFF80007FFF
            → 00000000000000000000000000000000
        NZCV      N=0 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x417BC0A8E82A5151
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 15
    ------------------------------------------------------------------------------
    指令      fcvtzs h1, h8, #8
    编码      0x5F18FD01
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=1  Rn@5=8  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD01  fcvtzs h1, h8, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  47D01960CA34F16A  字面量池：init_x[16]
        20000FF8  271A4F820DEFBA55  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v1  = 7FFF00010000AAAA5555FFFF80007FFF
        v8  = 55555555FFFFFFFF800000007FFFFFFF
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000001  N=0 Z=0 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xC22AAC373D377916 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=0 V=1 → N=0 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x417BC0A8E82A5151
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30404：`fcvtzs h12, h28, #8`

编码 `0x5F18FF8C`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 4；env_g = 0；data_kind = fp_edge；subtype = f64；fpcr = 0x02400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x90000000；mem_seed = 0x7EC5EB7D159A9F6D。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 4e968516 | 4e968516 4e968516 4e968516 4e968516 4e968516 | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 7b11a5d0 | 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 7b11a5d0 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v12（执行前 7FF00000000000007FEFFFFFFFFFFFFF） | 00000000000000000000000000000000 | 7FF00000000000007FEFFFFFFFFFFFFF |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 16
    ------------------------------------------------------------------------------
    指令      fcvtzs h12, h28, #8
    编码      0x5F18FF8C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=12  Rn@5=28  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FF8C  fcvtzs h12, h28, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  AC64D93A823A040A  字面量池：init_x[16]
        20000FF8  B0A1D003C6E38E33  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v12 = 7FF00000000000007FEFFFFFFFFFFFFF
        v28 = 7FF80000000000007FF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x7EC5EB7D159A9F6D 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v12   7FF00000000000007FEFFFFFFFFFFFFF
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=0 V=1 → N=1 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8F9D0D8B90C5666B
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 16
    ------------------------------------------------------------------------------
    指令      fcvtzs h12, h28, #8
    编码      0x5F18FF8C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=12  Rn@5=28  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FF8C  fcvtzs h12, h28, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  AC64D93A823A040A  字面量池：init_x[16]
        20000FF8  B0A1D003C6E38E33  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v12 = 7FF00000000000007FEFFFFFFFFFFFFF
        v28 = 7FF80000000000007FF0000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000009  N=1 Z=0 C=0 V=1
        FPCR = 0x02400000（置位：DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x7EC5EB7D159A9F6D 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=1 → N=1 Z=0 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x8F9D0D8B90C5666B
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30405：`fcvtzs h23, h0, #8`

编码 `0x5F18FC17`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 5；env_g = 1；data_kind = fp_edge；subtype = f64；fpcr = 0x02800000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xA0000000；mem_seed = 0x049312A1EB781191。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | ccdfd45b | ccdfd45b ccdfd45b ccdfd45b ccdfd45b ccdfd45b | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 1c9e73f3 | 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 1c9e73f3 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v23（执行前 7FF80000000000007FF0000000000000） | 00000000000000000000000000000000 | 7FF80000000000007FF0000000000000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 17
    ------------------------------------------------------------------------------
    指令      fcvtzs h23, h0, #8
    编码      0x5F18FC17
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=23  Rn@5=0  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC17  fcvtzs h23, h0, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  5B3ABF278C1FA5F0  字面量池：init_x[16]
        20000FF8  D384D4D15FE6FA05  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v23 = 7FF80000000000007FF0000000000000
        v0  = 7FF80000000000017FF8000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000A  N=1 Z=0 C=1 V=0
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x049312A1EB781191 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v23   7FF80000000000007FF0000000000000
            → 00000000000000000000000000000000
        NZCV      N=1 Z=0 C=1 V=0 → N=1 Z=0 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC8EADAA23FA5A7BE
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 17
    ------------------------------------------------------------------------------
    指令      fcvtzs h23, h0, #8
    编码      0x5F18FC17
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=23  Rn@5=0  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC17  fcvtzs h23, h0, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  5B3ABF278C1FA5F0  字面量池：init_x[16]
        20000FF8  D384D4D15FE6FA05  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v23 = 7FF80000000000007FF0000000000000
        v0  = 7FF80000000000017FF8000000000000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000A  N=1 Z=0 C=1 V=0
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x049312A1EB781191 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=1 V=0 → N=1 Z=0 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC8EADAA23FA5A7BE
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30406：`fcvtzs h21, h31, #8`

编码 `0x5F18FFF5`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 6；env_g = 2；data_kind = fp_edge；subtype = f64；fpcr = 0x02C00000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x30000000；mem_seed = 0x2B46BDAA30917206。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | e29bd68a | e29bd68a e29bd68a e29bd68a e29bd68a e29bd68a | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 1a0d4e17 | 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 1a0d4e17 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 16 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v21（执行前 7FF80000000000017FF8000000000000） | 00000000000000000000000000000000 | 7FF80000000000017FF8000000000000 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 18
    ------------------------------------------------------------------------------
    指令      fcvtzs h21, h31, #8
    编码      0x5F18FFF5
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=21  Rn@5=31  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FFF5  fcvtzs h21, h31, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  5082C604DBFFD808  字面量池：init_x[16]
        20000FF8  968CE94B3623A7A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v21 = 7FF80000000000017FF8000000000000
        v31 = 7FFFFFFFFFFFFFFF7FF8000000000001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x2B46BDAA30917206 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v21   7FF80000000000017FF8000000000000
            → 00000000000000000000000000000000
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x18C887F9B1AE0ACC
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 18
    ------------------------------------------------------------------------------
    指令      fcvtzs h21, h31, #8
    编码      0x5F18FFF5
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=21  Rn@5=31  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FFF5  fcvtzs h21, h31, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  5082C604DBFFD808  字面量池：init_x[16]
        20000FF8  968CE94B3623A7A3  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v21 = 7FF80000000000017FF8000000000000
        v31 = 7FFFFFFFFFFFFFFF7FF8000000000001
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02C00000（置位：DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x2B46BDAA30917206 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x18C887F9B1AE0ACC
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30407：`fcvtzs h9, h1, #8`

编码 `0x5F18FC29`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = fpcr_sweep；env_idx = 7；env_g = 3；data_kind = fp_edge；subtype = f64；fpcr = 0x03000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xE0000000；mem_seed = 0x25831D78FE4E14A5。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 30772f6d | 30772f6d 30772f6d 30772f6d 30772f6d 30772f6d | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | fbd9ed21 | fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 fbd9ed21 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v9（执行前 7FFFFFFFFFFFFFFF7FF8000000000001） | 00000000000000000000000000000000 | 7FFFFFFFFFFFFFFF7FF8000000000001 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 19
    ------------------------------------------------------------------------------
    指令      fcvtzs h9, h1, #8
    编码      0x5F18FC29
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=9  Rn@5=1  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC29  fcvtzs h9, h1, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  63B8A2F355582BA0  字面量池：init_x[16]
        20000FF8  8F012449DD672537  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v9  = 7FFFFFFFFFFFFFFF7FF8000000000001
        v1  = 80000000000000017FFFFFFFFFFFFFFF
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000E  N=1 Z=1 C=1 V=0
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x25831D78FE4E14A5 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v9    7FFFFFFFFFFFFFFF7FF8000000000001
            → 00000000000000000000000000000000
        NZCV      N=1 Z=1 C=1 V=0 → N=1 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x89A353773CA3D602
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 19
    ------------------------------------------------------------------------------
    指令      fcvtzs h9, h1, #8
    编码      0x5F18FC29
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=9  Rn@5=1  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FC29  fcvtzs h9, h1, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  63B8A2F355582BA0  字面量池：init_x[16]
        20000FF8  8F012449DD672537  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v9  = 7FFFFFFFFFFFFFFF7FF8000000000001
        v1  = 80000000000000017FFFFFFFFFFFFFFF
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000E  N=1 Z=1 C=1 V=0
        FPCR = 0x03000000（置位：FZ、DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x25831D78FE4E14A5 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=1 V=0 → N=1 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x89A353773CA3D602
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30408：`fcvtzs h15, h11, #8`

编码 `0x5F18FD6F`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 8；env_g = 0；data_kind = fp_edge；subtype = None；fpcr = 0x03400000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x70000000；mem_seed = 0x04C09382FE04B932。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 15cbe95a | 15cbe95a 15cbe95a 15cbe95a 15cbe95a 15cbe95a | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 9d275a5e | 9d275a5e 9d275a5e 9d275a5e 9d275a5e 9d275a5e | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v15（执行前 AA33EEE5BD4CE217C605132A80B232FF） | 0000000000000000000000000000AF80 | AA33EEE5BD4CE217C605132A80B232FF |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 20
    ------------------------------------------------------------------------------
    指令      fcvtzs h15, h11, #8
    编码      0x5F18FD6F
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=15  Rn@5=11  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD6F  fcvtzs h15, h11, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  077A5317790DFEE5  字面量池：init_x[16]
        20000FF8  859C6C8B5D35ACA8  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v15 = AA33EEE5BD4CE217C605132A80B232FF
        v11 = AF9EC73E8CFC0910E267C7103BA9D508
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000007  N=0 Z=1 C=1 V=1
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x04C09382FE04B932 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v15   AA33EEE5BD4CE217C605132A80B232FF
            → 0000000000000000000000000000AF80
        NZCV      N=0 Z=1 C=1 V=1 → N=0 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x67FA8C4B6309E75E
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 20
    ------------------------------------------------------------------------------
    指令      fcvtzs h15, h11, #8
    编码      0x5F18FD6F
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=15  Rn@5=11  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FD6F  fcvtzs h15, h11, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  077A5317790DFEE5  字面量池：init_x[16]
        20000FF8  859C6C8B5D35ACA8  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v15 = AA33EEE5BD4CE217C605132A80B232FF
        v11 = AF9EC73E8CFC0910E267C7103BA9D508
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000007  N=0 Z=1 C=1 V=1
        FPCR = 0x03400000（置位：FZ、DN；舍入方式：向正无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x04C09382FE04B932 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=1 → N=0 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x67FA8C4B6309E75E
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30409：`fcvtzs h28, h26, #8`

编码 `0x5F18FF5C`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 9；env_g = 1；data_kind = fp_edge；subtype = None；fpcr = 0x02800000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xD0000000；mem_seed = 0x00D1812F549E5AF4。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 9c627e0e | 9c627e0e 9c627e0e 9c627e0e 9c627e0e 9c627e0e | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 98ba8431 | 98ba8431 98ba8431 98ba8431 98ba8431 98ba8431 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 1 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v28（执行前 E61B2CF692E278BEB43DEFED710E37D1） | 00000000000000000000000000007FFF | E61B2CF692E278BEB43DEFED710E37D1 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 21
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h26, #8
    编码      0x5F18FF5C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=26  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FF5C  fcvtzs h28, h26, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  929F7C8FECA0DA5D  字面量池：init_x[16]
        20000FF8  53054052C7A0A80F  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = E61B2CF692E278BEB43DEFED710E37D1
        v26 = 843C1616C95E6E330487031D71E07543
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x00D1812F549E5AF4 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v28   E61B2CF692E278BEB43DEFED710E37D1
            → 00000000000000000000000000007FFF
        NZCV      N=1 Z=1 C=0 V=1 → N=1 Z=1 C=0 V=1
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xD9669270CF4DDA00
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 21
    ------------------------------------------------------------------------------
    指令      fcvtzs h28, h26, #8
    编码      0x5F18FF5C
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=28  Rn@5=26  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FF5C  fcvtzs h28, h26, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  929F7C8FECA0DA5D  字面量池：init_x[16]
        20000FF8  53054052C7A0A80F  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v28 = E61B2CF692E278BEB43DEFED710E37D1
        v26 = 843C1616C95E6E330487031D71E07543
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x00D1812F549E5AF4 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=0 V=1 → N=1 Z=1 C=0 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xD9669270CF4DDA00
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30410：`fcvtzs h17, h20, #8`

编码 `0x5F18FE91`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 10；env_g = 2；data_kind = fp_edge；subtype = None；fpcr = 0x02000000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0xF0000000；mem_seed = 0xA9917D0E77D39B74。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 1a746c2b | 1a746c2b 1a746c2b 1a746c2b 1a746c2b 1a746c2b | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | b60d06e2 | b60d06e2 b60d06e2 b60d06e2 b60d06e2 b60d06e2 | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| out_fpsr | 16 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v17（执行前 3FE7677D34C0CAAFB02419D45120894F） | 00000000000000000000000000000000 | 3FE7677D34C0CAAFB02419D45120894F |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 22
    ------------------------------------------------------------------------------
    指令      fcvtzs h17, h20, #8
    编码      0x5F18FE91
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=17  Rn@5=20  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FE91  fcvtzs h17, h20, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  BA4CCAB017DF05BB  字面量池：init_x[16]
        20000FF8  D987761946EF388E  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v17 = 3FE7677D34C0CAAFB02419D45120894F
        v20 = C63F25CD5DBDB5459B842CF9C6BB1B8D
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xA9917D0E77D39B74 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v17   3FE7677D34C0CAAFB02419D45120894F
            → 00000000000000000000000000000000
        NZCV      N=1 Z=1 C=1 V=1 → N=1 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：IXC
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9B11483193F9049C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 22
    ------------------------------------------------------------------------------
    指令      fcvtzs h17, h20, #8
    编码      0x5F18FE91
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=17  Rn@5=20  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FE91  fcvtzs h17, h20, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  BA4CCAB017DF05BB  字面量池：init_x[16]
        20000FF8  D987761946EF388E  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v17 = 3FE7677D34C0CAAFB02419D45120894F
        v20 = C63F25CD5DBDB5459B842CF9C6BB1B8D
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000F  N=1 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xA9917D0E77D39B74 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=1 V=1 → N=1 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9B11483193F9049C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

---

## case 30411：`fcvtzs h20, h30, #8`

编码 `0x5F18FFD4`，模板 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`，所需特性：FEAT_AdvSIMD。风险标签：has_decode_undef。
环境：batch_id = 2b-p1-b_c3deb2a3-01；phase = phase1；bucket_id = b_c3deb2a3；skeleton_word = 0x5F18FC00；slot_type = boundary；skeleton_cursor = 6；seed = 20261225；class = C；recipe = I；env_profile = random；env_idx = 11；env_g = 3；data_kind = fp_edge；subtype = None；fpcr = 0x03C00000；mem_base = OrderedDict()；target_ea = None；target_off = None；span = None；access_bytes = None；align = None；eff_offset = None；index_value = None；writeback = None；sp_base = False；init_nzcv = 0x80000000；mem_seed = 0x0F7DD14138B48450。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| pi-4b-4 | 8495b1df | 8495b1df 8495b1df 8495b1df 8495b1df 8495b1df | 是 | 是 | 2 | 非 UDF 的 SIGILL |
| firefly-9057 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 9c38d6df | 9c38d6df 9c38d6df 9c38d6df 9c38d6df 9c38d6df | 是 | 是 | 1 | 正常结束 |

组 1（zgc-9079）与组 2（pi-4b-4）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | pi-4b-4 |
|---|---|---|
| signo | 5 | 4 |
| pc_offset | 4 | 0 |
| fault_addr | 0x000000002000000C | 0x0000000020000008 |
| v20（执行前 AEF02BA939FEA01CEC6D9BD9B2351055） | 000000000000000000000000000086B0 | AEF02BA939FEA01CEC6D9BD9B2351055 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 0 处）：

| 沙箱内偏移 | zgc-9079 执行后 | pi-4b-4 执行后 |
|---|---|---|

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 23
    ------------------------------------------------------------------------------
    指令      fcvtzs h20, h30, #8
    编码      0x5F18FFD4
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=20  Rn@5=30  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FFD4  fcvtzs h20, h30, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  D4F273FFA32BA0BA  字面量池：init_x[16]
        20000FF8  73E2FF76289E7658  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v20 = AEF02BA939FEA01CEC6D9BD9B2351055
        v30 = 862ABA070DA1C55536D71DAB2F29D795
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x03C00000（置位：FZ、DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0F7DD14138B48450 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 4。测试指令执行完，PC 停在收尾的 BRK #0 上
        v20   AEF02BA939FEA01CEC6D9BD9B2351055
            → 000000000000000000000000000086B0
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9E5720FEAFB5C91C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

用例视图（组 2 的 pi-4b-4，第 1 遍）：

    ==============================================================================
    用例 23
    ------------------------------------------------------------------------------
    指令      fcvtzs h20, h30, #8
    编码      0x5F18FFD4
    模板      A64/simd_dp/asisdshf/FCVTZS_asisdshf_C（样本 6；所需特性：FEAT_AdvSIMD）
    位域      Rd@0=20  Rn@5=30  immb@16=0  immh@19=3
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  5F18FFD4  fcvtzs h20, h30, #8  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  D4F273FFA32BA0BA  字面量池：init_x[16]
        20000FF8  73E2FF76289E7658  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        v20 = AEF02BA939FEA01CEC6D9BD9B2351055
        v30 = 862ABA070DA1C55536D71DAB2F29D795
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x03C00000（置位：FZ、DN；舍入方式：向零舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x0F7DD14138B48450 展开成 64KB；这条指令不访存
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x9E5720FEAFB5C91C
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）


## 各机器运行记录

- `zgc-9079`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-3；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 44708091
- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 48290044
- `pi-4b-4`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-3；共执行 24 条用例：SIGILL 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGILL 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGILL 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGILL 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGILL 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 72976537
- `firefly-9057`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-6,9-127；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 75291919
- `firefly-9067`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-95；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 119432465
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 59738962
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 63420090
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 24 条用例：SIGTRAP 24；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 113176039
