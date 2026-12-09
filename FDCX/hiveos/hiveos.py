#!/usr/bin/env python3
"""HiveOS adapter for the native FDCXMiner OpenCL CLI and its local JSON-RPC API."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile

DEFAULT_POOL = "pool.feardc.net:3330"
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def account(value):
    address, sep, worker = value.partition(".")
    if sep and not re.fullmatch(r"[a-zA-Z0-9_-]+", worker):
        raise ValueError("nom de worker invalide")
    if not address.startswith("fdcx1") or len(address) > 90 or len(address) < 14:
        raise ValueError("adresse mainnet FDCX attendue (fdcx1…)")
    data = [BECH32.index(ch) for ch in address[5:]]
    # SegWit v0 uses Bech32; later witness versions use Bech32m.
    polymod = 1
    generators = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
    prefix = [ord(c) >> 5 for c in "fdcx"] + [0] + [ord(c) & 31 for c in "fdcx"]
    for digit in prefix + data:
        top = polymod >> 25
        polymod = ((polymod & 0x1ffffff) << 5) ^ digit
        for bit, generator in enumerate(generators):
            if top & (1 << bit):
                polymod ^= generator
    if data[0] > 16 or polymod != (1 if data[0] == 0 else 0x2bc830a3):
        raise ValueError("checksum de l’adresse FDCX invalide")
    return value


def endpoint(value):
    host = re.fullmatch(r"(?:stratum\+tcp://)?([A-Za-z0-9.-]+):([0-9]{1,5})", value)
    if not host or not 1 <= int(host[2]) <= 65535:
        raise ValueError("pool attendue au format stratum+tcp://hôte:port")
    return host[1] + ":" + host[2]


def arguments(config):
    wallet = account(config["user"])
    port = int(config["port"])
    if not 1 <= port <= 65535:
        raise ValueError("port API invalide")
    args = ["-G", "--HWMON", "2", "--api-bind", "127.0.0.1:-" + str(port)]
    for pool in config["pools"]:
        args.extend(["-P", "stratum+tcp://" + wallet + "@" + endpoint(pool)])
    if not config["pools"]:
        raise ValueError("pool manquante")
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--cl-devices", nargs="+", type=int)
    parser.add_argument("--cl-low-cpu", action="store_true")
    options = parser.parse_args(config["extra"])
    if options.cl_devices:
        if min(options.cl_devices) < 0 or len(set(options.cl_devices)) != len(options.cl_devices):
            raise ValueError("indices de GPU invalides")
        args.extend(["--cl-devices"] + [str(i) for i in options.cl_devices])
    if options.cl_low_cpu:
        args.append("--cl-low-cpu")
    return args


def configure(path):
    conf = {"user": os.environ["CUSTOM_TEMPLATE"].strip(),
            "pools": (os.environ["CUSTOM_URL"].strip() or DEFAULT_POOL).split(),
            "port": int(os.environ["CUSTOM_API_PORT"]),
            "extra": shlex.split(os.environ["CUSTOM_USER_CONFIG"])}
    arguments(conf)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent), delete=False) as out:
        json.dump(conf, out)
    try:
        os.replace(out.name, path)
    finally:
        if os.path.exists(out.name):
            os.unlink(out.name)


def sample(port):
    with socket.create_connection(("127.0.0.1", port), timeout=2) as conn:
        conn.sendall(b'{"jsonrpc":"2.0","id":1,"method":"miner_getstatdetail"}\n')
        with conn.makefile("rb") as stream:
            line = stream.readline(1024 * 1024)
    if not line.endswith(b"\n"):
        raise ValueError("réponse API incomplète")
    reply = json.loads(line)
    if reply.get("id") != 1 or reply.get("error"):
        raise ValueError("erreur API")
    return reply["result"]


def hive_stats(snapshot):
    devices = snapshot["devices"]
    if not devices:
        raise ValueError("télémétrie GPU en attente")
    rates, buses, temps, fans = [], [], [], []
    for device in devices:
        hardware = device["hardware"]
        pci = re.fullmatch(r"(?:[\da-fA-F]{4,8}:)?([\da-fA-F]{2}):[\da-fA-F]{2}\.[0-7]", hardware["pci"])
        if not pci:
            raise ValueError("bus PCI indisponible")
        buses.append(int(pci[1], 16))
        rates.append(int(device["mining"]["hashrate"], 16))
        temps.append(hardware["sensors"][0])
        fans.append(hardware["sensors"][1])
    counts = snapshot["mining"]["shares"]
    stats = {"hs": rates, "hs_units": "hs", "bus_numbers": buses, "temp": temps,
             "fan": fans, "ar": counts[:3], "uptime": snapshot["host"]["runtime"],
             "ver": snapshot["host"]["version"], "algo": "fdcxhash"}
    return sum(rates) / 1000, stats


def main():
    mode, filename = sys.argv[1:]
    path = Path(filename)
    if mode == "config":
        configure(path)
        return
    config = json.loads(path.read_text())
    if mode == "run":
        binary = Path(__file__).resolve().with_name("fdcxminer")
        os.execv(str(binary), [str(binary)] + arguments(config))
    if mode == "stats":
        khs, stats = hive_stats(sample(int(config["port"])))
        print(khs, json.dumps(stats, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as err:
        if sys.argv[1:2] == ["stats"]:
            print("0 null")
        else:
            sys.exit("FDCX: " + str(err))
