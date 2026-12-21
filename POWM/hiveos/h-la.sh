#!/usr/bin/env bash
# Diagnostic ponctuel, sans arrêt ni réglage du mineur.
set -euo pipefail
cd -- "$(dirname -- "$0")"
source ./h-manifest.conf
exec python3 -B -u - "$CUSTOM_LOG_BASENAME.log" "$@" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path.cwd()
TARGET = ROOT / 'powmachina-miner'
HZ = os.sysconf('SC_CLK_TCK')


def matches(proc):
    # Check only the executable and the launch prefix. Ignore wallet and pool arguments.
    exe = Path(os.readlink(str(proc / 'exe')))
    if exe == TARGET:
        prefix = [TARGET]
    elif exe.name == 'ld-linux-x86-64.so.2':
        prefix = [exe, '--library-path', exe.parent, TARGET]
    else:
        return False
    wanted = b'\0'.join(os.fsencode(str(x)) for x in prefix) + b'\0'
    with (proc / 'cmdline').open('rb', buffering=0) as f:
        return f.read(len(wanted)) == wanted


def find():
    found = []
    for proc in Path('/proc').iterdir():
        if proc.name.isdigit():
            try:
                if matches(proc):
                    found.append(proc)
            except OSError:
                continue
    if len(found) != 1:
        raise SystemExit('POWM | Mineur absent ou inaccessible.' if not found else
                         'POWM | Plusieurs mineurs dans ce dossier. Mesure ambiguë.')
    return found[0]


def fields(path):
    # First two proc stat fields are PID and (comm), which can contain spaces and ')'.
    return path.read_bytes().rsplit(b') ', 1)[1].split()


def counters(proc):
    row = fields(proc / 'stat')
    if not matches(proc):
        raise SystemExit('POWM | Mineur arrêté ou remplacé.')
    with open('/proc/stat', 'rb') as stream:
        cpu = [int(x) for x in stream.readline().split()[1:9]]
    # user and nice already include guest and guest_nice respectively.
    return (row[19], time.monotonic(), int(row[11]) + int(row[12]), sum(cpu), cpu[4])


def averages(first, last):
    if last[0] != first[0]:
        raise SystemExit('POWM | Le mineur a redémarré. Relancer la mesure.')
    elapsed = last[1] - first[1]
    total = last[3] - first[3]
    io = last[4] - first[4]
    cpu = 100.0 * (last[2] - first[2]) / HZ / elapsed
    return cpu, (100.0 * io / total if 0 <= io <= total and total else None)


def sample(proc):
    states = []
    for task in (proc / 'task').iterdir():
        try:
            states.append(fields(task / 'stat')[0])
        except FileNotFoundError:
            continue
    return os.getloadavg() + (states.count(b'R'), states.count(b'D'))


def report(log):
    try:
        raw = subprocess.check_output([sys.executable, '-B', 'powm_stats.py', log],
                                      stderr=subprocess.DEVNULL, timeout=5)
        speed, data = raw.split(None, 1)
        stats = json.loads(data)
        if stats:
            print('Dernier rapport | {:.2f} kH/s | shares cumulées acceptées {} | rejetées {}'
                  .format(float(speed), *stats['ar']))
            return
    except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError):
        pass
    print('Aucun rapport GPU récent disponible.')


def main(args):
    if len(args) > 2 or (len(args) == 2 and not args[1].isdigit()):
        raise SystemExit('Usage : ./h-la.sh [secondes, de 1 à 3600]')
    duration = int(args[1]) if len(args) == 2 else 60
    if not 1 <= duration <= 3600:
        raise SystemExit('Durée autorisée de 1 à 3600 secondes.')
    proc = find()
    cores = len(os.sched_getaffinity(int(proc.name)))
    print('POWM | PID {} | {} CPU logiques disponibles | mesure {} s'
          .format(proc.name, cores, duration))
    first = counters(proc)
    points = []
    for second in range(duration):
        time.sleep(max(0, first[1] + second + 1 - time.monotonic()))
        points.append(sample(proc))
    last = counters(proc)
    cpu, io = averages(first, last)
    print('Rig | LA 1/5/15 min en fin de mesure {:.2f} / {:.2f} / {:.2f}'.format(*points[-1]))
    columns = list(zip(*points))
    means = [sum(v) / len(v) for v in columns]
    io_text = 'n/d' if io is None else '{:.2f} %'.format(io)
    print('Rig | LA 1/5/15 min moyens {:.2f} / {:.2f} / {:.2f} | iowait {}'
          .format(means[0], means[1], means[2], io_text))
    print('Mineur | CPU moyen {:.2f} % (100 % = 1 CPU logique)'.format(cpu))
    print('Threads du mineur | R actifs {:.2f} (max {}) | D en attente {:.2f} (max {})'
          .format(means[3], max(columns[3]), means[4], max(columns[4])))
    report(args[0])


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, IndexError, ValueError):
        raise SystemExit('POWM | Mesure interrompue. Vérifier le mineur et les accès à /proc.')
PY
