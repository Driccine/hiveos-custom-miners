#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 022
source hiveos/h-manifest.conf
archive="$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
dir="$tmp/$CUSTOM_NAME"
mkdir -p "$dir/vendor" dist "$tmp/check"
cp hiveos/h-*.sh hiveos/h-manifest.conf hiveos/{powm,powm_stats,runtime}.py "$dir/"
cp build/{powmachina-miner,libpowm-cuda.so,powmachinad} README.md "$dir/"
cp build/README.txt vendor/{NOTICE,LICENSE-*,SHA256SUMS,SHA256SUMS.minisig} "$dir/vendor/"
chmod 755 "$dir"/*.sh "$dir/powmachina-miner" "$dir/powmachinad"
chmod 644 "$dir"/{*.py,*.md,*.conf,*.so} "$dir"/vendor/*
(cd "$dir" && sha256sum --ignore-missing -c vendor/SHA256SUMS)
for file in "$dir"/*.sh; do bash -n "$file"; done
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - "$CUSTOM_NAME" |
    gzip -n -9 > "dist/$archive"
tar -xzf "dist/$archive" -C "$tmp/check"
(
    cd "$tmp/check/$CUSTOM_NAME"
    test -x ./h-run.sh && test -x ./powmachina-miner && test -x ./powmachinad
    test ! -e config.json && test ! -e stub.so
    test -z "$(find . -type l -print -quit)"
    python3 -B -c 'import powm; powm.verify(True)'
    CUSTOM_LOG_BASENAME="$tmp/log"
    CUSTOM_CONFIG_FILENAME="$tmp/check/test-config.json"
    source ./h-stats.sh
    test "$khs" = 0 && test "$stats" = null
    source ./h-manifest.conf
    CUSTOM_TEMPLATE='tpowm1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0ssvmk0f.test'
    CUSTOM_URL=stratum+tcp://stratum-t1.powmachina.com:17699
    CUSTOM_USER_CONFIG='--testnet --gpu-devices 0,2'
    source ./h-config.sh
    mkdir "$tmp/mock"
    printf '%s\n' '#!/bin/sh' 'echo "0, RTX 3060, 595.91.07"' 'echo "2, RTX 2080 Ti, 595.91.07"' > "$tmp/mock/nvidia-smi"
    chmod +x "$tmp/mock/nvidia-smi"
    export CUSTOM_CONFIG_FILENAME CUSTOM_LOG_BASENAME
    PATH="$tmp/mock:$PATH" ./h-check.sh
    printf '%s\n' '#!/bin/sh' 'echo "0, RTX 3060, 550.142"' > "$tmp/mock/nvidia-smi"
    if PATH="$tmp/mock:$PATH" ./h-run.sh; then echo 'Pilote ancien accepté' >&2; exit 1; fi
    for attempt in {1..20}; do
        if grep -q '580' "$tmp/log.log"; then break; fi
        sleep 0.1
    done
    grep -q '580' "$tmp/log.log"
)
cp Flight-Sheet-POWM-*.json build/PowMachina-source-v1.0.0.tar.gz dist/
(cd dist && sha256sum "$archive" Flight-Sheet-POWM-*.json PowMachina-source-v1.0.0.tar.gz > SHA256SUMS && cat SHA256SUMS)
