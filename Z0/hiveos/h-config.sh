#!/bin/bash
# Called by source from HiveOS. Never change the caller's shell options.
z0_config() {
    local d conf log msg rc
    d=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    conf="${CUSTOM_CONFIG_FILENAME:-$d/args.json}"
    log="${CUSTOM_LOG_BASENAME:-/var/log/miner/custom/z0-miner}.log"
    if msg=$(RIG_NAME="${WORKER_NAME:-${RIG_NAME:-}}" \
        CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" \
        CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" python3 "$d/hiveos.py" config "$conf" 2>&1); then
        rc=0
    else
        rc=$?
    fi
    printf '%s\n' "$msg"
    if mkdir -p "$(dirname -- "$log")"; then
        printf '%s\n' "$msg" > "$log"
    fi
    return "$rc"
}
z0_config
