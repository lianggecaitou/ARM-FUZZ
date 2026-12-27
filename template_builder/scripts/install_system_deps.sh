#!/usr/bin/env bash
# Optional system-wide installation of the requested Ubuntu packages.
#
# The project already has a fully working isolated toolchain under
# template_builder/toolchain. Run this script only if you also want the
# standard apt packages in /usr:
#
#   sudo bash scripts/install_system_deps.sh
#
# It is idempotent and uses the normal Ubuntu repositories.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "This script needs root. Run it with: sudo bash $0" >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y --no-install-recommends \
    tar gzip jq tree \
    python3 python3-pip python3-venv \
    build-essential llvm

echo
echo "System packages installed. Versions:"
for c in tar gzip jq tree python3 pip3 gcc g++ make llvm-mc; do
    printf '%-10s ' "$c"
    command -v "$c" || echo MISSING
done
llvm-mc --version | head -1
