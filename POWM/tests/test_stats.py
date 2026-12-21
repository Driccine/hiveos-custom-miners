import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


HIVE = Path(__file__).resolve().parents[1] / 'hiveos'
sys.path.insert(0, str(HIVE))
import powm_stats as stats


SPEED = 'speed GPU0 1.22 MH/s, GPU2 321.54 kH/s, GPU4 545 H/s | accepted 17, rejected 1, blocks 0'
MAPPING = {i: {"pci": "0000:{:02x}:00.0".format(bus)} for i, bus in ((0,1),(2,10),(4,43))}
class StatsTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.log = Path(work.name) / 'powm test.log'
        self.now = int(time.time())
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('CUDA_VISIBLE_DEVICES', None)
        mapping = patch.object(stats.gpu_map, 'load', return_value=MAPPING)
        mapping.start()
        self.addCleanup(mapping.stop)
        smi = patch.object(stats, 'sensors', return_value=[(53,44),(59,0),(62,None)])
        self.smi = smi.start()
        self.addCleanup(smi.stop)

    def line(self, message, age=0):
        return time.strftime(stats.STAMP, time.localtime(self.now - age)) + ' ' + message + '\n'

    def test_sparse_cards_and_units(self):
        self.log.write_text(self.line('PowMachina miner 1.0.2', 500) + self.line(SPEED, 450) +
                            self.line('PowMachina miner 1.0.2', 105) +
                            self.line(SPEED, 35) + self.line(SPEED.replace('17,', '18,'), 5))
        khs, raw = stats.read_stats(self.log).split(' ', 1)
        self.assertAlmostEqual(float(khs), 1542.085)
        data = json.loads(raw)
        self.assertEqual(data['hs'], [1220000, 321540, 545])
        self.assertEqual(data['hs_units'], 'hs')
        self.assertEqual(data['algo'], 'MachinaHash-G')
        self.assertEqual(data['ver'], '1.0.2_hive.3')
        self.assertEqual(data['ar'], [18, 1])
        self.assertEqual(data['bus_numbers'], [1, 10, 43])
        self.assertEqual(data['temp'], [53, 59, 62])
        self.assertEqual(data['fan'], [44, 0, None])
        self.assertEqual(stats.latest(self.log, self.now)['uptime'], 105)

    def test_missing_stopped_restarted_or_truncated(self):
        self.assertEqual(stats.read_stats(self.log), '0 null')
        for suffix in ('stopped — accepted 17, rejected 1, blocks 0', 'PowMachina miner 1.0.2',
                       'speed GPU0 10 kH/s | accepted 6, rejected'):
            self.log.write_text(self.line(SPEED) + self.line(suffix))
            self.assertEqual(stats.read_stats(self.log), '0 null')
        self.log.write_text('')
        self.assertEqual(stats.read_stats(self.log), '0 null')
        self.smi.assert_not_called()

    def test_stale_or_invalid(self):
        for report in (self.line(SPEED, 76), self.line(SPEED, -30),
                       self.line(SPEED.replace('GPU4', 'GPU0')),
                       self.line(SPEED.replace('1.22', 'NaN')),
                       self.line(SPEED.replace('GPU0', 'CPU')),
                       self.line(SPEED.replace('545', '-1'))):
            self.log.write_text(report + self.line('new job'))
            self.assertEqual(stats.read_stats(self.log), '0 null')
        self.log.write_text(self.line(SPEED))
        os.utime(str(self.log), (self.now - 90, self.now - 90))
        self.assertEqual(stats.read_stats(self.log), '0 null')
        self.smi.assert_not_called()

    def test_no_smi_preserves_report_and_real_zero(self):
        self.log.write_text(self.line('PowMachina miner v1.0.2', 250) + 'x' * stats.TAIL + '\n' +
                            self.line('speed GPU3 0 H/s | accepted 0, rejected 0, blocks 0'))
        data = stats.latest(self.log, self.now)
        self.assertEqual(data['hs'], [0])
        self.assertEqual(data['uptime'], 250)
        self.assertFalse({'temp', 'fan', 'bus_numbers'}.intersection(data))

    def test_cuda_mask_does_not_override_active_mapping(self):
        os.environ['CUDA_VISIBLE_DEVICES'] = '4,0,2'
        self.assertEqual(stats.telemetry([0, 2])['bus_numbers'], [1, 10])
        self.assertEqual(stats.telemetry([3]), {})

    def test_sourced_nonexported_log_and_reset(self):
        self.log.write_text(self.line(SPEED))
        env = dict(os.environ, PATH='/usr/bin:/bin')
        env.pop('CUSTOM_LOG_BASENAME', None)
        out = subprocess.run(
            ['bash', '-euc', '''
                CUSTOM_LOG_BASENAME=$1
                source "$2"
                echo "$khs $stats"
                : > "$1.log"
                source "$2"
                echo "$khs $stats"
            ''', 'bash', str(self.log.with_suffix('')), str(HIVE / 'h-stats.sh')],
            cwd=str(self.log.parent), env=env, check=True, stdout=subprocess.PIPE)
        first, reset = out.stdout.decode().splitlines()
        self.assertEqual(json.loads(first.split(' ', 1)[1])['ar'], [17, 1])
        self.assertEqual(reset, '0 null')


if __name__ == '__main__':
    unittest.main()
