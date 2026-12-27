# 多机对拍：桶的索引

由 `gen/gen_buckets.py` 维护。以模板为中心：每条模板看它被哪些机器支持（判断方法与单机筛指令池相同），支持集合相同的模板合成一个桶，共用一份 `cases.bin`，只在成员机器之间对拍。
成员不少于 `--min-machines`（默认 2，这次是 2）的桶才出包。只有一台机器支持的模板（下面“单机独占”一节）没有别的真机可对拍，要和参考模型 `qemu-aarch64` 比时加 `--min-machines 1`（README 第 11 节）。

模板库 `a64_templates_v1.jsonl` 的 SHA-256：`f60ef39c3c57e76c89d30f0dff3e1c17c20804902e9b78eabe238664d85e954a`；随机种子：20261211

## 参与的机器

| 机器代号 | CPU | 内核 | 支持的 FEAT_* |
|---|---|---|---|
| zgc-9079 | Cortex-A76（Arm, part 0xd0b, r4p1） | Linux 6.6.51+rpt-rpi-2712 aarch64 | FEAT_AES、FEAT_AdvSIMD、FEAT_CRC32、FEAT_DotProd、FEAT_FP、FEAT_FP16、FEAT_LRCPC、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 |
| kunpeng920 | TaiShan v110（鲲鹏 920）（HiSilicon, part 0xd01, r1p0） | Linux 5.15.0-191-generic aarch64 | FEAT_AES、FEAT_AdvSIMD、FEAT_CRC32、FEAT_DotProd、FEAT_FCMA、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 |
| pi-4b-4 | Cortex-A72（Arm, part 0xd08, r0p3） | Linux 6.12.47+rpt-rpi-v8 aarch64 | FEAT_AdvSIMD、FEAT_CRC32、FEAT_FP |
| firefly-9057 | Neoverse-N1（Arm, part 0xd0c, r3p1） | Linux 5.4.0-216-generic aarch64 | FEAT_AES、FEAT_AdvSIMD、FEAT_CRC32、FEAT_DotProd、FEAT_FP、FEAT_FP16、FEAT_LRCPC、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 |
| firefly-9067 | 未知型号（implementer 0x70, part 0x862, r0p0） | Linux 7.0.0-31-generic aarch64 | FEAT_AES、FEAT_AdvSIMD、FEAT_CRC32、FEAT_DotProd、FEAT_FP、FEAT_FP16、FEAT_LRCPC、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256、FEAT_SHA3、FEAT_SHA512、FEAT_SM3、FEAT_SM4 |
| firefly-9078 | TaiShan v110（鲲鹏 920）（HiSilicon, part 0xd01, r1p0） | Linux 5.15.0-186-generic aarch64 | FEAT_AES、FEAT_AdvSIMD、FEAT_CRC32、FEAT_DotProd、FEAT_FCMA、FEAT_FHM、FEAT_FP、FEAT_FP16、FEAT_JSCVT、FEAT_LSE、FEAT_RDM、FEAT_SHA1、FEAT_SHA256 |

## 桶

| 桶 | 成员机器 | 不在其中的机器 | 成员特性交集（个） | 模板数 | 用例数 | 所需特性（模板数） |
|---|---|---|---|---|---|---|
| b01 | zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078 | 无 | 3 | 708 | 1417 | FEAT_AdvSIMD 281、FEAT_FP 201、FEAT_CRC32 8 |
| b02 | zgc-9079、kunpeng920、firefly-9057、firefly-9067、firefly-9078 | pi-4b-4 | 10 | 338 | 677 | FEAT_FP16 164、FEAT_LSE 160、FEAT_AdvSIMD 100、FEAT_SHA1 6、FEAT_AES 4、FEAT_SHA256 4 |
| b03 | zgc-9079、firefly-9057、firefly-9067 | kunpeng920、pi-4b-4、firefly-9078 | 11 | 4 | 9 | FEAT_LRCPC 4 |
| b04 | kunpeng920、firefly-9078 | zgc-9079、pi-4b-4、firefly-9057、firefly-9067 | 13 | 9 | 19 | FEAT_FHM 8、FEAT_JSCVT 1 |

`faults` 桶是 23 条故障用例，每台机器都跑；对拍时“这台机器不支持该指令”按预期中的差异处理。

## 单机独占的模板（这次没有出包；已有的桶保留不动）

| 机器 | 所需特性 | 模板数 |
|---|---|---|
| firefly-9067 | FEAT_SM3 | 7 |
| firefly-9067 | FEAT_SHA3 | 4 |
| firefly-9067 | FEAT_SHA512 | 4 |
| firefly-9067 | FEAT_SM4 | 2 |

对应的桶：`b05`。它们没有别的真机可对拍，拿来和参考模型 `qemu-aarch64` 比（README 第 11 节）。

## 没有任何一台参与的机器支持的模板：3353 条

缺得最多的特性：FEAT_SME 862、FEAT_SVE 752、FEAT_SME2 584、FEAT_SVE2 314、FEAT_AdvSIMD 248、FEAT_SVE2p1 156、FEAT_SME_MOP4 136、FEAT_MOPS 120、FEAT_LSFE 120、FEAT_SME_I16I64 100、FEAT_SME2p2 93、FEAT_SVE2p2 89

## 只有一台成员、这次没有重新出包的桶（保留不动）

`b05`
。加 `--min-machines 1` 才会重新出包，用来和参考模型对拍（README 第 11 节）。

