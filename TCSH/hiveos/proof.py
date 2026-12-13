"""TCASH Equihash(200,9) list hash and independent candidate validation."""
import hashlib
import struct

IV = (0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19)
PERM = (2, 6, 3, 10, 7, 0, 4, 13, 1, 11, 12, 5, 9, 14, 15, 8)
CONTEXT = b'TCASH 2026-12-06 Equihash 200,9 list hash'
MASK = 0xffffffff
SIZE = 1344
PREFIX = bytes.fromhex("fd4005")
# Published TCASH v1 list-hash test vectors, indices 0, 1, 2 and 2^20 - 1.
V1 = bytes(range(108)) + bytes(4) + bytes((177 + 3*i) & 255 for i in range(28))
G = (0, 1, 2, 1048575)
EXPECTED = (
    "78188cf215f6235b0959fde107c8b5bae63b6742d8de2ceb775e0e7dfc246f3e90e9e225d9f2ffe6199740c27c3eb493b3f0",
    "d8712f0432ad1e70336e1e780cd9307ae4c047a243f5174d9b82724e4aa27f41e8fbe91e731a64bf00657e063fd00776e69c",
    "99011126f85e680849c91c8b7f02f34baa70065e1fda961a45f341cacabd23fddc91c1568c5c434bc7a76ca1f2c4e0141782",
    "e2386efb5cf16dad9f9a2c56577152a4d2a5635f2d2417f4fe5ddf29c0b056f1f9686bc99f3aff86e5d6de0a8b8366fbca7c",
)


def compress(key, msg, length, flags):
    # All TCASH inputs fit in one BLAKE3 chunk. Counter = 0.
    v = list(key) + list(IV[:4]) + [0, 0, length, flags]
    def mix(a, b, c, d, x, y):
        for word, r, s in ((x, 16, 12), (y, 8, 7)):
            v[a] = (v[a] + v[b] + word) & MASK
            t = v[d] ^ v[a]
            v[d] = ((t >> r) | (t << (32-r))) & MASK
            v[c] = (v[c] + v[d]) & MASK
            t = v[b] ^ v[c]
            v[b] = ((t >> s) | (t << (32-s))) & MASK
    for _ in range(7):
        for i in range(4):
            mix(i, 4+i, 8+i, 12+i, msg[2*i], msg[2*i+1])
        for i in range(4):
            mix(i, 4+(i+1)%4, 8+(i+2)%4, 12+(i+3)%4, msg[8+2*i], msg[9+2*i])
        msg = [msg[n] for n in PERM]
    return tuple(v[i] ^ v[i+8] for i in range(8)) + tuple(v[i+8] ^ key[i] for i in range(8))


KEY = compress(IV, struct.unpack('<16I', CONTEXT.ljust(64, b'\0')), len(CONTEXT), 43)[:8]


def state(header):
    if len(header) != 140:
        raise ValueError("header length")
    k = compress(KEY, struct.unpack_from('<16I', header), 64, 65)[:8]
    cv = compress(k, struct.unpack_from('<16I', header, 64), 64, 64)[:8]
    return struct.pack('<8I', *cv) + header[128:]


def entry(pre, group):
    key = struct.unpack_from('<8I', pre)
    m = struct.unpack_from('<3I', pre, 32) + (group,) + (0,) * 12
    return struct.pack('<16I', *compress(key, m, 16, 74))[:50]


def selftest():
    pre = state(V1)
    if any(entry(pre, g).hex() != expected for g, expected in zip(G, EXPECTED)):
        raise RuntimeError("TCASH BLAKE3 v1 self-test failed")


def share_hash(header, proof):
    return hashlib.sha256(hashlib.sha256(header + PREFIX + proof).digest()).digest()[::-1]


def verify(header, proof):
    """Check distinct leaves, canonical pair order and all 9 collision levels."""
    if len(proof) != SIZE:
        return False
    bits = int.from_bytes(proof, 'big')
    ids = [(bits >> (21*i)) & 0x1fffff for i in range(511, -1, -1)]
    if len(set(ids)) != 512:
        return False
    pre = state(header)
    hashes = []
    for idx in ids:
        pair = entry(pre, idx // 2)
        hashes.append(int.from_bytes(pair[25:] if idx & 1 else pair[:25], 'big'))
    for level in range(1, 10):
        merged = []
        for j in range(0, len(hashes), 2):
            h = hashes[j] ^ hashes[j+1]
            if ids[j] >= ids[j+1] or h >> (200 - 20 * level):
                return False
            merged.append(h)
        hashes = merged
        ids = ids[::2]
    return hashes == [0]
