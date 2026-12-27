"""One-time rig pairing, with offline downloads, simulated GPUs and loopback RPC."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MOCK_RUNTIME = """
socket.gethostname = lambda: os.environ["TEST_HOST"]
def nvidia_cards():
    return ["0000:%02x:00.0" % n for n in range(1,8)]
def query(cmd, env, timeout=4):
    rpc = cmd[cmd.index("--rpc-addr")+1]
    if "--probe-gpu" in cmd:
        assert rpc == "127.0.0.1:19010"
        return dict(gpu_backend="opencl",gpu_usable="true",gpu_device_type="gpu",
                    gpu_supports_fixed="true",gpu_vendor="NVIDIA")
    assert cmd[1] == "status" and rpc == Path("dynamic-port").read_text()
    return dict(network="atho-mainnet",running="true",chain_synced="true",peer_count="3",block_count="8")
"""
MOCK_CLIENT = """
@contextlib.contextmanager
def client(address):
    assert RIG_PORT == 0
    assert PROFILE.stat().st_mode & 0o777 == 0o600
    with socket.socket() as server:
        server.settimeout(4)
        server.bind(("127.0.0.1",RIG_PORT))
        server.listen(1)
        def reply():
            conn,_ = server.accept()
            with conn:
                assert json.loads(receive(conn))["Authenticated"]["request"] == "GetBlockTemplate"
                send(conn,b'{"BlockTemplate":{"height":9}}')
        thread = threading.Thread(target=reply,daemon=True)
        thread.start()
        rpc = "127.0.0.1:%s" % server.getsockname()[1]
        Path("dynamic-port").write_text(rpc)
        yield rpc
        thread.join(4)
"""


class RigPairing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        package = home/"athosolo"
        package.mkdir()
        for name,extra in (("runtime.py",MOCK_RUNTIME),("bridge.py",MOCK_CLIENT),("h-config.sh","")):
            (package/name).write_text((ROOT/"hiveos"/name).read_text()+extra)
        with tarfile.open(home/"pkg.tar.gz","w:gz") as archive:
            archive.add(package,arcname="athosolo")
        self.profile = home/"config"/"rig.json"
        (home/"profile").write_text(json.dumps(dict(ip="10.20.30.40",wallet="A"+"2"*52)))
        for name,script in (("curl",'cp "$HOME/pkg.tar.gz" pkg.tar.gz'),
                            ("scp",'echo copy >> "$HOME/copies"\ncp "$HOME/profile" ../rig.json')):
            (home/name).write_text("#!/bin/bash\n"+script+"\n")
            (home/name).chmod(0o700)
        text = (ROOT/"vm"/"link.in").read_text()
        for key,source in (("BRIDGE","hiveos/bridge.py"),("CONTROLLER","vm/bridge-only.sh"),
                           ("PROBE","vm/probe.py"),("REMOTE","vm/remote.py")):
            text = text.replace("@"+key+"@",(ROOT/source).read_text().rstrip())
        text = text.replace("@DIGEST@",hashlib.sha256((home/"pkg.tar.gz").read_bytes()).hexdigest())
        text = text.replace("(( EUID == 0 ))","true").replace("dir=/etc/athosolo",'dir="$HOME/config"')
        self.assertIn('dir="$HOME/config"',text)
        (home/"link").write_text(text)
        self.env = dict(os.environ, HOME=tmp.name, TEST_HOST="RingGPU07", PATH=tmp.name+":"+os.environ["PATH"])

    def invoke(self,*args,ok=True):
        result = subprocess.run(["bash","link","rig","test@10.20.30.40",*args],cwd=self.home,
                                env=self.env,capture_output=True,text=True,timeout=12)
        self.assertEqual(result.returncode == 0,ok,(result.stdout,result.stderr))
        return result.stdout

    def test_auto_numeric_and_legacy_pair_once(self):
        self.assertIn("Rig 7 | 7 GPU",self.invoke("auto"))
        self.assertEqual(self.profile.read_bytes(),(self.home/"profile").read_bytes())
        self.assertEqual(self.profile.stat().st_mode & 0o777,0o600)
        self.env["TEST_HOST"] = "unrecognized"
        self.assertIn("Rig 255 | 7 GPU",self.invoke("255"))
        self.assertIn("1 carte(s)",self.invoke())
        self.assertEqual((self.home/"copies").read_text(),"copy\n")
        self.assertEqual(list(self.profile.parent.glob(".check.*")),[])

    def test_invalid_rig_never_installs_profile(self):
        self.env["TEST_HOST"] = "unrecognized"
        for mode in ("auto","0","01","256","bad"):
            self.invoke(mode,ok=False)
        self.assertFalse((self.home/"copies").exists())
        self.assertFalse(self.profile.exists())

    def test_installed_pair_helper_checks_active_wallet_and_reuses_profile(self):
        package = self.home/"athosolo"
        (package/"bin").mkdir()
        subprocess.run([sys.executable,"-B","vm/pack_pair.py",str(package)],cwd=ROOT,check=True)
        helper = package/"h-pair.sh"
        text = helper.read_text().replace("(( EUID == 0 ))","true").replace("dir=/etc/athosolo",'dir="$HOME/config"')
        self.assertIn('dir="$HOME/config"',text)
        self.assertNotIn("curl -",text)
        helper.write_text(text)
        (package/"vm-mode").write_text("vm auto\n")
        for last in ("3","2","2"):
            (package/"wallet.txt").write_text("A"+"2"*51+last+"\n")
            result = subprocess.run(["bash",str(helper),"test@10.20.30.40"],cwd=self.home,
                                    env=self.env,capture_output=True,text=True,timeout=12)
            self.assertEqual(result.returncode == 0,last=="2",(result.stdout,result.stderr))
            self.assertEqual(self.profile.exists(),last=="2")
        self.assertEqual(self.profile.stat().st_mode & 0o777,0o600)
        self.assertEqual((self.home/"copies").read_text(),"copy\ncopy\n")
