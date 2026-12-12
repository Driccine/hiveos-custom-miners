#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
nvcc --version
nvcc -O2 -std=c++14 -shared -Xcompiler -fPIC \
  -gencode arch=compute_75,code=sm_75 \
  -gencode arch=compute_86,code=sm_86 \
  -gencode arch=compute_89,code=sm_89 \
  -gencode arch=compute_86,code=compute_86 \
  src/fill.cu -o src/libblun.so
sha256sum src/libblun.so
if [[ "${1:-}" != "--compile-only" ]]; then
  python3 src/scan.py --self-test
fi
