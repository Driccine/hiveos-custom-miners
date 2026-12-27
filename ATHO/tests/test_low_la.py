"""Offline checks for adaptive OpenCL event handling and rate publication."""
import importlib.util
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class LowLA(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "C++17 compiler required")
    def test_driver_wait(self):
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work)/"wait"
            sp.run(["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-I", ROOT, ROOT/"tests"/"wait_test.cpp", "-o", exe], check=True, timeout=30)
            sp.run([exe, "5000", "50"], check=True, timeout=10)
        self.assertIn("session.hive_wait.finish(", (ROOT/"low-la.patch").read_text())

    def test_publishes_changes_and_expires_even_without_fresh_output(self):
        spec = importlib.util.spec_from_file_location('r', ROOT/'hiveos'/'runtime.py')
        r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(r)
        worker = SimpleNamespace(index=0, pci="0000:01:00.0", hs=12, ts=1)
        with patch.object(r, 'update_rate') as save, patch.object(r.time, 'time', return_value=2) as now:
            prev = r.publish_rates([worker])
            self.assertEqual(save.call_count, 2)
            prev = r.publish_rates([worker], prev)
            self.assertEqual(save.call_count, 2)
            worker.ts = 2
            prev = r.publish_rates([worker], prev)
            self.assertEqual(save.call_count, 4)
            now.return_value = 28
            prev = r.publish_rates([worker], prev)
            save.assert_called_with('0')
            self.assertEqual(prev[0]['hs'], 0)
            self.assertEqual(save.call_count, 6)
