#!/usr/bin/env bash
# Builds an experimental HiveOS package with the original v1.1.0 CUDA cubins.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
VERSION=1.1.0_hive.3
UPSTREAM=https://github.com/gacanga/TCashMiner/releases/download/v1.1.0
OUT="$ROOT/dist"
mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"
fetch() {
  local url="$1" sha="$2" name="$3"
  curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "$url" -o "$name"
  printf '%s  %s\n' "$sha" "$name" | sha256sum -c
}
fetch "$UPSTREAM/TCashMiner-1.1.0-source.tar.gz" 79be9be8b2b470c10739a04a20bcdedea452807f415bff65ba4b96978500d63d source.tar.gz
fetch "$UPSTREAM/tcashminer-1.1.0.tar.gz" 44cc9394a9a3f422615d50a8c7cab5d5770811de32a5c7b684b81fb6568f8c05 hive.tar.gz
fetch https://ziglang.org/download/0.13.0/zig-linux-x86_64-0.13.0.tar.xz d45312e61ebcc48032b77bc4cf7fd6915c11fa16e4aad116b66c9468211230ea zig.tar.xz
tar -xzf source.tar.gz
tar -xzf hive.tar.gz
tar -xf zig.tar.xz
SRC="$WORK/TCashMiner-1.1.0"
PKG="$WORK/tcashminer"
ZIG="$WORK/zig-linux-x86_64-0.13.0/zig"
test -f "$SRC/src/eq_host.cpp" && test -f "$PKG/tg_kernels.bin"
"$ZIG" version
cp "$SRC/src/eq_host.cpp" "$SRC/src/eq_host.original.cpp"
cd "$SRC"
patch -p1 < "$ROOT/eq-host-lowla.patch"
patch -p1 < "$ROOT/cuda-stream-lowla.patch"
patch -p1 < "$ROOT/cuda-map-observe.patch"
patch -p1 < "$ROOT/integration.patch"
cp src/eq_host.cpp src/eq_host.hive1.cpp
patch -p1 < "$ROOT/host-batch-lowla.patch"
patch -p1 < "$ROOT/grouped-host.patch"
# Exact equivalence regression: every original symbol is renamed for linking.
oldflags=()
for symbol in entry call blake3_selftest compress expand distinct canonical validate sha256 block_hash; do
  oldflags+=("-Deq_${symbol}=old_eq_${symbol}")
done
g++ -std=c++17 -O2 -Isrc -Igpu "${oldflags[@]}" -c src/eq_host.original.cpp -o "$WORK/orig.o"
g++ -std=c++17 -O2 -Isrc -Igpu -c src/eq_host.cpp -o "$WORK/opt.o"
g++ -std=c++17 -O2 -I"$SRC" "$ROOT/test_eq.cpp" "$WORK/orig.o" "$WORK/opt.o" -o "$WORK/test_eq"
"$WORK/test_eq"
g++ -std=c++17 -O2 -Isrc -Igpu "${oldflags[@]}" -c src/eq_host.hive1.cpp -o "$WORK/hive1.o"
g++ -std=c++17 -O2 -I"$SRC" "$ROOT/test_eq.cpp" "$WORK/hive1.o" "$WORK/opt.o" -o "$WORK/test_eq_hive1"
"$WORK/test_eq_hive1"
g++ -std=c++17 -O2 -I"$SRC" "$ROOT/test_host_batch.cpp" -o "$WORK/test_host_batch"
"$WORK/test_host_batch"
g++ -std=c++17 -O2 -pthread -I"$SRC" "$ROOT/test_cuda_stream.cpp" -ldl -o "$WORK/test_cuda_stream"
"$WORK/test_cuda_stream"
g++ -std=c++17 -O2 -pthread -I"$SRC" "$ROOT/test_cuda_map.cpp" -ldl -o "$WORK/test_cuda_map"
"$WORK/test_cuda_map"
g++ -std=c++17 -O2 -DTG_STATIC -DFM_NO_TLS -pthread -I"$SRC" "$ROOT/test_host_workers.cpp" src/eq_host.cpp src/tls_conn.cpp src/http_rpc.cpp -ldl -o "$WORK/test_host_workers"
"$WORK/test_host_workers"
rm src/eq_host.original.cpp src/eq_host.hive1.cpp
# Portable binary, as upstream documentation specifies. Original GPU cubins stay byte-identical.
"$ZIG" c++ -target x86_64-linux-gnu.2.17 -O2 -std=gnu++17 -DTG_STATIC -DFM_NO_TLS -Isrc -Igpu \
  -o "$PKG/tcashminer" src/main.cpp src/eq_host.cpp src/tls_conn.cpp src/http_rpc.cpp gpu/tg_engine.cpp -ldl -lpthread
strip "$PKG/tcashminer"
"$PKG/tcashminer" --help | grep -F "$VERSION"
readelf --version-info "$PKG/tcashminer" > "$WORK/abi.txt"
python3 - "$WORK/abi.txt" <<'PY'
import re,sys
data=open(sys.argv[1]).read()
versions=[tuple(map(int,m.split('.'))) for m in re.findall(r'GLIBC_(\d+\.\d+(?:\.\d+)?)',data)]
assert versions and max(versions)<=(2,17), versions
assert 'GLIBC_PRIVATE' not in data
print('GLIBC requirement:',max(versions))
PY
# Original upstream CPU vectors additionally exercised through the real executable.
set +e
"$PKG/tcashminer" --test > "$WORK/host-test.log" 2>&1
rc=$?
set -e
cat "$WORK/host-test.log"
test "$rc" = 1  # CI has no NVIDIA GPU; exactly this failure is expected.
test "$(grep -c 'TEST vector .*: OK' "$WORK/host-test.log")" = 5
grep -F 'TEST BLAKE3 self-test: OK' "$WORK/host-test.log"
grep -F 'TEST SHA-256: OK' "$WORK/host-test.log"
grep -F 'TEST GPU: no CUDA device' "$WORK/host-test.log"
grep -F 'TEST RESULT: FAILED (1 failure(s))' "$WORK/host-test.log"
# Install source-controlled HiveOS wrappers, preserving the original wallet/pool template.
cp pkg/hiveos/* "$PKG/"
sed -i "s/^CUSTOM_VERSION=.*/CUSTOM_VERSION=$VERSION/" "$PKG/h-manifest.conf"
sed -i "s/\"ver\":\"1.1.0\"/\"ver\":\"$VERSION\"/g; s/ver: \"1.1.0\"/ver: \"$VERSION\"/g" "$PKG/h-stats.sh"
chmod 755 "$PKG/tcashminer" "$PKG/"*.sh
for f in "$PKG/"*.sh; do bash -n "$f"; done
# Test h-config on a temporary path (no real wallet, no mining).
mkdir "$WORK/config-test"
cp "$PKG/h-config.sh" "$PKG/h-manifest.conf" "$WORK/config-test/"
sed -i "s|^CUSTOM_CONFIG_FILENAME=.*|CUSTOM_CONFIG_FILENAME=$WORK/config-test/config|" "$WORK/config-test/h-manifest.conf"
CUSTOM_TEMPLATE='PUBLIC_WALLET.rig' CUSTOM_URL='pool.tcash.one:3334' CUSTOM_PASS=x \
 CUSTOM_USER_CONFIG=$'sched=blocking\ninstances=1\ncuda_pinned=1\ncuda_map=1\nhost_workers=1\npoll_us=700' bash "$WORK/config-test/h-config.sh"
grep -Fx 'user=PUBLIC_WALLET.rig' "$WORK/config-test/config"
grep -Fx 'sched=blocking' "$WORK/config-test/config"
grep -Fx 'instances=1' "$WORK/config-test/config"
grep -Fx 'cuda_pinned=1' "$WORK/config-test/config"
grep -Fx 'cuda_map=1' "$WORK/config-test/config"
grep -Fx 'host_workers=1' "$WORK/config-test/config"
grep -Fx 'poll_us=700' "$WORK/config-test/config"
# Retain matching GPL source, licenses, and the complete reproducible build.
mkdir -p "$PKG/rebuild/source" "$PKG/rebuild/patches"
cp -R "$SRC/." "$PKG/rebuild/source/"
cp "$ROOT/"*.patch "$ROOT/build.sh" "$ROOT/test_eq.cpp" "$ROOT/test_host_batch.cpp" "$ROOT/test_host_workers.cpp" "$ROOT/test_cuda_stream.cpp" "$ROOT/test_cuda_map.cpp" "$ROOT/README.md" "$ROOT/"Flight-Sheet*.json "$PKG/rebuild/patches/"
cp "$ROOT/README.md" "$PKG/README-LOWLA.md"
sha256sum "$PKG/tg_kernels.bin" "$PKG/tcashminer"
test -z "$(find "$PKG" -type l -print -quit)"
cd "$WORK"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - tcashminer | gzip -n -9 > "$OUT/tcashminer-$VERSION.tar.gz"
cp "$ROOT/Flight-Sheet-TCSH-Low-LA.json" "$OUT/"
cp "$ROOT/Flight-Sheet-TCSH-Performance.json" "$ROOT/Flight-Sheet-TCSH-Legacy-Transfers.json" "$ROOT/Flight-Sheet-TCSH-Balanced.json" "$OUT/"
cd "$OUT"
sha256sum "tcashminer-$VERSION.tar.gz" Flight-Sheet-TCSH-Low-LA.json Flight-Sheet-TCSH-Balanced.json Flight-Sheet-TCSH-Performance.json Flight-Sheet-TCSH-Legacy-Transfers.json > SHA256SUMS
sha256sum -c SHA256SUMS
tar -tzf "tcashminer-$VERSION.tar.gz" | grep -Fx 'tcashminer/tg_kernels.bin'
