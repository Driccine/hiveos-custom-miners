#!/usr/bin/env bash
# Hive sources this callback and reads $khs (kH/s) and $stats.
khs=0
stats=null
if qbq_sample=$("$(dirname -- "${BASH_SOURCE[0]}")/gpu-status" --hive) && [[ -n $qbq_sample ]]; then
    read -r khs stats <<< "$qbq_sample"
fi
unset qbq_sample
