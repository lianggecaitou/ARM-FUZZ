# s2_boundary 的桶

桶的划分与骨架池相同：成员按定义全都支持桶里的每条用例。

| 桶 | 模板数 | 真机成员 | QEMU | 全员支持 FP16 |
|---|---|---|---|---|
| `b_c3deb2a3` | 708 | zgc-9079、kunpeng920、pi-4b-4、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 否 |
| `b_ea0a20ce` | 338 | zgc-9079、kunpeng920、firefly-9057、firefly-9067、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 |
| `b_e7526744` | 37 | cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 |
| `b_e7d9a61e` | 4 | zgc-9079、firefly-9057、firefly-9067、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 |
| `b_d1f70ac4` | 9 | kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 |
| `b_01a18228` | 17 | firefly-9067、cortex-a720-9247、cortex-a520-9247 | qemu-aarch64@max | 是 |
