#!/usr/bin/env bash
# Build the original GPU worker using pinned sources and native RTX machine code.
set -euo pipefail
cd "$(dirname "$0")"
rev=83bced4d33ae75f40127651b8c1bb8c4e8d3cfd6
out=$PWD/build
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
base=https://developer.download.nvidia.com/compute/cuda/redist
src="$out/source"
tool="$tmp/cuda"
mkdir -p "$tool" "$src"
dep() {
    local file="$1-linux-x86_64-$2-archive.tar.xz"
    curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "$base/$1/linux-x86_64/$file" -o "$tmp/$file"
    echo "$3  $tmp/$file" | sha256sum --check
    tar -xf "$tmp/$file" --strip-components=1 -C "$tool"
}
if [[ ! -e "$src/REVISION" ]]; then
    git init -q "$tmp/git"
    git -C "$tmp/git" fetch --no-tags --depth=1 https://git.tcash.one/tcash/tcash-desktop.git "$rev"
    test "$(git -C "$tmp/git" rev-parse FETCH_HEAD)" = "$rev"
    git -C "$tmp/git" archive "$rev:miners" gpu/worker.cpp vendor/cuda_djezo vendor/opencl/tcash_eh_blake3.h README.md licenses | tar -xf - -C "$src"
    echo "$rev" > "$src/REVISION"
fi
test "$(cat "$src/REVISION")" = "$rev"
if [[ -f upstream.sha256 ]]; then (cd "$src"; sha256sum -c ../../upstream.sha256); fi
(cd "$src"; sha256sum gpu/worker.cpp vendor/cuda_djezo/* vendor/opencl/tcash_eh_blake3.h)
dep cuda_cccl 12.4.127 e1636f27a142d24e73dfd831c54bbf5575b498fd5900648d7372fae46f824fdf
dep cuda_cudart 12.4.127 0483bff9a36e7a44465db3cd42874f6f70f019297dcf803fbefcbf58d7448c8f
dep cuda_nvcc 12.4.131 7ffba1ada0e4b8c17e451ac7a60d386aa2642ecd08d71202a0b100c98bd74681
cp "$tool/LICENSE" "$out/NVIDIA-CUDA-Toolkit.txt"
solver="$src/vendor/cuda_djezo"
targets=()
for sm in 75 80 86 89; do targets+=("--generate-code=arch=compute_$sm,code=sm_$sm"); done
"$tool/bin/nvcc" --version
"$tool/bin/nvcc" --fatbin --std=c++17 -DTCASH_EH_BLAKE3 -Xptxas=-dlcm=ca -Xptxas=-dscm=cs "${targets[@]}" "$solver/equi_miner.cu" -o "$tmp/kernels.fatbin"
python3 - "$tmp/kernels.fatbin" "$tmp/kernels.inc" <<'PY'
import sys, pathlib
data = pathlib.Path(sys.argv[1]).read_bytes()
with open(sys.argv[2], 'w') as f:
    for i in range(0, len(data), 24):
        print(','.join(map(str, data[i:i+24])) + ',', file=f)
PY
g++ -std=c++17 -O3 -DTCASH_CUDA_WORKER -DTCASH_EH_BLAKE3 -DNOMINMAX \
    -I"$solver" -I"$src/vendor/opencl" -I"$tool/include" -I"$tmp" \
    "$src/gpu/worker.cpp" "$solver/cuda_djezo.cpp" -ldl -o "$out/tcash-pool-cuda"
PYTHONPATH=hiveos python3 -B - "$tmp/kernels.fatbin" <<'PY'
from pathlib import Path
import sys, engine
p = Path('build/tcash-pool-cuda')
engine.abi(p)
assert engine.fatbin(p.read_bytes()) == Path(sys.argv[1]).read_bytes()
PY
readelf -d "$out/tcash-pool-cuda" | grep NEEDED
(cd "$out"; sha256sum tcash-pool-cuda > worker.sha256)

