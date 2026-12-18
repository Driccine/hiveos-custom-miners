#!/usr/bin/env bash
# Based on Tenrai's Apache-2.0 HiveOS integration (pinned upstream in TRAI/build.sh).
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$here"
. "$here/h-manifest.conf"
config="${TRAI_CONFIG_FILENAME:-$here/config.json}"
[[ -r "$config" ]] || { echo "missing $config; run h-config.sh" >&2; exit 1; }
[[ -x "$here/tenrai-miner" ]] || { echo "missing tenrai-miner binary" >&2; exit 1; }
port="${TRAI_API_PORT:-$CUSTOM_API_PORT}"
log="${TRAI_LOG_FILE:-$here/miner.log}"
if [[ "$here" == "/hive/miners/custom/$CUSTOM_NAME" ]]; then
    log="${TRAI_LOG_FILE:-$CUSTOM_LOG_BASENAME.log}"
fi
mkdir -p -- "$(dirname -- "$log")"
export LD_LIBRARY_PATH="$here${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
# Constrain the async scheduler on small rigs, unless explicitly overridden.
if [[ -z "${TOKIO_WORKER_THREADS:-}" ]]; then
    cpus=$(nproc 2>/dev/null || echo 1)
    if (( cpus <= 2 )); then TOKIO_WORKER_THREADS=1; else TOKIO_WORKER_THREADS=2; fi
fi
export TOKIO_WORKER_THREADS
# The CPU still validates GPU shares and prepares datasets. Only CPU mining is disabled.
# exec preserves exit code and forwards SIGINT/SIGTERM directly to the real miner.
exec "$here/tenrai-miner" --config "$config" --gpu-only --backend cuda --no-fallback \
    --api-bind "127.0.0.1:$port" --no-dashboard --no-color --log-file "$log"
