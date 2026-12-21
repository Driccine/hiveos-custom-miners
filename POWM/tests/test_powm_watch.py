"""Simulations locales sans nœud, GPU, wallet ni accès réseau."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('watch', Path(__file__).resolve().parents[1] / 'tools' / 'powm-watch.py')
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

NODE = dict(network='mainnet', height=301, applied_height=300, best_known=304, synced=False,
            trusted_work=True, degraded=False, peers=5)
ADDR = 'powm1q' + 'p' * 58


def worker(name='demo', since=12345, ok=8, refused=0, blocks=0, rate=856123):
    return dict(worker=name, remote='127.0.0.1', since=since, lanes=['G'], accepted=ok,
                rejected=refused, blocks=blocks, hashrate_g=rate)


def sample(monitor, *rigs):
    return monitor.sample(NODE, dict(workers=rigs or None))


class TestMonitor(unittest.TestCase):
    def test_isolated_endpoint(self):
        with patch.object(watch.http.client, 'HTTPConnection') as conn:
            c = conn.return_value
            r = c.getresponse.return_value
            r.status, r.read.return_value = 200, b'{"id":1,"result":{"count":5}}'
            self.assertEqual(watch.rpc("getstratuminfo"), {"count": 5})
            conn.assert_called_once_with("127.0.0.1", 7697, timeout=5)
            self.assertEqual(c.request.call_args.args[0:2], ('POST', '/'))
            self.assertEqual(json.loads(c.request.call_args.args[2])["method"], "getstratuminfo")
            c.close.assert_called_once()
            r.read.return_value = b'{"error":{"code":3,"message":"stratum is off"}}'
            with self.assertRaisesRegex(RuntimeError, 'stratum is off'):
                watch.rpc("getstratuminfo")
            r.status = 403
            with self.assertRaisesRegex(RuntimeError, '403'):
                watch.rpc("getstratuminfo")

    def test_delta_and_lag(self):
        m = watch.Monitor()
        rec = sample(m, worker(), worker('autre', rate=450000))
        self.assertEqual(rec['lag'], 4)
        self.assertEqual(rec['gpu_mhs'], 1.306123)
        self.assertEqual(rec['observed']['accepted'], 0)
        self.assertIsNone(rec['workers'][0]['delta'])
        rec2 = sample(m, worker(ok=11, refused=1, blocks=1), worker('autre', ok=10))
        self.assertEqual(rec2['observed'], dict(reconnects=0, accepted=5, rejected=1, blocks=1))
        self.assertIn('+3/+1/+1', watch.line(dict(time="t", **rec2)))
        self.assertEqual(rec['observed']['accepted'], 0)

    def test_reconnect_filter_and_return(self):
        m = watch.Monitor('demo')
        rec = sample(m, worker(), worker('autre'))
        self.assertEqual(len(rec['workers']), 1)
        rec = sample(m, worker(since=12350, ok=89))
        self.assertEqual(rec['workers'][0]['state'], 'reconnexion')
        rec = sample(m, worker(since=12350, ok=0))
        self.assertEqual(rec['observed']['reconnects'], 2)
        self.assertEqual(sample(m)['workers'], [])
        rec = sample(m, worker(since=12368, ok=5))
        self.assertEqual(rec['observed']['accepted'], 0)
        self.assertEqual(rec['observed']['reconnects'], 3)

    def test_duplicate_and_invalid_labels(self):
        m = watch.Monitor()
        rec = sample(m, worker(), worker(), dict(worker('pending'), lanes=None))
        self.assertEqual([x['state'] for x in rec['workers']], ['doublon', 'doublon'])
        self.assertIsNone(sample(m, worker(ok=50))['workers'][0]['delta'])
        self.assertNotIn('\x1b', sample(m, worker('\x1b[2J'))['workers'][0]['rig'])

    def test_log(self):
        stale = b'2026/12/21 01:02:03 stratum: block from fake/demo rejected by node: too late (stale)\n'
        found = b'stratum: BLOCK FOUND by demo (fake), lane G, height 100\n'
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'node.log'
            p.write_bytes(stale)
            log = watch.Log(p, 'demo')
            self.assertEqual(log.poll(), {})
            with p.open('ab') as stream:
                stream.write(stale + found + stale.replace(b'demo', b'other') + found[:-1])
            self.assertEqual(log.poll(), dict(stale=1, found=1))
            self.assertEqual(log.poll(), dict(stale=1, found=1))
            with p.open('ab') as stream:
                stream.write(b'\n')
            self.assertEqual(log.poll(), dict(stale=1, found=2))
            p.rename(p.with_suffix('.old'))
            p.write_text('stratum: share from fake/demo refused by node: stale\n'
                         'stratum: block from fake/demo rejected by node: invalid\n')
            self.assertEqual(log.poll(), dict(stale=1, found=2, share_refused=1, block_refused=1))
            self.assertTrue(log.changed)

    def test_optional_credit(self):
        row = dict(address=ADDR, amount_cogs=987654321, last_share=303, paid_at=200)
        with patch.object(watch, 'rpc', return_value=dict(credits=[row], height=305)):
            self.assertEqual(watch.credits(ADDR)['pending_cogs'], row['amount_cogs'])
            self.assertEqual(watch.credits('different')['pending_cogs'], 0)

    def test_jsonl_cli(self):
        replies = [NODE, dict(workers=[worker()]), OSError('credits failed'), OSError('offline'),
                   NODE, dict(workers=[worker(ok=9)]), dict(credits=[], height=501)]
        output = io.StringIO()
        with patch.object(watch, 'rpc', side_effect=replies), \
             patch.object(watch.time, 'monotonic', side_effect=[0, 0, 5, 10, 10]), \
             patch.object(watch.time, 'sleep'), contextlib.redirect_stdout(output):
            self.assertEqual(watch.main(['--jsonl','--duration','10','--address',ADDR]), 0)
        rows = [json.loads(row) for row in output.getvalue().splitlines()]
        self.assertNotIn(ADDR, output.getvalue())
        self.assertIn('credits failed', rows[0]['warning'])
        self.assertEqual(rows[1]['error'], 'offline')
        self.assertEqual(rows[-1]['summary']['observed']['accepted'], 1)
        self.assertEqual(rows[-1]['summary']['rpc_errors'], 1)
        self.assertEqual(rows[-1]['summary']['samples'], 2)


if __name__ == '__main__':
    unittest.main()
