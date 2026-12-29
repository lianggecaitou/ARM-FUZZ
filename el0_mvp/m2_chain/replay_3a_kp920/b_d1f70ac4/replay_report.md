# 差异回放报告：b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3a/b_d1f70ac4`；回放目录：`m2_chain/replay_3a_kp920/b_d1f70ac4`
- 每台机器独立执行 5 遍（每次一个新进程），`--mem sparse`；参与机器 5 台：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64

| 机器 | 运行 | 执行耗时（秒） | 吞吐（条/秒） | 问题 |
|---|---|---|---|---|
| kunpeng920 | ok | 0.012 | 403 | - |
| firefly-9078 | ok | 0.012 | 431 | - |
| cortex-a720-9247 | ok | 0.023 | 222 | - |
| cortex-a520-9247 | ok | 0.034 | 147 | - |
| qemu-aarch64 | ok | 0.059 | 85 | - |

## 结论

回放 1 条用例：DETERMINISTIC 1 条。

所有机器 5 遍结果都逐字节相同，并且与原始对拍的结果逐字节相同。

---

## case 19：`st3 { v18.d, v19.d, v20.d }[0], [x13], x15 ; fmlal v18.4s, v10.4h, v13.h[2] ; frintp d18, d10 ; ucvtf h27, xzr ; fmaxnm h10, h27, h19 ; ld2 { v6.h, v7.h }[4], [x24], x15 ; stur b28, [x26, #2] ; fcvtzs d30, d10, #64 ; fcvtpu h1, h6 ; ld2 { v13.b, v14.b }[8], [x26] ; cls x4, x17 ; fmax v13.8h, v1.8h, v30.8h ; frintn h26, h1 ; fjcvtzs w17, d1`

编码 `0x0D8FA5B2`，模板 `A64/ldst/asisdlsop/ST3_asisdlsop_DX3_r3d ; A64/simd_dp/asimdelem/FMLAL_asimdelem_LH ; A64/simd_dp/floatdp1/FRINTP_D_floatdp1 ; A64/simd_dp/float2int/UCVTF_H64_float2int ; A64/simd_dp/floatdp2/FMAXNM_H_floatdp2 ; A64/ldst/asisdlsop/LD2_asisdlsop_HX2_r2h ; A64/ldst/ldst_unscaled/STUR_B_ldst_unscaled ; A64/simd_dp/asisdshf/FCVTZS_asisdshf_C ; A64/simd_dp/asisdmiscfp16/FCVTPU_asisdmiscfp16_R ; A64/ldst/asisdlso/LD2_asisdlso_B2_2b ; A64/dpreg/dp_1src/CLS_64_dp_1src ; A64/simd_dp/asimdsamefp16/FMAX_asimdsamefp16_only ; A64/simd_dp/floatdp1/FRINTN_H_floatdp1 ; A64/simd_dp/float2int/FJCVTZS_32D_float2int`，所需特性：FEAT_AdvSIMD、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT。风险标签：has_decode_undef、has_constrained_unpredictable。
环境：bucket_id = b_d1f70ac4；skeleton_word = 0x0D80A400；slot_type = boundary；skeleton_cursor = 0；seed = 15660785284504138893；class = None；recipe = None；env_profile = fpcr_fz；env_idx = 3；env_g = 0；data_kind = None；subtype = None；fpcr = 0x03080000；mem_base = OrderedDict({'x26': '0x0000000010007FFE', 'x11': '0xF4884FE4C053B87A'})；init_nzcv = 0x40000000；mem_seed = 0xAC7B15E80E4D4DEF；campaign_id = m2_chain_3a；seq_id = 2；mode = general_dep；insn_count = 14；anchor_indices = [1, 13]；contains_kp920_watch = True。

**结论：DETERMINISTIC（确定性分歧：每台机器各遍都稳定，各机之间每一遍都分成同样的几组）。**

| 机器 | 原始结果 | 各遍结果的签名 | 5 遍相同 | 与原始相同 | 回放分组 | 结束方式 |
|---|---|---|---|---|---|---|
| kunpeng920 | 39e9b74e | 39e9b74e 39e9b74e 39e9b74e 39e9b74e 39e9b74e | 是 | 是 | 1 | 正常结束 |
| firefly-9078 | 39e9b74e | 39e9b74e 39e9b74e 39e9b74e 39e9b74e 39e9b74e | 是 | 是 | 1 | 正常结束 |
| cortex-a720-9247 | 13786561 | 13786561 13786561 13786561 13786561 13786561 | 是 | 是 | 2 | 正常结束 |
| cortex-a520-9247 | 13786561 | 13786561 13786561 13786561 13786561 13786561 | 是 | 是 | 2 | 正常结束 |
| qemu-aarch64 | 13786561 | 13786561 13786561 13786561 13786561 13786561 | 是 | 是 | 2 | 正常结束 |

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
    指令      st3 { v18.d, v19.d, v20.d }[0], [x13], x15 ; fmlal v18.4s, v10.4h, v13.h[2] ; frintp d18, d10 ; ucvtf h27, xzr ; fmaxnm h10, h27, h19 ; ld2 { v6.h, v7.h }[4], [x24], x15 ; stur b28, [x26, #2] ; fcvtzs d30, d10, #64 ; fcvtpu h1, h6 ; ld2 { v13.b, v14.b }[8], [x26] ; cls x4, x17 ; fmax v13.8h, v1.8h, v30.8h ; frintn h26, h1 ; fjcvtzs w17, d1
    编码      0x0D8FA5B2
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 2、env_profile = fpcr_fz、env_idx = 3；模板 A64/ldst/asisdlsop/ST3_asisdlsop_DX3_r3d ; A64/simd_dp/asimdelem/FMLAL_asimdelem_LH ; A64/simd_dp/floatdp1/FRINTP_D_floatdp1 ; A64/simd_dp/float2int/UCVTF_H64_float2int ; A64/simd_dp/floatdp2/FMAXNM_H_floatdp2 ; A64/ldst/asisdlsop/LD2_asisdlsop_HX2_r2h ; A64/ldst/ldst_unscaled/STUR_B_ldst_unscaled ; A64/simd_dp/asisdshf/FCVTZS_asisdshf_C ; A64/simd_dp/asisdmiscfp16/FCVTPU_asisdmiscfp16_R ; A64/ldst/asisdlso/LD2_asisdlso_B2_2b ; A64/dpreg/dp_1src/CLS_64_dp_1src ; A64/simd_dp/asimdsamefp16/FMAX_asimdsamefp16_only ; A64/simd_dp/floatdp1/FRINTN_H_floatdp1 ; A64/simd_dp/float2int/FJCVTZS_32D_float2int；所需特性：FEAT_AdvSIMD、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0D8FA5B2  st3	{ v18.d, v19.d, v20.d }[0], [x13], x15  ← 第 1 步
        2000000C  4FAD0152  fmlal	v18.4s, v10.4h, v13.h[2]  ← 第 2 步（锚点）
        20000010  1E64C152  frintp	d18, d10  ← 第 3 步
        20000014  9EE303FB  ucvtf	h27, xzr  ← 第 4 步
        20000018  1EF36B6A  fmaxnm	h10, h27, h19  ← 第 5 步
        2000001C  4DEF4306  ld2	{ v6.h, v7.h }[4], [x24], x15  ← 第 6 步
        20000020  3C00235C  stur	b28, [x26, #2]  ← 第 7 步
        20000024  5F40FD5E  fcvtzs	d30, d10, #64  ← 第 8 步
        20000028  7EF9A8C1  fcvtpu	h1, h6  ← 第 9 步
        2000002C  4D60034D  ld2	{ v13.b, v14.b }[8], [x26]  ← 第 10 步
        20000030  DAC01624  cls	x4, x17  ← 第 11 步
        20000034  4E5E342D  fmax	v13.8h, v1.8h, v30.8h  ← 第 12 步
        20000038  1EE4403A  frintn	h26, h1  ← 第 13 步
        2000003C  1E7E0031  fjcvtzs	w17, d1  ← 第 14 步（锚点）
        20000040  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  EF4CA41AC0FF3490  字面量池：init_x[16]
        20000FF8  F1B24379569DBB87  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x13 = 0x0000000010008000
        x15 = 0x0000000000000010   变址
        v18 = 80000000000000007FFFFFFFFFFFFFFF
        v10 = 00000000FFFFFFFFFFC00001FFC00000
        v13 = 7FE00000000000003FF0000000000000
        v27 = 28F2A264E2D6D54E0FA6C4814F1F3DB2
        v19 = 7E017E007C007BFF78003C001E000400
        x24 = 0x0000000010008000
        v6  = B894813229165DCA4FDB1E988744214A
        x26 = 0x0000000010007FFE   访存基址，沙箱 + 0x7ffe
        v28 = 77A896398E1D57675439D658353A4013
        v30 = 7D21F357C2B7D7D6F75CF63E935379A6
        v1  = 6D072539D181B72818E42D2F7393CB75
        x4  = 0x9BF38EE9DDCEBFA4
        x17 = 0x08F671D0A77A9AE0
        v26 = EE6CC409ACE18C6BCD0BC41DAA111571
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xAC7B15E80E4D4DEF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 x26、x11）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 56。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x9BF38EE9DDCEBFA4 → 0x0000000000000003
        x13   0x0000000010008000 → 0x0000000010008010
        x17   0x08F671D0A77A9AE0 → 0x0000000000000000
        x24   0x0000000010008000 → 0x0000000010008010
        v1    6D072539D181B72818E42D2F7393CB75
            → 00000000000000000000000000000001
        v6    B894813229165DCA4FDB1E988744214A
            → B89481322916FFFF4FDB1E988744214A
        v7    E894791F36948B7072D191730492BF7F
            → E894791F3694FFFF72D191730492BF7F
        v10   00000000FFFFFFFFFFC00001FFC00000
            → 00000000000000000000000000000400
        v13   7FE00000000000003FF0000000000000
            → 00000000000000000000000000000000
        v14   9C87A4ECB52D855653E1C92DC02937A6
            → 9C87A4ECB52D854653E1C92DC02937A6
        v18   80000000000000007FFFFFFFFFFFFFFF
            → 0000000000000000FFC00001FFC00000
        v26   EE6CC409ACE18C6BCD0BC41DAA111571
            → 00000000000000000000000000000000
        v27   28F2A264E2D6D54E0FA6C4814F1F3DB2
            → 00000000000000000000000000000000
        v30   7D21F357C2B7D7D6F75CF63E935379A6
            → 00000000000000000000000000000000
        NZCV      N=0 Z=1 C=0 V=0 → N=0 Z=1 C=0 V=0
        FPSR      置位：无 → 置位：IXC、IDC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0x743AE0D8EF00EA2F
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 F7D4344C30FC0E31FFD5CE369DDF9F9B
            执行后 13FFFFFFFFFFFF7F0004001E003C0078   变了
            执行前 16D48DA726C7EF29
            执行后 517A712B8155C8FF   变了

用例视图（组 2 的 cortex-a720-9247，第 1 遍）：

    ==============================================================================
    用例 0
    ------------------------------------------------------------------------------
    指令      st3 { v18.d, v19.d, v20.d }[0], [x13], x15 ; fmlal v18.4s, v10.4h, v13.h[2] ; frintp d18, d10 ; ucvtf h27, xzr ; fmaxnm h10, h27, h19 ; ld2 { v6.h, v7.h }[4], [x24], x15 ; stur b28, [x26, #2] ; fcvtzs d30, d10, #64 ; fcvtpu h1, h6 ; ld2 { v13.b, v14.b }[8], [x26] ; cls x4, x17 ; fmax v13.8h, v1.8h, v30.8h ; frintn h26, h1 ; fjcvtzs w17, d1
    编码      0x0D8FA5B2
    来源      gen/gen_chain.py 生成的多指令依赖链：mode = general_dep、seq_id = 2、env_profile = fpcr_fz、env_idx = 3；模板 A64/ldst/asisdlsop/ST3_asisdlsop_DX3_r3d ; A64/simd_dp/asimdelem/FMLAL_asimdelem_LH ; A64/simd_dp/floatdp1/FRINTP_D_floatdp1 ; A64/simd_dp/float2int/UCVTF_H64_float2int ; A64/simd_dp/floatdp2/FMAXNM_H_floatdp2 ; A64/ldst/asisdlsop/LD2_asisdlsop_HX2_r2h ; A64/ldst/ldst_unscaled/STUR_B_ldst_unscaled ; A64/simd_dp/asisdshf/FCVTZS_asisdshf_C ; A64/simd_dp/asisdmiscfp16/FCVTPU_asisdmiscfp16_R ; A64/ldst/asisdlso/LD2_asisdlso_B2_2b ; A64/dpreg/dp_1src/CLS_64_dp_1src ; A64/simd_dp/asimdsamefp16/FMAX_asimdsamefp16_only ; A64/simd_dp/floatdp1/FRINTN_H_floatdp1 ; A64/simd_dp/float2int/FJCVTZS_32D_float2int；所需特性：FEAT_AdvSIMD、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  0D8FA5B2  st3	{ v18.d, v19.d, v20.d }[0], [x13], x15  ← 第 1 步
        2000000C  4FAD0152  fmlal	v18.4s, v10.4h, v13.h[2]  ← 第 2 步（锚点）
        20000010  1E64C152  frintp	d18, d10  ← 第 3 步
        20000014  9EE303FB  ucvtf	h27, xzr  ← 第 4 步
        20000018  1EF36B6A  fmaxnm	h10, h27, h19  ← 第 5 步
        2000001C  4DEF4306  ld2	{ v6.h, v7.h }[4], [x24], x15  ← 第 6 步
        20000020  3C00235C  stur	b28, [x26, #2]  ← 第 7 步
        20000024  5F40FD5E  fcvtzs	d30, d10, #64  ← 第 8 步
        20000028  7EF9A8C1  fcvtpu	h1, h6  ← 第 9 步
        2000002C  4D60034D  ld2	{ v13.b, v14.b }[8], [x26]  ← 第 10 步
        20000030  DAC01624  cls	x4, x17  ← 第 11 步
        20000034  4E5E342D  fmax	v13.8h, v1.8h, v30.8h  ← 第 12 步
        20000038  1EE4403A  frintn	h26, h1  ← 第 13 步
        2000003C  1E7E0031  fjcvtzs	w17, d1  ← 第 14 步（锚点）
        20000040  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  EF4CA41AC0FF3490  字面量池：init_x[16]
        20000FF8  F1B24379569DBB87  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x13 = 0x0000000010008000
        x15 = 0x0000000000000010   变址
        v18 = 80000000000000007FFFFFFFFFFFFFFF
        v10 = 00000000FFFFFFFFFFC00001FFC00000
        v13 = 7FE00000000000003FF0000000000000
        v27 = 28F2A264E2D6D54E0FA6C4814F1F3DB2
        v19 = 7E017E007C007BFF78003C001E000400
        x24 = 0x0000000010008000
        v6  = B894813229165DCA4FDB1E988744214A
        x26 = 0x0000000010007FFE   访存基址，沙箱 + 0x7ffe
        v28 = 77A896398E1D57675439D658353A4013
        v30 = 7D21F357C2B7D7D6F75CF63E935379A6
        v1  = 6D072539D181B72818E42D2F7393CB75
        x4  = 0x9BF38EE9DDCEBFA4
        x17 = 0x08F671D0A77A9AE0
        v26 = EE6CC409ACE18C6BCD0BC41DAA111571
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000004  N=0 Z=1 C=0 V=0
        FPCR = 0x03080000（置位：FZ、DN；舍入方式：舍入到最近偶数；其余位 0x80000 也置位了）
        FPSR = 0x00000000（置位的标志：无）
        沙箱内存由 mem_seed 0xAC7B15E80E4D4DEF 展开成 64KB；多指令序列，各步的访存地址见 cases_meta.jsonl 里这一条的 steps（基址 x26、x11）
    
    执行后    来自 results.bin：
        结束方式  正常结束：SIGTRAP（si_code = 1），pc_offset = 56。测试指令执行完，PC 停在收尾的 BRK #0 上
        x4    0x9BF38EE9DDCEBFA4 → 0x0000000000000003
        x13   0x0000000010008000 → 0x0000000010008010
        x17   0x08F671D0A77A9AE0 → 0x0000000000000000
        x24   0x0000000010008000 → 0x0000000010008010
        v1    6D072539D181B72818E42D2F7393CB75
            → 00000000000000000000000000000001
        v6    B894813229165DCA4FDB1E988744214A
            → B89481322916FFFF4FDB1E988744214A
        v7    E894791F36948B7072D191730492BF7F
            → E894791F3694FFFF72D191730492BF7F
        v10   00000000FFFFFFFFFFC00001FFC00000
            → 00000000000000000000000000000400
        v13   7FE00000000000003FF0000000000000
            → 00000000000000000000000000000000
        v14   9C87A4ECB52D855653E1C92DC02937A6
            → 9C87A4ECB52D854653E1C92DC02937A6
        v18   80000000000000007FFFFFFFFFFFFFFF
            → 0000000000000000FFC00001FFC00000
        v26   EE6CC409ACE18C6BCD0BC41DAA111571
            → 00000000000000000000000000000000
        v27   28F2A264E2D6D54E0FA6C4814F1F3DB2
            → 00000000000000000000000000000000
        v30   7D21F357C2B7D7D6F75CF63E935379A6
            → 00000000000000000000000000000000
        NZCV      N=0 Z=1 C=0 V=0 → N=0 Z=0 C=0 V=0   变了
        FPSR      置位：无 → 置位：IXC、IDC
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0x743AE0D8EF00EA2F
        内存改动  来自内存记录文件 results_mem.bin；偏移相对沙箱起点，每行 16 字节，按地址从低到高：
          沙箱 + 0x8000  长 24 字节
            执行前 F7D4344C30FC0E31FFD5CE369DDF9F9B
            执行后 13FFFFFFFFFFFF7F0004001E003C0078   变了
            执行前 16D48DA726C7EF29
            执行后 517A712B8155C8FF   变了


## 各机器运行记录

- `kunpeng920`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 12416748
- `firefly-9078`：pin_cpu: 没有配置（这台机器不绑核）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0-63；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 11599274
- `cortex-a720-9247`：pin_cpu: 0,5-11（连接表里配置的；执行时用 taskset -c 0,5-11）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 0,5-11；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 22551117
- `cortex-a520-9247`：pin_cpu: 1-4（连接表里配置的；执行时用 taskset -c 1-4）；affinity: 与执行器同样的绑核方式下允许运行的 CPU 是 1-4；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；elapsed_ns: 34075491
- `qemu-aarch64`：cpu: max；qemu: qemu-aarch64 version 9.2.1 (Debian 1:9.2.1+ds-1ubuntu5.2)；cmdline: qemu-aarch64-static -cpu max cross/qemu/runner_el0.static --in m2_chain/replay_3a_kp920/b_d1f70ac4/mini_cases.bin --out m2_chain/replay_3a_kp920/b_d1f70ac4/results/.part/qemu-aarch64/qemu-aarch64.r1.bin --machine qemu-aarch64 --mem sparse；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条；共执行 1 条用例：SIGTRAP 1；异常：找不到 FPSIMD 记录 0 次，PC 跑出测试区 0 次，内存记录被截断 0 条
