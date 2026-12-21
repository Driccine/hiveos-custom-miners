#!/usr/bin/env python3
"""Diagnostic local de powmachinad Linux x64. Lecture seule, sans sudo."""
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import struct
import sys

# SHA256SUMS signés par PowMachina, entrée « powmachinad » de chaque version.
KNOWN = {
    "14b763ce634983f5ac2f3a69b3d33e50bfa8446fb6538ea89b2d20c7b30acb89": "1.0.0",
    "b6c4a17022fbc64f510bd2039dc4425aef017be26a0d958e0799320fdadf2f7d": "1.0.1",
    "d1ce6dc86e612b41d6b408a92190d405e3a7d4c9feb9ae80acb910bc8cfa00ee": "1.0.2",
}
TARGET = "1.0.2"
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def identify(label, path):
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as e:
        print(f"{label} · lecture impossible ({e.strerror})")
        return None
    sha = digest.hexdigest()
    print(f"{label} · {KNOWN.get(sha, 'version non identifiée')} · SHA-256 {sha}")
    return sha


def listeners(proc):
    """Associer les ports en écoute au PID par les numéros d’inode des sockets."""
    owned = set()
    for fd in (proc / "fd").iterdir():
        try:
            owned.add(os.readlink(fd))
        except FileNotFoundError:
            pass
    ports = {7697: set(), 7699: set()}
    for name in ("tcp", "tcp6"):
        table = proc / "net" / name
        if name == "tcp6" and not table.exists():
            continue
        for line in table.read_text().splitlines()[1:]:
            row = line.split()
            if row[3] != "0A" or f"socket:[{row[9]}]" not in owned:
                continue
            hexip, port = row[1].split(":")
            port = int(port, 16)
            if port in ports:
                packed = b"".join(struct.pack("=I", int(hexip[i:i+8], 16))
                                  for i in range(0, len(hexip), 8))
                ports[port].add(ipaddress.ip_address(packed))
    return ports


def healthy():
    conn = http.client.HTTPConnection("127.0.0.1", 7697, timeout=5)
    try:
        conn.request("POST", "/", '{"jsonrpc":"2.0","id":1,"method":"getinfo","params":{}}',
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        info = json.loads(response.read(1048576))["result"]
        ok = (info["network"] == "mainnet" and info["peers"] > 0 and info["synced"]
              and info["trusted_work"] and not info["degraded"]
              and info["applied_height"] == info["height"] >= info["best_known"])
        print(f"RPC getinfo · {info['network']} · blocs {info['applied_height']}/"
              f"{info['height']} · pairs {info['peers']} · {'OK' if ok else 'à vérifier'}")
        return ok
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
        print(f"RPC getinfo indisponible ({type(e).__name__})")
        return False
    finally:
        conn.close()


def main(root=Path("/proc"), binary=Path.home()/".powmachina"/"powmachinad"):
    disk = identify("Sur disque", binary)
    count = 0
    ready = False
    for proc in root.glob("[0-9]*"):
        try:
            if (proc / "comm").read_bytes().strip() != b"powmachinad":
                continue
        except OSError:
            continue
        count += 1
        live = identify(f"En cours · PID {proc.name}", proc / "exe")
        if live and disk and disk != live:
            print("Attention · le processus et le fichier sur disque sont différents.")
        try:
            ports = listeners(proc)
        except (OSError, IndexError, ValueError):
            print("Impossible d’attribuer les ports au processus.")
            continue
        for port, service in ((7697, "RPC"), (7699, "Stratum")):
            ips = ", ".join(sorted(map(str, ports[port])))
            print(f"{service} TCP {port} · {ips or 'aucune écoute détectée'}")
        rpc_ok = ports[7697] == {ipaddress.ip_address("127.0.0.1")}
        lan_ok = bool(ports[7699]) and all(any(ip in net for net in PRIVATE) for ip in ports[7699])
        if ports[7699] and not lan_ok:
            print("Stratum · vérifier que l’écoute est limitée au réseau privé IPv4.")
        ready = KNOWN.get(live) == TARGET and disk == live and rpc_ok and lan_ok
    if count != 1:
        print(f"{count} processus powmachinad visibles · un seul attendu.")
    if healthy() and ready and count == 1:
        print(f"Nœud {TARGET} et écoute Stratum vérifiés. Aucune action nécessaire.")
        return 0
    print(f"Contrôle incomplet ou écart avec la configuration attendue ({TARGET}). Rien modifié.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
