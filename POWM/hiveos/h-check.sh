#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
if [[ ! -v CUDA_VISIBLE_DEVICES && ! -v CUDA_DEVICE_ORDER ]]; then export CUDA_DEVICE_ORDER=PCI_BUS_ID; fi
case "${1:-}" in
    --benchmark|--benchmark-la|--compare)
        mkdir -p -- "$(dirname -- "$CUSTOM_LOG_BASENAME")"
        exec 9>"$CUSTOM_LOG_BASENAME.lock"
        flock -n 9 || { echo "Arrêter POWM avant le benchmark."; exit 1; }
        exec python3 -B -u ./powm.py "${1#--}" "${2:-all}" ;;
    "") exec python3 -B -u ./powm.py check "$CUSTOM_CONFIG_FILENAME" ;;
    *) echo "Usage: ./h-check.sh [--benchmark | --benchmark-la | --compare] [0,2|all]" >&2; exit 2 ;;
esac
