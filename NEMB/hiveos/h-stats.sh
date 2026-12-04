#!/usr/bin/env bash
# HiveOS sources this file and reads khs and stats from the current shell.
khs=0
stats=null
nember_read_stats() {
    local directory result
    directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    if result=$(python3 "$directory/hiveos.py" stats \
        "${CUSTOM_CONFIG_FILENAME:-/hive/miners/custom/nember-gpu/args.json}"); then
        read -r khs stats <<< "$result"
    fi
}
nember_read_stats
