#!/usr/bin/env python3
"""Verify release layout/provenance and write checksums, without claiming GPU tests."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import sys
import tarfile


def verify(directory, profile='cuda124'):
    profiles = {
        'cuda124': ('1.2.7_hive.1', '12.4.1'),
        'cuda128': ('1.2.7_cuda12.8_hive.1', '12.8.1'),
    }
    if profile not in profiles:
        raise ValueError('Unknown CUDA profile: ' + profile)
    version, cuda = profiles[profile]
    package = directory / ('nember-gpu-' + version + '.tar.gz')
    required = ('nember-source-1.2.7.tar.gz', 'BUILD.json', 'ABI.txt',
                'BUILD-REPORTS.tar.gz', 'FLIGHT-SHEET.md', 'RELEASE-NOTES.md')
    for name in required:
        if not (directory / name).is_file() or (directory / name).stat().st_size == 0:
            raise ValueError('Missing release file: ' + name)
    metadata = json.loads((directory / 'BUILD.json').read_text())
    expected = {
        'upstream_commit': 'f73165a8da4d3ab8bfb6cd893684494f4b3ec545',
        'cuda_version': cuda,
        'upstream_version': '1.2.7',
        'gpu_mining_tested': False,
        'pool_shares_tested': False,
        'emberpow_cpu_vectors_passed': profile == 'cuda124',
    }
    if profile == 'cuda128':
        expected.update({
            'provenance_kind': 'upstream-binary-wrapper',
            'upstream_archive_sha256': '4789dc44f33549db0296427c338275ecd38a9932bab6bcff0490bd6c8f577e19',
            'binary_sha256': '2573eb244b62ee7b409c2624ef7dd99f9f5f1c80c7f19aebcd6608d7f79031ce',
            'emberpow_cpu_vectors_tested': False,
        })
        if 'sm_120' not in metadata.get('cuda_targets', []):
            raise ValueError('Missing inspected Blackwell machine code sm_120')
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise ValueError('Unexpected build provenance: ' + key)
    if tuple(map(int, metadata['glibc_min'].split('.'))) > (2, 31):
        raise ValueError('GLIBC requirement exceeds 2.31')
    with tarfile.open(package, 'r:gz') as archive:
        entries = archive.getmembers()
        for entry in entries:
            path = PurePosixPath(entry.name)
            if path.is_absolute() or '..' in path.parts or path.parts[0] != 'nember-gpu':
                raise ValueError('Unexpected path: ' + entry.name)
            if not (entry.isfile() or entry.isdir()):
                raise ValueError('Unexpected archive entry type: ' + entry.name)
        paths = {entry.name.rstrip('/') for entry in entries}
        for name in ('h-manifest.conf', 'h-config.sh', 'h-run.sh', 'h-stats.sh', 'hiveos.py',
                     'vendor/nember-miner', 'vendor/LICENSE', 'vendor/build-info.json'):
            if 'nember-gpu/' + name not in paths:
                raise ValueError('Missing HiveOS package file: ' + name)
        manifest = archive.extractfile('nember-gpu/h-manifest.conf').read().decode()
        if not re.search(r'^CUSTOM_VERSION=[\'"]?' + re.escape(version) + r'[\'"]?$', manifest, re.M):
            raise ValueError('Manifest version differs from release version')
        member = archive.getmember('nember-gpu/vendor/nember-miner')
        if member.mode & 0o111 == 0:
            raise ValueError('Miner is not executable')
        header = archive.extractfile(member).read(64)
        if len(header) < 64 or header[:6] != b'\x7fELF\x02\x01' or struct.unpack('<H', header[18:20])[0] != 62:
            raise ValueError('Miner is not a Linux x86-64 ELF binary')
        if profile == 'cuda128':
            digest = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
            if digest != metadata.get('binary_sha256'):
                raise ValueError('Packaged binary differs from inspected upstream binary')
        embedded = json.load(archive.extractfile('nember-gpu/vendor/build-info.json'))
        if embedded != metadata:
            raise ValueError('Packaged build metadata differs from release metadata')
    checksum_file = directory / 'SHA256SUMS.txt'
    lines = []
    for file in sorted(directory.iterdir()):
        if file.is_file() and file != checksum_file:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            lines.append(digest + '  ' + file.name)
    checksum_file.write_text('\n'.join(lines) + '\n')
    print('Release package, version, architecture and build provenance verified.')
    print('GPU execution and accepted shares remain untested.')


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        raise SystemExit('Usage: verify-release.py RELEASE_DIRECTORY [cuda124|cuda128]')
    verify(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) == 3 else 'cuda124')
