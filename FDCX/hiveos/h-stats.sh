#!/usr/bin/env bash
khs=0
stats=null
if fdcx_sample=$(python3 "$(dirname -- "${BASH_SOURCE[0]}")/hiveos.py" stats \
    "${CUSTOM_CONFIG_FILENAME:-/hive/miners/custom/fdcx-gpu/args.json}"); then
    read -r khs stats <<< "$fdcx_sample"
fi
unset fdcx_sample
