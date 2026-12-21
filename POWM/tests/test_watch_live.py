#!/usr/bin/env python3
"""Vrai nœud local v1.0.2 en regtest, une connexion Stratum sans soumission."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from test_node import LOCAL, NODE, NODE_SHA256, REGTEST, receive


class WatchIntegration(unittest.TestCase):
    def test_watch_regtest(self):
        self.assertEqual(hashlib.sha256(NODE.read_bytes()).hexdigest(), NODE_SHA256)
        path = Path(__file__).resolve().parents[1] / "tools" / "powm-watch.py"
        spec = importlib.util.spec_from_file_location("watch_live", path)
        watch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(watch)

        with socket.socket() as a, socket.socket() as b:
            a.bind((LOCAL, 0))
            b.bind((LOCAL, 0))
            rpc, endpoint = a.getsockname(), b.getsockname()
        rpc_bind, stratum_bind = "%s:%d" % rpc, "%s:%d" % endpoint
        with tempfile.TemporaryDirectory(prefix="powm-watch-regtest-") as tmp:
            log = Path(tmp) / "node.log"
            with log.open("wb") as out:
                node = subprocess.Popen(
                    [str(NODE), "-regtest", "-datadir", str(Path(tmp) / "chain"),
                     "-rpc", rpc_bind, "-stratum", stratum_bind],
                    cwd=tmp, env={"HOME": tmp, "TMPDIR": tmp, "GOMAXPROCS": "2"},
                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                )
            try:
                end = time.monotonic() + 20
                while node.poll() is None and time.monotonic() < end:
                    lines = log.read_text(encoding="utf-8")
                    if ("stratum listening on " + stratum_bind + "," in lines
                            and "RPC listening on " + rpc_bind in lines):
                        self.assertIn("network regtest, genesis ", lines)
                        break
                    time.sleep(0.05)
                else:
                    self.fail("Échec du démarrage\n" + log.read_text(encoding="utf-8"))

                # Seul le port change. Les requêtes HTTP et les réponses sont réelles.
                http = watch.http.client.HTTPConnection

                def local(host, port, timeout):
                    self.assertEqual((host, port), (LOCAL, 7697))
                    return http(*rpc, timeout=timeout)

                with socket.create_connection(endpoint, timeout=5) as conn, conn.makefile("rb") as reader:
                    login = dict(login=REGTEST + ".rig_test", lanes=["G"], agent="powm-watch/1", **{"pass": "x"})
                    conn.sendall(json.dumps(dict(id=1, method="login", params=login)).encode() + b"\n")
                    self.assertEqual(receive(reader)["result"]["network"], "regtest")
                    self.assertEqual(receive(reader)["method"], "job")
                    output = io.StringIO()
                    with patch.object(watch.http.client, "HTTPConnection", local), redirect_stdout(output):
                        self.assertEqual(watch.credits(REGTEST)["pending_cogs"], 0)
                        result = watch.main(["--interval", "1", "--duration", "1", "--jsonl",
                                             "--rig", "rig_test", "--log", str(log)])
                    self.assertEqual(result, 0, output.getvalue())
                    first, second, final = map(json.loads, output.getvalue().splitlines())
                    self.assertEqual(first["network"], "regtest")
                    self.assertEqual(first["lag"], 0)
                    self.assertEqual(first["gpu_mhs"], 0)
                    self.assertEqual([w["rig"] for w in first["workers"]], ["rig_test"])
                    self.assertIsNone(first["workers"][0]["delta"])
                    self.assertEqual(second["workers"][0]["delta"], dict(accepted=0, rejected=0, blocks=0))
                    self.assertEqual(final["summary"]["rpc_errors"], 0)
                    self.assertEqual(final["summary"]["samples"], 2)
                    self.assertNotIn(REGTEST, output.getvalue())
            finally:
                if node.poll() is None:
                    node.terminate()
                try:
                    node.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    node.kill()
                    node.wait()
                    self.fail("Le nœud ne répond pas à SIGTERM")
            self.assertEqual(node.returncode, 0, log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
