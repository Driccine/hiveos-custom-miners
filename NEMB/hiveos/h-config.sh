#!/usr/bin/env bash
# HiveOS sources this file: do not change its shell options or exit its process.
nember_write_config() {
    local directory config
    directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    config=${CUSTOM_CONFIG_FILENAME:-/hive/miners/custom/nember-gpu/args.json}
    # HiveOS guarantees shell scope, not exported environment variables.
    CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" \
    CUSTOM_URL="${CUSTOM_URL:-}" \
    CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" \
        python3 "$directory/hiveos.py" config "$config"
}
nember_write_config
