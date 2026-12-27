#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ./h-manifest.conf
mkdir -p "$(dirname "$CUSTOM_LOG_BASENAME")"
exec 9>.run.lock
flock -n 9 || { echo 'bbcopencl est déjà actif.' >&2; exit 1; }
exec > >(tee "$CUSTOM_LOG_BASENAME.log") 2>&1
rm -f -- state.json
[[ -s "$CUSTOM_CONFIG_FILENAME" ]] || { echo 'Configuration BBC absente. Vérifier le wallet.'; exit 1; }
./prepare.sh
exec python3 -Bu supervisor.py run "$CUSTOM_CONFIG_FILENAME"
