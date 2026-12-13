import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

TOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOP/'hiveos'))
import hive
import miner
import driver
import engine
import proof
import stratum

ADDRESS = 'tcpq1' + 'a'*52   # syntactic placeholder, no actual funds
SOL = bytes.fromhex((TOP/'tests/proof.hex').read_text())
JOB = ['jobA'] + [proof.V1[i:j].hex() for i, j in [(0,4),(4,36),(36,68),(68,100),(100,104),(104,108)]] + [True]
MESSAGES = [{'id': 1, 'result': [[], '00000000']}, {'id': 2, 'result': True},
            {'method':'mining.set_target','params':['ff'*32]}, {'method':'mining.notify','params':JOB}]


class Wire:
    def __init__(self):
        self.sent = []

    def sendall(self, buf):
        self.sent.append(json.loads(buf))


class Tests(unittest.TestCase):
    def setUp(self):
        self.conf = hive.configuration(ADDRESS+'.rig', hive.POOL, '', '')
        self.sock = Wire()
        self.s = stratum.Session(self.conf, self.sock, [0], [0])
        self.s.connect()
        for m in MESSAGES:
            self.s.receive(json.dumps(m))

    def test_blake3_and_equihash(self):
        proof.selftest()
        self.assertTrue(proof.verify(proof.V1, SOL))
        self.assertFalse(proof.verify(proof.V1[:-1]+b'\x01', SOL))
        self.assertFalse(proof.verify(proof.V1, bytes(1344)))
        self.assertEqual(proof.share_hash(proof.V1, SOL).hex(),
                         'a776a06f79f65a6cb24fd8ca5eef7c22f2e28b5496e5d7bac2bee15d0d5dd359')
        x = int.from_bytes(SOL, 'big')
        ids = [(x >> (21*i)) & 0x1fffff for i in range(511,-1,-1)]
        self.assertEqual(driver.pack(ids[::-1]), SOL)

    def test_valid_submit_and_ack(self):
        self.assertTrue(self.s.ready)
        self.assertEqual(self.sock.sent[1]['params'], [ADDRESS+'.rig','x'])
        with patch.object(os, 'urandom', return_value=proof.V1[-28:]):
            w = self.s.work()
        self.assertEqual(w[2], proof.V1)
        self.assertTrue(self.s.candidate(0, w, SOL))
        self.assertEqual(self.sock.sent[-1]['params'], [ADDRESS+'.rig', 'jobA', JOB[5],
                                                        proof.V1[-28:].hex(), 'fd4005'+SOL.hex()])
        self.assertEqual(self.s.accepted, [0])
        self.s.receive('{"result":true,"id":3}')
        self.s.receive('{"result":true,"id":3}')
        self.assertEqual(self.s.accepted, [1])

    def test_rejection_and_old_work(self):
        w = self.s.work()
        self.s.receive(json.dumps(MESSAGES[-1]))
        self.assertFalse(self.s.candidate(0, w, SOL))
        self.s.target = bytes(32)
        self.assertFalse(self.s.candidate(0, self.s.work(), SOL))
        self.s.pending[22] = (0, time.monotonic())
        self.s.receive('{"id":22,"result":false,"error":[21,"stale"]}')
        self.assertEqual(self.s.rejected, [1])
        self.assertEqual(len(self.sock.sent), 2)

    def test_no_submission_on_bad_proof(self):
        with self.assertRaises(stratum.FatalError):
            self.s.candidate(0, self.s.work(), bytes(1344))
        self.assertEqual(len(self.sock.sent), 2)

    def test_parser(self):
        for bad in ['{}x', '[]','{"method":"mining.notify","params":[]}',
                    '{"method":"mining.set_target","params":["ab"]}', '{"id":1,"result":[null,"12x"]}']:
            with self.assertRaises(stratum.PoolError):
                self.s.receive(bad)
        with self.assertRaises(stratum.FatalError):
            self.s.receive('{"id":2,"result":false}')
        with self.assertRaises(stratum.PoolError):
            self.s.check_time(time.monotonic()+130)

    def test_invalid_flight_sheet(self):
        for a,p,e in [('%WAL%','',''),('tcpqtest1'+'x'*50,'',''),(ADDRESS+'.bad.worker','',''),
                      (ADDRESS,'pool.tcash.one:3333',''),(ADDRESS,'','--devices 1,1'),
                      (ADDRESS, 'stratum+tcp://foo:password@pool.tcash.one:3334', '')]:
            with self.assertRaises(ValueError):
                hive.configuration(a,p,e,'rig')
        with self.assertRaises(SystemExit), patch('sys.stderr',io.StringIO()):
            hive.configuration(ADDRESS, '', '--worker $(id)', 'rig')

    def test_sourced_hive_config(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td)/'config'
            cmd = ('CUSTOM_TEMPLATE='+ADDRESS+'.%WORKER_NAME%; WORKER_NAME=rig7; '
                   'CUSTOM_URL=pool.tcash.one:3334; CUSTOM_USER_CONFIG="--devices 0,2"; '
                   'CUSTOM_CONFIG_FILENAME="$1"; source hiveos/h-config.sh')
            subprocess.run(['bash','-ec',cmd,'test',str(cfg)], cwd=TOP, check=True)
            data = json.loads(cfg.read_text())
            self.assertEqual(data['login'], ADDRESS+'.rig7')
            self.assertEqual(data['devices'], [0,2])
            r = subprocess.run(['bash','-ec',cmd.replace(ADDRESS,'bad'),'test',str(cfg)], cwd=TOP)
            self.assertNotEqual(r.returncode,0)
            self.assertFalse(cfg.exists())

    def test_stats_script(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ['hive.py','h-stats.sh']:
                shutil.copyfile(str(TOP/'hiveos'/name), str(root/name))
            row = hive.snapshot([dict(index=1,bus=10,temp=58),dict(index=2,bus=17)],
                                87, [111.25,222.75], [1,2], [1,0], 'mining')
            def stats():
                return subprocess.check_output(['bash','-ec','source ./h-stats.sh; echo "$khs $stats"'],
                                                cwd=td).decode().strip()
            self.assertEqual(stats(), '0 null')
            hive.atomic(root/'status.json',row)
            rate, details = stats().split(' ',1)
            self.assertAlmostEqual(float(rate), .334)
            self.assertEqual(json.loads(details)['ar'], [3,1])
            self.assertEqual(json.loads(details)['bus_numbers'],[10,17])
            row['ts'] -= 50
            hive.atomic(root/'status.json',row)
            self.assertEqual(stats(), '0 null')
            (root/'status.json').write_text('oops')
            self.assertEqual(stats(), '0 null')

    def test_indices(self):
        out = ('0 '+'a'*32+' card\n1 '+'b'*32+' card\n').encode()
        with patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0,out,b'')):
            rows = {'a'*32:dict(index=2), 'b'*32:dict(index=0)}
            self.assertEqual(hive.inventory(['test'],[0],rows)[0]['cuda'],1)
            with self.assertRaises(RuntimeError):
                hive.inventory(['test'],[0,1],rows)

    def test_sockets_and_two_solver_processes(self):
        # Real pipes and socket pair, fixed offline vector, no external traffic.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root/'mock.py'
            target.write_text('import sys,time\nfor line in sys.stdin:\n'
                              ' assert line.strip() == "'+proof.V1.hex()+'"\n'
                              ' print("solution '+SOL.hex()+'")\n'
                              ' print("done", flush=True)\n time.sleep(.025)\n')
            gpus = [dict(index=i,cuda=i,bus=10+i) for i in range(2)]
            mgr = miner.Manager(self.conf,[sys.executable,str(target)],gpus)
            a, b = socket.socketpair()
            with a,b,patch.object(hive,'SNAP',root/'status'),patch.object(os,'urandom',return_value=proof.V1[-28:]):
                b.settimeout(4)
                def peer():
                    with b.makefile('rb') as f:
                        f.readline()
                        f.readline()
                        for m in MESSAGES:
                            raw = (json.dumps(m)+'\n').encode()
                            b.sendall(raw[:4])
                            b.sendall(raw[4:])
                        for i in range(2):
                            data = json.loads(f.readline())
                            b.sendall((json.dumps(dict(id=data['id'],result=True))+'\n').encode())
                        b.shutdown(socket.SHUT_WR)
                th = threading.Thread(target=peer,daemon=True)
                th.start()
                with self.assertRaises(stratum.PoolError):
                    mgr.loop(a)
                th.join(3)
                self.assertFalse(th.is_alive())
                self.assertEqual(sum(mgr.ok),2)

    def test_termination(self):
        p = subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)'],
                             stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        miner.terminate(p)
        self.assertIsNotNone(p.poll())

    def test_reconnect_after_disconnect(self):
        gpus = [dict(index=1,cuda=0,bus=10)]
        mgr = miner.Manager(self.conf,['unused'],gpus)
        calls = []
        def connect(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                miner.stop()
            raise ConnectionError('offline')
        with patch.object(miner, 'STOP', False), patch.object(mgr,'report'), \
                patch.object(time,'sleep'), patch.object(socket,'create_connection',side_effect=connect):
            mgr.run()
            self.assertEqual(len(calls), 2)

