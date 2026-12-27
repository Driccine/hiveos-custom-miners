#!/usr/bin/env bash
# Host: x86-64 Linux with Docker, Rustup, curl, binutils, jq and Python 3.
# The build container has no GitHub credentials and never connects to mainnet.
set -euo pipefail
cd "$(dirname "$0")"
test "$(uname -m)" = x86_64
mkdir -p build
work=$(mktemp -d "$PWD/build/compile.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
base=https://github.com/Atho-Labs/Atho-Core/releases/download/v1.0.1
name=atho-v1.0.1-source.tar.gz
sum=ec55ecbd2248eaebfc188b1b591d08d6b66f62416f5a37ab074714546f011aa3
curl --proto '=https' --proto-redir '=https' -fLsS --retry 4 --max-time 240 "$base/$name" -o "$work/$name"
echo "$sum  $work/$name" | sha256sum -c -
mkdir "$work/src" "$work/out"
tar -xzf "$work/$name" --no-same-owner -C "$work/src"
mapfile -t roots < <(find "$work/src" -path '*/crates/atho-node/src/mining_backend.rs' -type f)
test "${#roots[@]}" -eq 1
root=${roots[0]%/crates/atho-node/src/mining_backend.rs}
(cd "$root"
 echo 'c771dc8960c64ec209969b79c8898d706a1c1bad1fc8fc11c7a7e709cab540bc  crates/atho-node/src/mining_backend.rs' | sha256sum -c -
 grep -q 'channel = "1.95.0"' rust-toolchain.toml
 patch --batch --fuzz=0 -p1
) < gpu-only.patch

rustup toolchain install 1.95.0 --profile minimal --no-self-update
rust=$(dirname "$(dirname "$(rustup which --toolchain 1.95.0 rustc)")")
docker build --pull -t athosolo-builder:1.0.1 - < Dockerfile
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$rust:/rust:ro" -v "$root:/source" -v "$work/out:/output" \
  -v "$PWD/compile.sh:/compile.sh:ro" -w /source \
  -e HOME=/tmp -e CARGO_HOME=/tmp/cargo -e CARGO_TARGET_DIR=/tmp/target \
  athosolo-builder:1.0.1 bash /compile.sh
for bin in athod atho-mine atho-cli; do
  file "$work/out/bin/$bin"
  readelf -d "$work/out/bin/$bin" | grep NEEDED
  ver=$(readelf -V "$work/out/bin/$bin" | grep -oE 'GLIBC_[0-9.]+' | sort -Vu | tail -1)
  echo "$bin max $ver"
  test "$(printf '%s\n' "$ver" GLIBC_2.31 | sort -V | tail -1)" = GLIBC_2.31
done
bash package.sh "$work/out"
