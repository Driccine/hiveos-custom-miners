"""Chargeur local pour les images HiveOS dont la glibc précède la 2.34."""
import fcntl
import hashlib
import http.client
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request


# Debian 12 amd64, index Packages.xz signé du 11 juillet 2026. L'identifiant
# snapshot sert uniquement à retrouver le paquet. Chaque octet est vérifié
# par SHA-256 avant extraction, y compris si le miroir change de version.
_PACKAGES = (
    ("glibc/libc6_2.36-9+deb12u14_amd64.deb", 2759320,
     "ba4f88f73dbc3ae9055f3c20f4523bfdbaf1ad13ff95e258924f77d20b4fbedf",
     "c534c6c7f912b61ca26b7cf4082235a0343b8751"),
    ("gcc-12/libgcc-s1_12.2.0-14+deb12u1_amd64.deb", 49856,
     "3016e62cb4b7cd8038822870601f5ed131befe942774d0f745622cc77d8a88f7",
     "c72798568b9086ecacf3d46e420c6d90b78ce50d"),
    ("gcc-12/libstdc++6_12.2.0-14+deb12u1_amd64.deb", 612604,
     "5cd3171216d4ab0fc911cfe9c35509bf2dd8f47761c43b7f6a4296701551a24d",
     "b1d2dc0cd7bcd57fa4b1ea6dd27a40384d45b937"),
)
_LD = "ld-linux-x86-64.so.2"
_LIBS_HASH = "ed70a2400e7b79b83b5166204304dfc9eac2ff69d47a42015c88b2b0fb85bc3a"


def _download(path, size, digest, snapshot):
    urls = ("https://deb.debian.org/debian/pool/main/g/" + path,
            "https://snapshot.debian.org/file/" + snapshot)
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=30) as reply:
                data = reply.read(size + 1)
            if len(data) == size and hashlib.sha256(data).hexdigest() == digest:
                return data
            reason = "taille ou SHA-256 incorrect"
        except (OSError, http.client.HTTPException) as exc:
            reason = str(exc)
    raise RuntimeError("Impossible de vérifier le paquet Debian {} ({})".format(path, reason))


def _check(directory):
    """Vérifie aussi les bibliothèques conservées entre deux démarrages."""
    digest = hashlib.sha256()
    if directory.is_symlink() or not directory.is_dir():
        return False
    for entry in sorted(directory.iterdir()):
        if entry.is_symlink() or not entry.is_file():
            return False
        digest.update(os.fsencode(entry.name) + b"\0" + hashlib.sha256(entry.read_bytes()).digest())
    return digest.hexdigest() == _LIBS_HASH and os.access(str(directory / _LD), os.X_OK)


def _prepare(cache, target):
    if target.exists() or target.is_symlink():
        if not _check(target):
            raise RuntimeError("Cache POWM invalide ou non exécutable : {}".format(target))
        return
    if not shutil.which("dpkg-deb"):
        raise RuntimeError("dpkg-deb est requis pour extraire les bibliothèques privées de POWM")
    with tempfile.TemporaryDirectory(dir=str(cache)) as tmp:
        root = Path(tmp) / "root"
        archive = Path(tmp) / "pkg.deb"
        for package in _PACKAGES:
            archive.write_bytes(_download(*package))
            # Extraction uniquement. Aucun script du paquet n'est lancé.
            subprocess.run(["dpkg-deb", "-x", str(archive), str(root)], check=True, timeout=60)
        libs = root / "lib/x86_64-linux-gnu"
        shutil.copyfile(str(root / "usr/lib/x86_64-linux-gnu/libstdc++.so.6"),
                        str(libs / "libstdc++.so.6"))
        if not _check(libs):
            raise RuntimeError("Échec du contrôle des bibliothèques privées de POWM")
        libs.rename(target)


def prefix():
    """Renvoie le préfixe de commande sans toucher aux bibliothèques système.

    Avec le chargeur privé, passer le binaire et --cuda-lib en chemins absolus.
    """
    try:
        info = os.confstr("CS_GNU_LIBC_VERSION") or ""
        if not info.startswith("glibc "):
            raise RuntimeError("Impossible d'identifier la glibc sur ce système")
        if tuple(map(int, info.split()[1].split(".")[:2])) >= (2, 34):
            return []
        if os.uname().machine != "x86_64":
            raise RuntimeError("Le chargeur privé POWM exige Linux x86_64")
        cache = Path.home().absolute() / ".cache/powmachina-hiveos"
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        if ":" in str(cache) or ";" in str(cache) or "$" in str(cache):
            raise RuntimeError("Chemin incompatible avec le chargeur POWM : {}".format(cache))
        target = cache / ("libs-" + _LIBS_HASH[:16])
        fd = os.open(str(cache), os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if st.st_uid != os.geteuid() or st.st_mode & 0o077:
                raise RuntimeError("Le cache POWM doit être privé (0700) : {}".format(cache))
            fcntl.flock(fd, fcntl.LOCK_EX)
            _prepare(cache, target)
        finally:
            os.close(fd)
        return [str(target / _LD), "--library-path", str(target)]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Échec du chargement de la glibc privée de POWM : {}".format(exc)) from exc
