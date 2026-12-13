"""Targeted tests for the installer trust boundary; no network or GPU required."""
import contextlib
import hashlib
import importlib.util
import io
import json
import pathlib
import tarfile
import tempfile
import types
import unittest
from unittest import mock

HIVEOS = pathlib.Path(__file__).resolve().parents[1] / "hiveos"
SPEC = importlib.util.spec_from_file_location("shbc_bootstrap_tested", str(HIVEOS / "bootstrap.py"))
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.logs = contextlib.redirect_stderr(io.StringIO())
        self.logs.__enter__()

    def tearDown(self):
        self.logs.__exit__(None, None, None)
        self.tmp.cleanup()

    def dependency(self, data=b"verified wheel bytes"):
        return {"filename": "dependency.whl", "url": "https://example.test/dependency.whl",
                "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def archive(self, entries):
        path = self.root / "input.tar.gz"
        with tarfile.open(str(path), "w:gz") as archive:
            for name, kind, value in entries:
                entry = tarfile.TarInfo(name)
                entry.mode = 0o755 if kind == "dir" else 0o644
                if kind == "file":
                    entry.size = len(value)
                    archive.addfile(entry, io.BytesIO(value))
                else:
                    entry.type = {"dir": tarfile.DIRTYPE, "link": tarfile.SYMTYPE,
                                  "hardlink": tarfile.LNKTYPE, "fifo": tarfile.FIFOTYPE}[kind]
                    if kind in ("link", "hardlink"):
                        entry.linkname = value
                    archive.addfile(entry)
        return path

    def test_valid_cached_dependency_does_not_contact_network(self):
        data = b"verified wheel bytes"
        item = self.dependency(data)
        (self.root / item["filename"]).write_bytes(data)
        with mock.patch.object(bootstrap.urllib.request, "build_opener") as opener:
            self.assertEqual(bootstrap.download(item, self.root), self.root / item["filename"])
            opener.assert_not_called()

    def test_corrupt_cached_dependency_is_replaced_only_after_hash_check(self):
        data = b"verified wheel bytes"
        item = self.dependency(data)
        destination = self.root / item["filename"]
        destination.write_bytes(b"corrupt wheel bytes!")
        opener = mock.Mock()
        opener.open.side_effect = lambda *a, **k: io.BytesIO(data)
        with mock.patch.object(bootstrap.urllib.request, "build_opener", return_value=opener):
            bootstrap.download(item, self.root)
        self.assertEqual(destination.read_bytes(), data)

    def test_bad_download_checksum_never_installs_destination(self):
        item = self.dependency(b"good")
        opener = mock.Mock()
        opener.open.side_effect = lambda *a, **k: io.BytesIO(b"evil")
        with mock.patch.object(bootstrap.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(bootstrap.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                bootstrap.download(item, self.root)
        self.assertFalse((self.root / item["filename"]).exists())
        self.assertFalse((self.root / (item["filename"] + ".part")).exists())

    def test_oversized_download_never_installs_destination(self):
        item = self.dependency(b"ok")
        opener = mock.Mock()
        opener.open.side_effect = lambda *a, **k: io.BytesIO(b"oversized")
        with mock.patch.object(bootstrap.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(bootstrap.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "taille"):
                bootstrap.download(item, self.root)
        self.assertFalse((self.root / item["filename"]).exists())

    def test_dependency_disallows_paths_and_plain_http(self):
        for field, value in (("filename", "../dependency.whl"), ("url", "http://example.test/file")):
            item = self.dependency()
            item[field] = value
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                bootstrap.download(item, self.root)

    def test_redirect_cannot_downgrade_https(self):
        with self.assertRaisesRegex(RuntimeError, "HTTPS"):
            bootstrap.HTTPSOnly().redirect_request(None, None, 302, "", {}, "http://example.test/file")

    def test_archive_accepts_regular_portable_python_symlink(self):
        archive = self.archive([
            ("python", "dir", None), ("python/bin", "dir", None),
            ("python/bin/python3.11", "file", b"python executable"),
            ("python/bin/python3", "link", "python3.11"),
        ])
        target = self.root / "target"
        target.mkdir()
        bootstrap.unpack_python(archive, target)
        self.assertEqual((target / "python/bin/python3").read_bytes(), b"python executable")

    def test_archive_accepts_nested_relative_terminfo_symlink(self):
        # Real CPython standalone archives contain these ../ links. Older
        # tarfile data_filter backports can resolve the link against the wrong
        # base even though both endpoints stay inside the Python directory.
        archive = self.archive([
            ("python", "dir", None), ("python/share", "dir", None),
            ("python/share/terminfo", "dir", None),
            ("python/share/terminfo/a", "dir", None),
            ("python/share/terminfo/1", "dir", None),
            ("python/share/terminfo/a/adm1178", "file", b"terminal definition"),
            ("python/share/terminfo/1/1178", "link", "../a/adm1178"),
        ])
        target = self.root / "target"
        target.mkdir()
        bootstrap.unpack_python(archive, target)
        symlink = target / "python/share/terminfo/1/1178"
        self.assertTrue(symlink.is_symlink())
        self.assertEqual(symlink.read_bytes(), b"terminal definition")

    def test_archive_accepts_contained_hardlink(self):
        archive = self.archive([
            ("python", "dir", None), ("python/lib", "dir", None),
            ("python/lib/original", "file", b"shared contents"),
            ("python/lib/alias", "hardlink", "python/lib/original"),
        ])
        target = self.root / "target"
        target.mkdir()
        bootstrap.unpack_python(archive, target)
        self.assertEqual((target / "python/lib/alias").read_bytes(), b"shared contents")
        self.assertEqual((target / "python/lib/alias").stat().st_ino,
                         (target / "python/lib/original").stat().st_ino)

    def test_archive_strips_setuid_setgid_and_preserves_executable(self):
        archive = self.root / "input.tar.gz"
        with tarfile.open(str(archive), "w:gz") as stream:
            directory = tarfile.TarInfo("python")
            directory.type, directory.mode = tarfile.DIRTYPE, 0o755
            stream.addfile(directory)
            executable = tarfile.TarInfo("python/executable")
            executable.mode, executable.size = 0o6755, 4
            stream.addfile(executable, io.BytesIO(b"code"))
        target = self.root / "target"
        target.mkdir()
        bootstrap.unpack_python(archive, target)
        mode = (target / "python/executable").stat().st_mode
        self.assertEqual(mode & 0o7000, 0)
        self.assertEqual(mode & 0o111, 0o111)

    def test_archive_rejects_traversal_absolute_paths_and_special_files(self):
        cases = [("python/../../escape", "file", b"x"), ("/python/escape", "file", b"x"),
                 ("python/bin/link", "link", "/etc/passwd"),
                 ("python/bin/link", "hardlink", "../../escape"),
                 ("python/fifo", "fifo", None)]
        for entry in cases:
            with self.subTest(entry=entry):
                archive = self.archive([entry])
                target = self.root / "target"
                target.mkdir(exist_ok=True)
                with self.assertRaises(RuntimeError):
                    bootstrap.unpack_python(archive, target)

    def test_archive_rejects_symlink_chain_escape(self):
        # Both links look contained after lexical normalization. Resolving the
        # previously extracted link reveals that the second one escapes target.
        archive = self.archive([
            ("python", "dir", None), ("python/dir", "dir", None),
            ("python/dir/link", "link", ".."),
            ("python/dir/link/sub", "link", "../../outside"),
            ("python/sub/sentinel", "file", b"must never escape"),
        ])
        target = self.root / "target"
        outside = self.root / "outside"
        target.mkdir()
        outside.mkdir()
        with self.assertRaises(RuntimeError):
            bootstrap.unpack_python(archive, target)
        self.assertFalse((outside / "sentinel").exists())

    def test_source_digest_detects_changed_kernel(self):
        miner = self.root / "miner"
        miner.mkdir()
        (miner / "kernel.cl").write_bytes(b"official kernel")
        provenance = {"commit": "a" * 40, "files": {"kernel.cl": hashlib.sha256(b"official kernel").hexdigest()}}
        (miner / "UPSTREAM.json").write_text(json.dumps(provenance))
        self.assertEqual(bootstrap.verify_source(self.root), "a" * 40)
        (miner / "kernel.cl").write_bytes(b"changed kernel")
        with self.assertRaisesRegex(RuntimeError, "integrite"):
            bootstrap.verify_source(self.root)

    def test_old_glibc_fails_with_actionable_message(self):
        get_version = mock.Mock(return_value=b"2.26")
        libc = types.SimpleNamespace(gnu_get_libc_version=get_version)
        with mock.patch.object(bootstrap.platform, "system", return_value="Linux"), \
                mock.patch.object(bootstrap.platform, "machine", return_value="x86_64"), \
                mock.patch.object(bootstrap.ctypes, "CDLL", return_value=libc):
            with self.assertRaisesRegex(RuntimeError, "minimum 2.27"):
                bootstrap.check_host()

    def test_insufficient_disk_stops_before_downloading(self):
        manifest = {"schema": 1, "python": {"size": 100, "archive_root": "python", "executable": "bin/python3.11"},
                    "wheels": []}
        (self.root / "dependencies.json").write_text(json.dumps(manifest))
        with mock.patch.object(bootstrap, "check_host"), mock.patch.object(bootstrap, "verify_source"), \
                mock.patch.object(bootstrap.shutil, "disk_usage", return_value=types.SimpleNamespace(free=299)), \
                mock.patch.object(bootstrap, "download") as download:
            with self.assertRaisesRegex(RuntimeError, "espace disque"):
                bootstrap.ensure(self.root)
            download.assert_not_called()

    def test_runtime_environment_isolated_and_precise_math_forced(self):
        with mock.patch.dict(bootstrap.os.environ, {"PYTHONHOME": "/bad", "PYTHONPATH": "/bad",
                                                   "LD_PRELOAD": "/bad", "LD_LIBRARY_PATH": "/old",
                                                   "CUPY_TF32": "1", "NVIDIA_TF32_OVERRIDE": "1"}):
            env = bootstrap.runtime_env(pathlib.Path("/private/python/bin/python3.11"))
        for key in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD"):
            self.assertNotIn(key, env)
        self.assertTrue(env["LD_LIBRARY_PATH"].startswith("/private/python/lib/python3.11/site-packages/nvidia/cuda_runtime/lib:"))
        self.assertTrue(env["LD_LIBRARY_PATH"].endswith(":/old"))
        self.assertEqual(env["CUPY_TF32"], "0")
        self.assertEqual(env["NVIDIA_TF32_OVERRIDE"], "0")


if __name__ == "__main__":
    unittest.main()
