"""ATHO diagnostic tests on synthetic /proc data and HiveOS samples."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'hiveos' / 'h-load.sh'


class LoadTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        code = SCRIPT.read_text().split("<<'PY'\n", 1)[1].rsplit('\nPY\n', 1)[0]
        self.fn = {'__name__': 'diagnostic'}
        with patch.object(sys, 'argv', ['-', str(self.root)]):
            exec(compile(code, str(SCRIPT), 'exec'), self.fn)
        self.fn['PROC'] = self.root
        self.fn['HZ'] = 100
        (self.root / 'h-manifest.conf').write_text('CUSTOM_VERSION=1.0.1_hive.2\n')
        (self.root / 'loadavg').write_text('3.00 2.00 1.00 2/100 2145\n')
        (self.root / 'stat').write_text('cpu 10 5 5 10 1 1 0 0 7 3\n')

    def test_cpu_and_states(self):
        p = self.root / '106'
        p.mkdir()
        (p / 'comm').write_text('atho-mine\n')
        (p / 'stat').write_text('106 (atho-mine) S ' + '0 ' * 10 + '70 11 ' + '0 ' * 6 + '98 0\n')
        for tid, state in enumerate(['R', 'R', 'S', 'D']):
            task = p / 'task' / str(106 + tid)
            task.mkdir(parents=True)
            (task / 'stat').write_text('%d (task ) x) %s 0\n' % (106 + tid, state))
        self.assertEqual(self.fn['miners'](), ({('106', b'98'): 81}, 2, 1))
        self.assertEqual(self.fn['cpu'](), [10, 5, 5, 10, 1, 1, 0, 0])
        self.assertEqual(self.fn['global_cpu']([0] * 8, [15, 5, 10, 50, 10, 2, 3, 5]),
                         'CPU global 35.0 % | iowait 10.0 %')

    def test_rates_and_no_secret_output(self):
        data = self.root / 'rate.json'
        data.write_text(json.dumps([{'index': n, 'hs': 5000000, 'ts': time.time() - age}
                                    for n, age in enumerate([1, 50, -30])]))
        self.assertEqual(self.fn['rates'](), (1, 3, 5000000))
        data.unlink()
        (self.root / 'private').write_text('secret')
        data.symlink_to(self.root / 'private')
        self.assertIsNone(self.fn['rates']())
        (self.root / 'h-manifest.conf').write_text('CUSTOM_VERSION=secret\n')
        self.assertEqual(self.fn['version'](), '?')

    def simulate(self, end):
        start = {('11', b'22'): 10, ('12', b'34'): 100}
        output = io.StringIO()
        with patch.object(sys, 'argv', ['-', '.', '1']), patch.object(time, 'sleep'), \
             patch.object(time, 'monotonic', side_effect=[0, 0, 1]), redirect_stdout(output):
            with patch.dict(self.fn, miners=iter([(start, 0, 0), (end, 1, 0)]).__next__,
                            rates=lambda: (2, 2, 3000000)):
                self.fn['main']()
        return output.getvalue()

    def test_average_and_pid_reuse(self):
        stable = self.simulate({('11', b'22'): 110, ('12', b'34'): 150})
        for item in ['1.0.1_hive.2', '1.50 cœur', '3.000 MH/s', '2/2']:
            self.assertIn(item, stable)
        restarted = self.simulate({('11', b'22'): 110, ('12', b'47'): 10})
        self.assertIn('redémarrage', restarted)
        self.assertNotIn('CPU moyen', restarted)

    def test_cli(self):
        for arg in ('0', '3601', '-5'):
            result = subprocess.run(['bash', str(SCRIPT), arg], capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Utilisation', result.stderr)
