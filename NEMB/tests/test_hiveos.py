"""CPU-only integration checks; these do not claim a GPU or a pool share test."""

import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest

HIVEOS = Path(__file__).resolve().parents[1] / "hiveos"
spec = importlib.util.spec_from_file_location("nember_hiveos", HIVEOS / "hiveos.py")
integration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(integration)


def fixture_address():
    # Deterministic dummy public address used only by tests, never a payout default.
    payload = bytes([53]) + bytes([1]) * 20
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    number = int.from_bytes(payload + checksum, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = integration.BASE58[remainder] + encoded
    return encoded


WALLET = fixture_address() + ".test_rig-1"


def configuration(port=3333):
    return {"schema": 1, "wallet": WALLET, "pools": ["pool.nember.org:6364"],
            "extra": [], "api_port": port}


def stats_fixture():
    # miner_getstatdetail schema from pinned upstream libapicore/ApiServer.cpp.
    return {
        "host": {"runtime": 125, "version": "nember-miner-1.2.7"},
        "connection": {"connected": True},
        "mining": {"hashrate": hex(30000000), "shares": [12, 2, 1, 4]},
        "devices": [
            {"_mode": "CUDA", "hardware": {"pci": "01:00.0", "sensors": [61, 70, 120]},
             "mining": {"hashrate": hex(10000000), "shares": [4, 1, 0, 3]}},
            {"_mode": "CUDA", "hardware": {"pci": "0000:0a:00.0", "sensors": [62, 71, 130]},
             "mining": {"hashrate": hex(20000000), "shares": [8, 1, 1, 4]}},
        ],
    }


class ConfigurationTests(unittest.TestCase):
    def test_payout_and_local_readonly_api(self):
        args = integration.arguments(configuration())
        self.assertIn("stratum+tcp://" + WALLET + "@pool.nember.org:6364", args)
        self.assertIn("127.0.0.1:-3333", args)
        self.assertEqual(args[:3], ["-U", "--HWMON", "2"])
        self.assertEqual(args[args.index("--tstop") + 1], "75")

    def test_reject_bad_checksum_unexpanded_wallet_and_worker(self):
        for value in ["%WAL%.%WORKER_NAME%", WALLET[:-1] + "@evil", "N" * 34,
                      WALLET.partition(".")[0] + ".worker/../../bad"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                integration.wallet_template(value)

    def test_pool_and_cli_cannot_redirect_payout_or_expose_api(self):
        for value in ["pool.nember.org:65536", "evil@pool.nember.org:6364", "pool.nember.org:0",
                      "https://pool.nember.org:6364", "pool.nember.org:6364/path"]:
            with self.subTest(pool=value), self.assertRaises(ValueError):
                integration.pool_endpoint(value)
        for args in [["-P", "stratum+tcp://other@evil:1"], ["--api-port", "3333"],
                     ["-G"], ["--noeval"], ["--tstart", "80"], ["--gpu-load", "101"]]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                integration.extra_arguments(args)

    def test_multigpu_and_multiline_extra_arguments(self):
        args = integration.extra_arguments(["--cuda-devices", "0", "2", "--gpu-load=70",
                                            "--cuda-block-size", "128"])
        self.assertEqual(args[:3], ["--cuda-devices", "0", "2"])
        self.assertIn("70", args)

    def test_sourced_config_is_atomic_on_failure_and_never_evaluates_shell(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "args.json"
            marker = root / "injected"
            env = dict(os.environ, CUSTOM_TEMPLATE=WALLET, CUSTOM_CONFIG_FILENAME=str(config),
                       CUSTOM_URL="stratum+tcp://pool.nember.org:6364",
                       CUSTOM_USER_CONFIG="--gpu-load 70\n--cuda-devices 0 1")
            result = subprocess.run(["bash", "-c", 'source "$1"', "bash", str(HIVEOS / "h-config.sh")],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            before = config.read_bytes()
            env["CUSTOM_USER_CONFIG"] = "--gpu-load 70; touch " + str(marker)
            result = subprocess.run(["bash", str(HIVEOS / "h-config.sh")], env=env,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(config.read_bytes(), before)
            self.assertFalse(marker.exists())

    def test_launcher_execs_cuda_and_propagates_stop_signal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("h-run.sh", "h-manifest.conf", "hiveos.py"):
                shutil.copyfile(str(HIVEOS / name), str(root / name))
            (root / "vendor").mkdir()
            stub = root / "vendor" / "nember-miner"
            stub.write_text("#!" + sys.executable + "\nimport json, os, sys, time\n"
                            "open('launched.json','w').write(json.dumps({'pid':os.getpid(),'args':sys.argv[1:]}))\n"
                            "time.sleep(30)\n", encoding="utf-8")
            stub.chmod(0o755)
            config = root / "args.json"
            config.write_text(json.dumps(configuration()), encoding="utf-8")
            env = dict(os.environ, CUSTOM_CONFIG_FILENAME=str(config), CUSTOM_LOG_BASENAME=str(root / "log"))
            process = subprocess.Popen(["bash", str(root / "h-run.sh")], env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 5
                while not (root / "launched.json").exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue((root / "launched.json").exists())
                launched = json.loads((root / "launched.json").read_text())
                self.assertEqual(launched["pid"], process.pid)
                self.assertIn("127.0.0.1:-3333", launched["args"])
                process.terminate()
                process.communicate(timeout=5)
                self.assertEqual(process.returncode, -15)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)

    def test_sourced_nonexported_hive_variables_are_forwarded(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary) / "args.json"
            env = dict(os.environ)
            for name in ("CUSTOM_TEMPLATE", "CUSTOM_URL", "CUSTOM_USER_CONFIG", "CUSTOM_CONFIG_FILENAME"):
                env.pop(name, None)
            script = ('CUSTOM_TEMPLATE="$1"; CUSTOM_CONFIG_FILENAME="$2"; '
                      'CUSTOM_URL="pool.nember.org:6364"; CUSTOM_USER_CONFIG="--gpu-load 60"; '
                      'source "$3"')
            result = subprocess.run(["bash", "-c", script, "bash", WALLET, str(config),
                                     str(HIVEOS / "h-config.sh")], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(config.read_text())
            self.assertEqual(payload["wallet"], WALLET)
            self.assertEqual(payload["extra"], ["--gpu-load", "60"])


class StatisticsTests(unittest.TestCase):
    def test_units_pci_mapping_temperatures_and_shares(self):
        khs, stats = integration.translate_stats(stats_fixture())
        self.assertEqual(khs, 30000)
        self.assertEqual(stats["hs"], [10000000, 20000000])
        self.assertEqual(stats["hs_units"], "hs")
        self.assertEqual(stats["bus_numbers"], [1, 10])
        self.assertEqual(stats["temp"], [61, 62])
        self.assertEqual(stats["fan"], [70, 71])
        self.assertEqual(stats["uptime"], 125)
        self.assertEqual(stats["ar"], [12, 2, 1])

    def test_missing_pci_and_invalid_metrics_do_not_invent_statistics(self):
        for pci, hashrate in [("GPU0", "0x10"), ("01:00.0", "NaN"), ("01:00.0", -1)]:
            fixture = stats_fixture()
            fixture["devices"][0]["hardware"]["pci"] = pci
            fixture["devices"][0]["mining"]["hashrate"] = hashrate
            with self.subTest(pci=pci, rate=hashrate), self.assertRaises(ValueError):
                integration.translate_stats(fixture)

    def test_sourced_hive_stats_queries_json_rpc(self):
        requests = []
        with socket.socket() as server, tempfile.TemporaryDirectory() as temporary:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(5)
            config = Path(temporary) / "args.json"
            config.write_text(json.dumps(configuration(server.getsockname()[1])), encoding="utf-8")

            def serve():
                connection, _ = server.accept()
                with connection:
                    connection.settimeout(5)
                    request = b""
                    while b"\n" not in request:
                        request += connection.recv(4096)
                    requests.append(json.loads(request))
                    connection.sendall(json.dumps({"jsonrpc": "2.0", "id": 1,
                                                   "result": stats_fixture()}).encode() + b"\n")

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            result = subprocess.run(["bash", "-c", 'source "$1"; printf "%s %s\\n" "$khs" "$stats"',
                                     "bash", str(HIVEOS / "h-stats.sh")],
                                    env=dict(os.environ, CUSTOM_CONFIG_FILENAME=str(config)),
                                    capture_output=True, text=True, timeout=8)
            thread.join(timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            khs, stats = result.stdout.split(" ", 1)
            self.assertEqual(float(khs), 30000)
            self.assertEqual(json.loads(stats)["bus_numbers"], [1, 10])
            self.assertEqual(requests[0]["method"], "miner_getstatdetail")

    def test_unavailable_api_reports_zero_null(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary) / "args.json"
            result = subprocess.run([sys.executable, str(HIVEOS / "hiveos.py"), "stats", str(config)],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.stdout.strip(), "0 null")


class PackagingTests(unittest.TestCase):
    def make_source(self, root, profile="cuda124", metadata_overrides=None):
        source = root / "source"
        source.mkdir()
        shutil.copyfile("/bin/true", str(source / "nember-miner"))
        (source / "LICENSE").write_text("Test fixture GPL text\n")
        (source / "LICENSE-ethash.txt").write_text("Test fixture Apache text\n")
        metadata = {
            "upstream_version": "1.2.7", "cuda_version": "12.4.1",
            "upstream_commit": "f73165a8da4d3ab8bfb6cd893684494f4b3ec545",
            "gpu_mining_tested": False,
        }
        if profile == "cuda128":
            metadata.update({
                "cuda_version": "12.8.1", "provenance_kind": "upstream-binary-wrapper",
                "binary_sha256": hashlib.sha256((source / "nember-miner").read_bytes()).hexdigest(),
                "upstream_archive_sha256": "4789dc44f33549db0296427c338275ecd38a9932bab6bcff0490bd6c8f577e19",
            })
        if metadata_overrides:
            metadata.update(metadata_overrides)
        (source / "build-info.json").write_text(json.dumps(metadata))
        archive = root / "source.tar.gz"
        with tarfile.open(str(archive), "w:gz") as bundle:
            bundle.add(str(source), arcname="source")
        return archive

    def package(self, archive, output, checksum=None, profile=None):
        digest = checksum or hashlib.sha256(archive.read_bytes()).hexdigest()
        command = ["bash", str(HIVEOS / "build-package.sh"), str(archive), digest, str(output)]
        if profile is not None:
            command.append(profile)
        return subprocess.run(command, capture_output=True, text=True, timeout=15)

    def test_installable_layout_licenses_metadata_and_repeatability(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = self.make_source(root)
            first = root / "first"
            result = self.package(archive, first)
            self.assertEqual(result.returncode, 0, result.stderr)
            artifact = first / "nember-gpu-1.2.7_hive.1.tar.gz"
            with tarfile.open(str(artifact)) as bundle:
                names = bundle.getnames()
                for name in ["h-manifest.conf", "hiveos.py", "h-run.sh", "vendor/nember-miner",
                             "vendor/LICENSE", "vendor/LICENSE-ethash.txt", "vendor/build-info.json"]:
                    self.assertIn("nember-gpu/" + name, names)
                self.assertEqual(bundle.getmember("nember-gpu/h-run.sh").mode, 0o755)
                self.assertNotIn("nember-gpu/args.json", names)
            second = root / "second"
            self.assertEqual(self.package(archive, second).returncode, 0)
            self.assertEqual(artifact.read_bytes(), (second / artifact.name).read_bytes())

    def test_filename_matches_the_official_hive_custom_get_parser(self):
        # Primary source: minershive/hiveos-linux hive/miners/custom/custom-get.
        parser = ('basename=$(basename -s .tar.gz "$1"); '
                  'version=$(echo "$basename" | awk -F "-" \'{ print $NF }\'); '
                  'miner=$(echo "$basename" | sed "s/-$version$//"); '
                  'printf "%s\\n%s\\n" "$miner" "$version"')
        for version in ("1.2.7_hive.1", "1.2.7_cuda12.8_hive.1"):
            with self.subTest(version=version):
                filename = "nember-gpu-" + version + ".tar.gz"
                result = subprocess.run(["bash", "-c", parser, "bash", filename],
                                        capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout.splitlines(), ["nember-gpu", version])

    def test_cuda128_has_its_own_manifest_and_preserves_legacy_source(self):
        source_manifest = (HIVEOS / "h-manifest.conf").read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = self.make_source(root, profile="cuda128")
            result = self.package(archive, root / "output", profile="cuda128")
            self.assertEqual(result.returncode, 0, result.stderr)
            artifact = root / "output" / "nember-gpu-1.2.7_cuda12.8_hive.1.tar.gz"
            with tarfile.open(str(artifact)) as bundle:
                manifest = bundle.extractfile("nember-gpu/h-manifest.conf").read()
                expected_manifest = source_manifest.replace(b"CUSTOM_VERSION=1.2.7_hive.1\n",
                                                            b"CUSTOM_VERSION=1.2.7_cuda12.8_hive.1\n")
                self.assertEqual(manifest, expected_manifest)
                metadata = json.load(bundle.extractfile("nember-gpu/vendor/build-info.json"))
                binary = bundle.extractfile("nember-gpu/vendor/nember-miner").read()
                self.assertEqual(metadata["cuda_version"], "12.8.1")
                self.assertEqual(metadata["binary_sha256"], hashlib.sha256(binary).hexdigest())
                flight_sheet = HIVEOS.parent / "FLIGHT-SHEET-CUDA128.md"
                if flight_sheet.is_file():
                    self.assertEqual(bundle.extractfile("nember-gpu/FLIGHT-SHEET.md").read(),
                                     flight_sheet.read_bytes())
                else:
                    self.assertNotIn("nember-gpu/FLIGHT-SHEET.md", bundle.getnames())
            self.assertEqual((HIVEOS / "h-manifest.conf").read_bytes(), source_manifest)
            # A CUDA 12.8 binary must never receive the default CUDA 12.4 version.
            wrong_profile = self.package(archive, root / "legacy")
            self.assertNotEqual(wrong_profile.returncode, 0)
            self.assertIn("CUDA 12.4.1", wrong_profile.stderr)

    def test_cuda128_rejects_mismatched_metadata_or_binary(self):
        for key, value in (("cuda_version", "12.4.1"), ("upstream_version", "1.2.6"),
                           ("upstream_commit", "0" * 40), ("provenance_kind", "source-build"),
                           ("provenance_kind", None), ("upstream_archive_sha256", "0" * 64),
                           ("binary_sha256", "0" * 64), ("binary_sha256", None)):
            with self.subTest(key=key, value=value), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                archive = self.make_source(root, profile="cuda128", metadata_overrides={key: value})
                result = self.package(archive, root / "output", profile="cuda128")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((root / "output" / "nember-gpu-1.2.7_cuda12.8_hive.1.tar.gz").exists())

    def test_unknown_profile_cannot_fall_back_to_legacy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = self.make_source(root)
            result = self.package(archive, root / "output", profile="cuda129")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("profil inconnu", result.stderr)
            self.assertFalse((root / "output").exists())

    def test_corrupt_input_and_path_traversal_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = self.make_source(root)
            self.assertNotEqual(self.package(archive, root / "output", "0" * 64).returncode, 0)
            bad = root / "bad.tar.gz"
            with tarfile.open(str(bad), "w:gz") as bundle:
                member = tarfile.TarInfo("../../escape")
                member.size = 3
                bundle.addfile(member, io.BytesIO(b"bad"))
            self.assertNotEqual(self.package(bad, root / "bad-output").returncode, 0)
            self.assertFalse((root / "escape").exists())


if __name__ == "__main__":
    unittest.main()
