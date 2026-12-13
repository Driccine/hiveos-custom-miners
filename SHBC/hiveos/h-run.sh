#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
SHBC_DIR=$PWD
source ./h-manifest.conf
unset PYTHONHOME PYTHONPATH
mkdir -p -- "$(dirname -- "$CUSTOM_LOG_BASENAME")"
exec > >(tee -a "${CUSTOM_LOG_BASENAME}.log") 2>&1
if [[ ! -f "$CUSTOM_CONFIG_FILENAME" ]]; then
    echo "SHBC: configuration manquante. Appliquer la fiche de vol shbc-gpu dans HiveOS."
    exit 2
fi
exec 9>"$SHBC_DIR/.run.lock"
if ! flock -n 9; then
    echo "SHBC: un autre lancement est deja actif dans ce dossier."
    exit 2
fi
echo "SHBC $CUSTOM_VERSION: verification de Python et des bibliotheques CUDA privees."
SHBC_PY=$(python3 -B -u "$SHBC_DIR/bootstrap.py" ensure)
SHBC_SITE=$("$SHBC_PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
export CUDA_PATH="$SHBC_SITE/nvidia/cuda_runtime"
export LD_LIBRARY_PATH="$SHBC_SITE/nvidia/cuda_runtime/lib:$SHBC_SITE/nvidia/cuda_nvrtc/lib:$SHBC_SITE/nvidia/cublas/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CUPY_TF32=0 NVIDIA_TF32_OVERRIDE=0 CUDA_DEVICE_ORDER=PCI_BUS_ID
export PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
exec "$SHBC_PY" -B -u "$SHBC_DIR/runtime.py" run "$CUSTOM_CONFIG_FILENAME"
