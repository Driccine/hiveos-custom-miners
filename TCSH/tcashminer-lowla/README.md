# TCashMiner 1.1.0_hive.3 – experimental grouped-host Low LA

Upstream: gacanga/TCashMiner v1.1.0, commit b196e3fb8c4c7b1e26088f19e132468b18bdf02b (GPL-3.0). Build checksums are pinned in build.sh. The original NVIDIA kernel bundle is reused byte-for-byte; no CUDA grid/block dimension or proof protocol is changed. Portable glibc 2.17 binary, no dev fee, pool or payout change.

## What changed from hive.2
The CPU proof optimizations of hive.2 remain. On rigs with many GPUs but only two logical CPU cores, one dedicated thread per GPU solver can still saturate the host and cause frequent wakeups/context switches. This experimental release adds a bounded host scheduler:
- A single worker can manage multiple independent CUDA streams. Every solver retains its own context/VRAM, nonce counter, job snapshot and pinned buffers.
- It submits GPU work asynchronously, checks completion, and sleeps for the selected interval if no stream is ready. It never spins in a tight polling loop when no work progresses.
- Each nonce has at most one in-flight submission per solver. The full CPU proof validation, exact Sol/s accounting, targets and share/job checks are unchanged.
- If pinned memory or stream query is unavailable, the group explicitly falls back to dedicated workers. A CUDA error stops the miner for the existing restart mechanism.
- Dedicated legacy mode remains available using host_workers=0. GPU driver event threads are not affected.

## Flight sheets
| Profile | GPU instances | host workers | idle poll |
| --- | ---: | ---: | ---: |
| Low-LA (two-core rig) | 1 | 1 | 700 us |
| Balanced | 1 | 2 | 500 us |
| Performance | 2 | dedicated | n/a |
| Legacy Transfers | 1 | dedicated, no pinned transfers | n/a |

Use the new install URL, keep your wallet, pool, drivers, frequencies and power limits. Test Low-LA on one two-core rig. Confirm version hive.3, the line "host scheduler: 1 grouped worker(s)" and no fallback in the logs. Wait 15 minutes; record LA1/LA5/LA15, Sol/s, context switches and accepted/rejected shares. If Sol/s drops significantly, test Balanced (same instances, 2 host workers). Roll back to hive.2 or set host_workers=0 if grouped mode is unstable. No GPU or LA benchmark is claimed; reducing host worker count can cost throughput.

Configuration `host_workers=0..64` and `poll_us=100..20000`. Prefer pinned buffers and blocking scheduling. Grouped mode is supported in regular mining and `--bench` (one solver per GPU in the benchmark). No automatic clock, GPU count or driver changes.

```bash
uptime; nproc; vmstat 1 10
ps -C tcashminer -L -o pid,tid,stat,pcpu,wchan:25
nvidia-smi --query-gpu=index,name,utilization.gpu --format=csv
```

Offline tests compare 4,000 full BLAKE3 outputs against scalar, 10,000 exact duplicate checks, and 5 valid/50 altered proofs vs upstream and hive.1. Mocked CUDA tests verify interleaved streams across distinct contexts, non-ready handling, reuse protection, and failure cleanup. A fake-device integration test exercises six solvers with one and two host threads, verifies unique nonces, full proof validation, stale/corrupt share handling, dedicated fallback and failure cleanup. These tests are not physical GPU validation.

Build: `bash build.sh` (Linux x86_64, curl, tar, patch, Python3, g++ and binutils). Matching modified sources, original licenses, patch set and test code are included in the archive.
