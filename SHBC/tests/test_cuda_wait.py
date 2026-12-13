"""Exercise the actual CUDA host wait with deferred, simulated device copies.

No device or CuPy is needed. NumPy is needed to represent the real pinned host
buffer; CI runs these tests again using the installed private miner runtime.
The fake backend never hashes or connects to a pool and cannot prove CPU load.
"""
import importlib.util
from pathlib import Path
import struct
import sys
import types
import unittest
from unittest import mock

try:
    import numpy as np
except ImportError:
    np = None

MINER = None
if np is not None:
    source = Path(__file__).resolve().parents[1] / "hiveos/miner/gpu_miner.py"
    spec = importlib.util.spec_from_file_location("shbc_cuda_wait_actual_miner", str(source))
    MINER = importlib.util.module_from_spec(spec)
    # This CUDA host test does not need the optional, much larger torch backend.
    with mock.patch.dict(sys.modules, {"torch": None}):
        spec.loader.exec_module(MINER)


class PinnedAllocation(bytearray):
    """Buffer-protocol object standing in for a CuPy pinned allocation."""


class HostResult(np.ndarray if np is not None else object):
    """Raise if the actual miner reads a result before its async copy finishes."""
    def __array_finalize__(self, source):
        self.ready = getattr(source, "ready", True)
        self.read_count = getattr(source, "read_count", 0)

    def __getitem__(self, item):
        if not self.ready:
            raise AssertionError("Host result read before the CUDA event completed its copy")
        self.read_count += 1
        return super().__getitem__(item)


class FakeStream:
    def __init__(self, name):
        self.name = name
        self.pending = []


class FakeEvent:
    def __init__(self, backend, block=False, disable_timing=False):
        self.backend = backend
        self.block = block
        self.disable_timing = disable_timing
        self.stream = None
        self.recorded = False
        self.waits = 0

    def record(self, stream=None):
        self.stream = stream or self.backend.current_stream
        if not self.stream.pending:
            raise AssertionError("Event must be recorded after the pending result copy")
        if self.stream is not self.backend.copies[-1]["stream"]:
            raise AssertionError("Result copy and completion event used different CUDA streams")
        self.recorded = True

    def synchronize(self):
        if not self.recorded:
            raise AssertionError("Completion event was not recorded for this batch")
        if not self.block:
            raise AssertionError("CPU wait must use a blocking CUDA event")
        self.waits += 1
        self.recorded = False
        pending, self.stream.pending = self.stream.pending, []
        for copy in pending:
            copy()


class DeviceArray:
    def __init__(self, backend, array):
        self.backend = backend
        self.array = array

    def __getitem__(self, item):
        return DeviceArray(self.backend, self.array[item])

    def set(self, value):
        self.array[...] = value

    def fill(self, value):
        self.array.fill(value)

    def get(self, out=None, stream=None, blocking=True):
        if self.array.dtype != np.uint32 or self.array.size != 1:
            return self.array.copy()
        if blocking is not False or out is None or stream is None:
            raise AssertionError("Nonce result must use an async copy into an existing pinned buffer")
        if not isinstance(out, HostResult):
            raise AssertionError("Host result must be backed by the pinned allocation")
        if out.dtype != np.uint32 or out.shape != (1,):
            raise AssertionError("Nonce result buffer must remain one uint32")
        if stream is not self.backend.current_stream:
            raise AssertionError("Result copy did not use the current CUDA stream")
        captured = self.array.copy()
        out.ready = False
        record = dict(out=out, stream=stream, completed=False)
        self.backend.copies.append(record)

        def finish_copy():
            out[...] = captured
            out.ready = True
            record["completed"] = True

        stream.pending.append(finish_copy)
        return out


class FakeCupy:
    def __init__(self, results):
        self.results = list(results)
        self.current_stream = FakeStream("initial")
        self.allocations, self.events, self.copies, self.finishes = [], [], [], []
        self.uint64, self.uint32, self.uint8, self.float32 = np.uint64, np.uint32, np.uint8, np.float32
        self.cuda = types.SimpleNamespace(
            Device=lambda _index: types.SimpleNamespace(use=lambda: None),
            runtime=types.SimpleNamespace(getDeviceProperties=lambda _index: {"name": b"Simulated NVIDIA GPU"}),
            alloc_pinned_memory=self.allocate_pinned,
            Event=self.create_event,
            get_current_stream=lambda: self.current_stream,
        )

    def allocate_pinned(self, length):
        allocation = PinnedAllocation(length)
        self.allocations.append(allocation)
        return allocation

    def create_event(self, **kwargs):
        event = FakeEvent(self, **kwargs)
        self.events.append(event)
        return event

    def empty(self, shape, dtype):
        return DeviceArray(self, np.empty(shape, dtype=dtype))

    def zeros(self, shape, dtype):
        return DeviceArray(self, np.zeros(shape, dtype=dtype))

    def asarray(self, array):
        return DeviceArray(self, np.asarray(array).copy())

    def matmul(self, _left, _right, out):
        # Kernels/math are unchanged by this patch and are validated separately.
        pass

    def RawModule(self, **_kwargs):
        def kernel(name):
            def execute(_grid, _block, args):
                if name != "finish":
                    return
                prefix, start, _product, target, found, _hashes, keep, count = args
                self.finishes.append(dict(prefix=prefix.array.tobytes(), start=int(start),
                                          target=target.array.tobytes(), keep=int(keep), count=int(count)))
                if not self.results:
                    raise AssertionError("Fake CUDA result queue exhausted")
                found.array[0] = self.results.pop(0)
            return execute
        return types.SimpleNamespace(get_function=kernel)


@unittest.skipIf(np is None, "NumPy absent; rerun with the private miner runtime")
class CudaWaitTests(unittest.TestCase):
    def create_hasher(self, results, **kwargs):
        backend = FakeCupy(results)
        original_frombuffer = np.frombuffer

        def frombuffer(buffer, *args, **kw):
            result = original_frombuffer(buffer, *args, **kw)
            if isinstance(buffer, PinnedAllocation):
                result = result.view(HostResult)
            return result

        with mock.patch.dict(sys.modules, {"cupy": backend}), \
                mock.patch.object(MINER.np, "frombuffer", side_effect=frombuffer):
            hasher = MINER.CudaHasher(8, **kwargs)
        hasher.set_template(bytes(range(76)))
        return hasher, backend

    def test_wait_completes_copy_before_host_read(self):
        hasher, backend = self.create_hasher([3], cpu_pause_ms=0)
        count, found = hasher._run(100, 8, 0x1234, False)
        self.assertEqual((count, found), (8, 3))
        self.assertTrue(backend.copies[0]["completed"])
        self.assertGreater(backend.copies[0]["out"].read_count, 0)
        self.assertTrue(backend.events[0].block)
        self.assertTrue(backend.events[0].disable_timing)

    def test_pinned_buffer_and_event_reused_across_hit_nohit_hit(self):
        hasher, backend = self.create_hasher([2, 0xFFFFFFFF, 1], cpu_pause_ms=0)
        values = [hasher._run(start, 8, 0, False)[1] for start in (0, 8, 16)]
        self.assertEqual(values, [2, 0xFFFFFFFF, 1])
        self.assertEqual(len(backend.allocations), 1)
        self.assertEqual(len(backend.allocations[0]), np.dtype(np.uint32).itemsize)
        self.assertEqual(len({id(copy["out"]) for copy in backend.copies}), 1)
        self.assertEqual(len(backend.events), 1)
        self.assertEqual(backend.events[0].waits, 3)
        self.assertTrue(all(copy["completed"] for copy in backend.copies))

    def test_copy_and_event_follow_current_stream_when_it_changes(self):
        hasher, backend = self.create_hasher([1, 4], cpu_pause_ms=0)
        first_stream = backend.current_stream
        self.assertEqual(hasher._run(0, 8, 0, False)[1], 1)
        backend.current_stream = FakeStream("second")
        self.assertEqual(hasher._run(8, 8, 0, False)[1], 4)
        self.assertIs(backend.copies[0]["stream"], first_stream)
        self.assertIs(backend.copies[1]["stream"], backend.current_stream)
        self.assertIs(backend.events[0].stream, backend.current_stream)
        self.assertEqual(first_stream.pending, [])
        self.assertEqual(backend.current_stream.pending, [])

    def test_search_nonces_and_wraparound_preserved(self):
        prefix = bytes(range(76))
        cases = [(0, 1, 0), (17, 4, 20), (0xFFFFFFFE, 3, 0), (0xFFFFFFFF, 2, 0)]
        for start, offset, expected_nonce in cases:
            with self.subTest(start=start, offset=offset):
                hasher, backend = self.create_hasher([offset], cpu_pause_ms=0)
                solved = hasher.search(prefix, start, 8, 0x123456)
                self.assertEqual(solved, prefix + struct.pack("<I", expected_nonce))
                self.assertEqual(backend.finishes[0]["start"], start)
                self.assertEqual(backend.finishes[0]["target"], (0x123456).to_bytes(32, "little"))
                self.assertEqual(backend.finishes[0]["prefix"], prefix)
        hasher, _backend = self.create_hasher([0xFFFFFFFF], cpu_pause_ms=0)
        self.assertIsNone(hasher.search(prefix, 99, 8, 0))

    def test_batch_and_uint32_start_semantics_unchanged(self):
        hasher, backend = self.create_hasher([0xFFFFFFFF], cpu_pause_ms=0)
        self.assertEqual(hasher._run(0x100000002, 7, 0, True), (4, 0xFFFFFFFF))
        self.assertEqual(backend.finishes[0]["start"], 2)
        self.assertEqual(backend.finishes[0]["count"], 4)
        self.assertEqual(backend.finishes[0]["keep"], 1)

    def test_zero_pause_does_not_sleep_default_one_ms_sleeps_after_completion(self):
        for options, expected in (({"cpu_pause_ms": 0}, []), ({}, [0.001])):
            with self.subTest(options=options):
                hasher, backend = self.create_hasher([1], **options)
                sleeps = []

                def sleep(seconds):
                    self.assertTrue(backend.copies[-1]["completed"])
                    self.assertEqual(backend.current_stream.pending, [])
                    sleeps.append(seconds)

                with mock.patch.object(MINER.time, "sleep", side_effect=sleep):
                    self.assertEqual(hasher._run(0, 8, 0, False)[1], 1)
                self.assertEqual(sleeps, expected)

    def test_pause_constructor_rejects_nonintegers_and_out_of_range(self):
        for value in (-1, 21, True, False, 0.5, "1", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                MINER.CudaHasher(8, cpu_pause_ms=value)
        hasher, backend = self.create_hasher([1], cpu_pause_ms=20)
        with mock.patch.object(MINER.time, "sleep") as sleep:
            hasher._run(0, 8, 0, False)
        sleep.assert_called_once_with(0.020)
        self.assertTrue(backend.copies[0]["completed"])


if __name__ == "__main__":
    unittest.main()
