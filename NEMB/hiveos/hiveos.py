#!/usr/bin/env python3
"""Nember 1.2.7 HiveOS configuration, launch and read-only API integration.

Compatible with Python 3.8 (Ubuntu 20.04). No third-party Python packages.
"""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile

BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
DEFAULT_POOL = "pool.nember.org:6364"
DEFAULTS = {"--gpu-load": "100", "--tstop": "75", "--tstart": "65"}
RANGES = {
    "--gpu-load": (10, 100), "--tstop": (30, 100), "--tstart": (30, 100),
    "--cuda-grid-size": (1, 131072), "--cu-grid-size": (1, 131072),
    "--cuda-streams": (1, 99), "--cu-streams": (1, 99),
    "--display-interval": (1, 1800), "--work-timeout": (180, 99999),
    "--response-timeout": (2, 999), "--verbosity": (0, 255),
    "--dag-load-mode": (0, 1),
}
SETS = {
    "--cuda-block-size": {"32", "64", "128", "256", "512"},
    "--cu-block-size": {"32", "64", "128", "256", "512"},
    "--cuda-parallel-hash": {"1", "2", "4", "8"},
    "--cu-parallel-hash": {"1", "2", "4", "8"},
    "--cuda-schedule": {"auto", "spin", "yield", "sync"},
    "--cu-schedule": {"auto", "spin", "yield", "sync"},
}


def wallet_template(value):
    if not isinstance(value, str):
        raise ValueError("le wallet doit être une adresse NEMB publique")
    address, separator, worker = value.partition(".")
    if not re.fullmatch(r"N[1-9A-HJ-NP-Za-km-z]{25,34}", address):
        raise ValueError("adresse NEMB invalide (N... attendu ; remplace les variables HiveOS)")
    decoded = 0
    for character in address:
        decoded = decoded * 58 + BASE58.index(character)
    raw = decoded.to_bytes((decoded.bit_length() + 7) // 8, "big")
    # Mainnet PUBKEY_ADDRESS = 53 in nember/src/chainparams.cpp.
    if len(raw) != 25 or raw[0] != 53 or hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] != raw[-4:]:
        raise ValueError("checksum de l'adresse NEMB invalide")
    if separator and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", worker):
        raise ValueError("nom de worker invalide (lettres, chiffres, _ ou - ; 64 caractères max)")
    return value


def pool_endpoint(value):
    if not isinstance(value, str):
        raise ValueError("URL de pool invalide")
    if value.startswith("stratum+tcp://"):
        value = value[len("stratum+tcp://"):]
    match = re.fullmatch(r"([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?):([0-9]{1,5})", value)
    if not match or not 1 <= int(match.group(2)) <= 65535:
        raise ValueError("pool invalide : host:port ou stratum+tcp://host:port attendu")
    if ".." in match.group(1):
        raise ValueError("nom de pool invalide")
    return value


def extra_arguments(tokens):
    if not isinstance(tokens, list) or not all(isinstance(item, str) for item in tokens):
        raise ValueError("extra config doit contenir des arguments texte")
    items = []
    for token in tokens:
        items.extend(token.split("=", 1) if token.startswith("--") and "=" in token else [token])
    result, values, index = [], {}, 0
    while index < len(items):
        option = items[index]
        index += 1
        if option in values:
            raise ValueError("option en double : " + option)
        if option == "--no-update-check":
            values[option] = True
            result.append(option)
            continue
        if option in ("--cuda-devices", "--cu-devices"):
            devices = []
            while index < len(items) and items[index].isdigit():
                devices.append(items[index])
                index += 1
            if not devices or len(set(devices)) != len(devices):
                raise ValueError(option + " attend des indices GPU distincts, par exemple 0 1")
            values[option] = devices
            result.extend([option] + devices)
            continue
        if option not in RANGES and option not in SETS:
            raise ValueError("option non prise en charge : " + option + "; pool/API/CUDA sont gérés par HiveOS")
        if index == len(items):
            raise ValueError("valeur manquante pour " + option)
        value = items[index]
        index += 1
        if option in RANGES:
            low, high = RANGES[option]
            if not value.isdigit() or not low <= int(value) <= high:
                raise ValueError("valeur hors limites pour " + option)
        elif value not in SETS[option]:
            raise ValueError("valeur non prise en charge pour " + option)
        values[option] = value
        result.extend([option, value])
    for option, value in DEFAULTS.items():
        if option not in values:
            result.extend([option, value])
            values[option] = value
    if int(values["--tstart"]) >= int(values["--tstop"]):
        raise ValueError("--tstart doit être inférieur à --tstop")
    return result


def arguments(config):
    if not isinstance(config, dict) or config.get("schema") != 1:
        raise ValueError("configuration ancienne/invalide : réapplique la Flight Sheet")
    wallet = wallet_template(config.get("wallet"))
    pools = config.get("pools")
    if not isinstance(pools, list) or not 1 <= len(pools) <= 8:
        raise ValueError("il faut entre 1 et 8 pools")
    port = config.get("api_port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("port API invalide")
    result = ["-U", "--HWMON", "2"]
    for pool in pools:
        result.extend(["-P", "stratum+tcp://" + wallet + "@" + pool_endpoint(pool)])
    result.extend(["--api-bind", "127.0.0.1:-" + str(port)])
    result.extend(extra_arguments(config.get("extra", [])))
    return result


def write_config(path):
    config = {
        "schema": 1,
        "wallet": wallet_template(os.environ.get("CUSTOM_TEMPLATE", "").strip()),
        "pools": [pool_endpoint(pool) for pool in (os.environ.get("CUSTOM_URL", "").strip() or DEFAULT_POOL).split()],
        "api_port": 3333,
        "extra": shlex.split(os.environ.get("CUSTOM_USER_CONFIG", "")),
    }
    arguments(config)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(path.parent),
                                         prefix=path.name + ".", delete=False) as handle:
            temporary = handle.name
            json.dump(config, handle, ensure_ascii=False)
            handle.write("\n")
        os.replace(temporary, str(path))
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def nonnegative_number(value):
    if isinstance(value, bool):
        raise ValueError("mesure invalide")
    number = int(value, 16) if isinstance(value, str) and value.startswith("0x") else float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("mesure invalide")
    return number


def translate_stats(result):
    if not isinstance(result, dict):
        raise ValueError("format API invalide")
    devices = result["devices"]
    if not isinstance(devices, list) or not devices:
        raise ValueError("aucun GPU dans la réponse API")
    rates, temperatures, fans, buses = [], [], [], []
    for device in devices:
        if not isinstance(device, dict) or device.get("_mode") != "CUDA":
            raise ValueError("la réponse contient un périphérique non CUDA")
        rates.append(nonnegative_number(device["mining"]["hashrate"]))
        sensors = device["hardware"]["sensors"]
        temperatures.append(nonnegative_number(sensors[0]))
        fans.append(nonnegative_number(sensors[1]))
        pci = re.fullmatch(r"(?:[0-9a-fA-F]{4}:)?([0-9a-fA-F]{2}):[0-9a-fA-F]{2}\.[0-7]", device["hardware"]["pci"])
        if not pci:
            raise ValueError("adresse PCI invalide ; aucun faux index GPU n'est généré")
        buses.append(int(pci.group(1), 16))
    counts = result["mining"]["shares"]
    stats = {
        "hs": rates, "hs_units": "hs", "temp": temperatures, "fan": fans,
        "bus_numbers": buses,
        "uptime": nonnegative_number(result["host"]["runtime"]),
        "ver": result["host"]["version"],
        "ar": [nonnegative_number(counts[index]) for index in range(3)],
        "algo": "emberpow",
    }
    total = nonnegative_number(result["mining"]["hashrate"])
    return total / 1000.0, stats


def read_stats(config_path):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    arguments(config)
    with socket.create_connection(("127.0.0.1", config["api_port"]), timeout=3) as connection:
        connection.settimeout(3)
        connection.sendall(b'{"jsonrpc":"2.0","id":1,"method":"miner_getstatdetail","params":[]}\n')
        response = b""
        while b"\n" not in response:
            chunk = connection.recv(16384)
            if not chunk:
                raise ValueError("réponse API incomplète")
            response += chunk
            if len(response) > 1024 * 1024:
                raise ValueError("réponse API trop grande")
    message = json.loads(response.split(b"\n", 1)[0])
    if not isinstance(message, dict) or message.get("error") or message.get("id") != 1:
        raise ValueError("erreur API")
    return translate_stats(message["result"])


def main():
    mode, path = sys.argv[1:]
    if mode == "config":
        write_config(path)
    elif mode == "stats":
        try:
            khs, stats = read_stats(path)
            print(str(khs) + " " + json.dumps(stats, separators=(",", ":"), allow_nan=False))
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            print("0 null")
    elif mode == "run":
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        args = arguments(config)
        binary = Path(__file__).resolve().parent / "vendor" / "nember-miner"
        if not binary.is_file() or not os.access(str(binary), os.X_OK):
            raise ValueError("binaire nember-miner absent ; installe l'archive HiveOS complète")
        print("NEMB : NVIDIA CUDA, API locale en lecture seule, pool " + ", ".join(config["pools"]), flush=True)
        os.execv(str(binary), [str(binary)] + args)
    else:
        raise ValueError("commande d'intégration inconnue")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print("NEMB : " + str(error), file=sys.stderr)
        sys.exit(1)
