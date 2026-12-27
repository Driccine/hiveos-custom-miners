"""Use the same per-card checks as the flight sheet without starting GPU work."""
import os
from pathlib import Path
import runtime
import subprocess as sp
import sys
import tempfile

mode = sys.argv[1] if len(sys.argv) > 1 else ""
try:
    if mode == "auto":
        rig = runtime.auto_rig()
    elif mode:
        rig = int(mode)
    else:
        rig = 0  # Legacy --vm, first NVIDIA device only.
    if mode and (not 1 <= rig <= 255 or mode not in ("auto", str(rig))):
        sys.exit("Indiquer auto ou un numéro de rig de 1 à 255.")
    with tempfile.TemporaryDirectory() as data:
        env = {k:v for k,v in os.environ.items() if not k.startswith("ATHO_")}
        env.update(ATHO_DATA_DIR=data, ATHO_GPU_KERNEL_PATH=str(Path.cwd()/"bin/sha3_384.cl"))
        workers = runtime.workers_for(rig, env, Path(data), "127.0.0.1:19010")
        print("GPU OpenCL OK |",len(workers),"carte(s)")
    Path("../rig-id").write_text(str(rig))
except (OSError,ValueError,RuntimeError,sp.SubprocessError) as err:
    sys.exit("Diagnostic GPU impossible. " + str(err))
