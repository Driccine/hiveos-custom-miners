#!/usr/bin/env bash
set -euo pipefail
directory=$(cd -- "$(dirname -- "$0")" && pwd)
# The input is the source build's archive, not the CUDA 12.8 upstream binary.
# Resolve relative arguments before changing directory.
archive=$(realpath -- "${1:?Usage: build-package.sh ARCHIVE SHA256 [OUTPUT_DIRECTORY]}")
sha=${2:?SHA256 required}
output=${3:-"$directory/../dist"}
for script in "$directory"/h-*.sh; do bash -n "$script"; done
python3 "$directory/package.py" "$archive" "$sha" "$output"
