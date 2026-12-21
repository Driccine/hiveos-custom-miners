"""HiveOS adapter for the unmodified PowMachina v1.0.2 miner (lane G)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import runtime
import gpu_map

ROOT = Path(__file__).resolve().parent
LOCAL = "stratum+tcp://127.0.0.1:7699"
TEST_HOSTS = ("stratum-t1.powmachina.com", "stratum-t2.powmachina.com")
DIGESTS = {
    "powmachina-miner": "c1c07877c6d3319691716973bdf04e2b92810caff3c8a7ff2f18d0c7b624c748",
    "libpowm-cuda.so": "448a7a14c597fe6c45dc04a2e51b0d136efc7a382ed1395bba8c98f55e5f4d22",
    "powmachinad": "d1ce6dc86e612b41d6b408a92190d405e3a7d4c9feb9ae80acb910bc8cfa00ee",
}


def check_address(addr, testnet):
    """Ordinary 32-byte reward program, version zero, Bech32m on both networks."""
    hrp = "tpowm" if testnet else "powm"
    if not re.fullmatch(hrp + r"1q[023456789acdefghjklmnpqrstuvwxyz]{58}", addr):
        raise ValueError("Adresse publique attendue : {}1q… ({} caractères). Vérifier le réseau."
                         .format(hrp, len(hrp) + 60))
    alphabet = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    data = [alphabet.index(c) for c in addr[len(hrp) + 1:]]
    if data[-7] & 15 or not any(data[1:-6]):
        raise ValueError("Adresse de réception invalide.")
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    chk = 1
    for v in expanded + data:
        top = chk >> 25
        chk = ((chk & 0x1ffffff) << 5) ^ v
        for bit, gen in enumerate((0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)):
            if (top >> bit) & 1:
                chk ^= gen
    if chk != 0x2bc830a3:
        raise ValueError("Adresse POWM mal copiée (contrôle Bech32m).")


class Options(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Réglages acceptés : --testnet, --local-node, --gpu-devices 0,2, --gpu-duty 1 à 100, --low-la, --wait-us 500 à 4000, --batch-ms 80 à 250.")


def devices(value):
    if value == "all":
        return []
    if not re.fullmatch(r"(?:0|[1-9][0-9]?)(?:,(?:0|[1-9][0-9]?))*", value):
        raise ValueError("Sélection GPU invalide. Exemple : --gpu-devices 0,2")
    ids = list(map(int, value.split(",")))
    if len(set(ids)) != len(ids):
        raise ValueError("Indice GPU en double.")
    return ids


def settings(template, pool, extra, rig):
    if not all(isinstance(s, str) for s in (template, pool, extra, rig)):
        raise ValueError("Configuration invalide.")
    parser = Options(add_help=False, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--testnet", action="store_true")
    mode.add_argument("--local-node", action="store_true")
    parser.add_argument("--gpu-devices", default="all")
    parser.add_argument("--gpu-duty", default=100, type=int)
    parser.add_argument("--low-la", action="store_true")
    parser.add_argument("--wait-us", type=int)
    parser.add_argument("--batch-ms", type=int)
    flags = parser.parse_args(shlex.split(extra))
    if not 1 <= flags.gpu_duty <= 100:
        raise ValueError("Utiliser --gpu-duty de 1 à 100.")
    if flags.wait_us is not None and (not flags.low_la or not 500 <= flags.wait_us <= 4000):
        raise ValueError("--wait-us requiert --low-la et une valeur de 500 à 4000 µs.")
    if flags.batch_ms is not None and (not flags.low_la or not 80 <= flags.batch_ms <= 250):
        raise ValueError("--batch-ms requiert --low-la et une valeur de 80 à 250 ms.")
    ids = devices(flags.gpu_devices)
    addr, _, worker = template.strip().partition(".")
    check_address(addr, flags.testnet)
    if worker in ("", "%WORKER_NAME%"):
        worker = rig or socket.gethostname()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", worker):
        raise ValueError("Nom du worker invalide (1 à 32 lettres ASCII, chiffres, _ ou -).")
    pool = pool.strip()
    if "://" not in pool:
        pool = "stratum+tcp://" + pool
    if not re.fullmatch(r"stratum\+(?:tcp|ssl|tls)://(?:[a-zA-Z0-9][a-zA-Z0-9.-]*|\[[0-9a-fA-F:]+\]):[0-9]{1,5}", pool):
        raise ValueError("Une seule URL Stratum est attendue, avec hôte et port.")
    parsed = urlsplit(pool)
    host, port = parsed.hostname.rstrip("."), parsed.port
    if not port or host.startswith("seed-") and host.endswith(".powmachina.com"):
        raise ValueError("Hôte ou port Stratum invalide. Les seeds P2P ne conviennent pas.")
    if flags.local_node and pool != LOCAL:
        raise ValueError("Le mode --local-node exige " + LOCAL)
    if host in TEST_HOSTS and (not flags.testnet or port != 17699 or parsed.scheme != "stratum+tcp"):
        raise ValueError("Serveur testnet uniquement, utiliser --testnet en TCP sur 17699.")
    if (flags.testnet and port == 7699) or (not flags.testnet and port == 17699):
        raise ValueError("Réseau et port POWM incohérents.")
    return dict(address=addr, worker=worker, pool=pool, ids=ids, duty=flags.gpu_duty,
                testnet=flags.testnet, local=flags.local_node,
                low_la=flags.low_la, wait_us=flags.wait_us or 2000, batch_ms=flags.batch_ms)


def save_config(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    # A rejected flight sheet must never leave the old payout address active on restart.
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    if os.getenv("CUSTOM_PASS", "") not in ("", "x"):
        raise ValueError("Mot de passe Stratum pris en charge : x.")
    raw = [os.getenv(k, "") for k in ("CUSTOM_TEMPLATE", "CUSTOM_URL", "CUSTOM_USER_CONFIG", "RIG_NAME")]
    cfg = settings(*raw)
    raw[0] = cfg["address"] + "." + cfg["worker"]
    raw[3] = ""
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent), delete=False) as fp:
        json.dump(raw, fp)
        fp.write("\n")
    os.replace(fp.name, str(path))
    print("POWM | configuration {} | {} | worker {} | GPU uniquement".format(
        "testnet" if cfg["testnet"] else "mainnet", cfg["pool"], cfg["worker"]))


def load_config(path):
    if not path.is_file():
        raise ValueError("Configuration absente. Réappliquer la Flight Sheet et vérifier le wallet.")
    raw = json.loads(path.read_text())
    if not isinstance(raw, list) or len(raw) != 4:
        raise ValueError("Configuration POWM incorrecte.")
    return settings(*raw)


def verify(local, low_la=False):
    if os.uname().machine != "x86_64":
        raise RuntimeError("Linux x86_64 requis.")
    for name, digest in DIGESTS.items():
        if not local and name == "powmachinad":
            continue
        item = ROOT / name
        if item.is_symlink() or hashlib.sha256(item.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Échec du contrôle SHA-256 de " + name)
    print("POWM | binaires officiels v1.0.2 vérifiés")
    if low_la:
        plugin = ROOT / "libpowm-la.so"
        wanted = (ROOT / "low-la.sha256").read_text().strip()
        if plugin.is_symlink() or wanted != hashlib.sha256(plugin.read_bytes()).hexdigest() + "  libpowm-la.so":
            raise RuntimeError("Échec du contrôle SHA-256 du module CUDA personnalisé.")
        print("POWM | module expérimental Low LA contrôlé (compilation HiveOS)")


def gpus(ids, publish=False):
    selected, driver, mapping = gpu_map.discover(ids)
    if driver < 580:
        raise RuntimeError("Pilote NVIDIA 580 ou plus récent requis. Version détectée : {}".format(driver))
    for ordinal in selected:
        row = mapping[ordinal]
        print("POWM | CUDA {} -> PCI {} | NVIDIA {} | {} | UUID …{}".format(
            ordinal, row["pci"], row["index"], row["name"], row["uuid"][-8:]))
    if publish:
        gpu_map.save(mapping)
    return selected


def tune(low_la, wait_us, batch_ms=None):
    os.environ.pop("POWM_HIVE_BATCH_MS", None)
    if not low_la:
        return
    # Limit the Go scheduler, not the number of GPU contexts or the rig's CPU affinity.
    current = os.getenv("GOMAXPROCS", "")
    cap = min(2, len(os.sched_getaffinity(0)))
    if current.isdigit() and int(current) > 0:
        cap = min(cap, int(current))
    os.environ["GOMAXPROCS"] = str(max(1, cap))
    os.environ["POWM_GPU_WAIT"] = "blocking"
    os.environ["POWM_HIVE_WAIT_US"] = str(wait_us)
    if batch_ms is not None:
        os.environ["POWM_HIVE_BATCH_MS"] = str(batch_ms)
        print("POWM | CUDA | cible {} ms | attente adaptative par GPU".format(batch_ms))
    print("POWM | Low LA | sondage CUDA jusqu’à {} µs | GOMAXPROCS={}".format(
        wait_us, os.environ["GOMAXPROCS"]))


def gpu_command(prefix, ids, duty, low_la=False):
    plugin = "libpowm-la.so" if low_la else "libpowm-cuda.so"
    cmd = prefix + [str(ROOT / "powmachina-miner"), "--cpu=false", "--gpu=on",
                    "--cuda-lib", str(ROOT / plugin), "--gpu-duty", str(duty)]
    if ids:
        cmd.extend(["--gpu-devices", ",".join(map(str, ids))])
    return cmd


def miner_command(prefix, cfg):
    return gpu_command(prefix, cfg["ids"], cfg["duty"], cfg["low_la"]) + (
        ["--testnet"] if cfg["testnet"] else []) + [
        "--pool", cfg["pool"], "--address", cfg["address"], "--worker", cfg["worker"]]


def benchmark(prefix, ids, expected, low_la=False):
    cmd = gpu_command(prefix, ids, 100, low_la) + ["--benchmark", "60s"]
    print("POWM | benchmark local de 60 s après initialisation, sans envoi de shares")
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=300, universal_newlines=True)
    print(result.stdout)
    rows = re.findall(r"benchmark GPU (\d+) .* \(lane G\): ([0-9.]+) ([kM]?)H/s", result.stdout)
    scale = {"": 1.0, "k": 1e3, "M": 1e6}
    rates = {int(i): float(speed) * scale[unit] for i, speed, unit in rows if float(speed) > 0}
    good = set(rates)
    if result.returncode or good != set(expected):
        raise RuntimeError("Benchmark incomplet. GPU avec un débit positif : {}".format(sorted(good)))
    print("POWM | benchmark validé sur chaque GPU demandé.")
    return rates


def compare(prefix, ids):
    # A/B/B/A gives both profiles the same average position during warm-up.
    # Run each sample in its own child so that the plugin reads its own target.
    samples = {"A": [], "B": []}
    for letter in "ABBA":
        target = 120 if letter == "B" else None
        print("POWM | {} | {}".format(letter, "120 ms adaptatif" if target else "Low LA classique 250 ms"))
        tune(True, 2000, target)
        samples[letter].append(benchmark(prefix, ids, ids, True))
    def mean(group, gpu):
        return sum(m[gpu] for m in samples[group]) / len(samples[group])
    a, b = [sum(mean(letter, i) for i in ids) for letter in "AB"]
    for i in ids:
        print("POWM | GPU {} | A {:.2f} kH/s | B {:.2f} kH/s | {:+.2f} %".format(
            i, mean("A", i)/1e3, mean("B", i)/1e3, 100*(mean("B", i)/mean("A", i)-1)))
    print("POWM | Total | A {:.3f} MH/s | B {:.3f} MH/s | {:+.2f} %".format(
        a/1e6, b/1e6, 100*(b/a-1)))
    print("POWM | Mesure locale du débit brut. Aucun changement de configuration.")
    return a, b


def stop(p):
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def run_local(prefix, miner, data):
    """Own only the node started here. No RPC, external listener or address override."""
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    node = client = None
    stopping = []
    def request_stop(sig, frame):
        stopping.append(sig)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, request_stop)
    try:
        cmd = prefix + [str(ROOT / "powmachinad"), "-datadir", str(data),
                        "-stratum", "127.0.0.1:7699"]
        print("POWM | nœud local, stockage {} | Stratum privé 127.0.0.1:7699".format(data))
        # Wait for the bind confirmation from *this* node. Never connect to a
        # different local process occupying the configured Stratum port.
        node = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, bufsize=0)
        pending = b""
        with selectors.DefaultSelector() as selector:
            selector.register(node.stdout, selectors.EVENT_READ)
            while not stopping:
                if node.poll() is not None:
                    print(node.stdout.read().decode(errors="replace"), end="")
                    raise RuntimeError("Nœud local arrêté (code {}). Vérifier le port, la RAM et le disque.".format(node.returncode))
                if client is not None and client.poll() is not None:
                    return client.returncode
                if selector.select(0.5):
                    block = os.read(node.stdout.fileno(), 65536)
                    if not block:
                        raise RuntimeError("Nœud local arrêté. Vérifier le port, la RAM et le disque.")
                    print(block.decode(errors="replace"), end="")
                    if client is None and not stopping:
                        pending = (pending + block)[-131072:]
                        if b"stratum listening on 127.0.0.1:7699, blocks pay the address from the miner login" in pending:
                            client = subprocess.Popen(miner, stdin=subprocess.DEVNULL)
        return 0
    finally:
        stop(client)
        stop(node)
        if node is not None:
            node.stdout.close()


def main(action, arg):
    if action == "config":
        save_config(Path(arg))
        return 0
    bench = action in ("benchmark", "benchmark-la", "compare")
    cfg = None if bench else load_config(Path(arg))
    low_la = cfg["low_la"] if cfg else action in ("benchmark-la", "compare")
    ids = cfg["ids"] if cfg else devices(arg)
    verify(bool(cfg and cfg["local"]), low_la)
    expected = gpus(ids, action == "run")
    tune(low_la, cfg["wait_us"] if cfg else 2000, cfg["batch_ms"] if cfg else None)
    prefix = runtime.prefix()
    if prefix:
        print("POWM | bibliothèques privées, système inchangé")
    if action == "compare":
        compare(prefix, expected)
        return 0
    if bench:
        benchmark(prefix, expected, expected, low_la)
        return 0
    cfg["ids"] = expected
    miner = miner_command(prefix, cfg)
    if action == "check":
        subprocess.run(miner[:len(prefix)+1] + ["--help"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.STDOUT, check=True, timeout=15)
        print("POWM | configuration et démarrage du programme OK. Aucune share testée.")
        return 0
    if action != "run":
        raise ValueError("Action invalide.")
    print("POWM | {} | {} | GPU seul".format(
        "testnet" if cfg["testnet"] else "mainnet", cfg["pool"]))
    if cfg["local"]:
        return run_local(prefix, miner, Path.home() / ".local/share/powm-hiveos/chain")
    os.execv(miner[0], miner)


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print("POWM | ERREUR : {}".format(exc), file=sys.stderr)
        sys.exit(1)
