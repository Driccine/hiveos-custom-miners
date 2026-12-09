#!/usr/bin/env bash
# Sourced by HiveOS; explicitly pass its shell-local variables to Python.
CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" \
CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" CUSTOM_API_PORT="${CUSTOM_API_PORT:-17330}" \
python3 "$(dirname -- "${BASH_SOURCE[0]}")/hiveos.py" config \
    "${CUSTOM_CONFIG_FILENAME:-/hive/miners/custom/fdcx-gpu/args.json}"
