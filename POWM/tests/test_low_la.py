import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'hiveos'))
import powm
from test_hive import MAIN


class LowLA(unittest.TestCase):
    def test_selection_bounds_and_fallback(self):
        url = 'stratum+tcp://node.example:7699'
        for flags, plugin in [('--low-la', 'libpowm-la.so'), ('--low-la --wait-us 500', 'libpowm-la.so'),
                              ('--low-la --wait-us 4000', 'libpowm-la.so'), ('', 'libpowm-cuda.so')]:
            cfg = powm.settings(MAIN+'.worker-1', url, flags, '')
            cmd = powm.miner_command([], cfg)
            self.assertEqual(Path(cmd[4]).name, plugin)
            self.assertIn('--cpu=false', cmd)
            self.assertIn('--gpu=on', cmd)
            self.assertNotIn('--low-la', cmd)
            self.assertNotIn('--wait-us', cmd)
            self.assertEqual(cmd[-6:], ['--pool',url,'--address',MAIN,'--worker','worker-1'])
            self.assertFalse(cfg['local'])
        for bad in ['--low-la --wait-us 499','--low-la --wait-us 4001','--wait-us 1000',
                    '--low-la --cpu=true','--low-la --gpu-duty 101','--low-la --cuda-lib abc']:
            with self.assertRaises(ValueError):
                powm.settings(MAIN,url,bad,'rig')

    def test_budget_and_preserve_lower_cap(self):
        with patch('os.sched_getaffinity',return_value={1,2,3,4}), patch.dict(os.environ,clear=True):
            powm.tune(False,2000)
            self.assertNotIn("GOMAXPROCS",os.environ)
            for before, after in [('16','2'), ('1','1'), ('oops','2')]:
                os.environ["GOMAXPROCS"] = before
                powm.tune(True,1500)
                self.assertEqual(os.getenv('POWM_GPU_WAIT'),'blocking')
                self.assertEqual(os.getenv('POWM_HIVE_WAIT_US'),'1500')
                self.assertEqual(os.getenv('GOMAXPROCS'), after)

    def test_abi_and_digest(self):
        with patch.object(powm,"ROOT",BASE/"build"):
            powm.verify(True,True)
            for name in ('libpowm-la.so','libpowm-cuda.so'):
                plugin = ctypes.CDLL(str(powm.ROOT/name))
                self.assertEqual(plugin.pmc_abi(),1)
                for func in ('device_count','device_info','create','destroy','set_epoch',
                             'set_job','search','hash','config'):
                    self.assertTrue(getattr(plugin,'pmc_'+func))
                info = subprocess.check_output(['readelf','--version-info',str(powm.ROOT/name)]).decode()
                import re
                versions = [tuple(map(int,v.split('.'))) for v in re.findall(r'GLIBC_([0-9.]+)',info)]
                self.assertLessEqual(max(versions),(2,34))

    def test_bad_plugin_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(powm,'ROOT',Path(tmp)), patch.object(powm,'DIGESTS',{}):
            (powm.ROOT/'low-la.sha256').write_text('0'*64+'  libpowm-la.so\n')
            (powm.ROOT/'libpowm-la.so').write_bytes(b'wrong')
            with self.assertRaises(RuntimeError):
                powm.verify(False,True)

    def test_host_wait_success_and_error(self):
        cpp = r'''
#include "wait.hpp"
#include <cassert>
#include <vector>
int main() {
  for (int end : {0, 99}) {
    int calls=0;
    std::vector<unsigned> delays;
    int status=powm_wait::until_ready([&](){return ++calls==9 ? end : 34;},
        [&](unsigned us){delays.push_back(us);},34,2000);
    assert(status==end && calls==9);
    assert((delays==std::vector<unsigned>{125,250,500,1000,2000,2000,2000,2000}));
  }
  assert(powm_wait::until_ready([](){return 0;},[](unsigned){assert(false);},34,500)==0);
}'''
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'wait'
            subprocess.run(['g++','-std=c++17','-Wall','-Werror','-I',str(BASE/'cuda'),
                            '-o',str(out),'-x','c++','-'],input=cpp.encode(),check=True)
            subprocess.run([str(out)],check=True,timeout=2)
