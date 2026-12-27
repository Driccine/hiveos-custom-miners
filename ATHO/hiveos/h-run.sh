#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
mkdir -p -- "$(dirname -- "$CUSTOM_LOG_BASENAME")"
exec > >(tee -a -- "$CUSTOM_LOG_BASENAME.log") 2>&1
if [[ ! -s wallet.txt || -L wallet.txt ]]; then
    echo 'ATHO : wallet.txt absent ou invalide. Vérifier la Flight Sheet et la réappliquer.'
    exit 1
fi
# Deliver HiveOS stop signals directly to the supervisor.
exec python3 -u runtime.py
