"""Offline MinerOS tests; no GPU or network required."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

dist = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(dist))
spec = importlib.util.spec_from_file_location("mineros", dist / "mineros-run.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ids = ["GPU-00000000-0000-0000-0000-000000000001", "GPU-00000000-0000-0000-0000-000000000002"]
base = dict(ts=100, up=20, hs=[10,20], ok=3, bad=1)
def line(**kw):
    return "INFO Z0_HIVE " + json.dumps(dict(base, **kw))
d = m.sample(line(), ids, 100)
assert d == dict(hashrate=30,accepted=3,rejected=1,gpus=[dict(uuid=ids[0],hashrate=10),dict(uuid=ids[1],hashrate=20)])
assert "gpus" not in m.sample(line(hs=[30]), ids, 100)
assert m.sample(line(ts=30), ids, 100) is None
assert m.sample(line(hs=[-1]), ids, 100) is None
assert m.sample(line(ok=True), ids, 100) is None
assert m.sample("Z0_HIVE {", ids, 100) is None
with tempfile.TemporaryDirectory() as t:
    p = Path(t)/"stats.json"
    m.publish(p,d)
    assert json.loads(p.read_text()) == d
    assert list(Path(t).iterdir()) == [p]
with patch.dict(os.environ, {}, clear=True), patch.object(os,"sched_getaffinity",return_value={0,1}):
    m.h.tune_runtime()
    assert os.environ["TOKIO_WORKER_THREADS"]=="1"
with patch.dict(os.environ, {}, clear=True), patch.object(os,"sched_getaffinity",return_value=set(range(8))):
    m.h.tune_runtime()
    assert "TOKIO_WORKER_THREADS" not in os.environ
print("Z0 MinerOS telemetry and runtime tests passed")
# End-to-end adapter lifecycle using a fake miner and fake public API.
import shutil
import signal
import subprocess as sp
import time
with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    pkg = root/"pkg"
    shutil.copytree(dist,pkg)
    fakebin = root/"bin"
    fakebin.mkdir()
    stats = root/"stats.json"
    uid = ids[0]
    smi = fakebin/"nvidia-smi"
    smi.write_text("#!/bin/sh\necho " + uid + "\n")
    curl = fakebin/"curl"
    curl.write_text("""#!/usr/bin/env python3
import json,sys
url=sys.argv[-1]
data={"worker_id":"z0w000000000000"} if "/api/miner/" in url else {"pool":{"network":"z0-main"},"lanes":[{"algo":"qpow","host":"mine.z0.network","port":7777,"cert_sha256":"b"*64,"token":"fake"}]}
print(json.dumps(data))
print("200",end="")
""")
    miner = pkg/"z0-miner"
    miner.write_text("""#!/usr/bin/env python3
import os,json,time,sys
assert os.environ["CUDA_VISIBLE_DEVICES"] == """ + repr(uid) + """
assert os.environ["Z0_POOL_TOKEN"] == "fake"
assert "fake" not in sys.argv and "--cpu-workers" not in sys.argv
print("Z0_HIVE "+json.dumps(dict(ts=int(time.time()),up=1,hs=[123],ok=2,bad=0)),flush=True)
time.sleep(30)
""")
    for f in (smi,curl,miner,pkg/"mineros-run.py"):
        f.chmod(0o755)
    env = dict(os.environ,PATH=str(fakebin)+":"+os.environ["PATH"],MINEROS_STATS=str(stats))
    proc = sp.Popen([str(pkg/"mineros-run.py"),"--wallet","z0w000000000000","--rig","test"],
                    env=env,stdout=sp.PIPE,stderr=sp.STDOUT,text=True)
    try:
        for _ in range(100):
            if stats.exists() or proc.poll() is not None:
                break
            time.sleep(.05)
        assert stats.exists(), proc.communicate(timeout=3)
        assert json.loads(stats.read_text()) == dict(hashrate=123,accepted=2,rejected=0,gpus=[dict(uuid=uid,hashrate=123)])
        proc.terminate()
        proc.wait(timeout=5)
        assert not stats.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
print("Z0 MinerOS simulated launch, stats and termination passed")
