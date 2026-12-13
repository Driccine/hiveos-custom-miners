"""Check physical GPU selection for benchmark power without a GPU or NVML.

CI runs these tests using the private runtime after NumPy is installed.
"""
import importlib.util
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest import mock

try:
    import numpy
except ImportError:
    numpy = None

MINER = None
if numpy is not None:
    source = Path(__file__).resolve().parents[1] / "hiveos/miner/gpu_miner.py"
    spec = importlib.util.spec_from_file_location("shbc_cuda_mapping_actual_miner", str(source))
    MINER = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"torch": None}):
        spec.loader.exec_module(MINER)

UUID5 = "GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PCI5 = "0000:07:00.0"


@unittest.skipIf(numpy is None, "NumPy is installed in the second, private-runtime CI stage")
class CudaMappingTests(unittest.TestCase):
    def hasher(self, pci=PCI5):
        query = mock.Mock(return_value=pci)
        hasher = types.SimpleNamespace(device_index=0,
            cp=types.SimpleNamespace(cuda=types.SimpleNamespace(
                runtime=types.SimpleNamespace(deviceGetPCIBusId=query))))
        return hasher, query

    def power_query(self, command, **kwargs):
        selector = command[command.index("-i") + 1]
        # Deliberately different devices: choosing logical 0 would misreport 250 W.
        watts = {"0": "250", UUID5: "125.5", PCI5: "125.5", "3": "180"}[selector]
        return subprocess.CompletedProcess(command, 0, watts + "\n", "")

    def test_isolated_uuid_measures_physical_gpu_despite_logical_zero(self):
        hasher, pci_query = self.hasher()
        with mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": UUID5}), \
                mock.patch.object(MINER.subprocess, "run", side_effect=self.power_query):
            self.assertEqual(MINER.gpu_watts(types.SimpleNamespace(device="cuda", gpu=0), hasher), 125.5)
        pci_query.assert_not_called()

    def test_missing_or_nonunique_uuid_uses_cuda_physical_pci(self):
        for visible, pci in [("", PCI5), ("0,5", PCI5.encode()), (UUID5 + ",GPU-other", PCI5)]:
            with self.subTest(visible=visible):
                hasher, pci_query = self.hasher(pci)
                with mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": visible}), \
                        mock.patch.object(MINER.subprocess, "run", side_effect=self.power_query):
                    self.assertEqual(MINER.gpu_watts(types.SimpleNamespace(device="cuda", gpu=0), hasher), 125.5)
                pci_query.assert_called_once_with(0)

    def test_unknown_cuda_identity_does_not_read_another_device(self):
        for identity in (None, "7", "0000:07", "0000:07:00.9"):
            with self.subTest(identity=identity):
                hasher, _ = self.hasher(identity)
                with mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": ""}), \
                        mock.patch.object(MINER.subprocess, "run") as query:
                    self.assertIsNone(MINER.gpu_watts(types.SimpleNamespace(device="cuda", gpu=0), hasher))
                query.assert_not_called()
        hasher, pci_query = self.hasher()
        pci_query.side_effect = RuntimeError("device unavailable")
        with mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": ""}), \
                mock.patch.object(MINER.subprocess, "run") as query:
            self.assertIsNone(MINER.gpu_watts(types.SimpleNamespace(device="cuda", gpu=0), hasher))
        query.assert_not_called()

    def test_other_nvidia_engine_keeps_its_existing_index_selection(self):
        with mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": UUID5}), \
                mock.patch.object(MINER.subprocess, "run", side_effect=self.power_query):
            self.assertEqual(MINER.gpu_watts(types.SimpleNamespace(device="opencl", gpu=3),
                                           types.SimpleNamespace(name="NVIDIA Test")), 180)
        with mock.patch.object(MINER.subprocess, "run") as query:
            self.assertIsNone(MINER.gpu_watts(types.SimpleNamespace(device="opencl", gpu=3),
                                            types.SimpleNamespace(name="AMD Test")))
        query.assert_not_called()

    def test_missing_failed_or_ambiguous_power_is_not_invented(self):
        hasher, _ = self.hasher()
        args = types.SimpleNamespace(device="cuda", gpu=0)
        for code, output in [(0, "N/A\n"), (0, ""), (0, "10\n20\n"), (1, "125.5\n"),
                             (0, "nan\n"), (0, "inf\n"), (0, "-1\n")]:
            with self.subTest(code=code, output=output), \
                    mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": UUID5}), \
                    mock.patch.object(MINER.subprocess, "run", return_value=subprocess.CompletedProcess([], code, output, "")):
                self.assertIsNone(MINER.gpu_watts(args, hasher))
        for error in (OSError("nvidia-smi missing"), subprocess.TimeoutExpired("nvidia-smi", 5)):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.dict(MINER.os.environ, {"CUDA_VISIBLE_DEVICES": UUID5}), \
                    mock.patch.object(MINER.subprocess, "run", side_effect=error):
                self.assertIsNone(MINER.gpu_watts(args, hasher))


if __name__ == "__main__":
    unittest.main()
