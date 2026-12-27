"""Offline smoke tests. Fake local processes only, no wallet or network needed."""
from pathlib import Path
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

RUNTIME = Path(__file__).resolve().parents[1] / "hiveos" / "runtime.py"
WALLET = "A" + "2" * 52  # Deliberately dummy shape. Fake miner never submits.
FAKE = r'''#!/usr/bin/env python3
from pathlib import Path
import os, socket, sys, time
args = sys.argv[1:]
prog = Path(sys.argv[0]).name
assert args[args.index('--network')+1] == 'mainnet'
assert os.environ['ATHO_API_ENABLED'] == 'false'
assert os.environ['ATHO_RPC_AUTH_ENABLED'] == 'true'
assert os.environ['ATHO_MINING_REWARD_ADDRESS'] == 'A' + '2'*52
if os.environ.get('TEST_VM'):
    assert Path('bridge-open').exists()
    assert os.environ['ATHO_RPC_USER'] == 'athosolo'
    assert os.environ['ATHO_RPC_PASSWORD'] == 'A' + '2'*52
    data = Path(os.environ['ATHO_DATA_DIR'])
    assert data != Path(os.environ['ATHOSOLO_DATA']) and not list(data.iterdir())
    assert args[args.index('--rpc-addr')+1] == '127.0.0.1:19010'
    assert prog == 'atho-mine' or (prog == 'athod' and args[0] == 'status')
    Path('vm-data-path').write_text(str(data))
else:
    assert 'ATHO_RPC_PASSWORD' not in os.environ
if prog == 'atho-cli':
    assert args[-1] == 'stop' and '--cookie-auth' in args and '--confirm' in args
    Path('cli-stop').touch()
    sys.exit(0)
assert args[args.index('--data-dir')+1] == os.environ['ATHO_DATA_DIR']
addr = args[args.index('--rpc-addr')+1]
if prog == 'athod':
    if args[0] == 'status':
        if os.environ.get('TEST_VM') == 'offline':
            Path('status-called').touch()
            sys.exit(1)
        print('network=atho-mainnet\nrunning=true\nchain_synced=true\npeer_count=3\nblock_count=7')
    else:
        s = socket.socket()
        s.bind(('127.0.0.1', int(addr.split(':')[1])))
        s.listen(1)
        Path('node-started').touch()
        while not Path('cli-stop').exists():
            time.sleep(.04)
        Path('node-stopped').touch()
else:
    assert args[args.index('--backend') + 1] == 'gpu'
    assert Path(os.environ['ATHO_GPU_KERNEL_PATH']).is_file()
    if '--probe-gpu' in args:
        print('gpu_backend=opencl\ngpu_device_type=gpu\ngpu_usable=true\ngpu_supports_fixed=true')
        print('gpu_vendor=' + os.environ.get('TEST_VENDOR','NVIDIA Corporation'))
    else:
        assert args[args.index('--reward-address')+1] == 'A' + '2'*52
        assert '--loop' in args
        print('error token=never-show-this', flush=True)
        print('hive_hs=bad', flush=True)
        stop = Path(args[args.index('--stop-file')+1])
        while not stop.exists():
            print('hive_hs=12345678', flush=True)
            time.sleep(.1)
        Path('miner-stopped').touch()
'''

BRIDGE = r'''
from contextlib import contextmanager
import os
from pathlib import Path

@contextmanager
def client(address):
    assert address == 'A' + '2'*52
    if os.environ.get('TEST_VM') == 'missing':
        raise FileNotFoundError('never-show-this')
    Path('bridge-open').touch()
    try:
        yield '127.0.0.1:19010'
    finally:
        Path('bridge-open').unlink()
        Path('bridge-closed').touch()
'''


class OfflineRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = self.root / "app"
        (self.app / "bin").mkdir(parents=True)
        shutil.copyfile(RUNTIME, self.app / "runtime.py")
        for exe in ("athod", "atho-mine", "atho-cli"):
            path = self.app / "bin" / exe
            path.write_text(FAKE)
            path.chmod(0o700)
        (self.app / "bin" / "sha3_384.cl").touch()
        (self.app / "wallet.txt").write_text(WALLET + "\n")
        self.rate = self.app / "rate.txt"
        self.rate.write_text("999999\n")
        with socket.socket() as test:
            test.bind(("127.0.0.1", 0))
            self.port = test.getsockname()[1]

    def start(self, **kw):
        env = dict(os.environ, ATHOSOLO_DATA=str(self.root / "chain"),
                   ATHO_RPC_PASSWORD="incorrect", ATHO_MINING_REWARD_ADDRESS="incorrect")
        env.update(kw)
        cmd = "import runtime; runtime.PORT=%d; runtime.run()" % self.port
        p = subprocess.Popen([sys.executable, "-Bu", "-c", cmd], cwd=self.app, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(self.cleanup_process, p)
        return p

    def cleanup_process(self, p):
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdout.close()

    def vm_start(self, mode):
        (self.app / "vm-mode").write_text("vm\n")
        (self.app / "bridge.py").write_text(BRIDGE)
        # A stale cookie from an existing local node must never reach the VM.
        old = self.root / "chain" / "mainnet"
        old.mkdir(parents=True)
        (old / ".cookie").write_text("never-show-this")
        return self.start(TEST_VM=mode)

    def test_vm_uses_bridge_without_local_node(self):
        p = self.vm_start("online")
        until = time.monotonic() + 6
        while time.monotonic() < until and p.poll() is None:
            if self.rate.exists() and self.rate.read_text() == "12345678\n":
                break
            time.sleep(.05)
        self.assertEqual(self.rate.read_text(), "12345678\n")
        p.terminate()
        out = p.communicate(timeout=10)[0]
        self.assertEqual(p.returncode, 0, out)
        self.assertNotIn(WALLET, out)
        self.assertIn("Mode VM", out)
        self.assertTrue((self.app / "miner-stopped").exists())
        self.assertTrue((self.app / "bridge-closed").exists())
        self.assertFalse(Path((self.app / "vm-data-path").read_text()).exists())
        self.assertFalse((self.app / "node-started").exists())
        self.assertFalse((self.app / "cli-stop").exists())
        self.assertFalse((self.root / "chain" / ".athosolo.lock").exists())
        self.assertFalse(self.rate.exists())

    def test_missing_vm_credentials_fail_closed(self):
        p = self.vm_start("missing")
        out = p.communicate(timeout=5)[0]
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("certificats", out)
        self.assertNotIn("never-show-this", out)
        self.assertFalse((self.app / "node-started").exists())
        self.assertFalse(self.rate.exists())

    def test_vm_offline_waits_without_starting_miner(self):
        p = self.vm_start("offline")
        until = time.monotonic() + 6
        while time.monotonic() < until and not (self.app / "status-called").exists():
            time.sleep(.05)
        time.sleep(.15)
        self.assertIsNone(p.poll())
        p.terminate()
        out = p.communicate(timeout=8)[0]
        self.assertIn("VM sans réponse", out)
        self.assertTrue((self.app / "bridge-closed").exists())
        self.assertFalse((self.app / "miner-stopped").exists())
        self.assertFalse((self.app / "cli-stop").exists())
        self.assertFalse(self.rate.exists())

    def test_solo_graceful_stop(self):
        p = self.start()
        until = time.monotonic() + 12
        while time.monotonic() < until and p.poll() is None:
            if self.rate.exists() and self.rate.read_text() == "12345678\n":
                break
            time.sleep(.05)
        if p.poll() is not None:
            self.fail(p.stdout.read())
        self.assertEqual(self.rate.read_text(), "12345678\n")
        initial = self.rate.stat().st_mtime_ns
        time.sleep(.3)
        self.assertGreater(self.rate.stat().st_mtime_ns, initial)
        duplicate = self.start()
        self.assertNotEqual(duplicate.wait(timeout=4), 0)
        self.assertEqual(self.rate.read_text(), "12345678\n")
        p.terminate()
        out = p.communicate(timeout=10)[0]
        self.assertEqual(p.returncode, 0, out)
        self.assertNotIn("never-show-this", out)
        self.assertNotIn(WALLET, out)
        for marker in ("miner-stopped", "cli-stop", "node-stopped"):
            self.assertTrue((self.app / marker).is_file(), out)
        self.assertFalse(self.rate.exists())

    def test_refuse_non_nvidia(self):
        p = self.start(TEST_VENDOR="other")
        self.assertNotEqual(p.wait(timeout=4), 0)
        self.assertFalse(self.rate.exists())
        self.assertFalse((self.app / "node-started").exists())

    def test_refuse_wrong_network(self):
        (self.app / "wallet.txt").write_text("T" + "2" * 52)
        p = self.start()
        self.assertNotEqual(p.wait(timeout=4), 0)
        self.assertFalse(self.rate.exists())
        self.assertFalse((self.app / "node-started").exists())

    def test_leave_another_listener_alone(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen(1)
            p = self.start()
            self.assertNotEqual(p.wait(timeout=4), 0)
            self.assertFalse((self.app / "node-started").exists())
            self.assertFalse((self.app / "cli-stop").exists())
            self.assertTrue(other.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN))


if __name__ == "__main__":
    unittest.main()
