#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
out=$(realpath "${1:?build output required}")
mkdir -p build dist
w=$(mktemp -d "$PWD/build/pack.XXXXXXXX")
trap 'rm -rf -- "$w"' EXIT
pkg="$w/athosolo"
asset=athosolo-1.0.1_hive.1.tar.gz
mkdir -p "$pkg"
cp -R "$out/bin" "$out/licenses" "$out/LICENSE" "$out/Cargo.lock" "$pkg/"
install -m 755 hiveos/h-*.sh "$pkg/"
install -m 644 hiveos/{bridge.py,runtime.py,h-manifest.conf} gpu-only.patch README.md "$pkg/"
for file in athod atho-cli atho-mine; do test -x "$pkg/bin/$file"; done
test -s "$pkg/bin/sha3_384.cl"
for fs in Flight-Sheet-ATHO*.json; do
    jq -e --arg url "https://github.com/Driccine/hiveos-custom-miners/releases/download/atho-v1.0.1-hive.1/$asset" '
        .items | length == 1 and (.[0] | .coin == "ATHO" and .miner == "custom"
        and .miner_alt == "athosolo" and .pool == "configure_in_miner"
        and .pool_urls == [.miner_config.url] and (.miner_config |
            .miner == "athosolo" and .install_url == $url and .template == "%WAL%"
            and ((.user_config == "--vm" and .url == "127.0.0.1:19010") or
                 (.user_config == "" and .url == "127.0.0.1:9010"))))' "$fs"
    cp "$fs" dist/
done
cp vm/install-vm.sh dist/
tar -C "$w" --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --mode='u+rwX,go+rX,go-w' -cf - athosolo | gzip -n > "dist/$asset"
cd dist
sha256sum "$asset" Flight-Sheet-ATHO*.json install-vm.sh > SHA256SUMS
sha256sum -c SHA256SUMS
tar tzf "$asset" | grep -E '^athosolo/(bin/[^/]+|h-.+|.*\.py)$'
