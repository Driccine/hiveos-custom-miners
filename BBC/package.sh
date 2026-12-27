#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")"
file=bbcopencl-0.1.2_hive.1.tar.gz
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bbcopencl" dist
chmod 755 "$tmp/bbcopencl"
install -m 755 hiveos/{h-config,h-run,h-check,h-stats,prepare}.sh "$tmp/bbcopencl/"
install -m 644 hiveos/{h-manifest.conf,hardware.py,supervisor.py} "$tmp/bbcopencl/"
for script in "$tmp"/bbcopencl/*.sh; do bash -n "$script"; done
tar --format=ustar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner \
    -C "$tmp" -cf - bbcopencl | gzip -n -9 > "dist/$file"
cp Flight-Sheet-BBC.json dist/
cd dist
sha256sum "$file" Flight-Sheet-BBC.json > SHA256SUMS
sha256sum -c SHA256SUMS
