#!/usr/bin/env python3
"""HiveOS configuration and statistics; compatible with system Python 3.6+."""
import argparse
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
import time
from urllib.parse import urlsplit

DEFAULT_POOL = "https://shbeebpool.com/coin"
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def atomic_json(path, data, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=str(path.parent), delete=False,
                                         encoding="utf-8") as handle:
            temporary = handle.name
            json.dump(data, handle, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
        os.chmod(temporary, mode)
        os.replace(temporary, str(path))
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def polymod(values):
    checksum = 1
    generators = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    for value in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for bit, generator in enumerate(generators):
            if (top >> bit) & 1:
                checksum ^= generator
    return checksum


def valid_address(address):
    """Check mainnet witness or Base58Check address, including its checksum.

    Mainnet shb HRP and Base58 versions 63/125 come from the pinned upstream
    src/kernel/chainparams.cpp. No seed, private key or wallet file is accepted.
    """
    if not isinstance(address, str) or not 14 <= len(address) <= 90:
        return False
    if address.lower().startswith("shb1"):
        if address != address.lower() and address != address.upper():
            return False
        value = address.lower()
        try:
            data = [BECH32.index(character) for character in value[4:]]
        except ValueError:
            return False
        if len(data) < 7 or data[0] > 16:
            return False
        expanded = [ord(c) >> 5 for c in "shb"] + [0] + [ord(c) & 31 for c in "shb"]
        expected = 1 if data[0] == 0 else 0x2BC830A3
        if polymod(expanded + data) != expected:
            return False
        accumulator, bits, program = 0, 0, []
        for item in data[1:-6]:
            accumulator = ((accumulator << 5) | item) & 0xFFF
            bits += 5
            while bits >= 8:
                bits -= 8
                program.append((accumulator >> bits) & 255)
        if bits >= 5 or ((accumulator << (8 - bits)) & 255):
            return False
        return 2 <= len(program) <= 40 and (data[0] != 0 or len(program) in (20, 32))
    if not 26 <= len(address) <= 35:
        return False
    try:
        value = 0
        for character in address:
            value = value * 58 + BASE58.index(character)
        decoded = value.to_bytes((value.bit_length() + 7) // 8, "big")
        decoded = b"\x00" * (len(address) - len(address.lstrip("1"))) + decoded
        return (len(decoded) == 25 and decoded[0] in (63, 125) and
                hashlib.sha256(hashlib.sha256(decoded[:-4]).digest()).digest()[:4] == decoded[-4:])
    except (ValueError, OverflowError):
        return False


class ConfigParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Extra config: " + message)


def configuration(template, pool, password, extra, rig):
    address, separator, worker = template.strip().partition(".")
    if not valid_address(address):
        raise ValueError("Set a valid SHBC mainnet receiving address (shb1..., S... or s...) in the wallet field.")
    # Uppercase Bech32 is valid, but the upstream pool requires the lowercase form.
    if address.lower().startswith("shb1"):
        address = address.lower()
    if not separator or not worker or worker == "%WORKER_NAME%":
        worker = rig.strip() or socket.gethostname().split(".")[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", worker):
        raise ValueError("Worker name must contain 1-32 letters, digits, underscores or hyphens.")
    pool = pool.strip() or DEFAULT_POOL
    try:
        url = urlsplit(pool)
        port = url.port
    except ValueError:
        raise ValueError("Invalid pool URL; use " + DEFAULT_POOL)
    if (url.scheme != "https" or not url.hostname or url.username is not None or
            url.password is not None or url.query or url.fragment or
            any(c.isspace() for c in pool) or "\\" in pool or
            (port is not None and not 1 <= port <= 65535)):
        raise ValueError("This miner uses the HTTPS pool API, not Stratum. Pool URL: " + DEFAULT_POOL)
    mode = password.strip() or "public"
    if mode == "x":
        mode = "public"
    if mode not in ("public", "solo"):
        raise ValueError("Pass must be public (shared rewards) or solo; leave empty for public.")
    parser = ConfigParser(allow_abbrev=False, add_help=False)
    parser.add_argument("--gpus", default="all")
    parser.add_argument("--batch", type=int, default=4096)
    parser.add_argument("--cpu-pause-ms", type=int, default=1)
    parser.add_argument("--report-every", type=int, default=15)
    parser.add_argument("--startup-timeout", type=int, default=180)
    parser.add_argument("--stall-timeout", type=int, default=180)
    parser.add_argument("--mode", choices=("public", "solo"))
    parser.add_argument("--device", choices=("cuda",), default="cuda")
    options = parser.parse_args(shlex.split(extra))
    devices = None
    if options.gpus != "all":
        if not re.fullmatch(r"[0-9]{1,3}(,[0-9]{1,3})*", options.gpus):
            raise ValueError("Use --gpus all or physical NVIDIA indices, for example --gpus 0,2,5.")
        devices = [int(item) for item in options.gpus.split(",")]
        if len(set(devices)) != len(devices):
            raise ValueError("Each GPU index must appear once.")
    if not 4 <= options.batch <= 65536 or options.batch % 4:
        raise ValueError("Batch must be a multiple of 4 between 4 and 65536; default 4096.")
    if not 0 <= options.cpu_pause_ms <= 20:
        raise ValueError("--cpu-pause-ms must be an integer from 0 to 20; default 1.")
    if not 5 <= options.report_every <= 60:
        raise ValueError("--report-every must be between 5 and 60 seconds.")
    if (not 60 <= options.startup_timeout <= 900 or
            not max(60, options.report_every * 3) <= options.stall_timeout <= 900):
        raise ValueError("Timeouts must be 60-900 seconds; stall timeout must allow at least three reports.")
    return dict(schema=1, address=address, worker=worker, pool=pool.rstrip("/"),
                mode=options.mode or mode, gpus=devices, batch=options.batch,
                cpu_pause_ms=options.cpu_pause_ms,
                report_every=options.report_every, startup_timeout=options.startup_timeout,
                stall_timeout=options.stall_timeout)


def configure(path):
    path = Path(path)
    # On a rejected flight-sheet update, never leave the old payout address active.
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    config = configuration(os.getenv("CUSTOM_TEMPLATE", ""), os.getenv("CUSTOM_URL", ""),
                           os.getenv("CUSTOM_PASS", ""), os.getenv("CUSTOM_USER_CONFIG", ""),
                           os.getenv("WORKER_NAME", "") or os.getenv("RIG_NAME", ""))
    atomic_json(path, config)
    print("SHBC: configuration saved; HTTPS pool, {} mode, worker {}.".format(config["mode"], config["worker"]))


def load_config(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("Unknown configuration format; reapply the flight sheet.")
    for key in ("address", "worker", "pool", "mode"):
        if not isinstance(data.get(key), str):
            raise ValueError("Missing or invalid configuration field: " + key)
    extra = []
    for key in ("batch", "report_every", "startup_timeout", "stall_timeout"):
        value = data.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError("Invalid configuration field: " + key)
        extra.extend(("--" + key.replace("_", "-"), str(value)))
    cpu_pause_ms = data.get("cpu_pause_ms", 1)  # Existing v0.1.0_hive.1 flight sheets remain valid.
    if not isinstance(cpu_pause_ms, int) or isinstance(cpu_pause_ms, bool):
        raise ValueError("Invalid configuration field: cpu_pause_ms")
    extra.extend(("--cpu-pause-ms", str(cpu_pause_ms)))
    gpus = data.get("gpus")
    if gpus is not None:
        if (not isinstance(gpus, list) or not gpus or
                any(not isinstance(i, int) or isinstance(i, bool) or i < 0 or i > 999 for i in gpus)):
            raise ValueError("Invalid GPU selection; reapply the flight sheet.")
        extra.extend(("--gpus", ",".join(str(i) for i in gpus)))
    return configuration(data["address"] + "." + data["worker"], data["pool"], data["mode"],
                         " ".join(extra), "")


def numeric(value):
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def pci_identity(value):
    match = re.fullmatch(r"(?:(?P<domain>[0-9A-Fa-f]{4,8}):)?(?P<bus>[0-9A-Fa-f]{2}):(?P<device>[0-9A-Fa-f]{2})(?:\.(?P<function>[0-7]))?", str(value).strip())
    if not match:
        raise ValueError("Invalid PCI address")
    return (int(match.group("domain") or "0", 16), int(match.group("bus"), 16),
            int(match.group("device"), 16), int(match.group("function") or "0"))


def stats(state_dir, version, now=None, gpu_stats_path=None):
    now = time.time() if now is None else now
    state_dir = Path(state_dir)
    manifest = read_json(state_dir / "manifest.json")
    devices = manifest.get("gpus")
    if not isinstance(devices, list) or not devices:
        return "0 null"
    started = numeric(manifest.get("started"))
    heartbeat = numeric(manifest.get("heartbeat"))
    if started is None or heartbeat is None or started > now + 5:
        return "0 null"
    try:
        devices = sorted(devices, key=lambda row: row["index"])
        if (any(not isinstance(row.get("index"), int) or row["index"] < 0 for row in devices) or
                len({row["index"] for row in devices}) != len(devices)):
            return "0 null"
        buses = [pci_identity(row["pci"])[1] for row in devices]
    except (TypeError, ValueError, KeyError):
        return "0 null"
    active = manifest.get("status") in ("starting", "running") and -5 <= now - heartbeat <= 45
    report_every = numeric(manifest.get("report_every")) or 15
    fresh_for = max(60, min(180, report_every * 3))
    rates, accepted, rejected = [], [], []
    for gpu, bus in zip(devices, buses):
        raw = read_json(state_dir / ("gpu{}.json".format(gpu["index"])))
        updated = numeric(raw.get("updated"))
        rate = numeric(raw.get("hashrate"))
        current = (updated is not None and updated >= math.floor(started) and updated <= now + 5 and
                   raw.get("bus") in (None, bus))
        fresh = current and now - updated <= fresh_for and active
        rates.append(round(rate, 3) if fresh and rate is not None else 0)
        accepted.append(int(numeric(raw.get("shares")) or 0) if current else 0)
        rejected.append(int(numeric(raw.get("rejected")) or 0) if current else 0)
    output = dict(hs=rates, hs_units="hs", bus_numbers=buses, algo="shbeebhash", ver=version,
                  uptime=max(0, int((now if active else min(now, heartbeat)) - started)),
                  ar=[sum(accepted), sum(rejected)])
    # Prefer HiveOS telemetry by complete PCI address when a fresh file exists.
    hive = {}
    gpu_stats_path = gpu_stats_path or os.getenv("GPU_STATS_JSON", "/run/hive/gpu-stats.json")
    try:
        path = Path(gpu_stats_path)
        if -5 <= now - path.stat().st_mtime <= 60:
            raw = read_json(path)
            for index, busid in enumerate(raw.get("busids", [])):
                try:
                    key = pci_identity(busid)
                except ValueError:
                    continue
                hive[key] = {}
                for field in ("temp", "fan", "power"):
                    values = raw.get(field, [])
                    if isinstance(values, list) and index < len(values):
                        hive[key][field] = numeric(values[index])
    except OSError:
        pass
    telemetry_at = numeric(manifest.get("telemetry_at"))
    telemetry_fresh = telemetry_at is not None and -5 <= now - telemetry_at <= 45
    for field in ("temp", "fan", "power"):
        values = []
        for gpu in devices:
            item = hive.get(pci_identity(gpu["pci"]), {}).get(field)
            if item is None and telemetry_fresh:
                item = numeric(gpu.get(field))
            values.append(item)
        if any(value is not None for value in values):
            output[field] = values
    return "{:.6f} {}".format(sum(rates) / 1000, json.dumps(output, separators=(",", ":"), allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    config = commands.add_parser("config")
    config.add_argument("path")
    telemetry = commands.add_parser("stats")
    telemetry.add_argument("state_dir")
    telemetry.add_argument("version")
    args = parser.parse_args()
    if args.command == "config":
        configure(args.path)
    elif args.command == "stats":
        try:
            print(stats(args.state_dir, args.version))
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            print("0 null")
    else:
        parser.error("Choose config or stats")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit("SHBC: " + str(error))
