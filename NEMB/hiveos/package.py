#!/usr/bin/env python3
"""Package the pinned CUDA 12.4.1 source build for HiveOS without running it."""

import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import tempfile

VERSION = "1.2.7_hive.1"
UPSTREAM_COMMIT = "f73165a8da4d3ab8bfb6cd893684494f4b3ec545"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def unpack(archive, destination):
    with tarfile.open(str(archive), "r:*") as bundle:
        members = bundle.getmembers()
        if len(members) > 4096 or sum(member.size for member in members) > 2 * 1024 ** 3:
            raise ValueError("archive source trop grande")
        seen = set()
        for member in members:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or "\\" in member.name:
                raise ValueError("chemin d'archive interdit : " + member.name)
            if not member.isdir() and not member.isfile():
                raise ValueError("liens et fichiers spéciaux interdits : " + member.name)
            if str(name) in seen:
                raise ValueError("entrée d'archive en double : " + member.name)
            seen.add(str(name))
            target = destination.joinpath(*name.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)


def build(archive, checksum, output):
    # Hive custom-get separates miner/version at the final hyphen.
    if "-" in VERSION:
        raise ValueError("la version du package HiveOS ne peut pas contenir de tiret")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", checksum) or sha256(archive) != checksum.lower():
        raise ValueError("SHA256 de l'archive source incorrect")
    scripts = Path(__file__).resolve().parent
    output.mkdir(parents=True, exist_ok=True)
    filename = "nember-gpu-" + VERSION + ".tar.gz"
    with tempfile.TemporaryDirectory(prefix="nember-package-") as temporary:
        root = Path(temporary)
        extracted = root / "source"
        extracted.mkdir()
        unpack(archive, extracted)
        binaries = [path for path in extracted.rglob("nember-miner") if path.is_file()]
        if len(binaries) != 1:
            raise ValueError("l'archive doit contenir exactement un binaire nember-miner")
        binary = binaries[0]
        with binary.open("rb") as handle:
            header = handle.read(64)
        if len(header) < 20 or header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
            raise ValueError("le binaire doit être un ELF Linux x86_64")
        metadata = json.loads((binary.parent / "build-info.json").read_text(encoding="utf-8"))
        if (metadata.get("upstream_commit") != UPSTREAM_COMMIT or
                metadata.get("upstream_version") != "1.2.7" or
                metadata.get("cuda_version") != "12.4.1"):
            raise ValueError("ce package requiert la source épinglée et CUDA 12.4.1")
        for license_name in ("LICENSE", "LICENSE-ethash.txt"):
            if not (binary.parent / license_name).is_file():
                raise ValueError("licence manquante : " + license_name)
        package = root / "nember-gpu"
        package.mkdir()
        shutil.copytree(str(binary.parent), str(package / "vendor"))
        (package / "vendor" / "nember-miner").chmod(0o755)
        for filename_to_copy in ("h-manifest.conf", "h-config.sh", "h-run.sh", "h-stats.sh", "hiveos.py"):
            destination = package / filename_to_copy
            shutil.copyfile(str(scripts / filename_to_copy), str(destination))
            destination.chmod(0o755 if filename_to_copy.endswith((".sh", ".py")) else 0o644)
        manifest = (package / "h-manifest.conf").read_text(encoding="utf-8")
        if "CUSTOM_VERSION=" + VERSION + "\n" not in manifest:
            raise ValueError("version du manifest différente de celle du package")
        for document in ("README.md", "FLIGHT-SHEET.md"):
            if (scripts.parent / document).is_file():
                shutil.copyfile(str(scripts.parent / document), str(package / document))
        artifact = root / filename
        # Stable metadata keeps an identical source build/package reproducible.
        with artifact.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
                with tarfile.open(fileobj=compressed, mode="w") as bundle:
                    for path in [package] + sorted(package.rglob("*")):
                        info = bundle.gettarinfo(str(path), str(path.relative_to(root)))
                        info.uid = info.gid = info.mtime = 0
                        info.uname = info.gname = ""
                        info.mode = 0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644
                        if path.is_file():
                            with path.open("rb") as handle:
                                bundle.addfile(info, handle)
                        else:
                            bundle.addfile(info)
        destination = output / filename
        shutil.copyfile(str(artifact), str(destination))
        digest = sha256(destination)
        (output / (filename + ".sha256")).write_text(digest + "  " + filename + "\n", encoding="utf-8")
        print(str(destination.resolve()))
        print("SHA256 " + digest)


if __name__ == "__main__":
    try:
        archive_arg, checksum_arg, output_arg = sys.argv[1:]
        build(Path(archive_arg), checksum_arg, Path(output_arg))
    except (OSError, ValueError, tarfile.TarError) as error:
        print("NEMB package : " + str(error), file=sys.stderr)
        sys.exit(1)
