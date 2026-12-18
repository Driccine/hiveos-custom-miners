"""Host-side invariants for the experimental CUDA profile; not a GPU/share test."""
import functools
import operator
import random
import unittest


def xor_shuffle(values):
    """Simulate the previous CUDA warp all-reduce using simultaneous shuffles."""
    values = tuple(values)
    for offset in (16, 8, 4, 2, 1):
        values = tuple(v ^ values[lane ^ offset] for lane, v in enumerate(values))
    return values


class TestCudaMath(unittest.TestCase):
    def test_native_xor_equivalent_to_shuffle(self):
        rng = random.Random(0x7EA)
        cases = [
            [0] * 32,
            [0xFFFFFFFF] * 32,
            list(range(32)),
            [1 << lane for lane in range(32)],
        ]
        for _ in range(1000):
            cases.append([rng.getrandbits(32) for _ in range(32)])
        for values in cases:
            expected = functools.reduce(operator.xor, values)
            self.assertEqual(xor_shuffle(values), (expected,) * 32)

    def test_launch_mapping_including_partial_last_block(self):
        for hpb in (2, 4, 8):
            for count in (*range(1, 257), 1023, 1024, 1025):
                blocks = (count + hpb - 1) // hpb
                # One warp per attempt; no partial warp, even on the last block.
                active = []
                for block in range(blocks):
                    for warp in range(hpb):
                        idx = block * hpb + warp
                        if idx < count:
                            active.append(idx)
                self.assertEqual(active, list(range(count)))
                self.assertLessEqual(32 * hpb, 1024)

    def test_static_shared_storage_budget(self):
        # Kernel arrays: scratch 4 KiB/warp, plus 1 KiB/warp in light mode.
        # All proposed values are <= 48 KiB default shared limit per block.
        for hpb in (2, 4, 8):
            self.assertLessEqual(hpb * 4096, 48 * 1024)
            self.assertLessEqual(hpb * (4096 + 1024), 48 * 1024)


if __name__ == "__main__":
    unittest.main()
