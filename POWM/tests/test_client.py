"""Client v1.0.0 réel, Stratum local et cartes fictives. Aucun job ni calcul."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest


HERE = Path(__file__).resolve().parent
MINER = HERE.parent / "build" / "powmachina-miner"
SHA256 = "7071d3aa4c3d18f10ce616110ba7b7e51811c5fb7e1c315db1e62e24a1dddcc2"
ADDRESSES = {"testnet": "tpowm1" + "q" * 53 + "ecs50s",
             "mainnet": "powm1" + "q" * 53 + "xeyhgm"}


class ClientIntegration(unittest.TestCase):
    def test_gpu_login(self):
        self.assertEqual(hashlib.sha256(MINER.read_bytes()).hexdigest(), SHA256)
        with tempfile.TemporaryDirectory(prefix="powm-client-") as tmp:
            plugin = str(Path(tmp) / "stub.so")
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", str(HERE / "stub.c"),
                            "-o", plugin], check=True, timeout=15)
            for network, address in ADDRESSES.items():
                with self.subTest(network=network), socket.socket() as server:
                    server.bind(("127.0.0.1", 0))
                    server.listen(1)
                    server.settimeout(5)
                    self.check_login(tmp, plugin, server, network, address)

    def check_login(self, tmp, plugin, server, network, address):
        url = "stratum+tcp://%s:%d" % server.getsockname()
        args = [str(MINER), "--cuda-lib", plugin, "--gpu=on", "--gpu-devices", "0,2",
                "--cpu=false", "--finality-key=none", "--address", address,
                "--pool", url, "--worker", "rig_test"]
        if network == "testnet":
            args.append("--testnet")
        log = Path(tmp) / "miner.log"
        with log.open("wb") as out:
            proc = subprocess.Popen(args, cwd=tmp, env={"HOME": tmp, "GOMAXPROCS": "2"},
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        try:
            conn, _ = server.accept()
            with conn, conn.makefile("rb") as reader:
                conn.settimeout(5)
                login = json.loads(reader.readline(16384))
                self.assertEqual(login["method"], "login")
                self.assertEqual(login["params"]["lanes"], ["G"])
                self.assertEqual(login["params"]["login"], address + ".rig_test")
                self.assertEqual(login["params"]["pass"], "x")
                reply = {"id": login["id"], "result": {"id": "0123456789abcdef", "network": network}}
                conn.sendall(json.dumps(reply).encode() + b"\n")
                deadline = time.monotonic() + 5
                connected = "stratum: connected to %s (%s)" % (url, network)
                while connected not in log.read_text(encoding="utf-8"):
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        self.fail(log.read_text(encoding="utf-8"))
                    time.sleep(0.01)
                proc.terminate()
                proc.wait(timeout=5)
                self.assertEqual(reader.read(), b"")  # Aucun envoi après le login.
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        output = log.read_text(encoding="utf-8")
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("GPU 0: TEST-0", output)
        self.assertIn("GPU 2: TEST-2", output)
        self.assertIn("2 GPU (lane G), " + network + ", stratum " + url, output)
        self.assertIn("stopped — accepted 0, rejected 0, blocks 0", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
