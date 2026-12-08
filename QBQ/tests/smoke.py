"""Exercise the sourced HiveOS callbacks in isolation, using two simulated GPUs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

package = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in ("h-config.sh", "qubiqoin-check.sh", "h-stats.sh", "gpu-status", "h-run.sh"):
        shutil.copy2(package / name, root / name)
    conf = root / "miner.conf"
    (root / "h-manifest.conf").write_text(
        "CUSTOM_VERSION=1.0.2_hive.2\nCUSTOM_DEFAULT_NODE=\n"
        "CUSTOM_CONFIG_FILENAME={}\nCUSTOM_LOG_BASENAME={}\n".format(conf, root / "miner"))
    address = "dqbq1qf4x56n2df4x56n2df4x56n2df4x56n2df4x56n2df4x56n2df4xs6x2exk"
    cfg_script = 'CUSTOM_TEMPLATE=$1; CUSTOM_URL=$2; CUSTOM_USER_CONFIG=$3; source ./h-config.sh'
    def configure(extra, wallet=address):
        return subprocess.run(["bash", "-c", cfg_script, "test", wallet, "http://192.168.1.10:40334", extra],
                              cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode
    assert configure("--report-interval 10") == 0
    assert "ADDRESS=" + address in conf.read_text() and "ARG=cuda" in conf.read_text()
    assert configure("--backend cpu") != 0 and not conf.exists()
    assert configure("", "bad-address") != 0 and not conf.exists()
    assert configure("--backend cuda --devices 2,0") == 0
    assert "ARG=2,0" in conf.read_text()
    # NSMI returns the two cards in a different order than the miner.
    smi = root / "nvidia-smi"
    smi.write_text("#!/bin/sh\necho '00000000:04:00.0, 51, 22'\necho '00000000:0A:00.0, 65, 81'\n")
    smi.chmod(0o755)
    sample_path = root / "gpu.json"
    env = dict(os.environ, QBQ_HIVE_STATS_FILE=str(sample_path),
               PATH=str(root) + ":" + os.environ["PATH"])
    def hive():
        line = subprocess.check_output(["bash", "-c", 'source ./h-stats.sh; echo "$khs $stats"'],
                                       cwd=root, env=env, text=True)
        khs, stats = line.split(maxsplit=1)
        return float(khs), json.loads(stats)
    assert hive() == (0, None)
    # Start via the ordinary run script. A stub records arguments and stays alive
    # until SIGTERM; this also checks the lock, address propagation and process cleanup.
    binary = root / "qubiqoin-miner"
    binary.write_text("""#!/bin/bash
if [[ $1 == --version ]]; then echo 'qubiqoin-miner 1.0.2'; exit; fi
printf '%s\\n' "$QUBIQOIN_MINER_ADDRESS" "$@" > argv
exec sleep 60
""")
    binary.chmod(0o755)
    import hashlib
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    (root / "qubiqoin-miner.sha256").write_text(digest + "  qubiqoin-miner\n")
    env.update(QUBIQOIN_FAIL_WAIT="0", QUBIQOIN_LOCK=str(root / "lock"))
    runner = subprocess.Popen(["./h-run.sh"], cwd=root, env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 5
        argv = root / "argv"
        while not argv.exists() and time.monotonic() < until:
            time.sleep(0.02)
        assert argv.read_text().splitlines() == [
            address, "--node", "http://192.168.1.10:40334", "--json", "--backend", "cuda", "--devices", "2,0"]
        assert not sample_path.exists()
        duplicate = subprocess.run(["./h-run.sh"], env=env, cwd=root, capture_output=True, timeout=5)
        assert duplicate.returncode and b"already running" in duplicate.stderr
    finally:
        runner.terminate()
        runner.wait(timeout=3)
    binary.unlink()
    # Run the real binary against a closed loopback port. This checks its reporter
    # and executable identity without requiring a GPU or submitting any work.
    shutil.copy2(package / "qubiqoin-miner", binary)
    native = root / "native.json"
    proc = subprocess.Popen(
        [str(binary), "--backend", "cpu", "--threads", "1", "--report-interval", "1",
         "--address", address, "--node", "http://127.0.0.1:1", "--json"],
        env=dict(env, QBQ_HIVE_STATS_FILE=str(native)), stdout=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 8
        while not native.exists() and time.monotonic() < until:
            time.sleep(0.05)
        real = json.loads(native.read_text())
        assert real["pid"] == proc.pid and real["state"] == "checking_node" and real["gpus"] == []
        gpus = [dict(index=2, pci_bus_id="00000000:0a:00.0", hashes=90000, interval_hashes=90000, hashrate_hs=9000),
                dict(index=0, pci_bus_id="00000000:04:00.0", hashes=30000, interval_hashes=30000, hashrate_hs=3000)]
        sample = dict(timestamp=int(time.time()), pid=proc.pid, gpus=gpus, state="mining",
                      interval_secs=10, report_interval=10, uptime_secs=18, height=2, last_share_at=0,
                      accepted_shares=7, rejected_shares=2, stale_shares=1, blocks=1)
        sample_path.write_text(json.dumps(sample))
        khs, stats = hive()
        assert khs == 12 and stats["hs_units"] == "hs" and stats["hs"] == [9000, 3000]
        assert stats["bus_numbers"] == [10, 4] and stats["temp"] == [65, 51] and stats["fan"] == [81, 22]
        assert stats["ar"] == [7, 2, 1] and stats["blocks"] == 1
        table = subprocess.check_output(["./gpu-status"], env=env, cwd=root, text=True)
        assert "0.012 MH/s" in table and "90000" in table
        for state in ("checking_node", "waiting_for_work", "preparing_dataset", "paused", "stopped"):
            sample_path.write_text(json.dumps(dict(sample, state=state)))
            assert hive()[1]["hs"] == [0, 0] and hive()[1]["ar"] == [7, 2, 1]
        sample_path.write_text(json.dumps(dict(sample, timestamp=int(time.time()) - 45)))
        assert hive() == (0, None)
        sample_path.write_text(json.dumps(sample))
    finally:
        proc.terminate()
        proc.wait(timeout=3)
    assert hive() == (0, None)
print("Hive callbacks, CUDA-only configuration, PCI mapping, counters, console, stale and stopped sessions: OK")
