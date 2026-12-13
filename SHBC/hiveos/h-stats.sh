#!/usr/bin/env bash
khs=0
stats=null
shbc_read_stats() {
    local shbc_dir shbc_row
    shbc_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    if shbc_row=$(python3 -B "$shbc_dir/hive.py" stats "$shbc_dir/run" 0.1.0_hive.1); then
        read -r khs stats <<< "$shbc_row"
    fi
}
shbc_read_stats
