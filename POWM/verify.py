"""Verify the official v1.0.0 SHA-256 list and its minisign Ed25519 signatures."""
import base64
import hashlib
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUB = 'RWRA0GxkCXP1xdvCABffa3Lu8XBFplqC9P7JSefgpCk/NSkZ6q9k4i4Y'
EXPECTED = '0c0b6d2811b24ac3b7d4cf295554c8a84c2605fac679a748ba2b6b06653c08ee'
folder = Path(__file__).resolve().parent / 'vendor'
manifest = (folder / 'SHA256SUMS').read_bytes()
if hashlib.sha256(manifest).hexdigest() != EXPECTED:
    raise SystemExit('Manifest does not match v1.0.0')
pub = base64.b64decode(PUB, validate=True)
_, sigline, comment, global_line = (folder / 'SHA256SUMS.minisig').read_bytes().splitlines()
sig = base64.b64decode(sigline, validate=True)
if sig[:2] != b'ED' or sig[2:10] != pub[2:10] or comment != b'trusted comment: PowMachina v1.0.0':
    raise SystemExit('Unexpected signature metadata')
key = Ed25519PublicKey.from_public_bytes(pub[10:])
key.verify(sig[10:], hashlib.blake2b(manifest).digest())
key.verify(base64.b64decode(global_line, validate=True), sig[10:] + comment[len(b'trusted comment: '):])
print('OK • PowMachina v1.0.0 • SHA256SUMS + minisign')
