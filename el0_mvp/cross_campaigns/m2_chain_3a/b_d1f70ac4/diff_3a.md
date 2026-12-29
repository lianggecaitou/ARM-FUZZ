# 多机对拍报告：b_d1f70ac4

- 用例目录：`cross_campaigns/m2_chain_3a/b_d1f70ac4`；用例 960 条；`cases.bin` 的 SHA-256 前 16 位 `f365a9a0229854f8`，FNV-1a 64 `0x7946D96F405D9003`
- 参与的机器（5 台）：cortex-a520-9247、cortex-a720-9247、firefly-9078、kunpeng920、qemu-aarch64
- 桶：b_d1f70ac4（指令池样本，成员按定义全都支持；成员 kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`cross_campaigns/m2_chain_3a/b_d1f70ac4/results/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9078、kunpeng920、qemu-aarch64。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 960 条：一致 959 条，分歧 1 条（其中白名单解释 0 条，未解释 1 条）。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | e41d64735eb5effb | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | e41d64735eb5effb | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9078 | 17a70b5e1312a0ff | 5.15.0-186-generic | 无 | 1 | 0 | 0 |
| kunpeng920 | 17a70b5e1312a0ff | 5.15.0-191-generic | 无 | 1 | 0 | 0 |
| qemu-aarch64 | e41d64735eb5effb | 6.14.0-37-generic | 无 | 0 | 0 | 0 |

## 分歧明细（1 条）

### case 19：`st3 { v18.d, v19.d, v20.d }[0], [x13], x15 ; fmlal v18.4s, v10.4h, v13.h[2] ; frintp d18, d10 ; ucvtf h27, xzr ; fmaxnm h10, h27, h19 ; ld2 { v6.h, v7.h }[4], [x24], x15 ; stur b28, [x26, #2] ; fcvtzs d30, d10, #64 ; fcvtpu h1, h6 ; ld2 { v13.b, v14.b }[8], [x26] ; cls x4, x17 ; fmax v13.8h, v1.8h, v30.8h ; frintn h26, h1 ; fjcvtzs w17, d1`

编码 `0x0D8FA5B2`，模板 `FJCVTZS_32D_float2int`，所需特性：FEAT_AdvSIMD、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT。

- 组 1（多数派，3 台）：cortex-a520-9247、cortex-a720-9247、qemu-aarch64
- 组 2（少数派，2 台）：firefly-9078、kunpeng920

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（cortex-a520-9247） | 组 2（firefly-9078） |
|---|---|---|
| out_nzcv | 0 | 1073741824 |

用例视图（组 1 的 cortex-a520-9247）：

    ==============================================================================
    用例 19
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
        沙箱      改动 24 字节；执行后整块沙箱的哈希 0x743AE0D8EF00EA2F（这份结果没有内存记录文件，给不出改后的字节）

## 白名单

`m2_chain/empty_whitelist.jsonl` 里没有条目：所有分歧都按未解释处理。

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 960 条（负向用例、模板库里没有的指令，以及多指令序列 960 条——序列的寄存器分区由 gen/insn_utils.py 的 check_seq 把关，每步也过了 check_insn）。

## 无法对拍的用例

0 条。
