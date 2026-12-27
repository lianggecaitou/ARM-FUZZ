#!/bin/bash
# run_qemu.sh —— 参考模型这一侧：把一个桶目录下每个桶的 cases.bin 在本机的 qemu-aarch64 里跑一遍。
#
#   bash cross/qemu/run_qemu.sh                                 # cross/ 下的全部桶（冻结的旧基线；已有结果的跳过）
#   bash cross/qemu/run_qemu.sh --dir cross_campaigns/<名字>    # 一次对拍目录下的全部桶
#   bash cross/qemu/run_qemu.sh --dir <目录> b_xxxxxxxx faults  # 只跑指定的桶
#   bash cross/qemu/run_qemu.sh --force                         # 已经有结果的桶也重跑（不能用在 cross/ 上）
#   bash cross/qemu/run_qemu.sh --cpu cortex-a76                # 换 CPU 型号；默认 max，什么指令都支持
#
# 跑的是与真机同一个执行器（runner/ 目录下的源码，在一台目标机上静态编译成 cross/qemu/runner_el0.static），
# 用同样的参数（--machine qemu-aarch64 --mem sparse），结果写到各桶的 results/qemu-aarch64.bin、
# results/qemu-aarch64_mem.bin，执行器的输出记在 results/qemu-aarch64.log。这个 .log 的头三行是：cpu: <CPU 型号>、
# qemu: <版本>、cmdline: <完整命令行，里面有 -cpu <CPU 型号>>——对拍时 gen/diff_results.py 拿它核对型号，
# 再按型号去特性档案里找 qemu-aarch64@<型号>（cross/qemu/run_probe.sh 用同一个 -cpu 型号探出来的）。
# 已经有结果的桶默认跳过；已有结果的 -cpu 型号和这次的不同时直接报错，不覆盖（换型号要显式 --force）。
# 结果先写进 results/.part/ 子目录，执行完才挪出来。之后用 gen/diff_results.py 把 QEMU 和真机一起对拍（README 第 11 节）。
set -euo pipefail
cd "$(dirname "$0")/../.."

QEMU=qemu-aarch64-static
RUNNER=cross/qemu/runner_el0.static
ID=qemu-aarch64
CPU=max
FORCE=0
ROOT=cross
buckets=()
while [ $# -gt 0 ]; do
    case "$1" in
        --force) FORCE=1 ;;
        --cpu) CPU="$2"; shift ;;
        --dir) ROOT="$2"; shift ;;
        -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
        -*) echo "不认识的参数：$1" >&2; exit 2 ;;
        *) buckets+=("$1") ;;
    esac
    shift
done
command -v "$QEMU" >/dev/null 2>&1 || { echo "本机没有 $QEMU（Debian/Ubuntu 的包是 qemu-user-static）" >&2; exit 1; }
[ -x "$RUNNER" ] || { echo "没有 $RUNNER：要在一台目标机上静态编译，见 README 第 11 节" >&2; exit 1; }
[ -d "$ROOT" ] || { echo "没有桶目录 $ROOT" >&2; exit 1; }
if [ "$ROOT" = cross ] || [ "$ROOT" = cross/ ] || [ "$ROOT" = ./cross ]; then
    # cross/ 是冻结的旧基线：里面已有的 QEMU 结果不覆盖
    [ "$FORCE" = 0 ] || { echo "cross/ 是冻结的旧基线，--force 不能用在它上面：要重跑就把桶目录复制到别处（如 cross_campaigns/<名字>）" >&2; exit 2; }
fi
VER=$("$QEMU" --version | head -1)
if [ ${#buckets[@]} -eq 0 ]; then
    for d in "$ROOT"/*/; do [ -f "$d/bucket.json" ] && buckets+=("$(basename "$d")"); done
fi
[ ${#buckets[@]} -gt 0 ] || { echo "$ROOT 下没有桶（没有带 bucket.json 的子目录）" >&2; exit 1; }

run_one() {
    local b=$1 rel=$ROOT/$1 rr=$ROOT/$1/results
    if [ ! -f "$rel/bucket.json" ] || [ ! -f "$rel/cases.bin" ]; then
        echo "$b：不是桶（没有 bucket.json 或 cases.bin），跳过"
        return 0
    fi
    # 执行器第 2 版的结果文件：128 字节文件头 + 每条用例 832 字节
    local expected=$(( 128 + 832 * $(wc -c < "$rel/cases.bin") / 888 ))
    if [ "$FORCE" = 0 ] && [ -f "$rr/$ID.bin" ] && [ "$(wc -c < "$rr/$ID.bin")" -eq "$expected" ] \
            && [ -f "$rr/${ID}_mem.bin" ] && [ -f "$rr/$ID.log" ]; then
        local old
        old=$(head -1 "$rr/$ID.log" | sed -n 's/^cpu: //p')
        if [ -z "$old" ]; then
            echo "$b：已有的 $ID.log 第一行不是 cpu: <型号>，核对不了是哪个 CPU 型号跑的；要重跑加 --force" >&2
            return 1
        fi
        if [ "$old" != "$CPU" ]; then
            echo "$b：已有结果是 -cpu $old 下跑的，这次是 -cpu $CPU。结果不能混用，也不覆盖：换型号要显式 --force" >&2
            return 1
        fi
        echo "$b：已有结果（-cpu $CPU），跳过"
        return 0
    fi
    mkdir -p "$rr/.part"
    {
        echo "cpu: $CPU"
        echo "qemu: $VER"
        echo "cmdline: $QEMU -cpu $CPU $RUNNER --in $rel/cases.bin --out $rr/.part/$ID.bin --machine $ID --mem sparse"
    } > "$rr/$ID.log"
    "$QEMU" -cpu "$CPU" "$RUNNER" --in "$rel/cases.bin" --out "$rr/.part/$ID.bin" --machine "$ID" --mem sparse \
        >> "$rr/$ID.log" 2>&1
    mv "$rr/.part/$ID.bin" "$rr/$ID.bin"
    mv "$rr/.part/${ID}_mem.bin" "$rr/${ID}_mem.bin"
    rmdir "$rr/.part"
    if ! grep -q "内存记录被截断 0 条" "$rr/$ID.log"; then
        echo "$b：有内存记录被截断，见 $rr/$ID.log" >&2
        return 1
    fi
    echo "$b：$(grep 共执行 "$rr/$ID.log")"
}

failed=0
for b in "${buckets[@]}"; do
    run_one "$b" || failed=1
done
exit $failed
