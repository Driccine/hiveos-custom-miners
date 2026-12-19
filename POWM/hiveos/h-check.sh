#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
export CUDA_DEVICE_ORDER=PCI_BUS_ID
case "${1:-}" in
    --benchmark) exec python3 -B -u ./powm.py benchmark "${2:-all}" ;;
    "") exec python3 -B -u ./powm.py check "$CUSTOM_CONFIG_FILENAME" ;;
    *) echo "Usage: ./h-check.sh [--benchmark [0,2|all]]" >&2; exit 2 ;;
esac
