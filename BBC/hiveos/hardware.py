"""Optional NVIDIA telemetry for BBC Pool Miner v0.1.2 on Linux."""
import ctypes as ct
import json
import os
import re
import subprocess
import sys


def _inventory():
    """Reproduce opencl3::get_all_devices(GPU) and the BBC OpenCL labels."""
    cl = ct.CDLL("libOpenCL.so.1")
    uint, ulong, handle = ct.c_uint32, ct.c_uint64, ct.c_void_p
    counts = [uint, ct.POINTER(handle), ct.POINTER(uint)]
    cl.clGetPlatformIDs.argtypes = counts
    cl.clGetDeviceIDs.argtypes = [handle, ulong] + counts
    cl.clGetDeviceInfo.argtypes = [handle, uint, ct.c_size_t, handle, ct.POINTER(ct.c_size_t)]

    def ids(fn, *args):
        count = uint()
        rc = fn(*args, 0, None, ct.byref(count))
        if args and rc == -1:  # CL_DEVICE_NOT_FOUND on a CPU-only platform
            return ()
        if rc or not 1 <= count.value <= 4096:
            raise ValueError("OpenCL enumeration failed")
        items = (handle * count.value)()
        if fn(*args, len(items), items, ct.byref(count)) or count.value != len(items):
            raise ValueError("OpenCL inventory changed")
        return items

    def info(device, key, value):
        size = ct.c_size_t()
        rc = cl.clGetDeviceInfo(device, key, ct.sizeof(value), ct.byref(value), ct.byref(size))
        if rc or not 0 < size.value <= ct.sizeof(value):
            raise ValueError("OpenCL property unavailable")
        if not isinstance(value, ct.Array) and size.value != ct.sizeof(value):
            raise ValueError("Unexpected OpenCL property size")
        return value.value

    result = []
    for platform in ids(cl.clGetPlatformIDs):
        for dev in ids(cl.clGetDeviceIDs, platform, 4):  # CL_DEVICE_TYPE_GPU
            name = info(dev, 0x102B, ct.create_string_buffer(1024)).decode("utf-8")
            mem = info(dev, 0x101F, ulong()) >> 20
            alloc = info(dev, 0x1010, ulong()) >> 20
            label = f"{name} ({mem} MiB, max alloc {alloc} MiB)"
            bus = None
            if info(dev, 0x1001, uint()) == 0x10DE:  # PCI vendor NVIDIA
                bus = info(dev, 0x4008, uint())  # CL_DEVICE_PCI_BUS_ID_NV
            result.append((label, bus))
    return result


def bus_map(labels):
    """Return OpenCL index -> decimal NVIDIA PCI bus, only for matching inventories."""
    if not labels:
        return {}
    try:
        # Keep a stuck or crashing ICD outside the mining supervisor.
        data = subprocess.check_output(
            [sys.executable, "-B", os.path.abspath(__file__)],
            stderr=subprocess.DEVNULL, timeout=6)
        inventory = json.loads(data)
        if [name for name, bus in inventory] != list(labels):
            return {}
        result = {}
        for index, (_, bus) in enumerate(inventory):
            if bus is None:
                continue
            if type(bus) is not int or not 0 <= bus <= 255 or bus in result.values():
                return {}
            result[index] = bus
        return result
    except (OSError, subprocess.SubprocessError, TypeError, ValueError):
        return {}


def telemetry(buses):
    """Return complete temperature and fan columns in the requested PCI bus order."""
    if not buses:
        return {}
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=pci.bus_id,temperature.gpu,fan.speed",
             "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL, timeout=2).decode("ascii")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}
    rows = {}
    for line in output.splitlines():
        fields = [s.strip() for s in line.split(",")]
        if len(fields) != 3:
            continue
        match = re.fullmatch(r"(?:[0-9a-f]{4,8}:)?([0-9a-f]{2}):[0-9a-f]{2}\.[0-7]",
                             fields[0], re.I)
        if match:
            bus = int(match.group(1), 16)
            if bus in rows and bus in buses:  # Multiple PCI domains or devices on one bus.
                return {}
            rows[bus] = fields[1:]
    if any(bus not in rows for bus in buses):
        return {}
    result = {}
    for index, key in enumerate(("temp", "fan")):
        values = [rows[bus][index] for bus in buses]
        if all(re.fullmatch(r"[0-9]{1,3}", v) for v in values):
            result[key] = [int(v) for v in values]
    return result


if __name__ == "__main__":
    print(json.dumps(_inventory()))
