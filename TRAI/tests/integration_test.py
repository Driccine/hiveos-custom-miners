#!/usr/bin/env python3
"""Offline integration tests; no wallet, GPU, actual miner binary or pool needed."""
import json
import os
import pathlib
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "hiveos"
WALLET = "trai1qqqqqqqqqqqqqq"  # intentionally fake/checksum-invalid


class Integration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.stage = self.root / "tenrai-miner-opt"
        shutil.copytree(SOURCE, self.stage)
        self.env = os.environ.copy()
        for key in ("TRAI_CONFIG_FILENAME", "TRAI_API_PORT", "TRAI_LOG_FILE", "TOKIO_WORKER_THREADS"):
            self.env.pop(key, None)
        self.env.update(CUSTOM_TEMPLATE=WALLET + ".RIG_01", WORKER_NAME="fallback",
                        CUSTOM_URL="stratum+tls://pool.example:40019 stratum2+tls://fallback.example:1234",
                        CUSTOM_PASS="d=9", CUSTOM_USER_CONFIG="--pool -i 1000,2000 --temp-limit 80 --gpu-duty-cycle=90 -g 0,1")
        self.config = self.stage / "config.json"

    def tearDown(self):
        self.temp.cleanup()

    def call(self, script, **kwargs):
        return subprocess.run(["bash", str(self.stage / script)], env=self.env,
                              capture_output=True, text=True, **kwargs)

    def test_config_valid_and_atomic(self):
        self.assertEqual(self.call("h-config.sh").returncode, 0)
        config = json.loads(self.config.read_text())
        self.assertEqual(config["mining-address"], WALLET)
        self.assertEqual(config["worker"], "RIG_01")
        self.assertEqual(config["password"], "d=9")
        self.assertTrue(config["pool"])
        self.assertEqual(config["intensity"], [1000, 2000])
        self.assertEqual(config["devices"], [0, 1])
        self.assertEqual(config["gpu-duty-cycle"], 90)
        self.assertEqual(len(config["stratum"]), 2)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        before = self.config.read_bytes()
        for extra in ("--cpu-only", "--mining-address fake", "--config malicious",
                      "--backend opencl-1.2", "--api-bind 0.0.0.0:1234",
                      "--intensity 0", "--gpu-duty-cycle 101", "--temp-limit",
                      "--benchmark mainnet", "--no-api", "--threads all"):
            self.env["CUSTOM_USER_CONFIG"] = extra
            self.assertNotEqual(self.call("h-config.sh").returncode, 0, extra)
            self.assertEqual(self.config.read_bytes(), before)

    def test_config_sourced_with_unexported_hive_variables(self):
        # Remove exports from the subshell, then source h-config.
        clean_env = self.env.copy()
        for key in ("CUSTOM_TEMPLATE", "CUSTOM_URL", "CUSTOM_PASS", "CUSTOM_USER_CONFIG", "WORKER_NAME"):
            clean_env.pop(key, None)
        script = """
CUSTOM_TEMPLATE="$1"; CUSTOM_URL="$2"; CUSTOM_PASS='secret'
WORKER_NAME='RIG'; CUSTOM_USER_CONFIG='--no-autotune'
source "$3"
"""
        result = subprocess.run(["bash", "-c", script, "--", WALLET,
                                 "stratum+tls://pool.example:40019", str(self.stage/"h-config.sh")],
                                env=clean_env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.config.read_text())
        self.assertEqual(config["worker"], "RIG")
        self.assertEqual(config["password"], "secret")
        self.assertTrue(config["no-autotune"])

    def test_invalid_wallet_or_endpoint(self):
        self.env["CUSTOM_TEMPLATE"] = "wrongaddress"
        self.assertNotEqual(self.call("h-config.sh").returncode, 0)
        self.assertFalse(self.config.exists())
        self.env["CUSTOM_TEMPLATE"] = WALLET
        for url in ("", "stratum+tcp://remote.example:80", "stratum+tls://user:pass@pool.example:40019",
                    "stratum+tls://pool.example:65536"):
            self.env["CUSTOM_URL"] = url
            self.assertNotEqual(self.call("h-config.sh").returncode, 0, url)

    def test_run_uses_gpu_only_and_forwards_stop(self):
        self.assertEqual(self.call("h-config.sh").returncode, 0)
        mock = self.stage / "tenrai-miner"
        marker = self.root / "launch.json"
        mock.write_text("""#!/usr/bin/env python3
import json, os, sys, signal, time
def stop(sig, frame): sys.exit(42)
signal.signal(signal.SIGTERM, stop)
with open(os.environ['TRAI_TEST_MARKER'], 'w') as f:
    json.dump({'argv': sys.argv[1:], 'workers': os.environ['TOKIO_WORKER_THREADS']}, f)
while True: time.sleep(.05)
""")
        mock.chmod(0o755)
        self.env["TRAI_TEST_MARKER"] = str(marker)
        self.env["TRAI_API_PORT"] = "29991"
        self.env["TOKIO_WORKER_THREADS"] = "3"
        process = subprocess.Popen(["bash", str(self.stage/"h-run.sh")], env=self.env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if marker.exists() and marker.stat().st_size:
                    break
                time.sleep(.02)
            actual = json.loads(marker.read_text())
            self.assertIn("--gpu-only", actual["argv"])
            self.assertIn("--no-fallback", actual["argv"])
            self.assertIn("cuda", actual["argv"])
            self.assertIn("127.0.0.1:29991", actual["argv"])
            self.assertEqual(actual["workers"], "3")
            process.terminate()
            self.assertEqual(process.wait(timeout=3), 42)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stderr.close()

    def test_stats_units_and_missing_data(self):
        mock_bin = self.root / "mock-bin"
        mock_bin.mkdir()
        mock = mock_bin / "curl"
        mock.write_text('#!/bin/bash\nif [[ "${TRAI_MOCK_FAIL:-}" = 1 ]]; then exit 7; fi\nprintf "%s" "$TRAI_MOCK_STATS"\n')
        mock.chmod(0o755)
        self.env["PATH"] = str(mock_bin) + ":" + self.env["PATH"]
        sample = {"algorithm": "tenq", "version": "0.1.0", "uptime_seconds": 200,
                  "accepted": 12, "rejected": 1, "stale": 2, "hardware_errors": 0,
                  "devices": [
                      {"kind": "gpu", "name": "RTX 2080 Ti", "backend": "cuda", "pci_bus": 3,
                       "hashrate_1m": 130000, "temperature": 51, "fan": None, "power": 90,
                       "accepted": 5, "rejected": 1, "stale": 2, "hardware_errors": 0},
                      {"kind": "gpu", "name": "RTX 3060", "backend": "cuda", "pci_bus": 19,
                       "hashrate_1m": 170000, "temperature": None, "fan": 35, "power": None,
                       "accepted": 7, "rejected": 0, "stale": 0, "hardware_errors": 0}
                  ]}
        self.env["TRAI_MOCK_STATS"] = json.dumps(sample)
        result = self.call("h-stats.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["khs"], 300)
        stats = data["stats"]
        self.assertEqual(stats["hs"], [130000, 170000])
        self.assertEqual(stats["hs_units"], "hs")
        self.assertEqual(stats["bus_numbers"], [3, 19])
        self.assertEqual(stats["ar"], [12, 1, 0, "0;0"])
        self.assertEqual(stats["temp"], [51, None])
        self.assertEqual(stats["fan"], [None, 35])
        self.assertEqual(stats["power"], [90, None])
        self.assertEqual(stats["stale"], 2)
        self.assertEqual(stats["ver"], "0.1.0_hive.1")
        # Sourcing emits no text and makes the stats variables available.
        source = subprocess.run(["bash", "-c", 'source "$1"; printf "%s\\n%s" "$khs" "$stats"',
                                 "--", str(self.stage/"h-stats.sh")], env=self.env,
                                capture_output=True, text=True)
        self.assertEqual(source.stdout.splitlines()[0], "300")
        self.assertEqual(json.loads(source.stdout.splitlines()[1]), stats)
        self.env["TRAI_MOCK_STATS"] = "{}"
        self.assertEqual(json.loads(self.call("h-stats.sh").stdout), {"khs": 0, "stats": None})
        self.env["TRAI_MOCK_STATS"] = "invalid json"
        self.assertEqual(json.loads(self.call("h-stats.sh").stdout), {"khs": 0, "stats": None})
        self.env["TRAI_MOCK_FAIL"] = "1"
        self.assertEqual(json.loads(self.call("h-stats.sh").stdout), {"khs": 0, "stats": None})


if __name__ == "__main__":
    unittest.main(verbosity=2)
