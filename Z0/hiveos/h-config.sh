#!/bin/bash
z0_config() {
 local d
 d=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
 RIG_NAME="${WORKER_NAME:-${RIG_NAME:-}}" CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" CUSTOM_URL="${CUSTOM_URL:-}" CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" python3 "$d/hiveos.py" config "${CUSTOM_CONFIG_FILENAME:-$d/args.json}"
}
z0_config
