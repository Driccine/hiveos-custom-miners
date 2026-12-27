#!/usr/bin/env bash
# Sourced by Hive. Forward shell variables even if they were not exported.
(
    set -eu
    : "${CUSTOM_CONFIG_FILENAME:?}"
    cd "$(dirname "$CUSTOM_CONFIG_FILENAME")"
    rm -f -- "$CUSTOM_CONFIG_FILENAME"
    python3 -B supervisor.py config "$CUSTOM_CONFIG_FILENAME" \
        "${CUSTOM_TEMPLATE:-}" "${CUSTOM_URL:-}" "${CUSTOM_USER_CONFIG:-}" \
        "${WORKER_NAME:-${RIG_NAME:-$(hostname -s)}}"
)
