#!/usr/bin/env python3
"""POWM v1.0.2 · contrôle en lecture seule sur le nœud Linux (Python 3.8+)."""
import argparse
import collections
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time


def rpc(method, **params):
    """Loopback uniquement, sans proxy, sans redirection."""
    client = http.client.HTTPConnection("127.0.0.1", 7697, timeout=5)
    try:
        payload = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params))
        client.request("POST", "/", payload, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"{method} HTTP {response.status}")
        data = json.loads(response.read())
        if data.get("error"):
            raise RuntimeError(f"{method} {data['error']}")
        return data["result"]
    finally:
        client.close()


def safe(value):
    return "".join(c if c.isprintable() else "?" for c in str(value))[:160]


def event(line):
    if "stratum: " not in line:
        return None
    match = re.search(r"stratum: BLOCK FOUND by (.*?) \([^()]*\), lane [GC], height \d+", line)
    if match:
        return match[1], "found"
    match = re.search(r"stratum: (block|share) from [^\s/]*/(.*?) (?:rejected|refused) by node: (.*)", line)
    if match:
        kind, worker, detail = match.groups()
        if kind == "share":
            return worker, "share_refused"
        return worker, "stale" if "(stale)" in detail else "block_refused"
    return None


class Log:
    """Uniquement les lignes écrites pendant le relevé, avec suivi du renommage."""
    def __init__(self, path, rig):
        self.path, self.rig = path, rig
        s = path.stat()
        self.key, self.pos = (s.st_dev, s.st_ino), s.st_size
        self.totals = collections.Counter()
        self.changed = False

    def poll(self):
        with self.path.open("rb") as src:
            s = os.fstat(src.fileno())
            if (s.st_dev, s.st_ino) != self.key or self.pos > s.st_size:
                self.key, self.pos = (s.st_dev, s.st_ino), 0
                self.changed = True
            src.seek(self.pos)
            while src.tell() < s.st_size:
                line = src.readline()
                if not line.endswith(b"\n"):
                    break
                self.pos = src.tell()
                record = event(line.decode("utf8", "replace"))
                if record and (not self.rig or record[0] == self.rig):
                    self.totals[record[1]] += 1
        return dict(self.totals)


def credits(address):
    data = rpc("getcredits", address=address)
    credit = next((x for x in data["credits"] or [] if x["address"] == address), {})
    return {"height": data["height"], "pending_cogs": credit.get("amount_cogs", 0),
            "need_cogs": credit.get("need_cogs"), "ready_at": credit.get("ready_at"),
            "last_share": credit.get("last_share"), "paid_at": credit.get("paid_at")}


class Monitor:
    def __init__(self, rig=None):
        self.rig = rig
        self.previous = {}
        self.seen = set()
        self.counts = collections.Counter(accepted=0, rejected=0, blocks=0, reconnects=0)
        self.samples = 0

    def sample(self, node, stratum):
        rows, current = [], {}
        workers = [w for w in stratum["workers"] or [] if w["lanes"] and
                   (not self.rig or self.rig == w["worker"])]
        ids = collections.Counter((w["worker"], w["remote"], w["since"]) for w in workers)
        for w in sorted(workers, key=lambda w: (w["worker"], w["since"])):
            name, remote, since = key = (w["worker"], w["remote"], w["since"])
            last = self.previous.get(key)
            totals = {k: w[k] for k in ("accepted", "rejected", "blocks")}
            delta = None
            if ids[key] > 1:
                status = "doublon"
            else:
                current[key] = totals
                if last is not None and all(totals[k] >= last[k] for k in totals):
                    status = "suivi"
                    delta = {k: totals[k] - last[k] for k in totals}
                    self.counts.update(delta)
                elif name in self.seen:
                    status = "reconnexion"
                    self.counts["reconnects"] += 1
                else:
                    status = "début"
            rows.append({"rig": safe(name or "(sans nom)"), "since": since, "state": status,
                         "gpu_mhs": round(float(w["hashrate_g"]) / 1e6, 6), **totals, "delta": delta})
        self.seen.update(w["worker"] for w in workers)
        self.previous = current
        self.samples += 1
        height, applied, known = node["height"], node["applied_height"], node["best_known"]
        return dict(network=node["network"], height=height, applied=applied, known=known,
                    lag=max(0, max(known, height) - applied), synced=node["synced"],
                    trusted=node["trusted_work"], degraded=node["degraded"], peers=node["peers"],
                    workers=rows, gpu_mhs=round(sum(r["gpu_mhs"] for r in rows), 6),
                    observed=dict(self.counts))


def line(record):
    if "error" in record:
        return f"{record['time']} | Erreur RPC · {record['error']}"
    if "summary" in record:
        return "Bilan observé | " + json.dumps(record["summary"], ensure_ascii=False)
    ok = (record["synced"] and record["trusted"] and not record["degraded"]
          and record["peers"] > 0 and record["lag"] == 0)
    state = "OK" if ok else "à vérifier"
    rows = record["workers"]
    msgs = [f"{record['time']} | {record['network']} {state} | blocs {record['applied']}/"
            f"{record['height']} | retard {record['lag']} | pairs {record['peers']} | "
            f"{len(rows)} connexions | GPU estimé {record['gpu_mhs']:.3f} MH/s"]
    for row in rows:
        d = row["delta"]
        diff = row["state"] if d is None else f"+{d['accepted']}/+{d['rejected']}/+{d['blocks']}"
        msgs.append(f"  {row['rig']:<16} {row['gpu_mhs']:7.3f} MH/s | "
                    f"OK {row['accepted']} refus {row['rejected']} blocs locaux {row['blocks']} | {diff}")
    if "credit" in record:
        c = record["credit"]
        need = f" / {c['need_cogs']/1e8:.8f}" if c["need_cogs"] else ""
        msgs.append(f"  Adresse · en attente {c['pending_cogs']/1e8:.8f}{need} POWM | "
                    f"dernière share au bloc {c['last_share'] or '—'}")
    if "log" in record:
        c = record["log"]
        msgs.append(f"  Journal depuis le début · blocs locaux {c.get('found', 0)} | "
                    f"stale {c.get('stale', 0)} | autres blocs refusés {c.get('block_refused', 0)} | "
                    f"shares refusées par le nœud {c.get('share_refused', 0)}")
    if record.get("warning"):
        msgs.append("  Attention · " + record["warning"])
    return "\n".join(msgs)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, epilog=(
        "OK / refus / blocs locaux indiquent les compteurs Stratum de chaque connexion. "
        "Les écarts ne traversent pas les reconnexions. Une acceptation locale ne garantit pas "
        "un crédit. Les MH/s sont estimés depuis la connexion, commencez chaque essai par une nouvelle session."))
    p.add_argument("--interval", type=int, default=5, help="secondes entre relevés (5)")
    p.add_argument("--duration", type=int, default=0, help="durée en secondes (0 = jusqu’à Ctrl+C)")
    p.add_argument("--jsonl", action="store_true", help="une ligne JSON par relevé")
    p.add_argument("--rig", help="nom exact du rig pour filtrer les connexions et le journal")
    p.add_argument("--address", help="adresse publique mainnet, crédits cumulés de tous ses rigs")
    p.add_argument("--log", type=Path, help="suivre les nouvelles lignes de ~/.powmachina/node.log")
    a = p.parse_args(argv)
    if a.interval < 1 or a.duration < 0:
        p.error("Intervalle positif en secondes et durée positive ou nulle.")
    if a.address and not re.fullmatch(r"powm1q[023456789acdefghjklmnpqrstuvwxyz]{58}", a.address):
        p.error("Adresse publique POWM mainnet attendue.")
    try:
        log = Log(a.log.expanduser(), a.rig) if a.log else None
    except OSError as e:
        p.error(safe(e))
    def emit(**rec):
        rec["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print(json.dumps(rec, ensure_ascii=False, allow_nan=False) if a.jsonl else line(rec), flush=True)

    mon = Monitor(a.rig)
    start, failures = time.monotonic(), 0
    faults = (OSError, RuntimeError, http.client.HTTPException, ValueError, KeyError, TypeError)
    try:
        while True:
            try:
                rec = mon.sample(rpc("getinfo"), rpc("getstratuminfo"))
            except faults as e:
                failures += 1
                emit(error=safe(e))
            else:
                warnings = []
                if log:
                    try:
                        rec["log"] = log.poll()
                        if log.changed:
                            warnings.append("journal remplacé ou tronqué, relevé potentiellement incomplet")
                    except OSError as e:
                        warnings.append(safe(e))
                if a.address:
                    try:
                        rec["credit"] = credits(a.address)
                    except faults as e:
                        warnings.append("crédits indisponibles · " + safe(e))
                if warnings:
                    rec["warning"] = " / ".join(warnings)
                emit(**rec)
            remaining = a.duration - (time.monotonic() - start)
            if a.duration and remaining <= 0:
                break
            time.sleep(min(a.interval, remaining) if a.duration else a.interval)
    except KeyboardInterrupt:
        pass
    emit(summary=dict(seconds=round(time.monotonic()-start, 1), samples=mon.samples,
                      rpc_errors=failures, observed=dict(mon.counts),
                      log=dict(log.totals) if log else None))
    return 0 if mon.samples else 1


if __name__ == "__main__":
    sys.exit(main())
