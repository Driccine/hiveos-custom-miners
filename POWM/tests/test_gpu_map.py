"""No hardware or network required. CUDA and NVML stubs test only the mapper ABI."""
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


HIVE = Path(__file__).resolve().parents[1] / 'hiveos'
sys.path.insert(0, str(HIVE))
import gpu_map
import powm_stats


U1 = 'GPU-aaaaaaaa-0000-0000-0000-000000000001'
U2 = 'GPU-aaaabbbb-0000-0000-0000-000000000002'
U3 = 'GPU-cccccccc-0000-0000-0000-000000000003'
SMI = '''2, 00000000:0A:00.0, {}, 580.42.1, NVIDIA RTX 3060
0, 00000000:03:00.0, {}, 580.42.1, NVIDIA RTX 3070 Ti
1, 00000000:2B:00.0, {}, 580.42.1, NVIDIA RTX 2080 Ti
'''.format(U1, U2, U3)
# With CUDA_DEVICE_ORDER=PCI_BUS_ID, physical PCI order would be U2, U1, U3.
REORDERED = [(U3, '0000:2b:00.0'), (U2, '0000:03:00.0'), (U1, '0000:0a:00.0')]


def compile_shim(shim):
    src = r'''
#include <string.h>
int cuInit(unsigned f) {return f;}
int cuDeviceGetCount(int *n) {*n=2; return 0;}
int cuDeviceGet(int *d, int i) {*d=i+12; return 0;}
int cuDeviceGetPCIBusId(char *p, int len, int dev) {
    if (len < 13) return 1;
    strcpy(p, dev == 12 ? "0000:2B:00.0" : "0000:03:00.0"); return 0;
}
int cuDeviceGetUuid_v2(unsigned char *raw, int dev) {
    memset(raw, 0, 16);
    memset(raw, dev == 12 ? 0xcc : 0xaa, 4);
    if (dev == 13) raw[2]=raw[3]=0xbb;
    raw[15]=dev == 12 ? 3 : 2;
    return 0;
}
int nvmlInit_v2(void) {return 0;}
int nvmlShutdown(void) {return 0;}
int nvmlDeviceGetHandleByUUID(const char *uid, void **h) {
    *h=uid[4] == 'c' ? (void *)0x123456789abL : (void *)0x456789abcdeL; return 0;
}
int nvmlDeviceGetTemperature(void *h, int sensor, unsigned *out) {
    *out=h == (void *)0x123456789abL ? 59 : 65; return sensor;
}
int nvmlDeviceGetFanSpeed(void *h, unsigned *out) {
    *out=0; return h == (void *)0x456789abcdeL ? 3 : 0;
}
'''
    subprocess.run(['cc', '-shared', '-fPIC', '-o', str(shim), '-xc', '-'],
                   input=src.encode(), check=True)


def make_stub(folder):
    """Populate an isolated package-test directory only. Never shipped to a rig."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    smi = folder / 'nvidia-smi'
    cuda = folder / 'libcuda.so.1'
    nvml = folder / 'libnvidia-ml.so.1'
    if any(p.exists() or p.is_symlink() for p in (smi, cuda, nvml)):
        raise FileExistsError('Refusing to overwrite an existing stub or library')
    with smi.open('x') as out:
        out.write('#!/bin/sh\ncat <<END\n' +
                  SMI.replace('580.42.1', '${POWM_TEST_DRIVER:-580.42.1}') + 'END\n')
    smi.chmod(0o700)
    compile_shim(cuda)
    shutil.copyfile(str(cuda), str(nvml))


class MappingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'map.json'
        self.log = Path(tmp.name) / 'powm.log'
        self.mock(patch.dict(os.environ, CUDA_DEVICE_ORDER='PCI_BUS_ID'))
        os.environ.pop('CUDA_VISIBLE_DEVICES', None)
        self.mock(patch.object(gpu_map, 'MAP_FILE', self.path))
        self.smi = self.mock(patch.object(gpu_map.subprocess, 'check_output', return_value=SMI))

    def mock(self, context):
        obj = context.start()
        self.addCleanup(context.stop)
        return obj

    def test_numeric_mask_sparse_subset_log_order_and_external_stats(self):
        os.environ['CUDA_VISIBLE_DEVICES'] = '2,0,1'
        with patch.object(gpu_map, '_visible', return_value=REORDERED):
            ids, version, rows = gpu_map.discover([2, 0])
        self.assertEqual(ids, [2, 0])
        self.assertEqual(version, 580)
        self.assertEqual(set(rows), {0, 2})
        self.assertEqual(rows[0]['index'], 1)
        self.assertEqual(rows[2]['index'], 2)
        self.assertEqual(os.environ['CUDA_VISIBLE_DEVICES'], '2,0,1')
        gpu_map.save(rows)
        self.assertEqual(gpu_map.load(), rows)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        os.environ['CUDA_VISIBLE_DEVICES'] = '0'
        self.log.write_text(time.strftime(powm_stats.STAMP) +
                            ' speed GPU0 1.00 MH/s, GPU2 200 H/s | accepted 3, rejected 0, blocks 0\n')
        with patch.object(powm_stats, 'sensors', return_value=[(51, 0), (65, None)]) as sensor:
            for _ in range(3):
                khs, raw = powm_stats.read_stats(self.log).split(' ', 1)
                result = json.loads(raw)
                self.assertAlmostEqual(float(khs), 1000.2)
                self.assertEqual(result['hs'], [1000000, 200])
                self.assertEqual(result['bus_numbers'], [43, 10])
                self.assertEqual(result['temp'], [51, 65])
                self.assertEqual(result['fan'], [0, None])
                self.assertEqual(result['ar'], [3, 0])
                self.assertEqual(result['ver'], '1.0.0_hive.2')
            sensor.assert_called_with([rows[0], rows[2]])
        self.smi.assert_called_once()

    def test_uuid_prefixes_and_sensors_unavailable(self):
        os.environ['CUDA_VISIBLE_DEVICES'] = U3 + ',GPU-aaaab'
        with patch.object(gpu_map, '_visible', return_value=REORDERED[:2]):
            ids, _, rows = gpu_map.discover([])
        self.assertEqual(ids, [0, 1])
        self.assertEqual([rows[i]['uuid'] for i in ids], [U3, U2])
        gpu_map.save(rows)
        with patch.object(C, 'CDLL', side_effect=OSError('no NVML')):
            self.assertEqual(powm_stats.telemetry([1, 0]), {'bus_numbers': [3, 43]})
            self.assertEqual(powm_stats.telemetry([2]), {})

    def test_bad_mask_never_falls_back_to_all(self):
        with patch.object(gpu_map, '_visible', return_value=REORDERED[:2]):
            for mask in ('', '0,', '-1', '0,-1', '0,0', '0,999', '0,1,2', 'GPU-', 'GPU-aaaa', 'GPU-ffff',
                         'MIG-123', U2 + ',' + U3, U3 + ',' + U3, U3 + ',GPU-cccc'):
                os.environ['CUDA_VISIBLE_DEVICES'] = mask
                with self.subTest(mask=mask), self.assertRaises((ValueError, RuntimeError)):
                    gpu_map.discover([])
                self.assertEqual(os.environ['CUDA_VISIBLE_DEVICES'], mask)

    def test_bad_pci_duplicate_unknown_and_duplicate_selection(self):
        for visible in ([(U3, '0000:0a:00.0')], [REORDERED[0]] * 2, [('GPU-xxx', '0000:0a:00.0')]):
            with patch.object(gpu_map, '_visible', return_value=visible), self.assertRaises(RuntimeError):
                gpu_map.discover([])
        with patch.object(gpu_map, '_visible', return_value=REORDERED):
            for ids in ([0, 0], [3], [-1]):
                with self.assertRaises(ValueError):
                    gpu_map.discover(ids)

    def test_no_guessing_from_untrusted_or_missing_map(self):
        self.assertEqual(powm_stats.telemetry([0]), {})
        for content in ('null', '{', '[1]', '{"0":null}', '{"0":{"pci":null}}',
                        json.dumps({0: dict(pci='unknown', uuid=U1)})):
            self.path.write_text(content)
            self.assertEqual(powm_stats.telemetry([0]), {})
        self.smi.assert_not_called()

    def test_cuda_missing_and_bad_inventory(self):
        with patch.object(C, 'CDLL', side_effect=OSError('no CUDA')), self.assertRaises(RuntimeError):
            gpu_map.discover([])
        self.smi.return_value = SMI + SMI
        with self.assertRaises(RuntimeError):
            gpu_map.discover([])
        self.smi.side_effect = subprocess.TimeoutExpired('nvidia-smi', 12)
        with self.assertRaises(RuntimeError):
            gpu_map.discover([])

    @unittest.skipUnless(shutil.which('cc'), 'cc required for ctypes ABI test')
    def test_driver_and_nvml_abi(self):
        # Distinguish CUDA ordinal, CUdevice handle, NVML handle, and nvidia-smi index.
        shim = self.path.with_suffix('.so')
        compile_shim(shim)
        library = C.CDLL(str(shim))
        os.environ['CUDA_VISIBLE_DEVICES'] = '2,0'
        with patch.object(C, 'CDLL', return_value=library) as cdll:
            ids, _, rows = gpu_map.discover([])
            gpu_map.save(rows)
            self.assertEqual(ids, [0, 1])
            self.assertEqual([rows[i]['index'] for i in ids], [1, 0])
            self.assertEqual(powm_stats.telemetry([1, 0]),
                             {'bus_numbers': [3, 43], 'temp': [65, 59], 'fan': [None, 0]})
            self.assertEqual([c[0][0] for c in cdll.call_args_list], ['libcuda.so.1', 'libnvidia-ml.so.1'])
        self.smi.assert_called_once()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--make-stub':
        make_stub(Path(sys.argv[2]))
    else:
        unittest.main()
