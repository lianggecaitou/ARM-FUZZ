# FJCVTZS 直接执行探测（8 台真机）

日期：2026-12-25

## 目的

确认 `firefly-9057`（Neoverse-N1）以及其他没有暴露 `FEAT_JSCVT` 的机器，是“特性筛选漏掉了、实际上能执行”，还是“确实执行 `FJCVTZS` 就会 SIGILL”。同时确认 A720、A520 和两台鲲鹏 920 的直接执行结果。

这不是通过项目的 sidecar 或白名单筛出来的，而是一个独立小探针：直接执行 `FJCVTZS` 的机器码。

## 方法

- 探针源码：`probe.c`。
- 指令编码：`.inst 0x1e7e0000`，即 `fjcvtzs w0, d0`。
- 输入：`d0 = 0x0000000100000000`（正的非规格化双精度数，+2^-1034）。
- `FPCR = 0x03000000`：FZ=1、DN=1、RN。
- 安装 SIGILL handler；若指令未定义则捕获 `SIGILL`，否则打印执行后的 `x0`、`NZCV`。
- 在各目标机本地用 `gcc -O0 -Wall -Wextra` 编译后执行。
- `cortex-a720-9247` 绑在 A720 核（`taskset -c 0,5-11`）；`cortex-a520-9247` 绑在 A520 核（`taskset -c 1-4`）；其余机器不绑核。
- 探针和临时文件执行后已删除；密钥未放入项目。

## 结果

| 机器 | CPU | 特性档案中的 JSCVT | 直接执行结果 |
|---|---|---|---|
| `zgc-9079` | Cortex-A76 | 无 | `SIGILL sig=4 si_code=1` |
| `kunpeng920` | TaiShan v110（鲲鹏 920） | 有 | `EXECUTED x0=0 nzcv=0x0000000040000000` |
| `pi-4b-4` | Cortex-A72 | 无 | `SIGILL sig=4 si_code=1` |
| `firefly-9057` | Neoverse-N1 | 无 | `SIGILL sig=4 si_code=1` |
| `firefly-9067` | FTC862 | 无 | `SIGILL sig=4 si_code=1` |
| `firefly-9078` | TaiShan v110（鲲鹏 920） | 有 | `EXECUTED x0=0 nzcv=0x0000000040000000` |
| `cortex-a720-9247` | Cortex-A720 | 有 | `EXECUTED x0=0 nzcv=0x0000000000000000` |
| `cortex-a520-9247` | Cortex-A520 | 有 | `EXECUTED x0=0 nzcv=0x0000000000000000` |

## 结论

1. 8 台真机中确实只有两台鲲鹏 920、A720、A520 能执行 `FJCVTZS`；其余四台的直接执行就是 `SIGILL`，不是 SIGILL 后没看到。
2. 这与 8 台机器的特性档案、分桶结果、Stage 2B 的 4 台真机桶相互一致。`firefly-9057`（Neoverse-N1）也不支持，不存在“N1 被漏测”的情况（按当前 EL0 可见能力）。
3. 直接执行也重现了 Z 差异：两台鲲鹏 920 的 `nzcv=0x40000000`（Z=1），A720/A520 的 `nzcv=0`（Z=0）。
4. QEMU 不在这 8 台真机中；QEMU 参考结果见 `s2_boundary/report.md` 第 5.7 节和该节的 QEMU 证据。
5. 本次直接探测只补充“指令是否可执行”的确认；`FJCVTZS` 的规范版本差异结论不变。
