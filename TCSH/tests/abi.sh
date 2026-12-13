#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
g++ -std=c++17 -shared -fPIC -Ibuild/source/vendor/cuda_djezo -Ibuild/source/vendor/opencl \
    tests/mock_cuda.cpp -o "$tmp/libcuda.so.1"
PYTHONPATH=hiveos python3 -B - "$tmp" <<'PY'
import os, sys, struct, subprocess, proof
from pathlib import Path
p = Path(sys.argv[1]) / 'indices'
hex_proof = Path('tests/proof.hex').read_text().strip()
n = int(hex_proof, 16)
p.write_bytes(struct.pack('<512I', *((n >> (21*i)) & 0x1fffff for i in range(511,-1,-1))))
env = dict(os.environ, LD_LIBRARY_PATH=sys.argv[1], TCASH_MOCK_INDICES=str(p))
for case in [[], [sys.executable,'-B','hiveos/driver.py']]:
    cmd = case+['build/tcash-pool-cuda']
    assert subprocess.check_output(cmd+['--devices'],env=env,timeout=10).startswith(b'0 '+b'33'*16+b' ')
    out = subprocess.check_output(cmd+['0','0'], input=(proof.V1.hex()+'\n').encode(),env=env,timeout=10)
    assert out.decode().splitlines() == ['solution '+hex_proof, 'done']
    print('Offline driver ABI passed:',cmd)
PY

