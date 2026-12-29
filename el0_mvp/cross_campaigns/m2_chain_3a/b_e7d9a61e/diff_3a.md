# 多机对拍报告：b_e7d9a61e

- 用例目录：`cross_campaigns/m2_chain_3a/b_e7d9a61e`；用例 800 条；`cases.bin` 的 SHA-256 前 16 位 `ac6df77fef962e69`，FNV-1a 64 `0xF9CAE19758C067C4`
- 参与的机器（6 台）：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、qemu-aarch64、zgc-9079
- 桶：b_e7d9a61e（指令池样本，成员按定义全都支持；成员 zgc-9079、firefly-9057、firefly-9067、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`cross_campaigns/m2_chain_3a/b_e7d9a61e/results/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、qemu-aarch64、zgc-9079。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 800 条：一致 800 条，分歧 0 条。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | 3c8954f628dfb743 | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | 3c8954f628dfb743 | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9057 | 3c8954f628dfb743 | 5.4.0-216-generic | 无 | 0 | 0 | 0 |
| firefly-9067 | 3c8954f628dfb743 | 7.0.0-31-generic | 无 | 0 | 0 | 0 |
| qemu-aarch64 | 3c8954f628dfb743 | 6.14.0-37-generic | 无 | 0 | 0 | 0 |
| zgc-9079 | 3c8954f628dfb743 | 6.6.51+rpt-rpi-2712 | 无 | 0 | 0 | 0 |

## 白名单

`m2_chain/empty_whitelist.jsonl` 里没有条目：所有分歧都按未解释处理。

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 800 条（负向用例、模板库里没有的指令，以及多指令序列 800 条——序列的寄存器分区由 gen/insn_utils.py 的 check_seq 把关，每步也过了 check_insn）。

## 无法对拍的用例

0 条。
