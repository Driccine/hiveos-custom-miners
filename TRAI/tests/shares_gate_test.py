import unittest

from shares_gate import evaluate


def snapshot(elapsed=100, accepted=5):
    cards = [
        {"index": i, "name": "sample GPU", "kind": "gpu", "pci_bus": i + 1,
         "backend": "CUDA", "state": "mining", "hashrate_1m": 10_000_000,
         "accepted": accepted, "rejected": 0, "stale": 0, "hardware_errors": 0}
        for i in range(2)
    ]
    return {"version": "fixture-only", "algorithm": "tenq", "tenq_mode": "full",
            "uptime_seconds": elapsed, "accepted": accepted * 2,
            "rejected": 0, "stale": 0, "hardware_errors": 0, "devices": cards,
            "connection": {"connected": True, "network": "mainnet",
                           "mode": "stratum", "protocol": "v1",
                           "url": "stratum+tls://fixture.invalid:1", "worker": "rig",
                           "address": "fixture-only", "connected_seconds": elapsed - 10}}


class GateTest(unittest.TestCase):
    def setUp(self):
        self.b = snapshot()
        self.a = snapshot(1900, 110)
        self.log = ("stratum+tls://fixture.invalid:1 is a pool: blocks pay fixture-pool, shares count for fixture-only\n"
                    "DEBUG share answered: Accepted\n")
        self.reviewed = True

    def verify(self, expected):
        self.assertEqual(evaluate(self.b, self.a, expected_gpus=2, debug_log=self.log, log_reviewed=self.reviewed)["pass"], expected)

    def test_synthetic_good(self):
        self.verify(True)

    def test_not_stratum(self):
        self.a["connection"]["mode"] = "benchmark"
        self.verify(False)

    def test_insecure_protocol(self):
        for endpoint in (self.b, self.a):
            endpoint["connection"]["url"] = "stratum+tcp://fixture.invalid:1"
        self.verify(False)

    def test_invalid_protocol(self):
        self.a["connection"]["protocol"] = "v2"
        self.verify(False)

    def test_missing_log(self):
        self.log = None
        self.verify(False)

    def test_unreviewed_log(self):
        self.reviewed = False
        self.verify(False)

    def test_no_pool_confirmation(self):
        self.log = "DEBUG share answered: Accepted"
        self.verify(False)

    def test_local_dropped_share(self):
        self.log += "DEBUG 1 shares skipped by local processing or submission limits"
        self.verify(False)

    def test_local_dropped_block(self):
        self.log += "WARN 1 block candidates skipped by local processing or submission limits"
        self.verify(False)

    def test_bad_hardware(self):
        self.a["hardware_errors"] = 1
        self.a["devices"][1]["hardware_errors"] = 1
        self.verify(False)

    def test_rejects(self):
        self.a["rejected"] = 10
        self.a["devices"][0]["rejected"] = 10
        self.verify(False)

    def test_stale(self):
        self.a["stale"] = 10
        self.a["devices"][0]["stale"] = 10
        self.verify(False)

    def test_restart(self):
        self.a["uptime_seconds"] = 10
        self.verify(False)

    def test_reconnect(self):
        self.a["connection"]["connected_seconds"] = 10
        self.verify(False)

    def test_cpu_fallback(self):
        self.a["devices"][0]["kind"] = "cpu"
        self.verify(False)

    def test_opencl_fallback(self):
        self.a["devices"][0]["backend"] = "OpenCL"
        self.verify(False)

    def test_insufficient_share_count_per_card(self):
        self.a["devices"][0]["accepted"] = 5
        self.a["devices"][1]["accepted"] = 215
        self.verify(False)

    def test_aggregate_mismatch(self):
        self.a["accepted"] += 1
        self.verify(False)

    def test_missing_counter(self):
        del self.a["hardware_errors"]
        self.verify(False)

    def test_changed_wallet(self):
        self.a["connection"]["address"] = "different"
        self.verify(False)


if __name__ == "__main__":
    unittest.main()
