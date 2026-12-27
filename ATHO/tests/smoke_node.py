"""Run with the actual packaged binaries, only in a network-isolated test container."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, "/pkg")
import bridge
from test_bridge import serve

assert os.listdir("/sys/class/net") == ["lo"], "Requires docker --network=none"
vector = json.loads(Path("/vectors.json").read_text())[0]
assert vector["network"] == "mainnet"
addr = vector["address"]
ip = "127.0.0.1"

def command(args, env):
    return sp.check_output(args, timeout=15, env=env, text=True, stderr=sp.STDOUT)

with tempfile.TemporaryDirectory() as home:
    os.chdir(home)
    os.umask(0o077)
    data = home + "/data"
    env = dict(os.environ, HOME=home, ATHO_DATA_DIR=data, ATHO_P2P_AUTO_PORT_MAPPING="false",
               ATHO_WALLET_ENABLED="false", ATHO_API_ENABLED="false", ATHO_RPC_AUTH_ENABLED="true")
    sp.run(["bash","-ec",'source /vm/install-vm.sh; identity "$1" "$2"',"test",ip,addr],check=True)
    cli = ["/pkg/bin/atho-cli","--network","mainnet","--rpc-url","127.0.0.1:9010","--cookie-auth","--format","json"]
    node = sp.Popen(["/pkg/bin/athod", "--network", "mainnet", "--data-dir", data, "--rpc-addr",
                     "127.0.0.1:9010", "--p2p-addr", "127.0.0.1:56000"], env=env)
    try:
        for i in range(60):
            if node.poll() is not None:
                raise RuntimeError("Node stopped")
            if bridge.COOKIE.exists():
                try:
                    reward = json.loads(command(cli + ["--confirm","setminingrewardaddress",addr],env))
                    break
                except sp.CalledProcessError:
                    pass
            time.sleep(.25)
        else:
            raise RuntimeError("Local cookie-authenticated node failed to start")
        assert reward["address"] == addr
        info = json.loads(command(cli + ["getmininginfo"],env))
        assert info["network"]=="atho-mainnet" and info["mining_reward_address"]==addr, list(info)
        assert "chain_synced" in info and "mining_allowed" in info
        with ExitStack() as stack:
            enter = stack.enter_context
            enter(serve(bridge.Server((ip,19011),bridge.server_tls(),addr)))
            enter(patch.multiple(bridge,PROFILE=Path("atho-rig.json"),check_profile=lambda _:ip))
            rpc = enter(bridge.client(addr))
            os.mkdir("rig")
            client = dict(env, ATHO_RPC_USER="athosolo",ATHO_RPC_PASSWORD=addr,ATHO_DATA_DIR=home+"/rig")
            args = ["--network","mainnet","--rpc-addr",rpc,"--data-dir",home+"/rig"]
            status = command(["/pkg/bin/athod","status"]+args,client).splitlines()
            assert "network=atho-mainnet" in status and "running=true" in status, status[:4]
            print("Real athod status via mTLS OK")
            # No GPU, no outbound network and no work. Check the miner's actual
            # address registration over the bridge, with its stop file present.
            Path("stop").touch()
            run = sp.run(["/pkg/bin/atho-mine"]+args+["--backend","gpu","--cores","1",
                         "--reward-address",addr,"--stop-file",home+"/stop"],
                         env=client,timeout=12,text=True,capture_output=True)
            assert "reward_address_typo_check="+vector["typo_check"] in run.stdout, run.stderr[:500]
            assert "backend=cpu" not in run.stdout
            print("Real atho-mine GPU selection and address acknowledgement via mTLS OK")
    finally:
        if node.poll() is None:
            try:
                command(cli+["--confirm","stop"],env)
                node.wait(timeout=10)
            finally:
                if node.poll() is None:
                    node.terminate()
                    node.wait(timeout=10)
