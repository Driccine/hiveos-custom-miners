#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source ./h-manifest.conf
mkdir -p "$(dirname "$CUSTOM_LOG_BASENAME")"
: > "$CUSTOM_LOG_BASENAME.log"
export RUST_LOG=info,cuda_engine=warn,gpu_engine=warn
export WGPU_BACKEND=vulkan
exec python3 ./hiveos.py run "$CUSTOM_CONFIG_FILENAME" > >(tee -a "$CUSTOM_LOG_BASENAME.log") 2>&1
