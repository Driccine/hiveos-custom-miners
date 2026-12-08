#!/usr/bin/env bash
set -euo pipefail
qbq=$(cd -- "$(dirname -- "$0")" && pwd)
src=$(realpath "${1:?patched upstream checkout}")
binary=$(realpath "${2:?built miner}")
out=$(realpath -m "${3:?output directory}")
version=1.0.2_hive.2
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
pkg="$stage/qubiqoin"
mkdir -p "$pkg" "$out"
cp "$src"/integrations/hiveos/qubiqoin/{h-config.sh,h-run.sh,h-manifest.conf,qubiqoin-check.sh} "$pkg/"
cp "$qbq"/hiveos/{h-stats.sh,gpu-status} "$qbq/README.md" "$pkg/"
cp "$src"/{LICENSE-MIT,LICENSE-APACHE,NOTICE} "$pkg/"
install -m 755 "$binary" "$pkg/qubiqoin-miner"
sed -i "s/^CUSTOM_VERSION=.*/CUSTOM_VERSION=$version/" "$pkg/h-manifest.conf"
chmod 755 "$pkg"/*.sh "$pkg/gpu-status"
for f in "$pkg"/*.sh; do bash -n "$f"; done
[[ $("$pkg/qubiqoin-miner" --version) == 'qubiqoin-miner 1.0.2' ]]
"$pkg/qubiqoin-miner" --list-devices --json | jq -e '(.gpus | type) == "array"' >/dev/null
highest=$(objdump -T "$binary" | awk 'match($0,/GLIBC_[0-9.]+/){print substr($0,RSTART+6,RLENGTH-6)}' | sort -Vu | tail -1)
[[ -n $highest && $(printf '%s\n' "$highest" 2.31 | sort -V | tail -1) == 2.31 ]]
(cd "$pkg" && sha256sum qubiqoin-miner > qubiqoin-miner.sha256)
python3 "$qbq/tests/smoke.py" "$pkg"
tar --sort=name --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$stage" -cf - qubiqoin | gzip -n -9 > "$out/qubiqoin-$version.tar.gz"
(cd "$out" && sha256sum "qubiqoin-$version.tar.gz" > "qubiqoin-$version.tar.gz.sha256")
echo "Maximum GLIBC symbol $highest"
