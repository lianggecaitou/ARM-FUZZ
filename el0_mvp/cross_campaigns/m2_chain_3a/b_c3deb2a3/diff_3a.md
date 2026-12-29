# 多机对拍报告：b_c3deb2a3

- 用例目录：`cross_campaigns/m2_chain_3a/b_c3deb2a3`；用例 6400 条；`cases.bin` 的 SHA-256 前 16 位 `f1f7afcfcbc013cb`，FNV-1a 64 `0x6FA239A69DEC10F3`
- 参与的机器（9 台）：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、qemu-aarch64、zgc-9079
- 桶：b_c3deb2a3（指令池样本，成员按定义全都支持；成员 zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）
- `qemu-aarch64` 是 QEMU 的结果：`-cpu max`（`cross_campaigns/m2_chain_3a/b_c3deb2a3/results/qemu-aarch64.log` 记录），特性取档案 `machines/hardware_profiles.json` 里的 `qemu-aarch64@max`
- 没有内存记录的结果：cortex-a520-9247、cortex-a720-9247、firefly-9057、firefly-9067、firefly-9078、kunpeng920、pi-4b-4、qemu-aarch64、zgc-9079。它们的内存只能比哈希与改动字节数，比不了改动的字节

## 结论

**有效对拍 6400 条：一致 6400 条，分歧 0 条。**

| 机器代号 | 记录部分的 SHA-256（前 16 位） | 文件头（内核） | 内存记录 | 属于少数派的条数 | 平票的条数 | 预期中的未定义指令 |
|---|---|---|---|---|---|---|
| cortex-a520-9247 | b9bf3cc17fe61380 | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| cortex-a720-9247 | b9bf3cc17fe61380 | 6.1.44-cix-build-generic | 无 | 0 | 0 | 0 |
| firefly-9057 | b9bf3cc17fe61380 | 5.4.0-216-generic | 无 | 0 | 0 | 0 |
| firefly-9067 | b9bf3cc17fe61380 | 7.0.0-31-generic | 无 | 0 | 0 | 0 |
| firefly-9078 | b9bf3cc17fe61380 | 5.15.0-186-generic | 无 | 0 | 0 | 0 |
| kunpeng920 | b9bf3cc17fe61380 | 5.15.0-191-generic | 无 | 0 | 0 | 0 |
| pi-4b-4 | b9bf3cc17fe61380 | 6.12.47+rpt-rpi-v8 | 无 | 0 | 0 | 0 |
| qemu-aarch64 | b9bf3cc17fe61380 | 6.14.0-37-generic | 无 | 0 | 0 | 0 |
| zgc-9079 | b9bf3cc17fe61380 | 6.6.51+rpt-rpi-2712 | 无 | 0 | 0 | 0 |

## 白名单

`m2_chain/empty_whitelist.jsonl` 里没有条目：所有分歧都按未解释处理。

## 寄存器重叠检查

操作数寄存器重叠（规范允许实现自选结果的组合）的用例：0 条；没有模板信息、无法检查的 6400 条（负向用例、模板库里没有的指令，以及多指令序列 6400 条——序列的寄存器分区由 gen/insn_utils.py 的 check_seq 把关，每步也过了 check_insn）。

## 无法对拍的用例

0 条。
