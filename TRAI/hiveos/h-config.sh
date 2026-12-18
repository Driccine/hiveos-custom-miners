#!/usr/bin/env bash
# Based on Tenrai's Apache-2.0 HiveOS integration (pinned upstream in TRAI/build.sh).
(
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
. "$here/h-manifest.conf"
# HiveOS might source these variables without exporting them.
CUSTOM_TEMPLATE="${CUSTOM_TEMPLATE:-}" WORKER_NAME="${WORKER_NAME:-rig}" \
CUSTOM_URL="${CUSTOM_URL:-}" CUSTOM_PASS="${CUSTOM_PASS:-}" \
CUSTOM_USER_CONFIG="${CUSTOM_USER_CONFIG:-}" \
TRAI_CONFIG_FILENAME="${TRAI_CONFIG_FILENAME:-$here/config.json}" \
python3 - <<'PY'
import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

def configure():
    template = os.environ["CUSTOM_TEMPLATE"].strip()
    address, separator, worker = template.partition(".")
    # Structural check only: the upstream binary validates the complete address.
    if not re.fullmatch(r"trai1[023456789acdefghjklmnpqrstuvwxyz]+", address):
        raise ValueError("CUSTOM_TEMPLATE must start with a mainnet TRAI address")
    worker = worker if separator else os.environ["WORKER_NAME"]
    worker = re.sub(r"[^A-Za-z0-9._-]", "_", worker)[:32] or "rig"
    urls = shlex.split(os.environ["CUSTOM_URL"])
    if not urls:
        raise ValueError("CUSTOM_URL is empty; provide a Tenrai TLS pool URL")
    for url in urls:
        p = urlsplit(url)
        if (p.scheme not in {"stratum+tls", "stratum2+tls", "stratum+ssl"}
                or not p.hostname or p.username or p.password or p.query or p.fragment
                or p.path not in ("", "/") or p.port == 0):
            raise ValueError("pool URL must be a TLS stratum endpoint, without credentials")
    config = {
        "mining-address": address, "worker": worker,
        "password": os.environ["CUSTOM_PASS"], "stratum": urls, "pool": True,
    }
    # Allow only GPU tuning/logging controls; no payout, protocol, CPU, API or
    # shell-command overrides. The parser does not run shell expansion.
    switches = {"--no-autotune", "--no-tenq-prefetch", "--debug"}
    positive_int = {"--intensity", "-i", "--devices", "-g"}
    ranges = {"--gpu-duty-cycle": (1, 100), "--temp-limit": (1, 120),
              "--report-interval": (5, 3600)}
    aliases = {"-i": "intensity", "-g": "devices"}
    args = iter(shlex.split(os.environ["CUSTOM_USER_CONFIG"]))
    for token in args:
        option, sep, value = token.partition("=")
        if token in {"--gpu-only", "--no-fallback", "--pool"}:
            continue  # enforced by launcher/config
        if token in switches:
            config[token[2:]] = True
        elif option == "--backend":
            if (value if sep else next(args, "")) != "cuda":
                raise ValueError("only the CUDA backend is supported")
        elif option in positive_int:
            value = value if sep else next(args, "")
            if not re.fullmatch(r"[0-9]+(?:,[0-9]+)*", value):
                raise ValueError(f"{option} expects a comma-separated numeric list")
            numbers = [int(v) for v in value.split(",")]
            key = aliases.get(option, option[2:])
            lower = 1 if key == "intensity" else 0
            if any(not lower <= n <= 0xffffffff for n in numbers):
                raise ValueError(f"{option} has an invalid value")
            config[key] = numbers
        elif option in ranges:
            value = value if sep else next(args, "")
            low, high = ranges[option]
            if not re.fullmatch(r"[0-9]+", value) or not low <= int(value) <= high:
                raise ValueError(f"{option} requires {low}..{high}")
            config[option[2:]] = int(value)
        else:
            raise ValueError(f"unsupported custom argument: {option}")
    target = Path(os.environ["TRAI_CONFIG_FILENAME"])
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".tenrai-", dir=target.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

try:
    configure()
except (ValueError, OSError) as exc:
    print(f"TRAI config error: {exc}", file=sys.stderr)
    sys.exit(1)
PY
)
