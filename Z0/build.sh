#!/usr/bin/env bash
# Build the modified z0-miner on Linux x86_64. This stage never contacts a pool.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
out=$(realpath -m "${1:-build-z0}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
commit=f8e739e25091576f234e69983d4efab10f2171db
git clone --quiet --depth 1 --branch v1.0.0 https://github.com/z0-Network/z0-Miner.git "$tmp/src"
cd "$tmp/src"
test "$(git rev-parse HEAD)" = "$commit"
git apply --check "$here/per-gpu.patch"
git apply "$here/per-gpu.patch"
mkdir -p "$out"
# Save the actual corresponding source tree before cargo creates build output.
tar --exclude=.git --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$tmp" -cf - src | gzip -n > "$out/z0-source.tar.gz"
cp LICENSE NOTICE "$out/"
export RUSTUP_TOOLCHAIN=1.98.0
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal
python3 -m venv "$tmp/env"
"$tmp/env/bin/pip" install --only-binary=:all: --disable-pip-version-check --require-hashes -r "$here/build-requirements.txt"
export PATH="$tmp/env/bin:$PATH"
export CARGO_INCREMENTAL=0 CARGO_NET_GIT_FETCH_WITH_CLI=true
export RUSTFLAGS="--remap-path-prefix=$tmp=/build --remap-path-prefix=$HOME=/home/build"
opts=(--release --locked --target x86_64-unknown-linux-gnu.2.31 --no-default-features --features wgpu,cuda)
cargo zigbuild "${opts[@]}" --bin z0-miner
cargo zigbuild "${opts[@]}" --tests --message-format=json-render-diagnostics > "$tmp/tests.jsonl"
mapfile -t tests < <(jq -r 'select(.reason=="compiler-artifact" and .profile.test and .executable!=null) | .executable' "$tmp/tests.jsonl")
(( ${#tests[@]} > 0 ))
for testbin in "${tests[@]}"; do
    "$testbin" --nocapture
done
install -m 755 target/x86_64-unknown-linux-gnu/release/z0-miner "$out/z0-miner"
cd "$out"
./z0-miner --version | grep -Fx 'z0-miner 1.0.0'
./z0-miner devices --json | jq -e '(.devices | type) == "array"' >/dev/null
highest=$(objdump -T z0-miner | awk 'match($0,/GLIBC_[0-9.]+/){print substr($0,RSTART+6,RLENGTH-6)}' | sort -Vu | tail -1)
test -n "$highest"
test "$(printf '%s\n' "$highest" 2.31 | sort -V | tail -1)" = 2.31
{
    echo "z0-Network/z0-Miner v1.0.0 $commit + Z0/per-gpu.patch"
    rustc --version
    echo "Highest required GLIBC: $highest"
    objdump -p z0-miner | awk '/NEEDED/{print $2}'
    sha256sum z0-miner
} | tee BUILD.txt
sha256sum z0-miner z0-source.tar.gz BUILD.txt LICENSE NOTICE > build.sha256
