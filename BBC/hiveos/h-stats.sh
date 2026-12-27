#!/usr/bin/env bash
# Sourced by hive-agent. Never present an old rate as live.
khs=0
stats=null
_bbc_read_stats() {
    local f="${MINER_DIR:-/hive/miners/custom}/bbcopencl/state.json" row total
    [[ -s "$f" ]] || return 0
    row=$(jq -ce 'select((now - .ts) as $age | $age >= -2 and $age < 35) | .stats |
                  select(.hs_units=="hs" and (.hs | length) > 0)' "$f" 2>/dev/null) || return 0
    total=$(jq -er '.hs | add / 1000' <<<"$row") || return 0
    khs=$total
    stats=$row
}
_bbc_read_stats
unset -f _bbc_read_stats
