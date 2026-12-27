#!/usr/bin/env python3
"""Loopback-only BBC v0.1.2 UI test double. No connection to a pool or GPU."""
import argparse, json, os, re, secrets, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--version', '-V', action='version', version='bbc-pool-miner-ui 0.1.0')
p.add_argument('--port', type=int, default=0)
p.add_argument('--no-browser', action='store_true')
p.add_argument('--data-dir', type=Path, required=True)
a = p.parse_args()
a.data_dir.mkdir(parents=True, exist_ok=True)
nonce, token, expiry = secrets.token_hex(16), secrets.token_hex(32), time.monotonic() + 60
used = running = False
cfg = dict(pool='pool.blazarforce.net:3333', tls=False, address='', worker='rig1',
           backend='opencl', threads=1, device=0)
gpu = dict(opencl_linked=True, cuda_linked=False, opencl=[
    'NVIDIA GeForce RTX 3060 (12288 MiB, max alloc 3072 MiB)',
    'NVIDIA GeForce RTX 3070 Ti (8192 MiB, max alloc 2048 MiB)',
    'AMD Radeon RX 6800 (16384 MiB, max alloc 4096 MiB)'],
    opencl_error=None, cuda=[], cuda_error='CUDA not compiled')

def event(name):
    if os.getenv('BBC_TEST_LOG'):
        with open(os.environ['BBC_TEST_LOG'], 'a') as f:
            f.write(json.dumps(dict(event=name, pid=os.getpid(), settings=cfg)) + '\n')

def address_ok(addr):
    return isinstance(addr, str) and bool(re.fullmatch(r'bbc1[a-z0-9]{1,124}', addr))

def snapshot():
    d = cfg['device']
    m = dict(state='mining' if running else 'idle', status='Mining' if running else 'Idle', **cfg)
    m.update(hashrate=1e7*(1+d) if running else 0, accepted=3+d if running else 0,
             rejected=d if running else 0, stale=int(d==0 and running),
             difficulty=65536 if running else 0, height=33642 if running else None,
             job_id='mock-job' if running else None, uptime_secs=60 if running else 0, last_error=None)
    return dict(version='0.1.0', cpu_cores=4, settings=dict(cfg, address_ok=address_ok(cfg['address']),
                address_error=None), miner=m, gpus=gpu, logs=[])

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, payload):
        if isinstance(payload, str):
            payload = dict(error=payload)
        body=json.dumps(payload).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        global used, running
        path, h = self.path, self.headers
        post = self.command=='POST'
        session = post and path=='/api/session'
        if h.get('Host','').lower() not in hosts or h.get('Origin') not in origins:
            return self.send(403, 'forbidden')
        if h.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin'):
            return self.send(403,'forbidden')
        if not session and h.get('x-bbc-token') != token:
            return self.send(401,'forbidden')
        if not post:
            if path!='/api/state':
                return self.send(404,'not found')
            if os.path.isfile(os.getenv('BBC_TEST_FAIL','')):
                event('failure')
                return self.send(503,'simulated failure')
            event('state')
            return self.send(200,snapshot())
        if h.get_content_type()!='application/json':
            return self.send(415,'forbidden')
        n = int(h.get('Content-Length','0'))
        if not 0 <= n <= 16384:
            return self.send(413,'body too large')
        try:
            b=json.loads(self.rfile.read(n) or b'{}')
            if not isinstance(b, dict):
                raise ValueError()
        except ValueError:
            return self.send(400,'bad json')
        if session:
            if set(b) != {'nonce'}:
                return self.send(400,'bad json')
            if used or b['nonce'] != nonce or time.monotonic() > expiry:
                return self.send(401,'invalid or expired nonce')
            used=True
            event('session')
            return self.send(200,dict(token=token))
        if path=='/api/validate-address':
            if set(b) != {'address'}:
                return self.send(400,'bad json')
            return self.send(200,dict(ok=True) if address_ok(b['address']) else
                             dict(ok=False,error='invalid bech32m payout address'))
        if path=='/api/settings':
            if running:
                return self.send(409,'stop mining before changing settings')
            if any(k not in cfg or type(v) is not type(cfg[k]) for k,v in b.items()):
                return self.send(400,'bad json')
            s=dict(cfg, **b)
            if (not re.fullmatch(r'[A-Za-z0-9.-]+:[0-9]{1,5}',s['pool']) or
                (s['address'] and not address_ok(s['address'])) or
                not re.fullmatch(r'[A-Za-z0-9._-]{1,32}',s['worker']) or
                s['backend'] not in ('cpu','cuda','opencl') or not 1<=s['threads']<=256 or
                not 0<=s['device']<=63):
                return self.send(400,'invalid settings')
            cfg.update(s)
        elif path=='/api/mine/start':
            if running or not address_ok(cfg['address']) or cfg['device']>=len(gpu['opencl']):
                return self.send(400,'invalid start')
            running=True
        elif path=='/api/mine/stop':
            running=False
        else:
            return self.send(404,'not found')
        event(path.rsplit('/',1)[1])
        self.send(200,snapshot())
    do_GET = do_POST = route

with HTTPServer(('127.0.0.1',a.port), Handler) as srv:
    hosts = ['127.0.0.1:%d'%srv.server_port, 'localhost:%d'%srv.server_port]
    origins = [None] + ['http://'+h for h in hosts]
    event('launch')
    print('BBC Pool Miner is running.')
    print('Open this one-time address within a minute (it expires after the first use):')
    print('http://'+hosts[0]+'/#n='+nonce)
    print('Close this window or press Ctrl+C to quit (mining stops with it).', flush=True)
    srv.serve_forever()
