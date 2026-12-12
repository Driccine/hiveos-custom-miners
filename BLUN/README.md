# BLUN — experimental CUDA reference engine (0.1.0-dev)

**Not a production miner or installable Flight Sheet.** This is an independent NVIDIA Argon2id prototype: GPU memory fill, CPU BLAKE2b initialization/finalization and independent libargon2 verification of candidates. No fee, no CPU mining fallback. One thread per candidate; not optimized. No benchmark or physical GPU test performed at publication.

Upstream: https://github.com/lumenluz/blokun/tree/ebb9d34768fd3dbc904f869e40f8e2c8f935ffad . Mainnet blokun-1; header 81 bytes, big-endian nonce at offset 73, Argon2id v1.3 4096 KiB / t=1 / p=1 / 32-byte output / salt blokun/pow/v1. Compare digest to target big-endian; block identity remains SHA-256.

## Build on a test machine
CUDA toolkit 12.4, Python 3, libargon2.so.1. The build targets sm_75, sm_86 and sm_89; RTX 50xx not validated. No driver upgrades or rig changes. On a machine with nvcc and GPU:

```bash
cd BLUN
bash build.sh
python3 src/scan.py --self-test
````

Self-test must pass on every GPU before continuing. The scanner accepts --header (81 bytes hex), --target (32 bytes hex), --start, --batch and --devices (comma-separated CUDA indices). It returns actual measured H/s per GPU, found headers and the next nonce; it does not connect to a relay or submit work. One candidate is independently checked with libargon2 before returning. Do not use any mining results until GPU parity tests pass.

## Pending before HiveOS deployment
- Run CUDA build and verify vectors on driver 550.142 and physical RTX 2080 Ti / 30 series.
- Build headless Nostr gateway from the pinned upstream Chain and NostrSync with fresh verified tip, validated payout address, exact template, candidate validation and relay acknowledgement. The upstream contains pool-related code but no verified public Stratum endpoint was identified.
- W-OTS+ addresses must never sign more than once. Need safe payout address rotation before unattended mining; never put seed words on a rig.
- Add HiveOS h-config/h-run/h-stats, package, FS, tests for real accepted blocks and network payouts. No archive or installation URL exists yet.
