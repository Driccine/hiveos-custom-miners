"""Offline checks for rig IDs and cancellable VM profile provisioning."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'hiveos' / 'runtime.py'
ADDRESS = 'A' + '2' * 52


class ProfileWait(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        spec = importlib.util.spec_from_file_location('offline_runtime', SOURCE)
        self.rt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.rt)
        self.rt.ROOT = root
        self.rt.WALLET = root / 'wallet.txt'
        self.rt.WALLET.write_text(ADDRESS + '\n')
        self.rt.VM_MODE = root / 'vm-mode'
        self.rt.VM_MODE.write_text('vm 4\n')
        self.rt.PROFILE = root / 'rig.json'
        self.rt.RATE = root / 'rate.txt'
        self.rt.RATES = root / 'rate.json'
        self.rt.STOP = False

    def test_auto_numbering_is_disjoint_and_case_insensitive(self):
        with patch.object(self.rt.socket, 'gethostname') as hostname:
            for n in range(1, 128):
                hostname.return_value = 'RingGPU%02d' % n
                self.assertEqual(self.rt.auto_rig(), n)
                hostname.return_value = 'Rig-P%d' % n
                self.assertEqual(self.rt.auto_rig(), 128 + n)
            for name, expected in [('ringgpu04', 4), ('RINGGPU10', 10),
                                   ('rig-p1', 129), ('RIG-P127', 255)]:
                hostname.return_value = name
                self.assertEqual(self.rt.auto_rig(), expected)

    def test_auto_rejects_unknown_or_out_of_range_hosts(self):
        with patch.object(self.rt.socket, 'gethostname') as hostname:
            for name in ('', 'unknown', 'RingGPU00', 'RingGPU128', 'RingGPU999',
                         'Rig-P0', 'Rig-P128', 'Rig-P900', 'test-RingGPU04', 'Rig-P1-extra'):
                with self.subTest(name=name), self.assertRaises(RuntimeError):
                    hostname.return_value = name
                    self.rt.auto_rig()

    def install_profile(self):
        # The real bridge validates the wallet, certificates and ownership.
        stage = self.rt.ROOT / 'profile.tmp'
        stage.write_text(json.dumps({'wallet': ADDRESS}))
        stage.chmod(0o600)
        stage.replace(self.rt.PROFILE)

    def wait(self, callback=None):
        def pause(*_):
            if callback is None or pause_mock.call_count > 1:
                self.fail('unexpected or repeated wait')
            callback()
        with patch.object(self.rt.time, 'sleep', side_effect=pause) as pause_mock, \
                redirect_stdout(io.StringIO()):
            result = self.rt.wait_profile(ADDRESS, 4)
            self.assertEqual(pause_mock.call_count, int(callback is not None))
            return result

    def test_profile_already_present(self):
        self.install_profile()
        self.assertIs(self.wait(), True)

    def test_profile_arrives_after_wait(self):
        self.assertIs(self.wait(self.install_profile), True)

    def test_stop_before_wait(self):
        self.rt.request_stop()
        self.assertIs(self.wait(), False)

    def test_interrupt_during_wait(self):
        self.assertIs(self.wait(self.rt.request_stop), False)
        self.assertFalse(self.rt.PROFILE.exists())

    def test_symlinks_and_directories_rejected(self):
        target = self.rt.ROOT / 'other'
        self.rt.PROFILE.symlink_to(target)
        with self.assertRaises(RuntimeError):
            self.wait()
        target.write_text('{}')
        with self.assertRaises(RuntimeError):
            self.wait()
        self.rt.PROFILE.unlink()
        self.rt.PROFILE.mkdir()
        with self.assertRaises(RuntimeError):
            self.wait()

    def test_numbered_and_auto_wait_before_starting_any_worker(self):
        def interrupt(*_):
            if pause.call_count > 1:
                self.fail('wait should stop on request')
            self.rt.request_stop()
        for mode in ('vm 4\n', 'vm auto\n'):
            self.rt.VM_MODE.write_text(mode)
            self.rt.STOP = False
            with self.subTest(mode=mode), patch.object(self.rt.signal, 'signal'), \
                    patch.object(self.rt.os, 'umask'), \
                    patch.object(self.rt.socket, 'gethostname', return_value='RingGPU04'), \
                    patch.object(self.rt.time, 'sleep', side_effect=interrupt) as pause, \
                    patch.object(self.rt, 'supervise') as launch, redirect_stdout(io.StringIO()):
                self.assertEqual(self.rt.vm_rig(), 4)
                self.rt.run()
                pause.assert_called_once()
                launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
