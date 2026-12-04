#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
mkdir -p -- "$(dirname -- "$CUSTOM_LOG_BASENAME")"
: > "$CUSTOM_LOG_BASENAME.log"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
# exec keeps HiveOS's PID attached to the miner and forwards stop signals.
# No shell evaluation of the Flight Sheet's arguments is performed.
exec python3 ./hiveos.py run "$CUSTOM_CONFIG_FILENAME" \
    > >(tee -a "$CUSTOM_LOG_BASENAME.log") 2>&1
