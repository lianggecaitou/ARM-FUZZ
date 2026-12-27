# 多机对拍报告：mte_probe

- 用例目录：`runs/cortex-a520-9247/mte_probe`；用例 51 条；`cases.bin` 的 SHA-256 前 16 位 `209f0087187cc8ad`，FNV-1a 64 `0x1A66463AE40CE90A`
- 参与的机器（3 台）：mte-a720、mte-a520、qemu-aarch64
- 注意：特性档案里没有 mte-a720、mte-a520，没法判断它们是否支持各条用例，一律当作支持参与比较
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`runs/cortex-a520-9247/mte_probe/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 注意：mte-a720、mte-a520 的 FEAT_LSE2 取值无法判定（machines/hardware_profiles.json 的 behavior_traits 里是未知），按这个特性分两侧的白名单条目解释不了它们的分歧

## 结论

**有效对拍 51 条：一致 44 条，分歧 7 条（其中白名单解释 1 条，未解释 6 条）。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| mte-a720 | ff28364370c90b91 | 6.1.44-cix-build-generic | 有 | 0 | 0 | 0 |
| mte-a520 | ff28364370c90b91 | 6.1.44-cix-build-generic | 有 | 0 | 0 | 0 |
| qemu-aarch64 | 4a8fa3465ad41864 | 6.14.0-37-generic | 有 | 7 | 0 | 0 |

## 分歧明细（6 条）

### case 11：`stzgm x19, [x1]`

编码 `0xD9200033`，模板 `STZGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 11
    ------------------------------------------------------------------------------
    指令      stzgm x19, [x1]
    编码      0xD9200033
    模板      A64/ldst/ldsttags/STZGM_64bulk_ldsttags（样本 0；所需特性：FEAT_MTE2）
    位域      Rt@0=19  Rn@5=1
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D9200033  stzgm x19, [x1]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  FFFFFFFFFFFFFFFF  字面量池：init_x[16]
        20000FF8  0000000000000001  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x19 = 0x0000000000000001
        x1  = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000007  N=0 Z=1 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x1 = 0x0000000010008000；初始内存由 mem_seed 0x81D93FAB8927F965 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   E450A605 FD5D6E92 83CBA17B 73F60DB9
        10008010   65A8176D 199D385F 8D94BCD9 3FEA4CE6
        10008020   350F4495 62ACB45C 3613D648 A960EE5C
        10008030   9953E9F9 86779864 8F8396EE 19E57EB9
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=1 C=1 V=1 → N=0 Z=1 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xD5284A482DAFBEF7
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

### case 12：`stzgm x12, [x26]`

编码 `0xD920034C`，模板 `STZGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 12
    ------------------------------------------------------------------------------
    指令      stzgm x12, [x26]
    编码      0xD920034C
    模板      A64/ldst/ldsttags/STZGM_64bulk_ldsttags（样本 1；所需特性：FEAT_MTE2）
    位域      Rt@0=12  Rn@5=26
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D920034C  stzgm x12, [x26]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  0000000000000100  字面量池：init_x[16]
        20000FF8  474BAF46E45CF54E  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x12 = 0x735A3F3019FA446F
        x26 = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000E  N=1 Z=1 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x26 = 0x0000000010008000；初始内存由 mem_seed 0xC90D078C912C63DE 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   A5F93D68 51B327EB DEF54D3A 67B28930
        10008010   2A60351A 99496AF0 D5D3746D DD765F13
        10008020   54D39C5C 9B3A762F 8565985C 66B87729
        10008030   3D43D57C 30FD9707 C669C00E 5814B9DF
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=1 C=1 V=0 → N=1 Z=1 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xE129139F8A2A9641
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

### case 27：`stgm x7, [x0]`

编码 `0xD9A00007`，模板 `STGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 27
    ------------------------------------------------------------------------------
    指令      stgm x7, [x0]
    编码      0xD9A00007
    模板      A64/ldst/ldsttags/STGM_64bulk_ldsttags（样本 0；所需特性：FEAT_MTE2）
    位域      Rt@0=7  Rn@5=0
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D9A00007  stgm x7, [x0]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  84F778B81CFFF11D  字面量池：init_x[16]
        20000FF8  00000000000000F2  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x7  = 0x00000000000000B4
        x0  = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000003  N=0 Z=0 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x0 = 0x0000000010008000；初始内存由 mem_seed 0x840308E3C3E49C62 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   82AA8B35 ADC23848 6A991E2B B4045B4B
        10008010   2BEED496 D4D341A8 B93F3607 00F63CC1
        10008020   3E118D48 EED5F2FB 5F0028A4 56FDA85A
        10008030   367C8AB0 70DDA8E2 190E7008 D02B49DA
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=0 Z=0 C=1 V=1 → N=0 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xFA58370470400B43
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

### case 28：`stgm x1, [x25]`

编码 `0xD9A00321`，模板 `STGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 28
    ------------------------------------------------------------------------------
    指令      stgm x1, [x25]
    编码      0xD9A00321
    模板      A64/ldst/ldsttags/STGM_64bulk_ldsttags（样本 1；所需特性：FEAT_MTE2）
    位域      Rt@0=1  Rn@5=25
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D9A00321  stgm x1, [x25]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  AAAAAAAAAAAAAAAA  字面量池：init_x[16]
        20000FF8  00000000E4AB1DC1  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x1  = 0x000000007FFFFFFE
        x25 = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000B  N=1 Z=0 C=1 V=1
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x25 = 0x0000000010008000；初始内存由 mem_seed 0x2D1F3DE97B7212B6 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   510B6116 BA38BD90 C6065551 CAF93C47
        10008010   82E34AF5 7A078012 CD4EACF4 3D2AA1FB
        10008020   DFDB3871 C9593C2C 69356ED2 5031E92D
        10008030   3EA3D9D9 E2D670C9 B62B7436 D34F6F7E
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=1 V=1 → N=1 Z=0 C=1 V=1
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xD26C11333448B68E
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

### case 35：`ldgm x23, [x10]`

编码 `0xD9E00157`，模板 `LDGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 35
    ------------------------------------------------------------------------------
    指令      ldgm x23, [x10]
    编码      0xD9E00157
    模板      A64/ldst/ldsttags/LDGM_64bulk_ldsttags（样本 0；所需特性：FEAT_MTE2）
    位域      Rt@0=23  Rn@5=10
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D9E00157  ldgm x23, [x10]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  00000000BAB695B5  字面量池：init_x[16]
        20000FF8  7FFFFFFFFFFFFFFE  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x23 = 0x0000000000010000
        x10 = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 0000000A  N=1 Z=0 C=1 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x10 = 0x0000000010008000；初始内存由 mem_seed 0x0FAEDFBB4F8BD474 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   7B6C1311 9A0B49B7 52FCF433 0D111AC5
        10008010   AC025F34 7EA6930C EEEB7C32 E52006BF
        10008020   AE38A45F 149A44FF EA653444 1C95DA88
        10008030   A83B90F4 4E9B57E4 CE9B6491 C24020B7
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=1 V=0 → N=1 Z=0 C=1 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0xC8912C8F930024F1
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

### case 36：`ldgm xzr, [x2]`

编码 `0xD9E0005F`，模板 `LDGM_64bulk_ldsttags`，所需特性：FEAT_MTE2。

- 组 1（多数派，2 台）：mte-a720、mte-a520
- 组 2（少数派，1 台）：qemu-aarch64

组 1 与组 2 不同的字段（共 1 项）：

| 字段 | 组 1（mte-a720） | 组 2（qemu-aarch64） |
|---|---|---|
| si_code | 1 | 2 |

用例视图（组 1 的 mte-a720）：

    ==============================================================================
    用例 36
    ------------------------------------------------------------------------------
    指令      ldgm xzr, [x2]
    编码      0xD9E0005F
    模板      A64/ldst/ldsttags/LDGM_64bulk_ldsttags（样本 1；所需特性：FEAT_MTE2）
    位域      Rt@0=31  Rn@5=2
    
    代码页    执行时 0x20000000 处实际的内容：
        20000000  58007F90  ldr x16, 字面量池    序言：跳板借用过 x16，从页尾取回用例给的初值
        20000004  58007FBE  ldr x30, 字面量池    序言：同上，取回 x30
        20000008  D9E0005F  ldgm xzr, [x2]  ← 被测指令
        2000000C  D4200000  brk #0   ← 收尾指令：测试指令执行完就撞上它，产生 SIGTRAP
        20000FF0  00000000541F4268  字面量池：init_x[16]
        20000FF8  FFFFFFFF00000000  字面量池：init_x[30]
    
    执行前    跳板起跳前灌入的状态（只列用例生成时登记的寄存器，即指令的操作数与访存基址；加 --all-regs 列全部）：
        x2  = 0x0000000010008000   访存基址，沙箱 + 0x8000
        sp   = 0x000000001000C000   沙箱 + 0xc000
        NZCV = 00000008  N=1 Z=0 C=0 V=0
        FPCR = 0x02000000（置位：DN；舍入方式：舍入到最近偶数）
        FPSR = 0x00000000（置位的标志：无）
    
    访存      x2 = 0x0000000010008000；初始内存由 mem_seed 0xF778DE6E43FBC7B6 展开成 64KB
              访问起点 0x0000000010008000（沙箱内偏移 0x8000）。下面是初始内存里从起点所在的 16 字节块起的 64 字节，
              每 8 个十六进制字符是按地址从低到高的 4 个字节：
        10008000   6A02B851 638F8D8E 64A351E3 DDE5DEB1
        10008010   E5216FD3 40580ADF AAA28729 2B0A1E07
        10008020   6F4BCE3C 3D76D6C8 E2F0DB1C 670E22CA
        10008030   01E7DBC3 17D28211 B852993D 7CC9F053
    
    执行后    来自 results.bin：
        结束方式  非 UDF 的 SIGILL：SIGILL（si_code = 1），pc_offset = 0。这条指令在这台机器上是未定义指令（多半是机器不支持它要求的特性），没有执行
        寄存器    全部等于初值，没有变化
        NZCV      N=1 Z=0 C=0 V=0 → N=1 Z=0 C=0 V=0
        FPSR      置位：无 → 置位：无
        沙箱      改动 0 字节；执行后整块沙箱的哈希 0x53E9A853323E9A6E
        内存      执行后的沙箱与初始镜像逐字节相同（内存记录文件里这条只有一个空记录头）

## 行为特性

白名单里按特性分两侧的条目（`sides.by`）按下表的取值分。取值不手写：`probe/derive_features.py` 按声明式规则表 `probe/feat_rules.json`（由 `probe/gen_feat_rules.py` 从 Arm 机读规范与 Linux 内核文档生成）从各机探针的原始读数离线推导，记在 `machines/hardware_profiles.json` 各机条目的 `behavior_traits` 里；QEMU 的条目按 -cpu 型号区分，每一条都带依据。

| 机器代号 | FEAT_LSE2 |
|---|---|
| mte-a720 | 未知 |
| mte-a520 | 未知 |
| qemu-aarch64 | 有 |

| 机器代号 | 特性 | 依据 |
|---|---|---|
| qemu-aarch64 | FEAT_LSE2 | ID 有（ID_AA64MMFR2_EL1.AT = 1 >= 1）；HWCAP 有（HWCAP_USCAT） |

## 白名单

白名单 `cross/whitelist.jsonl` 共 5 条；这次命中 1 条，解释掉分歧 1 条。

| 条目 | 适用范围 | 两侧 | 各侧的预期结果 | 原因 | 依据 | 解释掉的分歧 |
|---|---|---|---|---|---|---|
| udf-si-code | 助记符 UDF | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGILL，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节；其余机器：SIGILL，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 未定义指令的 SIGILL 里 si_code 的编号不同，与指令语义无关：Linux 报 ILL_ILLOPC（1），QEMU 报 ILL_ILLOPN（2）。两边都是 PC 停在这条指令上，寄存器和沙箱都没动 | 真机实测 si_code = 1（2026-12-18、2026-12-21 六台；2026-12-24 cortex-a720-9247 相同）。Linux v6.6 arch/arm64/kernel/traps.c 的 do_undefinstr()：force_signal_inject(SIGILL, ILL_ILLOPC, regs->pc, 0)。QEMU v9.2.1 linux-user/aarch64/cpu_loop.c：case EXCP_UDEF: force_sig_fault(TARGET_SIGILL, TARGET_ILL_ILLOPN, env->pc) | 1 |
| unaligned-atomic-by-lse2 | 助记符 LDADD、CAS、LDXR、STXR、LDAR、STLR；地址没按访问字节数对齐；整次访问在同一个 16 字节块内 | 有 FEAT_LSE2 / 没有 FEAT_LSE2 | 有 FEAT_LSE2：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；没有 FEAT_LSE2：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 访问在同一个 16 字节块内、但地址没按访问字节数对齐的独占、原子、acquire-release 访存：带 FEAT_LSE2 的 CPU 上按规范不报对齐故障，指令照常执行完；没有 LSE2 的 CPU 报对齐故障（SIGBUS / BUS_ADRALN），寄存器和沙箱都不动。有 LSE2 一侧执行完的结果这里不另写预期（各指令改的寄存器和内存不一样），由这一侧的机器之间结果逐字节相同来保证 | 规范 shared_pseudocode.xml 的 AArch64.UnalignedAccessFaults()：accdesc.exclusive \|\| accdesc.atomicop 时返回 !IsFeatureImplemented(FEAT_LSE2) \|\| !AllInSCAGranule(address, size)；acqsc、acqpc、relsc 时看 SCTLR_ELx().nAA 与 16 字节块。各机的取值不手写：probe/derive_features.py 按规则表 probe/feat_rules.json 从探针读到的 ID_AA64MMFR2_EL1.AT 离线推导（规范定义式 UInt(ID_AA64MMFR2_EL1.AT) >= 1，Linux 的 HWCAP2_USCAT 是同一个条件），记在 machines/hardware_profiles.json 各机条目的 behavior_traits 里（2026-12-24：qemu-aarch64 的 -cpu max 与 cortex-a720-9247 为有，其余六台与 -cpu cortex-a76 为没有）。实测（2026-12-21、2026-12-24，故障用例 14、15、16、18、19）：-cpu max 的 QEMU 与 cortex-a720-9247 照常执行、两边结果逐字节相同，没有 LSE2 的真机报 SIGBUS；QEMU 换成 -cpu cortex-a76 或 neoverse-n1 后也报 SIGBUS | 0 |
| qemu-stxr-unaligned | 助记符 STXR；地址没按访问字节数对齐 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGTRAP，si_code = 1，PC 在结尾的 BRK 上；其余机器：SIGBUS，si_code = 1，PC 在指令上，寄存器全不变，沙箱改动 0 字节，只适用于没有 FEAT_LSE2的机器 | 即使 CPU 型号与真机相同（没有 FEAT_LSE2），QEMU 对非对齐的 STXR 也不报对齐故障（对 LDXR 会报），是 QEMU 自身的不一致。QEMU 用 -cpu max 时这类用例已经由 unaligned-atomic-by-lse2 解释，这条只在 QEMU 换成没有 LSE2 的型号时用得上；“其余机器”一侧限定为没有 FEAT_LSE2 的机器，有 LSE2 的机器报对齐故障不能由这条解释 | 同上 AArch64.UnalignedAccessFaults()：没有 FEAT_LSE2 时独占访问只要不对齐就报对齐故障。实测（2026-12-21、2026-12-24，故障用例 16、17）：-cpu cortex-a76 下非对齐 LDXR 与真机一致，非对齐 STXR 仍然照常执行 | 0 |
| qemu-strq-page-straddle-partial | 助记符 STR；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 8 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 写跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），寄存器也都不变，但 QEMU 把前半截 8 字节写了，七台真机一个字节都不动。规范把这种访问拆成先后两次 64 位访问，字面顺序与 QEMU 一致；真机的行为是否为规范所允许，XML 里没有找到明文，待查（README 第 12 节） | 规范 shared_pseudocode.xml 的 AArch64.Mem[]：accdesc.acctype == AccessType_ASIMD && bytes == 16 && IsAlignedSize(address, 8) 时，先 AArch64_MemSingle{64}(address) 再 AArch64_MemSingle{64}(highaddress)，注释为 128-bit SIMD&FP stores are treated as a pair of 64-bit single-copy atomic accesses。实测（2026-12-21，故障用例 8；2026-12-24 cortex-a720-9247 与其余六台相同）：str q0, [x20] 在 QEMU 里改了 8 字节、真机 0 字节 | 0 |
| qemu-ld1-page-straddle-partial | 助记符 LD1；访问跨过沙箱末尾；访问 16 字节 | qemu-aarch64 / 其余机器 | qemu-aarch64：SIGSEGV，si_code = 2，PC 在指令上，只有 v0 可能变，沙箱改动 0 字节；其余机器：SIGSEGV，si_code = 2，PC 在指令上，寄存器全不变，沙箱改动 0 字节 | 128 位 SIMD&FP 读跨过沙箱末尾、后半截落在护栏页时，两边都是 SIGSEGV（SEGV_ACCERR），沙箱也都不变，但 QEMU 把前半截读了进来（v0 的低 64 位被改写），七台真机的 v0 不变。同上一条的待查项 | 同上 AArch64.Mem[] 把 128 位 SIMD&FP 访问拆成先后两次 64 位访问。实测（2026-12-21，故障用例 10；2026-12-24 cortex-a720-9247 与其余六台相同）：ld1 { v0.16b }, [x20] 在 QEMU 里 v0 的低 64 位被改写、真机不变 | 0 |

被白名单解释的分歧 1 条：

| case | 指令 | 各组的机器（所在一侧） | 用到的条目 | 两侧不同的字段 |
|---|---|---|---|---|
| 0 | udf #0 | mte-a720、mte-a520（其余机器，2 台）；qemu-aarch64（qemu-aarch64，1 台） | udf-si-code | si_code |

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 1 条（负向用例，以及模板库里没有的指令）。

## 无法对拍的用例

0 条。
