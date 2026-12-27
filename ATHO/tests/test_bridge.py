"""Loopback-only RPC and mTLS interoperability tests with disposable certificates."""
import contextlib
import json
from pathlib import Path
import os
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hiveos"))
import bridge

W = "A" + "2" * 52
C = "a" * 64


def call(r):
    return json.dumps({"Authenticated": {"username":"athosolo", "password":W, "request":r}}).encode()


@contextlib.contextmanager
def serve(server):
    with server:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            t.join(2)


class Stub(socketserver.BaseRequestHandler):
    def handle(self):
        message = json.loads(bridge.receive(self.request))["Authenticated"]
        if message["username"] == "__cookie__" and message["password"] == C:
            bridge.send(self.request, json.dumps(message["request"]).encode())


class TestBridge(unittest.TestCase):
    def test_allowed_calls(self):
        for req in ("GetNodeStatus", "GetBlockTemplate", {"SubmitBlock": {"header":{}}},
                    {"ExecuteCommand": {"name":"setminingrewardaddress","args":[W],"confirmed":False}}):
            passed = json.loads(bridge.node_request(call(req),W,C))["Authenticated"]
            self.assertEqual(passed, {"username":"__cookie__","password":C,"request":req})

    def test_denied_calls_and_wrong_target(self):
        for req in ("ListUtxos", {"ExecuteCommand":{"name":"stop","args":[],"confirmed":True}},
                    {"ExecuteCommand":{"name":"setminingrewardaddress","args":[W[:-1]+"3"],"confirmed":False}},
                    {"Authenticated":{}}, {"SubmitBlock":{}, "ListUtxos":None}):
            with self.assertRaises(ValueError):
                bridge.node_request(call(req), W, C)
        for ip in ("0.0.0.0","127.0.0.1","192.0.2.1","::1"):
            with self.assertRaises(ValueError):
                bridge.check_profile({"ip":ip,"wallet":W})
        self.assertEqual(bridge.check_profile({"ip":"10.1.1.1","wallet":W}), "10.1.1.1")

    def test_local_tls_round_trip(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            try:
                os.chdir(d)
                def sslcmd(*args):
                    subprocess.run(["openssl",*args], check=True, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=15)
                sslcmd("req","-new","-x509","-newkey","rsa:2048","-nodes","-days","2",
                       "-subj","/CN=testca","-keyout","ca.key","-out","ca.crt",
                       "-addext","basicConstraints=critical,CA:TRUE")
                for name in ("server","client"):
                    sslcmd("req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+name,
                           "-keyout",name+".key","-out",name+".csr")
                    Path("ext").write_text("extendedKeyUsage="+name+"Auth\nsubjectAltName=IP:127.0.0.1\n")
                    sslcmd("x509","-req","-in",name+".csr","-CA","ca.crt","-CAkey","ca.key",
                           "-CAcreateserial","-days","1","-extfile","ext","-out",name+".crt")
                profile = {"wallet":W, "ip":"127.0.0.1","ca":Path("ca.crt").read_text(),
                           "key":Path("client.key").read_text(),"cert":Path("client.crt").read_text()}
                f=Path("rig.json")
                f.write_text(json.dumps(profile))
                f.chmod(0o600)
                bridge_cookie = Path("cookie")
                bridge_cookie.write_text(C)
                bind=("127.0.0.1",0)
                with contextlib.ExitStack() as stack:
                    enter = stack.enter_context
                    node=enter(serve(socketserver.TCPServer(bind,Stub)))
                    vm=enter(serve(bridge.Server(bind,bridge.server_tls(),W)))
                    enter(patch.multiple(bridge, NODE=node, COOKIE=bridge_cookie, RIG_PORT=0,
                                         LAN_PORT=vm[1],PROFILE=f))
                    enter(patch.object(bridge,"check_profile",lambda p: "127.0.0.1"))
                    with self.assertRaises(RuntimeError):
                        with bridge.client(W[:-1]+"3"):
                            self.fail("Wallet mismatch allowed")
                    rpc = enter(bridge.client(W))
                    host,port = rpc.split(":")
                    with socket.create_connection((host,int(port)),timeout=4) as local:
                        bridge.send(local, call("GetNodeStatus"))
                        self.assertEqual(json.loads(bridge.receive(local)),"GetNodeStatus")
                    unauth=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                    unauth.load_verify_locations("ca.crt")
                    with self.assertRaises((OSError, EOFError)):
                        with socket.create_connection(vm,timeout=4) as raw:
                            with unauth.wrap_socket(raw,server_hostname="127.0.0.1") as peer:
                                bridge.send(peer,call("GetNodeStatus"))
                                bridge.receive(peer)
            finally:
                os.chdir(cwd)
