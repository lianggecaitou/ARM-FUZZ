# Stage 3A 运行汇总（自动生成：gen/run_chain_3a.py）

生成时间 2026-12-29T02:36:13；`--mem none`，每台 1 遍；对拍不带白名单（`m2_chain/empty_whitelist.jsonl` 为空文件）。

## 吞吐

| 桶 | 机器 | 条数 | 用时 s | 条/s | 墙钟 s | 内核 |
|---|---|---:|---:|---:|---|---|
| b_c3deb2a3 | zgc-9079 | 6400 | 1.305 | 4904.4 | 2.123 | 6.6.51+rpt-rpi-2712 |
| b_c3deb2a3 | kunpeng920 | 6400 | 1.218 | 5252.7 | 2.282 | 5.15.0-191-generic |
| b_c3deb2a3 | pi-4b-4 | 6400 | 2.314 | 2765.9 | 3.502 | 6.12.47+rpt-rpi-v8 |
| b_c3deb2a3 | firefly-9057 | 6400 | 1.255 | 5101.2 | 2.367 | 5.4.0-216-generic |
| b_c3deb2a3 | firefly-9067 | 6400 | 1.734 | 3691.0 | 3.408 | 7.0.0-31-generic |
| b_c3deb2a3 | firefly-9078 | 6400 | 1.450 | 4412.9 | 2.542 | 5.15.0-186-generic |
| b_c3deb2a3 | cortex-a720-9247 | 6400 | 0.716 | 8942.4 | 1.99 | 6.1.44-cix-build-generic |
| b_c3deb2a3 | cortex-a520-9247 | 6400 | 2.725 | 2348.9 | 4.06 | 6.1.44-cix-build-generic |
| b_c3deb2a3 | qemu-aarch64 | 6400 | 1.308 | 4893.0 | — | 6.14.0-37-generic |
| b_ea0a20ce | zgc-9079 | 4000 | 0.816 | 4900.8 | 1.762 | 6.6.51+rpt-rpi-2712 |
| b_ea0a20ce | kunpeng920 | 4000 | 0.764 | 5236.9 | 1.614 | 5.15.0-191-generic |
| b_ea0a20ce | firefly-9057 | 4000 | 0.785 | 5097.7 | 1.608 | 5.4.0-216-generic |
| b_ea0a20ce | firefly-9067 | 4000 | 1.022 | 3912.7 | 2.619 | 7.0.0-31-generic |
| b_ea0a20ce | firefly-9078 | 4000 | 0.907 | 4409.0 | 1.738 | 5.15.0-186-generic |
| b_ea0a20ce | cortex-a720-9247 | 4000 | 0.465 | 8595.8 | 1.248 | 6.1.44-cix-build-generic |
| b_ea0a20ce | cortex-a520-9247 | 4000 | 1.715 | 2332.0 | 2.606 | 6.1.44-cix-build-generic |
| b_ea0a20ce | qemu-aarch64 | 4000 | 0.846 | 4728.1 | — | 6.14.0-37-generic |
| b_e7d9a61e | zgc-9079 | 800 | 0.164 | 4864.5 | 0.692 | 6.6.51+rpt-rpi-2712 |
| b_e7d9a61e | firefly-9057 | 800 | 0.164 | 4888.3 | 0.858 | 5.4.0-216-generic |
| b_e7d9a61e | firefly-9067 | 800 | 0.244 | 3276.2 | 1.655 | 7.0.0-31-generic |
| b_e7d9a61e | cortex-a720-9247 | 800 | 0.118 | 6805.1 | 0.769 | 6.1.44-cix-build-generic |
| b_e7d9a61e | cortex-a520-9247 | 800 | 0.355 | 2252.9 | 0.974 | 6.1.44-cix-build-generic |
| b_e7d9a61e | qemu-aarch64 | 800 | 0.175 | 4571.4 | — | 6.14.0-37-generic |
| b_d1f70ac4 | kunpeng920 | 960 | 0.185 | 5195.2 | 0.896 | 5.15.0-191-generic |
| b_d1f70ac4 | firefly-9078 | 960 | 0.223 | 4303.6 | 0.917 | 5.15.0-186-generic |
| b_d1f70ac4 | cortex-a720-9247 | 960 | 0.133 | 7241.0 | 0.885 | 6.1.44-cix-build-generic |
| b_d1f70ac4 | cortex-a520-9247 | 960 | 0.420 | 2285.3 | 1.077 | 6.1.44-cix-build-generic |
| b_d1f70ac4 | qemu-aarch64 | 960 | 0.207 | 4637.7 | — | 6.14.0-37-generic |
| b_01a18228 | firefly-9067 | 1440 | 0.394 | 3654.6 | 1.869 | 7.0.0-31-generic |
| b_01a18228 | cortex-a720-9247 | 1440 | 0.176 | 8169.8 | 0.939 | 6.1.44-cix-build-generic |
| b_01a18228 | cortex-a520-9247 | 1440 | 0.627 | 2297.9 | 1.36 | 6.1.44-cix-build-generic |
| b_01a18228 | qemu-aarch64 | 1440 | 0.308 | 4675.3 | — | 6.14.0-37-generic |
| b_e7526744 | cortex-a720-9247 | 2400 | 0.290 | 8280.8 | 1.037 | 6.1.44-cix-build-generic |
| b_e7526744 | cortex-a520-9247 | 2400 | 1.049 | 2287.4 | 1.694 | 6.1.44-cix-build-generic |
| b_e7526744 | qemu-aarch64 | 2400 | 0.502 | 4780.9 | — | 6.14.0-37-generic |

## 完整执行率（SIGTRAP 且 pc_offset == 4 × insn_count）

| 桶 | 机器 | 完整率 | 按模式的完整率 | 结束方式 |
|---|---|---:|---|---|
| b_c3deb2a3 | zgc-9079 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | kunpeng920 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | pi-4b-4 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | firefly-9057 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | firefly-9067 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | firefly-9078 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_c3deb2a3 | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 6400 |
| b_ea0a20ce | zgc-9079 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | kunpeng920 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | firefly-9057 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | firefly-9067 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | firefly-9078 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_ea0a20ce | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 4000 |
| b_e7d9a61e | zgc-9079 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_e7d9a61e | firefly-9057 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_e7d9a61e | firefly-9067 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_e7d9a61e | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_e7d9a61e | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_e7d9a61e | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 800 |
| b_d1f70ac4 | kunpeng920 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 960 |
| b_d1f70ac4 | firefly-9078 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 960 |
| b_d1f70ac4 | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 960 |
| b_d1f70ac4 | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 960 |
| b_d1f70ac4 | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 960 |
| b_01a18228 | firefly-9067 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 1440 |
| b_01a18228 | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 1440 |
| b_01a18228 | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 1440 |
| b_01a18228 | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 1440 |
| b_e7526744 | cortex-a720-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 2400 |
| b_e7526744 | cortex-a520-9247 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 2400 |
| b_e7526744 | qemu-aarch64 | 100.00% | general_dep 100.00%；stlf_chain 100.00%；flag_chain 100.00%；cross_domain_chain 100.00% | ok 2400 |

## 一致 / 分歧

| 桶 | 参与机器 | 对拍 | 一致 | 分歧 | 未解释 | (a) 鲲鹏 FJCVTZS 级联 | (b) 其余 | 已解释 | 无法对拍 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b_c3deb2a3 | 9 | 6400 | 6400 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_ea0a20ce | 8 | 4000 | 4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_e7d9a61e | 6 | 800 | 800 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_d1f70ac4 | 5 | 960 | 959 | 1 | 1 | 1 | 0 | 0 | 0 |
| b_01a18228 | 4 | 1440 | 1440 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_e7526744 | 3 | 2400 | 2400 | 0 | 0 | 0 | 0 | 0 | 0 |

## 回放结论

- b_d1f70ac4 (a) 类抽样：1 条 → DETERMINISTIC 1（5 遍，`--mem sparse`）

## 没有走完的用例（0 条）

无。
