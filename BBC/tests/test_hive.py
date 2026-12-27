"""Offline test of a clean install from the packaged adapter. Only mock UI processes run."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tarfile
import tempfile
import time
import unittest

BASE = Path(__file__).resolve().parents[1]
ASSET = 'bbclan-0.1.2_hive.2.tar.gz'
SHEET = json.loads(Path(os.environ.get('BBC_TEST_SHEET', BASE / 'Flight-Sheet-BBC.json')).read_text())
ITEM = SHEET['items'][0]
CONFIG = ITEM['miner_config']
TARGET = CONFIG['url'] if 'BBC_TEST_SHEET' in os.environ else '10.24.11.8:3333'
# Deliberately invalid checksum. Only the test double accepts this.
WAL = 'bbc1q' + 'p' * 58


def until(predicate, seconds=17):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError('timed out waiting for expected adapter state')


class Hive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.m = self.root / 'bbclan'
        self.stats = self.m / 'state.json'
        self.cfg = self.m / 'config.json'
        self.failfile = self.root / 'fail'
        self.events = self.root / 'test.jsonl'
        self.env = dict(os.environ, BBC_TEST_LOG=str(self.events), BBC_TEST_FAIL=str(self.failfile))
        sp.run(['tar', 'xzf', str(BASE/'dist'/ASSET)], cwd=self.root, check=True)
        manifest = self.m / 'h-manifest.conf'
        manifest.write_text(manifest.read_text().replace('/hive/miners/custom', str(self.root))
                            .replace('/var/log/miner', str(self.root)))
        # In this temporary extraction only, swap the pinned upstream hash for the fixture.
        cache = self.m / '.cache'
        cache.mkdir()
        tgz = cache / 'miner.tgz'
        with tarfile.open(str(tgz), 'w:gz') as f:
            f.add(str(BASE/'tests/mock_ui.py'), arcname='bbc-pool-miner-ui')
        sha = hashlib.sha256(tgz.read_bytes()).hexdigest()
        prep = self.m/'prepare.sh'
        prep.write_text(re.sub(r'(?<=download .cache/miner.tgz )[a-f0-9]{64}', sha, prep.read_text()))
        curl = self.root/'curl'
        curl.write_text('#!/bin/sh\nexit 1\n')
        curl.chmod(0o755)
        self.env['PATH'] = str(self.root) + ':' + self.env['PATH']

    def bash(self, cmd, *args, check=True):
        return sp.run(['bash','-ec', cmd, 'test', *args], cwd=self.m, env=self.env,
                      stdout=sp.PIPE, stderr=sp.STDOUT, universal_newlines=True, check=check)

    def config(self, address=WAL, url=TARGET, extra=CONFIG['user_config'], check=True):
        return self.bash('source ./h-manifest.conf; CUSTOM_TEMPLATE=$1; CUSTOM_URL=$2; '
                         'CUSTOM_USER_CONFIG=$3; RIG_NAME=Test-01; source ./h-config.sh',
                         address, url, extra, check=check)

    def read_stats(self):
        result = self.bash('MINER_DIR=$1; source ./h-stats.sh; echo "$khs"; echo "$stats"', str(self.root))
        total, data = result.stdout.strip().splitlines()
        return float(total), json.loads(data)

    def test_sheet(self):
        self.assertEqual(ITEM['miner_alt'], CONFIG['miner'])
        self.assertEqual(CONFIG['template'], '%WAL%')
        self.assertEqual(ITEM['pool_urls'], [CONFIG['url']])
        self.assertFalse(ITEM['pool_ssl'])
        self.assertEqual(ITEM['pool'], 'configure_in_miner')
        self.assertEqual(CONFIG['algo'], 'progpow')
        self.assertEqual(CONFIG['pass'], 'x')
        self.assertEqual(CONFIG['user_config'], '--devices all')
        if 'BBC_TEST_SHEET' not in os.environ:
            self.assertEqual(CONFIG['url'], '192.0.2.1:3333')
            self.assertNotEqual(self.config(url=CONFIG['url'], check=False).returncode, 0)
        self.assertEqual(CONFIG['install_url'].rsplit('/',1)[1], ASSET)
        self.assertEqual(CONFIG['miner'], ASSET.split('-')[0])
        self.config()
        self.assertEqual(json.loads(self.cfg.read_text())['address'], WAL)
        self.assertEqual(json.loads(self.cfg.read_text())['pool'], TARGET)
        self.config(extra='--devices 1,0')
        self.assertEqual(json.loads(self.cfg.read_text())['devices'], [1,0])
        for bad in [dict(address='%WAL%'), dict(address='t'+WAL), dict(address=WAL+'.rig'),
                    dict(address='bbc1'+'q'*59), dict(url='pool.blazarforce.net:3334'),
                    dict(extra='--devices 0,0'), dict(extra='--backend cpu'), dict(extra='--devices all; id')]:
            self.assertNotEqual(self.config(check=False, **bad).returncode, 0)
            self.assertFalse(self.cfg.exists())

    def test_stratum_only_on_private_lan(self):
        for endpoint in ['10.0.0.20:3333','172.16.0.20:3333','172.31.0.20:3333','192.168.10.9:3333']:
            self.config(url='stratum+tcp://' + endpoint + '/')
            self.assertEqual(json.loads(self.cfg.read_text())['pool'], endpoint)
        for url in ['pool.blazarforce.net:3333','127.0.0.1:3333','172.32.0.1:3333','8.8.8.8:3333',
                    '169.254.1.1:3333','10.0.0.1:8645','10.0.0.1:18645','10.0.0.1:3334',
                    '192.168.0.999:3333','10.0.1.1:3333,10.0.1.2:3333','10.0.1.1:3333/rpc',
                    '010.0.0.9:3333','stratum+ssl://10.0.0.5:3333','', '10.0.0.1:3333; id']:
            self.assertNotEqual(self.config(url=url, check=False).returncode, 0, url)
            self.assertFalse(self.cfg.exists())

    def test_revalidate_before_launch(self):
        self.config()
        data = json.loads(self.cfg.read_text())
        data['pool'] = 'pool.blazarforce.net:3333'
        self.cfg.write_text(json.dumps(data))
        self.assertNotEqual(self.bash('./h-run.sh', check=False).returncode, 0)
        self.assertFalse(self.events.exists())

    def test_stale(self):
        self.stats.write_text(json.dumps({'ts':time.time()-50, 'stats':{'hs':[50], 'hs_units':'hs'}}))
        self.assertEqual(self.read_stats(), (0,None))
        self.stats.write_text('broken')
        self.assertEqual(self.read_stats(), (0,None))

    def test_preflight(self):
        self.assertIn('OpenCL 0', self.bash('./h-check.sh').stdout)
        self.assertNotIn('"start"', self.events.read_text())

    def test_corrupt_download(self):
        (self.m/'.cache/miner.tgz').write_text('corrupt')
        self.assertNotEqual(self.bash('./prepare.sh', check=False).returncode, 0)
        self.assertFalse((self.m/'.cache/bbc-pool-miner-ui').exists())

    def test_nvidia_only(self):
        self.config(extra='--devices 2')
        result = self.bash('./h-run.sh', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('"start"', self.events.read_text())

    def test_mining_and_stop(self):
        self.config()
        p = sp.Popen(['./h-run.sh'], cwd=self.m, env=self.env, stdout=sp.PIPE, stderr=sp.STDOUT)
        try:
            until(lambda: self.stats.exists() or p.poll() is not None)
            self.assertIsNone(p.poll())
            total, stats = self.read_stats()
            self.assertEqual(total, 30000)
            self.assertEqual(stats['hs'], [10000000,20000000])
            self.assertEqual(stats['ar'], [7,2])
            self.assertEqual(stats['uptime'], 60)
            self.assertEqual(stats['ver'], '0.1.2_hive.2')
            self.assertNotEqual(self.bash('./h-run.sh', check=False).returncode, 0)
            self.failfile.touch()
            until(lambda: not self.stats.exists())
            self.assertEqual(self.read_stats(), (0,None))
            self.failfile.unlink()
            until(self.stats.exists)
        finally:
            p.terminate()
            output = p.communicate(timeout=10)[0].decode()
            if p.returncode:
                print(output)
        self.assertEqual(p.returncode, 0)
        self.assertNotIn('#n=',output)
        self.assertNotIn(WAL,output)
        self.assertFalse(self.stats.exists())
        events = [json.loads(x) for x in self.events.read_text().splitlines()]
        starts = [e['settings'] for e in events if e['event']=='start']
        self.assertEqual([x['worker'] for x in starts], ['Test-01-g0','Test-01-g1'])
        self.assertIn(TARGET + ' | Test-01-g0 | OpenCL', output)
        self.assertNotIn('pool.blazarforce.net', output)
        self.assertTrue(all(x['address']==WAL and x['backend']=='opencl' and x['pool']==TARGET and not x['tls']
                            for x in starts))
        stops = [e['pid'] for e in events if e['event']=='stop']
        self.assertEqual(len(set(stops)), 2)
        for pid in stops:
            self.assertFalse(Path('/proc/%d'%pid).exists())


if __name__ == '__main__':
    unittest.main()
