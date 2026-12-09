#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
src=$(realpath "${1:?upstream checkout}")
work=$(realpath "${2:?build directory}")
out=$(realpath -m "${3:?output directory}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
pkg="$tmp/fdcx-gpu"
mkdir -p "$pkg/licenses" "$out"
cp "$here"/hiveos/* "$pkg/"
chmod +x "$pkg"/*.sh
install -m 755 "$work/miner/fdcxminer/fdcxminer" "$pkg/fdcxminer"
strip "$pkg/fdcxminer"
cp "$src"/{LICENSE,NOTICE.md} "$pkg/licenses/"
cp "$src/fdcx-hash/LICENSE" "$pkg/licenses/FDCXHash-MPL2"
cp "$work/jsoncpp-1.9.8/LICENSE" "$pkg/licenses/jsoncpp"
cp "$here/README.md" "$pkg/"
boost_notice="${BOOST_COPYRIGHT:-/usr/share/doc/libboost1.74-dev/copyright}"
cp "$boost_notice" "$pkg/licenses/Boost"
binary="$pkg/fdcxminer"
highest=$(objdump -T "$binary" | awk 'match($0,/GLIBC_[0-9.]+/){print substr($0,RSTART+6,RLENGTH-6)}' | sort -Vu | tail -1)
echo "Required GLIBC: ${highest:-unknown}. Dynamic dependencies:"
objdump -p "$binary" | awk '/NEEDED/{print $2}'
test -n "$highest"
test "$(printf '%s\n' "$highest" 2.31 | sort -V | tail -1)" = 2.31
if objdump -p "$binary" | grep -E 'NEEDED.*(libstdc\+\+|libjsoncpp|libboost)'; then exit 1; fi
# Headless CI runners may have no OpenCL loader installed on the host. Execute
# with the same Debian 11 loader and libraries used by the target system.
runner=()
if [[ -n ${FDCX_SYSROOT:-} ]]; then
    root="$FDCX_SYSROOT"
    runner=("$root/lib/x86_64-linux-gnu/ld-2.31.so" --library-path "$root/lib/x86_64-linux-gnu:$root/usr/lib/x86_64-linux-gnu")
fi
"${runner[@]}" "$binary" --version 2>&1 | tee "$tmp/version" 
grep -F 'fdcxminer 0.20.1' "$tmp/version"
"${runner[@]}" "$binary" -H api > "$tmp/help" 2>&1
grep -F -- '--api-bind' "$tmp/help" 
(cd "$pkg" && sha256sum fdcxminer > fdcxminer.sha256)
for hook in "$pkg"/*.sh; do bash -n "$hook"; done
python3 "$here/tests/smoke.py" "$pkg"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$tmp" -czf "$out/fdcx-gpu-0.20.1_hive.1.tar.gz" fdcx-gpu
# Complete corresponding miner and PoW sources alongside the asset, including the static JSON library.
source_dir="$tmp/FDCX-source"
mkdir -p "$source_dir/miner/fdcx-hash" "$source_dir/integration"
git -C "$src" archive HEAD | tar -xf - -C "$source_dir/miner"
git -C "$src/fdcx-hash" archive HEAD | tar -xf - -C "$source_dir/miner/fdcx-hash"
cp "$work/jsoncpp.tar.gz" "$source_dir/jsoncpp-1.9.8.tar.gz"
cp -R "$here"/. "$source_dir/integration/"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$tmp" -czf "$out/FDCX-source.tar.gz" FDCX-source
cp "$here/Flight-Sheet-FDCX.json" "$out/"
(cd "$out" && sha256sum fdcx-gpu-0.20.1_hive.1.tar.gz FDCX-source.tar.gz Flight-Sheet-FDCX.json > SHA256SUMS)
echo "Highest required GLIBC symbol: $highest"
