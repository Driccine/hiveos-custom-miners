"""Stratum client for TCASH Equihash. One connection for all NVIDIA cards."""
from collections import deque
import json
import os
import re
import time

import proof


class PoolError(Exception):
    pass


class FatalError(Exception):
    pass


def ishex(value, size):
    return isinstance(value, str) and len(value) == 2*size and re.fullmatch('[a-fA-F0-9]+', value)


class Session:
    def __init__(self, conf, sock, accepted, rejected):
        self.conf = conf
        self.sock = sock
        self.login = conf['login']
        self.accepted = accepted
        self.rejected = rejected
        self.pending = {}
        self.counter = 2
        self.job = self.target = self.prefix = None
        self.authorized = False
        self.results = deque(maxlen=10)
        self.last = self.since = time.monotonic()

    def send(self, ident, method, params):
        req = dict(id=ident, method=method, params=params)
        self.sock.sendall(json.dumps(req, separators=(',', ':')).encode() + b'\n')

    def connect(self):
        self.send(1, 'mining.subscribe', ['TCSH-Hive/0.5.0.1', None, self.conf['host'], str(self.conf['port'])])
        self.send(2, 'mining.authorize', [self.login, 'x'])

    @property
    def ready(self):
        return self.authorized and self.job is not None and self.target is not None and self.prefix is not None

    def check_time(self, now):
        if not self.ready and now-self.since > 40:
            raise PoolError('Missing subscription, authorization, job or target')
        if now-self.last > 120 or (self.pending and now-min(p[1] for p in self.pending.values()) > 60):
            raise PoolError('Timeout waiting for pool')

    def receive(self, line):
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            raise PoolError('Malformed JSON')
        if not isinstance(msg, dict):
            raise PoolError('Expected JSON object')
        method, p, rid, result = (msg.get(k) for k in ('method', 'params', 'id', 'result'))
        self.last = time.monotonic()
        if method == 'mining.notify':
            if not (isinstance(p, list) and len(p) >= 7 and isinstance(p[0], str) and len(p[0]) <= 256
                    and all(ishex(v, n) for v, n in zip(p[1:7], (4, 32, 32, 32, 4, 4)))):
                raise PoolError('Invalid mining.notify')
            self.job = (p[0], bytes.fromhex(''.join(p[1:7])), p[5])
        elif method == 'mining.set_target':
            if not isinstance(p, list) or not p or not ishex(p[0], 32):
                raise PoolError('Invalid mining.set_target')
            self.target = bytes.fromhex(p[0])
        elif type(rid) is int and rid == 1:
            if not (isinstance(result, list) and len(result) > 1 and isinstance(result[1], str)
                    and re.fullmatch(r'(?:[a-fA-F0-9]{2}){0,24}', result[1])):
                raise PoolError('Invalid subscription')
            self.prefix = bytes.fromhex(result[1])
        elif type(rid) is int and rid == 2:
            if result is not True:
                raise FatalError('Pool refused address/worker. Check your Mainnet wallet.')
            self.authorized = True
            print('Pool authorized: {}...{}.{}'.format(self.login[:9], self.login.split('.')[0][-6:],
                                                       self.login.split('.')[1]))
        elif type(rid) is int and rid in self.pending:
            idx, sent = self.pending.pop(rid)
            ok = result is True and not msg.get('error')
            self.results.append(ok)
            (self.accepted if ok else self.rejected)[idx] += 1
            print('Share {} ({:.0f} ms) | accepted {} rejected {}'.format(
                'accepted' if ok else 'rejected ' + ascii(msg.get('error'))[:120],
                1000*(self.last-sent), sum(self.accepted), sum(self.rejected)))
            if len(self.results) >= 5 and not any(list(self.results)[-5:]):
                raise FatalError('Five consecutive rejections. Check configuration and GPU stability.')

    def work(self):
        if not self.ready:
            raise PoolError('Missing job or target')
        tail = os.urandom(32-len(self.prefix))
        header = self.job[1] + self.prefix + tail
        return self.job, self.target, header, tail

    def candidate(self, idx, work, sol):
        job, target, header, tail = work
        if job is not self.job or proof.share_hash(header, sol) > min(target, self.target):
            return False
        if not proof.verify(header, sol):
            raise FatalError('Invalid local Equihash proof. Check clocks/VRAM before retrying.')
        if len(self.pending) >= 256:
            raise PoolError('Too many unanswered shares')
        self.counter += 1
        self.pending[self.counter] = (idx, time.monotonic())
        self.send(self.counter, 'mining.submit', [self.login, job[0], job[2], tail.hex(),
                                                (proof.PREFIX + sol).hex()])
        return True

