#!/usr/bin/env bash
# Verify the original release, unpack just its headless UI binary.
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")"
[[ $(uname -m) == x86_64 ]] || { echo "Linux x86_64 requis."; exit 1; }
for cmd in curl sha256sum tar python3 jq flock; do
    command -v "$cmd" >/dev/null || { echo "Commande manquante: $cmd"; exit 1; }
done
mkdir -p .cache
exec 8>.cache/prepare.lock
flock -x 8
work=$(mktemp -d .cache/prepare.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT

checked() { [[ -f "$1" ]] && printf '%s  %s\n' "$2" "$1" | sha256sum -c --status -; }
download() {
    local dest=$1 digest=$2 url
    shift 2
    checked "$dest" "$digest" && return 0
    for url in "$@"; do
        echo "BBC | $url"
        if curl -q --proto '=https' --proto-redir '=https' --fail --silent --show-error \
            --location --retry 2 --connect-timeout 12 --max-time 150 -o "$work/file" "$url"; then
            if ! checked "$work/file" "$digest"; then
                echo "BBC | SHA-256 incorrect. Arret avant execution." >&2
                return 1
            fi
            mv -fT "$work/file" "$dest"
            return 0
        fi
    done
    echo "BBC | Telechargement impossible. Verifier DNS et HTTPS." >&2
    return 1
}

download .cache/miner.tgz 54be3234fd0504d1edb647bb9779dbb68d6913874041b272d4eeb5330e788feb \
    'https://github.com/cannergtfo-commits/bbc-miner-pool/releases/download/v0.1.2/bbc-pool-miner-linux-x86_64.tar.gz'
tar --no-same-owner -xzf .cache/miner.tgz -C "$work" bbc-pool-miner-ui
ui=bbc-pool-miner-ui
chmod 755 "$work/$ui"
if ! out=$("$work/$ui" --version 2>&1); then
    echo "$out"
    [[ $out == *GLIBC_*"not found"* ]] || exit 1
    echo "BBC | Chargement local de libc6, sans modification de la libc systeme."
    command -v dpkg-deb >/dev/null || { echo 'dpkg-deb manquant'; exit 1; }
    pkg='pool/updates/main/g/glibc/libc6_2.41-12%2Bdeb13u6_amd64.deb'
    download .cache/libc.deb e9bb3497fa0def62266ef6300d07ce830ef52d52922352723417d3719ef87f0e \
        "https://security.debian.org/debian-security/$pkg" \
        "https://snapshot.debian.org/archive/debian-security/20261220T000000Z/$pkg"
    dpkg-deb -x .cache/libc.deb "$work/compat"
    lib="$work/compat/usr/lib/x86_64-linux-gnu"
    out=$("$lib/ld-linux-x86-64.so.2" --library-path "$lib" "$work/$ui" --version)
    rm -rf -- .cache/compat
    mv -T "$work/compat" .cache/compat
    touch .cache/use-compat
else
    rm -f .cache/use-compat
fi
mv -fT "$work/$ui" ".cache/$ui"
echo "BBC | Release v0.1.2 verifiee (version interne: $out)"
