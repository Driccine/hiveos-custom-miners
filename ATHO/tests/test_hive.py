"""HiveOS callback tests, with local fixtures only. No node or GPU required."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'hiveos'
ADDRESS = 'A' + '2' * 52  # Only an alphabet/length fixture, never used for payouts.
RPC = '127.0.0.1:9010'
VM_RPC = '127.0.0.1:19010'


class HiveHooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.miner = self.root / 'miner folder'
        self.miner.mkdir()
        for name in ('h-manifest.conf', 'h-config.sh', 'h-run.sh', 'h-stats.sh'):
            shutil.copy2(str(SOURCE / name), str(self.miner / name))
        self.wallet = self.miner / 'wallet.txt'
        self.marker = self.miner / 'vm-mode'
        self.rate = self.miner / 'rate.txt'
        self.log = self.root / 'test log' / 'athosolo.log'
        self.env = {'PATH': os.environ['PATH'], 'HOME': str(self.root)}

    def shell(self, body, *args):
        return subprocess.run(['bash', '-uc', body, 'test', str(self.miner), *args],
                              env=self.env, cwd=str(self.root), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=5)

    def config(self, address=ADDRESS, url=RPC, extra=''):
        # Shell variables are deliberately not exported to child processes.
        return self.shell('''
        before=$PWD; mask=$(umask); flags=$-
        CUSTOM_TEMPLATE=$2; CUSTOM_URL=$3; CUSTOM_USER_CONFIG=$4
        source "$1/h-manifest.conf"
        source "$1/h-config.sh"; rc=$?
        [[ $before == "$PWD" && $mask == "$(umask)" && $flags == "$-" ]] || exit 99
        exit "$rc"
        ''', address, url, extra)

    def test_manifest(self):
        result = self.shell('''
          source "$1/h-manifest.conf"
          printf '%s\\n' "$CUSTOM_NAME" "$CUSTOM_VERSION" "$CUSTOM_CONFIG_FILENAME" "$CUSTOM_LOG_BASENAME"
        ''')
        self.assertEqual(result.stdout.splitlines(), [
            'athosolo', '1.0.1_hive.1', '/hive/miners/custom/athosolo/wallet.txt',
            '/var/log/miner/custom/athosolo'])

    def test_local_shell_variables_and_atomic_replacement(self):
        first = self.config()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.wallet.read_text(), ADDRESS + '\n')
        self.assertEqual(self.wallet.stat().st_mode & 0o777, 0o600)
        second = 'A' + 'z' * 52
        with self.wallet.open() as old:
            result = self.config(second)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(old.read(), ADDRESS + '\n')
            self.assertEqual(self.wallet.read_text(), second + '\n')
        self.assertEqual(list(self.miner.glob('.wallet.*')), [])

    def test_vm_requires_explicit_flag_and_tunnel_then_local_clears_mode(self):
        self.assertEqual(self.config().returncode, 0)
        self.assertFalse(self.marker.exists())
        second = 'A' + 'z' * 52
        result = self.config(second, VM_RPC, '--vm')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.wallet.read_text(), second + '\n')
        self.assertTrue(self.marker.is_file())
        self.assertFalse(self.marker.is_symlink())
        self.assertEqual(self.marker.read_bytes(), b'vm\n')
        self.assertEqual(self.marker.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.miner.glob('.vm-mode.*')), [])
        self.assertEqual(self.config().returncode, 0)
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.wallet.read_text(), ADDRESS + '\n')

    def test_vm_mode_replaces_symlink_without_modifying_destination(self):
        target = self.root / 'unrelated'
        target.write_text('intact')
        self.marker.symlink_to(target)
        self.assertEqual(self.config(url=VM_RPC, extra='--vm').returncode, 0)
        self.assertFalse(self.marker.is_symlink())
        self.assertEqual(self.marker.read_bytes(), b'vm\n')
        self.assertEqual(target.read_text(), 'intact')

    def test_invalid_flight_sheet_clears_previous_wallet(self):
        for bad in ['', '%WAL%', ADDRESS + '.worker', ADDRESS + '\n', ADDRESS[:-1],
                    'T' + ADDRESS[1:], ADDRESS[:-1] + '0', ADDRESS[:-1] + 'I',
                    ADDRESS[:-1] + 'i', ADDRESS[:-1] + 'L', '$(touch owned)']:
            with self.subTest(address=bad):
                self.wallet.write_text(ADDRESS)
                self.marker.write_text('vm\n')
                result = self.config(bad)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(self.wallet.exists())
                self.assertFalse(self.marker.exists())
        for url, extra in [('', ''), ('127.0.0.1:9011', ''), ('192.0.2.1:9010', ''),
                           ('http://' + RPC, ''), (RPC, '--backend cpu'),
                           (RPC, '--vm'), (VM_RPC, ''), ('192.0.2.1:19010', '--vm'),
                           (VM_RPC, '--vm --backend cpu'), (VM_RPC, '--vm\n'),
                           (VM_RPC, '--vm $(touch owned)'),
                           (RPC, '--reward-address ' + ADDRESS), (RPC, '$(touch owned)')]:
            with self.subTest(url=url, extra=extra):
                self.wallet.write_text(ADDRESS)
                self.marker.write_text('vm\n')
                self.assertEqual(self.config(url=url, extra=extra).returncode, 1)
                self.assertFalse(self.wallet.exists())
                self.assertFalse(self.marker.exists())
        self.assertFalse((self.miner / 'owned').exists())
        self.assertFalse((self.root / 'owned').exists())

    def stats(self):
        result = self.shell('''
        set -e
        khs=123; stats=old
        source "$1/h-manifest.conf"
        source "$1/h-stats.sh"
        printf '%s\\n%s\\n' "$khs" "$stats"
        ''')
        self.assertEqual(result.returncode, 0, result.stderr)
        rate, payload = result.stdout.splitlines()
        return float(rate), json.loads(payload)

    def test_published_samples(self):
        for value in (0, 3, 125000006):
            self.rate.write_text(str(value) + '\n')
            self.assertEqual(self.stats(), (value / 1000, {
                'hs': [value], 'hs_units': 'hs', 'algo': 'sha3-384', 'ver': '1.0.1_hive.1'}))

    def test_no_fabricated_stats(self):
        self.assertEqual(self.stats(), (0, None))
        for value in ('', '1.5', '12\n7', '1.23e5', '-2', '1' * 24, '9 GH/s', 'abc'):
            self.rate.write_text(value)
            self.assertEqual(self.stats(), (0, None))
        self.rate.write_text('321')
        for age in (26, -60):
            ts = time.time() - age
            os.utime(str(self.rate), (ts, ts))
            self.assertEqual(self.stats(), (0, None))

    def run_hook(self):
        env = dict(self.env, CUSTOM_LOG_BASENAME=str(self.log.with_suffix('')))
        return subprocess.Popen([str(self.miner / 'h-run.sh')], cwd=str(self.root),
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)

    def test_run_rejects_missing_wallet(self):
        with self.run_hook() as p:
            out, err = p.communicate(timeout=5)
            self.assertEqual(p.returncode, 1, err)
            self.assertIn('wallet.txt', out)
            self.assertEqual(out, self.log.read_text())

    def test_runtime_owns_pid_logs_and_handles_stop(self):
        self.assertEqual(self.config().returncode, 0)
        (self.miner / 'runtime.py').write_text("""
import os, signal, sys
def stop(signum, frame):
    print("stopped", file=sys.stderr)
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
print(os.getpid())
signal.pause()
""")
        with self.run_hook() as p:
            try:
                for _ in range(100):
                    if self.log.exists() and self.log.read_text().strip():
                        break
                    if p.poll() is not None:
                        break
                    time.sleep(0.02)
                self.assertEqual(self.log.read_text().strip(), str(p.pid))
                p.send_signal(signal.SIGTERM)
                out, err = p.communicate(timeout=5)
                self.assertEqual(p.returncode, 0, err)
                self.assertEqual(out, str(p.pid) + '\nstopped\n')
                self.assertEqual(self.log.read_text(), out)
            finally:
                if p.poll() is None:
                    p.kill()


if __name__ == '__main__':
    unittest.main()
