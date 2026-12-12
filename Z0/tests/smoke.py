"""Offline checks for a clean extract of the HiveOS package. No mining or registration."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.error import HTTPError

dist = Path(sys.argv[1]).resolve()
fs = json.loads((Path(__file__).resolve().parents[1] / "Flight-Sheet-Z0.json").read_text())
cfg = fs["items"][0]["miner_config"]
spec = importlib.util.spec_from_file_location("z0_hiveos", dist / "hiveos.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
worker = "z0w" + "0" * 12  # synthetic value only, never registered or queried
assert cfg["install_url"].split("/")[-1] == "z0-miner-" + h.VERSION + ".tar.gz"
assert cfg["miner"] == "z0-miner" and cfg["algo"] == "qpow"
assert cfg["url"] == h.POOL
assert cfg["template"] == "%WAL%.%WORKER_NAME%"
assert cfg["user_config"] == "--engine wgpu"
assert h.arguments(worker, "", "", "rig") == ["--account", worker + ".rig", "--pool-site", h.POOL, "--engine", "wgpu"]
assert h.arguments(worker, h.POOL, "--devices 0,2 --engine cuda", "rig")[-4:] == ["--devices","0,2","--engine","cuda"]
for value in ["--engine cpu", "--engine auto", "--cpu-workers 2", "--account other", "--address z01",
              "--devices 0,0", "--engine cuda --engine wgpu", "--devices 1;false", "--gpu-batch 0",
              "--gpu-throttle-ms -1", "--engine", "--gpu-batch 4294967296"]:
    try:
        h.arguments(worker, "", value, "rig")
    except ValueError:
        continue
    raise AssertionError(value)
# Synthetic Bech32m vector with a valid checksum and the correct size, no valid private identity.
def address_fixture():
    check = 1
    for part in [3, 1, 0, 26, 16] + [0] * 2870:
        top = check >> 25
        check = (check & 33554431) * 32 ^ part
        for bit, gen in enumerate([996825010, 642813549, 513874426, 1027748829, 705979059]):
            if top & (1 << bit):
                check ^= gen
    check ^= 0x2bc830a3
    return "z01" + "q" * 2864 + "".join(h.BECH[check >> n & 31] for n in range(25, -1, -5))
address = address_fixture()
assert h.valid_address(address)
assert h.arguments(address, "", "", "rig")[:4] == ["--address",address,"--rig","rig"]
for bad in ["", "z0t1abc", "z01abc", "z0w123", worker + ".bad.rig", address[:20]+"p"+address[21:]]:
    try:
        h.arguments(bad, "", "", "rig")
    except ValueError:
        continue
    raise AssertionError("Invalid identity accepted")
for err in (HTTPError("", 404, "", {}, None), OSError("timeout"), None):
    with patch.object(h, "urlopen", side_effect=err, return_value=io.BytesIO(b'{"worker_id":"another"}')):
        try:
            h.verify_worker(worker)
        except ValueError:
            continue
        raise AssertionError("Unconfirmed worker accepted")
with patch.object(h, "urlopen", return_value=io.BytesIO(json.dumps({"worker_id":worker}).encode())):
    h.verify_worker(worker)

with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    pkg = root / "z0-miner"
    shutil.copytree(dist, pkg)
    conf = pkg / "args.json"
    log = root / "z0-miner.log"
    env = {"PATH":os.environ["PATH"], "CUSTOM_LOG_BASENAME":str(log.with_suffix("")),
           "CUSTOM_CONFIG_FILENAME":str(conf)}
    def shell(source, *params, ok=True):
        return sp.run(["bash","-c","set -eu\n" + source,"test"] + list(params), env=env, cwd=str(pkg),
                      check=ok, stdout=sp.PIPE, stderr=sp.PIPE, universal_newlines=True)
    def config(identity, pool=h.POOL, ok=True):
        # Wallet and config are deliberately NOT exported, as in HiveOS.
        return shell('source h-manifest.conf; CUSTOM_TEMPLATE="$1"; CUSTOM_URL="$2"; '
                     'CUSTOM_USER_CONFIG="--engine wgpu"; WORKER_NAME=rig2; source h-config.sh',
                     identity, pool, ok=ok)
    assert shell('source h-manifest.conf; echo "$CUSTOM_NAME $CUSTOM_VERSION"').stdout.strip() == "z0-miner "+h.VERSION
    config(worker)
    assert json.loads(conf.read_text())[-1] == "rig2"
    assert config(worker, "https://invalid.invalid", ok=False).returncode and not conf.exists()
    config(worker + ".rig01")
    with patch.object(h, "verify_worker") as check, patch.object(h.os, "execv") as start:
        h.run(conf)
        check.assert_called_once_with(worker)
        assert start.call_args[0][1][1:3] == ["--account",worker + ".rig01"]
    assert config("z01short", ok=False).returncode and not conf.exists()
    def metrics():
        return shell('source h-stats.sh; echo "$khs $stats"').stdout.strip()
    assert metrics() == "0 null"
    s = {"up":70, "hs":[3000000,5200000,0], "ok":7, "bad":1, "ts":int(time.time())}
    log.write_text("x" * 70000 + "\n[INFO z0_miner::miner::cli] Z0_HIVE " + json.dumps(s) + "\n")
    khs, stats = metrics().split(" ",1)
    result = json.loads(stats)
    assert float(khs)==8200 and result["hs"]==s["hs"] and result["ar"]==[7,1] and result["hs_units"]=="hs"
    s["ts"] -= 70
    log.write_text("Z0_HIVE " + json.dumps(s) + "\nreconnecting\n")
    assert metrics()=="0 null"
    log.write_text("Z0_HIVE {broken\n")
    assert metrics()=="0 null"
    # Check signal propagation and stdout piping using only a dummy executable in the copy.
    config(address)
    binary = pkg / "z0-miner"
    binary.write_text('#!/bin/bash\nset -eu\n[[ $1 == --address && $5 == --pool-site && $8 == wgpu ]]\necho "ready $$"\nexec sleep 20\n')
    binary.chmod(0o755)
    proc = sp.Popen([str(pkg/"h-run.sh")], env=env, cwd=work, stdout=sp.DEVNULL, stderr=sp.STDOUT)
    try:
        for i in range(100):
            if ("ready " + str(proc.pid)) in log.read_text() or proc.poll() is not None:
                break
            time.sleep(.05)
        assert ("ready " + str(proc.pid)) in log.read_text(), log.read_text()[:100]
        proc.terminate()
        assert proc.wait(timeout=3) == -signal.SIGTERM
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
print("Z0 offline integration checks passed")
