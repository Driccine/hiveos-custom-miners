#!/usr/bin/env bash
# Sourced by the HiveOS agent. Missing or expired data is not a GPU sample.
khs=0
stats=null
athosolo_stats() {
    local dir sample
    dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    if sample=$(python3 -B - "$dir/rate.txt" "${CUSTOM_VERSION:-1.0.1_hive.1}" <<'PY'
import json
import os
import re
import sys
import time

try:
    with open(sys.argv[1], 'rb') as f:
        data = f.read(24)
        age = time.time() - os.fstat(f.fileno()).st_mtime
except OSError:
    sys.exit(0)

if 0 <= age <= 25 and re.fullmatch(rb'[0-9]{1,20}\n?', data):
    rate = int(data)
    sample = {'hs': [rate], 'hs_units': 'hs', 'algo': 'sha3-384', 'ver': sys.argv[2]}
    print('{}.{:03d}'.format(*divmod(rate, 1000)), json.dumps(sample, separators=(',', ':')))
PY
    ) && [[ -n $sample ]]; then
        IFS=' ' read -r khs stats <<< "$sample"
    fi
    return 0
}
athosolo_stats
