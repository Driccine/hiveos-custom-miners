#!/usr/bin/env python3
"""MinerOS foreground adapter for the instrumented Z0 binary."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time

import hiveos as h

UUID = re.compile(r"GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def gpu_uuids():
    # Explicit CUDA visibility by UUID establishes the engine's slot order.
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader"],
        text=True, capture_output=True, check=True, timeout=15)
    ids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not ids or len(ids) > 128 or len(set(ids)) != len(ids) or not all(UUID.fullmatch(x) for x in ids):
        raise ValueError("Invalid NVIDIA GPU UUID listing")
    return ids


def sample(line, ids, now=None):
    if "Z0_HIVE " not in line:
        return None
    try:
        s = json.loads(line.split("Z0_HIVE ", 1)[1])
        hs = s["hs"]
        if not isinstance(hs, list) or not hs or len(hs) > 128:
            return None
        if any(type(n) is not int or n < 0 for n in hs + [s[k] for k in ("ok", "bad", "ts", "up")]):
            return None
        if not -5 <= (time.time() if now is None else now) - s["ts"] <= 45:
            return None
        result = dict(hashrate=sum(hs), accepted=s["ok"], rejected=s["bad"])
        if len(hs) == len(ids):
            result["gpus"] = [dict(uuid=uid, hashrate=rate) for uid, rate in zip(ids, hs)]
        # Never distribute the aggregate share counts or guess a mapping.
        return result
    except (ValueError, KeyError, TypeError, OverflowError):
        return None


def publish(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=str(path.parent), delete=False) as f:
            tmp = Path(f.name)
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wallet", required=True, help="Registered z0w worker ID")
    parser.add_argument("--rig", required=True)
    parser.add_argument("--pool-site", default=h.POOL)
    parser.add_argument("--gpu-throttle-ms", type=int, default=2)
    parser.add_argument("--gpu-uuids", help="Optional comma-separated full NVIDIA UUIDs")
    args = parser.parse_args()
    if not re.fullmatch(r"z0w[a-z0-9]{12}", args.wallet):
        parser.error("Use a registered z0w worker ID")
    if not 0 <= args.gpu_throttle_ms <= 1000:
        parser.error("Throttle must be 0..1000 ms")
    path = Path(os.environ["MINEROS_STATS"])
    path.unlink(missing_ok=True)
    available = gpu_uuids()
    selected = args.gpu_uuids.split(",") if args.gpu_uuids else available
    if not selected or len(set(selected)) != len(selected) or not set(selected).issubset(available):
        parser.error("GPU selection contains unknown or duplicate UUID")
    flags = h.arguments(args.wallet, args.pool_site, "--engine cuda --gpu-throttle-ms %d" % args.gpu_throttle_ms, args.rig)
    h.verify_worker(args.wallet)
    host, cert, token = h.lane_info()
    flags += ["--pool", host, "--pool-cert-sha256", cert]
    h.tune_runtime()
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=",".join(selected), Z0_POOL_TOKEN=token)
    env.pop("Z0_ADDRESS", None)
    # Forward termination to the actual miner, remain in foreground.
    child = None
    stopping = False
    def stop(signum, _):
        nonlocal stopping
        stopping = True
        if child is not None and child.poll() is None:
            child.send_signal(signum)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        child = subprocess.Popen([str(h.DIR / "z0-miner")] + flags, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, errors="replace", bufsize=1)
        if stopping:
            child.terminate()
        for line in child.stdout:
            print(line, end="", flush=True)
            data = sample(line, selected)
            if data is not None:
                publish(path, data)
        return child.wait()
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        # Never emit child env or complete command contents.
        raise SystemExit("Z0 MinerOS: " + type(exc).__name__)
