# 差异回放报告：r0020_b_ea0a20ce

- 用例目录：`cross_campaigns/m2_chain_3b2/batches/r0020_b_ea0a20ce`；回放目录：`cross_campaigns/m2_chain_3b2/diffs/r0020_b_ea0a20ce`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 8 台：zgc-9079、kunpeng920、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| zgc-9079 | ok | 0.017 | 2318 | - |
| kunpeng920 | ok | 0.024 | 1660 | - |
| firefly-9057 | ok | 0.034 | 1178 | - |
| firefly-9067 | ok | 0.056 | 711 | - |
| firefly-9078 | ok | 0.029 | 1381 | - |
| cortex-a720-9247 | ok | 0.033 | 1225 | - |
| cortex-a520-9247 | ok | 0.056 | 711 | - |
| qemu-aarch64 | ok | 0.073 | 548 | - |

## 结论

回放 8 条用例：DETERMINISTIC 8 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 9512：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 7936756627211061407；env_profile = int_edge；env_idx = 0；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 460295f5 | 460295f5 460295f5 460295f5 460295f5 460295f5 | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | 284b43e9 | 284b43e9 284b43e9 284b43e9 284b43e9 284b43e9 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0x000000007FFFFFFE） | 0x7FFFFFFFFFFFFFFF | 0x0000000000000000 |
| v3（执行前 EBD99270C8DA65344EC62308C13444D5） | 45A1ACB8CF82240EFBF73EED69336223 | 1FC272D3AD4C8DB20EABACC591EB02C2 |
| v29（执行前 0B1F44098DF63DDA224DF81C44A4CE90） | 25DF39E46830FA0953B7B1636C8BDE36 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0x8D2A8752A120057C | 0xA8814BEEBE489193 |
| mem_changed_bytes | 0x000000000000001A | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 2 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x7df8 | 2F | 30 |
| 沙箱 + 0x7dff | 65 | E5 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = int_edge、env_idx = 0；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  0000000000000100  字面量池：init_x[16]
        20000FF8  FFFFFFFFFFFFFFFF  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xFF8432B472E3485F 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x000000007FFFFFFE → 0x7FFFFFFFFFFFFFFF
        x21   0x0000000080000000 → 0x0000000000000000
        x22   0x0000000080000001 → 0x00000000665E5298
        x25   0xFFFFFFFF00000000 → 0xE5A93B708B7F2430
        x29   0x8000000000000001 → 0x7FFFFFFFFFFFFFFF
        v3    EBD99270C8DA65344EC62308C13444D5
            → 45A1ACB8CF82240EFBF73EED69336223
        v9    20F9369564D885BF1F0D4C0873DCE147
            → 00000000000000000000000040880000
        v29   0B1F44098DF63DDA224DF81C44A4CE90
            → 25DF39E46830FA0953B7B1636C8BDE36
        NZCV      N=0 Z=1 C=0 V=0 → N=1 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 26 字节；执行后整块沙箱的哈希 0x8D2A8752A120057C
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x7df8  长 8 字节
            执行前 30247F8B703BA9E5
            执行后 2F247F8B703BA965   变了
          沙箱 + 0x8000  长 24 字节
            执行前 3544831E2C8E5912E3972F693F918779
            执行后 47E1DC73084C0D1F6B6C9E093117A724   变了
            执行前 1E06E5CEBF9EE31B
            执行后 F88891AE10060B9C   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = int_edge、env_idx = 0；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  0000000000000100  字面量池：init_x[16]
        20000FF8  FFFFFFFFFFFFFFFF  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xFF8432B472E3485F 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x000000007FFFFFFE → 0x0000000000000000
        x21   0x0000000080000000 → 0x0000000000000000
        x22   0x0000000080000001 → 0x00000000665E5298
        x25   0xFFFFFFFF00000000 → 0xE5A93B708B7F2430
        x29   0x8000000000000001 → 0x7FFFFFFFFFFFFFFF
        v3    EBD99270C8DA65344EC62308C13444D5
            → 1FC272D3AD4C8DB20EABACC591EB02C2
        v9    20F9369564D885BF1F0D4C0873DCE147
            → 00000000000000000000000040880000
        v29   0B1F44098DF63DDA224DF81C44A4CE90
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=1 C=0 V=0 → N=1 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xA8814BEEBE489193
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 3544831E2C8E5912E3972F693F918779
            执行后 47E1DC73084C0D1F6B6C9E093117A724   变了
            执行前 1E06E5CEBF9EE31B
            执行后 F88891AE10060B9C   变了

---

## case 9513：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 10030420094582831708；env_profile = fp_edge；env_idx = 1；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 9ee1d67d | 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d 9ee1d67d | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | 89aa77fa | 89aa77fa 89aa77fa 89aa77fa 89aa77fa 89aa77fa | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0x48BEFE46CB4E2430） | 0x00001BAAAAA00000 | 0x0000000000000000 |
| v3（执行前 D57DE49F30BC15E3C2B3B67BF4FDF12D） | AD7042B453B13FA4258BDA183B4BF326 | 2D7042B33AA140DFE6DE66E4C0D30226 |
| v29（执行前 7FF80000000000017FF8000000000000） | 80000000FFFFFFFEFFFFFFFF55DD5555 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0xB1C86E23DDD59F0E | 0xAFEE8DE1833F90A3 |
| mem_changed_bytes | 0x000000000000001D | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 5 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x7dfa | 40 | A0 |
| 沙箱 + 0x7dfb | 99 | EE |
| 沙箱 + 0x7dfc | 91 | E6 |
| 沙箱 + 0x7dfd | 12 | F6 |
| 沙箱 + 0x7dfe | A4 | A3 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fp_edge、env_idx = 1；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x00001BAAAAA00000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → AD7042B453B13FA4258BDA183B4BF326
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → 80000000FFFFFFFEFFFFFFFF55DD5555
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 29 字节；执行后整块沙箱的哈希 0xB1C86E23DDD59F0E
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x7dfa  长 5 字节
            执行前 A0EEE6F6A3
            执行后 40999112A4   变了
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 1
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fp_edge、env_idx = 1；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x0000000000000000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → 2D7042B33AA140DFE6DE66E4C0D30226
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xAFEE8DE1833F90A3
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

---

## case 9514：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 5636845681283394417；env_profile = fpcr_rmode；env_idx = 2；fpcr = 0x02800000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 194655b3 | 194655b3 194655b3 194655b3 194655b3 194655b3 | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | d680e1a6 | d680e1a6 d680e1a6 d680e1a6 d680e1a6 d680e1a6 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0x48BEFE46CB4E2430） | 0x00001BAAAAA00000 | 0x0000000000000000 |
| v3（执行前 D57DE49F30BC15E3C2B3B67BF4FDF12D） | AD7042B453B13FA4258BDA183B4BF326 | 2D7042B33AA140DFE6DE66E4C0D30226 |
| v29（执行前 7FF80000000000017FF8000000000000） | 80000000FFFFFFFEFFFFFFFF55DD5555 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0xB1C86E23DDD59F0E | 0xAFEE8DE1833F90A3 |
| mem_changed_bytes | 0x000000000000001D | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 5 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x7dfa | 40 | A0 |
| 沙箱 + 0x7dfb | 99 | EE |
| 沙箱 + 0x7dfc | 91 | E6 |
| 沙箱 + 0x7dfd | 12 | F6 |
| 沙箱 + 0x7dfe | A4 | A3 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 2
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fpcr_rmode、env_idx = 2；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x00001BAAAAA00000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → AD7042B453B13FA4258BDA183B4BF326
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → 80000000FFFFFFFEFFFFFFFF55DD5555
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 29 字节；执行后整块沙箱的哈希 0xB1C86E23DDD59F0E
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x7dfa  长 5 字节
            执行前 A0EEE6F6A3
            执行后 40999112A4   变了
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 2
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fpcr_rmode、env_idx = 2；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02800000（置位：DN；舍入方式：向负无穷舍入）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x0000000000000000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → 2D7042B33AA140DFE6DE66E4C0D30226
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xAFEE8DE1833F90A3
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

---

## case 9515：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 1979300069545590249；env_profile = fpcr_fz；env_idx = 3；fpcr = 0x02080000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | d257318a | d257318a d257318a d257318a d257318a d257318a | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | be249515 | be249515 be249515 be249515 be249515 be249515 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0x48BEFE46CB4E2430） | 0x00001BAAAAA00000 | 0x0000000000000000 |
| v3（执行前 D57DE49F30BC15E3C2B3B67BF4FDF12D） | AD7042B453B13FA4258BDA183B4BF326 | 2D7042B33AA140DFE6DE66E4C0D30226 |
| v29（执行前 7FF80000000000017FF8000000000000） | 80000000FFFFFFFEFFFFFFFF55DD5555 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0xB1C86E23DDD59F0E | 0xAFEE8DE1833F90A3 |
| mem_changed_bytes | 0x000000000000001D | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 5 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x7dfa | 40 | A0 |
| 沙箱 + 0x7dfb | 99 | EE |
| 沙箱 + 0x7dfc | 91 | E6 |
| 沙箱 + 0x7dfd | 12 | F6 |
| 沙箱 + 0x7dfe | A4 | A3 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 3
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fpcr_fz、env_idx = 3；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02080000（置位：DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x00001BAAAAA00000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → AD7042B453B13FA4258BDA183B4BF326
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → 80000000FFFFFFFEFFFFFFFF55DD5555
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 29 字节；执行后整块沙箱的哈希 0xB1C86E23DDD59F0E
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x7dfa  长 5 字节
            执行前 A0EEE6F6A3
            执行后 40999112A4   变了
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 3
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = fpcr_fz、env_idx = 3；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  21AFC1F37418340C  字面量池：init_x[16]
        20000FF8  8CF3CCCCC5FE808B  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02080000（置位：DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x73FE59563D60838E 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008000 → 0x0000000010008018
        x11   0x0000000010008037 → 0x0000000010008000
        x20   0x48BEFE46CB4E2430 → 0x0000000000000000
        x21   0xE2FA1A9C7EFEB47F → 0x0000000000000000
        x22   0x9D7A6D84570D0D3F → 0x0000000068D282E0
        x25   0xB85D851AC8C1CDD6 → 0x3CA3F6E6EEA02D15
        x29   0xB2E85D1F8B7FB33C → 0x0000000000000000
        v3    D57DE49F30BC15E3C2B3B67BF4FDF12D
            → 2D7042B33AA140DFE6DE66E4C0D30226
        v9    FC00FBFFF800BC009E00840080017FFF
            → 00000000000000000000000040880000
        v29   7FF80000000000017FF8000000000000
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=1 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xAFEE8DE1833F90A3
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 41FFFE0B173539627ED3F7C4780B5AD2
            执行后 FF7F01800084009EDD576D180F4C3698   变了
            执行前 DB80AC0F874D3754
            执行后 000080800000C09F   变了

---

## case 9516：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 6218497018121659806；env_profile = boundary_nzcv；env_idx = 4；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 3b82bb31 | 3b82bb31 3b82bb31 3b82bb31 3b82bb31 3b82bb31 | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | 62a59e65 | 62a59e65 62a59e65 62a59e65 62a59e65 62a59e65 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0xFFFFFFFFFFFFFFFF） | 0x00001BAAAAA00000 | 0x0000000000000000 |
| v3（执行前 800000017FFFFFFF7FC000017FC00000） | 8C9BA2E85D5D3462AF53640FFA719C62 | 8C9BA2E85D5D346259FE0EB92A693FB6 |
| v29（执行前 0000000000000000AAAAAAAAAAAAAAAA） | FFFFFFFFFFFFFFFF5555555555DD5555 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0x4CB26DA4AECC1C35 | 0x4F27F8155E6233EB |
| mem_changed_bytes | 0x000000000000001C | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 4 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x3e2a | 1A | 7A |
| 沙箱 + 0x3e2b | 49 | 9E |
| 沙箱 + 0x3e2c | 5B | B0 |
| 沙箱 + 0x3e2d | 57 | 3B |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 4
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = boundary_nzcv、env_idx = 4；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  7FFFFFFFFFFFFFFF  字面量池：init_x[16]
        20000FF8  0000000000000002  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x5319B3FA2C247D36 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010004040 → 0x0000000010004058
        x11   0x0000000010004077 → 0x0000000010004040
        x20   0xFFFFFFFFFFFFFFFF → 0x00001BAAAAA00000
        x21   0xFFFFFFFFFFFFFFFE → 0x0000000000000000
        x22   0x5555555555555555 → 0x00000000DEBB20E3
        x25   0x4000000000000000 → 0x44823BB09E7A7654
        x29   0x0000000000000001 → 0x0000000000000000
        v3    800000017FFFFFFF7FC000017FC00000
            → 8C9BA2E85D5D3462AF53640FFA719C62
        v9    7FFFFFFFFFFFFFFF0000000000000001
            → 00000000000000000000000040880000
        v29   0000000000000000AAAAAAAAAAAAAAAA
            → FFFFFFFFFFFFFFFF5555555555DD5555
        NZCV      N=1 Z=1 C=0 V=1 → N=0 Z=0 C=1 V=1   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 28 字节；执行后整块沙箱的哈希 0x4CB26DA4AECC1C35
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x3e2a  长 4 字节
            执行前 7A9EB03B
            执行后 1A495B57   变了
          沙箱 + 0x4040  长 24 字节
            执行前 09B4D00F59F3280DD729AB8F6E2FAA23
            执行后 0100000000000000000000000000E0FF   变了
            执行前 36C62450F1DCCD93
            执行后 FFFF7FFF000080FF   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 4
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = boundary_nzcv、env_idx = 4；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  7FFFFFFFFFFFFFFF  字面量池：init_x[16]
        20000FF8  0000000000000002  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000D  N=1 Z=1 C=0 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0x5319B3FA2C247D36 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010004040 → 0x0000000010004058
        x11   0x0000000010004077 → 0x0000000010004040
        x20   0xFFFFFFFFFFFFFFFF → 0x0000000000000000
        x21   0xFFFFFFFFFFFFFFFE → 0x0000000000000000
        x22   0x5555555555555555 → 0x00000000DEBB20E3
        x25   0x4000000000000000 → 0x44823BB09E7A7654
        x29   0x0000000000000001 → 0x0000000000000000
        v3    800000017FFFFFFF7FC000017FC00000
            → 8C9BA2E85D5D346259FE0EB92A693FB6
        v9    7FFFFFFFFFFFFFFF0000000000000001
            → 00000000000000000000000040880000
        v29   0000000000000000AAAAAAAAAAAAAAAA
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=1 Z=1 C=0 V=1 → N=0 Z=0 C=1 V=1   变了
        FPSR      置位：无 → 置位：IOC、IXC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0x4F27F8155E6233EB
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x4040  长 24 字节
            执行前 09B4D00F59F3280DD729AB8F6E2FAA23
            执行后 0100000000000000000000000000E0FF   变了
            执行前 36C62450F1DCCD93
            执行后 FFFF7FFF000080FF   变了

---

## case 9517：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 13905442648518670063；env_profile = random_5；env_idx = 5；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | ab2d1761 | ab2d1761 ab2d1761 ab2d1761 ab2d1761 ab2d1761 | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | fee3f4b1 | fee3f4b1 fee3f4b1 fee3f4b1 fee3f4b1 fee3f4b1 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0x6A7BE7D832535FA0） | 0x7FFFFFFFFFFFFFFF | 0x0000000000000000 |
| v3（执行前 6FAD58843648B2B8E53ADFF98C4E5EAC） | 46DD64DB823A1AA6B9AC5C3F61F20C0F | 3AFC11028F648312B13F335D8F3C83D7 |
| v29（执行前 58693154E1686871148A0360AE199B39） | 0BE153D8D8980223CAD73D786BCC2D2F | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0xCA1D1A18A2C4AF01 | 0xDC9220AA63E013D8 |
| mem_changed_bytes | 0x000000000000001A | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 2 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0xd428 | C8 | C9 |
| 沙箱 + 0xd42f | 16 | 96 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_5、env_idx = 5；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  AD0998DB0173921C  字面量池：init_x[16]
        20000FF8  6CB0F7F57363B582  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xCC2D98F3050CCFA4 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x000000001000D630 → 0x000000001000D648
        x11   0x000000001000D667 → 0x000000001000D630
        x20   0x6A7BE7D832535FA0 → 0x7FFFFFFFFFFFFFFF
        x21   0x41AA700085BF1765 → 0x0000000080000000
        x22   0x421823C72F67E1C3 → 0x000000003DD756D5
        x25   0xAC4FE31581B7D4E5 → 0x9606C03B50074DC9
        x29   0x581CB1CDCA5B7C60 → 0x7FFFFFFFFFFFFFFF
        v3    6FAD58843648B2B8E53ADFF98C4E5EAC
            → 46DD64DB823A1AA6B9AC5C3F61F20C0F
        v9    1D90B74EB9C5DA74BA6D8B8B5F4FBED0
            → 00000000000000000000000040880000
        v29   58693154E1686871148A0360AE199B39
            → 0BE153D8D8980223CAD73D786BCC2D2F
        NZCV      N=0 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 26 字节；执行后整块沙箱的哈希 0xCA1D1A18A2C4AF01
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0xd428  长 8 字节
            执行前 C94D07503BC00696
            执行后 C84D07503BC00616   变了
          沙箱 + 0xd630  长 24 字节
            执行前 4D5650F8A14FC7D50588EB363609AC4D
            执行后 D0BE4F5F8B8B6DBA58DE85D465F2A10F   变了
            执行前 3B716AD17FA0EBED
            执行后 DCF136A78BCFA2B0   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 5
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_5、env_idx = 5；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  AD0998DB0173921C  字面量池：init_x[16]
        20000FF8  6CB0F7F57363B582  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xCC2D98F3050CCFA4 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x000000001000D630 → 0x000000001000D648
        x11   0x000000001000D667 → 0x000000001000D630
        x20   0x6A7BE7D832535FA0 → 0x0000000000000000
        x21   0x41AA700085BF1765 → 0x0000000080000000
        x22   0x421823C72F67E1C3 → 0x000000003DD756D5
        x25   0xAC4FE31581B7D4E5 → 0x9606C03B50074DC9
        x29   0x581CB1CDCA5B7C60 → 0x7FFFFFFFFFFFFFFF
        v3    6FAD58843648B2B8E53ADFF98C4E5EAC
            → 3AFC11028F648312B13F335D8F3C83D7
        v9    1D90B74EB9C5DA74BA6D8B8B5F4FBED0
            → 00000000000000000000000040880000
        v29   58693154E1686871148A0360AE199B39
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xDC9220AA63E013D8
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0xd630  长 24 字节
            执行前 4D5650F8A14FC7D50588EB363609AC4D
            执行后 D0BE4F5F8B8B6DBA58DE85D465F2A10F   变了
            执行前 3B716AD17FA0EBED
            执行后 DCF136A78BCFA2B0   变了

---

## case 9518：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 2791047033019287189；env_profile = random_6；env_idx = 6；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 95a48664 | 95a48664 95a48664 95a48664 95a48664 95a48664 | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | 3fba7e46 | 3fba7e46 3fba7e46 3fba7e46 3fba7e46 3fba7e46 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0xF852B5B4A9879EE3） | 0x0000013A47D20000 | 0x0000000000000000 |
| v3（执行前 DA4A18B48550C6E8D8F581572DB9A9FB） | C67C1F7EC5222B1C4EFF55C3A89BE4DC | 5EA66820791E3F13EE7F141B11D0AD14 |
| v29（执行前 B9F4B70E8E3D62ACCBC4F99A4A203426） | 67D5B75D67B2E8A96F698E8C539D23E9 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0xED8169DB08FA1940 | 0xE1367618BCDBABDB |
| mem_changed_bytes | 0x000000000000001C | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 4 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x66fa | 6C | 9A |
| 沙箱 + 0x66fb | 99 | 51 |
| 沙箱 + 0x66fc | A0 | 66 |
| 沙箱 + 0x66fd | 11 | 10 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 6
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_6、env_idx = 6；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  9BAEB31D43376EF9  字面量池：init_x[16]
        20000FF8  83E313755936EFC0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xED0471FEE37F66B0 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010006900 → 0x0000000010006918
        x11   0x0000000010006937 → 0x0000000010006900
        x20   0xF852B5B4A9879EE3 → 0x0000013A47D20000
        x21   0xCDCC6A4B7513B06D → 0x0000000080000000
        x22   0xABB8AAF29B6263EB → 0x000000004DCC5427
        x25   0x2365D9BCD9213714 → 0x8D8B1066519AC154
        x29   0xEE863A3C1C121283 → 0x8000000000000000
        v3    DA4A18B48550C6E8D8F581572DB9A9FB
            → C67C1F7EC5222B1C4EFF55C3A89BE4DC
        v9    01DABF1674CE388A25F1DC4BF302D197
            → 00000000000000000000000040880000
        v29   B9F4B70E8E3D62ACCBC4F99A4A203426
            → 67D5B75D67B2E8A96F698E8C539D23E9
        NZCV      N=0 Z=1 C=0 V=0 → N=0 Z=0 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 28 字节；执行后整块沙箱的哈希 0xED8169DB08FA1940
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x66fa  长 4 字节
            执行前 9A516610
            执行后 6C99A011   变了
          沙箱 + 0x6900  长 24 字节
            执行前 F9F8C56FC076C6A3DD79031E9B7FA9AC
            执行后 97D102F34BDCF125388C9DD7242D2A19   变了
            执行前 74E7782F3958796F
            执行后 C21DD2E6F7F11A79   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 6
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_6、env_idx = 6；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  9BAEB31D43376EF9  字面量池：init_x[16]
        20000FF8  83E313755936EFC0  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xED0471FEE37F66B0 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010006900 → 0x0000000010006918
        x11   0x0000000010006937 → 0x0000000010006900
        x20   0xF852B5B4A9879EE3 → 0x0000000000000000
        x21   0xCDCC6A4B7513B06D → 0x0000000080000000
        x22   0xABB8AAF29B6263EB → 0x000000004DCC5427
        x25   0x2365D9BCD9213714 → 0x8D8B1066519AC154
        x29   0xEE863A3C1C121283 → 0x8000000000000000
        v3    DA4A18B48550C6E8D8F581572DB9A9FB
            → 5EA66820791E3F13EE7F141B11D0AD14
        v9    01DABF1674CE388A25F1DC4BF302D197
            → 00000000000000000000000040880000
        v29   B9F4B70E8E3D62ACCBC4F99A4A203426
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=1 C=0 V=0 → N=0 Z=0 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0xE1367618BCDBABDB
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x6900  长 24 字节
            执行前 F9F8C56FC076C6A3DD79031E9B7FA9AC
            执行后 97D102F34BDCF125388C9DD7242D2A19   变了
            执行前 74E7782F3958796F
            执行后 C21DD2E6F7F11A79   变了

---

## case 9519：`st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]`

编码 `0x0C9F6C29`，模板 `A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop`，所需特性：无。风险标签：无。
环境：batch_id = r0020_b_ea0a20ce；bucket_id = b_ea0a20ce；seed = 8497816556953861358；env_profile = random_7；env_idx = 7；fpcr = 0x02000000；seq_id = 62749；mode = general_dep；insn_count = 16；anchor_indices = [14, 15]；contains_kp920_watch = False。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| zgc-9079 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| kunpeng920 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| firefly-9057 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| firefly-9067 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| cortex-a520-9247 | 10efdf8c | 10efdf8c 10efdf8c 10efdf8c 10efdf8c 10efdf8c | 是 | 是 | 1 | 正常结束 |
| qemu-aarch64 | a09a85d9 | a09a85d9 a09a85d9 a09a85d9 a09a85d9 a09a85d9 | 是 | 是 | 2 | 正常结束 |

组 1（zgc-9079）与组 2（qemu-aarch64）第 1 遍结果不同的字段：

| 字段 | zgc-9079 | qemu-aarch64 |
|---|---|---|
| x20（执行前 0xB8A6140C07A7B7C0） | 0x7FFFFFFFFFFFFFFF | 0x0000000000000000 |
| v3（执行前 EC55B9C6D5964C130EF3CA0A998844C0） | 7211D398DEBAB69664ECBB07609E82BD | 6F4BD37E77ACEA3801546F4048051A13 |
| v29（执行前 63EC4A254995DF22C44A4788EB535D7D） | 02C600196D4D7BCE9B3B231967FF9EB0 | FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF |
| out_mem_hash | 0x9C62CC7FED6374BD | 0x489D64C41437F536 |
| mem_changed_bytes | 0x000000000000001A | 0x0000000000000018 |

执行后沙箱内存逐字节不同的地方（偏移相对沙箱起点；共 2 处）：

| 沙箱内偏移 | zgc-9079 执行后 | qemu-aarch64 执行后 |
|---|---|---|
| 沙箱 + 0x8988 | 4B | 4C |
| 沙箱 + 0x898f | 42 | C2 |

用例视图（组 1 的 zgc-9079，第 1 遍）：

    ==============================================================================
    用例 7
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_7、env_idx = 7；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  58324C7289EB8D5B  字面量池：init_x[16]
        20000FF8  FC90320DC3952688  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xF4E85BB564F80ADF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008B90 → 0x0000000010008BA8
        x11   0x0000000010008BC7 → 0x0000000010008B90
        x20   0xB8A6140C07A7B7C0 → 0x7FFFFFFFFFFFFFFF
        x21   0x2FA63E58FEA8DC82 → 0x0000000080000000
        x22   0x454104A507F9726B → 0x000000006893D191
        x25   0x0C1832A03E780AC1 → 0xC2A36DB26099B14C
        x29   0x492B45E90680BF9C → 0x7FFFFFFFFFFFFFFF
        v3    EC55B9C6D5964C130EF3CA0A998844C0
            → 7211D398DEBAB69664ECBB07609E82BD
        v9    F0343752C1AE22DAF85E7ECA5F57BDAF
            → 00000000000000000000000040880000
        v29   63EC4A254995DF22C44A4788EB535D7D
            → 02C600196D4D7BCE9B3B231967FF9EB0
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 26 字节；执行后整块沙箱的哈希 0x9C62CC7FED6374BD
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8988  长 8 字节
            执行前 4CB19960B26DA3C2
            执行后 4BB19960B26DA342   变了
          沙箱 + 0x8b90  长 24 字节
            执行前 793643D972D7AE5F961BFFDFE76D2F5C
            执行后 AFBD575FCA7E5EF84679DD2263CE1A5B   变了
            执行前 2A030DCB66BDBF95
            执行后 901C5D532DB11A23   变了

用例视图（组 2 的 qemu-aarch64，第 1 遍）：

    ==============================================================================
    用例 7
    ------------------------------------------------------------------------------
    指令      st1 { v9.1d, v10.1d, v11.1d }, [x1], #24 ; ldrsh x29, [x11, #-55]! ; fcvtzs w21, s1 ; fcvtau w29, s19 ; fcmp h11, #0.0 ; fcvtzs x29, s9 ; prfm pldl1keep, [x26, #520] ; fmov s9, #4.25000000 ; fcmge v29.4h, v9.4h, v13.4h ; movi v29.16b, #255 ; ldurb w20, [x0, #255] ; bit v29.16b, v9.16b, v1.16b ; crc32w w22, w20, w17 ; fcvtas x20, s29 ; sha256h2 q3, q29, v1.4s ; ldadda x20, x25, [x26]
    编码      0x0C9F6C29
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 62749、env_profile = random_7、env_idx = 7；模板 A64/ldst/asisdlsep/ST1_asisdlsep_I3_i3 ; A64/ldst/ldst_immpre/LDRSH_64_ldst_immpre ; A64/simd_dp/float2int/FCVTZS_32S_float2int ; A64/simd_dp/float2int/FCVTAU_32S_float2int ; A64/simd_dp/floatcmp/FCMP_HZ_floatcmp ; A64/simd_dp/float2int/FCVTZS_64S_float2int ; A64/ldst/ldst_pos/PRFM_P_ldst_pos ; A64/simd_dp/floatimm/FMOV_S_floatimm ; A64/simd_dp/asimdsamefp16/FCMGE_asimdsamefp16_only ; A64/simd_dp/asimdimm/MOVI_asimdimm_N_b ; A64/ldst/ldst_unscaled/LDURB_32_ldst_unscaled ; A64/simd_dp/asimdsame/BIT_asimdsame_only ; A64/dpreg/dp_2src/CRC32W_32C_dp_2src ; A64/simd_dp/float2int/FCVTAS_64S_float2int ; A64/simd_dp/cryptosha3/SHA256H2_QQV_cryptosha3 ; A64/ldst/memop/LDADDA_64_memop；所需特性：无
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0C9F6C29  st1	{ v9.1d, v10.1d, v11.1d }, [x1], #24  ← 第 1 步
        2000000C  789C9D7D  ldrsh	x29, [x11, #-55]!  ← 第 2 步
        20000010  1E380035  fcvtzs	w21, s1  ← 第 3 步
        20000014  1E25027D  fcvtau	w29, s19  ← 第 4 步
        20000018  1EE02168  fcmp	h11, #0.0  ← 第 5 步
        2000001C  9E38013D  fcvtzs	x29, s9  ← 第 6 步
        20000020  F9810740  prfm	pldl1keep, [x26, #520]  ← 第 7 步
        20000024  1E223009  fmov	s9, #4.25000000  ← 第 8 步
        20000028  2E4D253D  fcmge	v29.4h, v9.4h, v13.4h  ← 第 9 步
        2000002C  4F07E7FD  movi	v29.16b, #255  ← 第 10 步
        20000030  384FF014  ldurb	w20, [x0, #255]  ← 第 11 步
        20000034  6EA11D3D  bit	v29.16b, v9.16b, v1.16b  ← 第 12 步
        20000038  1AD14A96  crc32w	w22, w20, w17  ← 第 13 步
        2000003C  9E2403B4  fcvtas	x20, s29  ← 第 14 步
        20000040  5E0153A3  sha256h2	q3, q29, v1.4s  ← 第 15 步（锚点）
        20000044  F8B40359  ldadda	x20, x25, [x26]  ← 第 16 步（锚点）
        20000048  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  58324C7289EB8D5B  字面量池：init_x[16]
        20000FF8  FC90320DC3952688  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        （这条用例没有登记操作数寄存器）
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000000  N=0 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xF4E85BB564F80ADF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 没有）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 64。测试指令执行完，PC 停在收尾的 BRK #0 上
        x1    0x0000000010008B90 → 0x0000000010008BA8
        x11   0x0000000010008BC7 → 0x0000000010008B90
        x20   0xB8A6140C07A7B7C0 → 0x0000000000000000
        x21   0x2FA63E58FEA8DC82 → 0x0000000080000000
        x22   0x454104A507F9726B → 0x000000006893D191
        x25   0x0C1832A03E780AC1 → 0xC2A36DB26099B14C
        x29   0x492B45E90680BF9C → 0x7FFFFFFFFFFFFFFF
        v3    EC55B9C6D5964C130EF3CA0A998844C0
            → 6F4BD37E77ACEA3801546F4048051A13
        v9    F0343752C1AE22DAF85E7ECA5F57BDAF
            → 00000000000000000000000040880000
        v29   63EC4A254995DF22C44A4788EB535D7D
            → FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        NZCV      N=0 Z=0 C=0 V=0 → N=0 Z=0 C=1 V=0   变了
        FPSR      置位：无 → 置位：IOC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0x489D64C41437F536
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8b90  长 24 字节
            执行前 793643D972D7AE5F961BFFDFE76D2F5C
            执行后 AFBD575FCA7E5EF84679DD2263CE1A5B   变了
            执行前 2A030DCB66BDBF95
            执行后 901C5D532DB11A23   变了


## 各机器运行记录

- `zgc-9079`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-3；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 17253077
- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 24090343
- `firefly-9057`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-6,9-127；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 33941509
- `firefly-9067`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-95；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 56275984
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 28973849
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 32642944
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 56285661
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in cross_campaigns/m2_chain_3b2/diffs/r0020_b_ea0a20ce/mini_cases.bin --out cross_campaigns/m2_chain_3b2/diffs/r0020_b_ea0a20ce/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 8 条用例：SIGTRAP 8；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
