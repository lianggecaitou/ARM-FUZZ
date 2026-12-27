# s2_boundary 的桶

桶的划分与骨架池相同：成员按定义全都支持桶里的每条用例。

| 桶 | 模板数 | 可用骨架的模板数 | 真机成员 | QEMU | 全员支持 FP16 | 按解码段条件过滤掉的骨架 |
|---|---|---|---|---|---|---|
| `b_c3deb2a3` | 708 | 708 | zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 否 | 16 条（1 条模板） |
| `b_ea0a20ce` | 338 | 338 | zgc-9079、kunpeng920、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 | 0 条（0 条模板） |
| `b_e7526744` | 37 | 37 | cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 | 0 条（0 条模板） |
| `b_e7d9a61e` | 4 | 4 | zgc-9079、firefly-9057、firefly-9067、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 | 0 条（0 条模板） |
| `b_d1f70ac4` | 9 | 9 | kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 | 0 条（0 条模板） |
| `b_01a18228` | 17 | 17 | firefly-9067、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 | 0 条（0 条模板） |

“按解码段条件过滤掉的骨架”：规范解码段里有按位域取值才要求某个特性的条件（如 FCVTZS 的半精度形式要 FEAT_FP16），模板的 required_features 里没有这个特性，分桶避不开；发给桶之前逐条按成员的特性集判断，未定义的不发。明细在 campaign.json 的 decode_gates 里。

