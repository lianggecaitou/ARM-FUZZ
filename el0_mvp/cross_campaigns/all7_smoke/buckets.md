# 多机对拍：桶的索引（`cross_campaigns/all7_smoke`）

由 `gen/gen_buckets.py` 维护，输入记在同目录的 `campaign.json`。以模板为中心：每条模板看它被哪些成员支持（判断方法与单机筛指令池相同），支持集合相同的模板合成一个桶，共用一份 `cases.bin`，只在成员之间对拍。
桶名是成员集合的哈希（成员排序后用逗号连起来，取 SHA-1 前 8 位；模拟器算它档案里的键）：同样的成员集合永远是同一个桶，不维护编号状态；目录里这次不再出现的旧桶原样保留。
成员不少于 `--min-machines`（这次是 2，模拟器也算成员）的桶才出包。
模板库 `a64_templates_v1.jsonl` 的 SHA-256：`f60ef39c3c57e76c89d30f0dff3e1c17c20804902e9b78eabe238664d85e954a`；随机种子：20261211

## 参与的成员（8 个）

| 成员 | 类型 | CPU | 绑核（pin_cpu） | 内核 | 支持的 FEAT_*（个） | 比全体交集多出的特性（个） |
|---|---|---|---|---|---|---|
| zgc-9079 | 真机 | Cortex-A76（Arm, part 0xd0b, r4p1） | 不绑 | Linux 6.6.51+rpt-rpi-2712 aarch64 | 11 | 8 |
| kunpeng920 | 真机 | TaiShan v110（鲲鹏 920）（HiSilicon, part 0xd01, r1p0） | 不绑 | Linux 5.15.0-191-generic aarch64 | 13 | 10 |
| pi-4b-4 | 真机 | Cortex-A72（Arm, part 0xd08, r0p3） | 不绑 | Linux 6.12.47+rpt-rpi-v8 aarch64 | 3 | 0 |
| firefly-9057 | 真机 | Neoverse-N1（Arm, part 0xd0c, r3p1） | 不绑 | Linux 5.4.0-216-generic aarch64 | 11 | 8 |
| firefly-9067 | 真机 | 未知型号（implementer 0x70, part 0x862, r0p0） | 不绑 | Linux 7.0.0-31-generic aarch64 | 15 | 12 |
| firefly-9078 | 真机 | TaiShan v110（鲲鹏 920）（HiSilicon, part 0xd01, r1p0） | 不绑 | Linux 5.15.0-186-generic aarch64 | 13 | 10 |
| cortex-a720-9247 | 真机 | Cortex-A720（Arm, part 0xd81, r0p1） / Cortex-A520（Arm, part 0xd80, r0p1） | 0,5-11 | Linux 6.1.44-cix-build-generic aarch64 | 36 | 33 |
| qemu-aarch64 | QEMU，-cpu max | qemu-aarch64，-cpu max：ARMv8 Processor rev 0 (v8l)（implementer 0x00, part 0x51, r0p0） | 不绑 | Linux 6.14.0-37-generic aarch64 | 45 | 42 |

全体成员的特性交集（3 个）：FEAT_AdvSIMD、FEAT_CRC32、FEAT_FP

各成员比全体交集多出的特性：

- `zgc-9079`：`FEAT_AES`、`FEAT_DotProd`、`FEAT_FP16`、`FEAT_LRCPC`、`FEAT_LSE`、`FEAT_RDM`、`FEAT_SHA1`、`FEAT_SHA256`
- `kunpeng920`：`FEAT_AES`、`FEAT_DotProd`、`FEAT_FCMA`、`FEAT_FHM`、`FEAT_FP16`、`FEAT_JSCVT`、`FEAT_LSE`、`FEAT_RDM`、`FEAT_SHA1`、`FEAT_SHA256`
- `firefly-9057`：`FEAT_AES`、`FEAT_DotProd`、`FEAT_FP16`、`FEAT_LRCPC`、`FEAT_LSE`、`FEAT_RDM`、`FEAT_SHA1`、`FEAT_SHA256`
- `firefly-9067`：`FEAT_AES`、`FEAT_DotProd`、`FEAT_FP16`、`FEAT_LRCPC`、`FEAT_LSE`、`FEAT_RDM`、`FEAT_SHA1`、`FEAT_SHA256`、`FEAT_SHA3`、`FEAT_SHA512`、`FEAT_SM3`、`FEAT_SM4`
- `firefly-9078`：`FEAT_AES`、`FEAT_DotProd`、`FEAT_FCMA`、`FEAT_FHM`、`FEAT_FP16`、`FEAT_JSCVT`、`FEAT_LSE`、`FEAT_RDM`、`FEAT_SHA1`、`FEAT_SHA256`
- `cortex-a720-9247`：`FEAT_AES`、`FEAT_BF16`、`FEAT_BTI`、`FEAT_DGH`、`FEAT_DotProd`、`FEAT_FCMA`、`FEAT_FHM`、`FEAT_FP16`、`FEAT_FRINTTS`、`FEAT_FlagM`、`FEAT_FlagM2`、`FEAT_I8MM`、`FEAT_JSCVT`、`FEAT_LRCPC`、`FEAT_LRCPC2`、`FEAT_LSE`、`FEAT_PAuth`、`FEAT_RDM`、`FEAT_SB`、`FEAT_SHA1`、`FEAT_SHA256`、`FEAT_SHA3`、`FEAT_SHA512`、`FEAT_SM3`、`FEAT_SM4`、`FEAT_SVE`、`FEAT_SVE2`、`FEAT_SVE_AES`、`FEAT_SVE_BitPerm`、`FEAT_SVE_PMULL128`、`FEAT_SVE_SHA3`、`FEAT_SVE_SM4`、`FEAT_WFxT`
- `qemu-aarch64@max`：`FEAT_AES`、`FEAT_BF16`、`FEAT_BTI`、`FEAT_DGH`、`FEAT_DotProd`、`FEAT_F32MM`、`FEAT_F64MM`、`FEAT_FCMA`、`FEAT_FHM`、`FEAT_FP16`、`FEAT_FRINTTS`、`FEAT_FlagM`、`FEAT_FlagM2`、`FEAT_HBC`、`FEAT_I8MM`、`FEAT_JSCVT`、`FEAT_LRCPC`、`FEAT_LRCPC2`、`FEAT_LSE`、`FEAT_MOPS`、`FEAT_MTE`、`FEAT_MTE2`、`FEAT_PAuth`、`FEAT_RDM`、`FEAT_SB`、`FEAT_SHA1`、`FEAT_SHA256`、`FEAT_SHA3`、`FEAT_SHA512`、`FEAT_SM3`、`FEAT_SM4`、`FEAT_SME`、`FEAT_SME_F64F64`、`FEAT_SME_I16I64`、`FEAT_SVE`、`FEAT_SVE2`、`FEAT_SVE_AES`、`FEAT_SVE_BitPerm`、`FEAT_SVE_PMULL128`、`FEAT_SVE_SHA3`、`FEAT_SVE_SM4`、`FEAT_WFxT`

## 桶

| 桶 | 成员 | 成员数 | 特性交集（个） | 比全体交集多出的特性 | 模板数 | 用例数 | 所需特性（模板数） |
|---|---|---|---|---|---|---|---|
| b_8a9d31e3 | `zgc-9079`、`kunpeng920`、`pi-4b-4`、`firefly-9057`、`firefly-9067`、`firefly-9078`、`cortex-a720-9247`、`qemu-aarch64@max` | 8 | 3 | 无 | 708 | 1417 | FEAT_AdvSIMD 281、FEAT_FP 201、FEAT_CRC32 8 |
| b_90d19185 | `zgc-9079`、`kunpeng920`、`firefly-9057`、`firefly-9067`、`firefly-9078`、`cortex-a720-9247`、`qemu-aarch64@max` | 7 | 10 | FEAT_AES、FEAT_DotProd、FEAT_FP16、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 | 338 | 677 | FEAT_FP16 164、FEAT_LSE 160、FEAT_AdvSIMD 100、FEAT_SHA1 6、FEAT_AES 4、FEAT_SHA256 4 |
| b_146a182e | `zgc-9079`、`firefly-9057`、`firefly-9067`、`cortex-a720-9247`、`qemu-aarch64@max` | 5 | 11 | FEAT_AES、FEAT_DotProd、FEAT_FP16、FEAT_LRCPC、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 | 4 | 9 | FEAT_LRCPC 4 |
| b_fd028415 | `kunpeng920`、`firefly-9078`、`cortex-a720-9247`、`qemu-aarch64@max` | 4 | 13 | FEAT_AES、FEAT_DotProd、FEAT_FCMA、FEAT_FHM、FEAT_FP16、FEAT_JSCVT、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 | 9 | 19 | FEAT_FHM 8、FEAT_JSCVT 1 |
| b_f1292126 | `firefly-9067`、`cortex-a720-9247`、`qemu-aarch64@max` | 3 | 15 | FEAT_AES、FEAT_DotProd、FEAT_FP16、FEAT_LRCPC、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256、FEAT_SHA3、FEAT_SHA512、FEAT_SM3、FEAT_SM4 | 17 | 35 | FEAT_SM3 7、FEAT_SHA512 4、FEAT_SHA3 4、FEAT_SM4 2 |
| b_2d9ef37c | `cortex-a720-9247`、`qemu-aarch64@max` | 2 | 36 | FEAT_AES、FEAT_BF16、FEAT_BTI、FEAT_DGH、FEAT_DotProd、FEAT_FCMA、FEAT_FHM、FEAT_FP16、FEAT_FRINTTS、FEAT_FlagM、FEAT_FlagM2、FEAT_I8MM、FEAT_JSCVT、FEAT_LRCPC、FEAT_LRCPC2、FEAT_LSE、FEAT_PAuth、FEAT_RDM、FEAT_SB、FEAT_SHA1、FEAT_SHA256、FEAT_SHA3、FEAT_SHA512、FEAT_SM3、FEAT_SM4、FEAT_SVE、FEAT_SVE2、FEAT_SVE_AES、FEAT_SVE_BitPerm、FEAT_SVE_PMULL128、FEAT_SVE_SHA3、FEAT_SVE_SM4、FEAT_WFxT | 37 | 75 | FEAT_LRCPC2 13、FEAT_FRINTTS 8、FEAT_BF16 7、FEAT_I8MM 6、FEAT_FlagM 3 |

`faults` 桶是 23 条故障用例，每个成员都跑；对拍时“这台机器不支持该指令”按预期中的差异处理。

模拟器的结果不在目标机上跑：`bash cross/qemu/run_qemu.sh --dir cross_campaigns/all7_smoke --cpu max`。

## 成员不足 2 个、这次没有出包的模板

它们没有足够的成员可对拍（要和模拟器比时加 `--emulator`，或者加 `--min-machines 1`）。

| 成员 | 所需特性 | 模板数 |
|---|---|---|
| `qemu-aarch64@max` | FEAT_MTE | 22 |
| `qemu-aarch64@max` | FEAT_MTE2 | 3 |

## 没有任何一个成员支持的模板：3243 条

缺得最多的特性：FEAT_SME 862、FEAT_SVE 752、FEAT_SME2 584、FEAT_SVE2 314、FEAT_AdvSIMD 248、FEAT_SVE2p1 156、FEAT_SME_MOP4 136、FEAT_MOPS 120、FEAT_LSFE 120、FEAT_SME_I16I64 100、FEAT_SME2p2 93、FEAT_SVE2p2 89

## 暂存队列（整族挂起，不参与分桶）

`FEAT_PAuth` 48 条（有状态 / 配对指令）。它们不是没人支持，是先不跑；原因和什么时候拿回来见 `README.md`“问题队列”一节。

