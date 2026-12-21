"""Resolve visible CUDA ordinals once, without starting a CUDA context.

The driver interprets the original CUDA_VISIBLE_DEVICES and CUDA_DEVICE_ORDER.
NVML indices are for diagnostics only, never for selecting a card.
"""
import ctypes as C
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import UUID


MAP_FILE = Path(__file__).resolve().with_name('.gpu-map.json')
PCI = re.compile(r'([0-9a-fA-F]{4,8}):([0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7])')
GPU = re.compile(r'GPU-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')


def _pci(text):
    match = PCI.fullmatch(text)
    if not match:
        raise ValueError('Bus PCI NVIDIA illisible : ' + text)
    return '{:04x}:{}'.format(int(match[1], 16), match[2].lower())


def _inventory():
    """A single nvidia-smi call at startup, independent of CUDA ordering."""
    try:
        text = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=index,pci.bus_id,uuid,driver_version,name',
             '--format=csv,noheader,nounits'], timeout=12, universal_newlines=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError('Inventaire NVIDIA inaccessible : {}'.format(exc))
    rows, drivers = {}, set()
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = [s.strip() for s in line.split(',', 4)]
        if len(fields) != 5:
            raise RuntimeError('Inventaire NVIDIA incomplet.')
        index, pci, uid, version, name = fields
        uid = uid[:4] + uid[4:].lower()
        major = version.split('.')[0]
        if not (index.isdigit() and GPU.fullmatch(uid) and major.isdigit()) or uid in rows:
            raise RuntimeError('Pilote, indice ou UUID NVIDIA invalide ou dupliqué.')
        drivers.add(int(major))
        rows[uid] = dict(uuid=uid, pci=_pci(pci), name=name, index=int(index))
    if len(drivers) != 1 or len({r['index'] for r in rows.values()}) != len(rows):
        raise RuntimeError('Inventaire NVIDIA vide ou incohérent.')
    return drivers.pop(), rows


def _visible():
    """Driver API enumeration only. No cuCtxCreate or primary context retain."""
    try:
        cuda = C.CDLL('libcuda.so.1')

        def check(func, *args):
            code = func(*args)
            if code:
                raise RuntimeError('{} a renvoyé CUDA {}. Vérifier le pilote et le masque.'
                                   .format(func.__name__, code))

        check(cuda.cuInit, 0)
        count = C.c_int()
        check(cuda.cuDeviceGetCount, C.byref(count))
        if not 0 < count.value <= 256:
            raise RuntimeError('Aucune carte CUDA visible ou inventaire invalide.')
        get_uuid = getattr(cuda, 'cuDeviceGetUuid_v2', None) or cuda.cuDeviceGetUuid
        devices = []
        for ordinal in range(count.value):
            handle, pci, raw = C.c_int(), C.create_string_buffer(32), C.create_string_buffer(16)
            check(cuda.cuDeviceGet, C.byref(handle), ordinal)
            check(cuda.cuDeviceGetPCIBusId, pci, len(pci), handle)
            check(get_uuid, raw, handle)
            devices.append(('GPU-' + str(UUID(bytes=raw.raw)), _pci(pci.value.decode('ascii'))))
        return devices
    except (OSError, AttributeError) as exc:
        raise RuntimeError('Pilote CUDA inaccessible : {}'.format(exc))


def discover(ids):
    """Return requested CUDA ordinals, major driver version and ordinal -> physical GPU."""
    if os.getenv('CUDA_DEVICE_ORDER', 'FASTEST_FIRST') not in ('PCI_BUS_ID', 'FASTEST_FIRST'):
        raise ValueError('CUDA_DEVICE_ORDER invalide.')
    driver, inventory = _inventory()
    value = os.getenv('CUDA_VISIBLE_DEVICES')
    mask = value.split(',') if value is not None else []
    # CUDA can silently truncate a mask at an invalid token. Reject the entire
    # request instead. Check UUID prefixes across the full physical inventory.
    if len(set(mask)) != len(mask):
        raise ValueError('CUDA_VISIBLE_DEVICES contient des doublons.')
    for token in mask:
        if re.fullmatch(r'0|[1-9][0-9]{0,2}', token) and int(token) < len(inventory):
            continue
        if not re.fullmatch(r'GPU-[0-9a-f][0-9a-f-]*', token) or sum(
                uid.startswith(token) for uid in inventory) != 1:
            raise ValueError('CUDA_VISIBLE_DEVICES vide, invalide ou ambigu. Utiliser des GPU entiers.')
    visible = _visible()
    if mask and len(mask) != len(visible):
        raise RuntimeError('CUDA_VISIBLE_DEVICES tronqué ou ignoré par le pilote.')
    cards = {}
    seen = set()
    for ordinal, (uid, pci) in enumerate(visible):
        row = inventory.get(uid)
        if not row or pci != row['pci'] or pci in seen:
            raise RuntimeError('CUDA {} : UUID et bus PCI incohérents ou dupliqués.'.format(ordinal))
        if mask and mask[ordinal].startswith('GPU-') and not uid.startswith(mask[ordinal]):
            raise RuntimeError('Ordre des UUID différent du masque CUDA_VISIBLE_DEVICES.')
        seen.add(pci)
        cards[ordinal] = row
    expected = list(ids) if ids else list(range(len(cards)))
    if not expected or len(set(expected)) != len(expected) or not set(expected).issubset(cards):
        raise ValueError('Sélection GPU absente, dupliquée ou hors du masque CUDA.')
    return expected, driver, {i: cards[i] for i in expected}


def save(mapping):
    """Publish the active miner's view once, for separate h-stats processes."""
    with tempfile.NamedTemporaryFile(mode='w', dir=str(MAP_FILE.parent), delete=False) as fp:
        json.dump(mapping, fp)
        fp.write('\n')
    os.replace(fp.name, str(MAP_FILE))


def load():
    """On a missing or invalid map, omit sensors instead of guessing their order."""
    try:
        data = json.loads(MAP_FILE.read_text())
        rows = {}
        for key, row in data.items():
            idx = int(key)
            if not isinstance(row, dict) or not GPU.fullmatch(row['uuid']) or idx in rows:
                return {}
            row['pci'] = _pci(row['pci'])
            rows[idx] = row
        if any(len({r[k] for r in rows.values()}) != len(rows) for k in ('uuid', 'pci')):
            return {}
        return rows
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return {}
