"""Verify the official v1.0.2 SHA-256 list and its minisign Ed25519 signatures."""
import base64
import hashlib
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUB = 'RWRA0GxkCXP1xdvCABffa3Lu8XBFplqC9P7JSefgpCk/NSkZ6q9k4i4Y'
EXPECTED = 'e63e5631940d7f4de16c7a37182b54385f918f2a2a826b292b9052dba5e59488'
folder = Path(__file__).resolve().parent / 'vendor'
manifest = (folder / 'SHA256SUMS').read_bytes()
if hashlib.sha256(manifest).hexdigest() != EXPECTED:
    raise SystemExit('Manifest does not match v1.0.2')
pub = base64.b64decode(PUB, validate=True)
_, sigline, comment, global_line = (folder / 'SHA256SUMS.minisig').read_bytes().splitlines()
sig = base64.b64decode(sigline, validate=True)
if sig[:2] != b'ED' or sig[2:10] != pub[2:10] or comment != b'trusted comment: PowMachina v1.0.2':
    raise SystemExit('Unexpected signature metadata')
key = Ed25519PublicKey.from_public_bytes(pub[10:])
key.verify(sig[10:], hashlib.blake2b(manifest).digest())
key.verify(base64.b64decode(global_line, validate=True), sig[10:] + comment[len(b'trusted comment: '):])
print('OK • PowMachina v1.0.2 • SHA256SUMS + minisign')
