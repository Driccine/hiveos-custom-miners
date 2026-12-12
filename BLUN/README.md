# BLUN — experimental CUDA reference engine (0.1.0-dev)

**Not a production miner or installable Flight Sheet.** This is an independent NVIDIA Argon2id prototype: GPU memory fill, CPU BLAKE2b initialization/finalization and independent libargon2 verification of candidates. No fee, no CPU mining fallback. One thread per candidate; not optimized. No benchmark or physical GPU test performed at publication. A local C++ CPU transcription of the memory-fill algorithm matched libargon2 on three 81-byte vectors (incrementing bytes, all zero, all 0xff); fixed expected digests are now included in the scanner. This is not a GPU execution test.

Upstream: https://github.com/lumenluz/blokun/tree/ebb9d34768fd3dbc904f869e40f8e2c8f935ffad . Mainnet blokun-1; header 81 bytes, big-endian nonce at offset 73, Argon2id v1.3 4096 KiB / t=1 / p=1 / 32-byte output / salt blokun/pow/v1. Compare digest to target big-endian; block identity remains SHA-256.

## Build on a test machine
CUDA toolkit 12.4, Python 3, libargon2.so.1. The build targets sm_75, sm_86 and sm_89; RTX 50xx not validated. No driver upgrades or rig changes. On a machine with nvcc and GPU:

```bash
cd BLUN
bash build.sh
python3 src/scan.py --self-test
````

Self-test must pass on every GPU before continuing. The scanner accepts --header (81 bytes hex), --target (32 bytes hex), --start, --batch and --devices (comma-separated CUDA indices). It returns actual measured H/s per GPU, found headers and the next nonce; it does not connect to a relay or submit work. One candidate is independently checked with libargon2 before returning. Do not use any mining results until GPU parity tests pass.

## Experimental Nostr gateway (not validated on mainnet)

The gateway uses the pinned official consensus code, requires a fresh verified tip, revalidates candidate PoW, and distinguishes local block acceptance from relay acknowledgement. It stops after at most one candidate submission to a fresh payout address. W-OTS+ is a one-time signature scheme: never reuse an address for multiple mining outputs, never share the same payout address across rigs, never provide seed words. A local submission marker is deliberately retained even on failure.

Prerequisites: Node.js 22 with WebSocket support, CUDA build and self-tests passed, git, Python 3 and libargon2. On a dedicated test machine:

```bash
cd BLUN
git clone https://github.com/lumenluz/blokun.git upstream
git -C upstream checkout --detach ebb9d34768fd3dbc904f869e40f8e2c8f935ffad
bash build.sh
node gateway.mjs --live blk1YOUR_FRESH_ADDRESS
```

This is **solo mining**, not a Stratum pool. Do not configure auto-restart or use on multiple rigs until safe payout rotation and operational tests exist. Relay acknowledgement is not proof of confirmation or maturity.

## Pending before HiveOS deployment
- Run CUDA build and verify vectors on driver 550.142 and physical RTX 2080 Ti / 30 series.
- Validate the experimental headless Nostr gateway against mainnet and verify relay acknowledgement and eventual reward maturity. The upstream contains pool-related code but no verified public Stratum endpoint was identified.
- W-OTS+ addresses must never sign more than once. Need safe payout address rotation before unattended mining; never put seed words on a rig.
- Add HiveOS h-config/h-run/h-stats, package, FS, tests for real accepted blocks and network payouts. No archive or installation URL exists yet.
