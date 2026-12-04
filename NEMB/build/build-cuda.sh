#!/usr/bin/env bash
# Run inside nvidia/cuda:12.4.1-devel-ubuntu20.04 on an x86-64 build runner.
# This compiles upstream EmberPow without changing the mining algorithm.
set -euo pipefail

readonly upstream_repo='https://github.com/nember-coin/nember-miner.git'
readonly upstream_commit='f73165a8da4d3ab8bfb6cd893684494f4b3ec545'
readonly upstream_tag='v1.2.7-mainnet'
readonly upstream_version='1.2.7'
readonly cuda_version='12.4.1'
readonly package_name='nember-miner-1.2.7-cuda12.4.1-linux-x86_64'

if [[ $# != 1 || $1 != /* ]]; then
    echo 'Usage inside CUDA build container: bash NEMB/build/build-cuda.sh /absolute/output' >&2
    exit 2
fi
output_dir=$1
if [[ $(uname -m) != x86_64 ]]; then
    echo 'This profile builds Linux x86-64 only.' >&2
    exit 1
fi
# Refuse a different host/toolchain instead of silently publishing a newer ABI.
source /etc/os-release
if [[ ${ID:-} != ubuntu || ${VERSION_ID:-} != 20.04 ]]; then
    echo 'Use the Ubuntu 20.04 CUDA 12.4.1 build container.' >&2
    exit 1
fi
if ! command -v nvcc >/dev/null || ! nvcc --version | grep -q 'V12\.4\.131'; then
    # CUDA 12.4.1 images use NVCC 12.4.131 or 12.4.127 depending on the image
    # revision. The compiler must stay in the 12.4 family (no 12.8 PTX).
    if ! command -v nvcc >/dev/null || ! nvcc --version | grep -q 'V12\.4\.127'; then
        echo 'Expected CUDA 12.4 Update 1 NVCC.' >&2
        exit 1
    fi
fi

if [[ $(id -u) != 0 ]]; then
    echo 'Run this script as root inside the disposable build container.' >&2
    exit 1
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    git ca-certificates cmake make g++ perl python3 mesa-common-dev binutils file

jobs=${NEMBER_BUILD_JOBS:-2}
if [[ ! $jobs =~ ^[1-9][0-9]*$ || $jobs -gt 16 ]]; then
    echo 'NEMBER_BUILD_JOBS must be between 1 and 16.' >&2
    exit 2
fi
mkdir -p "$output_dir"
output_dir=$(realpath "$output_dir")
work_dir=$(mktemp -d "${TMPDIR:-/tmp}/nember-cuda-build.XXXXXX")
trap 'rm -rf "$work_dir"' EXIT
source_dir="$work_dir/nember-source-1.2.7"

git init --quiet "$source_dir"
git -C "$source_dir" remote add origin "$upstream_repo"
git -C "$source_dir" fetch --quiet --depth 1 origin "refs/tags/$upstream_tag"
git -C "$source_dir" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
if [[ $(git -C "$source_dir" rev-parse HEAD) != "$upstream_commit" ]]; then
    echo 'Upstream tag no longer matches the reviewed commit; refusing build.' >&2
    exit 1
fi
git -C "$source_dir" submodule update --init --recursive
if git -C "$source_dir" submodule status --recursive | grep -Eq '^[-+U]'; then
    echo 'A submodule does not match the pinned source tree.' >&2
    exit 1
fi
source_epoch=$(git -C "$source_dir" show -s --format=%ct HEAD)
export SOURCE_DATE_EPOCH="$source_epoch"

# The upstream CMake file enables sm_75, sm_80, sm_86 and sm_89 under 12.4.
# sm_120 is gated on CUDA >= 12.8 and is intentionally absent from this profile.
cmake -S "$source_dir" -B "$work_dir/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DETHASHCUDA=ON -DETHASHCL=OFF -DETHASHCPU=OFF \
    -DAPICORE=ON -DNEMBER_ETHASH_TESTS=ON \
    -DHUNTER_JOBS_NUMBER="$jobs"
cmake --build "$work_dir/build" --parallel "$jobs"

# Consensus vectors execute on CPU; they do not prove GPU shares are accepted.
"$work_dir/build/ethash/emberpow-test" | tee "$output_dir/EMBERPOW-TEST.txt"
binary="$work_dir/build/kawpowminer/nember-miner"
env -u LD_LIBRARY_PATH "$binary" --version 2>&1 | tee "$output_dir/VERSION.txt"
grep -qF "nember-miner $upstream_version" "$output_dir/VERSION.txt"
env -u LD_LIBRARY_PATH "$binary" --help > "$output_dir/HELP.txt" 2>&1
env -u LD_LIBRARY_PATH ldd "$binary" | tee "$output_dir/DEPENDENCIES.txt"
if grep -Eq 'not found|libnvrtc|libcuda|/usr/local/cuda' "$output_dir/DEPENDENCIES.txt"; then
    echo 'The packaged binary has unresolved or nonportable CUDA dependencies.' >&2
    exit 1
fi
file "$binary" > "$output_dir/ABI.txt"
readelf --version-info "$binary" >> "$output_dir/ABI.txt"
cuobjdump --list-elf "$binary" > "$output_dir/CUDA-ARCHITECTURES.txt"

python3 - "$binary" "$output_dir" "$upstream_commit" "$source_epoch" <<'PY'
import json
import pathlib
import re
import subprocess
import sys

binary, output, commit, epoch = sys.argv[1:]
output = pathlib.Path(output)
version_info = subprocess.check_output(['readelf', '--version-info', binary], text=True)
requirements = {tuple(map(int, item.split('.'))) for item in re.findall(r'\bGLIBC_([0-9.]+)', version_info)}
if not requirements:
    raise SystemExit('Unable to determine GLIBC requirements')
maximum = max(requirements)
if maximum > (2, 31):
    raise SystemExit('Binary requires GLIBC %s, expected <= 2.31' % '.'.join(map(str, maximum)))
architectures = (output / 'CUDA-ARCHITECTURES.txt').read_text()
for sm in ('75', '80', '86', '89'):
    if not re.search(r'\bsm_' + sm + r'\b', architectures):
        raise SystemExit('Missing CUDA machine-code target sm_' + sm)
if re.search(r'\bsm_120\b', architectures):
    raise SystemExit('Unexpected Blackwell target in CUDA 12.4 build')
metadata = {
    'upstream_repo': 'https://github.com/nember-coin/nember-miner',
    'upstream_tag': 'v1.2.7-mainnet',
    'upstream_commit': commit,
    'upstream_version': '1.2.7',
    'cuda_version': '12.4.1',
    'minimum_driver': '550.54.15',
    'build_os': 'Ubuntu 20.04 x86_64',
    'glibc_min': '.'.join(map(str, maximum)),
    'nvcc': subprocess.check_output(['nvcc', '--version'], text=True).strip(),
    'compiler': subprocess.check_output(['g++', '--version'], text=True).splitlines()[0],
    'cmake': subprocess.check_output(['cmake', '--version'], text=True).splitlines()[0],
    'cuda_targets': sorted(set(re.findall(r'\bsm_[0-9]+\b', architectures))),
    'source_date_epoch': int(epoch),
    'gpu_mining_tested': False,
    'pool_shares_tested': False,
    'emberpow_cpu_vectors_passed': True,
    'opencl_enabled': False,
    'notes': 'Source rebuild for Turing/Ampere/Ada. No Blackwell support or hashrate claim.'
}
(output / 'BUILD.json').write_text(json.dumps(metadata, indent=2) + '\n')
PY

package_dir="$work_dir/$package_name"
mkdir -p "$package_dir"
install -m 755 "$binary" "$package_dir/nember-miner"
install -m 644 "$source_dir/LICENSE" "$package_dir/LICENSE"
install -m 644 "$source_dir/ethash/LICENSE" "$package_dir/LICENSE-ethash.txt"
install -m 644 "$output_dir/BUILD.json" "$package_dir/build-info.json"
if [[ -f /usr/local/cuda/EULA.txt ]]; then
    install -m 644 /usr/local/cuda/EULA.txt "$package_dir/LICENSE-CUDA.txt"
fi
git -C "$source_dir" submodule status --recursive > "$output_dir/SOURCE-SUBMODULES.txt"
dpkg-query -W -f='${Package}\t${Version}\n' > "$output_dir/BUILD-PACKAGES.txt"

# Include the actual build recipe next to the full pinned upstream tree.
cp "${BASH_SOURCE[0]}" "$source_dir/build-hiveos-cuda12.4.sh"
cp "$output_dir/BUILD.json" "$source_dir/build-info.json"
cp "$output_dir/SOURCE-SUBMODULES.txt" "$source_dir/SOURCE-SUBMODULES.txt"
tar --sort=name --mtime="@$source_epoch" --owner=0 --group=0 --numeric-owner \
    --exclude=.git -czf "$output_dir/nember-source-1.2.7.tar.gz" \
    -C "$work_dir" nember-source-1.2.7
tar --sort=name --mtime="@$source_epoch" --owner=0 --group=0 --numeric-owner \
    -czf "$output_dir/$package_name.tar.gz" -C "$work_dir" "$package_name"
(
    cd "$output_dir"
    sha256sum "$package_name.tar.gz" nember-source-1.2.7.tar.gz > SOURCE-BUILD-SHA256SUMS.txt
)
printf 'Built and checked: %s\nGPU and accepted-share tests are still required.\n' "$output_dir/$package_name.tar.gz"
