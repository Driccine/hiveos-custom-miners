"""TCASH HiveOS supervisor. One isolated solver per selected NVIDIA card."""
from collections import deque
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import selectors
import signal
import socket
import subprocess
import sys
import time

import engine
import hive
import proof
from stratum import Session, PoolError, FatalError

CLOCK = time.monotonic
STOP = False


def stop(*unused):
    global STOP
    STOP = True


def discover(conf):
    worker = engine.installed()
    rows = hive.smi()
    engines = {'native': [str(worker)],
               'driver': [sys.executable, '-B', str(hive.ROOT/'driver.py'), str(worker)]}
    for backend in (['native', 'driver'] if conf['backend'] == 'auto' else [conf['backend']]):
        cmd = engines[backend]
        try:
            devices = hive.inventory(cmd, conf['devices'], rows)
        except (RuntimeError, OSError, subprocess.SubprocessError) as err:
            print('Backend {}: {}'.format(backend, err))
            continue
        print('CUDA 12.4 | {} | GPU count {}'.format(backend, len(devices)))
        for d in devices:
            print('GPU {} | {} | PCI {:02x} | CUDA index {} | driver {}'.format(
                d['index'], d['name'], d['bus'], d['cuda'], d['driver']))
        return cmd, devices
    raise FatalError('No matching GPU. Check nvidia-smi, --devices and driver.')


def terminate(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    child.stdin.close()
    child.stdout.close()


def launch(cmd, dev):
    return subprocess.Popen(cmd + ['0', str(dev['cuda'])], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, bufsize=0)


class Card:
    def __init__(self, dev, idx, cmd):
        self.dev = dev
        self.idx = idx
        self.child = launch(cmd, dev)
        self.work = None
        self.started = CLOCK()
        self.buffer = b''
        self.preflight = True
        self.recent = deque()
        self.last = self.started

    def send(self, work):
        self.last = CLOCK()
        self.work = work
        header = proof.V1 if work is None else work[2]
        try:
            self.child.stdin.write(header.hex().encode() + b'\n')
        except BrokenPipeError:
            raise FatalError('GPU {} closed input'.format(self.dev['index']))

    def consume(self, session):
        raw = os.read(self.child.stdout.fileno(), 65536)
        if not raw:
            raise FatalError('GPU {} solver exited'.format(self.dev['index']))
        self.buffer += raw
        while b'\n' in self.buffer:
            line, self.buffer = self.buffer.split(b'\n', 1)
            if line == b'done':
                if self.preflight:
                    self.preflight = False
                    self.started = CLOCK()
                    print('GPU {} CUDA self-test OK'.format(self.dev['index']))
                    if session is None:
                        return
                self.send(session.work())
            elif line.startswith(b'solution ') and len(line) == 9+2*proof.SIZE:
                sol = bytes.fromhex(line[9:].decode('ascii'))
                if self.preflight:
                    if not proof.verify(proof.V1, sol):
                        raise FatalError('GPU {} returned bad test proof'.format(self.dev['index']))
                    continue
                second = int(CLOCK())
                if not self.recent or self.recent[-1][0] != second:
                    self.recent.append([second, 0])
                self.recent[-1][1] += 1
                if session.candidate(self.idx, self.work, sol):
                    print('GPU {} share submitted'.format(self.dev['index']))
            else:
                raise FatalError('Unexpected CUDA worker output')
        if len(self.buffer) > 4096:
            raise FatalError('Oversized GPU output')

    def rate(self, now):
        while self.recent and self.recent[0][0] < int(now)-59:
            self.recent.popleft()
        if self.preflight or now-self.last > 12:
            return 0
        return round(sum(c for _, c in self.recent) / max(1.0, min(60.0, now-self.started)), 2)


class Manager:
    def __init__(self, conf, cmd, devices):
        self.conf, self.cmd, self.devices = conf, cmd, devices
        self.ok, self.bad = [0]*len(devices), [0]*len(devices)
        self.start = self.last_stats = self.last_smi = CLOCK()

    def report(self, cards, state):
        now = CLOCK()
        if now-self.last_smi >= 15:
            self.last_smi = now
            try:
                rows = hive.smi()
            except (ValueError, OSError, subprocess.SubprocessError):
                rows = {}
            for d in self.devices:
                for key in ('temp', 'fan', 'power'):
                    d[key] = rows.get(d['uuid'], {}).get(key)
        rates = [c.rate(now) for c in cards] if cards else [0]*len(self.devices)
        data = hive.snapshot(self.devices, now-self.start, rates, self.ok, self.bad, state)
        hive.atomic(hive.SNAP, data)
        self.last_stats = now
        details = ' | '.join('GPU{} {:.2f}'.format(g['index'], n) for g, n in zip(self.devices, rates))
        print('{} | {} | total {:.2f} Sol/s | accepted {} rejected {}'.format(
            state, details, sum(rates), sum(self.ok), sum(self.bad)))

    def loop(self, sock):
        with ExitStack() as cleanup:
            sel = cleanup.enter_context(selectors.DefaultSelector())
            session = None
            if sock is not None:
                session = Session(self.conf, sock, self.ok, self.bad)
                sel.register(sock, selectors.EVENT_READ, None)
                session.connect()
            cards, buf = [], b''
            while not STOP:
                if not cards and (session is None or session.ready):
                    for idx, dev in enumerate(self.devices):
                        if STOP:
                            return
                        card = Card(dev, idx, self.cmd)
                        cleanup.callback(terminate, card.child)
                        cards.append(card)
                        sel.register(card.child.stdout, selectors.EVENT_READ, card)
                        card.send(None)
                for key, _ in sel.select(0.5):
                    if STOP:
                        return
                    if key.data is None:
                        chunk = sock.recv(65536)
                        if not chunk:
                            raise PoolError('Pool closed connection')
                        buf += chunk
                        while b'\n' in buf:
                            line, buf = buf.split(b'\n', 1)
                            if len(line) > 65536:
                                raise PoolError('Oversized message')
                            if line.strip():
                                session.receive(line)
                        if len(buf) > 65536:
                            raise PoolError('Oversized message')
                    else:
                        key.data.consume(session)
                now = CLOCK()
                if any(now-c.last > 75 for c in cards):
                    raise FatalError('GPU did not finish in 75 s')
                if session is None:
                    if cards and all(not c.preflight for c in cards):
                        return
                else:
                    session.check_time(now)
                    if now-self.last_stats >= 5:
                        self.report(cards, 'mining' if cards else 'authorizing')

    def run(self):
        conf = self.conf
        failures = 0
        while not STOP:
            self.report([], 'connecting')
            since = CLOCK()
            print('Stratum {}:{}'.format(conf['host'], conf['port']))
            try:
                with socket.create_connection((conf['host'], conf['port']), timeout=12) as sock:
                    sock.settimeout(8)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    self.loop(sock)
            except (OSError, PoolError) as err:
                if STOP:
                    return
                failures = 1 if CLOCK()-since > 60 else min(5, failures+1)
                delay = min(60, 3 * 2**(failures-1))
                print('Pool error: {}. Reconnect in {} s'.format(err, delay))
                self.report([], 'reconnecting')
                for _ in range(2*delay):
                    if STOP:
                        return
                    time.sleep(.5)


def main():
    os.environ['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGHUP, stop)
    path = Path(sys.argv[2])
    if not path.is_file():
        raise FatalError('Missing config.json. Check the TCSH wallet and reapply the Flight Sheet.')
    conf = json.loads(path.read_text())
    with (hive.ROOT/'miner.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise FatalError('TCSH already running')
        hive.remove(hive.SNAP)
        proof.selftest()
        print('TCSH {} | Equihash 200,9 BLAKE3 | NVIDIA only'.format(hive.VERSION))
        cmd, devices = discover(conf)
        mgr = Manager(conf, cmd, devices)
        try:
            if sys.argv[1] == 'check':
                mgr.loop(None)
            elif sys.argv[1] == 'run':
                mgr.run()
            else:
                raise FatalError('Expected run or check')
        finally:
            hive.remove(hive.SNAP)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, FatalError, ValueError, KeyError, subprocess.SubprocessError) as err:
        sys.exit('TCSH: ' + str(err))

