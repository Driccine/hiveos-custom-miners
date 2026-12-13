"""Verify the bundled build. No downloads or installation on the rig."""
import hashlib
from pathlib import Path
import re
import struct

BASE = Path(__file__).resolve().parent
WORKER = 'tcash-pool-cuda'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1048576), b''):
            h.update(chunk)
    return h.hexdigest()


def fatbin(data):
    # The driver-only worker contains one raw nvcc --fatbin (not a cudart wrapper).
    magic = b'\x50\xed\x55\xba'
    start = 0
    while True:
        off = data.find(magic, start)
        if off < 0 or off + 16 > len(data):
            raise ValueError('CUDA fatbin absent or unknown layout in ' + WORKER)
        version, head, size = struct.unpack_from('<HHQ', data, off+4)
        end = off + head + size
        if version == 1 and 16 <= head <= 256 and size > 4096 and end <= len(data):
            return data[off:end]
        start = off + 4


def abi(path):
    data = path.read_bytes()
    if data[:6] != b'\x7fELF\x02\x01' or data[18:20] != b'\x3e\x00':
        raise ValueError('Expected an ELF x86-64 TCASH worker')
    for prefix in (b'GLIBC_', b'GLIBCXX_', b'CXXABI_'):
        versions = re.findall(prefix + rb'(\d+\.\d+(?:\.\d+)?)\x00', data)
        if versions:
            ver = max(versions, key=lambda x: tuple(map(int, x.split(b'.'))))
            print((prefix + ver).decode(), end=' ')
    print('worker SHA256=' + digest(path))
    try:
        payload = fatbin(data)
        print('CUDA fatbin: {} bytes, SHA256={}'.format(len(payload), hashlib.sha256(payload).hexdigest()))
    except ValueError as e:
        print(str(e))


def installed():
    target = BASE / WORKER
    expected = (BASE / 'worker.sha256').read_text().split()[0]
    if target.is_symlink() or digest(target) != expected:
        raise RuntimeError('CUDA worker checksum mismatch. Reinstall the original archive.')
    return target

