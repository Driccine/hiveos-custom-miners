#!/usr/bin/env python3
"""Install the checksum-pinned private runtime without changing HiveOS's Python/CUDA.

This bootstrap deliberately uses only Python 3.6+ standard-library features.
Only the selected executable path is printed on stdout by `ensure`.
"""
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request

BASE = pathlib.Path(__file__).resolve().parent


def log(message):
    print("SHBC setup: " + message, file=sys.stderr, flush=True)


def sha256(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source(base=BASE):
    source = base / "miner"
    provenance = json.loads((source / "UPSTREAM.json").read_text())
    for name, expected in provenance["files"].items():
        if pathlib.Path(name).name != name or sha256(source / name) != expected:
            raise RuntimeError("integrite du source ou du correctif invalide: " + name)
    return provenance["commit"]


def check_host():
    if sys.version_info < (3, 6):
        raise RuntimeError("le bootstrap necessite Python 3.6 ou plus recent")
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise RuntimeError("ce package est reserve a Linux x86_64 (HiveOS)")
    try:
        libc = ctypes.CDLL(None)
        libc.gnu_get_libc_version.restype = ctypes.c_char_p
        version = libc.gnu_get_libc_version().decode("ascii")
        if tuple(int(x) for x in version.split(".")[:2]) < (2, 27):
            raise RuntimeError("GLIBC " + version + " incompatible: minimum 2.27. Ne pas remplacer la GLIBC du rig.")
    except AttributeError:
        raise RuntimeError("une distribution Linux utilisant GLIBC >= 2.27 est necessaire")


class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise RuntimeError("redirection de telechargement non HTTPS refusee")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(item, cache):
    name = item["filename"]
    if pathlib.Path(name).name != name or urllib.parse.urlsplit(item["url"]).scheme != "https":
        raise RuntimeError("entree de dependance invalide")
    destination = cache / name
    expected_size = item["size"]
    if destination.exists() and destination.stat().st_size == expected_size and sha256(destination) == item["sha256"]:
        log(name + " deja verifie")
        return destination
    opener = urllib.request.build_opener(HTTPSOnly())
    for attempt in range(1, 4):
        part = cache / (name + ".part")
        try:
            log("telechargement " + name + " (" + str(round(expected_size / 1000000, 1)) + " Mo)")
            req = urllib.request.Request(item["url"], headers={"User-Agent": "shbc-gpu-hive/0.1.0"})
            digest, length, reported = hashlib.sha256(), 0, 0
            with contextlib.closing(opener.open(req, timeout=45)) as response, open(str(part), "wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    length += len(chunk)
                    if length > expected_size:
                        raise RuntimeError("taille superieure a la dependance epinglee")
                    digest.update(chunk)
                    out.write(chunk)
                    if length - reported >= 100000000:
                        log(name + ": " + str(length // 1000000) + " / " + str(expected_size // 1000000) + " Mo")
                        reported = length
            if length != expected_size or digest.hexdigest() != item["sha256"]:
                raise RuntimeError("taille ou SHA-256 invalide pour " + name)
            os.replace(str(part), str(destination))
            return destination
        except Exception as error:
            if part.exists():
                part.unlink()
            if attempt == 3:
                raise RuntimeError("telechargement impossible: " + name + ": " + str(error))
            log("nouvelle tentative " + str(attempt + 1) + ": " + str(error))
            time.sleep(2)


def unpack_python(archive, target, root="python"):
    # Check lexical paths first, then resolve each destination against already
    # extracted links. Lexical checks alone cannot stop chained symlink escapes.
    import posixpath
    with tarfile.open(str(archive), "r:gz") as source:
        members = source.getmembers()
        for member in members:
            name = member.name.rstrip("/")
            normalized = posixpath.normpath(name)
            if normalized != root and not normalized.startswith(root + "/"):
                raise RuntimeError("chemin d'archive Python non autorise")
            if name.startswith("/") or ".." in name.split("/") or member.isdev() or member.isfifo():
                raise RuntimeError("type ou chemin d'archive Python non autorise")
            if member.issym() or member.islnk():
                link = member.linkname
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), link) if member.issym() else link)
                if link.startswith("/") or (resolved != root and not resolved.startswith(root + "/")):
                    raise RuntimeError("lien d'archive Python non autorise")
        allowed = (target / root).resolve()
        directories, hardlinks = [], []
        for member in members:
            path = target / member.name
            checked = [path.resolve()]
            if member.issym():
                checked.append((path.parent / member.linkname).resolve())
            elif member.islnk():
                checked.append((target / member.linkname).resolve())
            if any(os.path.commonpath([str(allowed), str(p)]) != str(allowed) for p in checked):
                raise RuntimeError("lien d'archive Python sortant du runtime refuse")
            if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
                raise RuntimeError("type d'archive Python non autorise")
            # Extract only the four explicitly permitted types ourselves. This
            # keeps relative-link semantics consistent on HiveOS Python 3.6-3.10
            # and newer Python releases; no owner or special mode is restored.
            path.parent.mkdir(parents=True, exist_ok=True)
            if member.isdir():
                path.mkdir(exist_ok=True)
                directories.append((path, member.mode & 0o777))
            elif member.issym():
                os.symlink(member.linkname, str(path))
            elif member.islnk():
                hardlinks.append((path, target / member.linkname))
            else:
                with contextlib.closing(source.extractfile(member)) as content, open(str(path), "wb") as output:
                    shutil.copyfileobj(content, output)
                os.chmod(str(path), member.mode & 0o777)
        for path, link in hardlinks:
            if any(os.path.commonpath([str(allowed), str(p.resolve())]) != str(allowed) for p in (path, link)):
                raise RuntimeError("lien physique sortant du runtime refuse")
            if not link.is_file():
                raise RuntimeError("cible de lien physique absente ou non reguliere")
            os.link(str(link), str(path))
        for path, mode in reversed(directories):
            os.chmod(str(path), mode)


def runtime_env(python):
    runtime_root = python.parent.parent
    site = runtime_root / "lib" / "python3.11" / "site-packages"
    env = dict(os.environ)
    for key in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD"):
        env.pop(key, None)
    libs = [site / "nvidia" / n / "lib" for n in ("cuda_runtime", "cuda_nvrtc", "cublas")]
    env["LD_LIBRARY_PATH"] = ":".join(str(p) for p in libs) + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    env["CUDA_PATH"] = str(site / "nvidia" / "cuda_runtime")
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["CUPY_TF32"] = "0"
    env["NVIDIA_TF32_OVERRIDE"] = "0"
    return env


def verify_runtime(python, manifest):
    script = (
        "import ctypes, importlib.metadata as m, json, numpy, cupy; "
        "expected=json.loads(" + repr(json.dumps({w["name"]: w["version"] for w in manifest["wheels"]})) + "); "
        "assert all(m.version(k)==v for k,v in expected.items()), 'version de dependance incorrecte'; "
        "[ctypes.CDLL(n) for n in ('libcudart.so.12','libnvrtc.so.12','libcublas.so.12')]; "
        "print('Python, NumPy, CuPy, CUDA runtime, NVRTC et cuBLAS verifies')"
    )
    subprocess.run([str(python), "-I", "-c", script], env=runtime_env(python), check=True,
                   stdout=sys.stderr, stderr=sys.stderr, timeout=90)


def ensure(base=BASE):
    check_host()
    verify_source(base)
    manifest_path = base / "dependencies.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    identity = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest.get("schema") != 1:
        raise RuntimeError("schema de dependances inconnu")
    runtime = base / ".runtime"
    runtime.mkdir(exist_ok=True)
    # A separate lock also protects direct h-check calls during a miner start.
    with open(str(runtime / "setup.lock"), "a") as lock:
        log("verification du runtime prive")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        target = runtime / identity[:16]
        python = target / manifest["python"]["archive_root"] / manifest["python"]["executable"]
        marker = target / ".ready"
        if marker.exists() and marker.read_text().strip() == identity and python.is_file():
            verify_runtime(python, manifest)
            return python
        cache = runtime / "downloads"
        cache.mkdir(exist_ok=True)
        total_size = sum(x["size"] for x in [manifest["python"]] + manifest["wheels"])
        if shutil.disk_usage(str(runtime)).free < 3 * total_size:
            raise RuntimeError("espace disque insuffisant: liberer au moins " + str(round(3 * total_size / 1e9, 1)) + " Go")
        log("premiere installation: environ " + str(round(total_size / 1e6)) + " Mo a telecharger; aucune modification des pilotes")
        python_archive = download(manifest["python"], cache)
        wheels = [download(w, cache) for w in manifest["wheels"]]
        # A failed previous installation belongs only to this package/runtime hash.
        if target.exists():
            shutil.rmtree(str(target))
        target.mkdir()
        try:
            unpack_python(python_archive, target, manifest["python"]["archive_root"])
            # Offline install from the already SHA-256-verified wheel files; no pip resolver network.
            log("installation des bibliotheques dans le dossier du mineur")
            subprocess.run([str(python), "-I", "-m", "pip", "--isolated", "install", "--no-index", "--no-deps",
                            "--disable-pip-version-check"] + [str(w) for w in wheels],
                           env=runtime_env(python), check=True, stdout=sys.stderr, stderr=sys.stderr, timeout=600)
            verify_runtime(python, manifest)
            marker.write_text(identity + "\n")
        except BaseException:
            # Never mark an incomplete environment usable.
            if marker.exists():
                marker.unlink()
            raise
        log("runtime pret; les prochains demarrages reutiliseront cette installation")
        return python


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "ensure"
    if action == "ensure":
        print(str(ensure()), flush=True)
    elif action == "verify-source":
        print("SHBC source et correctifs SHA-256 OK; revision amont: " + verify_source())
    else:
        raise RuntimeError("usage: bootstrap.py ensure|verify-source")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        log("ECHEC: " + (str(error) or "installation interrompue"))
        sys.exit(1)
