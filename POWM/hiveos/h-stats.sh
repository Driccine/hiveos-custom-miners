#!/usr/bin/env bash
# Sourced by HiveOS. The manifest variables need not be exported.
khs=0
stats=null
powm_read_stats() {
    local dir row log
    dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    log="${CUSTOM_LOG_BASENAME:-/var/log/miner/powm/powm}.log"
    if row=$(python3 -B "$dir/powm_stats.py" "$log") && [[ -n $row ]]; then
        read -r khs stats <<< "$row"
    fi
}
powm_read_stats
