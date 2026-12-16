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
import subprocess

VERSION = "1.0.0_hive.4"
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
    wallet, dot, suffix = template.strip().partition(".")
    if not wallet or wallet == "%WAL%":
        raise ValueError("Wallet missing. Set the registered z0w ID in HiveOS and use %WAL%")
    if wallet.lower().startswith("z01") and len(wallet) in (62, 69):
        raise ValueError("Short Z0 address. Register the full receive address on https://pool.z0.network/start and use the 15-character z0w ID in HiveOS")
    if dot and suffix not in ("", "%WORKER_NAME%"):
        if not re.fullmatch(r"[a-zA-Z0-9_ -]+", suffix):
            raise ValueError("Invalid rig suffix. Set the wallet template to %WAL% alone")
        rig = suffix
    if not rig or rig == "%WORKER_NAME%":
        rig = socket.gethostname()
    rig = re.sub(r"[^a-zA-Z0-9_-]+", "_", rig.strip())[:32]
    if not rig:
        raise ValueError("Empty rig name")
    if re.fullmatch(r"z0w[a-z0-9]{12}", wallet):
        payout = ["--account", wallet + "." + rig]
    elif valid_address(wallet):
        payout = ["--address", wallet, "--rig", rig]
    else:
        raise ValueError("Expected registered z0w... worker ID (15 chars) or full mainnet z01 address")
    # Accept only known Z0 aliases, even if HiveOS added a Stratum prefix.
    # Always discover the QUIC lane over the canonical HTTPS URL.
    site = pool.strip().lower().rstrip("/")
    if site and not re.fullmatch(r"(?:(?:https?|stratum\+(?:tcp|ssl))://)?(?:pool|mine)\.z0\.network(?::(?:443|7777|9933))?", site):
        raise ValueError("Use only https://pool.z0.network in Pool URL")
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
    opts.setdefault("--engine", "cuda")
    return payout + ["--pool-site", POOL] + [arg for pair in opts.items() for arg in pair]


def configure(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    # A rejected flight sheet must never restart the last payout identity.
    if path.exists():
        path.unlink()
    config = [os.getenv("CUSTOM_TEMPLATE", ""), os.getenv("CUSTOM_URL", ""),
              os.getenv("CUSTOM_USER_CONFIG", ""), os.getenv("RIG_NAME") or socket.gethostname()]
    args = arguments(*config)
    with tempfile.NamedTemporaryFile("w", dir=str(path.parent), delete=False) as tmp:
        json.dump(config, tmp)
    os.replace(tmp.name, str(path))
    print("Z0: args.json OK, engine " + args[args.index("--engine")+1] + ", official QPoW pool")


def request_json(endpoint):
    label = "worker" if endpoint.startswith("/api/miner/") else "config"
    # The official pool exposes JSON over HTTPS. Keep the system CA checks.
    try:
        result = subprocess.run(
            ["curl", "-q", "--silent", "--proto", "=https",
             "--connect-timeout", "6", "--max-time", "18",
             "--user-agent", "z0-miner/1.0.0 (HiveOS " + VERSION + ")",
             "--header", "Accept: application/json", "--write-out", "\n%{http_code}",
             POOL + endpoint], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=21)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("HTTPS " + label + ": curl unavailable or timeout") from exc
    if result.returncode:
        raise ValueError("HTTPS %s: curl error %d, check DNS, clock and CA certificates" %
                         (label, result.returncode))
    body, _, code = result.stdout.rpartition(b"\n")
    if code == b"404" and label == "worker":
        raise ValueError("Unknown worker ID. Register on https://pool.z0.network/start")
    if code != b"200":
        status = code.decode("ascii") if code.isdigit() else "unknown"
        raise ValueError("HTTPS %s: HTTP %s from pool.z0.network" % (label, status))
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise ValueError("HTTPS %s: invalid JSON from pool" % label) from exc
    if not isinstance(data, dict):
        raise ValueError("Invalid API response for " + label)
    return data


def lane_info():
    cfg = request_json("/api/config")
    lanes = cfg.get("lanes")
    if not isinstance(lanes, list) or not isinstance(cfg.get("pool"), dict) or cfg["pool"].get("network") != "z0-main":
        raise ValueError("Mainnet configuration unavailable")
    lane = next((x for x in lanes if isinstance(x, dict) and x.get("algo") == "qpow"), {})
    host, port, cert, token = (lane.get(k) for k in ("host", "port", "cert_sha256", "token"))
    if (host not in ("mine.z0.network", "pool.z0.network") or type(port) is not int or
            not 1 <= port <= 65535 or not isinstance(cert, str) or not re.fullmatch("[0-9a-fA-F]{64}", cert)
            or not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,512}", token)):
        raise ValueError("Mainnet QPoW connection details invalid or missing")
    address = "%s:%d" % (host, port)
    print("Z0: HTTPS config OK, QPoW endpoint %s (QUIC/UDP)" % address, flush=True)
    return address, cert, token


def verify_worker(worker):
    if not re.fullmatch(r"z0w[a-z0-9]{12}", worker):
        raise ValueError("Worker ID format invalid")
    data = request_json("/api/miner/" + worker)
    if data.get("worker_id") != worker:
        raise ValueError("Pool did not confirm worker ID")
    print("Z0: registered worker confirmed, check payout on https://pool.z0.network/miner", flush=True)


def config_args(path):
    if not path.is_file():
        raise ValueError("args.json missing, check the Z0 configuration log")
    config = json.loads(path.read_text())
    if not isinstance(config, list) or len(config) != 4 or not all(isinstance(s, str) for s in config):
        raise ValueError("Regenerate config from the flight sheet")
    args = arguments(*config)
    print("Z0: engine " + args[args.index("--engine")+1] + ", GPU only", flush=True)
    return args


def check(path):
    # Diagnose configuration and the public API separately, even if one fails.
    error = False
    try:
        args = config_args(path)
        if args[0] == "--account":
            verify_worker(args[1].split(".")[0])
    except (OSError, ValueError) as exc:
        print("Z0:", exc, flush=True)
        error = True
    lane_info()
    print("Z0: diagnostic only. No QUIC connection or share submitted.")
    if error:
        sys.exit(1)


def tune_runtime():
    # Keep one GPU worker per card. Limit only the asynchronous network runtime
    # on small rigs; never restrict GPU threads or change their scheduling policy.
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    if cpus <= 4:
        os.environ["TOKIO_WORKER_THREADS"] = "1"
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    os.environ["WGPU_BACKEND"] = "vulkan"
    os.environ["RUST_LOG_STYLE"] = "never"
    os.environ["RUST_LOG"] = "info,cuda_engine=warn,gpu_engine=warn"


def run(path):
    tune_runtime()
    args = config_args(path)
    os.environ.pop("Z0_ADDRESS", None)
    os.environ.pop("Z0_POOL_TOKEN", None)
    if args[0] == "--account":
        verify_worker(args[1].split(".")[0])
        hostport, cert, token = lane_info()
        # The official CLI reads the token via env. No duplicate config request,
        # no token in process arguments, files or diagnostic output.
        args.extend(["--pool", hostport, "--pool-cert-sha256", cert])
        os.environ["Z0_POOL_TOKEN"] = token
    binary = str(DIR / "z0-miner")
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
        elif action == "check":
            check(Path(filename))
        elif action == "pool":
            lane_info()
        elif action == "run":
            run(Path(filename))
        else:
            sys.exit("Unknown Z0 action")
    except (ValueError, OSError) as exc:
        sys.exit("Z0: " + str(exc))
