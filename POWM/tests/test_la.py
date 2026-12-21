"""Diagnostic LA sans équipement CUDA. Le processus temporaire exécute sleep."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time
import unittest

HIVE = Path(__file__).resolve().parents[1] / 'hiveos'


class Diagnostic(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='powm la (test) ')
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        for filename in ('h-la.sh', 'h-manifest.conf', 'powm_stats.py', 'gpu_map.py'):
            shutil.copy2(str(HIVE / filename), str(self.tmp))
        self.target = self.tmp / 'powmachina-miner'
        shutil.copy2(shutil.which('sleep'), str(self.target))

    def launch(self, *prefix):
        p = subprocess.Popen([*prefix, str(self.target), '15'])
        self.addCleanup(p.wait, 3)
        self.addCleanup(p.terminate)
        return p.pid

    def cli(self, arg, success=True):
        env = dict(os.environ, CUSTOM_LOG_BASENAME=str(self.tmp / 'test'))
        result = subprocess.run(['bash', str(self.tmp / 'h-la.sh'), arg], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True, timeout=8)
        self.assertEqual(result.returncode == 0, success, result.stdout)
        return result.stdout

    def test_cpu_and_iowait(self):
        ns = {'__name__': 'test'}
        code = (self.tmp / 'h-la.sh').read_text().split("<<'PY'\n", 1)[1].rsplit('\nPY\n', 1)[0]
        exec(code, ns)
        first = (b'1', 1, 0, 100, 8)
        self.assertEqual(ns['averages'](first, (b'1', 3, 3 * ns['HZ'], 500, 48)), (150, 10))
        self.assertIsNone(ns['averages'](first, (b'1', 3, 0, 200, 3))[1])
        with self.assertRaises(SystemExit):
            ns['averages'](first, (b'2', 3, 0, 500, 48))

    def test_direct_and_report(self):
        pid = self.launch()
        (self.tmp / 'test.log').write_text(time.strftime('%Y/%m/%d %H:%M:%S') +
            ' speed GPU0 17.50 kH/s | accepted 9, rejected 3, blocks 0\n')
        output = self.cli('1')
        for part in ('PID {}'.format(pid), 'CPU moyen', 'iowait', 'LA 1/5/15',
                     '17.50 kH/s', 'acceptées 9', 'rejetées 3'):
            self.assertIn(part, output)

    def test_private_loader(self):
        loader = self.tmp / 'ld-linux-x86-64.so.2'
        shutil.copy2('/lib64/ld-linux-x86-64.so.2', str(loader))
        pid = self.launch(str(loader), '--library-path', str(self.tmp))
        output = self.cli('1')
        self.assertIn('PID {}'.format(pid), output)
        self.assertIn('Aucun rapport GPU récent', output)

    def test_refusals(self):
        self.assertIn('absent', self.cli('1', False))
        self.assertIn('Durée', self.cli('0', False))
        self.assertIn('Usage', self.cli('abc', False))
        self.launch()
        self.launch()
        self.assertIn('Plusieurs mineurs', self.cli('1', False))


if __name__ == '__main__':
    unittest.main()
