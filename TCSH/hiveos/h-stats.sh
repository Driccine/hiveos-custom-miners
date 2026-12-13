#!/usr/bin/env bash
khs=0
stats=null
tcsh_read_stats() {
    local d row
    d=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    if row=$(python3 -B "$d/hive.py" stats); then
        read -r khs stats <<< "$row"
    fi
}
tcsh_read_stats
