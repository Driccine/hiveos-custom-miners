#!/usr/bin/env bash
# Sourced by the HiveOS custom miner. Do not change the agent's shell options.
tcsh_configure_miner() {
    local d path
    d=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    path="${CUSTOM_CONFIG_FILENAME:-$d/config.json}"
    CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" \
    CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" RIG_NAME="${WORKER_NAME:-${RIG_NAME:-}}" \
        python3 -B "$d/hive.py" config "$path"
}
tcsh_configure_miner
