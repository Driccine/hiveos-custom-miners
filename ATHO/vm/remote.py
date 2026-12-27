"""Check the real client status and a block template via mTLS before applying HiveOS."""
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import tempfile
import bridge
import runtime

bridge.PROFILE = Path("../rig.json").resolve()
bridge.RIG_PORT = 0  # Ask the OS for a free port, leaving an active worker alone.
try:
    profile = json.loads(bridge.PROFILE.read_text())
    if sys.argv[1] != bridge.check_profile(profile):
        sys.exit("Le profil privé ne correspond pas à cette VM.")
    address = profile["wallet"]
    env = {k:v for k,v in os.environ.items() if not k.startswith("ATHO_")}
    mode = sys.argv[2] if len(sys.argv) > 2 else ""
    options = "--vm --rig " + mode if mode else "--vm"
    env.update(CUSTOM_TEMPLATE=address,CUSTOM_USER_CONFIG=options,CUSTOM_URL="127.0.0.1:19010")
    sp.run(["bash","h-config.sh"],env=env,check=True)
    if runtime.wallet() != address or runtime.vm_rig() != int(Path("../rig-id").read_text()):
        sys.exit("Le profil de la fiche ne correspond pas à la VM.")
    with bridge.client(address) as rpc, tempfile.TemporaryDirectory() as data:
        env.update(ATHO_DATA_DIR=data,ATHO_RPC_AUTH_ENABLED="true",
                   ATHO_RPC_USER="athosolo",ATHO_RPC_PASSWORD=address)
        status = runtime.query(["./bin/athod","status","--network","mainnet",
                                "--rpc-addr",rpc,"--data-dir",data],env)
        if not runtime.synced(status):
            sys.exit("VM inaccessible ou non synchronisée. Vérifier la passerelle et le port TCP 19011 entre le rig et la VM.")
        host, port = rpc.rsplit(":",1)
        with socket.create_connection((host,int(port)),timeout=4) as local:
            auth = dict(username="athosolo",password=address,request="GetBlockTemplate")
            bridge.send(local,json.dumps({"Authenticated":auth}).encode())
            if not json.loads(bridge.receive(local)).get("BlockTemplate"):
                sys.exit("Aucun modèle de bloc fourni par la VM.")
        print("VM OK | bloc",status["block_count"],"| pairs",status["peer_count"],"| template OK")
except (KeyError,ValueError,OSError,EOFError,RuntimeError,sp.SubprocessError) as err:
    sys.exit("Connexion interrompue. Vérifier le profil et la VM. " + type(err).__name__)
