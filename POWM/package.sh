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
cp hiveos/h-*.sh hiveos/h-manifest.conf hiveos/{powm,powm_stats,runtime,gpu_map}.py "$dir/"
cp build/{powmachina-miner,libpowm-cuda.so,libpowm-la.so,low-la.sha256,powmachinad} README.md "$dir/"
cp build/README.txt vendor/{NOTICE,LICENSE-*,SHA256SUMS,SHA256SUMS.minisig} "$dir/vendor/"
chmod 755 "$dir"/*.sh "$dir/powmachina-miner" "$dir/powmachinad"
chmod 644 "$dir"/{*.py,*.md,*.conf,*.so} "$dir"/vendor/*
(cd "$dir" && sha256sum --ignore-missing -c vendor/SHA256SUMS)
for file in "$dir"/*.sh; do bash -n "$file"; done
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - "$CUSTOM_NAME" |
    gzip -n -9 > "dist/$archive"
tar -xzf "dist/$archive" -C "$tmp/check"
python3 -B tests/test_gpu_map.py --make-stub "$tmp/mock"
(
    cd "$tmp/check/$CUSTOM_NAME"
    test -x ./h-run.sh && test -x ./powmachina-miner && test -x ./powmachinad
    test ! -e config.json && test ! -e stub.so
    test -z "$(find . -type l -print -quit)"
    python3 -B -c 'import powm; powm.verify(True, True)'
    sha256sum -c low-la.sha256
    CUSTOM_LOG_BASENAME="$tmp/log"
    CUSTOM_CONFIG_FILENAME="$tmp/check/test-config.json"
    source ./h-stats.sh
    test "$khs" = 0 && test "$stats" = null
    source ./h-manifest.conf
    CUSTOM_TEMPLATE='tpowm1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0ssvmk0f.test'
    CUSTOM_URL=stratum+tcp://stratum-t1.powmachina.com:17699
    CUSTOM_USER_CONFIG='--testnet --gpu-devices 0,2'
    source ./h-config.sh
    export CUSTOM_CONFIG_FILENAME CUSTOM_LOG_BASENAME
    CUSTOM_TEMPLATE='powm1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0s0d04gz.test'
    CUSTOM_URL=stratum+tcp://node.example:7699
    CUSTOM_USER_CONFIG='--gpu-devices 0,1 --low-la --batch-ms 120 --wait-us 2000'
    source ./h-config.sh
    export CUDA_VISIBLE_DEVICES=2,0 CUDA_DEVICE_ORDER=PCI_BUS_ID
    export LD_LIBRARY_PATH="$tmp/mock" PATH="$tmp/mock:$PATH"
    ./h-check.sh
    if POWM_TEST_DRIVER=550.142 ./h-run.sh; then echo 'Pilote ancien accepté' >&2; exit 1; fi
    for attempt in {1..20}; do
        if grep -q '580' "$tmp/log.log"; then break; fi
        sleep 0.1
    done
    grep -q '580' "$tmp/log.log"
)
cp tools/check-node.py tools/powm-watch.py Flight-Sheet-POWM-Mainnet.json build/PowMachina-source-v1.0.2.tar.gz dist/
(cd dist && sha256sum "$archive" check-node.py powm-watch.py Flight-Sheet-POWM-Mainnet.json PowMachina-source-v1.0.2.tar.gz > SHA256SUMS && cat SHA256SUMS)
