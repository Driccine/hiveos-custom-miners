#!/usr/bin/env bash
# Sourced by the HiveOS agent. Missing or expired data is not a GPU sample.
khs=0
stats=null
athosolo_stats() {
    local dir sample
    dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 0
    if sample=$(python3 -B - "$dir" "${CUSTOM_VERSION:-1.0.1_hive.3}" <<'PY'
import json
import os
import re
import stat
import sys
import time

def read(name, limit):
    fd = os.open(os.path.join(sys.argv[1], name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError
        data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError
        return data, info.st_mtime


def rates():
    try:
        mode, _ = read('vm-mode', 8)
    except FileNotFoundError:
        mode = b''
    if mode in (b'', b'vm\n'):
        data, timestamp = read('rate.txt', 21)
        if 0 <= time.time() - timestamp <= 25 and re.fullmatch(rb'[0-9]{1,20}\n?', data):
            return {'hs': [int(data)]}
        raise ValueError
    if mode != b'vm auto\n':
        match = re.fullmatch(rb'vm ([1-9][0-9]{0,2})\n', mode)
        if not match or int(match[1]) > 255:
            raise ValueError

    data, _ = read('rate.json', 65536)
    rows = json.loads(data)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError
    now = time.time()
    speeds, buses = [], []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or type(row['index']) is not int or row['index'] != index:
            raise ValueError
        pci = re.fullmatch(r'(?:[0-9a-f]{4}|[0-9a-f]{8}):([0-9a-f]{2}):[01][0-9a-f]\.[0-7]',
                           row['pci'], re.I)
        if not pci:
            raise ValueError
        buses.append(int(pci[1], 16))
        hs, ts = row['hs'], row['ts']
        if hs is not None and (type(hs) is not int or not 0 <= hs < 10**20):
            raise ValueError
        if ts is not None and type(ts) not in (int, float):
            raise ValueError
        fresh = ts is not None and 0 <= now - ts <= 25
        speeds.append(hs if fresh and hs is not None else 0)
    return {'hs': speeds, 'bus_numbers': buses}


try:
    sample = rates()
except (OSError, ValueError, RecursionError, KeyError, TypeError, OverflowError):
    sys.exit(0)
sample.update(hs_units='hs', algo='sha3-384', ver=sys.argv[2])
print('{}.{:03d}'.format(*divmod(sum(sample['hs']), 1000)), json.dumps(sample, separators=(',', ':')))
PY
    ) && [[ -n $sample ]]; then
        IFS=' ' read -r khs stats <<< "$sample"
    fi
    return 0
}
athosolo_stats
