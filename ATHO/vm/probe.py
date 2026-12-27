"""Run in the unpacked miner directory without starting any GPU work."""
import os
from pathlib import Path
import runtime
import subprocess as sp
import sys
import tempfile

with tempfile.TemporaryDirectory() as data:
    env = {k:v for k,v in os.environ.items() if not k.startswith("ATHO_")}
    env.update(ATHO_DATA_DIR=data, ATHO_GPU_KERNEL_PATH=str(Path.cwd()/"bin/sha3_384.cl"))
    try:
        result = sp.run(["./bin/atho-mine","--network","mainnet","--backend","gpu",
                         "--cores","1","--probe-gpu"],env=env,capture_output=True,text=True,timeout=25)
    except (OSError,sp.TimeoutExpired) as err:
        sys.exit("Impossible de tester le binaire OpenCL. " + str(err))
    if result.returncode:
        sys.exit("Échec du diagnostic OpenCL. " + result.stderr[:300])
    fields = dict(line.split("=",1) for line in result.stdout.splitlines() if "=" in line)
    if not runtime.supported_gpu(fields):
        sys.exit("Premier GPU NVIDIA OpenCL indisponible. " + fields.get("gpu_unavailable_reason","Vérifier clinfo."))
    print("GPU OpenCL OK |",fields.get("gpu_device_name","NVIDIA"))
