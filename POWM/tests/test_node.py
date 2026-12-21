#!/usr/bin/env python3
"""Test du vrai Stratum de powmachinad v1.0.2, sans wallet, GPU ni soumission."""

import hashlib
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest


NODE = Path(__file__).resolve().parents[1] / "build" / "powmachinad"
NODE_SHA256 = "d1ce6dc86e612b41d6b408a92190d405e3a7d4c9feb9ae80acb910bc8cfa00ee"
LOCAL = "127.0.0.1"

# Bech32m, version 0, programme fictif de 32 octets nuls. Aucune clé.
REGTEST = "rpowm1" + "q" * 53 + "c59xln"
TESTNET = "tpowm1" + "q" * 53 + "ecs50s"
MAINNET = "powm1" + "q" * 53 + "xeyhgm"


def receive(reader):
    line = reader.readline(16385)
    if not line.endswith(b"\n") or len(line) > 16384:
        raise AssertionError("Trame Stratum absente, tronquée ou trop longue")
    return json.loads(line)


class NodeIntegration(unittest.TestCase):
    def check_login(self, endpoint, address, lane="G", expected_error=None):
        request = {
            "id": 1,
            "method": "login",
            "params": {
                "login": address + ".rig_test",
                "pass": "x",
                "agent": "powm-regtest/1",
                "lanes": [lane],
            },
        }
        with socket.create_connection(endpoint, timeout=5) as conn, conn.makefile("rb") as reader:
            conn.sendall(json.dumps(request).encode("ascii") + b"\n")
            reply = receive(reader)
            self.assertEqual(reply["id"], 1)
            if expected_error is not None:
                self.assertEqual(reply["error"]["code"], expected_error, reply)
                self.assertNotIn("result", reply)
                return

            self.assertNotIn("error", reply)
            self.assertEqual(reply["result"]["network"], "regtest")
            self.assertRegex(reply["result"]["id"], r"^[0-9a-f]{16}$")
            message = receive(reader)
            self.assertEqual(message["method"], "job", message)
            job = message["params"]
            self.assertEqual((job["lane"], job["height"], job["epoch"]), ("G", 1, 0))
            self.assertTrue(job["job_id"])
            self.assertRegex(job["header"], r"^[0-9a-f]{160}$")
            self.assertRegex(job["target"], r"^[0-9a-f]{64}$")
            self.assertGreater(int(job["target"], 16), 0)

    def test_stratum_regtest(self):
        self.assertEqual(hashlib.sha256(NODE.read_bytes()).hexdigest(), NODE_SHA256)
        with tempfile.TemporaryDirectory(prefix="powm-regtest-") as tmp:
            # La v1.0.2 affiche le port demandé même si on passe :0.
            with socket.socket() as sock:
                sock.bind((LOCAL, 0))
                endpoint = sock.getsockname()
            bind = "%s:%d" % endpoint
            log = Path(tmp) / "node.log"
            # Aucun pair initial en regtest. P2P entrant, RPC et minage désactivés.
            with log.open("wb") as out:
                node = subprocess.Popen(
                    [str(NODE), "-regtest", "-datadir", str(Path(tmp) / "chain"),
                     "-stratum", bind],
                    cwd=tmp, env={"HOME": tmp, "TMPDIR": tmp, "GOMAXPROCS": "2"},
                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                )
            try:
                end = time.monotonic() + 20
                while node.poll() is None and time.monotonic() < end:
                    lines = log.read_text(encoding="utf-8")
                    if "stratum listening on " + bind + "," in lines:
                        self.assertIn("network regtest, genesis ", lines)
                        break
                    time.sleep(0.05)
                else:
                    self.fail("Échec du démarrage\n" + log.read_text(encoding="utf-8"))

                self.check_login(endpoint, REGTEST)
                for bad in (REGTEST[:-1] + "q", TESTNET, MAINNET):
                    with self.subTest(address=bad):
                        self.check_login(endpoint, bad, expected_error=27)
                self.check_login(endpoint, REGTEST, lane="X", expected_error=25)
            finally:
                if node.poll() is None:
                    node.terminate()
                try:
                    node.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    node.kill()
                    node.wait()
                    self.fail("Le nœud ne répond pas à SIGTERM")
            lines = log.read_text(encoding="utf-8")
            self.assertEqual(node.returncode, 0, lines)
            self.assertIn("shutting down", lines)


if __name__ == "__main__":
    unittest.main(verbosity=2)
