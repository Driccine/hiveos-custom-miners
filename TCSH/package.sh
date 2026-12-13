#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ./hiveos/h-manifest.conf
tarball="$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
dir="$tmp/$CUSTOM_NAME"
mkdir -p "$dir/rebuild/build" dist
cp hiveos/*.py hiveos/h-*.sh hiveos/h-manifest.conf build/tcash-pool-cuda build/worker.sha256 README.md "$dir/"
cp -R build/source "$dir/rebuild/build/"
cp build/NVIDIA-CUDA-Toolkit.txt build.sh upstream.sha256 "$dir/rebuild/"
mkdir -p "$dir/rebuild/hiveos"
cp hiveos/engine.py "$dir/rebuild/hiveos/"
chmod 755 "$dir/"*.sh "$dir/tcash-pool-cuda" "$dir/rebuild/build.sh"
(cd "$dir"; sha256sum --check worker.sha256; for s in *.sh; do bash -n "$s"; done)
test -z "$(find "$dir" -type l -print -quit)"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - "$CUSTOM_NAME" | gzip -n -9 > "dist/$tarball"
cp Flight-Sheet-TCSH.json dist/
(cd dist; sha256sum "$tarball" Flight-Sheet-TCSH.json > SHA256SUMS; cat SHA256SUMS)
mkdir "$tmp/check"
tar -xzf "dist/$tarball" -C "$tmp/check"
cd "$tmp/check/$CUSTOM_NAME"
test -x ./h-run.sh && test -x ./tcash-pool-cuda
python3 -B -c 'import engine, proof; engine.installed(); proof.selftest()'
source ./h-stats.sh
test "$khs" = 0 && test "$stats" = null
test ! -e config.json
test ! -e status.json
test -e rebuild/build/source/vendor/cuda_djezo/LICENSE
test -e rebuild/build/source/vendor/cuda_djezo/equi_miner.cu

