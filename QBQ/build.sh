#!/usr/bin/env bash
# Build the source that emitted the counters, using a glibc 2.31 target for HiveOS.
set -euo pipefail
qbq=$(cd -- "$(dirname -- "$0")" && pwd)
out=$(realpath -m "${1:-dist}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
commit=f8294bc6b2e0084b193dfb8dbf649d391b06a77dedcfbbc1f7efe944448efc44
git clone -q --depth=1 --branch v1.0.2 https://github.com/qubiqoin/qubiqoin.git "$tmp/src"
cd "$tmp/src"
[[ $(git rev-parse HEAD) == "$commit" ]]
git apply "$qbq/per-gpu.patch" "$qbq/hive-integration.patch"
cp "$qbq/hive_gpu.rs" apps/qubiqoin-miner/src/
export RUSTUP_TOOLCHAIN=1.98.0
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal
python3 -m venv "$tmp/env"
"$tmp/env/bin/pip" install --disable-pip-version-check --require-hashes -r "$qbq/build-requirements.txt"
export PATH="$tmp/env/bin:$PATH"
cargo test --locked -p qubiqoin-miner
cargo zigbuild --release --locked --target x86_64-unknown-linux-gnu.2.31 -p qubiqoin-miner
"$qbq/package.sh" "$PWD" "$PWD/target/x86_64-unknown-linux-gnu/release/qubiqoin-miner" "$out"
