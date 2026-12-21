"""Simulations Linux en lecture seule. Le faux /proc est créé dans un répertoire temporaire."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('check', Path(__file__).resolve().parents[1] / 'tools' / 'check-node.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class TestCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = self.root / '76'
        self.binary = self.root / 'powmachinad'
        (self.proc/'net').mkdir(parents=True)
        (self.proc/'fd').mkdir()
        (self.proc/'fd'/'5').symlink_to('socket:[120]')
        (self.proc/'fd'/'6').symlink_to('socket:[121]')
        (self.proc/'comm').write_bytes(b"powmachinad\n")
        self.binary.write_bytes(b'current')
        (self.proc/'exe').write_bytes(b'current')
        (self.proc/'net'/'tcp').write_text(
            'header\n0: 0100007F:1E11 x 0A _ _ _ _ _ 120\n'
            '1: 0900000A:1E13 x 0A _ _ _ _ _ 121\n'
            '2: 00000000:1E13 x 0A _ _ _ _ _ 122\n')
        self.info = dict(network='mainnet', peers=2, synced=True, degraded=False, trusted_work=True,
                         applied_height=42, height=42, best_known=42)

    def verify(self, code):
        out = io.StringIO()
        with patch.object(check.http.client, 'HTTPConnection') as conn, redirect_stdout(out), \
             patch.dict(check.KNOWN, {hashlib.sha256(b'current').hexdigest(): '1.0.2'}):
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = json.dumps({'result': self.info})
            self.assertEqual(check.main(self.root, self.binary), code)
            conn.assert_called_once_with('127.0.0.1', 7697, timeout=5)
            conn.return_value.close.assert_called_once()
            self.assertEqual(json.loads(conn.return_value.request.call_args.args[2])['method'], 'getinfo')
        return out.getvalue()

    def test_same_version(self):
        self.assertIn('Aucune action nécessaire', self.verify(0))

    def test_changed_binary(self):
        self.binary.write_bytes(b'other')
        self.assertIn('différents', self.verify(1))
        self.assertEqual(self.binary.read_bytes(), b'other')

    def test_missing_port_owner(self):
        (self.proc/'fd'/'6').unlink()
        self.assertIn('aucune écoute', self.verify(1))

    def test_no_running_node(self):
        (self.proc/'comm').unlink()
        self.assertIn('0 processus', self.verify(1))

    def test_desync(self):
        self.info['applied_height'] = 40
        self.assertIn('à vérifier', self.verify(1))

    def test_wildcard(self):
        (self.proc/'net'/'tcp6').write_text('header\n0: ' + '0'*32 + ':1E13 x 0A _ _ _ _ _ 121\n')
        self.assertIn('réseau privé', self.verify(1))


if __name__ == "__main__":
    unittest.main()
