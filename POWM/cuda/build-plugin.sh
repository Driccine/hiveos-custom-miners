#!/usr/bin/env bash
# Called by build.sh after verifying the exact v1.0.2 source archive.
set -euo pipefail
mkdir -p build/cuda-pkgs
cuda="$PWD/build/cuda-12.9.1"
mkdir -p "$cuda"
while read -r hash component path; do
    file="build/cuda-pkgs/$component.tar.xz"
    download_checked "$file" "$hash" "https://developer.download.nvidia.com/compute/cuda/redist/$path"
    tar -xJf "$file" --no-same-owner -C "$cuda" --strip-components=1
done < cuda/redistrib.lock
ln -sfn lib "$cuda/lib64"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
tar -xzf build/PowMachina-source-v1.0.2.tar.gz --no-same-owner -C "$tmp" --strip-components=1
# Build against bookworm headers, including on hosts with glibc 2.41 math declarations.
download_checked build/cuda-pkgs/libc-dev.deb 0218fc2befcd784c1b0c6292c0a137ce89fad054efaa579ad083bee0f2c01aae \
  "https://deb.debian.org/debian/pool/main/g/glibc/libc6-dev_2.36-9+deb12u14_amd64.deb"
dpkg-deb -x build/cuda-pkgs/libc-dev.deb "$tmp/sysroot"
export CPLUS_INCLUDE_PATH="$tmp/sysroot/usr/include/x86_64-linux-gnu:$tmp/sysroot/usr/include"
src="$tmp/machinahash-cuda"
patch --batch --fuzz=0 -p1 -d "$src" < cuda/host-wait.patch
patch --batch --fuzz=0 -p1 -d "$src" < cuda/batch.patch
cp cuda/wait.hpp "$src/plugin/"
output="$PWD/build/libpowm-la.so"
(
    cd "$src"
    args=()
    for arch in 75 80 86 89 90 120; do args+=(-gencode "arch=compute_$arch,code=sm_$arch"); done
    "$cuda/bin/nvcc" -O3 -std=c++17 --threads 2 -shared -Xcompiler -fPIC -cudart static \
        "${args[@]}" -gencode arch=compute_120,code=compute_120 \
        -Xptxas -v -o "$output" plugin/powm_cuda.cu
)
"$cuda/bin/cuobjdump" --list-elf "$output" > build/architectures.txt
cat build/architectures.txt
for arch in 75 80 86 89 90 120; do grep -q "sm_$arch\." build/architectures.txt; done
readelf --version-info "$output" | grep -oE '(CXXABI|GLIBCXX|GLIBC)_[0-9.]+' | sort -Vu | xargs
sha256sum build/libpowm-la.so | sed 's@  build/@  @' > build/low-la.sha256
