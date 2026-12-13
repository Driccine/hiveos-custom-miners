#!/usr/bin/env python3
"""Supervise one official CUDA miner per physical NVIDIA GPU."""
import argparse
import csv
import fcntl
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
import uuid

from hive import atomic_json, load_config, numeric, pci_identity, read_json

ROOT = Path(__file__).resolve().parent
PRINT_LOCK = threading.Lock()
START_STAGGER_SECONDS = 2.0


def log(message):
    with PRINT_LOCK:
        print(time.strftime("%Y-%m-%d %H:%M:%S") + " " + message, flush=True)


def nvidia_inventory():
    fields = "index,uuid,pci.bus_id,name,driver_version,temperature.gpu,fan.speed,power.draw"
    result = subprocess.run(["nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=10)
    if result.returncode:
        raise RuntimeError("nvidia-smi failed: " + result.stderr.strip()[-500:])
    devices = []
    for row in csv.reader(result.stdout.splitlines(), skipinitialspace=True):
        if len(row) != 8:
            raise RuntimeError("Unexpected NVIDIA inventory response; cannot map GPU indices safely.")
        index, identity, pci, name, driver, temp, fan, power = [value.strip() for value in row]
        if (not index.isdigit() or not re.fullmatch(r"GPU-[0-9A-Fa-f-]{36}", identity)):
            raise RuntimeError("Invalid GPU UUID/index in NVIDIA inventory.")
        bus = pci_identity(pci)[1]
        devices.append(dict(index=int(index), uuid=identity, pci=pci, bus=bus, name=name,
                            driver=driver, temp=numeric(temp), fan=numeric(fan), power=numeric(power)))
    if not devices or len({gpu["index"] for gpu in devices}) != len(devices) or len({gpu["uuid"] for gpu in devices}) != len(devices):
        raise RuntimeError("No NVIDIA GPU found or duplicate device identities; refusing CPU fallback.")
    return sorted(devices, key=lambda gpu: gpu["index"])


def child_command(root, config, gpu, state_dir):
    suffix = "_g{}".format(gpu["index"])
    worker = config["worker"][:32 - len(suffix)] + suffix
    return [sys.executable, "-B", "-u", str(Path(root) / "miner" / "gpu_miner.py"),
            "--device", "cuda", "--gpu", "0", "--address", config["address"],
            "--worker", worker, "--pool", config["pool"], "--mode", config["mode"],
            "--batch", str(config["batch"]), "--report-every", str(config["report_every"]),
            "--cpu-pause-ms", str(config.get("cpu_pause_ms", 1)),
            "--stats-file", str(Path(state_dir) / "gpu{}.json".format(gpu["index"]))]


def child_environment(gpu):
    environment = os.environ.copy()
    environment.update(CUDA_VISIBLE_DEVICES=gpu["uuid"], CUDA_DEVICE_ORDER="PCI_BUS_ID",
                       CUPY_TF32="0", NVIDIA_TF32_OVERRIDE="0", PYTHONUNBUFFERED="1",
                       OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
                       OMP_WAIT_POLICY="PASSIVE")
    return environment


def acquire_lock(state_dir):
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    lock = (state_dir / "supervisor.lock").open("a")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("Another shbc-gpu miner or benchmark owns this package; stop it first.")
    return lock


def select_devices(devices, requested):
    if requested is None:
        return devices
    found = {gpu["index"] for gpu in devices}
    missing = set(requested) - found
    if missing:
        raise RuntimeError("Requested NVIDIA GPU indices do not exist: " + ", ".join(str(i) for i in sorted(missing)))
    return [gpu for gpu in devices if gpu["index"] in requested]


def gpu_selection(value):
    if value == "all":
        return None
    if not re.fullmatch(r"[0-9]{1,3}(,[0-9]{1,3})*", value):
        raise ValueError("Use all or physical NVIDIA indices, for example 0,2,5.")
    requested = [int(item) for item in value.split(",")]
    if len(set(requested)) != len(requested):
        raise ValueError("Each GPU index must appear once.")
    return requested


def benchmark_command(root, seconds, batch, cpu_pause_ms=1):
    return [sys.executable, "-B", "-u", str(Path(root) / "miner" / "gpu_miner.py"),
            "--device", "cuda", "--gpu", "0", "--bench", str(seconds), "--batch", str(batch),
            "--cpu-pause-ms", str(cpu_pause_ms)]


class Supervisor:
    def __init__(self, config, root=ROOT):
        self.config = config
        self.root = Path(root)
        self.state_dir = self.root / "run"
        self.children = []
        self.stop_event = threading.Event()
        self.lock = None
        self.manifest = {}

    def save(self):
        self.manifest["heartbeat"] = time.time()
        atomic_json(self.state_dir / "manifest.json", self.manifest, 0o644)

    def prepare(self):
        self.lock = acquire_lock(self.state_dir)
        devices = select_devices(nvidia_inventory(), self.config["gpus"])
        if not (self.root / "miner" / "gpu_miner.py").is_file():
            raise RuntimeError("The official miner source is missing; reinstall the complete package.")
        for path in self.state_dir.glob("gpu*.json"):
            if re.fullmatch(r"gpu[0-9]+\.json", path.name):
                path.unlink()
        now = time.time()
        self.manifest = dict(schema=1, session=str(uuid.uuid4()), pid=os.getpid(), started=now,
                             heartbeat=now, telemetry_at=now, status="starting",
                             report_every=self.config["report_every"], gpus=devices)
        self.save()
        return devices

    def output(self, child):
        try:
            for line in child["process"].stdout:
                log("[GPU {}] {}".format(child["gpu"]["index"], line.rstrip()))
        finally:
            child["process"].stdout.close()

    def start(self, devices):
        log("SHBC: HTTPS pool {} / {} mode / CUDA; waiting for kernel self-tests and actual work.".format(
            self.config["pool"], self.config["mode"]))
        for gpu in devices:
            if self.stop_event.is_set():
                return 0
            if self.children:
                # Spread NVRTC compilation and CPU reference self-tests across cards.
                # Continue checking child exits and stop requests during the wait.
                deadline = self.children[-1]["launched"] + START_STAGGER_SECONDS
                while True:
                    if self.stop_event.is_set():
                        return 0
                    failure = self.check_liveness()
                    if failure is not None:
                        return failure
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    if self.stop_event.wait(min(0.25, remaining)):
                        return 0
            process = subprocess.Popen(child_command(self.root, self.config, gpu, self.state_dir),
                                       env=child_environment(gpu), cwd=str(self.root),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       universal_newlines=True, bufsize=1, start_new_session=True)
            gpu["pid"] = process.pid
            child = dict(process=process, gpu=gpu, launched=time.monotonic(), last_progress=None,
                         last_update=0)
            self.children.append(child)
            thread = threading.Thread(target=self.output, args=(child,), daemon=True)
            child["thread"] = thread
            thread.start()
            log("[GPU {}] Starting {} at PCI {} (PID {}); hashrate not confirmed yet.".format(
                gpu["index"], gpu["name"], gpu["pci"], process.pid))
            # One fresh heartbeat per launch keeps long multi-GPU start sequences
            # visible to HiveOS, including cards which have not started yet.
            self.save()
        return None

    def check_liveness(self, now=None):
        now = time.monotonic() if now is None else now
        wall = time.time()
        for child in self.children:
            gpu, process = child["gpu"], child["process"]
            code = process.poll()
            if code is not None:
                log("[GPU {}] Miner exited with code {}; the error is in the preceding log.".format(gpu["index"], code))
                return code if code > 0 else (128 - code if code < 0 else 1)
            data = read_json(self.state_dir / "gpu{}.json".format(gpu["index"]))
            updated, rate = numeric(data.get("updated")), numeric(data.get("hashrate"))
            current = (updated is not None and updated >= math.floor(self.manifest["started"]) and
                       -5 <= wall - updated <= max(60, self.config["report_every"] * 3))
            if current and data.get("bus") not in (None, gpu["bus"]):
                log("[GPU {}] Reported PCI bus does not match the selected GPU; stopping.".format(gpu["index"]))
                return 1
            if current and rate is not None and rate > 0 and updated > child["last_update"]:
                if child["last_progress"] is None:
                    log("[GPU {}] Actual hashing confirmed: {:.3f} kH/s; accepted shares: {}.".format(
                        gpu["index"], rate / 1000, int(numeric(data.get("shares")) or 0)))
                child["last_progress"] = now
                child["last_update"] = updated
            timeout = self.config["startup_timeout"] if child["last_progress"] is None else self.config["stall_timeout"]
            last = child["launched"] if child["last_progress"] is None else child["last_progress"]
            if now - last > timeout:
                log("[GPU {}] No fresh positive hashrate for {} seconds. Check CUDA self-test, pool and dependency errors above; stopping all workers.".format(gpu["index"], timeout))
                return 1
        if (self.children and len(self.children) == len(self.manifest.get("gpus", [])) and
                all(child["last_progress"] is not None for child in self.children)):
            self.manifest["status"] = "running"
        return None

    def telemetry(self):
        try:
            rows = {gpu["uuid"]: gpu for gpu in nvidia_inventory()}
            for gpu in self.manifest["gpus"]:
                row = rows.get(gpu["uuid"])
                for field in ("temp", "fan", "power"):
                    gpu[field] = row.get(field) if row else None
            self.manifest["telemetry_at"] = time.time()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            log("SHBC: hardware telemetry unavailable ({})".format(error))

    def shutdown(self):
        # Kill entire process groups, including descendants of a worker that exited.
        for child in self.children:
            try:
                os.killpg(child["process"].pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 5
        for child in self.children:
            try:
                child["process"].wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        for child in self.children:
            try:
                os.killpg(child["process"].pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child["process"].wait()
        for child in self.children:
            child["thread"].join(timeout=1)

    def run(self):
        previous_handlers = {}
        code = 1
        try:
            if threading.current_thread() is threading.main_thread():
                for signum in (signal.SIGINT, signal.SIGTERM):
                    previous_handlers[signum] = signal.signal(signum, lambda _s, _f: self.stop_event.set())
            devices = self.prepare()
            startup_result = self.start(devices)
            if startup_result is not None:
                code = startup_result
                return min(255, code)
            last_telemetry, last_save = time.monotonic(), time.monotonic()
            while not self.stop_event.wait(0.5):
                failure = self.check_liveness()
                if failure is not None:
                    code = failure
                    break
                now = time.monotonic()
                if now - last_telemetry >= 15:
                    self.telemetry()
                    last_telemetry = time.monotonic()
                if now - last_save >= 5:
                    self.save()
                    last_save = time.monotonic()
            else:
                code = 0
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            log("SHBC: startup/runtime failure: {}".format(error))
            code = 1
        finally:
            try:
                self.shutdown()
            finally:
                if self.manifest:
                    self.manifest["status"] = "stopped" if code == 0 else "failed"
                    self.manifest["exit_code"] = code
                    self.save()
                if self.lock is not None:
                    self.lock.close()
                for signum, handler in previous_handlers.items():
                    signal.signal(signum, handler)
        return min(255, code)


def benchmark(requested=None, seconds=15, batch=4096, root=ROOT, cpu_pause_ms=1):
    """Run upstream's local CUDA benchmark sequentially, without a payout address.

    The supervisor lock prevents concurrent mining/benchmark processes using this
    package. No benchmark statistics are presented as actual pool mining shares.
    """
    if (not isinstance(seconds, int) or isinstance(seconds, bool) or not 1 <= seconds <= 600 or
            not isinstance(batch, int) or isinstance(batch, bool) or not 4 <= batch <= 65536 or batch % 4):
        raise ValueError("Benchmark seconds must be 1-600; batch must be a multiple of 4 from 4 to 65536.")
    if not isinstance(cpu_pause_ms, int) or isinstance(cpu_pause_ms, bool) or not 0 <= cpu_pause_ms <= 20:
        raise ValueError("--cpu-pause-ms must be an integer from 0 to 20; default 1.")
    controller = Supervisor({}, root=root)
    previous_handlers = {}
    interrupted = [0]
    def interrupt(signum, _frame):
        interrupted[0] = 128 + signum
        controller.stop_event.set()
    try:
        if threading.current_thread() is threading.main_thread():
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous_handlers[signum] = signal.signal(signum, interrupt)
        controller.lock = acquire_lock(controller.state_dir)
        devices = select_devices(nvidia_inventory(), requested)
        if not (controller.root / "miner" / "gpu_miner.py").is_file():
            raise RuntimeError("The official miner source is missing; reinstall the complete package.")
        log("SHBC: local CUDA benchmark, {} seconds per GPU, batch {}; no pool connection.".format(seconds, batch))
        for gpu in devices:
            if controller.stop_event.is_set():
                return interrupted[0] or 130
            log("[GPU {}] Benchmarking {} at PCI {}.".format(gpu["index"], gpu["name"], gpu["pci"]))
            process = subprocess.Popen(benchmark_command(controller.root, seconds, batch, cpu_pause_ms),
                                       env=child_environment(gpu), cwd=str(controller.root),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       universal_newlines=True, bufsize=1, start_new_session=True)
            child = dict(process=process, gpu=gpu)
            controller.children.append(child)
            child["thread"] = threading.Thread(target=controller.output, args=(child,), daemon=True)
            child["thread"].start()
            deadline = time.monotonic() + seconds + 180  # Includes first CUDA kernel compilation/self-test.
            while process.poll() is None:
                if controller.stop_event.wait(0.2):
                    return interrupted[0] or 130
                if time.monotonic() > deadline:
                    log("[GPU {}] Benchmark startup/calculation timed out; stopping.".format(gpu["index"]))
                    return 124
            code = process.returncode
            controller.shutdown()
            controller.children.clear()
            if code:
                log("[GPU {}] Benchmark failed with exit code {}; later GPUs were not started.".format(gpu["index"], code))
                return min(255, code if code > 0 else 128 - code)
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        log("SHBC: benchmark failure: {}".format(error))
        return 1
    finally:
        try:
            controller.shutdown()
        finally:
            if controller.lock is not None:
                controller.lock.close()
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Mine using the HiveOS configuration")
    run.add_argument("config")
    bench = commands.add_parser("bench", help="Local CUDA test without a wallet or pool")
    bench.add_argument("--gpus", type=gpu_selection, default=None, metavar="all|0,1")
    bench.add_argument("--seconds", type=int, default=15)
    bench.add_argument("--batch", type=int, default=4096)
    bench.add_argument("--cpu-pause-ms", type=int, default=1,
                       help="Sleep between CUDA batches, 0-20 ms; 0 only disables this extra pause")
    args = parser.parse_args()
    if args.command == "bench":
        return benchmark(args.gpus, args.seconds, args.batch, cpu_pause_ms=args.cpu_pause_ms)
    return Supervisor(load_config(args.config)).run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit("SHBC: " + str(error))
