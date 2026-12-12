#!/usr/bin/env bash
# Read-only diagnostic. No wallet access, registration, mining or driver changes.
set -euo pipefail
cd "$(dirname "$0")"
getconf GNU_LIBC_VERSION
sha256sum -c z0-miner.sha256
./z0-miner --version
if command -v nvidia-smi >/dev/null; then
    nvidia-smi --query-gpu=index,name,driver_version,pci.bus_id --format=csv || true
fi
export WGPU_BACKEND=vulkan CUDA_DEVICE_ORDER=PCI_BUS_ID
./z0-miner devices
python3 - <<'PY'
import json
from urllib.request import urlopen
with urlopen("https://pool.z0.network/api/config", timeout=15) as response:
    config = json.load(response)
lane = next((r for r in config["lanes"] if r["algo"] == "qpow"), {})
if config["pool"]["network"] != "z0-main" or not all(lane.get(v) for v in ("host", "port", "cert_sha256", "token")):
    raise SystemExit("Mainnet QPoW configuration unavailable")
print("Pool HTTPS OK. QPoW target %s:%s (QUIC/UDP not tested)" % (lane["host"], lane["port"]))
PY
