# TCashMiner 1.1.0_hive.1 – experimental Low LA
Upstream: gacanga/TCashMiner v1.1.0, commit b196e3fb8c4c7b1e26088f19e132468b18bdf02b (GPL-3.0). Build checksums are pinned in build.sh. The original NVIDIA kernel bundle is reused byte-for-byte; no CUDA grid/block dimension or proof protocol is changed. The host is built with Zig 0.13.0 targeting glibc 2.17, without TLS as in the upstream portable build. No dev fee, pool or payout change.

Changes:
- Faster equivalent verification and compression of Equihash proofs; validation is retained.
- Optional per-instance pinned buffers and nonblocking streams avoid default-stream serialization. Activation: cuda_pinned=1. Default legacy path remains available (cuda_pinned=0). This is **experimental** and has not run on real GPUs yet.
- Optional cuda_map=1 prints loaded cubin, registers/thread, shared bytes, estimated occupancy per round once per GPU; no change to GPU kernels.
- SM75 (RTX 2080 Ti) and SM86 (RTX 30xx) cubin choice and all ten kernel launch dimensions are unchanged and verified with mocked CUDA calls, not actual GPU performance.
- CPU tests compare 1000 randomized round trips, five valid upstream proofs and 50 altered proofs. No promised LA or hashrate.

Start on ONE rig: sched=blocking, instances=2, cuda_pinned=0. After 5–10 minutes measure LA, CPU, Sol/s and shares. If LA remains high, try instances=1. For a separate controlled A/B test at the same instance count, use cuda_pinned=1 (verify log says pinned/nonblocking). Revert to 0 immediately on GPU errors or meaningful regression. Keep OC/PL, wallet and pool unchanged. Target LA ~3, actual result depends on rig. Do not deploy to the entire fleet before a sustained live shares test.

Local check: after stopping miner run `./tcashminer --test`. Offline CI cannot pass GPU tests without NVIDIA hardware; it verifies CPU vectors, simulated CUDA streams, GLIBC ABI and package format separately.

Build: `bash build.sh` (Linux x86_64, curl, tar, patch, Python3, g++ and binutils). The corresponding modified sources, original licenses, patch set and test code are included in the archive.
