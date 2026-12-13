#!/usr/bin/env bash
# HiveOS sources this file. Keep its shell options and working directory intact.
shbc_configure() {
    local shbc_dir shbc_path
    shbc_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    shbc_path="${CUSTOM_CONFIG_FILENAME:-$shbc_dir/config.json}"
    CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" \
    CUSTOM_PASS="${CUSTOM_PASS:-}" CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" \
    WORKER_NAME="${WORKER_NAME:-}" RIG_NAME="${RIG_NAME:-}" \
        python3 -B "$shbc_dir/hive.py" config "$shbc_path"
}
shbc_configure
