# Z0 QPoW — HiveOS experimental
Official upstream v1.0.0: https://github.com/z0-Network/z0-Miner/tree/v1.0.0 (Apache-2.0). Wrapper adds no fee. Build with bash Z0/build.sh; verifies official archive SHA-256. Requires glibc >= 2.34. Default Vulkan (wgpu), CUDA requires driver >=580 and NVRTC. No driver changes. GPU runtime not tested.

Flight Sheet: Custom, name z0-miner, algo qpow, wallet template %WAL%, pool URL https://pool.z0.network, extra --engine wgpu. Install URL requires a published archive. Official miner discovers QUIC endpoint itself. No CPU fallback. Live upstream log exposes aggregate hashrate and accepted/rejected shares only; individual GPU hashrates not available in this wrapper. HiveOS aggregate displayed as one entry, not a physical GPU measurement.
