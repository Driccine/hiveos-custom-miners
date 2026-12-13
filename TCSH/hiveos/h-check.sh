#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
exec python3 -B -u ./miner.py check "$CUSTOM_CONFIG_FILENAME"
