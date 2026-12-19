"""Read PowMachina's latest 30-second GPU report without persisting state."""
import json
import os
import re
import subprocess
import sys
import time


VERSION = '1.0.0_hive.1'
MAX_AGE = 75  # Two missed reports plus scheduling slack.
TAIL = 128 * 1024
STAMP = '%Y/%m/%d %H:%M:%S'
START = 'PowMachina miner '
REPORT = re.compile(r'speed (.+) \| accepted (\d+), rejected (\d+), blocks \d+')
GPU = re.compile(r'GPU(\d{1,4}) (\d{1,16}(?:\.\d{1,2})?) ([kM]?)H/s')
SCALE = {'': 1, 'k': 1000, 'M': 1000000}


def timestamp(line):
    # Upstream uses Go log.LstdFlags in the rig's local timezone.
    return time.mktime(time.strptime(line[:19], STAMP))


def latest(log, now):
    with open(log, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not -5 <= now - info.st_mtime <= MAX_AGE:
            return None
        head = stream.read(16384)
        stream.seek(max(0, info.st_size - TAIL))
        lines = stream.read(TAIL).decode(errors='replace').splitlines()
    for line in reversed(lines):
        body = line[20:]
        if body.startswith((START, 'stopped ', 'fatal:')):
            return None
        if body.startswith('speed '):
            break
    else:
        return None

    match = REPORT.fullmatch(body)
    if not match or not -5 <= now - timestamp(line) <= MAX_AGE:
        return None
    rates = {}
    for part in match[1].split(', '):
        card = GPU.fullmatch(part)
        if not card or int(card[1]) in rates:
            return None
        rates[int(card[1])] = round(float(card[2]) * SCALE[card[3]], 2)

    stats = dict(hs=list(rates.values()), hs_units='hs', algo='MachinaHash-G',
                 ver=VERSION, ar=[int(match[2]), int(match[3])])
    for entry in reversed(head.decode(errors='replace').splitlines() + lines):
        if entry[20:].startswith(START):
            stats['uptime'] = max(0, int(now - timestamp(entry)))
            break
    stats.update(telemetry(list(rates)))
    return stats


def telemetry(indices):
    """Keep actual device ordinals even when --gpu-devices skips cards."""
    try:
        output = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=index,pci.bus_id,temperature.gpu,fan.speed',
             '--format=csv,noheader,nounits'], stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return {}
    rows = {}
    for line in output.decode(errors='replace').splitlines():
        fields = [s.strip() for s in line.split(',')]
        if len(fields) != 4 or not fields[0].isdigit():
            continue
        index, pci, temp, fan = fields
        bus = re.fullmatch(r'(?:[0-9a-fA-F]+:)?([0-9a-fA-F]{2}):[0-9a-fA-F]{2}\.\d', pci)
        rows[int(index)] = (int(bus[1], 16) if bus else None,
                            int(temp) if temp.isdigit() else None,
                            int(fan) if fan.isdigit() else None)
    mask = os.getenv('CUDA_VISIBLE_DEVICES')
    if mask is not None:
        try:
            visible = [int(s) for s in mask.split(',')]
            indices = [visible[i] for i in indices]
        except (ValueError, IndexError):
            return {}  # No safe ordinal mapping for UUIDs or an incomplete mask.
    result = {}
    for n, field in enumerate(('bus_numbers', 'temp', 'fan')):
        values = [rows[i][n] if i in rows else None for i in indices]
        if any(v is not None for v in values):
            result[field] = values
    return result


def read_stats(log):
    try:
        stats = latest(log, time.time())
        if stats:
            return '{:.8f} {}'.format(sum(stats['hs']) / 1000,
                                      json.dumps(stats, separators=(',', ':'), allow_nan=False))
    except (OSError, ValueError, OverflowError):
        pass
    return '0 null'


if __name__ == '__main__':
    print(read_stats(sys.argv[1]))
