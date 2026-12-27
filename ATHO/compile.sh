#!/usr/bin/env bash
# Runs inside the unprivileged 20.04 build container. Keep upstream rustflags.
set -euo pipefail
rustc -V | grep -F 'rustc 1.95.0 '
export CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
export CARGO_NET_RETRY=5 CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse
rustc --edition 2021 --test crates/atho-node/src/work_slot.rs -o /tmp/test-worker-intervals
/tmp/test-worker-intervals
cargo build --locked -j 4 --release -p atho-node --features gpu-native \
    --bin atho-mine --bin athod --bin atho-cli
mkdir -p /output/bin /output/licenses
for name in athod atho-cli atho-mine; do
    install -m755 "$CARGO_TARGET_DIR/release/$name" /output/bin/
    strip --strip-unneeded "/output/bin/$name"
    ldd "/output/bin/$name" | tee /tmp/libs
    if grep -Fq 'not found' /tmp/libs; then exit 1; fi
done
install -m644 crates/atho-node/native/gpu/sha3_384.cl /output/bin/
cp LICENSE Cargo.lock /output/
cp --parents vendor/fn-dsa/{LICENSE,UPSTREAM.md} vendor/fips205/{LICENSE-MIT,LICENSE-APACHE,ATHO_PROVENANCE.md} /output/licenses/
python3 - <<'PY'
from pathlib import Path
import shutil
for directory in Path('/tmp/cargo/registry/src').glob('*/*'):
    for path in directory.iterdir():
        if path.name.upper().startswith(('LICENSE','LICENCE','COPYING','NOTICE','COPYRIGHT','UNLICENSE')) and path.is_file():
            dest=Path('/output/licenses/registry') / directory.name / path.name
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,dest)
PY
# Offline checks only. The runner has no GPU.
cd /output/bin
./athod --version | tee /tmp/version
grep -Fq '1.0.1' /tmp/version
./atho-mine --help
./atho-cli --help
ATHO_GPU_KERNEL_PATH="$PWD/sha3_384.cl" ./atho-mine --network mainnet --backend gpu --probe-gpu | tee /tmp/probe
grep -q '^gpu_usable=' /tmp/probe

ATHO_GPU_PCI=0000:01:00.0 ATHO_GPU_KERNEL_PATH="$PWD/sha3_384.cl" ./atho-mine --network mainnet --backend gpu --probe-gpu > /tmp/pciprobe
grep -q '^gpu_usable=false' /tmp/pciprobe
