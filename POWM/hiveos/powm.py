"""HiveOS adapter for the unmodified PowMachina v1.0.0 miner (lane G)."""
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

ROOT = Path(__file__).resolve().parent
LOCAL = "stratum+tcp://127.0.0.1:7699"
TEST_HOSTS = ("stratum-t1.powmachina.com", "stratum-t2.powmachina.com")
DIGESTS = {
    "powmachina-miner": "7071d3aa4c3d18f10ce616110ba7b7e51811c5fb7e1c315db1e62e24a1dddcc2",
    "libpowm-cuda.so": "516f2d526fc0598193f724f350df035e2bffcc2e692567ae65452d7bbf140791",
    "powmachinad": "14b763ce634983f5ac2f3a69b3d33e50bfa8446fb6538ea89b2d20c7b30acb89",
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
        raise ValueError("Réglages acceptés : --testnet, --local-node, --gpu-devices 0,2, --gpu-duty 1 à 100.")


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
    flags = parser.parse_args(shlex.split(extra))
    if not 1 <= flags.gpu_duty <= 100:
        raise ValueError("Utiliser --gpu-duty de 1 à 100.")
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
                testnet=flags.testnet, local=flags.local_node)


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


def verify(local):
    if os.uname().machine != "x86_64":
        raise RuntimeError("Linux x86_64 requis.")
    for name, digest in DIGESTS.items():
        if not local and name == "powmachinad":
            continue
        item = ROOT / name
        if item.is_symlink() or hashlib.sha256(item.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Échec du contrôle SHA-256 de " + name)
    print("POWM | binaires officiels v1.0.0 vérifiés")


def gpus(ids):
    try:
        out = subprocess.check_output(["nvidia-smi", "--query-gpu=index,name,driver_version",
                                      "--format=csv,noheader,nounits"], timeout=12, universal_newlines=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError("Cartes NVIDIA inaccessibles via nvidia-smi : {}".format(e))
    rows = [s.split(",") for s in out.strip().splitlines() if s.strip()]
    if not rows or any(len(r) != 3 or not r[2].strip().split(".")[0].isdigit() for r in rows):
        raise RuntimeError("Pilote NVIDIA ou GPU non identifié.")
    if any(int(r[2].strip().split(".")[0]) < 580 for r in rows):
        raise RuntimeError("Pilote NVIDIA 580 ou plus récent requis. Version détectée : " + rows[0][2].strip())
    available = [int(r[0].strip()) for r in rows]
    if os.environ.get("CUDA_VISIBLE_DEVICES") is not None:
        mask = os.environ["CUDA_VISIBLE_DEVICES"].split(",")
        if not all(m.isdigit() and int(m) in available for m in mask):
            raise RuntimeError("Masque CUDA non numérique ou carte invisible. Vérifier CUDA_VISIBLE_DEVICES.")
        available = list(range(len(mask)))
    if not set(ids).issubset(available):
        raise ValueError("Indice absent des GPU NVIDIA visibles.")
    print("POWM | NVIDIA {} | GPU demandés {}".format(rows[0][2].strip(), ids or available))
    return ids or available


def gpu_command(prefix, ids, duty):
    cmd = prefix + [str(ROOT / "powmachina-miner"), "--cpu=false", "--gpu=on",
                    "--cuda-lib", str(ROOT / "libpowm-cuda.so"), "--gpu-duty", str(duty)]
    if ids:
        cmd.extend(["--gpu-devices", ",".join(map(str, ids))])
    return cmd


def miner_command(prefix, cfg):
    return gpu_command(prefix, cfg["ids"], cfg["duty"]) + (
        ["--testnet"] if cfg["testnet"] else []) + [
        "--pool", cfg["pool"], "--address", cfg["address"], "--worker", cfg["worker"]]


def benchmark(prefix, ids, expected):
    cmd = gpu_command(prefix, ids, 100) + ["--benchmark", "60s"]
    print("POWM | benchmark local de 60 s après initialisation, sans envoi de shares")
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=300, universal_newlines=True)
    print(result.stdout)
    rows = re.findall(r"benchmark GPU (\d+) .* \(lane G\): ([0-9.]+) [kM]?H/s", result.stdout)
    good = {int(i) for i, speed in rows if float(speed) > 0}
    if result.returncode or good != set(expected):
        raise RuntimeError("Benchmark incomplet. GPU avec un débit positif : {}".format(sorted(good)))
    print("POWM | benchmark validé sur chaque GPU demandé.")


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
    cfg = None if action == "benchmark" else load_config(Path(arg))
    ids = cfg["ids"] if cfg else devices(arg)
    verify(bool(cfg and cfg["local"]))
    expected = gpus(ids)
    prefix = runtime.prefix()
    if prefix:
        print("POWM | bibliothèques privées, système inchangé")
    if action == "benchmark":
        benchmark(prefix, ids, expected)
        return 0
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
