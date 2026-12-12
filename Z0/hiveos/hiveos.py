import json, os, re, shlex, socket, sys, time
from pathlib import Path
mode, path = sys.argv[1:3]
p = Path(path)
if mode == "config":
    wallet = os.environ.get("CUSTOM_TEMPLATE", "").strip()
    if not re.fullmatch(r"z01[0-9a-z]+", wallet):
        sys.exit("Mainnet Z0 payout address required")
    pool = os.environ.get("CUSTOM_URL", "").strip() or "https://pool.z0.network"
    if pool != "https://pool.z0.network":
        sys.exit("Only official pool supported in this wrapper")
    args = shlex.split(os.environ.get("CUSTOM_USER_CONFIG", ""))
    options = {"--engine": "wgpu"}
    allowed = {"--engine", "--devices", "--gpu-batch", "--gpu-throttle-ms"}
    if len(args) % 2:
        sys.exit("Expected option/value pairs")
    for k,v in zip(args[::2],args[1::2]):
        if k not in allowed:
            sys.exit("Unsupported option: "+k)
        options[k]=v
    if options["--engine"] not in ("cuda","wgpu"):
        sys.exit("GPU engine required")
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(["--address",wallet,"--pool-site",pool,"--rig",socket.gethostname()]+[x for kv in options.items() for x in kv]))
    tmp.replace(p)
elif mode == "run":
    binary = str(Path(__file__).resolve().parent / "z0-miner")
    os.execv(binary,[binary]+json.loads(p.read_text()))
elif mode == "stats":
    if not p.exists() or time.time()-p.stat().st_mtime>45:
        print("0 null")
        sys.exit(0)
    with p.open("rb") as f:
        f.seek(max(0,p.stat().st_size-65536))
        log=f.read().decode(errors="replace")
    matches=list(re.finditer(r"([\d.]+)\s*([kKMGT]?)H/s\s*\(avg .*?, up (\d+)s\)\s*\|\s*shares sent (\d+) ok (\d+) bad (\d+)",log))
    if not matches:
        print("0 null")
        sys.exit(0)
    n,u,up,sent,ok,bad=matches[-1].groups()
    rate=float(n)*{"":1,"k":1e3,"K":1e3,"M":1e6,"G":1e9,"T":1e12}[u]
    print(str(rate/1000)+" "+json.dumps({"hs":[rate],"hs_units":"hs","ar":[int(ok),int(bad)],"uptime":int(up),"algo":"qpow","ver":"1.0.0_hive.1"},separators=(",",":")))
