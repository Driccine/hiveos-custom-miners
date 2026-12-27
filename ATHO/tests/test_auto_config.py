"""Verify automatic rig selection and the HiveOS per-device stats callback."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


class AutomaticRig(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ('h-config.sh', 'h-stats.sh'):
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'hiveos' / name, self.root / name)
        self.mode = self.root / 'vm-mode'

    def configure(self, args='--vm --rig auto', url='127.0.0.1:19010'):
        env = dict(PATH=os.environ['PATH'], CUSTOM_TEMPLATE='A'+'2'*52,
                   CUSTOM_USER_CONFIG=args, CUSTOM_URL=url)
        return subprocess.run(['bash', '-uc', 'source ./h-config.sh'], cwd=self.root, env=env,
                              capture_output=True, timeout=5).returncode

    def stats(self):
        output = subprocess.check_output(
            ['bash', '-euc', 'source ./h-stats.sh; echo "$khs $stats"'],
            cwd=self.root, text=True, timeout=5)
        khs, raw = output.split(' ', 1)
        return float(khs), json.loads(raw)

    def test_auto_and_legacy(self):
        self.assertEqual(self.configure(), 0)
        self.assertEqual(self.mode.read_bytes(), b'vm auto\n')
        self.assertEqual(self.mode.stat().st_mode & 0o777, 0o600)
        (self.root / 'rate.txt').write_text('999999\n')
        self.assertEqual(self.stats(), (0, None))
        now = time.time()
        rows = [dict(index=i, pci='0000:%02x:00.0' % (i+1), hs=1000, ts=now)
                for i in range(7)]
        rows[3]['ts'] = now - 60
        (self.root / 'rate.json').write_text(json.dumps(rows))
        khs, stats = self.stats()
        self.assertEqual(khs, 6)
        self.assertEqual(stats['hs'], [1000, 1000, 1000, 0, 1000, 1000, 1000])
        self.assertEqual(stats['bus_numbers'], list(range(1, 8)))
        self.assertEqual(self.configure('--vm --rig 255'), 0)
        self.assertEqual(self.mode.read_bytes(), b'vm 255\n')
        self.assertEqual(self.stats(), (khs, stats))
        self.assertEqual(self.configure('--vm'), 0)
        self.assertEqual(self.stats()[1]['hs'], [999999])

    def test_reject_malformed_auto(self):
        for bad in ['auto ', 'AUTO', 'auto\n', 'auto --rig 4', 'auto; touch owned']:
            self.assertEqual(self.configure(), 0)
            self.assertNotEqual(self.configure('--vm --rig '+bad), 0)
            self.assertFalse(self.mode.exists())
            self.assertFalse((self.root / 'wallet.txt').exists())
        self.assertFalse((self.root / 'owned').exists())
        self.assertNotEqual(self.configure(url='127.0.0.1:9010'), 0)
