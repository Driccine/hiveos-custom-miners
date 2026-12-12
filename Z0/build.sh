#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
asset=z0-miner-1.0.0-linux-x86_64-cuda.tar.gz
curl -fL --retry 3 "https://github.com/z0-Network/z0-Miner/releases/download/v1.0.0/$asset" -o "$work/$asset"
echo "af9fc442acb8935dd372831641bd6851b2af92e7ea511e5e26353940740f040f  $work/$asset" | sha256sum -c -
mkdir "$work/upstream" "$work/z0-miner"
tar -xzf "$work/$asset" -C "$work/upstream"
bin=$(find "$work/upstream" -type f -name z0-miner -print -quit)
test -n "$bin"
cp -a "$(dirname "$bin")/." "$work/z0-miner/"
cp hiveos/* "$work/z0-miner/"
chmod +x "$work/z0-miner/"*.sh "$work/z0-miner/z0-miner"
mkdir -p dist
tar -czf dist/z0-miner-1.0.0_hive.1.tar.gz -C "$work" z0-miner
sha256sum dist/*.tar.gz
