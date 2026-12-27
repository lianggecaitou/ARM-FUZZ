# Source this file to activate the project virtualenv:
#   source /home/asus/桌面/ARM模糊测试/template_builder/env.sh
#
# The compiler and LLVM toolchain are installed system-wide via apt now, so
# this file only needs to put the project's .venv first on PATH.

TB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export TB_ROOT
export VIRTUAL_ENV="$TB_ROOT/.venv"
export PATH="$TB_ROOT/.venv/bin:$PATH"

# Keep Python from picking up user site-packages outside the project venv.
export PYTHONNOUSERSITE=1
