"""Read PowMachina's latest 30-second GPU report without persisting state."""
import json
import os
import re
import ctypes as C
import signal
import gpu_map
import sys
import time


VERSION = '1.0.2_hive.3'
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


def sensors(rows):
    """NVML by full UUID, never by ordinal. No nvidia-smi subprocess per poll."""
    empty = [(None, None)] * len(rows)
    try:
        nv = C.CDLL('libnvidia-ml.so.1')
        if nv.nvmlInit_v2() != 0:
            return empty
        try:
            result = []
            for row in rows:
                handle = C.c_void_p()
                if nv.nvmlDeviceGetHandleByUUID(row['uuid'].encode('ascii'), C.byref(handle)):
                    result.append((None, None))
                    continue
                temp, fan = C.c_uint(), C.c_uint()
                ok_t = nv.nvmlDeviceGetTemperature(handle, 0, C.byref(temp)) == 0
                ok_f = nv.nvmlDeviceGetFanSpeed(handle, C.byref(fan)) == 0
                result.append((temp.value if ok_t else None, fan.value if ok_f else None))
            return result
        finally:
            nv.nvmlShutdown()
    except (OSError, AttributeError):
        return empty


def telemetry(indices):
    """The miner logs launch-time CUDA ordinals, independently of h-stats' environment."""
    mapping = gpu_map.load()
    if not indices or not set(indices).issubset(mapping):
        return {}
    rows = [mapping[i] for i in indices]
    buses = [int(row['pci'].split(':')[1], 16) for row in rows]
    # Hive reports only the bus byte, which can collide across PCI domains.
    result = {'bus_numbers': buses} if len(buses) == len(set(buses)) else {}
    values = sensors(rows)
    for n, field in enumerate(('temp', 'fan')):
        column = [pair[n] for pair in values]
        if any(value is not None for value in column):
            result[field] = column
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
    signal.alarm(4)  # Bound a stuck telemetry read in standalone h-stats.
    print(read_stats(sys.argv[1]))
