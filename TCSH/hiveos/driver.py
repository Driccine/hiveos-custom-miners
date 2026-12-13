"""Compatibility process for older GLIBC. Use the same embedded TCASH CUDA kernels."""
import ctypes as C
import sys
from pathlib import Path
from engine import fatbin
import proof

U, P, I = C.c_uint64, C.c_void_p, C.c_int
# TCASH Desktop 0.5.0, eqcuda.hpp, Geometry<false> (RTX).
BUCKETS, SLOTS = 2048, 1248
STATE = (4096 * 640 * 32 + BUCKETS * SLOTS * (32 + 2 * 24 + 4 * 16 + 4)
         + 4096 * 624 * 8)
COUNTERS = STATE + 64
OUTPUT = COUNTERS + 4 * (2 * 4096 + 9 * BUCKETS)
OUTSIZE = 4 * (9 * 512 + 1)
ALLOC = (OUTPUT + OUTSIZE + 31) & ~31
GRIDS = (8192, 4096) + (2048,) * 7 + (4096,)
THREADS = (128, 512) + (640,) * 4 + (512,) * 3 + (128,)


def pack(indices):
    if len(indices) != 512 or len(set(indices)) != 512 or max(indices) >= 1 << 21:
        return None
    ids = list(indices)
    for level in range(9):
        n = 1 << level
        for i in range(0, 512, n*2):
            if ids[i] > ids[i+n]:
                ids[i:i+2*n] = ids[i+n:i+2*n] + ids[i:i+n]
    value = 0
    for i in ids:
        value = (value << 21) | i
    return value.to_bytes(proof.SIZE, 'big')


class Driver:
    def __init__(self):
        self.lib = C.CDLL('libcuda.so.1')
        self.call('cuInit', 0)

    def call(self, fn, *args):
        rc = getattr(self.lib, fn)(*args)
        if rc:
            raise RuntimeError('{} failed, CUDA driver error {}'.format(fn, rc))

    def inventory(self):
        count = I()
        self.call('cuDeviceGetCount', C.byref(count))
        for idx in range(count.value):
            device, uuid, name = I(), C.create_string_buffer(16), C.create_string_buffer(256)
            self.call('cuDeviceGet', C.byref(device), idx)
            self.call('cuDeviceGetUuid', uuid, device)
            self.call('cuDeviceGetName', name, len(name), device)
            print(idx, uuid.raw.hex(), name.value.decode(errors='replace'))

    def start(self, exe, ordinal):
        device, major = I(), I()
        self.call('cuDeviceGet', C.byref(device), ordinal)
        self.call('cuDeviceGetAttribute', C.byref(major), 75, device)
        if major.value < 7:
            raise RuntimeError('Compatibility path requires SM 7 or newer')
        self.ctx, self.module, self.ptr = P(), P(), U()
        self.call('cuCtxCreate_v2', C.byref(self.ctx), 0, device)
        self.blob = C.create_string_buffer(fatbin(exe.read_bytes()))
        self.call('cuModuleLoadData', C.byref(self.module), self.blob)
        self.call('cuMemAlloc_v2', C.byref(self.ptr), U(ALLOC))
        self.functions = []
        for name in ['round%d' % n for n in range(10)] + ['blake3_check_kernel']:
            fn = P()
            self.call('cuModuleGetFunction', C.byref(fn), self.module, name.encode())
            self.functions.append(fn)
        self.check()

    def launch(self, num, grid, threads, *args):
        params = (P * len(args))(*(C.addressof(arg) for arg in args))
        self.call('cuLaunchKernel', self.functions[num], grid, 1, 1, threads, 1, 1,
                  0, None, params, None)

    def check(self):
        proof.selftest()
        indices = (C.c_uint32 * 4)(*proof.G)
        out = C.create_string_buffer(4 * 31 * 4)
        gptr, dst = U(self.ptr.value + 44), U(self.ptr.value + 60)
        self.call('cuMemcpyHtoD_v2', self.ptr, proof.state(proof.V1), U(44))
        self.call('cuMemcpyHtoD_v2', gptr, indices, U(16))
        self.launch(10, 1, 4, self.ptr, gptr, dst)
        self.call('cuMemcpyDtoH_v2', out, dst, U(len(out)))
        for i, expected in enumerate(proof.EXPECTED):
            if out.raw[i*124:i*124+50].hex() != expected:
                raise RuntimeError('GPU BLAKE3 self-test failed')

    def solve(self, header):
        addr = self.ptr.value
        self.call('cuMemcpyHtoD_v2', U(addr+STATE), proof.state(header), U(44))
        self.call('cuMemsetD8_v2', U(addr+COUNTERS), 0, U(OUTPUT+OUTSIZE-COUNTERS))
        for n in range(10):
            self.launch(n, GRIDS[n], THREADS[n], self.ptr)
        out = (C.c_uint32 * (OUTSIZE // 4))()
        self.call('cuMemcpyDtoH_v2', out, U(addr+OUTPUT), U(OUTSIZE))
        for n in range(min(9, out[-1])):
            sol = pack(out[n*512:(n+1)*512])
            if sol:
                yield sol


def main():
    drv = Driver()
    if sys.argv[2] == '--devices':
        return drv.inventory()
    drv.start(Path(sys.argv[1]), int(sys.argv[3]))
    try:
        for line in sys.stdin:
            for sol in drv.solve(bytes.fromhex(line.strip())):
                print('solution', sol.hex())
            print('done', flush=True)
    finally:
        drv.call('cuCtxDestroy_v2', drv.ctx)


if __name__ == '__main__':
    main()
