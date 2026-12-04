#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source h-manifest.conf
mkdir -p "$(dirname "$CUSTOM_LOG_BASENAME")"
uri=$(jq -er .uri "$CUSTOM_CONFIG_FILENAME")
extra=$(jq -r .extra "$CUSTOM_CONFIG_FILENAME")
read -r -a opts <<< "$extra"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
export LD_LIBRARY_PATH="$PWD/vendor:${LD_LIBRARY_PATH:-}"
bin=$(find "$PWD/vendor" -type f -name nember-miner -print -quit)
[[ -n "$bin" ]] || { echo "Missing official miner binary; run build-package.sh"; exit 1; }
export LD_LIBRARY_PATH="$(dirname "$bin"):$LD_LIBRARY_PATH"
"$bin" -U -P "$uri" --api-port 3333 "${opts[@]}" 2>&1 | tee -a "$CUSTOM_LOG_BASENAME.log"
