#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# Supply the official Linux archive and its published SHA256.
archive=$(realpath "${1:?Usage: bash build-package.sh archive SHA256}")
sha="${2:?Official SHA256 required}"
printf '%s  %s\n' "$sha" "$archive" | sha256sum -c -
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/nember-gpu/vendor"
cp h-manifest.conf h-config.sh h-run.sh h-stats.sh "$tmp/nember-gpu/"
tar -xf "$archive" -C "$tmp/nember-gpu/vendor"
bin=$(find "$tmp/nember-gpu/vendor" -type f -name nember-miner -print -quit)
[[ -n "$bin" ]] || { echo "Official binary not found"; exit 1; }
chmod +x "$bin" "$tmp/nember-gpu/"*.sh
for f in "$tmp/nember-gpu/"*.sh; do bash -n "$f"; done
tar -czf "$PWD/nember-gpu-1.2.7.tar.gz" -C "$tmp" nember-gpu
