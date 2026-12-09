#!/usr/bin/env bash
# Compile with the host compiler. For cross builds CMake accepts CMAKE_TOOLCHAIN_FILE.
set -euo pipefail
src=$(realpath "${1:?upstream checkout}")
work=$(realpath -m "${2:?build directory}")
mkdir -p "$work"
test "$(git -C "$src" rev-parse HEAD)" = b12e693ac9cd247f017f6002f7201660b4064052
test "$(git -C "$src/fdcx-hash" rev-parse HEAD)" = 413684a50c87b740e702db44eae513e89ff96769
curl -fsSL --retry 3 https://codeload.github.com/open-source-parsers/jsoncpp/tar.gz/refs/tags/1.9.8 -o "$work/jsoncpp.tar.gz"
(cd "$work" && echo '51828cf3574281d2b79ec2a1c56a9e4c20cc1103711321ea96384cffb8d2d904  jsoncpp.tar.gz' | sha256sum -c -)
tar -C "$work" -xf "$work/jsoncpp.tar.gz"
toolchain=()
if [[ -n ${CMAKE_TOOLCHAIN_FILE:-} ]]; then toolchain+=("-DCMAKE_TOOLCHAIN_FILE=$CMAKE_TOOLCHAIN_FILE"); fi
cmake -S "$work/jsoncpp-1.9.8" -B "$work/json-build" "${toolchain[@]}" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$work/json" -DCMAKE_INSTALL_LIBDIR=lib \
    -DBUILD_SHARED_LIBS=OFF -DBUILD_STATIC_LIBS=ON -DBUILD_OBJECT_LIBS=OFF \
    -DJSONCPP_WITH_TESTS=OFF -DJSONCPP_WITH_POST_BUILD_UNITTEST=OFF -DJSONCPP_WITH_EXAMPLE=OFF
cmake --build "$work/json-build" --parallel "${JOBS:-3}"
cmake --install "$work/json-build"
cmake -S "$src" -B "$work/miner" "${toolchain[@]}" -DCMAKE_BUILD_TYPE=Release \
    -Djsoncpp_DIR="$work/json/lib/cmake/jsoncpp" -DAPICORE=ON -DBoost_USE_STATIC_LIBS=ON \
    -DCMAKE_EXE_LINKER_FLAGS=-static-libgcc
cmake --build "$work/miner" --target fdcxminer --parallel "${JOBS:-3}"
