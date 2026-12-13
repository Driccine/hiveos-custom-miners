#!/usr/bin/env bash
# Assemble a deterministic HiveOS integration archive; kernels compile via NVRTC on the rig.
set -euo pipefail
cd -- "$(dirname -- "$0")"
source hiveos/h-manifest.conf
SHBC_BUILD_TEMP=$(mktemp -d)
trap 'rm -rf -- "$SHBC_BUILD_TEMP"' EXIT
SHBC_PACKAGE_DIR="$SHBC_BUILD_TEMP/$CUSTOM_NAME"
mkdir -p "$SHBC_PACKAGE_DIR/miner" dist
python3 -B hiveos/bootstrap.py verify-source
patch --silent --output="$SHBC_BUILD_TEMP/gpu_miner.py" hiveos/miner/gpu_miner.upstream.py hiveos/miner/gpu_miner.hive.patch
cmp "$SHBC_BUILD_TEMP/gpu_miner.py" hiveos/miner/gpu_miner.py
cp hiveos/*.py hiveos/*.sh hiveos/h-manifest.conf hiveos/dependencies.json hiveos/requirements.lock "$SHBC_PACKAGE_DIR/"
cp hiveos/miner/*.py hiveos/miner/*.cl hiveos/miner/*.patch hiveos/miner/COPYING hiveos/miner/UPSTREAM.json "$SHBC_PACKAGE_DIR/miner/"
cp README.md THIRD-PARTY.md "$SHBC_PACKAGE_DIR/"
chmod 755 "$SHBC_PACKAGE_DIR/"*.sh
for SHBC_SCRIPT in "$SHBC_PACKAGE_DIR/"*.sh; do bash -n "$SHBC_SCRIPT"; done
python3 -B - "$SHBC_PACKAGE_DIR" <<'PY'
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
paths = sorted(p for p in root.rglob('*') if p.is_file())
assert not any(p.is_symlink() for p in root.rglob('*'))
with (root/'PACKAGE_SHA256SUMS').open('w') as stream:
    for path in paths:
        stream.write(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(root).as_posix()+'\n')
PY
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$SHBC_BUILD_TEMP" -cf - "$CUSTOM_NAME" | gzip -n -9 > "dist/$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz"
cp Flight-Sheet-SHBC.json dist/
(cd dist && sha256sum "$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz" Flight-Sheet-SHBC.json > SHA256SUMS)
mkdir "$SHBC_BUILD_TEMP/check"
tar -xzf "dist/$CUSTOM_NAME-$CUSTOM_VERSION.tar.gz" -C "$SHBC_BUILD_TEMP/check"
cd "$SHBC_BUILD_TEMP/check/$CUSTOM_NAME"
sha256sum --quiet -c PACKAGE_SHA256SUMS
python3 -B bootstrap.py verify-source
test -x ./h-run.sh
test -x ./h-check.sh
test ! -e config.json
test ! -d .runtime
source ./h-stats.sh
test "$khs" = 0
test "$stats" = null
