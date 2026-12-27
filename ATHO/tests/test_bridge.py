"""Loopback-only RPC and mTLS interoperability tests with disposable certificates."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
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
SET = {"ExecuteCommand": {"name":"setminingrewardaddress","args":[W],"confirmed":False}}
BLOCK = {"SubmitBlock": {"header":{}}}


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
            req = message["request"]
            self.server.calls.append(req)
            if req in ("GetNodeStatus","GetBlockTemplate"):
                bridge.send(self.request, json.dumps({req[3:]:{"height":17}}).encode())
            else:
                bridge.send(self.request, json.dumps(req).encode())


class TestBridge(unittest.TestCase):
    def test_expiry_write_invalidation_and_auth(self):
        f = bridge.RigForwarder(None,None,W)
        node = call("GetNodeStatus")
        tpl = call("GetBlockTemplate")
        def reply(data):
            req = bridge.allowed_method(data,W)
            return (json.dumps({req[3:]:{}}).encode() if isinstance(req,str)
                    else b'{"Command":{}}')
        with patch.object(f,"exchange",side_effect=reply) as exchange, patch.object(bridge.time,"monotonic") as clock:
            clock.return_value = 10
            for _ in range(7):
                f.forward(node)
                f.forward(tpl)
            self.assertEqual(exchange.call_count,2)
            with self.assertRaises(ValueError):
                f.forward(node.replace(W.encode(),(W[:-1]+"3").encode()))
            clock.return_value = 10.110
            f.forward(node)
            f.forward(tpl)
            self.assertEqual(exchange.call_count,3)
            clock.return_value = 10.160
            f.forward(node)
            self.assertEqual(exchange.call_count,4)
            for index,write in enumerate((SET,BLOCK),1):
                f.forward(call(write))
                f.forward(node)
                f.forward(tpl)
                self.assertEqual(exchange.call_count,4+3*index)
        with patch.object(f,"exchange",return_value=b'{"Error":{}}') as failed:
            f.forward(call(SET))
            f.forward(node)
            f.forward(node)
            self.assertEqual(failed.call_count,3)

    def test_submission_preempts_read_and_stale_result_not_cached(self):
        f = bridge.RigForwarder(None,None,W)
        started = threading.Event()
        release = threading.Event()
        def reply(data):
            if data == call(BLOCK):
                return b'{"BlockSubmitted":{}}'
            started.set()
            self.assertTrue(release.wait(5))
            return b'{"NodeStatus":{}}'
        with patch.object(f,"exchange",side_effect=reply) as exchange, ThreadPoolExecutor(8) as pool:
            polls = [pool.submit(f.forward,call("GetNodeStatus")) for _ in range(7)]
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(pool.submit(f.forward,call(BLOCK)).result(2),b'{"BlockSubmitted":{}}')
                self.assertEqual(exchange.call_count,2)
            finally:
                release.set()
            for poll in polls:
                self.assertEqual(poll.result(2),b'{"NodeStatus":{}}')
            self.assertEqual(exchange.call_count,3)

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
                    stub = socketserver.TCPServer(bind,Stub)
                    stub.calls = []
                    node=enter(serve(stub))
                    vm=enter(serve(bridge.Server(bind,bridge.server_tls(),W)))
                    enter(patch.multiple(bridge, NODE=node, COOKIE=bridge_cookie, RIG_PORT=0,
                                         LAN_PORT=vm[1],PROFILE=f))
                    enter(patch.object(bridge,"check_profile",lambda p: "127.0.0.1"))
                    with self.assertRaises(RuntimeError):
                        with bridge.client(W[:-1]+"3"):
                            self.fail("Wallet mismatch allowed")
                    rpc = enter(bridge.client(W))
                    host,port = rpc.split(":")
                    def local_request(method):
                        group.wait(timeout=4)
                        with socket.create_connection((host,int(port)),timeout=4) as local:
                            bridge.send(local,call(method))
                            return json.loads(bridge.receive(local))
                    with ThreadPoolExecutor(7) as pool:
                        for method in ("GetNodeStatus","GetBlockTemplate"):
                            group = threading.Barrier(7)
                            replies = list(pool.map(local_request,[method]*7))
                            self.assertEqual(replies,[{method[3:]:{"height":17}}]*7)
                            self.assertEqual(stub.calls.count(method),1)
                    unauth=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                    unauth.load_verify_locations("ca.crt")
                    with self.assertRaises((OSError, EOFError)):
                        with socket.create_connection(vm,timeout=4) as raw:
                            with unauth.wrap_socket(raw,server_hostname="127.0.0.1") as peer:
                                bridge.send(peer,call("GetNodeStatus"))
                                bridge.receive(peer)
            finally:
                os.chdir(cwd)
