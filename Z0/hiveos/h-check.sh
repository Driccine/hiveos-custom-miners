#!/usr/bin/env bash
# No mining, registration, driver changes or wallet.conf reads.
set -euo pipefail
cd "$(dirname "$0")"
source ./h-manifest.conf
getconf GNU_LIBC_VERSION
sha256sum -c z0-miner.sha256
./z0-miner --version
if command -v nvidia-smi >/dev/null; then
    nvidia-smi --query-gpu=index,name,driver_version,pci.bus_id --format=csv || true
fi
export WGPU_BACKEND=vulkan CUDA_DEVICE_ORDER=PCI_BUS_ID
if ! pgrep -x z0-miner >/dev/null; then
    timeout 120 ./z0-miner devices || echo "Z0: device probe failed or timed out"
fi
python3 ./hiveos.py check "$CUSTOM_CONFIG_FILENAME"
