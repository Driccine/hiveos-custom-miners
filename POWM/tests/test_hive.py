import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
HIVE = BASE / "hiveos"
sys.path.insert(0, str(HIVE))
import powm

# BIP350 fixtures use bytes 0..31, never payout templates.
MAIN = "powm1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0s0d04gz"
TEST = "tpowm1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysnzs23v9ccrydpk8qarc0ssvmk0f"
T1 = "stratum+tcp://stratum-t1.powmachina.com:17699"
LOCAL = powm.LOCAL


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="powm path ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.conf = self.tmp / "config.json"

    def test_config_sourced(self):
        script = """
        set -eu
        CUSTOM_TEMPLATE="$1.%WORKER_NAME%"
        WORKER_NAME=demoGPU01
        CUSTOM_CONFIG_FILENAME="$2"
        CUSTOM_URL="$3"
        CUSTOM_USER_CONFIG="--testnet --gpu-devices 0,2 --gpu-duty 85"
        source "$4/h-config.sh"
        """
        subprocess.run(["bash","-c",script,"hive",TEST,str(self.conf),T1,str(HIVE)],check=True)
        self.assertEqual(self.conf.stat().st_mode & 0o777, 0o600)
        cfg = powm.load_config(self.conf)
        args = powm.miner_command([], cfg)
        self.assertEqual(args[1:3], ["--cpu=false", "--gpu=on"])
        self.assertEqual(args[5:], ["--gpu-duty", "85", "--gpu-devices", "0,2", "--testnet",
                                    "--pool", T1, "--address", TEST, "--worker", "demoGPU01"])
        self.assertTrue(os.path.isabs(args[4]))
        self.assertEqual(cfg["ids"], [0,2])

    def test_no_old_wallet_on_rejected_config(self):
        self.conf.write_text("obsolete")
        with patch.dict(os.environ, CUSTOM_TEMPLATE="invalid", CUSTOM_URL=LOCAL), self.assertRaises(ValueError):
            powm.save_config(self.conf)
        self.assertFalse(self.conf.exists())

    def test_sheet(self):
        for network, addr in (("Mainnet", MAIN), ("Testnet", TEST)):
            item = json.loads((BASE / ("Flight-Sheet-POWM-" + network + ".json")).read_text())["items"][0]
            m = item["miner_config"]
            self.assertEqual(item["pool_urls"], [m["url"]])
            self.assertEqual(item["miner_alt"], m["miner"])
            self.assertEqual(m["install_url"].split("/")[-1], "powm-1.0.2_hive.3.tar.gz")
            cfg = powm.settings(m["template"].replace("%WAL%",addr),m["url"],m["user_config"],"worker-test")
            args = powm.miner_command([],cfg)
            self.assertEqual("--testnet" in args, addr == TEST)
            self.assertEqual(cfg["local"],addr == MAIN)
            self.assertIn(addr,args)
            self.assertNotIn("--mainnet", args)

    def test_reject(self):
        for addr, pool, option in [
            (TEST,LOCAL,"--local-node"), (MAIN,T1,"--testnet"), (MAIN,T1,""),
            (TEST,LOCAL,"--testnet"), (TEST,T1,"--testnet --local-node"),
            (MAIN[:-1]+"h",LOCAL,""), (MAIN[:8]+"A"+MAIN[9:],LOCAL,""), ("", LOCAL, ""),
            (MAIN+";touch",LOCAL,""),(MAIN+".$(id)",LOCAL,""),
            (MAIN,LOCAL,"--cpu=true"), (MAIN,LOCAL,"--gpu=off"),
            (MAIN,LOCAL,"--gpu-devices 0,0"), (MAIN,LOCAL,"--gpu-duty 101"),
            (MAIN,LOCAL,"--gpu-duty 0"), (MAIN,LOCAL,"--address other"), (MAIN,LOCAL,"--cuda-lib /tmp/x"),
            (MAIN,LOCAL,"--pool foo:80"),(MAIN,LOCAL,"--gpu-devices 0;id"),
            (MAIN,"stratum+tcp://other:7699","--local-node"),
            (MAIN,"https://a.com:123",""), (MAIN,"u:p@my.local:1",""),
            (MAIN,"stratum+tcp://seed-1.powmachina.com:7699",""), (MAIN, "a:98985",""),
            (MAIN,"a:1\nb:2",""),(MAIN,"a:1/","")]:
            with self.subTest(pool=pool, option=option), self.assertRaises(ValueError):
                powm.settings(addr,pool,option,"worker")

    def test_remote(self):
        cfg = powm.settings(MAIN+".rig_1","stratum+ssl://my-node.example:7699","--gpu-devices 1","")
        self.assertEqual(cfg["ids"],[1])
        self.assertFalse(cfg["testnet"] or cfg["local"])
        self.assertEqual(cfg["worker"],"rig_1")

    def test_driver(self):
        row = dict(uuid="GPU-00000000-0000-0000-0000-000000000001",
                   index=2, pci="0000:01:00.0", name="RTX 3060")
        with patch.object(powm.gpu_map, "discover") as scan, patch.object(powm.gpu_map, "save") as save:
            scan.return_value = ([0],550,{0:row})
            with self.assertRaisesRegex(RuntimeError, "580"):
                powm.gpus([], True)
            scan.return_value = ([0],580,{0:row})
            self.assertEqual(powm.gpus([]), [0])
            save.assert_not_called()
            self.assertEqual(powm.gpus([0], True), [0])
            save.assert_called_once_with({0:row})

    def test_official_binaries(self):
        with patch.object(powm, "ROOT", BASE / "build"):
            powm.verify(True)
        with patch.object(powm, "ROOT", self.tmp), self.assertRaisesRegex(RuntimeError,"SHA-256"):
            (self.tmp / "powmachina-miner").write_bytes(b"bad")
            powm.verify(False)

    def test_empty_benchmark(self):
        with patch.object(subprocess, "run") as call:
            call.return_value = subprocess.CompletedProcess([],0,"")
            with self.assertRaises(RuntimeError):
                powm.benchmark([],[],[0])
            call.return_value = subprocess.CompletedProcess([],0,"benchmark GPU 0 RTX (lane G): 0 H/s")
            with self.assertRaises(RuntimeError):
                powm.benchmark([],[],[0])
            call.return_value.stdout = "benchmark GPU 0 RTX (lane G): 45.31 kH/s"
            powm.benchmark([],[],[0])
            with self.assertRaises(RuntimeError):
                powm.benchmark([],[],[0,1])

    def test_local_supervisor(self):
        for name in ("powmachinad", "client"):
            script = self.tmp / name
            text = """#!/usr/bin/env python3
import sys, os, time, signal, pathlib
here = pathlib.Path(__file__)
def stop(sig, frame):
    here.with_suffix('.stopped').touch()
    sys.exit(0)
signal.signal(signal.SIGTERM,stop)
here.with_suffix('.args').write_text(' '.join(sys.argv[1:]))
print('stratum listening on 127.0.0.1:7699, blocks pay the address from the miner login',flush=True)
time.sleep(12)
"""
            script.write_text(text)
            script.chmod(0o755)
        code = ("import powm,sys; from pathlib import Path; powm.ROOT=Path(sys.argv[1]); "
                "sys.exit(powm.run_local([], [sys.argv[1]+'/client'],powm.ROOT/'data'))")
        p = subprocess.Popen([sys.executable,"-B","-u","-c",code,str(self.tmp)],cwd=str(HIVE))
        try:
            until = time.monotonic() + 5
            while not (self.tmp/"client.args").exists() and time.monotonic() < until:
                time.sleep(.02)
            self.assertTrue((self.tmp/"client.args").exists())
            self.assertEqual((self.tmp/"powmachinad.args").read_text(),
                             "-datadir " + str(self.tmp/"data") + " -stratum 127.0.0.1:7699")
        finally:
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=6)
        self.assertEqual(p.returncode,0)
        for name in ("powmachinad", "client"):
            self.assertTrue((self.tmp / (name+".stopped")).exists())
