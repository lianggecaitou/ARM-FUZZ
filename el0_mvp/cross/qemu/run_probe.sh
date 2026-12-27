#!/bin/bash
# run_probe.sh —— 参考模型这一侧的探针：用本机的 qemu-aarch64 跑同一份静态编译的 probe_hw，产出 QEMU 自己的 probe.json。
#
#   bash cross/qemu/run_probe.sh                       # 默认 CPU 型号 max（什么指令都支持）
#   bash cross/qemu/run_probe.sh --cpu cortex-a76
#   bash cross/qemu/run_probe.sh --profile             # 探完顺手并入 machines/hardware_profiles.json / .md
#
# 探针源码是 probe/probe_hw.c，和真机跑的是同一份，只采集不判定；cross/qemu/probe_hw.static 是它在一台目标机上
# 静态编译的版本（README 第 6 节）。输出两个文件：
#   cross/qemu/probe.<CPU 型号>.json   探针的原始输出，里面记着 CPU 型号和 QEMU 版本
#   cross/qemu/probe.<CPU 型号>.log    -cpu 型号、QEMU 版本、完整命令行（与 run_qemu.sh 写的 .log 是同一种记法）
# 加 --profile 时档案里的键是 qemu-aarch64@<CPU 型号>；对拍时 gen/diff_results.py 按桶的 .log 里的 CPU 型号去找这一份档案。
set -euo pipefail
cd "$(dirname "$0")/../.."

QEMU=qemu-aarch64-static
PROBE=cross/qemu/probe_hw.static
ID=qemu-aarch64
CPU=max
DO_PROFILE=0
TEMPLATES=../template_builder/output/a64_templates_v1.jsonl
while [ $# -gt 0 ]; do
    case "$1" in
        --cpu) CPU="$2"; shift ;;
        --profile) DO_PROFILE=1 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        -*) echo "不认识的参数：$1" >&2; exit 2 ;;
    esac
    shift
done
command -v "$QEMU" >/dev/null 2>&1 || { echo "本机没有 $QEMU（Debian/Ubuntu 的包是 qemu-user-static）" >&2; exit 1; }
[ -x "$PROBE" ] || { echo "没有 $PROBE：要在一台目标机上静态编译，见 README 第 6 节" >&2; exit 1; }
ver=$("$QEMU" --version | head -1)
base=cross/qemu/probe.$CPU
out=$base.json
{
    echo "cpu: $CPU"
    echo "qemu: $ver"
    echo "cmdline: $QEMU -cpu $CPU $PROBE --machine-id $ID --cpu-model $CPU --emulator \"$ver\""
} > "$base.log"
# 结果先写成 .part，探针正常退出、输出是完整的 JSON 且记的 CPU 型号对得上，才挪成正式文件
"$QEMU" -cpu "$CPU" "$PROBE" --machine-id "$ID" --cpu-model "$CPU" --emulator "$ver" > "$out.part" 2>> "$base.log"
python3 -I -c '
import json, sys
d = json.load(open(sys.argv[1]))
assert d["schema_version"] == 2 and d["machine_id"] == "qemu-aarch64", "探针输出不是新版 schema_version 2"
assert d["emulator"]["cpu_model"] == sys.argv[2], "探针记的 CPU 型号不对"
s = d["id_slot_summary"]
print("CPU 型号 %s：Feature ID 槽位共 %d 个，读到 %d 个，读不到 %d 个；MIDR_EL1 %s" % (
    sys.argv[2], s["slots"], s["readable"], s["sigill"] + s["no_cpuid"], d["raw_id_regs"][0]["value"]))
' "$out.part" "$CPU"
mv "$out.part" "$out"
if [ "$DO_PROFILE" = 1 ]; then
    python3 -I gen/gen_single.py profile --probe "$out" --templates "$TEMPLATES"
fi
