import ctypes as ct
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch


path = Path(__file__).resolve().parents[1] / "hiveos" / "hardware.py"
spec = importlib.util.spec_from_file_location("bbc_hardware", str(path))
hardware = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hardware)


class HardwareTests(unittest.TestCase):
    def test_inventory_order(self):
        def ids(items, n, dest, count):
            count._obj.value = len(items)
            if n:
                dest[:] = items
            return 0

        def devices(platform, flags, *args):
            self.assertEqual(flags, 4)
            if platform == 2:
                return -1
            return ids({1: [5], 3: [8, 7]}[platform], *args)

        def info(dev, key, size, dest, count):
            name = b"Integrated" if dev == 5 else b"NVIDIA GeForce RTX 3060"
            values = {0x102B: name, 0x101F: 12 << 30, 0x1010: 3 << 30,
                      0x1001: 0x8086 if dev == 5 else 0x10DE, 0x4008: dev + 10}
            dest._obj.value = values[key]
            count._obj.value = len(name) + 1 if key == 0x102B else ct.sizeof(dest._obj)
            return 0

        cl = Mock()
        cl.clGetPlatformIDs.side_effect = lambda *args: ids([1, 2, 3], *args)
        cl.clGetDeviceIDs.side_effect = devices
        cl.clGetDeviceInfo.side_effect = info
        with patch.object(ct, "CDLL", return_value=cl):
            inventory = hardware._inventory()
        suffix = " (12288 MiB, max alloc 3072 MiB)"
        labels = ["Integrated" + suffix] + ["NVIDIA GeForce RTX 3060" + suffix] * 2
        with patch.object(subprocess, "check_output", return_value=json.dumps(inventory).encode()):
            self.assertEqual(hardware.bus_map(labels), {1: 18, 2: 17})
            self.assertEqual(hardware.bus_map(labels[::-1]), {})
            self.assertEqual(hardware.bus_map(labels[1:]), {})

    @patch.object(subprocess, "check_output")
    def test_ambiguous_or_unavailable(self, command):
        command.return_value = b'[["a",19],["b",19]]'
        self.assertEqual(hardware.bus_map(["a", "b"]), {})
        command.return_value = b"0000:13:00.0,41,20\n0001:13:00.0,42,30"
        self.assertEqual(hardware.telemetry([19]), {})
        command.side_effect = subprocess.TimeoutExpired("probe", 1)
        self.assertEqual(hardware.bus_map(["a"]), {})
        self.assertEqual(hardware.telemetry([2]), {})

    @patch.object(subprocess, "check_output")
    def test_telemetry_order_and_missing_values(self, command):
        self.assertEqual(hardware.telemetry([]), {})
        command.assert_not_called()
        command.return_value = b"00000000:0A:00.0, 60, 0\n0000:b2:00.0, 50, 20"
        self.assertEqual(hardware.telemetry([178, 10]), {"temp": [50, 60], "fan": [20, 0]})
        command.return_value += b"\n0000:03:00.0, 42, [N/A]"
        self.assertEqual(hardware.telemetry([3, 10]), {"temp": [42, 60]})
        self.assertEqual(hardware.telemetry([1]), {})


if __name__ == "__main__":
    unittest.main()
