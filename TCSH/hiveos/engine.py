"""Install the original, pinned TCASH CUDA solver without running the GUI."""
import hashlib
import os
import platform
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
VERSION = '0.5.0'
SHA = '046e31ca23919b9bfaca6cec4c883ba70aa47c17a3ff0150ec7d119f237a2ca1'
FILE = 'TCASH-Desktop-{}-linux-x64.AppImage'.format(VERSION)
URL = 'https://releases.tcash.one/desktop/v{}/{}'.format(VERSION, FILE)
WORKER = 'tcash-pool-cuda'
MEMBER = 'resources/miner-bundle/' + WORKER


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


def extract(image, folder):
    if digest(image) != SHA:
        raise ValueError('Invalid TCASH Desktop SHA-256. Refusing extraction.')
    image.chmod(0o700)
    for pattern in ([MEMBER], []):
        try:
            subprocess.run([str(image), '--appimage-extract'] + pattern, cwd=str(folder),
                           stdout=subprocess.DEVNULL, check=True, timeout=150)
        except (OSError, subprocess.SubprocessError) as e:
            print('AppImage extraction:', e)
        root = folder / 'squashfs-root'
        files = list(root.rglob(WORKER)) if root.is_dir() else []
        if len(files) == 1 and files[0].is_file() and not files[0].is_symlink():
            return files[0]
    raise RuntimeError('No CUDA worker in AppImage. Check free space and execution permissions.')


def install(folder=BASE):
    if platform.machine() not in ('x86_64', 'amd64') or platform.system() != 'Linux':
        raise RuntimeError('Linux x86-64 required')
    cache = folder / ('runtime-' + SHA[:12])
    cache.mkdir(mode=0o700, exist_ok=True)
    target, stamp = cache / WORKER, cache / 'worker.sha256'
    if (target.is_file() and not target.is_symlink() and stamp.is_file() and
            stamp.read_text().strip() == digest(target)):
        return target
    with tempfile.TemporaryDirectory(dir=str(cache)) as tmp:
        tmp = Path(tmp).resolve()
        image = tmp / FILE
        if (folder / FILE).is_file():
            shutil.copyfile(str(folder / FILE), str(image))
        else:
            print('Downloading verified TCASH Desktop v{} for its CUDA worker only...'.format(VERSION), flush=True)
            subprocess.run(['curl', '-q', '--fail', '--location', '--show-error', '--silent',
                            '--proto', '=https', '--proto-redir', '=https', '--retry', '3',
                            '--connect-timeout', '15', '--max-time', '600',
                            '--output', str(image), URL], check=True)
        worker = extract(image, tmp)
        abi(worker)
        worker.chmod(0o755)
        (tmp / 'sha').write_text(digest(worker) + '\n')
        os.replace(str(worker), str(target))
        os.replace(str(tmp / 'sha'), str(stamp))
    return target


if __name__ == '__main__':
    abi(install())
