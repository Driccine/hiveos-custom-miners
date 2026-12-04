#!/usr/bin/env bash
# Inspect and package the reviewed upstream CUDA 12.8 binary for Blackwell.
# This does not recompile the miner or run a GPU workload.
set -euo pipefail

readonly upstream_repo='https://github.com/nember-coin/nember-miner.git'
readonly upstream_tag='v1.2.7-mainnet'
readonly upstream_commit='f73165a8da4d3ab8bfb6cd893684494f4b3ec545'
readonly upstream_asset='nember-miner-f73165a-linux-x86_64-cuda12.8.tar.gz'
readonly upstream_url="https://github.com/nember-coin/nember-miner/releases/download/$upstream_tag/$upstream_asset"
readonly upstream_sha='4789dc44f33549db0296427c338275ecd38a9932bab6bcff0490bd6c8f577e19'
readonly binary_sha='2573eb244b62ee7b409c2624ef7dd99f9f5f1c80c7f19aebcd6608d7f79031ce'
readonly cuobjdump_url='https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2004/x86_64/cuda-cuobjdump-12-8_12.8.90-1_amd64.deb'
readonly cuobjdump_sha='f2b5902466653c6d4fed0d82af136447bf2701c51410dab1798792f9beb10340'
readonly package_name='nember-miner-1.2.7-cuda12.8.1-linux-x86_64'

if [[ $# != 1 || $1 != /* ]]; then
    echo 'Usage: bash NEMB/build/prepare-cuda128.sh /absolute/output' >&2
    exit 2
fi
if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo 'Inspection requires a Linux x86-64 host.' >&2
    exit 1
fi
for tool in curl git python3 tar sha256sum readelf file ldd dpkg-deb; do
    command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
done
mkdir -p "$1"
output_dir=$(realpath "$1")
work_dir=$(mktemp -d "${TMPDIR:-/tmp}/nember-cuda128.XXXXXX")
trap 'rm -rf "$work_dir"' EXIT

# Optional local caches save downloads, but never bypass the reviewed digests.
if [[ -n ${NEMBER_CUDA128_ARCHIVE:-} ]]; then
    cp -- "$NEMBER_CUDA128_ARCHIVE" "$work_dir/upstream.tar.gz"
else
    curl --fail --location --silent --show-error --retry 3 --connect-timeout 20 \
        --max-time 180 "$upstream_url" -o "$work_dir/upstream.tar.gz"
fi
printf '%s  %s\n' "$upstream_sha" "$work_dir/upstream.tar.gz" | sha256sum --check -
if [[ -n ${NEMBER_CUOBJDUMP_ARCHIVE:-} ]]; then
    cp -- "$NEMBER_CUOBJDUMP_ARCHIVE" "$work_dir/cuobjdump.deb"
else
    curl --fail --location --silent --show-error --retry 3 --connect-timeout 20 \
        --max-time 60 "$cuobjdump_url" -o "$work_dir/cuobjdump.deb"
fi
printf '%s  %s\n' "$cuobjdump_sha" "$work_dir/cuobjdump.deb" | sha256sum --check -
dpkg-deb --extract "$work_dir/cuobjdump.deb" "$work_dir/cuobjdump"
cuobjdump="$work_dir/cuobjdump/usr/local/cuda-12.8/bin/cuobjdump"

# The archive hash fixes the contents; validate paths before extracting as well.
python3 - "$work_dir/upstream.tar.gz" "$work_dir/extracted" <<'PY'
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile

source, target = sys.argv[1:]
target = Path(target)
target.mkdir()
with tarfile.open(source, 'r:gz') as archive:
    entries = archive.getmembers()
    if len(entries) > 1024 or sum(item.size for item in entries) > 512 * 1024 ** 2:
        raise SystemExit('Unexpected upstream archive size')
    seen = set()
    for member in entries:
        name = PurePosixPath(member.name)
        if not name.parts or name.is_absolute() or '..' in name.parts or '\\' in member.name:
            raise SystemExit('Unsafe upstream archive path')
        if name in seen or not (member.isfile() or member.isdir()):
            raise SystemExit('Unexpected archive entry')
        seen.add(name)
        destination = target.joinpath(*name.parts)
        if member.isdir():
            destination.mkdir(parents=True, exist_ok=True)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as content, destination.open('wb') as output:
                shutil.copyfileobj(content, output)
            destination.chmod(0o755 if member.mode & 0o111 else 0o644)
binaries = list(target.rglob('nember-miner'))
if len(binaries) != 1 or not binaries[0].is_file():
    raise SystemExit('Expected exactly one nember-miner executable')
with binaries[0].open('rb') as binary:
    header = binary.read(64)
if len(header) != 64 or header[:6] != b'\x7fELF\x02\x01' or header[18:20] != b'\x3e\x00':
    raise SystemExit('Expected a Linux x86-64 ELF executable')
PY

binary="$work_dir/extracted/nember-miner-f73165a-linux-x86_64-cuda12.8/nember-miner"
printf '%s  %s\n' "$binary_sha" "$binary" | sha256sum --check -
file "$binary" > "$output_dir/ABI.txt"
readelf --version-info "$binary" >> "$output_dir/ABI.txt"
readelf --dynamic "$binary" >> "$output_dir/ABI.txt"
env -u LD_LIBRARY_PATH "$binary" --version 2>&1 | tee "$output_dir/VERSION.txt"
grep -qF 'nember-miner 1.2.7+commit.f73165a8' "$output_dir/VERSION.txt"
env -u LD_LIBRARY_PATH "$binary" --help > "$output_dir/HELP.txt" 2>&1
env -u LD_LIBRARY_PATH ldd "$binary" | tee "$output_dir/DEPENDENCIES.txt"
if grep -Eq 'not found|libnvrtc|libcuda|/usr/local/cuda' "$output_dir/DEPENDENCIES.txt"; then
    echo 'Unexpected unresolved or CUDA toolkit dependency.' >&2
    exit 1
fi
"$cuobjdump" --list-elf "$binary" > "$output_dir/CUDA-ARCHITECTURES.txt"

source_dir="$work_dir/nember-source-1.2.7"
git init --quiet "$source_dir"
git -C "$source_dir" remote add origin "$upstream_repo"
git -C "$source_dir" fetch --quiet --depth 1 origin "refs/tags/$upstream_tag"
git -C "$source_dir" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
if [[ $(git -C "$source_dir" rev-parse HEAD) != "$upstream_commit" ]]; then
    echo 'Upstream tag moved away from the reviewed commit.' >&2
    exit 1
fi
git -C "$source_dir" submodule update --init --recursive
git -C "$source_dir" submodule status --recursive > "$output_dir/SOURCE-SUBMODULES.txt"
if grep -Eq '^[-+U]' "$output_dir/SOURCE-SUBMODULES.txt"; then
    echo 'A submodule does not match the reviewed source tree.' >&2
    exit 1
fi
source_epoch=$(git -C "$source_dir" show -s --format=%ct HEAD)

python3 - "$output_dir" "$binary" "$upstream_url" "$upstream_sha" "$binary_sha" "$cuobjdump_url" "$cuobjdump_sha" <<'PY'
import hashlib
import json
from pathlib import Path
import re
import sys

output, binary, upstream_url, archive_sha, binary_sha, tool_url, tool_sha = sys.argv[1:]
output = Path(output)
abi = (output / 'ABI.txt').read_text()
requirements = {tuple(map(int, item.split('.'))) for item in re.findall(r'\bGLIBC_([0-9.]+)', abi)}
if not requirements or max(requirements) > (2, 31):
    raise SystemExit('GLIBC requirement could not be verified as <= 2.31')
targets = sorted(set(re.findall(r'\bsm_[0-9]+\b', (output / 'CUDA-ARCHITECTURES.txt').read_text())))
if 'sm_120' not in targets:
    raise SystemExit('Official binary lacks Blackwell sm_120 machine code')
actual = hashlib.sha256(Path(binary).read_bytes()).hexdigest()
if actual != binary_sha:
    raise SystemExit('The upstream executable was modified')
metadata = {
    'provenance_kind': 'upstream-binary-wrapper',
    'upstream_repo': 'https://github.com/nember-coin/nember-miner',
    'upstream_tag': 'v1.2.7-mainnet',
    'upstream_commit': 'f73165a8da4d3ab8bfb6cd893684494f4b3ec545',
    'upstream_version': '1.2.7',
    'upstream_archive_url': upstream_url,
    'upstream_archive_sha256': archive_sha,
    'binary_sha256': binary_sha,
    'cuda_version': '12.8.1',
    'build_os': 'Ubuntu 20.04 x86_64 (upstream GitHub Actions)',
    'glibc_min': '.'.join(map(str, max(requirements))),
    'cuda_targets': targets,
    'minimum_cuda_driver': '570.124.06',
    'minimum_driver': '570.153.02',
    'minimum_driver_scope': 'Linux RTX 5060 Ti; hardware support and PTX toolchain',
    'required_kernel_modules_for_blackwell': 'open',
    'opencl_enabled': True,
    'wrapper_device_mode': 'CUDA only (-U)',
    'cuobjdump_url': tool_url,
    'cuobjdump_sha256': tool_sha,
    'gpu_mining_tested': False,
    'pool_shares_tested': False,
    'emberpow_cpu_vectors_tested': False,
    'emberpow_cpu_vectors_passed': False,
    'notes': 'Official binary unchanged. Local checks cover hash, ELF, version/help, dependencies and sm_120. No local GPU, pool-share or CPU-vector test.'
}
(output / 'BUILD.json').write_text(json.dumps(metadata, indent=2) + '\n')
PY

package_dir="$work_dir/$package_name"
mkdir -p "$package_dir"
install -m 755 "$binary" "$package_dir/nember-miner"
install -m 644 "$(dirname "$binary")/LICENSE" "$package_dir/LICENSE"
install -m 644 "$(dirname "$binary")/LICENSE-ethash.txt" "$package_dir/LICENSE-ethash.txt"
install -m 644 "$output_dir/BUILD.json" "$package_dir/build-info.json"
# Include the matching upstream source, pinned submodules and this recipe.
cp "${BASH_SOURCE[0]}" "$source_dir/prepare-hiveos-cuda12.8.sh"
cp "$output_dir/BUILD.json" "$source_dir/build-info.json"
cp "$output_dir/SOURCE-SUBMODULES.txt" "$source_dir/SOURCE-SUBMODULES.txt"
tar --sort=name --mtime="@$source_epoch" --owner=0 --group=0 --numeric-owner \
    --exclude=.git -czf "$output_dir/nember-source-1.2.7.tar.gz" \
    -C "$work_dir" nember-source-1.2.7
tar --sort=name --mtime="@$source_epoch" --owner=0 --group=0 --numeric-owner \
    -czf "$output_dir/$package_name.tar.gz" -C "$work_dir" "$package_name"
(
    cd "$output_dir"
    sha256sum "$package_name.tar.gz" nember-source-1.2.7.tar.gz \
        BUILD.json ABI.txt VERSION.txt HELP.txt DEPENDENCIES.txt \
        CUDA-ARCHITECTURES.txt SOURCE-SUBMODULES.txt > INSPECTION-SHA256SUMS.txt
)
printf 'Prepared upstream CUDA 12.8.1 binary: %s\nGPU and accepted-share tests are still required.\n' "$output_dir/$package_name.tar.gz"
