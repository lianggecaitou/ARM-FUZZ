# 多机对拍报告：b_01a18228

- 用例目录：`cross_campaigns/m2_chain_3a/b_01a18228`；用例 1440 条；`cases.bin` 的 SHA-256 前 16 位 `a142c0e471c51c89`，FNV-1a 64 `0x20BFB70DDADEA844`
- 参与的机器（4 台）：cortex-a520-9247、cortex-a720-9247、firefly-9067、qemu-aarch64
- 桶：b_01a18228（指令池样本，成员按定义全都支持；成员 firefly-9067、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`cross_campaigns/m2_chain_3a/b_01a18228/results/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9067、qemu-aarch64。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 1440 条：一致 1440 条，分歧 0 条。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | 361d795afe6eb04a | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | 361d795afe6eb04a | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9067 | 361d795afe6eb04a | 7.0.0-31-generic | 无 | 0 | 0 | 0 |
| qemu-aarch64 | 361d795afe6eb04a | 6.14.0-37-generic | 无 | 0 | 0 | 0 |

## 白名单

`m2_chain/empty_whitelist.jsonl` 里没有条目：所有分歧都按未解释处理。

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 1440 条（负向用例、模板库里没有的指令，以及多指令序列 1440 条——序列的寄存器分区由 gen/insn_utils.py 的 check_seq 把关，每步也过了 check_insn）。

## 无法对拍的用例

0 条。
