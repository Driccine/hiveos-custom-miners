#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
unset PYTHONHOME PYTHONPATH
echo 'SHBC: verification des fichiers et dependances (aucun minage).'
python3 -B ./bootstrap.py verify-source
if ! command -v nvidia-smi >/dev/null; then
    echo 'SHBC: nvidia-smi introuvable.' >&2
    exit 1
fi
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,driver_version --format=csv
SHBC_PY=$(python3 -B -u ./bootstrap.py ensure)
SHBC_SITE=$("$SHBC_PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
export CUDA_PATH="$SHBC_SITE/nvidia/cuda_runtime"
export LD_LIBRARY_PATH="$SHBC_SITE/nvidia/cuda_runtime/lib:$SHBC_SITE/nvidia/cuda_nvrtc/lib:$SHBC_SITE/nvidia/cublas/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
"$SHBC_PY" -c 'import cupy as c; print("CuPy", c.__version__); print("CUDA runtime", c.cuda.runtime.runtimeGetVersion()); print("GPU CUDA detectes:", c.cuda.runtime.getDeviceCount())'
echo 'SHBC: dependances chargees. Le calcul et les shares restent a valider avec miner log.'
