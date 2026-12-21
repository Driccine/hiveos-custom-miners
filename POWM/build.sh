#!/usr/bin/env bash
# Install only the matching signed binaries in the build directory.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
"${PYTHON:-python3}" -B verify.py
url=https://github.com/powmachina/powmachina/releases/download/v1.0.0
verify_file() {
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
download_checked() {
    local target=$1 expected=$2 link=$3 tmp
    if [[ -f $target ]] && verify_file "$expected" "$target"; then return; fi
    tmp=$(mktemp build/.part-XXXXXXXX)
    if curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 15 --max-time 180 \
        "$link" -o "$tmp" && verify_file "$expected" "$tmp"; then
        mv -f -- "$tmp" "$target"
    else
        rm -f -- "$tmp"
        return 1
    fi
}
for name in powmachina-miner-linux-x64-v1.0.0.tar.gz powmachinad; do
    hash=$(awk -v key="$name" '$2 == key {print $1}' vendor/SHA256SUMS)
    [[ $hash =~ ^[0-9a-f]{64}$ ]]
    download_checked "build/$name" "$hash" "$url/$name"
done
tar -xzf build/powmachina-miner-linux-x64-v1.0.0.tar.gz -C build --no-same-owner powmachina-miner libpowm-cuda.so README.txt
chmod 755 build/{powmachinad,powmachina-miner}
(cd build && sha256sum --ignore-missing -c ../vendor/SHA256SUMS)
# Retain a source archive as an independent release asset.
rev=dbf1a5e1291b1e7a40b6d3ff1775594c5cd6e9c2
download_checked build/PowMachina-source-v1.0.0.tar.gz a892579488e65a56e6a95218f43ef11005dfb89ec27ccadc1ab4398a3087289f "https://codeload.github.com/powmachina/powmachina/tar.gz/$rev"
tar_id=$(gzip -dc build/PowMachina-source-v1.0.0.tar.gz | { git get-tar-commit-id; cat >/dev/null; })
[[ $tar_id = "$rev" ]]
for file in build/powmachina-miner build/libpowm-cuda.so build/powmachinad; do
    echo "$file"
    readelf -d "$file" | grep NEEDED
    readelf --version-info "$file" | grep -oE '(CXXABI|GLIBCXX|GLIBC)_[0-9.]+' | sort -Vu | xargs
done
build/powmachina-miner --help 2>&1 | grep -- '-gpu-devices'
build/powmachinad -help 2>&1 | grep -- '-stratum '

( source cuda/build-plugin.sh )
