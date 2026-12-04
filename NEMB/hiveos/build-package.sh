#!/usr/bin/env bash
set -euo pipefail
directory=$(cd -- "$(dirname -- "$0")" && pwd)
# Input is a prepared source build (default) or the pinned upstream CUDA 12.8 wrapper.
# Resolve relative arguments before changing directory.
archive=$(realpath -- "${1:?Usage: build-package.sh ARCHIVE SHA256 [OUTPUT_DIRECTORY] [cuda124|cuda128]}")
sha=${2:?SHA256 required}
output=${3:-"$directory/../dist"}
profile=${4:-cuda124}
if (( $# > 4 )); then
  printf '%s\n' 'Usage: build-package.sh ARCHIVE SHA256 [OUTPUT_DIRECTORY] [cuda124|cuda128]' >&2
  exit 1
fi
for script in "$directory"/h-*.sh; do bash -n "$script"; done
python3 "$directory/package.py" "$archive" "$sha" "$output" "$profile"
