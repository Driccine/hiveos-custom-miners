#!/usr/bin/env bash
set -euo pipefail
out=$(realpath -m "${1:-dist}")
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
curl -fL --retry 3 -o upstream.tar.gz https://github.com/qubiqoin/qubiqoin/releases/download/v1.0.2/qubiqoin-1.0.2-hiveos-x64.tar.gz
echo '12b9dedf179689f2445ed4e1368e0b018f6b73030a37ee6254ba6ebdf552163c  upstream.tar.gz' | sha256sum -c -
tar -xzf upstream.tar.gz
cd qubiqoin
sha256sum -c qubiqoin-miner.sha256
for f in h-config.sh h-run.sh h-stats.sh; do bash -n "$f"; chmod +x "$f"; done
chmod +x qubiqoin-miner
# Preserve the original version check; expose stale shares in the HiveOS ar array.
sed -i 's/ar: \[($h.accepted_shares \/\/ 0), ($h.rejected_shares \/\/ 0)\]/ar: [($h.accepted_shares \/\/ 0), ($h.rejected_shares \/\/ 0), ($h.stale_shares \/\/ 0)]/' h-stats.sh
bash -n h-stats.sh
grep -F 'ar: [($h.accepted_shares // 0), ($h.rejected_shares // 0), ($h.stale_shares // 0)]' h-stats.sh
cd ..
tar -czf "$out/qubiqoin-1.0.2.tar.gz" qubiqoin
cd "$out"
sha256sum qubiqoin-1.0.2.tar.gz > qubiqoin-1.0.2.tar.gz.sha256
