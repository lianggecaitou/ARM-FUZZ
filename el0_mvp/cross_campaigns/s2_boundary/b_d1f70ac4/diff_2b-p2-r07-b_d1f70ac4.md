# 多机对拍报告：b_d1f70ac4

- 用例目录：`cross_campaigns/s2_boundary/b_d1f70ac4`；用例 450 条；`cases.bin` 的 SHA-256 前 16 位 `6e3119e64021ed8c`，FNV-1a 64 `0x8D96176F2C9FC905`
- 参与的机器（4 台）：cortex-a520-9247、cortex-a720-9247、firefly-9078、kunpeng920
- 桶：b_d1f70ac4（指令池样本，成员按定义全都支持；成员 kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247）
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9078、kunpeng920。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 450 条：一致 448 条，分歧 2 条（其中白名单解释 0 条，未解释 2 条）。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | 993d97a9f75e42fb | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | 993d97a9f75e42fb | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9078 | 24b4a32b9500303e | 5.15.0-186-generic | 无 | 0 | 2 | 0 |
| kunpeng920 | 24b4a32b9500303e | 5.15.0-191-generic | 无 | 0 | 2 | 0 |

## 分歧明细（2 条）

### case 434：`fjcvtzs w25, d22`

编码 `0x1E7E02D9`，模板 `FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。

- 组 1（平票，2 台）：cortex-a520-9247、cortex-a720-9247
- 组 2（平票，2 台）：firefly-9078、kunpeng920

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（cortex-a520-9247） | 组 2（firefly-9078） |
|---|---|---|
| out_nzcv | 0 | 1073741824 |

用例视图（组 1 的 cortex-a520-9247）：

    ==============================================================================
    用例 434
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

### case 435：`fjcvtzs w9, d19`

编码 `0x1E7E0269`，模板 `FJCVTZS_32D_float2int`，所需特性：FEAT_JSCVT。

- 组 1（平票，2 台）：cortex-a520-9247、cortex-a720-9247
- 组 2（平票，2 台）：firefly-9078、kunpeng920

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（cortex-a520-9247） | 组 2（firefly-9078） |
|---|---|---|
| out_nzcv | 0 | 1073741824 |

用例视图（组 1 的 cortex-a520-9247）：

    ==============================================================================
    用例 435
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

## 行为特性

白名单里按特性分两侧的条目（`sides.by`）按下表的取值分。取值不手写：`probe/derive_features.py` 按声明式规则表 `probe/feat_rules.json`（由 `probe/gen_feat_rules.py` 从 Arm 机读规范与 Linux 内核文档生成）从各机探针的原始读数离线推导，记在 `machines/hardware_profiles.json` 各机条目的 `behavior_traits` 里；QEMU 的条目按 -cpu 型号区分，每一条都带依据。

| 机器代号 | FEAT_LSE2 |
|---|---|
| cortex-a520-9247 | 有 |
| cortex-a720-9247 | 有 |
| firefly-9078 | 没有 |
| kunpeng920 | 没有 |

| 机器代号 | 特性 | 依据 |
|---|---|---|
| cortex-a520-9247 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |
| cortex-a720-9247 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |
| firefly-9078 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| kunpeng920 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |

## 白名单

白名单 `cross/whitelist.jsonl` 共 5 条；这次命中 0 条，解释掉分歧 0 条。

性质：`feature_rule`（纯架构 / 能力差异，不许出现机器代号）；`machine_exception`（模拟器 bug / 芯片勘误 / 未决的规范问题，可以点名机器）。状态：`expected`（本来就允许的不同）；`known_bug`（已知缺陷）；`pending_spec`（规范没有明文，待查）。feature_rule 按特性分两侧、条目里不出现机器代号；machine_exception 按机器分两侧。

| 条目 | 性质 | 状态 | 版本范围 | 适用范围 | 两侧 | 各侧的预期结果 | 原因 | 依据 | 解释掉的分歧 |
|---|---|---|---|---|---|---|---|---|---|
| udf-si-code | machine_exception | expected | qemu <= 9.2.1 | 助记符 UDF | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGILL，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节；其余机器：SIGILL，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 未定义指令的 SIGILL 里 si_code 的编号不同，与指令语义无关：Linux 报 ILL_ILLOPC（1），QEMU 报 ILL_ILLOPN（2）。两边都是 PC 停在这条指令上，寄存器和沙箱都没动 | 真机实测 si_code = 1（2026-12-18、2026-12-21 六台；2026-12-24 cortex-a720-9247 相同）。Linux v6.6 arch/arm64/kernel/traps.c 的 do_undefinstr()：force_signal_inject(SIGILL, ILL_ILLOPC, regs->pc, 0)。QEMU v9.2.1 linux-user/aarch64/cpu_loop.c：case EXCP_UDEF: force_sig_fault(TARGET_SIGILL, TARGET_ILL_ILLOPN, env->pc) | 0 |
| unaligned-atomic-by-lse2 | feature_rule | expected | all | mem_class 是 atomic / exclusive / acq_rel；地址没按访问字节数对齐；整次访问在同一个 16 字节块内 | 有 FEAT_LSE2 / 没有 FEAT_LSE2 | 有 FEAT_LSE2：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；没有 FEAT_LSE2：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 访问在同一个 16 字节块内、但地址没按访问字节数对齐的独占、原子、acquire-release 访存（sidecar 里 mem_class 是 exclusive / atomic / acq_rel 的模板）：带 FEAT_LSE2 的 CPU 上按规范不报对齐故障，指令照常执行完；没有 LSE2 的 CPU 报对齐故障（SIGBUS / BUS_ADRALN），寄存器和沙箱都不动。有 LSE2 一侧执行完的结果这里不另写预期（各指令改的寄存器和内存不一样），由这一侧的机器之间结果逐字节相同来保证 | 规范 shared_pseudocode.xml 的 AArch64.UnalignedAccessFaults()：accdesc.exclusive \|\| accdesc.atomicop 时返回 !IsFeatureImplemented(FEAT_LSE2) \|\| !AllInSCAGranule(address, size)；acqsc、acqpc、relsc 时看 SCTLR_ELx().nAA 与 16 字节块。各机的取值不手写：probe/derive_features.py 按规则表 probe/feat_rules.json 从探针读到的 ID_AA64MMFR2_EL1.AT 离线推导（规范定义式 UInt(ID_AA64MMFR2_EL1.AT) >= 1，Linux 的 HWCAP2_USCAT 是同一个条件），记在 machines/hardware_profiles.json 各机条目的 behavior_traits 里；哪台机器在哪一侧见对拍报告的“行为特性”一节。实测（2026-12-21、2026-12-24，故障用例 14、15、16、18、19）：有 LSE2 的一侧照常执行、同侧的结果逐字节相同，没有 LSE2 的一侧报 SIGBUS；同一个模拟器换成没有 LSE2 的 CPU 型号后也报 SIGBUS | 0 |
| qemu-stxr-unaligned | machine_exception | known_bug | qemu <= 9.2.1 | 助记符 STXR；地址没按访问字节数对齐 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；其余机器：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节，只适用于没有 FEAT_LSE2的机器 | 即使 CPU 型号与真机相同（没有 FEAT_LSE2），QEMU 对非对齐的 STXR 也不报对齐故障（对 LDXR 会报），是 QEMU 自身的不一致。QEMU 用 -cpu max 时这类用例已经由 unaligned-atomic-by-lse2 解释，这条只在 QEMU 换成没有 LSE2 的型号时用得上；“其余机器”一侧限定为没有 FEAT_LSE2 的机器，有 LSE2 的机器报对齐故障不能由这条解释 | 同上 AArch64.UnalignedAccessFaults()：没有 FEAT_LSE2 时独占访问只要不对齐就报对齐故障。实测（2026-12-21、2026-12-24，故障用例 16、17）：-cpu cortex-a76 下非对齐 LDXR 与真机一致，非对齐 STXR 仍然照常执行 | 0 |
| qemu-strq-page-straddle-partial | machine_exception | pending_spec | qemu <= 9.2.1 | 助记符 STR；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 8 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 写跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），寄存器也都不变，但 QEMU 把前半截 8 字节写了，七台真机一个字节都不动。规范把这种访问拆成先后两次 64 位访问，字面顺序与 QEMU 一致；真机的行为是否为规范所允许，XML 里没有找到明文，待查（README 第 12 节） | 规范 shared_pseudocode.xml 的 AArch64.Mem[]：accdesc.acctype == AccessType_ASIMD && bytes == 16 && IsAlignedSize(address, 8) 时，先 AArch64_MemSingle{64}(address) 再 AArch64_MemSingle{64}(highaddress)，注释为 128-bit SIMD&FP stores are treated as a pair of 64-bit single-copy atomic accesses。实测（2026-12-21，故障用例 8；2026-12-24 cortex-a720-9247 与其余六台相同）：str q0, [x20] 在 QEMU 里改了 8 字节、真机 0 字节 | 0 |
| qemu-ld1-page-straddle-partial | machine_exception | pending_spec | qemu <= 9.2.1 | 助记符 LD1；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，只有 v0 可能变，沙箱改动 0 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 读跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），沙箱也都不变，但 QEMU 把前半截读了进来（v0 的低 64 位被改写），七台真机的 v0 不变。同上一条的待查项 | 同上 AArch64.Mem[] 把 128 位 SIMD&FP 访问拆成先后两次 64 位访问。实测（2026-12-21，故障用例 10；2026-12-24 cortex-a720-9247 与其余六台相同）：ld1 { v0.16b }, [x20] 在 QEMU 里 v0 的低 64 位被改写、真机不变 | 0 |

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 0 条（负向用例，以及模板库里没有的指令）。

## 无法对拍的用例

0 条。
