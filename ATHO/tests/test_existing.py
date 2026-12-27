"""Existing-node launcher exercised with a loopback-only fake mainnet RPC."""
import json
import os
from pathlib import Path
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hiveos"))
import bridge

WALLET = "A"+"2"*52
COOKIE = "a"*64


class Rpc(socketserver.BaseRequestHandler):
    def handle(self):
        message = json.loads(bridge.receive(self.request))["Authenticated"]
        if message["username"] != "__cookie__" or message["password"] != COOKIE:
            return
        op = message["request"]
        if op == "GetNodeStatus":
            result = {"NodeStatus": dict(network="Mainnet", running=True, headers_synced=True,
                      block_count=999, network_diagnostics=dict(safe_to_serve=True,peer_count=3))}
        elif op == "GetBlockTemplate":
            result = {"BlockTemplate": {"height":1000}} if self.server.allow else {"Error":{}}
        elif op["ExecuteCommand"]["name"] == "getmininginfo":
            result = {"Command":{"data":dict(network="atho-mainnet",mining_reward_address=WALLET,
                                           chain_synced=self.server.synced,mining_allowed=True)}}
        elif op["ExecuteCommand"]["name"] == "setminingrewardaddress" and op["ExecuteCommand"]["args"] == [WALLET]:
            result = {"Command":{"data":dict(network="atho-mainnet",address=WALLET,
                                           address_typo_check="DS-test",updated=False)}}
        else:
            return
        bridge.send(self.request, json.dumps(result).encode())


@unittest.skipIf(os.geteuid()==0, "VM helper is for an ordinary Ubuntu account")
class ExistingNode(unittest.TestCase):
    def test_on_status_off(self):
        ip = "127.0.0.1"
        with tempfile.TemporaryDirectory() as home, socketserver.TCPServer((ip,0),Rpc) as rpc:
            rpc.synced = False
            rpc.allow = True
            thread = threading.Thread(target=rpc.serve_forever,daemon=True)
            thread.start()
            base = Path(home)/"atho"/"bridge"
            base.mkdir(parents=True)
            data = base.parent/"data"/"mainnet"
            data.mkdir(parents=True)
            (data/".cookie").write_text(COOKIE)
            with socket.socket() as test:
                test.bind((ip,0))
                port = test.getsockname()[1]
            # Test a private copy of the exact relay with both endpoints on loopback.
            source = (ROOT/"hiveos"/"bridge.py").read_text()
            source = source.replace("10.0.0.0/8","127.0.0.0/8")
            source = source.replace("LAN_PORT = 19011",f"LAN_PORT = {port}")
            source = source.replace('NODE = ("127.0.0.1", 9010)',f"NODE = {rpc.server_address!r}")
            (base/"bridge.py").write_text(source)
            def run(*args,ok=True):
                out = subprocess.run(["bash",str(ROOT/"vm"/"bridge-only.sh"),*args],
                                     env=dict(os.environ, HOME=home),capture_output=True,timeout=12,text=True)
                self.assertEqual(out.returncode==0,ok,(out.stdout,out.stderr))
                return out.stdout
            try:
                run("on",ip,WALLET,ok=False)
                rpc.synced = True
                run("on",ip,WALLET[:-1]+"3",ok=False)
                self.assertFalse((base/"vm.json").exists())
                self.assertIn("DS-test",run("on",ip,WALLET))
                profile = base/"atho-rig.json"
                self.assertEqual(profile.stat().st_mode & 0o777,0o600)
                secret = profile.read_bytes()
                pid = (base/"bridge.pid").read_text()
                self.assertIn("template OK",run("status"))
                self.assertIn("ATHO VM OK",run("on",ip))
                self.assertEqual(pid,(base/"bridge.pid").read_text())
                run("on",ip,WALLET[:-1]+"3",ok=False)
                run("off")
                run("status",ok=False)
                rpc.allow = False
                run("on",ok=False)
                self.assertFalse((base/"bridge.pid").exists())
                rpc.allow = True
                run("on")
                self.assertEqual(secret,profile.read_bytes())
                run("off")
                with subprocess.Popen(["sleep","20"],cwd=base) as sleeper:
                    try:
                        (base/"bridge.pid").write_text(str(sleeper.pid)+"\n")
                        run("off")
                        self.assertIsNone(sleeper.poll())
                    finally:
                        sleeper.terminate()
            finally:
                run("off")
                rpc.shutdown()
                thread.join(2)
