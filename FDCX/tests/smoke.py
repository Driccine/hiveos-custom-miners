"""Exercise the actual Hive hooks with shell-local settings and an isolated API fixture."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

package = Path(sys.argv[1]).resolve()

# Valid mainnet Bech32 address encoding a zero witness program, used only in this offline test.
alphabet = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
prefix = [3, 3, 3, 3, 0, 6, 4, 3, 24]
checksum = 1
for value in prefix + [0] * (33 + 6):
    top = checksum >> 25
    checksum = ((checksum & 0x1ffffff) << 5) ^ value
    for bit, gen in enumerate([0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]):
        if top >> bit & 1:
            checksum ^= gen
checksum ^= 1
user = "fdcx1" + "q" * 33 + "".join(alphabet[(checksum >> (5*i)) & 31] for i in reversed(range(6))) + ".RingGPU03"

def shell(script, *args, check=True):
    return subprocess.run(["bash", "-c", script, "bash", *map(str, args)], cwd=str(stage),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check, text=True)


with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
    stage = Path(tmp) / "pkg"
    shutil.copytree(package, stage)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(4)
    port = listener.getsockname()[1]
    config = Path(tmp) / "cfg.json"
    write = 'CUSTOM_CONFIG_FILENAME="$1"; CUSTOM_TEMPLATE="$2"; CUSTOM_URL="$3"; CUSTOM_API_PORT="$4"; CUSTOM_USER_CONFIG="--cl-devices 0 2"; source ./h-config.sh'
    shell(write, config, user, "stratum+tcp://pool.feardc.net:3330", port)
    original = config.read_bytes()
    for bad in ["qbq1wrong", user.replace("fdcx1q", "fdcx1p", 1), "%WAL%.%WORKER_NAME%"]:
        assert shell(write, config, bad, "pool.feardc.net:3330", port, check=False).returncode
        assert config.read_bytes() == original
    # Observe the real runner's argv without opening a connection to a remote pool.
    recorder = stage / "fdcxminer"
    recorder.write_text('#!/usr/bin/env python3\nimport sys,json\nprint(json.dumps(sys.argv[1:]))\n')
    recorder.chmod(0o755)
    details = shell('export CUSTOM_CONFIG_FILENAME="$1" CUSTOM_LOG_BASENAME="$2"; ./h-run.sh',
                    config, Path(tmp)/"miner").stdout
    argv = json.loads(details)
    assert argv == ["-G", "--HWMON", "2", "--api-bind", "127.0.0.1:-" + str(port),
                    "-P", "stratum+tcp://"+user+"@pool.feardc.net:3330", "--cl-devices", "0", "2"]
    devices = [{"hardware": {"pci": pci, "sensors": [59, 41, 101]}, "mining": {"hashrate": rate}}
               for pci,rate in [("0c:00.0", "0x1e8480"), ("09:00.0", "0xf4240")]]
    payload = {"host": {"runtime": 60, "version": "0.20.1"}, "devices": devices,
               "mining": {"shares": [7, 1, 0, 22]}}
    def serve():
        with listener.accept()[0] as conn, conn.makefile("rb") as stream:
            assert json.loads(stream.readline())["method"] == "miner_getstatdetail"
            conn.sendall((json.dumps({"result":payload, "id":1})+"\n").encode())
    bg = threading.Thread(target=serve)
    bg.start()
    get = 'CUSTOM_CONFIG_FILENAME="$1"; source ./h-stats.sh; echo "$khs $stats"'
    khs, raw = shell(get, config).stdout.split(maxsplit=1)
    bg.join()
    stats = json.loads(raw)
    assert float(khs) == 3000 and stats["hs"] == [2000000, 1000000] and stats["hs_units"] == "hs"
    assert stats["bus_numbers"] == [12, 9] and stats["ar"] == [7,1,0] and stats["uptime"] == 60
    listener.close()
    assert shell(get, config).stdout.strip() == "0 null"
print("HiveOS config, runner, multi-GPU stats, shares, PCI and unavailable API: OK")
