#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
build=$(realpath "${1:?compiled output directory}")
out=$(realpath -m "${2:?package directory}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
pkg="$tmp/z0-miner"
mkdir -p "$pkg" "$out" "$tmp/check"
(cd "$build" && sha256sum --check build.sha256)
cp "$build"/{LICENSE,NOTICE,BUILD.txt} "$pkg/"
cp "$here"/hiveos/{h-manifest.conf,h-config.sh,h-run.sh,h-stats.sh,h-check.sh,hiveos.py,mineros-run.py} "$pkg/"
cp "$here/README.md" "$pkg/"
install -m 755 "$build/z0-miner" "$pkg/z0-miner"
chmod 755 "$pkg"/*.sh "$pkg/mineros-run.py"
for f in "$pkg"/*.sh; do bash -n "$f"; done
source "$pkg/h-manifest.conf"
asset="$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz"
jq -e --arg asset "$asset" '.items[0].miner_config.install_url | endswith("/"+$asset)' "$here/Flight-Sheet-Z0.json" >/dev/null
(cd "$pkg" && sha256sum z0-miner > z0-miner.sha256)
tar --sort=name --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$tmp" -cf - "$CUSTOM_NAME" | gzip -n -9 > "$out/$asset"
tar -xzf "$out/$asset" -C "$tmp/check"
check="$tmp/check/${asset%-*}"
(cd "$check" && sha256sum -c z0-miner.sha256 && ./z0-miner --version)
test -x "$check/h-run.sh"
# Verify the CUDA/QUIC option names against the actual CLI, without starting a session.
"$check/z0-miner" --help > "$tmp/help"
for option in --account --pool-site --pool --pool-cert-sha256 --engine; do
    grep -Fq -- "$option " "$tmp/help"
done
python3 -B "$here/tests/smoke.py" "$check"
python3 -B "$here/tests/mineros_smoke.py" "$check"
cp "$build/z0-source.tar.gz" "$out/z0-miner-$CUSTOM_VERSION-source.tar.gz"
cp "$build/BUILD.txt" "$here/Flight-Sheet-Z0.json" "$out/"
(cd "$out" && sha256sum "$asset" "z0-miner-$CUSTOM_VERSION-source.tar.gz" BUILD.txt Flight-Sheet-Z0.json | tee SHA256SUMS)
