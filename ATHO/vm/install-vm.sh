#!/usr/bin/env bash
# Ubuntu x86_64. Run as the ordinary account that will copy the client file.
set -euo pipefail
umask 077
export LC_ALL=C
die() { printf 'ATHO | %s\n' "$*" >&2; exit 1; }

choose_ip() {
    python3 - "$1" <<'PY'
import ipaddress, json, subprocess, sys
def routes(*args):
    return json.loads(subprocess.check_output(["ip","-j","-4",*args]))
def private(ip):
    return any(ipaddress.ip_address(ip) in ipaddress.ip_network(n)
               for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
local = {a["local"] for nic in routes("addr","show","up") for a in nic["addr_info"]
         if a["scope"]=="global" and private(a["local"])}
ip = sys.argv[1]
if not ip:
    # Kernel routing lookup only. No packet is sent to this documentation address.
    try:
        ip = routes("route","get","192.0.2.1")[0].get("prefsrc","")
    except (subprocess.CalledProcessError,IndexError):
        ip = ""
    if ip not in local and len(local)==1:
        ip = next(iter(local))
if ip not in local:
    sys.exit("Indiquer --ip avec une adresse IPv4 privée portée par la VM.")
print(ip)
PY
}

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
    # This CA issues only this pair. Neither private client key nor CA key is deployed to the daemon.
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

make_units() {
    cat > common <<'UNIT'
[Service]
User=atho-vm
Group=atho-vm
WorkingDirectory=/var/lib/atho-vm
Environment=HOME=/var/lib/atho-vm ATHO_DATA_DIR=/var/lib/atho-vm/data
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK
Restart=on-failure
RestartSec=10
TimeoutStopSec=90
UNIT
    {
        cat <<'UNIT'
[Unit]
Description=Atho Core mainnet (local RPC)
Wants=network-online.target
After=network-online.target
UNIT
        cat common
        cat <<UNIT
ReadWritePaths=/var/lib/atho-vm
Environment=ATHO_API_ENABLED=0 ATHO_WALLET_ENABLED=0 ATHO_RPC_AUTH_ENABLED=1
Environment=ATHO_P2P_AUTO_PORT_MAPPING=0 ATHO_P2P_ADVERTISE_MODE=off
Environment=ATHO_MINING_REWARD_ADDRESS=$1
ExecStart=/opt/atho-vm/athod --network mainnet --rpc-addr 127.0.0.1:9010 --p2p-addr 127.0.0.1:56000 --data-dir /var/lib/atho-vm/data
ExecStop=/opt/atho-vm/stop-node
[Install]
WantedBy=multi-user.target
UNIT
    } > atho-node.service
    {
        cat <<'UNIT'
[Unit]
Description=Atho mining bridge (LAN mTLS TCP 19011)
Wants=atho-node.service
After=atho-node.service network-online.target
PartOf=atho-node.service
UNIT
        cat common
        cat <<'UNIT'
ExecStart=/usr/bin/python3 -B -u /opt/atho-vm/bridge.py serve
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
    } > atho-bridge.service
    cat > stop-node <<'UNIT'
#!/bin/bash
[[ ${MAINPID:-} =~ ^[1-9][0-9]*$ ]] || exit 0
/opt/atho-vm/atho-cli --network mainnet --rpc-url 127.0.0.1:9010 --cookie-auth --confirm stop || exit 1
# Do not let systemd signal athod while it is still flushing chain data.
while kill -0 "$MAINPID" 2>/dev/null; do sleep 1; done
UNIT
}

main() {
    local host='' wallet='' asset=athosolo-1.0.1_hive.3.tar.gz
    local base=https://github.com/Driccine/hiveos-custom-miners/releases/download/atho-v1.0.1-hive.3
    local tool file digest lib unit
    while (( $# )); do
        case $1 in
            --ip) host=${2:?IPv4 manquante}; shift 2 ;;
            --wallet) wallet=${2:?Adresse manquante}; shift 2 ;;
            -h|--help) echo 'bash install-vm.sh [--ip IPv4_LAN_VM] [--wallet ADRESSE_PUBLIQUE_ATHO]'; exit 0 ;;
            *) die 'Option inconnue, utiliser --help.' ;;
        esac
    done
    (( EUID != 0 )) || die 'Lancer depuis le compte Ubuntu habituel, sans sudo.'
    [[ $(uname -m) == x86_64 && -d /run/systemd/system ]] || die 'VM Linux x86_64 avec systemd requise.'
    for tool in curl openssl python3 sha256sum ip ldd systemctl sudo; do
        command -v "$tool" >/dev/null || die "Commande requise absente — $tool"
    done
    host=$(choose_ip "$host")
    if [[ -z $wallet ]]; then
        read -r -p 'Adresse PUBLIQUE ATHO mainnet de réception (jamais les mots de récupération) > ' wallet </dev/tty
    fi
    [[ $wallet =~ ^A[23456789ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz]{52}$ ]] || die 'Format de l’adresse ATHO incorrect.'
    for file in "$HOME/atho-rig.json" /var/lib/atho-vm /opt/atho-vm; do
        [[ ! -e $file && ! -L $file ]] || die "Déjà présent, installation interrompue sans écrasement — $file"
    done
    for unit in atho-node.service atho-bridge.service; do
        [[ $(systemctl show --property=LoadState --value "$unit") == not-found ]] || die "Unité déjà présente — $unit"
    done
    if getent passwd atho-vm >/dev/null || getent group atho-vm >/dev/null; then die 'Compte ou groupe atho-vm déjà présent.'; fi
    python3 - "$host" <<'PY'
import socket, sys
for ip,port in [(sys.argv[1],19011),("127.0.0.1",9010),("127.0.0.1",56000)]:
    try:
        with socket.socket() as s:
            s.bind((ip,port))
    except OSError as err:
        sys.exit(f"Port indisponible {ip}:{port} ({err})")
PY
    printf 'ATHO mainnet | VM %s | mTLS 19011 | RPC local 9010\n' "$host"
    stage=$(mktemp -d)
    trap 'rm -rf -- "$stage"' EXIT
    cd "$stage"
    for file in SHA256SUMS "$asset"; do
        curl --proto '=https' --proto-redir '=https' -fLsS --retry 3 --max-time 240 "$base/$file" -o "$file"
    done
    digest=$(awk -v name="$asset" '$2==name || $2=="*"name {print $1}' SHA256SUMS)
    [[ $digest =~ ^[0-9a-f]{64}$ ]] || die 'Empreinte de l’archive manquante ou ambiguë.'
    echo "$digest  $asset" | sha256sum -c -
    tar -xzf "$asset" --no-same-owner athosolo/bin/athod athosolo/bin/atho-cli athosolo/bridge.py
    for file in athosolo/bin/athod athosolo/bin/atho-cli athosolo/bridge.py; do
        [[ -s $file && -f $file && ! -L $file ]] || die "Fichier incorrect — $file"
    done
    echo 'sudo est nécessaire pour installer les deux services système et, si nécessaire, le chargeur OpenCL.'
    sudo -v
    for file in athosolo/bin/{athod,atho-cli}; do
        if ldd "$file" | grep -F 'libOpenCL.so.1 => not found' >/dev/null; then
            sudo apt-get install -y --no-install-recommends ocl-icd-libopencl1
        fi
        lib=$(ldd "$file")
        if [[ $lib == *'not found'* ]]; then printf '%s\n' "$lib" >&2; die 'Bibliothèques manquantes.'; fi
    done
    identity "$host" "$wallet"
    make_units "$wallet"
    # Exclusive creation protects the client file even against a concurrent install.
    ( set -o noclobber; cat atho-rig.json > "$HOME/atho-rig.json" )
    chmod 600 "$HOME/atho-rig.json"
    sudo useradd --system --user-group --no-create-home --home-dir /var/lib/atho-vm --shell /usr/sbin/nologin atho-vm
    sudo mkdir -m 755 /opt/atho-vm
    sudo install -m 755 athosolo/bin/{athod,atho-cli} stop-node /opt/atho-vm/
    sudo install -m 644 athosolo/bridge.py /opt/atho-vm/
    sudo mkdir -m 700 /var/lib/atho-vm
    sudo chown atho-vm:atho-vm /var/lib/atho-vm
    sudo install -d -o atho-vm -g atho-vm -m 700 /var/lib/atho-vm/data
    sudo install -o atho-vm -g atho-vm -m 600 server.crt server.key ca.crt vm.json /var/lib/atho-vm/
    sudo install -m 644 atho-node.service atho-bridge.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now atho-node.service atho-bridge.service
    sudo systemctl is-active atho-node.service atho-bridge.service
    echo 'Services démarrés. La synchronisation du nœud peut prendre du temps.'
    echo 'Journal  sudo journalctl -fu atho-node -u atho-bridge'
    echo 'Copier ~/atho-rig.json par SCP sur le rig. Garder ce fichier privé, ne jamais le coller dans HiveOS ni dans une conversation.'
}
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; fi
