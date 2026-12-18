#!/usr/bin/env python3
"""Offline checks for benchmark API parsing, PCI mapping, deltas and comparison."""
import importlib.util
import pathlib
import unittest

PATH = pathlib.Path(__file__).resolve().parents[1] / "bench" / "benchmark.py"
SPEC = importlib.util.spec_from_file_location("benchmark", PATH)
b = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(b)

NVIDIA_FIXTURE = (
    "0, NVIDIA GeForce RTX 2080 Ti, 00000000:0A:00.0, GPU-A, 180.5, 65, 98, 1500, 6800, 550.142\n"
    "1, NVIDIA GeForce RTX 3060, 00000000:0B:00.0, GPU-B, [N/A], 61, 93, 1500, 6800, 550.142\n"
)

def dev(bus=10, index=0, rate=1_000_000, accepts=1, name="NVIDIA GeForce RTX 2080 Ti"):
    return {"pci_bus": bus, "index": index, "kind": "gpu", "name": name,
            "backend": "cuda", "state": "mining", "hashrate": rate, "hashrate_1m": rate,
            "power": 172, "intensity": 1024, "accepted": accepts, "rejected": 0,
            "stale": 0, "hardware_errors": 0, "blocks": 0}

def stats(devices=None, rate=1_000_000, accepts=1, uptime=200, mode="benchmark"):
    return {"algorithm": "tenq", "version": "0.1.0", "tenq_mode": "full",
            "uptime_seconds": uptime, "hashrate_1m": rate, "hashrate": rate,
            "accepted": accepts, "rejected": 0, "stale": 0, "hardware_errors": 0,
            "blocks": 0, "connection": {"mode": mode, "password": "do-not-export"},
            "devices": devices or [dev(rate=rate, accepts=accepts)]}

def run_summary(rate=1_000_000, mode="synthetic", reset=False, hardware=None):
    if hardware is None:
        hardware = b.nvidia_rows(NVIDIA_FIXTURE)
    rows = []
    for i, t in enumerate([0, 900]):
        rows.append({"elapsed_s": t, "loadavg": [2., 2.5, 3.2],
                     "system_cpu_pct": 35, "miner_cpu_pct_one_core": 10,
                     "stats": b.normalize(stats(rate=rate, accepts=i,
                                                uptime=100+i if not reset else 100-i,
                                                mode="benchmark" if mode == "synthetic" else "stratum"), hardware)})
    return {"schema": 1, "label": "fixture", "mode": mode, "parameters": {},
            "summary": b.describe(rows, mode, [])}

class BenchmarkTests(unittest.TestCase):
    def test_reads_pci_with_hex_bus_and_unavailable_power(self):
        rows = b.nvidia_rows(NVIDIA_FIXTURE)
        self.assertEqual(rows[0]["bus"], 10)
        self.assertEqual(rows[0]["power.draw"], 180.5)
        self.assertIsNone(rows[1]["power.draw"])

    def test_preserves_api_hs_not_mh(self):
        data = b.normalize(stats(), b.nvidia_rows(NVIDIA_FIXTURE))
        self.assertEqual(data["hashrate_1m_hs"], 1_000_000)
        self.assertEqual(data["devices"][0]["pci_id"], "00000000:0A:00.0")
        self.assertNotIn("do-not-export", str(data))

    def test_ambiguity_not_guessed(self):
        hw = b.nvidia_rows(NVIDIA_FIXTURE)
        hw.append(dict(hw[0], **{"pci.bus_id": "00000001:0A:00.0", "uuid": "GPU-C"}))
        self.assertIsNone(b.normalize(stats(), hw)["devices"][0]["uuid"])
        self.assertFalse(b.gps_valid({"unresolved:10:0": {}}))

    def test_duplicate_mapping_not_guessed(self):
        same_bus = [dev(), dev(index=1)]
        rows = b.normalize(stats(devices=same_bus), b.nvidia_rows(NVIDIA_FIXTURE))["devices"]
        self.assertTrue(all(d["pci_id"] is None for d in rows))

    def test_delta_and_restart(self):
        self.assertEqual(b.counter_delta([{"accepted": 3}, {"accepted": 6}], "accepted"), 3)
        self.assertIsNone(b.counter_delta([{"accepted": 6}, {"accepted": 1}], "accepted"))
        self.assertIsNone(run_summary(reset=True)["summary"]["shares"]["accepted"])
        self.assertEqual(run_summary()["summary"]["shares"]["accepted"], 1)

    def test_cpu_percent(self):
        self.assertEqual(b.cpu_util([100, 50], [200, 125]), 25)
        self.assertIsNone(b.cpu_util([100, 50], [90, 60]))
        self.assertEqual(b.process_util([200, 1000], [300, 1000], 1, 100), 100)
        self.assertIsNone(b.process_util([200, 1000], [300, 1001], 1, 100))

    def test_compare_good_and_gpu_missing(self):
        a, c = run_summary(), run_summary(rate=1_100_000)
        result = b.compare_data(a,c)
        self.assertTrue(result["comparable_without_detected_mismatch"])
        self.assertAlmostEqual(result["rig_hashrate_change_pct"], 10)
        self.assertAlmostEqual(result["gpu"]["00000000:0A:00.0"]["efficiency_change_pct"], 10)
        self.assertTrue(result["la1_median_target_le_3_candidate"])
        self.assertFalse(b.compare_data(a, run_summary(hardware=[]))["comparable_without_detected_mismatch"])

    def test_compare_pool_and_synthetic_not_comparable(self):
        self.assertFalse(b.compare_data(run_summary(), run_summary(mode="pool"))["comparable_without_detected_mismatch"])

    def test_invalid_number_null(self):
        for v in ("NaN", "[N/A]", -1, "inf", None, True):
            self.assertIsNone(b.number(v))

if __name__ == "__main__":
    unittest.main()
