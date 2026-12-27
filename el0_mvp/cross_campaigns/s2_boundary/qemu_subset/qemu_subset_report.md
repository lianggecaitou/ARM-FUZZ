# QEMU 异步浓缩子集（Stage 2B）

- 每条模板 min(2, boundary) 条 boundary 骨架 × 配方 I 的 12 组环境，只有本机 `qemu-aarch64@max` 跑，`--mem none`。
- 浓缩子集是 Stage 2A 的一部分（少了 random 那部分）：用例与 Stage 2A 里的同一种子、模板、骨架、环境，只有编号（case_id）不同，按去掉编号后的 TestCase 哈希（tc_key）对号，再拿 Stage 2A 存下来的各机结果签名逐条比；有一条对不上就整体判失败，不跳过。

状态：**ok**

| 桶 | 用例数 | 生成（秒） | QEMU 耗时（秒） | QEMU 吞吐（条/秒） | 对上 Stage 2A 的用例 | QEMU 两次结果不同 | QEMU 与 Stage 2A 的真机结果不同 |
|---|---|---|---|---|---|---|---|
| b_c3deb2a3 | 14328 | 3.232 | 2.917 | 4912 | 14328 | 0 | 24 |
| b_ea0a20ce | 4944 | 1.083 | 1.0 | 4944 | 4944 | 0 | 0 |
| b_e7526744 | 708 | 0.153 | 0.159 | 4453 | 708 | 0 | 0 |
| b_e7d9a61e | 48 | 0.034 | 0.022 | 2182 | 48 | 0 | 0 |
| b_d1f70ac4 | 204 | 0.054 | 0.055 | 3709 | 204 | 0 | 0 |
| b_01a18228 | 264 | 0.064 | 0.066 | 4000 | 264 | 0 | 0 |

## `b_c3deb2a3`：QEMU 与 Stage 2A 真机结果不同的用例 24 条

| Stage 2A 的 case | 模板 | 指令 | 环境组 | Stage 2A 里的结论 |
|---|---|---|---|---|
| 0 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 1 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 2 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 3 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 4 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 5 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | int_edge | explained:udf-si-code |
| 6 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | nzcv_sweep | explained:udf-si-code |
| 7 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | nzcv_sweep | explained:udf-si-code |
| 8 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | random | explained:udf-si-code |
| 9 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | random | explained:udf-si-code |
| 10 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | random | explained:udf-si-code |
| 11 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #0 | random | explained:udf-si-code |
| 12 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 13 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 14 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 15 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 16 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 17 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | int_edge | explained:udf-si-code |
| 18 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | nzcv_sweep | explained:udf-si-code |
| 19 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | nzcv_sweep | explained:udf-si-code |
| 20 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | random | explained:udf-si-code |
| 21 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | random | explained:udf-si-code |
| 22 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | random | explained:udf-si-code |
| 23 | A64/reserved/perm_undef/UDF_only_perm_undef | udf #16385 | random | explained:udf-si-code |

