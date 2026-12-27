#!/usr/bin/env python3
"""Atho v1.0.1. Restrict access to a single payout and the four mining RPC calls."""
import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import ssl
import stat
import struct
import sys
import tempfile
import threading
import time

LAN_PORT = 19011
RIG_PORT = 19010
NODE = ("127.0.0.1", 9010)
PROFILE = Path("/etc/athosolo/rig.json")
COOKIE = Path("data/mainnet/.cookie")
LIMIT = 52 * 1024 * 1024
ADDR = re.compile(r"A[23456789ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz]{52}")


def check_profile(p):
    host = ipaddress.IPv4Address(p["ip"])
    if not any(host in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Adresse privée IPv4 requise.")
    if not ADDR.fullmatch(p["wallet"]):
        raise ValueError("Adresse de réception invalide.")
    return str(host)


def read_exact(sock, size):
    buf = bytearray(size)
    view = memoryview(buf)
    end = time.monotonic() + 8
    while view:
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("Délai dépassé.")
        sock.settimeout(left)
        count = sock.recv_into(view)
        if not count:
            raise EOFError
        view = view[count:]
    return buf


def receive(sock):
    length, = struct.unpack("<I", read_exact(sock, 4))
    if not 0 < length <= LIMIT:
        raise ValueError("Taille RPC invalide.")
    return read_exact(sock, length)


def send(sock, data):
    if not 0 < len(data) <= LIMIT:
        raise ValueError("Taille RPC invalide.")
    sock.settimeout(8)
    sock.sendall(struct.pack("<I", len(data)))
    sock.sendall(data)


def node_request(data, wallet, cookie):
    """Only reconstruct allowed requests. The private node cookie stays on the VM."""
    value = json.loads(data)
    if not isinstance(value, dict) or set(value) != {"Authenticated"}:
        raise ValueError("Format de requête inattendu.")
    auth = value["Authenticated"]
    if (not isinstance(auth, dict) or auth.get("username") != "athosolo"
            or auth.get("password") != wallet):
        raise ValueError("Le profil et le rig diffèrent.")
    method = auth.get("request")
    target = {"ExecuteCommand": {"name": "setminingrewardaddress", "args": [wallet], "confirmed": False}}
    if method in ("GetNodeStatus", "GetBlockTemplate"):
        request = method
    elif method == target:
        request = target
    elif (isinstance(method, dict) and set(method) == {"SubmitBlock"}
          and isinstance(method["SubmitBlock"], dict)):
        request = {"SubmitBlock": method["SubmitBlock"]}
    else:
        raise ValueError("Opération interdite sur la passerelle.")
    if not re.fullmatch(r"[0-9a-f]{64}", cookie):
        raise ValueError("Cookie local absent ou invalide.")
    return json.dumps({"Authenticated": {"username": "__cookie__", "password": cookie,
                                         "request": request}}, separators=(",", ":"), allow_nan=False).encode()


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        srv = self.server
        try:
            self.request.settimeout(5)
            if srv.remote is None:
                with srv.tls.wrap_socket(self.request, server_side=True) as peer:
                    data = receive(peer)
                    encoded = node_request(data, srv.wallet, COOKIE.read_text().strip())
                    with socket.create_connection(NODE, timeout=3) as node:
                        send(node, encoded)
                        answer = receive(node)
                    send(peer, answer)
            else:
                data = receive(self.request)
                with socket.create_connection((srv.remote, LAN_PORT), timeout=3) as raw:
                    with srv.tls.wrap_socket(raw, server_hostname=srv.remote) as peer:
                        send(peer, data)
                        send(self.request, receive(peer))
        except (ValueError, KeyError, TypeError, RecursionError, OSError, EOFError) as err:
            # Do not log request content or TLS material.
            now = time.monotonic()
            if now - srv.last_warning > 20:
                srv.last_warning = now
                print("Liaison ATHO interrompue.", type(err).__name__, flush=True)


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 8

    def __init__(self, address, tls, wallet, remote=None):
        self.slots = threading.BoundedSemaphore(4)
        self.tls, self.wallet, self.remote = tls, wallet, remote
        self.last_warning = -100.0
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def server_tls():
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain("server.crt", "server.key")
    tls.load_verify_locations("ca.crt")
    tls.verify_mode = ssl.CERT_REQUIRED
    return tls


def rig_tls(profile):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_verify_locations(cadata=profile["ca"])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "client.pem"
        with path.open("x") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(profile["key"].strip() + "\n" + profile["cert"].strip() + "\n")
        tls.load_cert_chain(str(path))
    return tls


@contextlib.contextmanager
def client(address):
    if not PROFILE.is_file() or PROFILE.is_symlink():
        raise RuntimeError("Copie le profil privé de la VM dans /etc/athosolo/rig.json sur le rig.")
    fstat = PROFILE.stat()
    if (not stat.S_ISREG(fstat.st_mode) or fstat.st_mode & 0o077
            or fstat.st_uid != os.geteuid() or fstat.st_size > 65536):
        raise RuntimeError("Le profil du rig doit être privé, mode 600, et appartenir au compte du mineur.")
    try:
        p = json.loads(PROFILE.read_text())
        host = check_profile(p)
        if p["wallet"] != address:
            raise RuntimeError("L’adresse du wallet HiveOS diffère de celle enregistrée sur la VM.")
        ctx = rig_tls(p)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise RuntimeError("Profil de connexion VM illisible ou certificat invalide.") from exc
    with Server(("127.0.0.1", RIG_PORT), ctx, address, remote=host) as srv:
        worker = threading.Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        try:
            print("Mode VM, connexion privée ATHO sur le port", LAN_PORT, flush=True)
            yield "127.0.0.1:%d" % srv.server_address[1]
        finally:
            srv.shutdown()
            worker.join(timeout=2)


if __name__ == "__main__":
    if sys.argv[1:] != ["serve"]:
        sys.exit("Utilisation sur la VM uniquement avec la commande serve.")
    profile = json.loads(Path("vm.json").read_text())
    with Server((check_profile(profile), LAN_PORT), server_tls(), profile["wallet"]) as listener:
        print("Passerelle ATHO prête sur le réseau privé, TLS mutuel requis.", flush=True)
        listener.serve_forever()
