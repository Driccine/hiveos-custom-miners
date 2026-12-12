"""HiveOS glue for the instrumented Z0 miner. Only the official pool is supported."""
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

VERSION = "1.0.0_hive.2"
POOL = "https://pool.z0.network"
DIR = Path(__file__).resolve().parent
BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def valid_address(address):
    # z0-address v1 mainnet, 1789-byte capability plus version and Bech32m.
    if len(address) != 2873 or not address.startswith("z01"):
        return False
    checksum = 1
    generators = (0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
    for value in [3, 1, 0, 26, 16] + [BECH.find(c) for c in address[3:]]:
        if value < 0:
            return False
        high = checksum >> 25
        checksum = ((checksum & 0x1ffffff) << 5) ^ value
        for bit, gen in enumerate(generators):
            if high & (1 << bit):
                checksum ^= gen
    return checksum == 0x2bc830a3


def arguments(template, pool, extra, rig):
    if pool.strip().rstrip("/") not in ("", POOL):
        raise ValueError("Pool URL must be https://pool.z0.network (automatic QUIC discovery)")
    wallet, dot, suffix = template.strip().partition(".")
    if dot:
        rig = suffix
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", rig):
        raise ValueError("Rig name must contain 1-32 letters, digits, _ or -")
    if re.fullmatch(r"z0w[a-z0-9]{12}", wallet):
        payout = ["--account", wallet + "." + rig]
    elif valid_address(wallet):
        payout = ["--address", wallet, "--rig", rig]
    else:
        raise ValueError("Expected registered z0w... worker ID (15 chars) or full mainnet z01 address")
    tokens = shlex.split(extra)
    if len(tokens) % 2:
        raise ValueError("Use option/value pairs, e.g. --engine wgpu --devices 0,1")
    opts = {}
    for key, value in zip(tokens[::2], tokens[1::2]):
        if key in opts:
            raise ValueError("Duplicate GPU option")
        if key == "--engine":
            if value not in ("wgpu", "cuda"):
                raise ValueError("Choose wgpu or cuda, no CPU fallback")
        elif key == "--devices":
            ids = value.split(",")
            if not all(re.fullmatch(r"0|[1-9][0-9]{0,2}", n) for n in ids) or len(set(ids)) != len(ids):
                raise ValueError("Invalid GPU list, e.g. --devices 0,1")
        elif key in ("--gpu-batch", "--gpu-throttle-ms"):
            if not re.fullmatch("[0-9]{1,10}", value) or int(value) > 4294967295:
                raise ValueError("Invalid number for " + key)
            if key == "--gpu-batch" and int(value) == 0:
                raise ValueError("Empty GPU batch")
        else:
            raise ValueError("Unsupported option. Use --engine, --devices, --gpu-batch or --gpu-throttle-ms")
        opts[key] = value
    opts.setdefault("--engine", "wgpu")
    return payout + ["--pool-site", POOL] + [arg for pair in opts.items() for arg in pair]


def configure(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    # A rejected flight sheet must never restart the last payout identity.
    if path.exists():
        path.unlink()
    config = [os.getenv("CUSTOM_TEMPLATE", ""), os.getenv("CUSTOM_URL", ""),
              os.getenv("CUSTOM_USER_CONFIG", ""), os.getenv("RIG_NAME") or socket.gethostname()]
    arguments(*config)
    with tempfile.NamedTemporaryFile("w", dir=str(path.parent), delete=False) as tmp:
        json.dump(config, tmp)
    os.replace(tmp.name, str(path))


def verify_worker(worker):
    # The mining port can accept work for an unregistered ID without paying.
    try:
        with urlopen(POOL + "/api/miner/" + worker, timeout=15) as response:
            data = json.load(response)
    except HTTPError as exc:
        if exc.code == 404:
            raise ValueError("Unknown worker ID. Register on https://pool.z0.network/start") from exc
        raise ValueError("Pool worker lookup failed (HTTP %d), retry later" % exc.code) from exc
    except (OSError, URLError, ValueError) as exc:
        raise ValueError("Cannot verify worker ID over HTTPS, check pool, clock and DNS") from exc
    if not isinstance(data, dict) or data.get("worker_id") != worker:
        raise ValueError("Pool did not confirm worker ID")
    print("Z0: registered worker confirmed, check payout on https://pool.z0.network/miner", flush=True)


def run(path):
    config = json.loads(path.read_text())
    if not isinstance(config, list) or len(config) != 4 or not all(isinstance(s, str) for s in config):
        raise ValueError("Regenerate config from the flight sheet")
    args = arguments(*config)
    if args[0] == "--account":
        verify_worker(args[1].split(".")[0])
    binary = str(DIR / "z0-miner")
    os.environ.pop("Z0_ADDRESS", None)
    os.environ.pop("Z0_POOL_TOKEN", None)
    os.execv(binary, [binary] + args)


def stats(log):
    try:
        with log.open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 65536))
            lines = stream.read().splitlines()
        for line in reversed(lines):
            if b"Z0_HIVE " not in line:
                continue
            sample = json.loads(line.split(b"Z0_HIVE ", 1)[1].decode("utf8"))
            hs = sample["hs"]
            if not isinstance(hs, list) or not hs:
                break
            if any(type(n) is not int or n < 0 for n in hs + [sample[k] for k in ("ok", "bad", "ts", "up")]):
                break
            if not -5 <= time.time() - sample["ts"] <= 45:
                break
            metrics = {"hs": hs, "hs_units": "hs", "ar": [sample["ok"], sample["bad"]],
                       "uptime": sample["up"], "algo": "qpow", "ver": VERSION}
            return str(sum(hs) / 1000.0) + " " + json.dumps(metrics, separators=(",", ":"))
    except (OSError, TypeError, KeyError, ValueError, OverflowError):
        pass
    return "0 null"


if __name__ == "__main__":
    action, filename = sys.argv[1:3]
    try:
        if action == "stats":
            print(stats(Path(filename)))
        elif action == "config":
            configure(Path(filename))
        elif action == "run":
            run(Path(filename))
        else:
            sys.exit("Unknown Z0 action")
    except (ValueError, OSError) as exc:
        sys.exit("Z0: " + str(exc))
