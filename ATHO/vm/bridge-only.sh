#!/usr/bin/env bash
# Attach only to an existing Atho Core v1.0.1 mainnet node owned by this user.
set -euo pipefail
umask 077
export LC_ALL=C PYTHONUTF8=1
die() { printf 'ATHO | %s\n' "$*" >&2; exit 1; }
identity() {
    local host=$1 wallet=$2 role
    # Do not combine distribution v3_ca defaults with -addext on OpenSSL 1.1.1.
    cat > ca.cnf <<'OPENSSL'
[req]
distinguished_name = dn
prompt = no
x509_extensions = issuer
[dn]
CN = ATHO VM Local CA
[issuer]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
OPENSSL
    openssl req -config ca.cnf -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
      -days 1825 -sha256 -keyout ca.key -out ca.crt >/dev/null 2>&1
    openssl verify -CAfile ca.crt ca.crt
    for role in server client; do
        openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
          -subj "/CN=atho-$role" -keyout "$role.key" -out "$role.csr" >/dev/null 2>&1
        {
            echo 'basicConstraints=critical,CA:FALSE'
            echo 'keyUsage=critical,digitalSignature'
            echo "extendedKeyUsage=${role}Auth"
            echo 'subjectKeyIdentifier=hash'
            echo 'authorityKeyIdentifier=keyid,issuer'
            if [[ $role == server ]]; then echo "subjectAltName=IP:$host"; fi
        } > "$role.ext"
        openssl x509 -req -in "$role.csr" -CA ca.crt -CAkey ca.key -CAcreateserial \
          -days 825 -sha256 -extfile "$role.ext" -out "$role.crt" >/dev/null 2>&1
    done
    openssl verify -purpose sslserver -verify_ip "$host" -CAfile ca.crt server.crt
    openssl verify -purpose sslclient -CAfile ca.crt client.crt
    # This CA issues only this pair. Remove the CA key after issuance.
    rm -f ca.key
    python3 - "$host" "$wallet" <<'PY'
import json, sys
from pathlib import Path
vm = dict(ip=sys.argv[1],wallet=sys.argv[2])
Path("vm.json").write_text(json.dumps(vm)+"\n")
rig = dict(vm,ca=Path("ca.crt").read_text(),cert=Path("client.crt").read_text(),key=Path("client.key").read_text())
Path("atho-rig.json").write_text(json.dumps(rig)+"\n")
PY
}

# Check the full command line, owner and working directory before signalling a PID.
running() {
    [[ -f bridge.pid ]] || return 1
    read -r pid < bridge.pid || return 1
    [[ $pid =~ ^[1-9][0-9]+$ && -O /proc/$pid && /proc/$pid/cwd -ef . ]] || return 1
    cmp -s /proc/"$pid"/cmdline <(printf '%s\0' python3 -B -u "$PWD/bridge.py" serve)
}

stop_bridge() {
    if running; then
        kill -TERM "$pid"
        for i in {1..50}; do
            running || break
            sleep 0.1
        done
        if running; then die 'Arrêt de la passerelle incomplet.'; fi
    fi
    rm -f bridge.pid
}

# Query the actual node over loopback. Never send its cookie to the rig.
prepare() {
    python3 -B - "$@" <<'PY'
import json, re, socket, sys
from pathlib import Path
import bridge as b
op, host, wallet = sys.argv[1:]
def local(method):
    secret = b.COOKIE.read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}",secret):
        sys.exit("Cookie local incorrect.")
    auth = dict(username="__cookie__", password=secret,
                request={"ExecuteCommand":dict(name=method,args=[],confirmed=False)})
    with socket.create_connection(b.NODE,timeout=3) as sock:
        b.send(sock,json.dumps({"Authenticated":auth}).encode())
        return json.loads(b.receive(sock))["Command"]["data"]
try:
    info = local("getmininginfo")
    if info["network"] != "atho-mainnet":
        sys.exit("Le nœud ne correspond pas au mainnet ATHO.")
    existing = json.loads(Path("vm.json").read_text()) if Path("vm.json").exists() else {}
    stored = existing.get("wallet","")
    current = info.get("mining_reward_address","")
    profile = dict(ip=host or existing.get("ip",""), wallet=wallet or stored or current)
    if existing and profile != existing:
        sys.exit("Le profil existant diffère. Aucune modification.")
    if current and current != profile["wallet"]:
        sys.exit("Adresse du nœud différente. Aucune modification.")
    if not current and (not stored or op != "on"):
        sys.exit("L’adresse de récompense doit être réglée sur le nœud.")
    b.check_profile(profile)
    if not info["chain_synced"] or not info["mining_allowed"]:
        sys.exit("Mainnet pas encore prêt pour le minage. Relancer après synchronisation.")
    if op == "on" and not existing:
        with socket.socket() as test:
            test.bind((profile["ip"], b.LAN_PORT))
    print(profile["ip"],profile["wallet"])
except (ValueError,OSError,EOFError,KeyError,TypeError):
    sys.exit("Vérifier l’IPv4 privée de la VM, le nœud actif, son cookie et l’adresse ATHO.")
PY
}

verify() {
    python3 -B - "$1" <<'PY'
import json, socket, sys, time
from pathlib import Path
import bridge as b
try:
    p = json.loads(Path("atho-rig.json").read_text())
    host, wallet = b.check_profile(p), p["wallet"]
    if json.loads(Path("vm.json").read_text()) != dict(ip=host,wallet=wallet):
        sys.exit("Les profils VM et rig diffèrent.")
    ctx = b.rig_tls(p)
    def rpc(method):
        auth = dict(username="athosolo",password=wallet,request=method)
        with socket.create_connection((host,b.LAN_PORT),timeout=3) as s:
            with ctx.wrap_socket(s,server_hostname=host) as peer:
                b.send(peer,json.dumps({"Authenticated":auth}).encode())
                return json.loads(b.receive(peer))
    for attempt in range(40):
        try:
            status = rpc("GetNodeStatus")["NodeStatus"]
            break
        except ConnectionRefusedError:
            if attempt == 39:
                raise
            time.sleep(.1)
    diag = status["network_diagnostics"]
    if not (status["network"] == "Mainnet" and status["running"] and status["headers_synced"]
            and diag["safe_to_serve"] and diag["peer_count"] > 0 and status["block_count"] > 0):
        sys.exit("Mainnet pas encore prêt ou sans pairs.")
    if sys.argv[1] == "on":
        cmd = {"ExecuteCommand":dict(name="setminingrewardaddress",args=[wallet],confirmed=False)}
        reward = rpc(cmd)["Command"]["data"]
        if reward["address"] != wallet or reward["network"] != "atho-mainnet":
            sys.exit("Adresse refusée par le nœud.")
        print("Adresse confirmée",reward.get("address_typo_check",""))
    if not rpc("GetBlockTemplate").get("BlockTemplate"):
        sys.exit("Le nœud refuse le travail de minage.")
    print("ATHO VM OK | mTLS | bloc",status["block_count"],"| pairs",diag["peer_count"],"| template OK")
except (ValueError,OSError,EOFError,KeyError,TypeError):
    sys.exit("Échec du test mTLS ou RPC. Vérifier le nœud et ~/atho/bridge/bridge.log.")
PY
}

op=${1:-status}
[[ $op == on || $op == off || $op == status ]] || die 'Utilisation : on [IPv4_VM [adresse_ATHO]] | status | off'
(( EUID != 0 )) || die 'Utiliser le compte du nœud, sans sudo.'
base="$HOME/atho/bridge"
[[ -d $base && ! -L $base && -O $base ]] || die 'Dossier ~/atho/bridge introuvable ou invalide.'
chmod 700 "$base"
cd -P "$base"
exec 9>bridge.lock
flock -w 15 9 || die 'Une commande est déjà en cours.'
if [[ $op == off ]]; then
    stop_bridge
    echo 'Passerelle arrêtée. Nœud inchangé.'
    exit 0
fi
if [[ $op == status ]] && ! running; then die 'Passerelle arrêtée.'; fi
[[ -s bridge.py && -f "$HOME/atho/data/mainnet/.cookie" ]] || die 'Vérifier bridge.py et le nœud actif dans ~/atho/data.'
if [[ ! -e data && ! -L data ]]; then ln -s "$HOME/atho/data" data; fi
[[ data -ef "$HOME/atho/data" ]] || die 'Dossier de données inattendu.'
profile=$(prepare "$op" "${2:-}" "${3:-}")
read -r host wallet <<<"$profile"
if [[ ! -f vm.json ]]; then
    [[ $op == on ]] || die 'Profil absent.'
    for f in server.crt server.key ca.crt atho-rig.json; do
        [[ ! -e $f && ! -L $f ]] || die 'Profil incomplet. Aucune modification.'
    done
    stage=$(mktemp -d "$PWD/.profile.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    (cd "$stage"; identity "$host" "$wallet")
    mv "$stage"/{server.crt,server.key,ca.crt,atho-rig.json,vm.json} .
fi
chmod 600 atho-rig.json server.key
if ! running; then
    [[ $op == on ]] || die 'Passerelle arrêtée.'
    nohup python3 -B -u "$PWD/bridge.py" serve 9>&- </dev/null >>bridge.log 2>&1 &
    pid=$!
    echo "$pid" > bridge.pid
    if ! verify on || ! running; then
        stop_bridge
        die 'Démarrage impossible. Vérifier le port 19011 et ~/atho/bridge/bridge.log.'
    fi
else
    verify "$op"
fi
