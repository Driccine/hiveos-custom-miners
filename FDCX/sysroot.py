"""Install a pinned Debian 11 amd64 GCC/GLIBC/OpenCL build sysroot without root privileges."""
import concurrent.futures
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

root = Path(sys.argv[1]).resolve()
root.mkdir(parents=True, exist_ok=True)
packages = root.parent / "fdcx-debs"
packages.mkdir(exist_ok=True)
manifest = Path(__file__).with_name("bullseye-amd64.sha256").read_text().splitlines()


def download(line):
    checksum, name = line.split()
    dest = packages / Path(name).name
    url = "https://deb.debian.org/debian/" + name
    for attempt in range(3):
        try:
            if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != checksum:
                with urllib.request.urlopen(url, timeout=90) as res, dest.open("wb") as file:
                    shutil.copyfileobj(res, file)
            if hashlib.sha256(dest.read_bytes()).hexdigest() != checksum:
                raise ValueError("archive SHA-256 mismatch: " + name)
            return dest
        except (OSError, ValueError):
            if attempt == 2:
                raise


with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    for deb in pool.map(download, manifest):
        subprocess.run(["dpkg-deb", "-x", str(deb), str(root)], check=True)

# Debian packages contain absolute symlinks intended for /. Keep their targets inside the sysroot.
for entry in root.rglob("*"):
    if entry.is_symlink():
        target = os.readlink(entry)
        if target.startswith("/") and (root / target[1:]).exists():
            entry.unlink()
            entry.symlink_to(os.path.relpath(root / target[1:], entry.parent))

toolchain = root.parent / "fdcx-toolchain.cmake"
library = str(root / "usr/lib/x86_64-linux-gnu")
gcc = str(root / "usr/lib/gcc/x86_64-linux-gnu/10")
toolchain.write_text(f'''set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_SYSROOT "{root}")
set(CMAKE_C_COMPILER "{root}/usr/bin/gcc-10")
set(CMAKE_CXX_COMPILER "{root}/usr/bin/g++-10")
set(CMAKE_C_FLAGS_INIT "-B{library}/ -B{gcc}/")
set(CMAKE_CXX_FLAGS_INIT "-B{library}/ -B{gcc}/")
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
''')
