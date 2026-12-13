#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
mkdir -p "$(dirname -- "$CUSTOM_LOG_BASENAME")"
exec python3 -B -u ./miner.py run "$CUSTOM_CONFIG_FILENAME" > >(tee -a "$CUSTOM_LOG_BASENAME.log") 2>&1
