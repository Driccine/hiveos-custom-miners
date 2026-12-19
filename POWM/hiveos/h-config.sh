#!/usr/bin/env bash
# Hive sources this hook and need not export the flight sheet variables.
powm_configure() {
    local d path
    d=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    path="${CUSTOM_CONFIG_FILENAME:-$d/config.json}"
    CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" \
    CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" CUSTOM_PASS="${CUSTOM_PASS:-}" \
    RIG_NAME="${WORKER_NAME:-${RIG_NAME:-}}" \
        python3 -B "$d/powm.py" config "$path"
}
powm_configure
