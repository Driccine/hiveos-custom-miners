#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source ./h-manifest.conf
mkdir -p "$(dirname "$CUSTOM_LOG_BASENAME")"
log="$CUSTOM_LOG_BASENAME.log"
if [[ ! -s "$CUSTOM_CONFIG_FILENAME" ]]; then
    echo 'Z0: args.json missing. Check the configuration message above and reapply the flight sheet.' | tee -a "$log"
    exit 1
fi
: > "$log"
export RUST_LOG=info,cuda_engine=warn,gpu_engine=warn
export WGPU_BACKEND=vulkan CUDA_DEVICE_ORDER=PCI_BUS_ID RUST_LOG_STYLE=never
exec python3 ./hiveos.py run "$CUSTOM_CONFIG_FILENAME" > >(tee -a "$log") 2>&1
