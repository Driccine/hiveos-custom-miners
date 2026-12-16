"""Offline checks for a clean extract of the HiveOS package. No mining or registration."""
import importlib.util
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
assert cfg["template"] == "%WAL%"
assert cfg["user_config"] == "--engine cuda --gpu-throttle-ms 2"
assert h.arguments(worker, "", "", "rig") == ["--account", worker + ".rig", "--pool-site", h.POOL, "--engine", "cuda"]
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
assert h.arguments(worker+".%WORKER_NAME%", "stratum+tcp://pool.z0.network:7777", "", "Ring_GPU_01")[1] == worker+".Ring_GPU_01"
assert h.arguments(worker, "https://pool.z0.network/", "--engine wgpu", "test rig")[1] == worker + ".test_rig"
assert h.arguments(worker, "https://pool.z0.network/", "--engine wgpu", "test rig")[-1] == "wgpu"
for url in ("http://other.invalid", "https://pool.z0.network.invalid", "https://pool.z0.network@evil.invalid"):
    try:
        h.arguments(worker, url, "", "test")
    except ValueError:
        continue
    raise AssertionError("Foreign pool accepted")

# Simulated API, including the HTTP 403 seen by the former urllib diagnostic.
def response(data, status=200, code=0):
    return sp.CompletedProcess([],code,json.dumps(data).encode()+b"\n"+str(status).encode())

lane = dict(algo="qpow",host="mine.z0.network",port=7777,cert_sha256="b"*64,token="test-only")
valid = dict(pool=dict(network="z0-main"), lanes=[lane])
for reply in (response({}, 404),response({},403),response({},429),response({},0,6),response({"worker_id":"another"})):
    with patch.object(h.subprocess, "run", return_value=reply):
        try:
            h.verify_worker(worker)
        except ValueError as exc:
            assert worker not in str(exc)
            continue
        raise AssertionError("Unconfirmed worker accepted")
for data in (dict(valid, pool=dict(network="z0-dev")), dict(valid,lanes=[]), {},
             dict(valid,lanes=[dict(lane,host="unrelated.invalid")]),
             dict(valid,lanes=[dict(lane,cert_sha256="bad")])):
    with patch.object(h.subprocess,"run", return_value=response(data)):
        try:
            h.lane_info()
        except ValueError:
            continue
        raise AssertionError("Invalid lane accepted")
with patch.object(h.subprocess, "run", return_value=response({"worker_id":worker})) as curl:
    h.verify_worker(worker)
    cmd = curl.call_args[0][0]
    assert cmd[-1] == h.POOL + "/api/miner/" + worker and "--insecure" not in cmd and "-k" not in cmd
    assert "--user-agent" in cmd and "Accept: application/json" in cmd
with patch.object(h.subprocess, "run", return_value=response(valid)):
    assert h.lane_info() == ("mine.z0.network:7777",lane["cert_sha256"],lane["token"])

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
                     'CUSTOM_USER_CONFIG="--engine cuda"; WORKER_NAME=rig2; source h-config.sh',
                     identity, pool, ok=ok)
    assert shell('source h-manifest.conf; echo "$CUSTOM_NAME $CUSTOM_VERSION"').stdout.strip() == "z0-miner "+h.VERSION
    config(worker)
    assert json.loads(conf.read_text())[-1] == "rig2"
    assert config(worker, "https://invalid.invalid", ok=False).returncode and not conf.exists()
    config(worker + ".rig01")
    with patch.object(h, "verify_worker") as check, patch.object(h.os, "execv") as start, \
            patch.dict(os.environ, {"Z0_ADDRESS":"stale","Z0_POOL_TOKEN":"stale"}), \
            patch.object(h.subprocess, "run", return_value=response(valid)):
        h.run(conf)
        check.assert_called_once_with(worker)
        assert start.call_args[0][1][1:3] == ["--account",worker + ".rig01"]
        argv = start.call_args[0][1]
        assert argv[argv.index("--engine")+1] == "cuda" and "--cpu-workers" not in argv
        assert argv[-4:] == ["--pool","mine.z0.network:7777","--pool-cert-sha256","b"*64]
        assert "test-only" not in argv and os.environ["Z0_POOL_TOKEN"] == "test-only"
        assert "Z0_ADDRESS" not in os.environ
    assert config("z01short", ok=False).returncode and not conf.exists()
    short = "z01" + "q"*59
    assert config(short+".Ring_GPU_01", "stratum+tcp://pool.z0.network:7777", ok=False).returncode
    assert "Short Z0 address" in log.read_text() and short not in log.read_text()
    assert shell("bash h-run.sh",ok=False).returncode and "Short Z0 address" in log.read_text()
    assert not conf.exists()
    log.unlink()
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
    binary.write_text('#!/bin/bash\nset -eu\n[[ $1 == --address && $5 == --pool-site && $8 == cuda ]]\necho "ready $$"\nexec sleep 20\n')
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
