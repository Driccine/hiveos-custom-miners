"""Offline Rig 4 integration. Only local child processes and fake hardware."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "hiveos"
BUSES = [19, 5, 1, 21, 10, 13, 9]  # Deliberately different from index order.
WALLET = 'A' + '2' * 52
BRIDGE = """
from pathlib import Path
from contextlib import contextmanager

@contextmanager
def client(address):
    assert address == 'A' + '2'*52
    Path('open').touch()
    try:
        yield '127.0.0.1:19010'
    finally:
        Path('open').unlink()
        Path('closed').touch()
"""
FAKE = r'''#!/usr/bin/env python3
from pathlib import Path
import json, os, sys, time
args = sys.argv[1:]
prog = Path(sys.argv[0]).name
assert Path('open').exists()
if prog == 'nvidia-smi':
    assert '--query-gpu=index,pci.bus_id' in args
    print(Path('cards').read_text(), end='')
    sys.exit(0)

assert args[args.index('--rpc-addr')+1] == '127.0.0.1:19010'
data = Path(os.environ['ATHO_DATA_DIR'])
assert data == Path(args[args.index('--data-dir')+1])
if prog == 'athod':
    assert args[0] == 'status' and 'ATHO_GPU_PCI' not in os.environ
    Path('queried').touch()
    print('network=atho-mainnet\nrunning=true\nchain_synced=true\npeer_count=3\nblock_count=7')
    sys.exit(0)

assert prog == 'atho-mine'
assert args[args.index('--backend')+1] == 'gpu'
slot = int(os.environ['ATHO_WORK_SLOT'])
pci = os.environ['ATHO_GPU_PCI']
index = slot - 1024
assert data.name == 'gpu-%d' % index
cache = Path(os.environ['ATHO_OPENCL_CACHE_DIR'])
assert cache == data / 'opencl' and cache.is_dir()
probe = Path('probe-%d' % slot)
if '--probe-gpu' in args:
    probe.write_text(pci)
    print('gpu_backend=opencl\ngpu_device_type=gpu\ngpu_usable=true\ngpu_supports_fixed=true')
    print('gpu_vendor=NVIDIA Corporation')
    sys.exit(0)
assert probe.read_text() == pci
assert Path('queried').exists()
assert args[args.index('--reward-address')+1] == 'A' + '2'*52
with Path('started-%d' % slot).open('a') as log:
    print(json.dumps([os.getpid(),pci,str(cache)]),file=log)
# Fail only this card once. The supervisor must leave the other six running.
if index == 3 and not Path('failed').exists():
    Path('failed').touch()
    sys.exit(7)
stop = Path(args[args.index('--stop-file')+1])
while not stop.exists():
    print('hive_hs=%d' % (1000000+index),flush=True)
    time.sleep(.10)
Path('stopped-%d' % slot).touch()
'''


class OfflineMulti(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name)
        for name in ('runtime.py', 'h-config.sh', 'h-stats.sh', 'h-manifest.conf'):
            shutil.copyfile(SOURCE / name, self.app / name)
        (self.app / 'bridge.py').write_text(BRIDGE)
        bindir = self.app / 'bin'
        bindir.mkdir()
        (bindir / 'sha3_384.cl').touch()
        for name in ('athod', 'atho-mine', 'nvidia-smi'):
            path = bindir / name
            path.write_text(FAKE)
            path.chmod(0o700)
        self.env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ['PATH'],
                        CUSTOM_TEMPLATE=WALLET, CUSTOM_URL='127.0.0.1:19010',
                        CUSTOM_USER_CONFIG='--vm --rig 4', ATHO_WORK_SLOT='999',
                        ATHO_GPU_PCI='wrong')
        sp.run(['bash', '-c', 'source ./h-config.sh'], cwd=self.app, env=self.env, check=True)
        self.cmd = [sys.executable, '-Bu', '-c',
                    "import runtime; runtime.PROFILE=runtime.ROOT/'cards'; runtime.run()"]
        self.cards = self.app / 'cards'
        self.rates = self.app / 'rate.json'
        self.rate = self.app / 'rate.txt'

    def test_bad_inventory_never_starts_workers(self):
        for inventory in ('0, not-pci', '0, 0000:01:00.0\n1, 00000000:01:00.0',
                          '0, 0000:01:00.0\n0, 0000:02:00.0', '1, 0000:01:00.0'):
            with self.subTest(inventory=inventory):
                self.cards.write_text(inventory)
                result = sp.run(self.cmd, env=self.env, cwd=self.app, text=True,
                                stdout=sp.PIPE, stderr=sp.STDOUT, timeout=6)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stdout, 'PCI|non continue')
                self.assertFalse(list(self.app.glob('probe-*')))
                self.assertFalse((self.app / 'queried').exists())
                self.assertFalse(self.rates.exists())

    def test_seven_cards_with_one_restart_and_clean_shutdown(self):
        self.cards.write_text(''.join('%d, 00000000:%02X:00.0\n' % (i, BUSES[i])
                                      for i in reversed(range(7))))
        expected = [1000000+i for i in range(7)]
        addresses = ['0000:%02x:00.0' % b for b in BUSES]
        with sp.Popen(self.cmd, env=self.env, cwd=self.app, stdout=sp.PIPE,
                      stderr=sp.STDOUT, text=True) as proc:
            try:
                deadline = time.monotonic() + 16
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        self.fail(proc.stdout.read())
                    if self.rate.exists() and self.rate.read_text().strip() == str(sum(expected)):
                        break
                    time.sleep(.05)
                else:
                    proc.terminate()
                    self.fail(proc.communicate(timeout=6)[0])
                rows = json.loads(self.rates.read_text())
                self.assertEqual([r['index'] for r in rows], list(range(7)))
                self.assertEqual([r['pci'] for r in rows], addresses)
                self.assertEqual([r['hs'] for r in rows], expected)
                result = sp.check_output(['bash', '-c', 'source ./h-manifest.conf; '
                                           'source ./h-stats.sh; echo "$khs"; echo "$stats"'],
                                          cwd=self.app, env=self.env, text=True)
                khs, stats = result.splitlines()
                self.assertEqual(float(khs), sum(expected)/1000)
                self.assertEqual(json.loads(stats)['bus_numbers'], BUSES)
                self.assertEqual(json.loads(stats)['hs'], expected)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                out = proc.communicate(timeout=8)[0]
        self.assertEqual(proc.returncode, 0, out)
        self.assertNotIn(WALLET, out)
        self.assertTrue((self.app / 'closed').exists())
        self.assertFalse(self.rates.exists())
        self.assertFalse(self.rate.exists())
        pids = set()
        for i, pci in enumerate(addresses):
            slot = 1024 + i
            log = (self.app / ('started-%d' % slot)).read_text().splitlines()
            self.assertEqual(len(log), 2 if i == 3 else 1)
            for record in log:
                pid, seen_pci, cache = json.loads(record)
                self.assertEqual(pci, seen_pci)
                self.assertFalse(Path(cache).exists())
                pids.add(pid)
            self.assertTrue((self.app / ('stopped-%d' % slot)).exists())
        self.assertEqual(len(pids), 8)


if __name__ == '__main__':
    unittest.main()
