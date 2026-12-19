"""Tests hors réseau du chargeur privé pour les anciennes images HiveOS."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hiveos"))
import runtime


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cache = self.home / ".cache/powmachina-hiveos"
        for mock in (patch.dict(os.environ, HOME=tmp.name),
                     patch("os.confstr", return_value="glibc 2.27"),
                     patch("urllib.request.urlopen")):
            mock.start()
            self.addCleanup(mock.stop)

    def test_native_no_network_or_disk(self):
        for version in ("glibc 2.34", "glibc 2.35", "glibc 2.41"):
            with patch("os.confstr", return_value=version):
                self.assertEqual(runtime.prefix(), [])
        runtime.urllib.request.urlopen.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_old_glibc_fallback_on_network_failure(self):
        request = runtime.urllib.request.urlopen
        request.side_effect = [OSError("indisponible"), io.BytesIO(b"ok")]
        data = runtime._download("file.deb", 2, hashlib.sha256(b"ok").hexdigest(), "test-id")
        self.assertEqual(data, b"ok")
        self.assertEqual(request.call_args_list[1][0][0], "https://snapshot.debian.org/file/test-id")

    def test_bad_digest_before_extraction(self):
        runtime.urllib.request.urlopen.side_effect = lambda *a, **k: io.BytesIO(b"xx")
        wrong = ("bad.deb", 2, "0" * 64, "test-id")
        with patch.object(runtime, "_PACKAGES", (wrong,)), patch("shutil.which", return_value="dpkg-deb"), \
                patch("subprocess.run") as extract, self.assertRaisesRegex(RuntimeError, "SHA-256"):
            runtime.prefix()
        extract.assert_not_called()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_private_cache_and_tamper(self):
        def fake_extract(command, **kwargs):
            self.assertEqual(command[:2], ["dpkg-deb", "-x"])
            root = Path(command[3])
            libs = root / "lib/x86_64-linux-gnu"
            std = root / "usr/lib/x86_64-linux-gnu"
            libs.mkdir(parents=True)
            std.mkdir(parents=True)
            (libs / runtime._LD).write_bytes(b"x")
            (libs / runtime._LD).chmod(0o700)
            (std / "libstdc++.so.6").write_bytes(b"x")

        payload = hashlib.sha256(b"x").digest()
        digest = hashlib.sha256(os.fsencode(runtime._LD) + b"\0" + payload +
                                b"libstdc++.so.6\0" + payload).hexdigest()
        with patch.object(runtime, "_LIBS_HASH", digest), \
                patch.object(runtime, "_PACKAGES", runtime._PACKAGES[:1]), \
                patch.object(runtime, "_download", return_value=b"data") as download, \
                patch("shutil.which", return_value="dpkg-deb"), \
                patch("subprocess.run", side_effect=fake_extract):
            loader, option, path = runtime.prefix()
            self.assertEqual(option, "--library-path")
            self.assertTrue(Path(path).is_absolute())
            self.assertEqual(Path(loader), Path(path) / runtime._LD)
            self.assertEqual(Path(path).parent, self.cache)
            self.assertEqual(self.cache.stat().st_mode & 0o777, 0o700)
            with patch("os.confstr", return_value="glibc 2.31"):
                self.assertEqual(runtime.prefix(), [loader, option, path])
            download.assert_called_once()
            (Path(path) / "libstdc++.so.6").write_bytes(b"corrompu")
            with self.assertRaisesRegex(RuntimeError, "invalide"):
                runtime.prefix()

    def test_no_dpkg(self):
        with patch("shutil.which", return_value=None), self.assertRaisesRegex(RuntimeError, "dpkg-deb"):
            runtime.prefix()
        runtime.urllib.request.urlopen.assert_not_called()

    def test_insecure_cache_rejected(self):
        self.cache.mkdir(parents=True)
        self.cache.chmod(0o777)
        with self.assertRaisesRegex(RuntimeError, "0700"):
            runtime.prefix()
        runtime.urllib.request.urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
