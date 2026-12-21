#!/usr/bin/env bash
# POWM v1.0.2, serveur Stratum privé sur le nœud Linux existant.
# bash stratum.sh on|check|status|off IP_PRIVEE ADRESSE_PUBLIQUE_POWM
# Conserver la même IP et la même adresse pour le retour en mode initial.
set -eu
umask 077
exec python3 -I -u - "$@" <<'PY'
import fcntl, hashlib, os, signal, socket, stat, subprocess, sys, time
from pathlib import Path

import ipaddress, re
if len(sys.argv) != 4 or sys.argv[1] not in ('on','off','status','check'):
    sys.exit('Utilisation : bash stratum.sh on|off|check|status IP_PRIVEE ADRESSE_PUBLIQUE_POWM')
HOST, PAYOUT = sys.argv[2:]
try:
    ip = ipaddress.IPv4Address(HOST)
except ValueError:
    sys.exit('IPv4 locale invalide.')
nets = ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8')
if str(ip) != HOST or not any(ip in ipaddress.ip_network(n) for n in nets):
    sys.exit('Seules une adresse IPv4 privée ou une boucle locale sont acceptées.')

def valid_address(text):
    if not re.fullmatch(r'powm1q[023456789acdefghjklmnpqrstuvwxyz]{58}',text):
        return False
    alphabet = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'
    data = [alphabet.index(c) for c in text[5:]]
    if data[-7] & 15 or not any(data[1:-6]):
        return False
    hrp = 'powm'
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    chk = 1
    for v in expanded + data:
        top = chk >> 25
        chk = ((chk & 0x1ffffff) << 5) ^ v
        for bit, gen in enumerate((0x3b6a57b2,0x26508e6d,0x1ea119fa,0x3d4233dd,0x2a1462b3)):
            if (top >> bit) & 1:
                chk ^= gen
    return chk == 0x2bc830a3

if not valid_address(PAYOUT):
    sys.exit('Adresse de réception POWM mainnet incorrecte. Ne pas fournir de clé privée.')
SHA = "d1ce6dc86e612b41d6b408a92190d405e3a7d4c9feb9ae80acb910bc8cfa00ee"
BASE = Path.home() / ".powmachina"
BIN = BASE / "powmachinad"
CHAIN = BASE / "chain"
RPC = ("127.0.0.1", 7697)
LAN = (HOST, 7699)
OLD = ["-datadir", str(CHAIN), "-rpc", "%s:%s" % RPC]
FULL = OLD + ["-dag", "full", "-stratum", "%s:%s" % LAN, "-stratum-address", PAYOUT]
PROC = Path("/proc")
GiB = 1024 ** 3
MIN_FREE = 5 * GiB
GUARD = 512 * 1024 ** 2

def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def check_bin():
    for obj in (BASE, BIN, CHAIN, CHAIN / "mainnet"):
        st = obj.lstat()
        require(st.st_uid == os.getuid() and not stat.S_ISLNK(st.st_mode)
                and not (st.st_mode & 0o022), "Vérifier propriétaire et droits de " + str(obj))
    require(BIN.is_file() and os.access(str(BIN), os.X_OK)
            and hashlib.sha256(BIN.read_bytes()).hexdigest() == SHA,
            "Le nœud diffère de la version Linux officielle v1.0.2 ou n’est pas exécutable.")

def memory():
    fields = {line.split(':')[0]: int(line.split()[1]) * 1024
              for line in (PROC / 'meminfo').read_text().splitlines() if ':' in line}
    avail = fields['MemAvailable']
    for line in (PROC / 'self/cgroup').read_text().splitlines():
        _, names, subdir = line.split(':', 2)
        root = Path('/sys/fs/cgroup')
        if not names:
            cap, used = 'memory.max', 'memory.current'
        elif 'memory' in names.split(','):
            root = root / 'memory'
            cap, used = 'memory.limit_in_bytes', 'memory.usage_in_bytes'
        else:
            continue
        d = root / subdir.lstrip('/') if '..' not in subdir.split('/') else root
        while True:
            if (d / cap).is_file():
                val = (d / cap).read_text().strip()
                if val != 'max':
                    avail = min(avail, int(val) - int((d / used).read_text()))
            if d == root:
                break
            d = d.parent
    return max(0, avail), fields['SwapFree']

def identity(pid):
    d = PROC / str(pid)
    try:
        if d.stat().st_uid != os.getuid() or not (d / 'exe').samefile(BIN):
            return None
        start = (d / 'stat').read_text().rsplit(')', 1)[1].split()[19]
        args = (d / 'cmdline').read_bytes().rstrip(b'\0').split(b'\0')[1:]
        return (pid, start, [os.fsdecode(x) for x in args])
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None

def current():
    procs = [identity(int(p.name)) for p in PROC.iterdir() if p.name.isdigit()]
    found = [p for p in procs if p]
    require(len(found) <= 1, "Plusieurs nœuds de même exécutable. Aucune action.")
    if not found:
        return None
    require(found[0][2] in (OLD, FULL), "Autres options de démarrage détectées. Aucune action.")
    return found[0]

def listening(pid, endpoint):
    # Vérifier l’inode de la socket du processus, sans envoyer de requête TCP.
    host, port = endpoint
    key = "%s:%04X" % (socket.inet_aton(host)[::-1].hex().upper(), port)
    sockets = {"socket:[%s]" % t[9] for t in (row.split() for row in
               (PROC / 'net/tcp').read_text().splitlines()[1:]) if t[1] == key and t[3] == '0A'}
    if not sockets:
        return False
    for fd in (PROC / str(pid) / 'fd').iterdir():
        try:
            if os.readlink(str(fd)) in sockets:
                return True
        except FileNotFoundError:
            pass
    return False

def ready(p):
    return p and identity(p[0]) == p and listening(p[0], RPC) and (p[2] == OLD or listening(p[0], LAN))

def stop(p):
    # Ne jamais envoyer un signal au PID copié d’un ancien journal ni utiliser killall.
    pid = p[0]
    desc = os.pidfd_open(pid) if hasattr(os, 'pidfd_open') and hasattr(signal, 'pidfd_send_signal') else None
    try:
        require(identity(pid) == p, "Le processus a changé. Arrêt annulé.")
        if desc is not None:
            signal.pidfd_send_signal(desc, signal.SIGTERM)
        else:
            os.kill(pid, signal.SIGTERM)
    finally:
        if desc is not None:
            os.close(desc)
    for _ in range(240):
        if identity(pid) != p:
            return
        time.sleep(0.25)
    raise RuntimeError("Le nœud ne s’est pas fermé en 60 s. Aucun arrêt forcé.")

def open_log():
    fd = os.open(str(BASE / "node.log"), os.O_CREAT | os.O_WRONLY | os.O_APPEND |
                 os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
        os.close(fd)
        raise RuntimeError("Journal node.log invalide.")
    return os.fdopen(fd, "a", encoding="utf-8")

def start(args):
    check_bin()
    with open_log() as log:
        proc = subprocess.Popen([str(BIN)] + args, cwd=str(BASE), stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            env={k: v for k, v in os.environ.items() if not k.startswith('POWM_WALLET_')})
    try:
        for i in range(360):
            require(proc.poll() is None, "Démarrage interrompu. Lire ~/.powmachina/node.log")
            p = identity(proc.pid)
            if args == FULL and i % 4 == 0:
                require(memory()[0] >= GUARD, "Pression mémoire au démarrage.")
            if p and p[2] == args and ready(p):
                return p
            time.sleep(.25)
        raise RuntimeError("Nœud indisponible après 90 s, vérifier node.log.")
    except BaseException:
        p = identity(proc.pid)
        if p and p[2] == args:
            stop(p)
        proc.wait(timeout=4)
        raise

def guard(p, lock):
    # Surveille cette seule instance. Une fermeture manuelle ne déclenche aucun redémarrage.
    if os.fork():
        return
    try:
        os.setsid()
        os.close(lock)
        for fd in (0, 1, 2):
            os.dup2(os.open(os.devnull, os.O_RDWR), fd)
        while identity(p[0]) == p:
            time.sleep(0.5)
            if memory()[0] >= GUARD:
                continue
            lk = os.open(str(BASE), os.O_DIRECTORY)
            fcntl.flock(lk, fcntl.LOCK_EX)
            if identity(p[0]) == p and memory()[0] < GUARD:
                check_bin()
                with open_log() as log:
                    print("POWM • Mémoire disponible sous 512 Mio. Repli vers le mode initial.", file=log)
                stop(p)
                start(OLD)
            break
    finally:
        os._exit(0)

def main():
    mode = sys.argv[1]
    require(os.getuid() != 0, "Exécuter depuis le compte Linux propriétaire du nœud, sans sudo.")
    check_bin()
    lock = os.open(str(BASE), os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    p = current()
    avail, swap = memory()
    print("RAM disponible %.2f Gio • swap libre %.2f Gio" % (avail / GiB, swap / GiB))
    if 'microsoft' in os.uname().release.lower() or os.getenv('WSL_DISTRO_NAME'):
        print("WSL détecté. Vérifier depuis le rig que l’IP est joignable. L’arrêt de WSL arrête le nœud.")
    if p:
        print("PID %d • %s" % (p[0], "Stratum activé" if p[2] == FULL else "mode initial"))
        require(ready(p), "Le nœud existant n’écoute pas sur les ports prévus. Vérifier node.log.")
    else:
        print("Nœud arrêté.")
    if mode == 'status':
        return
    target = OLD if mode == 'off' else FULL
    if mode == 'off' and p is None:
        return
    if p and p[2] == target:
        print("Configuration déjà active.")
        return
    if target == FULL:
        require(avail >= MIN_FREE, "Moins de 5 Gio disponibles. Garder le mode initial et augmenter la RAM.")
        if avail < 6 * GiB:
            print("RAM limitée • essai seulement. Prévoir 12 Gio ou plus avant le prochain changement d’époque.")
        print("Le port TCP 7699 est destiné au réseau privé de confiance. Ne pas le rediriger sur Internet.")
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind(LAN)
    if not p:
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind(RPC)
    if mode == 'check':
        print("Contrôles préalables OK. Aucun changement.")
        return
    with open_log():
        pass
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if p:
        stop(p)
    new = None
    try:
        new = start(target)
        if target == FULL:
            guard(new, lock)
    except Exception as exc:
        if new and identity(new[0]) == new:
            stop(new)
        if p and p[2] == OLD and current() is None:
            start(OLD)
            print("Mode initial rétabli.")
        raise exc
    print("Nœud actif • PID %d • RPC local 127.0.0.1:7697" % new[0])
    if target == FULL:
        print("Stratum en écoute sur stratum+tcp://%s:%s" % LAN)
        print("Vérifier les pairs, la synchronisation et les shares séparément.")

try:
    main()
except Exception as exc:
    sys.exit("POWM • " + str(exc))
PY
