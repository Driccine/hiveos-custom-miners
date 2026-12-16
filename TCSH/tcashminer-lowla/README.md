# TCashMiner 1.1.0_hive.2 – experimental Low LA

Upstream: gacanga/TCashMiner v1.1.0, commit b196e3fb8c4c7b1e26088f19e132468b18bdf02b (GPL-3.0). Build checksums are pinned in build.sh. The original NVIDIA kernel bundle is reused byte-for-byte; no CUDA grid/block dimension or proof protocol is changed. The host is built with Zig 0.13.0 targeting glibc 2.17, without TLS as in the upstream portable build. No dev fee, pool or payout change.

## Changes from 1.1.0_hive.1
- SSE2 on x86-64 computes four independent BLAKE3 list calls together when fully verifying each Equihash proof. Scalar fallback on other architectures. No validation, difficulty, hash, nonce, share check or Sol/s accounting removed.
- Exact duplicate checks use a bounded, allocation-free hash table rather than sorting 512 indices multiple times. Candidate deduplication reuses the already validated output vector.
- Low-LA flight sheet enables experimental pinned/nonblocking CUDA transfers, one solver instance per GPU and blocking scheduling. Original per-instance allocations/fallback preserved; no kernel changes.
- Performance profile uses two instances, and Legacy Transfers profile disables pinned buffers for A/B comparison. Kernel occupancy logging can still be enabled with cuda_map=1.

## Test on ONE rig
Use the new install URL (not the upstream gacanga release), keep the same wallet, pool, drivers, frequencies and power limits. Import the Low-LA flight sheet and verify that the miner displays 1.1.0_hive.2, solver instances x1, and pinned/nonblocking. After 5–15 minutes record LA1/LA5/LA15, Sol/s and accepted / rejected shares. If CUDA errors occur, try Legacy Transfers or return to the previous flight sheet. Only if the new one-instance profile leaves headroom and GPU throughput is lower, try Performance (two instances).
A sustained live test is required before fleet deployment. LA includes runnable and uninterruptible tasks; CPU validation timing alone cannot predict it. No promised GPU performance, LA or shares.

Linux rig diagnostic:
```bash
uptime
nproc
vmstat 1 5
ps -eLo pid,tid,stat,pcpu,comm --sort=-pcpu | head -25
nvidia-smi --query-gpu=index,name,utilization.gpu,utilization.memory,power.draw --format=csv
```

Local test after stopping miner: `./tcashminer --test`. Offline CI cannot pass GPU tests without NVIDIA hardware; it verifies CPU vectors, simulated CUDA streams, GLIBC ABI and package format separately. Existing CUDA kernels unchanged. Tests additionally compare 4,000 full BLAKE3 outputs against scalar, 10,000 exact duplicate checks, and 5 valid/50 altered proofs vs upstream and hive.1. Benchmarks in CI measure proof validation only.

Build: `bash build.sh` (Linux x86_64, curl, tar, patch, Python3, g++ and binutils). Matching modified sources, original licenses, patch set and test code are included in the archive.
