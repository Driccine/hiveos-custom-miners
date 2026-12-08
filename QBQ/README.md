# QBQ HiveOS packaging fix

Upstream v1.0.2, unchanged CUDA binary. Archive name qubiqoin-1.0.2.tar.gz matches its qubiqoin/ directory. Original h-stats already reports accepted/rejected shares; this patch adds stale shares to ar. No fabricated per-GPU hashrates. Node is separate and must be synchronized.

FS: Coin QBQ; wallet your public address; Pool Configure in miner; Custom; name qubiqoin; algorithm kryptohash; template %WAL%; URL http://127.0.0.1:40334; extra --backend cuda --report-interval 10.

Build: bash QBQ/build.sh. Release tag qbq-v1.0.2-hive.1. Upstream source https://github.com/qubiqoin/qubiqoin/tree/v1.0.2 (f8294bc6b2e0084b193dfb8dbf649d391b06a77dedcfbbc1f7efe944448efc44). Upstream licenses and NOTICE retained. Experimental until rig shares verified.
