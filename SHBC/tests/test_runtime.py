"""Offline process lifecycle tests. Fake workers never connect to a real pool/GPU."""
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HIVEOS = Path(__file__).resolve().parents[1] / "hiveos"
sys.path.insert(0, str(HIVEOS))
import hive
import runtime

ADDRESS = "shb1qqqqsyqcyq5rqwzqfpg9scrgwpugpzysny8svlr"
UUID0 = "GPU-11111111-2222-3333-4444-555555555555"
UUID5 = "GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
DEVICES = [dict(index=0, uuid=UUID0, pci="00000000:01:00.0", bus=1, name="Test GPU 0"),
           dict(index=5, uuid=UUID5, pci="00000000:07:00.0", bus=7, name="Test GPU 5")]

FAKE_WORKER = '''
import json, os, pathlib, subprocess, sys, time
args = sys.argv[1:]
def opt(name): return args[args.index(name) + 1]
worker = opt('--worker')
index = int(worker.rsplit('_g', 1)[1])
state = pathlib.Path(opt('--stats-file'))
record = dict(argv=args, cuda=os.environ['CUDA_VISIBLE_DEVICES'],
              tf32=os.environ['CUPY_TF32'], override=os.environ['NVIDIA_TF32_OVERRIDE'])
descendant = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
record.update(pid=os.getpid(), descendant=descendant.pid, started=time.monotonic())
pathlib.Path('record%d.json' % index).write_text(json.dumps(record))
print('TEST WORKER: visible startup diagnostic', flush=True)
if os.environ.get('SHBC_TEST_FAIL') == str(index):
    time.sleep(0.25)
    print('TEST WORKER: intentional dependency failure', flush=True)
    sys.exit(23)
while True:
    data = dict(updated=int(time.time()), hashrate=1000, shares=2, rejected=0, bus=1 if index == 0 else 7)
    tmp = state.with_suffix('.tmp')
    tmp.write_text(json.dumps(data)); os.replace(str(tmp), str(state))
    time.sleep(0.05)
'''


def running(pid):
    try:
        # A terminated process awaiting its parent's reaping is not running.
        return Path('/proc/{}/stat'.format(pid)).read_text().split()[2] not in ('Z', 'X')
    except FileNotFoundError:
        return False


class RuntimeTests(unittest.TestCase):
    def config(self, extra=""):
        return hive.configuration(ADDRESS + ".RingGPU01", "", "public", extra, "")

    def test_safe_uuid_mask_and_exact_math_environment(self):
        with mock.patch.dict(os.environ, {"CUPY_TF32": "1", "NVIDIA_TF32_OVERRIDE": "1",
                                          "CUDA_VISIBLE_DEVICES": "99", "OMP_WAIT_POLICY": "ACTIVE",
                                          "OPENBLAS_NUM_THREADS": "64", "OMP_NUM_THREADS": "64",
                                          "MKL_NUM_THREADS": "64"}):
            env = runtime.child_environment(DEVICES[1])
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], UUID5)
        self.assertEqual(env["CUDA_DEVICE_ORDER"], "PCI_BUS_ID")
        self.assertEqual(env["CUPY_TF32"], "0")
        self.assertEqual(env["NVIDIA_TF32_OVERRIDE"], "0")
        self.assertEqual(env["OMP_WAIT_POLICY"], "PASSIVE")
        for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            self.assertEqual(env[variable], "1")
        command = runtime.child_command(Path("/test"), self.config(), DEVICES[1], Path("/test/run"))
        self.assertEqual(command[command.index("--gpu") + 1], "0")
        self.assertEqual(command[command.index("--device") + 1], "cuda")
        self.assertIn("/test/run/gpu5.json", command)
        self.assertIn("RingGPU01_g5", command)
        self.assertEqual(command[command.index("--cpu-pause-ms") + 1], "1")
        for pause in (0, 20):
            command = runtime.child_command(Path("/test"), self.config("--cpu-pause-ms " + str(pause)),
                                            DEVICES[1], Path("/test/run"))
            self.assertEqual(command[command.index("--cpu-pause-ms") + 1], str(pause))

    def test_nvidia_inventory_preserves_physical_indices_and_unknown_telemetry(self):
        result = subprocess.CompletedProcess([], 0,
            "5, {}, 00000000:07:00.0, NVIDIA Test 5, 595.91.07, 60, N/A, 190\n".format(UUID5) +
            "0, {}, 00000000:01:00.0, NVIDIA Test 0, 595.91.07, 45, 80, 120\n".format(UUID0), "")
        with mock.patch.object(runtime.subprocess, "run", return_value=result):
            devices = runtime.nvidia_inventory()
        self.assertEqual([gpu["index"] for gpu in devices], [0, 5])
        self.assertEqual(devices[1]["bus"], 7)
        self.assertIsNone(devices[1]["fan"])

    def test_missing_gpu_and_missing_driver_fail_without_fallback(self):
        with mock.patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            with self.assertRaises(RuntimeError):
                runtime.nvidia_inventory()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "miner").mkdir()
            (root / "miner/gpu_miner.py").write_text(FAKE_WORKER)
            supervisor = runtime.Supervisor(self.config("--gpus 2"), root=root)
            with mock.patch.object(runtime, "nvidia_inventory", return_value=DEVICES):
                self.assertEqual(supervisor.run(), 1)
            self.assertEqual(supervisor.children, [])

    def test_fresh_zero_rates_trip_watchdog(self):
        with tempfile.TemporaryDirectory() as temp:
            supervisor = runtime.Supervisor(self.config(), root=temp)
            supervisor.state_dir.mkdir()
            supervisor.manifest = dict(started=time.time() - 10)
            process = mock.Mock()
            process.poll.return_value = None
            supervisor.children = [dict(process=process, gpu=DEVICES[0], launched=0,
                                        last_progress=None, last_update=0)]
            hive.atomic_json(supervisor.state_dir / "gpu0.json", dict(updated=time.time(), hashrate=0, bus=1))
            self.assertEqual(supervisor.check_liveness(now=181), 1)

    def test_child_failure_propagates_and_all_descendants_stop(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "miner").mkdir()
            (root / "miner/gpu_miner.py").write_text(FAKE_WORKER)
            supervisor = runtime.Supervisor(self.config(), root=root)
            with mock.patch.object(runtime, "nvidia_inventory", return_value=[dict(d) for d in DEVICES]), \
                    mock.patch.dict(os.environ, {"SHBC_TEST_FAIL": "0"}), mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                self.assertEqual(supervisor.run(), 23)
                logs = output.getvalue()
            self.assertIn("intentional dependency failure", logs)
            self.assertIn("code 23", logs)
            self.assertTrue((root / "record0.json").exists())
            self.assertFalse((root / "record5.json").exists(), "A worker failed before the second GPU should start")
            for record_path in root.glob("record*.json"):
                record = json.loads(record_path.read_text())
                self.assertFalse(running(record["pid"]))
                self.assertFalse(running(record["descendant"]))
            manifest = hive.read_json(root / "run/manifest.json")
            self.assertEqual(manifest["status"], "failed")
            self.assertEqual(hive.stats(root / "run", "test").split(" ", 1)[0], "0.000000")

    def test_real_workers_start_two_seconds_apart_with_fresh_heartbeat(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "miner").mkdir()
            (root / "miner/gpu_miner.py").write_text(FAKE_WORKER)
            supervisor = runtime.Supervisor(self.config(), root=root)
            results = []
            thread = threading.Thread(target=lambda: results.append(supervisor.run()))
            with mock.patch.object(runtime, "nvidia_inventory", return_value=[dict(d) for d in DEVICES]), \
                    mock.patch.dict(os.environ, {"SHBC_TEST_FAIL": "none"}), \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                thread.start()
                try:
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline:
                        if hive.read_json(root / "record5.json"):
                            break
                        self.assertTrue(thread.is_alive(), "Supervisor exited before launching both workers")
                        time.sleep(0.05)
                    else:
                        self.fail("Second simulated worker did not start")
                    first = hive.read_json(root / "record0.json")
                    second = hive.read_json(root / "record5.json")
                    self.assertGreaterEqual(second["started"] - first["started"], 1.8)
                    state = hive.read_json(root / "run/manifest.json")
                    self.assertLess(time.time() - state["heartbeat"], 1)
                    self.assertEqual(len([gpu for gpu in state["gpus"] if gpu.get("pid")]), 2)
                finally:
                    supervisor.stop_event.set()
                    thread.join(timeout=8)
            self.assertFalse(thread.is_alive())
            self.assertEqual(results, [0])

    def test_real_supervisor_sigterm_stops_workers_cleanly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for file in ("runtime.py", "hive.py"):
                shutil.copyfile(str(HIVEOS / file), str(root / file))
            (root / "miner").mkdir()
            (root / "miner/gpu_miner.py").write_text(FAKE_WORKER)
            (root / "bin").mkdir()
            smi = root / "bin/nvidia-smi"
            smi.write_text("#!/bin/sh\nprintf '%s\\n' '0, " + UUID0 +
                           ", 00000000:01:00.0, Test GPU 0, 595.91.07, 45, 80, 120' '5, " + UUID5 +
                           ", 00000000:07:00.0, Test GPU 5, 595.91.07, 45, 80, 120'\n")
            smi.chmod(0o755)
            hive.atomic_json(root / "config.json", self.config())
            env = dict(os.environ, PATH=str(root / "bin") + os.pathsep + os.environ.get("PATH", ""))
            env.pop("SHBC_TEST_FAIL", None)
            process = subprocess.Popen([sys.executable, "-B", str(root / "runtime.py"), "run", str(root / "config.json")],
                                       env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
            try:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if hive.read_json(root / "run/gpu0.json"):
                        break
                    if process.poll() is not None:
                        self.fail(process.communicate()[0])
                    time.sleep(0.05)
                else:
                    self.fail("Fake worker did not report within 8 seconds")
                process.send_signal(signal.SIGTERM)
                output, _ = process.communicate(timeout=8)
                self.assertEqual(process.returncode, 0, output)
                manifest = hive.read_json(root / "run/manifest.json")
                self.assertEqual(manifest["status"], "stopped")
                record = hive.read_json(root / "record0.json")
                self.assertFalse(running(record["pid"]))
                self.assertFalse(running(record["descendant"]))
                self.assertEqual(record["cuda"], UUID0)
                self.assertEqual(record["tf32"], "0")
                self.assertFalse((root / "record5.json").exists(), "SIGTERM during staggering must prevent GPU 5 launch")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_command_has_no_wallet_pool_or_stats(self):
        command = runtime.benchmark_command(Path("/test"), 15, 4096)
        self.assertEqual(command[command.index("--gpu") + 1], "0")
        self.assertEqual(command[command.index("--device") + 1], "cuda")
        self.assertEqual(command[command.index("--bench") + 1], "15")
        self.assertEqual(command[command.index("--batch") + 1], "4096")
        self.assertEqual(command[command.index("--cpu-pause-ms") + 1], "1")
        for pause in (0, 20):
            changed = runtime.benchmark_command(Path("/test"), 15, 4096, cpu_pause_ms=pause)
            self.assertEqual(changed[changed.index("--cpu-pause-ms") + 1], str(pause))
        for option in ("--address", "--pool", "--worker", "--stats-file"):
            self.assertNotIn(option, command)
        self.assertEqual(runtime.gpu_selection("5,0"), [5, 0])
        self.assertIsNone(runtime.gpu_selection("all"))
        with self.assertRaises(ValueError):
            runtime.gpu_selection("0,0")

    def test_benchmark_uses_physical_uuid_and_propagates_first_failure(self):
        worker = '''
import json, os, pathlib, sys
with pathlib.Path('benchmark-records.jsonl').open('a') as f:
    f.write(json.dumps(dict(uuid=os.environ['CUDA_VISIBLE_DEVICES'], args=sys.argv[1:])) + '\\n')
print('TEST ONLY: benchmark output', flush=True)
sys.exit(23 if os.environ.get('SHBC_TEST_BENCH_FAIL') == os.environ['CUDA_VISIBLE_DEVICES'] else 0)
'''
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "miner").mkdir()
            (root / "miner/gpu_miner.py").write_text(worker)
            with mock.patch.object(runtime, "nvidia_inventory", return_value=DEVICES), \
                    mock.patch.dict(os.environ, {"SHBC_TEST_BENCH_FAIL": "none"}), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                self.assertEqual(runtime.benchmark([5, 0], 15, 4096, root=root, cpu_pause_ms=20), 0)
            records = [json.loads(line) for line in (root / "benchmark-records.jsonl").read_text().splitlines()]
            self.assertEqual([r["uuid"] for r in records], [UUID0, UUID5])
            self.assertEqual(output.getvalue().count("TEST ONLY: benchmark output"), 2)
            for record in records:
                self.assertEqual(record["args"][record["args"].index("--gpu") + 1], "0")
                self.assertNotIn("--pool", record["args"])
                self.assertEqual(record["args"][record["args"].index("--cpu-pause-ms") + 1], "20")
            (root / "benchmark-records.jsonl").unlink()
            with mock.patch.object(runtime, "nvidia_inventory", return_value=DEVICES), \
                    mock.patch.dict(os.environ, {"SHBC_TEST_BENCH_FAIL": UUID0}):
                self.assertEqual(runtime.benchmark(None, 15, 4096, root=root), 23)
            records = [json.loads(line) for line in (root / "benchmark-records.jsonl").read_text().splitlines()]
            self.assertEqual([r["uuid"] for r in records], [UUID0])

    def test_benchmark_rejects_bad_pause_before_touching_devices(self):
        for invalid in (-1, 21, True, None, 1.5, "1"):
            with mock.patch.object(runtime, "nvidia_inventory") as inventory:
                with self.assertRaises(ValueError):
                    runtime.benchmark(cpu_pause_ms=invalid)
                inventory.assert_not_called()

    def test_benchmark_and_miner_share_exclusive_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            held = runtime.acquire_lock(root / "run")
            try:
                with mock.patch.object(runtime, "nvidia_inventory") as inventory:
                    self.assertEqual(runtime.benchmark(root=root), 1)
                    inventory.assert_not_called()
            finally:
                held.close()
            # Lock is immediately reusable after release.
            released = runtime.acquire_lock(root / "run")
            released.close()


if __name__ == "__main__":
    unittest.main()
