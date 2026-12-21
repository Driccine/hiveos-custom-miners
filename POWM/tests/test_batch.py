"""Tester la politique hôte avec horloge virtuelle et sources amont de la compilation."""
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'hiveos'))
import powm
from test_hive import MAIN


class Batch(unittest.TestCase):
    def config(self, flags):
        return powm.settings(MAIN+'.test', 'node.example:7699', flags, '')

    def test_batch_is_opt_in(self):
        for flags in ('', '--low-la'):
            self.assertIsNone(self.config(flags)['batch_ms'])
        for flags in ('--batch-ms 120','--low-la --batch-ms 79',
                      '--low-la --batch-ms 251','--low-la --batch-ms xyz'):
            with self.assertRaises(ValueError):
                self.config(flags)
        for ms in (80, 120, 250):
            cfg = self.config('--low-la --batch-ms %d --wait-us 2000' % ms)
            self.assertEqual(cfg['batch_ms'], ms)
            cmd = powm.miner_command([], cfg)
            self.assertNotIn('--batch-ms',cmd)
            self.assertIn('--cpu=false',cmd)
            self.assertIn(str(powm.ROOT / 'libpowm-la.so'),cmd)
            self.assertEqual(cmd[-3],MAIN)
            self.assertFalse(cfg['local'])

    def test_env_cleanup(self):
        with patch.dict(os.environ,clear=True):
            powm.tune(True,2000,120)
            self.assertEqual(os.environ['POWM_HIVE_BATCH_MS'],'120')
            powm.tune(True,2000)
            self.assertNotIn('POWM_HIVE_BATCH_MS',os.environ)
            os.environ['POWM_HIVE_BATCH_MS']='104'
            powm.tune(False,2000)
            self.assertNotIn('POWM_HIVE_BATCH_MS',os.environ)

    def test_compare_order_rates_and_scope(self):
        seen=[]
        def simulate(cmd, **kwargs):
            self.assertNotIn('--address',cmd)
            self.assertNotIn('--pool',cmd)
            self.assertIn('--benchmark',cmd)
            self.assertIn('--cpu=false',cmd)
            seen.append(os.environ.get('POWM_HIVE_BATCH_MS'))
            speed = '0.51 MH/s' if seen[-1] else '500 kH/s'
            return subprocess.CompletedProcess(cmd,0,
                'benchmark GPU 0 Example (lane G): '+speed+'\nbenchmark GPU 2 Example (lane G): 100 H/s')
        with patch.dict(os.environ,clear=True),patch('subprocess.run',side_effect=simulate):
            self.assertEqual(powm.compare([], [0,2]),(500100,510100))
        self.assertEqual(seen,[None,'120','120',None])

    def test_cpp_and_upstream_tuning(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'src'
            src.mkdir()
            with tarfile.open(str(BASE/'build'/'PowMachina-source-v1.0.2.tar.gz')) as arc:
                entry, = [m for m in arc.getmembers() if m.name.endswith('/machinahash-cuda/src/tune.h')]
                (src/'tune.h').write_bytes(arc.extractfile(entry).read())
            patch_data = (BASE/'cuda'/'batch.patch').read_bytes().split(b'--- a/plugin/')[0]
            subprocess.run(['patch','--batch','--fuzz=0','-s','-p1','-d',tmp],input=patch_data,check=True)
            out = str(src/'model')
            subprocess.run(['g++','-std=c++17','-Wall','-Werror','-I',str(BASE/'cuda'),'-I',str(src),
                            '-o',out,str(BASE/'tests'/'timing.cpp')],check=True)
            for ms, expected, ceiling in [('120',120,180),('80',80,120),('250',250,500),
                                          ('',250,500),('79',250,500),('120xyz',250,500)]:
                env = dict(os.environ, POWM_HIVE_BATCH_MS=ms)
                subprocess.run([out,str(expected),str(ceiling)],env=env,check=True,timeout=3)
