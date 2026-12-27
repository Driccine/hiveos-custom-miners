#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")"
file=bbclan-0.1.2_hive.2.tar.gz
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bbclan" dist
chmod 755 "$tmp/bbclan"
install -m 755 hiveos/{h-config,h-run,h-check,h-stats,prepare}.sh "$tmp/bbclan/"
install -m 644 hiveos/{h-manifest.conf,hardware.py,supervisor.py} "$tmp/bbclan/"
for script in "$tmp"/bbclan/*.sh; do bash -n "$script"; done
tar --format=ustar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner \
    -C "$tmp" -cf - bbclan | gzip -n -9 > "dist/$file"
cp Flight-Sheet-BBC.json dist/
cd dist
sha256sum "$file" Flight-Sheet-BBC.json > SHA256SUMS
sha256sum -c SHA256SUMS
