#!/usr/bin/env bash
# Verify the system-wide toolchain and the project Python virtualenv.
set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=/dev/null
source "$BASE/env.sh"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "OK:   $*"; }

for p in tar gzip jq tree python3 python3-pip python3-venv build-essential llvm; do
    dpkg-query -W -f='${Status}' "$p" 2>/dev/null \
        | grep -q 'install ok installed' \
        || fail "apt package not installed: $p"
done
ok "requested apt packages are installed"

for c in tar gzip jq tree gcc g++ cc c++ make llvm-mc python pip; do
    command -v "$c" >/dev/null 2>&1 || fail "command not found: $c"
done
ok "all required commands are on PATH"

gcc --version | head -1
g++ --version | head -1
make --version | head -1
tree --version | head -1
llvm-mc --version | head -1
python --version
pip --version

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

printf '#include <stdio.h>\nint main(void){puts("c-ok");return 0;}\n' > "$TMP/t.c"
printf '#include <iostream>\nint main(){std::cout << "cpp-ok\\n";}\n' > "$TMP/t.cpp"
gcc -O2 "$TMP/t.c" -o "$TMP/t_c"
g++ -O2 "$TMP/t.cpp" -o "$TMP/t_cpp"
[ "$("$TMP/t_c")" = "c-ok" ] || fail "C program did not run"
[ "$("$TMP/t_cpp")" = "cpp-ok" ] || fail "C++ program did not run"
cat > "$TMP/Makefile" <<'EOF'
all: hello_make
hello_make: t.c
	$(CC) -O2 t.c -o hello_make
EOF
make -C "$TMP" >/dev/null
[ "$("$TMP/hello_make")" = "c-ok" ] || fail "make-built program did not run"
ok "GCC/G++/make compile and run"

printf 'add x0, x1, x2\n' | llvm-mc -triple=aarch64 -show-encoding \
    | grep -q '0x20,[[:space:]]*0x00,[[:space:]]*0x02,[[:space:]]*0x8b' \
    || fail "llvm-mc AArch64 encoding mismatch"
printf '0x20 0x00 0x02 0x8b\n' | llvm-mc -triple=aarch64 -disassemble \
    | grep -q 'add[[:space:]]*x0, x1, x2' \
    || fail "llvm-mc AArch64 disassembly mismatch"
ok "llvm-mc encodes and decodes AArch64 instructions"

python - <<'PY'
import sys
import pip
assert sys.prefix != sys.base_prefix, "not running inside the project venv"
print("OK:   venv", sys.prefix, "pip", pip.__version__)
PY

echo
echo "ALL CHECKS PASSED"
