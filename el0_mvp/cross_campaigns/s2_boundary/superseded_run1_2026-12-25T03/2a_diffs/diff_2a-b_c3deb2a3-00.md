# 多机对拍报告：b_c3deb2a3

- 用例目录：`cross_campaigns/s2_boundary/b_c3deb2a3`；用例 17016 条；`cases.bin` 的 SHA-256 前 16 位 `742a304a4aa2f5cc`，FNV-1a 64 `0x145A8CC25B344323`
- 参与的机器（9 台）：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、qemu-aarch64、zgc-9079
- 桶：b_c3deb2a3（指令池样本，成员按定义全都支持；成员 zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`cross_campaigns/s2_boundary/b_c3deb2a3/results/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、qemu-aarch64、zgc-9079。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 17016 条：一致 16980 条，分歧 36 条（其中白名单解释 36 条，未解释 0 条）。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | d67c648967a8f38d | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | d67c648967a8f38d | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9057 | d67c648967a8f38d | 5.4.0-216-generic | 无 | 0 | 0 | 0 |
| firefly-9067 | d67c648967a8f38d | 7.0.0-31-generic | 无 | 0 | 0 | 0 |
| firefly-9078 | d67c648967a8f38d | 5.15.0-186-generic | 无 | 0 | 0 | 0 |
| kunpeng920 | d67c648967a8f38d | 5.15.0-191-generic | 无 | 0 | 0 | 0 |
| pi-4b-4 | d67c648967a8f38d | 6.12.47+rpt-rpi-v8 | 无 | 0 | 0 | 0 |
| qemu-aarch64 | 554535c62ccf2aa3 | 6.14.0-37-generic | 无 | 36 | 0 | 0 |
| zgc-9079 | d67c648967a8f38d | 6.6.51+rpt-rpi-2712 | 无 | 0 | 0 | 0 |

## 行为特性

白名单里按特性分两侧的条目（`sides.by`）按下表的取值分。取值不手写：`probe/derive_features.py` 按声明式规则表 `probe/feat_rules.json`（由 `probe/gen_feat_rules.py` 从 Arm 机读规范与 Linux 内核文档生成）从各机探针的原始读数离线推导，记在 `machines/hardware_profiles.json` 各机条目的 `behavior_traits` 里；QEMU 的条目按 -cpu 型号区分，每一条都带依据。

| 机器代号 | FEAT_LSE2 |
|---|---|
| cortex-a520-9247 | 有 |
| cortex-a720-9247 | 有 |
| firefly-9057 | 没有 |
| firefly-9067 | 没有 |
| firefly-9078 | 没有 |
| kunpeng920 | 没有 |
| pi-4b-4 | 没有 |
| qemu-aarch64 | 有 |
| zgc-9079 | 没有 |

| 机器代号 | 特性 | 依据 |
|---|---|---|
| cortex-a520-9247 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |
| cortex-a720-9247 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |
| firefly-9057 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| firefly-9067 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| firefly-9078 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| kunpeng920 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| pi-4b-4 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |
| qemu-aarch64 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |
| zgc-9079 | FEAT_LSE2 | ID 无（ID_AA64MMFR2_EL1.AT = 0 >= 1）；HWCAP 无（HWCAP_USCAT） |

## 白名单

白名单 `cross/whitelist.jsonl` 共 5 条；这次命中 1 条，解释掉分歧 36 条。

性质：`feature_rule`（纯架构 / 能力差异，不许出现机器代号）；`machine_exception`（模拟器 bug / 芯片勘误 / 未决的规范问题，可以点名机器）。状态：`expected`（本来就允许的不同）；`known_bug`（已知缺陷）；`pending_spec`（规范没有明文，待查）。feature_rule 按特性分两侧、条目里不出现机器代号；machine_exception 按机器分两侧。

| 条目 | 性质 | 状态 | 版本范围 | 适用范围 | 两侧 | 各侧的预期结果 | 原因 | 依据 | 解释掉的分歧 |
|---|---|---|---|---|---|---|---|---|---|
| udf-si-code | machine_exception | expected | qemu <= 9.2.1 | 助记符 UDF | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGILL，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节；其余机器：SIGILL，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 未定义指令的 SIGILL 里 si_code 的编号不同，与指令语义无关：Linux 报 ILL_ILLOPC（1），QEMU 报 ILL_ILLOPN（2）。两边都是 PC 停在这条指令上，寄存器和沙箱都没动 | 真机实测 si_code = 1（2026-12-18、2026-12-21 六台；2026-12-24 cortex-a720-9247 相同）。Linux v6.6 arch/arm64/kernel/traps.c 的 do_undefinstr()：force_signal_inject(SIGILL, ILL_ILLOPC, regs->pc, 0)。QEMU v9.2.1 linux-user/aarch64/cpu_loop.c：case EXCP_UDEF: force_sig_fault(TARGET_SIGILL, TARGET_ILL_ILLOPN, env->pc) | 36 |
| unaligned-atomic-by-lse2 | feature_rule | expected | all | mem_class 是 atomic / exclusive / acq_rel；地址没按访问字节数对齐；整次访问在同一个 16 字节块内 | 有 FEAT_LSE2 / 没有 FEAT_LSE2 | 有 FEAT_LSE2：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；没有 FEAT_LSE2：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 访问在同一个 16 字节块内、但地址没按访问字节数对齐的独占、原子、acquire-release 访存（sidecar 里 mem_class 是 exclusive / atomic / acq_rel 的模板）：带 FEAT_LSE2 的 CPU 上按规范不报对齐故障，指令照常执行完；没有 LSE2 的 CPU 报对齐故障（SIGBUS / BUS_ADRALN），寄存器和沙箱都不动。有 LSE2 一侧执行完的结果这里不另写预期（各指令改的寄存器和内存不一样），由这一侧的机器之间结果逐字节相同来保证 | 规范 shared_pseudocode.xml 的 AArch64.UnalignedAccessFaults()：accdesc.exclusive \|\| accdesc.atomicop 时返回 !IsFeatureImplemented(FEAT_LSE2) \|\| !AllInSCAGranule(address, size)；acqsc、acqpc、relsc 时看 SCTLR_ELx().nAA 与 16 字节块。各机的取值不手写：probe/derive_features.py 按规则表 probe/feat_rules.json 从探针读到的 ID_AA64MMFR2_EL1.AT 离线推导（规范定义式 UInt(ID_AA64MMFR2_EL1.AT) >= 1，Linux 的 HWCAP2_USCAT 是同一个条件），记在 machines/hardware_profiles.json 各机条目的 behavior_traits 里；哪台机器在哪一侧见对拍报告的“行为特性”一节。实测（2026-12-21、2026-12-24，故障用例 14、15、16、18、19）：有 LSE2 的一侧照常执行、同侧的结果逐字节相同，没有 LSE2 的一侧报 SIGBUS；同一个模拟器换成没有 LSE2 的 CPU 型号后也报 SIGBUS | 0 |
| qemu-stxr-unaligned | machine_exception | known_bug | qemu <= 9.2.1 | 助记符 STXR；地址没按访问字节数对齐 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；其余机器：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节，只适用于没有 FEAT_LSE2的机器 | 即使 CPU 型号与真机相同（没有 FEAT_LSE2），QEMU 对非对齐的 STXR 也不报对齐故障（对 LDXR 会报），是 QEMU 自身的不一致。QEMU 用 -cpu max 时这类用例已经由 unaligned-atomic-by-lse2 解释，这条只在 QEMU 换成没有 LSE2 的型号时用得上；“其余机器”一侧限定为没有 FEAT_LSE2 的机器，有 LSE2 的机器报对齐故障不能由这条解释 | 同上 AArch64.UnalignedAccessFaults()：没有 FEAT_LSE2 时独占访问只要不对齐就报对齐故障。实测（2026-12-21、2026-12-24，故障用例 16、17）：-cpu cortex-a76 下非对齐 LDXR 与真机一致，非对齐 STXR 仍然照常执行 | 0 |
| qemu-strq-page-straddle-partial | machine_exception | pending_spec | qemu <= 9.2.1 | 助记符 STR；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 8 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 写跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），寄存器也都不变，但 QEMU 把前半截 8 字节写了，七台真机一个字节都不动。规范把这种访问拆成先后两次 64 位访问，字面顺序与 QEMU 一致；真机的行为是否为规范所允许，XML 里没有找到明文，待查（README 第 12 节） | 规范 shared_pseudocode.xml 的 AArch64.Mem[]：accdesc.acctype == AccessType_ASIMD && bytes == 16 && IsAlignedSize(address, 8) 时，先 AArch64_MemSingle{64}(address) 再 AArch64_MemSingle{64}(highaddress)，注释为 128-bit SIMD&FP stores are treated as a pair of 64-bit single-copy atomic accesses。实测（2026-12-21，故障用例 8；2026-12-24 cortex-a720-9247 与其余六台相同）：str q0, [x20] 在 QEMU 里改了 8 字节、真机 0 字节 | 0 |
| qemu-ld1-page-straddle-partial | machine_exception | pending_spec | qemu <= 9.2.1 | 助记符 LD1；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，只有 v0 可能变，沙箱改动 0 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 读跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），沙箱也都不变，但 QEMU 把前半截读了进来（v0 的低 64 位被改写），七台真机的 v0 不变。同上一条的待查项 | 同上 AArch64.Mem[] 把 128 位 SIMD&FP 访问拆成先后两次 64 位访问。实测（2026-12-21，故障用例 10；2026-12-24 cortex-a720-9247 与其余六台相同）：ld1 { v0.16b }, [x20] 在 QEMU 里 v0 的低 64 位被改写、真机不变 | 0 |

被白名单解释的分歧 36 条，下面列出前 20 条：

| case | 指令 | 各组的机器（所在一侧） | 用到的条目 | 两侧不同的字段 |
|---|---|---|---|---|
| 0 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 1 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 2 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 3 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 4 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 5 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 6 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 7 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 8 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 9 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 10 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 11 | udf #0 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 12 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 13 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 14 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 15 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 16 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 17 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 18 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |
| 19 | udf #16385 | cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、zgc-9079（其余机器，8 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 0 条（负向用例，以及模板库里没有的指令）。

## 无法对拍的用例

0 条。
