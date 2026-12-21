#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
mkdir -p -- "$(dirname -- "$CUSTOM_LOG_BASENAME")"
log="$CUSTOM_LOG_BASENAME.log"
exec 9>"$CUSTOM_LOG_BASENAME.lock"
flock -n 9 || { echo "POWM est déjà lancé."; exit 1; }
: > "$log"
if [[ ! -v CUDA_VISIBLE_DEVICES && ! -v CUDA_DEVICE_ORDER ]]; then export CUDA_DEVICE_ORDER=PCI_BUS_ID; fi
exec python3 -B -u ./powm.py run "$CUSTOM_CONFIG_FILENAME" > >(tee -a "$log" 9>&-) 2>&1
