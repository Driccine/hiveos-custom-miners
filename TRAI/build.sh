#!/usr/bin/env bash
# Build from immutable upstream revision, without changing system drivers or installing anything.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
revision=7eaf02329a3a5d07e3393a46a1ff23106fe14b7e
upstream=https://github.com/Tenrai-Technologies-Official/tenrai.git
name=tenrai-miner-opt
version=0.1.0_hive.1
out=${1:-"$here/dist"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
[[ $(uname -m) == x86_64 ]] || { echo "Build x86_64 requis" >&2; exit 1; }
for cmd in git cargo rustc python3 sha256sum tar readelf; do
  command -v "$cmd" >/dev/null || { echo "Dépendance manquante: $cmd" >&2; exit 1; }
done
for file in "$name-$version.tar.gz" "$name-$version-source.tar.gz" "tenrai-miner-baseline-$version" SHA256SUMS build-info.txt; do
  [[ ! -e "$out/$file" ]] || { echo "Refus d'écraser $out/$file" >&2; exit 1; }
done
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
repo="$work/upstream"
git init -q "$repo"
git -C "$repo" remote add origin "$upstream"
git -C "$repo" fetch --depth 1 origin "$revision"
git -C "$repo" checkout --detach FETCH_HEAD
[[ $(git -C "$repo" rev-parse HEAD) == "$revision" ]]
git -C "$repo" status --porcelain
# Both builds use the same Rust toolchain/dependencies and flags.
export CARGO_TARGET_DIR="$work/target"
(
 cd "$repo"
 cargo build --locked --release -p tenrai-miner
)
cp "$CARGO_TARGET_DIR/release/tenrai-miner" "$work/baseline"
for patch in "$here/patches/cpu.patch" "$here/patches/cuda.patch" "$here/tests/shares.patch"; do
  git -C "$repo" apply --check "$patch"
  git -C "$repo" apply "$patch"
done
(
 cd "$repo"
 cargo test --locked --release -p tenrai-tenq --lib
 cargo test --locked --release -p tenrai-miner --bin tenrai-miner
 cargo build --locked --release -p tenrai-miner
 "$CARGO_TARGET_DIR/release/tenrai-miner" --help > "$work/help.txt"
)
# Runtime NVRTC 12.4 is supplied by the rig; no unverified proprietary libraries bundled.
stage="$work/stage/$name"
mkdir -p "$stage"
install -m 755 "$CARGO_TARGET_DIR/release/tenrai-miner" "$stage/tenrai-miner"
for file in "$here"/hiveos/h-*.sh; do install -m 755 "$file" "$stage/"; done
install -m 644 "$here/hiveos/h-manifest.conf" "$stage/"
cp "$repo/LICENSE" "$repo/NOTICE" "$stage/"
cp "$here/README.md" "$stage/README.md"
mkdir -p "$stage/bench" "$stage/tests"
cp "$here/bench/benchmark.py" "$here/bench/README.md" "$stage/bench/"
cp "$here/tests/shares_gate.py" "$here/tests/shares-validation.md" "$stage/tests/"
{
  echo "upstream=$upstream"
  echo "revision=$revision"
  echo "package=$name-$version"
  echo "experimental=true"
  echo "build_os:"
  cat /etc/os-release
  (cd "$repo" && rustc -Vv && cargo -V)
  echo "Required symbol versions (verify on target rig):"
  readelf --version-info "$stage/tenrai-miner"
  echo "Patch checksums:"
  sha256sum "$here"/patches/*.patch "$here/tests/shares.patch"
} > "$work/build-info.txt"
cp "$work/build-info.txt" "$stage/"
tar -C "$work/stage" -czf "$work/$name-$version.tar.gz" "$name"
tar -C "$repo" --exclude=.git -czf "$work/$name-$version-source.tar.gz" .
cp "$work/baseline" "$out/tenrai-miner-baseline-$version"
chmod 755 "$out/tenrai-miner-baseline-$version"
cp "$work/$name-$version.tar.gz" "$work/$name-$version-source.tar.gz" "$work/build-info.txt" "$out/"
(cd "$out" && sha256sum "$name-$version.tar.gz" "$name-$version-source.tar.gz" "tenrai-miner-baseline-$version" build-info.txt > SHA256SUMS)
echo "Build terminé. Aucun test GPU/pool ni publication effectués."
