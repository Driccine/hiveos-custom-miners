"""Offline checks for payment configuration and HiveOS telemetry."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HIVEOS = Path(__file__).resolve().parents[1] / "hiveos"
sys.path.insert(0, str(HIVEOS))
import hive

# Synthetic receiving addresses, generated using pinned Bitcoin/Shbeeb reference
# test_framework.segwit_addr; they are test vectors, never real pool submissions.
ADDRESS = "shb1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysny8svlr"
WITNESS32 = "shb1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0sch70m0"
TAPROOT = "shb1pqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0sjq7xrn"
PUBKEY = "SMJ2EsMn4iEfrGr1c7hW9KnykTxwffDZkM"
SCRIPT = "sJFRHbqe5txzZ9VP88MGD6fkmjwRoEY8hK"


class ConfigurationTests(unittest.TestCase):
    def config(self, **overrides):
        values = dict(template=ADDRESS + ".RingGPU01", pool="", password="", extra="", rig="")
        values.update(overrides)
        return hive.configuration(**values)

    def test_reference_mainnet_addresses_and_checksum_corruption(self):
        for address in (ADDRESS, WITNESS32, TAPROOT, PUBKEY, SCRIPT, ADDRESS.upper()):
            self.assertTrue(hive.valid_address(address), address)
            corrupted = address[:-1] + ("x" if address[-1] != "x" else "z")
            self.assertFalse(hive.valid_address(corrupted), corrupted)
        self.assertFalse(hive.valid_address("Shb" + ADDRESS[3:]))
        self.assertFalse(hive.valid_address("tshb" + ADDRESS[3:]))
        self.assertFalse(hive.valid_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"))

    def test_public_https_and_conservative_batch_are_default(self):
        config = self.config()
        self.assertEqual(config["pool"], "https://shbeebpool.com/coin")
        self.assertEqual(config["mode"], "public")
        self.assertEqual(config["batch"], 4096)
        self.assertEqual(config["cpu_pause_ms"], 1)
        self.assertIsNone(config["gpus"])

    def test_cpu_pause_bounds_and_legacy_configuration(self):
        for value in (0, 1, 20):
            self.assertEqual(self.config(extra="--cpu-pause-ms " + str(value))["cpu_pause_ms"], value)
        for value in ("-1", "21", "1.5", "false"):
            with self.assertRaises(ValueError):
                self.config(extra="--cpu-pause-ms " + value)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            old_config = self.config()
            old_config.pop("cpu_pause_ms")
            hive.atomic_json(path, old_config)
            self.assertEqual(hive.load_config(path)["cpu_pause_ms"], 1)
            for value in (0, 20):
                hive.atomic_json(path, dict(old_config, cpu_pause_ms=value))
                self.assertEqual(hive.load_config(path)["cpu_pause_ms"], value)
            for invalid in (-1, 21, True, None, 1.5, "1"):
                hive.atomic_json(path, dict(old_config, cpu_pause_ms=invalid))
                with self.assertRaises(ValueError):
                    hive.load_config(path)

    def test_worker_resolution_and_uppercase_bech32(self):
        config = self.config(template=ADDRESS.upper() + ".%WORKER_NAME%", rig="RingGPU01")
        self.assertEqual(config["address"], ADDRESS)
        self.assertEqual(config["worker"], "RingGPU01")

    def test_bad_pool_and_address_cannot_be_substituted(self):
        for pool in ("stratum+tcp://pool.shbeebpool.com:3340", "http://shbeebpool.com/coin",
                     "https://login:password@shbeebpool.com/coin", "https://shbeebpool.com/coin?wallet=evil",
                     "https://shbeebpool.com/coin https://another.example/coin", "https://bad:port/coin"):
            with self.assertRaises(ValueError):
                self.config(pool=pool)
        with self.assertRaises(ValueError):
            self.config(extra="--address " + SCRIPT)
        with self.assertRaises(ValueError):
            self.config(template="%WAL%.RingGPU01")

    def test_gpu_selection_and_dangerous_extra_arguments(self):
        self.assertEqual(self.config(extra="--gpus 5,0 --batch 2048 --device cuda")["gpus"], [5, 0])
        for extra in ("--gpus 0,0", "--gpus -1", "--batch 0", "--batch 1025", "--device cpu",
                      "--pool https://another.example", "--batch 4096; touch /tmp/never",
                      "--gpus $(touch /tmp/never)", "--report-every 0", "--startup-timeout 5",
                      "--report-every 60 --stall-timeout 60"):
            with self.assertRaises(ValueError, msg=extra):
                self.config(extra=extra)

    def test_explicit_solo_and_common_hive_password(self):
        self.assertEqual(self.config(password="x")["mode"], "public")
        self.assertEqual(self.config(password="solo")["mode"], "solo")
        self.assertEqual(self.config(extra="--mode solo")["mode"], "solo")
        with self.assertRaises(ValueError):
            self.config(password="mistyped")

    def test_sourced_nonexported_hive_variables_survive(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "config.json"
            script = """
CUSTOM_TEMPLATE='%s.RingGPU01'
CUSTOM_URL='https://shbeebpool.com/coin'
CUSTOM_PASS=public
CUSTOM_USER_CONFIG='--gpus 0,5 --batch 2048 --cpu-pause-ms 7'
CUSTOM_CONFIG_FILENAME="$1"
WORKER_NAME=UnusedFallback
before="$PWD"
source "$2/h-config.sh" || exit
test "$PWD" = "$before"
""" % ADDRESS
            env = {key: value for key, value in os.environ.items() if not key.startswith("CUSTOM_")}
            result = subprocess.run(["bash", "-c", script, "test", str(output), str(HIVEOS)],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = json.loads(output.read_text())
            self.assertEqual(config["address"], ADDRESS)
            self.assertEqual(config["gpus"], [0, 5])
            self.assertEqual(config["batch"], 2048)
            self.assertEqual(config["cpu_pause_ms"], 7)
            self.assertEqual(hive.load_config(output), config)
            self.assertNotIn(ADDRESS, result.stdout)

    def test_invalid_flight_sheet_removes_old_payout_config(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "config.json"
            hive.atomic_json(output, self.config())
            env = dict(os.environ, CUSTOM_TEMPLATE="not-a-mainnet-address")
            result = subprocess.run([sys.executable, str(HIVEOS / "hive.py"), "config", str(output)],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.now = time.time()
        self.manifest = dict(started=self.now - 90, heartbeat=self.now, status="running", report_every=15,
                             telemetry_at=self.now, gpus=[
                                 dict(index=5, pci="00000000:07:00.0", temp=62, fan=80, power=190),
                                 dict(index=0, pci="00000000:01:00.0", temp=58, fan=75, power=150)])
        hive.atomic_json(self.root / "manifest.json", self.manifest)
        self.raw0 = dict(updated=int(self.now), hashrate=123456.0, shares=5, rejected=1, bus=1)
        self.raw5 = dict(updated=int(self.now), hashrate=200000.0, shares=8, rejected=0, bus=7)
        hive.atomic_json(self.root / "gpu0.json", self.raw0)
        hive.atomic_json(self.root / "gpu5.json", self.raw5)

    def tearDown(self):
        self.temporary.cleanup()

    def read(self):
        rate, payload = hive.stats(self.root, "test-version", now=self.now,
                                   gpu_stats_path=self.root / "hive-telemetry.json").split(" ", 1)
        return float(rate), json.loads(payload)

    def test_sorted_physical_devices_units_shares_and_bus_mapping(self):
        rate, value = self.read()
        self.assertEqual(rate, 323.456)
        self.assertEqual(value["hs"], [123456, 200000])
        self.assertEqual(value["hs_units"], "hs")
        self.assertEqual(value["bus_numbers"], [1, 7])
        self.assertEqual(value["ar"], [13, 1])
        self.assertEqual(value["temp"], [58, 62])

    def test_stale_worker_becomes_zero_without_losing_real_share_count(self):
        self.raw0["updated"] = self.now - 65
        hive.atomic_json(self.root / "gpu0.json", self.raw0)
        rate, value = self.read()
        self.assertEqual(rate, 200)
        self.assertEqual(value["hs"], [0, 200000])
        self.assertEqual(value["ar"], [13, 1])

    def test_previous_session_and_future_records_are_ignored(self):
        self.raw0["updated"] = self.now - 3600
        self.raw5["updated"] = self.now + 3600
        hive.atomic_json(self.root / "gpu0.json", self.raw0)
        hive.atomic_json(self.root / "gpu5.json", self.raw5)
        rate, value = self.read()
        self.assertEqual(rate, 0)
        self.assertEqual(value["ar"], [0, 0])

    def test_dead_supervisor_and_stopped_state_zero_rates(self):
        for status, heartbeat in (("failed", self.now), ("running", self.now - 60)):
            self.manifest.update(status=status, heartbeat=heartbeat)
            hive.atomic_json(self.root / "manifest.json", self.manifest)
            self.assertEqual(self.read()[0], 0)

    def test_missing_and_malformed_worker_files_keep_physical_slots(self):
        (self.root / "gpu0.json").write_text('{"hashrate":NaN,"updated":' + str(self.now) + '}')
        (self.root / "gpu5.json").unlink()
        rate, value = self.read()
        self.assertEqual(rate, 0)
        self.assertEqual(value["hs"], [0, 0])
        self.assertEqual(value["bus_numbers"], [1, 7])

    def test_hive_telemetry_order_is_mapped_by_complete_pci(self):
        hive.atomic_json(self.root / "hive-telemetry.json", dict(
            busids=["07:00.0", "01:00.0"], temp=[70, 50], fan=[95, 55], power=[201, 140]))
        value = self.read()[1]
        self.assertEqual(value["temp"], [50, 70])
        self.assertEqual(value["fan"], [55, 95])

    def test_unavailable_telemetry_is_omitted_and_bad_bus_rejected(self):
        self.manifest["telemetry_at"] = self.now - 90
        hive.atomic_json(self.root / "manifest.json", self.manifest)
        self.raw0["bus"] = 7
        hive.atomic_json(self.root / "gpu0.json", self.raw0)
        rate, value = self.read()
        self.assertNotIn("temp", value)
        self.assertNotIn("fan", value)
        self.assertNotIn("power", value)
        self.assertEqual(value["hs"], [0, 200000])

    def test_missing_manifest_is_explicit_null(self):
        (self.root / "manifest.json").unlink()
        self.assertEqual(self.read(), (0, None))


if __name__ == "__main__":
    unittest.main()
