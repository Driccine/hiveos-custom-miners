"""HiveOS configuration, NVIDIA inventory and atomic telemetry snapshots."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
VERSION = '0.5.0_hive.1'
POOL = 'stratum+tcp://pool.tcash.one:3334'
ALGO = 'equihash'
SNAP = ROOT / 'status.json'


def atomic(path, value):
    with tempfile.NamedTemporaryFile('w', dir=str(path.parent), delete=False) as f:
        json.dump(value, f, separators=(',', ':'), allow_nan=False)
    os.chmod(f.name, 0o644)  # Only public payout data and telemetry.
    os.replace(f.name, str(path))


def remove(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def configuration(template, url, extra, rig):
    user, _, worker = template.strip().partition('.')
    if not re.fullmatch(r'(?:tcpq1|tcu1)[a-z0-9]{24,600}', user):
        raise ValueError('Set a public Mainnet tcpq1... or tcu1... address in the TCSH wallet.')
    if not worker or worker == '%WORKER_NAME%':
        worker = rig or socket.gethostname()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', worker):
        raise ValueError('Worker name: 1-48 alphanumeric characters, hyphens or underscores.')
    url = url.strip() or POOL
    if '://' not in url:
        url = 'stratum+tcp://' + url
    u = urlsplit(url)
    if (u.scheme != 'stratum+tcp' or not u.hostname or not u.port or u.username is not None
            or u.query or u.fragment or u.path not in ('', '/')
            or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', u.hostname)):
        raise ValueError('Expected stratum+tcp://pool.tcash.one:3334')
    if u.hostname.endswith('tcash.one') and (u.hostname != 'pool.tcash.one' or u.port != 3334):
        raise ValueError('TCASH Mainnet GPU port is pool.tcash.one:3334')
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument('--devices', default='all')
    ap.add_argument('--backend', choices=['auto', 'native', 'driver'], default='auto')
    opts = ap.parse_args(shlex.split(extra))
    devices = None
    if opts.devices != 'all':
        if not re.fullmatch(r'\d{1,3}(,\d{1,3})*', opts.devices):
            raise ValueError('Expected --devices 0,1,2 or --devices all')
        devices = [int(s) for s in opts.devices.split(',')]
        if len(set(devices)) != len(devices):
            raise ValueError('Duplicated GPU')
    return dict(host=u.hostname, port=u.port, login=user+'.'+worker, devices=devices, backend=opts.backend)


def configure(path):
    remove(path)  # Never mine to the previous wallet on a bad update.
    conf = configuration(os.getenv('CUSTOM_TEMPLATE', ''), os.getenv('CUSTOM_URL', ''),
                         os.getenv('CUSTOM_USER_CONFIG', ''), os.getenv('RIG_NAME', ''))
    atomic(path, conf)
    print('TCSH configuration OK: {}:{} / {}'.format(conf['host'], conf['port'], conf['login'].split('.')[1]))


def smi():
    fields = 'index,uuid,pci.bus_id,temperature.gpu,fan.speed,power.draw,driver_version,name'
    data = subprocess.check_output(['nvidia-smi', '--query-gpu='+fields,
                                    '--format=csv,noheader,nounits'], timeout=6).decode()
    def number(x):
        try:
            n = float(x)
            return n if math.isfinite(n) else None
        except ValueError:
            return None
    rows = {}
    for idx, uuid, pci, temp, fan, power, driver, name in csv.reader(data.splitlines(), skipinitialspace=True):
        key = uuid.lower().replace('gpu-', '').replace('-', '')
        rows[key] = dict(index=int(idx), bus=int(pci.split(':')[-2], 16), temp=number(temp),
                         fan=number(fan), power=number(power), driver=driver, name=name)
    return rows


def inventory(cmd, selected, gpu_rows):
    result = subprocess.run(cmd + ['--devices'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace').strip()[-600:] or 'CUDA inventory failed')
    devices = []
    for line in result.stdout.decode(errors='replace').splitlines():
        m = re.fullmatch(r'(\d+) ([0-9a-fA-F]{32}) (.+)', line.strip())
        if not m:
            continue
        uuid = m[2].lower()
        if uuid not in gpu_rows:
            raise RuntimeError('CUDA / nvidia-smi UUID mismatch')
        dev = dict(gpu_rows[uuid], cuda=int(m[1]), uuid=uuid)
        if selected is None or dev['index'] in selected:
            devices.append(dev)
    found = {g['index'] for g in devices}
    expected = set(selected) if selected is not None else {g['index'] for g in gpu_rows.values()}
    if not devices or found != expected or len(found) != len(devices):
        raise RuntimeError('Expected NVIDIA GPU indices {}, got {}'.format(sorted(expected), sorted(found)))
    return sorted(devices, key=lambda g: g['index'])


def snapshot(devices, uptime, rates, accepted, rejected, state):
    obj = dict(hs=rates, hs_units='hs', uptime=int(uptime), ver=VERSION, algo=ALGO,
               ar=[sum(accepted), sum(rejected)], bus_numbers=[g['bus'] for g in devices])
    for key in ('temp', 'fan', 'power'):
        values = [g.get(key) for g in devices]
        if any(v is not None for v in values):
            obj[key] = values
    return dict(ts=time.time(), stats=obj, state=state, accepted=accepted, rejected=rejected,
                indices=[g['index'] for g in devices])


def read_stats(path):
    try:
        data = json.loads(path.read_text())
        stats = data['stats']
        rates = stats['hs']
        if (not -5 <= time.time()-data['ts'] <= 35 or not rates
                or len(rates) != len(stats['bus_numbers']) or len(stats['ar']) != 2
                or any(not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0 for x in rates)):
            return '0 null'
        return '{:.8f} {}'.format(sum(rates)/1000, json.dumps(stats, separators=(',', ':'), allow_nan=False))
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        return '0 null'


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'stats':
            print(read_stats(SNAP))
        elif sys.argv[1] == 'config':
            configure(Path(sys.argv[2]))
    except (ValueError, OSError) as exc:
        sys.exit('TCSH: ' + str(exc))

