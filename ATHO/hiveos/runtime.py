#!/usr/bin/env python3
"""Supervise one GPU worker with a local node or the Ubuntu VM bridge."""
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"
RATE = ROOT / "rate.txt"
WALLET = ROOT / "wallet.txt"
VM_MODE = ROOT / "vm-mode"
HOST, PORT = "127.0.0.1", 9010
ADDRESS = re.compile(r"A[23456789ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz]{52}")
STOP = False


def request_stop(*_):
    global STOP
    STOP = True


def wallet():
    if WALLET.is_symlink() or not WALLET.is_file() or WALLET.stat().st_size > 64:
        raise RuntimeError("Configuration wallet.txt absente ou incorrecte.")
    value = WALLET.read_text(encoding="ascii").rstrip("\r\n")
    if not ADDRESS.fullmatch(value):
        raise RuntimeError("Adresse ATHO mainnet invalide dans la Flight Sheet.")
    return value


def use_vm():
    if VM_MODE.is_symlink() or (VM_MODE.exists() and not VM_MODE.is_file()):
        raise RuntimeError("Sélecteur VM invalide. Relance la Flight Sheet.")
    return VM_MODE.is_file()


def update_rate(value):
    with tempfile.NamedTemporaryFile("w", dir=ROOT, prefix=".rate-", delete=False) as f:
        f.write(value + "\n")
    try:
        os.replace(f.name, RATE)
    finally:
        Path(f.name).unlink(missing_ok=True)


def owns_rpc(node):
    """Only send RPC commands to the child listening on our IPv4 socket."""
    if node is None or node.poll() is not None:
        return False
    endpoint = "0100007F:%04X" % PORT
    try:
        lines = Path("/proc/net/tcp").read_text().splitlines()[1:]
        sockets = {"socket:[%s]" % row[9] for row in map(str.split, lines)
                   if len(row) >= 10 and row[1] == endpoint and row[3] == "0A"}
        if sockets:
            for fd in Path("/proc/%d/fd" % node.pid).iterdir():
                try:
                    if os.readlink(fd) in sockets:
                        return node.poll() is None
                except FileNotFoundError:
                    continue
    except OSError:
        pass
    return False


def query(args, env, timeout=4):
    try:
        result = sp.run(args, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE,
                        stderr=sp.DEVNULL, timeout=timeout, start_new_session=True)
    except sp.TimeoutExpired:
        return {}
    if result.returncode:
        return {}
    return dict(line.split("=", 1) for line in result.stdout.decode("utf8", "replace").splitlines()
                if "=" in line)


def spawn(args, env):
    # The bridge uses threads, so preexec_fn could deadlock. Arm the Linux
    # parent-death signal in a separate interpreter before replacing it.
    launcher = """
import ctypes, os, signal, sys
if ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0) or os.getppid() != int(sys.argv[1]):
    os._exit(125)
os.execv(sys.argv[2], sys.argv[2:])
"""
    proc = sp.Popen([sys.executable, "-ISB", "-c", launcher, str(os.getpid())] + args,
                    env=env, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT,
                    start_new_session=True, bufsize=0)
    proc.pending = b""
    return proc


def finish(proc, grace):
    if proc is None:
        return
    try:
        proc.wait(timeout=grace)
    except sp.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()
    finally:
        proc.stdout.close()


def read_output(proc, mining):
    chunk = os.read(proc.stdout.fileno(), 65536)
    lines = (proc.pending + chunk).split(b"\n")
    proc.pending = lines.pop() if chunk else b""
    if len(proc.pending) > 65536:
        raise RuntimeError("Sortie du processus ATHO trop longue.")
    for raw in lines:
        line = raw.decode("utf8", "replace").strip()
        if not line:
            continue
        if mining and re.fullmatch(r"hive_hs=[0-9]{1,20}", line):
            update_rate(line[8:])
        elif mining and ("backend fallback:" in line or "backend=cpu" in line):
            raise RuntimeError("Repli CPU détecté. Arrêt du mineur.")
        elif line.startswith(("block_mined ", "mining_started ", "mining stopped ",
                              "athod running ", "node status ", "mining on ")) or (
                re.search(r"fail|error|invalid|denied|rejected|refused|not found|in use|ATHO-", line, re.I)
                and "needs fresh work" not in line):
            # Avoid echoing environment variables, credentials and wallet details.
            if not re.search(r"secret|token|password|cookie|private|mnemonic|seed|auth|passphrase", line, re.I):
                print(ADDRESS.sub("[adresse]", "".join(c for c in line[:500] if c.isprintable())))


def synced(status):
    return (status.get("network") == "atho-mainnet" and status.get("running") == "true"
            and status.get("chain_synced") == "true"
            and bool(re.fullmatch(r"[1-9][0-9]*", status.get("peer_count", "")))
            and bool(re.fullmatch(r"[1-9][0-9]*", status.get("block_count", ""))))


def supported_gpu(probe):
    return (probe.get("gpu_backend") == "opencl" and probe.get("gpu_usable") == "true"
            and probe.get("gpu_device_type") == "gpu" and probe.get("gpu_supports_fixed") == "true"
            and "nvidia" in probe.get("gpu_vendor", "").lower())


def supervise(data, address, stop_path, bridge_rpc=None):
    remote = bridge_rpc is not None
    rpc = bridge_rpc if remote else "%s:%d" % (HOST, PORT)
    args = ["--network", "mainnet", "--data-dir", str(data), "--rpc-addr", rpc]
    env = {k: v for k, v in os.environ.items() if not k.startswith("ATHO_")}
    env.update(ATHO_DATA_DIR=str(data), ATHO_RPC_AUTH_ENABLED="true", ATHO_API_ENABLED="false",
               ATHO_P2P_AUTO_PORT_MAPPING="false", ATHO_WALLET_ENABLED="false",
               ATHO_DESKTOP_NOTIFICATIONS="false", ATHO_MINING_REWARD_ADDRESS=address,
               ATHO_GPU_KERNEL_PATH=str(BIN / "sha3_384.cl"))
    if remote:
        # A public payout marker for the local bridge only. The mTLS key
        # stays in the bridge and never enters a miner's command line.
        env.update(ATHO_RPC_USER="athosolo", ATHO_RPC_PASSWORD=address)
    node_cmd = str(BIN / "athod")
    mine_cmd = [str(BIN / "atho-mine")] + args + ["--backend", "gpu", "--cores", "1"]
    for name in (("athod", "atho-mine") if remote else ("athod", "atho-cli", "atho-mine")):
        if not (BIN / name).is_file() or not os.access(BIN / name, os.X_OK):
            raise RuntimeError("Binaire manquant ou non exécutable dans bin/ " + name)
    if not Path(env["ATHO_GPU_KERNEL_PATH"]).is_file():
        raise RuntimeError("Fichier OpenCL sha3_384.cl manquant.")
    probe = query(mine_cmd + ["--probe-gpu"], env, 25)
    if not supported_gpu(probe):
        raise RuntimeError("Premier GPU OpenCL NVIDIA indisponible. Vérifie le pilote et clinfo.")
    print("GPU détecté", re.sub(r"[^a-zA-Z0-9 .()+_-]", "", probe.get("gpu_device_name", ""))[:100])
    if STOP:
        return
    if remote:
        print("Mode VM Ubuntu. Vérification du nœud ATHO via la liaison TLS.")
    else:
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                test.bind((HOST, PORT))
            except OSError as exc:
                raise RuntimeError("Port RPC local indisponible. Aucun autre nœud ne sera arrêté.") from exc
        print("Démarrage du nœud ATHO. Attente des pairs et de la synchronisation.")
    node = miner = None
    next_check = next_message = next_wallet = 0.0
    misses = 0
    try:
        if not remote:
            node = spawn([node_cmd] + args, env)
        while not STOP:
            now = time.monotonic()
            if now >= next_wallet:
                if wallet() != address or use_vm() != remote:
                    raise RuntimeError("Wallet ou mode modifié. Relance la Flight Sheet.")
                next_wallet = now + 2
            if node and node.poll() is not None:
                read_output(node, False)
                raise RuntimeError("Nœud arrêté avec le code %s." % node.returncode)
            if miner and miner.poll() is not None:
                read_output(miner, True)
                raise RuntimeError("Mineur arrêté avec le code %s." % miner.returncode)
            if now >= next_check:
                status = query([node_cmd, "status"] + args, env) if remote or owns_rpc(node) else {}
                if STOP:
                    break
                if status and status.get("network") != "atho-mainnet":
                    raise RuntimeError("Le nœud ne correspond pas au mainnet ATHO.")
                if synced(status):
                    misses = 0
                    if miner is None:
                        if wallet() != address or use_vm() != remote or (not remote and not owns_rpc(node)):
                            raise RuntimeError("Le nœud ou la configuration a changé.")
                        print("Mainnet synchronisé au bloc", status["block_count"], "avec",
                              status["peer_count"], "pair(s). Lancement GPU.")
                        miner = spawn(mine_cmd + ["--reward-address", address, "--loop",
                                      "--retry-delay", "5", "--max-consecutive-errors", "3",
                                      "--stop-file", str(stop_path)], env)
                else:
                    if miner:
                        misses += 1
                        if misses >= 2:
                            print("Synchronisation perdue. Pause du minage.")
                            stop_path.touch()
                            finish(miner, 2)
                            miner = None
                            stop_path.unlink(missing_ok=True)
                            RATE.unlink(missing_ok=True)
                    if now >= next_message:
                        def count(key):
                            value = status.get(key, "")
                            return value if re.fullmatch(r"[0-9]{1,20}", value) else "?"
                        if remote and not status:
                            print("VM sans réponse. Vérifie le nœud Ubuntu, la liaison réseau et les certificats TLS.")
                        else:
                            print("En attente du mainnet. Bloc", count("block_count"), "/",
                                  count("sync_best_height"), "pairs", count("peer_count"))
                        next_message = now + 30
                next_check = time.monotonic() + (15 if miner else 4)

            streams = {p.stdout: p for p in (node, miner) if p is not None}
            for stream in select.select(list(streams), [], [], 0.5)[0]:
                read_output(streams[stream], streams[stream] is miner)
    finally:
        try:
            if miner:
                try:
                    stop_path.touch()
                finally:
                    finish(miner, 2)
        finally:
            try:
                if node is not None and owns_rpc(node):
                    query([str(BIN / "atho-cli"), "--network", "mainnet", "--rpc-url", rpc,
                           "--cookie-auth", "--confirm", "stop"], env)
            finally:
                finish(node, 5)


def run():
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, request_stop)
    # Lock directories instead of killing a PID from a possibly stale pidfile.
    with (ROOT / ".runtime.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        RATE.unlink(missing_ok=True)
        try:
            address = wallet()
            if use_vm():
                # Never read the persistent node cookie in VM mode, even if
                # a local flight sheet previously used this rig.
                with tempfile.TemporaryDirectory(prefix="athosolo-vm-") as tmp, ExitStack() as stack:
                    data = Path(tmp) / "data"
                    data.mkdir(mode=0o700)
                    try:
                        from bridge import client
                        rpc = stack.enter_context(client(address))
                    except RuntimeError as err:
                        # The bundled bridge raises controlled, actionable messages.
                        # Suppress the underlying exception, which may contain a key.
                        raise RuntimeError(str(err)) from None
                    except (ImportError, OSError, ValueError, TypeError, AttributeError):
                        raise RuntimeError(
                            "Liaison VM impossible. Vérifie /etc/athosolo/rig.json, les certificats du rig "
                            "et la disponibilité du port local 19010."
                        ) from None
                    if rpc != "127.0.0.1:19010":
                        raise RuntimeError("La liaison VM doit utiliser le port local 19010.")
                    supervise(data, address, Path(tmp) / "stop", bridge_rpc=rpc)
                return
            data = Path(os.environ.get("ATHOSOLO_DATA", "/var/lib/athosolo"))
            if not data.is_absolute() or data.is_symlink() or data.resolve() == ROOT or ROOT in data.resolve().parents:
                raise RuntimeError("Choisis un dossier ATHOSOLO_DATA absolu et dédié hors du mineur.")
            data.mkdir(mode=0o700, parents=True, exist_ok=True)
            data = data.resolve()
            with (data / ".athosolo.lock").open("a") as data_lock:
                fcntl.flock(data_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with tempfile.TemporaryDirectory(prefix="athosolo-") as tmp:
                    supervise(data, address, Path(tmp) / "stop")
        finally:
            RATE.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        run()
    except BlockingIOError:
        sys.exit("Une instance ATHO utilise déjà ce dossier.")
    except (OSError, RuntimeError, UnicodeError, sp.SubprocessError) as err:
        sys.exit("ATHO — " + str(err))
