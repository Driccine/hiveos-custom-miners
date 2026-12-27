#!/usr/bin/env python3
"""HiveOS adapter for the official BBC Pool Miner v0.1.2 loopback UI API."""
import contextlib
import ctypes
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import tempfile
import time

import hardware

LAN = tuple(ipaddress.IPv4Network(cidr) for cidr in
            ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
STATE = Path("state.json")
STOP = False
LIBC = ctypes.CDLL(None)


def log(message):
    print(time.strftime("%H:%M:%S"), "BBC |", message, flush=True)


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent), delete=False) as tmp:
        json.dump(data, tmp, allow_nan=False)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, str(path))


def stratum_lan(raw):
    target = re.fullmatch(r"(?:stratum\+tcp://)?([0-9.]{7,15}):3333/?", raw.strip())
    if target:
        host = target[1]
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            ip = None
        if ip and str(ip) == host and any(ip in block for block in LAN):
            return host + ":3333"
    raise ValueError("Pool BBC LAN attendue : IPv4 privée du serveur Stratum suivie de :3333.")


def config(address, pool, extra, name):
    # Mainnet version 0 + 32 bytes. The upstream miner checks the bech32m checksum.
    addr = address.strip()
    if not re.fullmatch(r"bbc1q[023456789acdefghjklmnpqrstuvwxyz]{58}", addr):
        raise ValueError("Adresse publique BBC mainnet invalide. Template attendu : %WAL% seul.")
    if addr[4:57] == "q"*53:
        raise ValueError("Adresse nulle interdite.")
    endpoint = stratum_lan(pool)
    choice = re.fullmatch(r"--devices\s+(all|[0-9]{1,2}(?:,[0-9]{1,2})*)",
                          extra.strip() or "--devices all")
    if choice is None:
        raise ValueError("Options acceptées : --devices all ou --devices 0,1")
    ids = None if choice[1] == "all" else [int(i) for i in choice[1].split(",")]
    if ids and (max(ids) > 63 or len(set(ids)) != len(ids)):
        raise ValueError("Indices OpenCL en double ou hors limites (0 à 63).")
    rig = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_")[:27] or "rig"
    return dict(address=addr, pool=endpoint, devices=ids, rig=rig)


def request_stop(signum, frame):
    global STOP
    STOP = True


def child_guard(parent):
    # Linux PR_SET_PDEATHSIG. Only used from the single-threaded supervisor.
    if LIBC.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
        os._exit(125)


def command():
    os.environ.pop("BBC_OPENCL_ALLOW_CPU", None)
    prefix = []
    lib = ".cache/compat/usr/lib/x86_64-linux-gnu"
    if Path(".cache/use-compat").exists():
        prefix = [lib + "/ld-linux-x86-64.so.2", "--library-path", lib]
    return prefix + [".cache/bbc-pool-miner-ui", "--no-browser", "--port", "0"]


class Miner:
    def __init__(self):
        self.proc = None
        self.token = ""
        self.port = None
        self.expected = None
        self.started = False

    def request(self, route, payload=None, timeout=2):
        if self.proc.poll() is not None:
            raise RuntimeError("Le mineur BBC s'est arrêté (code %s)." % self.proc.returncode)
        h = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        headers = {"Content-Type": "application/json", "Origin": "http://127.0.0.1:%s" % self.port}
        if self.token:
            headers["x-bbc-token"] = self.token
        try:
            body = None if payload is None else json.dumps(payload)
            h.request("GET" if body is None else "POST", "/api/" + route, body, headers)
            reply = h.getresponse()
            raw = reply.read(1024 * 1024)
            if reply.status != 200:
                msg = "BBC API %s HTTP %s" % (route, reply.status)
                with contextlib.suppress(ValueError, AttributeError):
                    msg += " " + str(json.loads(raw).get("error", ""))[:180]
                raise RuntimeError(msg)
            return json.loads(raw)
        finally:
            h.close()

    def launch(self, directory):
        parent = os.getpid()
        self.proc = subprocess.Popen(command() + ["--data-dir", directory], stdout=subprocess.PIPE,
                                     stdin=subprocess.DEVNULL, preexec_fn=lambda: child_guard(parent))
        # Never pass the one-time launch URL or session token to the Hive log.
        buf = b""
        end = time.monotonic() + 40
        while not STOP and time.monotonic() < end and len(buf) < 8192:
            if not select.select([self.proc.stdout], [], [], 0.3)[0]:
                continue
            part = os.read(self.proc.stdout.fileno(), 4096)
            if not part:
                break
            buf += part
            found = re.search(rb"http://127\.0\.0\.1:([0-9]{1,5})/#n=([a-f0-9]{32})", buf)
            if found:
                self.port = int(found[1])
                self.token = self.request("session", {"nonce": found[2].decode()})["token"]
                data = self.request("state")["gpus"]
                if not data["opencl"]:
                    raise RuntimeError(data.get("opencl_error") or "OpenCL GPU introuvable.")
                return data["opencl"]
        raise RuntimeError("Démarrage BBC impossible. Vérifier OpenCL et les dépendances Linux.")

    def setup(self, cfg, idx):
        self.index = idx
        self.expected = dict(pool=cfg["pool"], tls=False, address=cfg["address"],
                             worker="%s-g%d" % (cfg["rig"], idx), backend="opencl", device=idx)
        actual = self.request("settings", self.expected)["settings"]
        if not actual.get("address_ok") or any(actual.get(k) != v for k, v in self.expected.items()):
            raise RuntimeError("Paramètres BBC refusés avant le démarrage du GPU %d." % idx)

    def start(self):
        self.started = True
        self.request("mine/start", {}, timeout=8)

    def sample(self):
        snap = self.request("state")["miner"]
        if any(snap.get(k) != v for k, v in self.expected.items()):
            raise RuntimeError("État incohérent pour le GPU %d." % self.index)
        if snap["state"] not in ("mining", "connecting"):
            raise RuntimeError("GPU %d : %s" % (self.index, snap.get("last_error") or snap["status"]))
        rate = float(snap["hashrate"]) if snap["state"] == "mining" else 0
        if not math.isfinite(rate) or rate < 0:
            raise ValueError("Débit BBC invalide.")
        snap["hashrate"] = rate
        return snap

    def close(self):
        p = self.proc
        if p is None:
            return
        if p.poll() is None and self.started:
            with contextlib.suppress(Exception):
                self.request("mine/stop", {}, timeout=1.5)
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        p.stdout.close()


def choose(labels, requested):
    eligible = []
    for i, label in enumerate(labels):
        ram = re.search(r"\((\d+) MiB", label)
        # Some NVIDIA drivers expose the model without the vendor prefix.
        if (re.search(r"\b(NVIDIA|GeForce|Quadro|Tesla|RTX)\b", label, re.I)
                and (ram is None or int(ram[1]) >= 5800) and i <= 63):
            eligible.append(i)
    ids = requested if requested is not None else eligible
    if not ids or any(i not in eligible for i in ids):
        raise RuntimeError("Vérifier les indices OpenCL NVIDIA. GPU éligibles : %s" % eligible)
    return ids


def publish(rows, buses):
    rates = [row["hashrate"] for row in rows]
    ok, bad, stale = [sum(r[key] for r in rows) for key in ("accepted", "rejected", "stale")]
    stats = dict(hs=rates, hs_units="hs", algo="progpow", ver="0.1.2_hive.2",
                 ar=[ok, bad + stale], uptime=min(r["uptime_secs"] for r in rows))
    if buses:
        stats["bus_numbers"] = buses
        stats.update(hardware.telemetry(buses))
    save(STATE, {"ts": time.time(), "stats": stats})
    line = " | ".join("GPU%d %s %.2f MH/s A%d R%d S%d" %
                      (r["device"], r["state"], r["hashrate"]/1e6,
                       r["accepted"], r["rejected"], r["stale"]) for r in rows)
    log("%s | total %.2f MH/s | accepted %d rejected %d stale %d" %
        (line, sum(rates)/1e6, ok, bad, stale))
    for r in rows:
        if r["state"] == "connecting" and r.get("last_error"):
            log("GPU%d : %s" % (r["device"], r["last_error"]))


def supervise(cfg):
    with contextlib.ExitStack() as stack:
        def new_ui():
            path = stack.enter_context(tempfile.TemporaryDirectory(prefix="bbc-", dir=".cache"))
            miner = Miner()
            stack.callback(miner.close)
            return miner, miner.launch(path)

        first, labels = new_ui()
        for i, label in enumerate(labels):
            log("OpenCL %d | %s" % (i, label))
        ids = choose(labels, cfg["devices"] if cfg else None)
        mapping = hardware.bus_map(labels)
        buses = [mapping[i] for i in ids] if all(i in mapping for i in ids) else []
        log("NVIDIA OpenCL %s | bus PCI %s" % (ids, buses or "non vérifiés"))
        if cfg is None:
            log("Diagnostic terminé. Aucun minage lancé.")
            return
        workers = []
        for pos, index in enumerate(ids):
            if STOP:
                return
            if pos:
                miner, current = new_ui()
                if current != labels:
                    raise RuntimeError("L'ordre des périphériques OpenCL a changé.")
            else:
                miner = first
            miner.setup(cfg, index)
            workers.append(miner)
        for miner in workers:
            if STOP:
                return
            log("%s | %s | OpenCL" % (cfg["pool"], miner.expected["worker"]))
            miner.start()
            time.sleep(0.35)
        failures = 0
        while not STOP:
            try:
                rows = [miner.sample() for miner in workers]
                publish(rows, buses)
                failures = 0
            except (OSError, ValueError, RuntimeError, http.client.HTTPException) as exc:
                clear()
                failures += 1
                log(str(exc))
                if failures >= 3:
                    raise RuntimeError("Trois relevés en échec. Arrêt des processus BBC.")
            for _ in range(20):
                if STOP:
                    return
                time.sleep(0.25)


def clear():
    with contextlib.suppress(FileNotFoundError):
        STATE.unlink()


def main():
    mode = sys.argv[1]
    if mode == "config":
        save(Path(sys.argv[2]), config(*sys.argv[3:]))
        return
    if mode not in ("check", "run"):
        raise ValueError("Mode inconnu")
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, request_stop)
    cfg = None
    if mode == "run":
        raw = json.loads(Path(sys.argv[2]).read_text())
        devices = raw["devices"]
        selection = "all" if devices is None else ",".join(map(str, devices))
        cfg = config(raw["address"], raw["pool"], "--devices " + selection, raw["rig"])
    clear()
    try:
        supervise(cfg)
    finally:
        clear()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if not STOP:
            log("ERREUR : %s" % exc)
            sys.exit(1)
