#!/usr/bin/env bash
# Offline GPU benchmark: no pool, no wallet, no shares. Stop mining first.
set -euo pipefail
cd -- "$(dirname -- "$0")"
unset PYTHONHOME PYTHONPATH
exec 9>"$PWD/.run.lock"
if ! flock -n 9; then
    echo 'SHBC: arreter le mineur avec miner stop avant le benchmark.' >&2
    exit 2
fi
SHBC_PY=$(python3 -B -u ./bootstrap.py ensure)
SHBC_SITE=$("$SHBC_PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
export CUDA_PATH="$SHBC_SITE/nvidia/cuda_runtime"
export LD_LIBRARY_PATH="$SHBC_SITE/nvidia/cuda_runtime/lib:$SHBC_SITE/nvidia/cuda_nvrtc/lib:$SHBC_SITE/nvidia/cublas/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CUPY_TF32=0 NVIDIA_TF32_OVERRIDE=0 CUDA_DEVICE_ORDER=PCI_BUS_ID
export PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
exec "$SHBC_PY" -B -u ./runtime.py bench "$@"
