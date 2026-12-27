# QEMU 异步浓缩子集（Stage 2B）

- 每条模板 min(2, boundary) 条 boundary 骨架 × 配方 I 的 12 组环境，只有本机 `qemu-aarch64@max` 跑，`--mem none`。
- 用例与 Stage 2A 里的那部分逐字节相同（按 TestCase 的 SHA-256 对上号），所以直接拿 Stage 2A 存下来的各机结果签名来比。

状态：**ok**

| 桶 | 用例数 | 生成（秒） | QEMU 耗时（秒） | QEMU 吞吐（条/秒） | 对不上 Stage 2A 的用例 | QEMU 两次结果不同 | QEMU 与 Stage 2A 的真机结果不同 |
|---|---|---|---|---|---|---|---|
| b_c3deb2a3 | 14328 | 7.645 | 3.014 | 4754 | 14304 | 0 | 24 |
| b_ea0a20ce | 4944 | 2.066 | 1.043 | 4740 | 960 | 0 | 0 |
| b_e7526744 | 708 | 0.155 | 0.166 | 4265 | 684 | 0 | 0 |
| b_e7d9a61e | 48 | 0.027 | 0.021 | 2286 | 0 | 0 | 0 |
| b_d1f70ac4 | 204 | 0.053 | 0.055 | 3709 | 0 | 0 | 0 |
| b_01a18228 | 264 | 0.061 | 0.066 | 4000 | 0 | 0 | 0 |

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

