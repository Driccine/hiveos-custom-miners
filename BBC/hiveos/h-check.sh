#!/usr/bin/env bash
# Preflight only. No pool connection and no hashing.
set -euo pipefail
cd "$(dirname "$0")"
exec 9>.run.lock
flock -n 9 || { echo 'Arrêter le mineur BBC avant le diagnostic.'; exit 1; }
./prepare.sh
exec python3 -Bu supervisor.py check
