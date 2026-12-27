#!/usr/bin/env bash
# Read-only Linux diagnostic. Also usable from /tmp on rigs with hive.2.
set -eu
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ! -f $dir/h-manifest.conf ]]; then dir=/hive/miners/custom/athosolo; fi
exec python3 -IB - "$dir" "$@" <<'PY'
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

PROC = Path('/proc')
BASE = Path(sys.argv[1])
HZ = os.sysconf('SC_CLK_TCK')


def local(name, limit):
    fd = os.open(BASE / name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError
        return data


def version():
    try:
        m = re.search(rb'^CUSTOM_VERSION=([0-9.]+_hive[.][0-9]+)$',
                      local('h-manifest.conf', 4096), re.M)
        if m:
            return m[1].decode()
    except (OSError, ValueError):
        pass
    return '?'


def rates():
    try:
        rows = json.loads(local('rate.json', 65536))
        if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
            return None
        now = time.time()
        active = total = 0
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or row.get('index') != i:
                return None
            hs, ts = row['hs'], row['ts']
            if type(hs) is not int or not 0 <= hs < 10**20 or type(ts) not in (int, float):
                return None
            if hs and 0 <= now - ts <= 25:
                active += 1
                total += hs
        return active, len(rows), total
    except (OSError, ValueError, KeyError, OverflowError, RecursionError):
        return None


def cpu():
    # guest and guest_nice are already accounted for in user and nice.
    with (PROC / 'stat').open('rb') as f:
        return list(map(int, f.readline().split()[1:9]))


def global_cpu(start, end):
    d = [max(0, b - a) for a, b in zip(start, end)]
    if not sum(d) or len(d) != 8:
        return 'CPU global indisponible'
    busy = sum(d[:3]) + d[5] + d[6]
    return 'CPU global %.1f %% | iowait %.1f %%' % (100 * busy / sum(d), 100 * d[4] / sum(d))


def load():
    return ' / '.join((PROC / 'loadavg').read_text().split()[:3])


def fields(path):
    # Linux stat field 3 is the state. Task names can contain spaces and ')'.
    return (path / 'stat').read_bytes().rsplit(b') ', 1)[1].split()


def miners():
    ticks = {}
    running = blocked = 0
    for p in PROC.iterdir():
        if not p.name.isdigit():
            continue
        try:
            if (p / 'comm').read_bytes().strip() != b'atho-mine':
                continue
            row = fields(p)
            if row[0] == b'Z':
                continue
            # Process stat includes all threads. Start time protects against PID reuse.
            ticks[(p.name, row[19])] = int(row[11]) + int(row[12])
            for task in (p / 'task').iterdir():
                try:
                    state = fields(task)[0]
                    running += state == b'R'
                    blocked += state == b'D'
                except (OSError, IndexError):
                    continue
        except (OSError, IndexError, ValueError):
            continue
    return ticks, running, blocked


def main():
    arg = sys.argv[2] if len(sys.argv) > 2 else '60'
    if len(sys.argv) > 3 or not re.fullmatch('[0-9]{1,4}', arg) or not 1 <= int(arg) <= 3600:
        sys.exit('Utilisation : bash h-load.sh [1 à 3600 secondes]')
    seconds = int(arg)
    print('ATHO %s | %d CPU logiques | mesure %d s' % (version(), os.cpu_count() or 0, seconds))
    print('LA 1/5/15 min début |', load(), flush=True)
    first, _, _ = miners()
    base = cpu()
    start = time.monotonic()
    changed = False
    r = d = 0
    samples = []
    for i in range(1, seconds + 1):
        time.sleep(max(0, start + i - time.monotonic()))
        last, nr, nd = miners()
        changed |= first.keys() != last.keys()
        r += nr
        d += nd
        sample = rates()
        if sample is not None:
            samples.append(sample)
    elapsed = time.monotonic() - start
    print('LA 1/5/15 min fin   |', load())
    print(global_cpu(base, cpu()))
    if changed:
        print('Mesure perturbée par un démarrage, arrêt ou redémarrage du mineur. Refaire le test.')
    elif not first:
        print('Aucun processus atho-mine détecté.')
    else:
        delta = sum(last.values()) - sum(first.values())
        print('atho-mine | %d processus | CPU moyen %.2f cœur(s) | threads moyens R %.2f / D %.2f'
              % (len(last), delta / HZ / elapsed, r / seconds, d / seconds))
    if samples:
        avg = sum(s[2] for s in samples) / len(samples) / 1e6
        active, count, _ = samples[-1]
        print('Débit moyen relevé %.3f MH/s | GPU actifs au dernier relevé %d/%d | relevés %d/%d'
              % (avg, active, count, len(samples), seconds))
        if len(samples) != seconds or any(a != n or n != count for a, n, _ in samples):
            print('Débit incomplet ou GPU sans mesure récente. Vérifier la stabilité avant comparaison.')
    else:
        print('Débit indisponible dans rate.json.')


if __name__ == '__main__':
    main()
PY
