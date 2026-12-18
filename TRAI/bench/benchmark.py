#!/usr/bin/env python3
"""Read-only, offline-friendly benchmark capture for TenQ's local /v1/stats API."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

FIELDS = ("accepted", "rejected", "stale", "hardware_errors", "blocks")
NVIDIA_FIELDS = ("index", "name", "pci.bus_id", "uuid", "power.draw",
                 "temperature.gpu", "utilization.gpu", "clocks.sm", "clocks.mem",
                 "driver_version")
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())


def number(value):
    """Missing, invalid or unsupported measurements must stay null."""
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
        return v if math.isfinite(v) and v >= 0 else None
    except (ValueError, TypeError):
        return None


def counter(value):
    return value if type(value) is int and value >= 0 else None


def bus_from_pci(pci):
    try:
        _, bus, _ = pci.strip().split(":")
        return int(bus, 16)
    except (ValueError, AttributeError):
        return None


def nvidia_rows(output):
    rows = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != len(NVIDIA_FIELDS):
            continue
        item = dict(zip(NVIDIA_FIELDS, (x.strip() for x in row)))
        item["bus"] = bus_from_pci(item["pci.bus_id"])
        for key in ("power.draw", "temperature.gpu", "utilization.gpu",
                    "clocks.sm", "clocks.mem"):
            item[key] = number(item[key])
        rows.append(item)
    return rows


def nvidia():
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=" + ",".join(NVIDIA_FIELDS),
             "--format=csv,noheader,nounits"],
            timeout=8, text=True, capture_output=True, check=True,
        )
        return nvidia_rows(proc.stdout), None
    except (OSError, subprocess.SubprocessError) as exc:
        return [], str(exc)


def snapshot(port):
    # Local host only, no environment proxy; no payment credentials read or saved.
    with OPENER.open(f"http://127.0.0.1:{port}/v1/stats", timeout=5) as response:
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("API response exceeds 2 MB")
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get("algorithm") != "tenq":
        raise ValueError("Expected TenQ stats API")
    if not isinstance(data.get("devices"), list):
        raise ValueError("Missing device list")
    return data


def cpu_times():
    try:
        row = Path("/proc/stat").read_text().splitlines()[0].split()
        if row[0] != "cpu":
            return None
        values = [int(x) for x in row[1:9]]
        if len(values) < 8:
            return None
        return [sum(values), values[3] + values[4]]
    except (OSError, ValueError, IndexError):
        return None


def process_ticks(pid):
    if pid is None:
        return None
    try:
        # Process comm may contain spaces and parentheses.
        rest = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return [int(rest[11]) + int(rest[12]), int(rest[19])]
    except (OSError, ValueError, IndexError):
        return None


def cpu_util(previous, current):
    if previous is None or current is None:
        return None
    elapsed = current[0] - previous[0]
    idle = current[1] - previous[1]
    if elapsed <= 0 or idle < 0 or idle > elapsed:
        return None
    return 100 * (elapsed - idle) / elapsed


def process_util(previous, current, seconds, ticks_per_second):
    if previous is None or current is None or seconds <= 0:
        return None
    if current[1] != previous[1] or current[0] < previous[0]:
        return None
    return 100 * (current[0] - previous[0]) / (seconds * ticks_per_second)


def normalize(data, hardware):
    connection = data.get("connection") or {}
    if not isinstance(connection, dict):
        connection = {}
    result = {
        "mode": connection.get("mode"), "network": connection.get("network"),
        "epoch": counter(connection.get("epoch")), "connected": connection.get("connected"),
        "share_difficulty": number(connection.get("share_difficulty")),
        "version": data.get("version"), "tenq_mode": data.get("tenq_mode"),
        "uptime_seconds": number(data.get("uptime_seconds")),
        **{key: counter(data.get(key)) for key in FIELDS},
        "hashrate_hs": number(data.get("hashrate")),
        "hashrate_1m_hs": number(data.get("hashrate_1m")),
        "devices": [],
    }
    for dev in data["devices"]:
        if not isinstance(dev, dict):
            raise ValueError("Invalid device entry")
        bus = counter(dev.get("pci_bus"))
        matches = [h for h in hardware if bus is not None and h["bus"] == bus]
        # Upstream reports PCI bus number only. Never guess on ambiguous buses.
        hw = matches[0] if len(matches) == 1 and dev.get("kind") == "gpu" else None
        result["devices"].append({
            "index": counter(dev.get("index")), "name": dev.get("name"),
            "kind": dev.get("kind"), "backend": dev.get("backend"),
            "pci_bus": bus, "pci_id": hw["pci.bus_id"] if hw else None,
            "uuid": hw["uuid"] if hw else None,
            "driver": hw["driver_version"] if hw else None,
            "state": dev.get("state"), "intensity": counter(dev.get("intensity")),
            "hashrate_hs": number(dev.get("hashrate")),
            "hashrate_1m_hs": number(dev.get("hashrate_1m")),
            "api_power_w": number(dev.get("power")),
            "power_w": hw["power.draw"] if hw else None,
            "sm_clock_mhz": hw["clocks.sm"] if hw else None,
            "memory_clock_mhz": hw["clocks.mem"] if hw else None,
            "temperature_c": hw["temperature.gpu"] if hw else None,
            "gpu_util_pct": hw["utilization.gpu"] if hw else None,
            **{key: counter(dev.get(key)) for key in FIELDS},
        })
    # Two distinct miner devices resolving to the same hardware mapping are ambiguous.
    seen = [d["pci_id"] for d in result["devices"] if d["pci_id"]]
    for d in result["devices"]:
        if d["pci_id"] and seen.count(d["pci_id"]) > 1:
            for field in ("pci_id", "uuid", "driver", "power_w", "sm_clock_mhz",
                          "memory_clock_mhz", "temperature_c", "gpu_util_pct"):
                d[field] = None
    return result


def median(values):
    seq = [v for v in values if v is not None]
    return statistics.median(seq) if seq else None


def counter_delta(samples, key):
    vals = [row.get(key) for row in samples]
    if len(vals) < 2 or any(v is None for v in vals):
        return None
    if any(b < a for a, b in zip(vals, vals[1:])):
        return None
    return vals[-1] - vals[0]


def describe(samples, mode, errors):
    warnings = []
    good = [s for s in samples if s.get("stats") is not None]
    if len(good) < 2:
        warnings.append("Moins de deux snapshots API valides")
    if errors:
        warnings.append("Capture incomplète : erreurs API; les intervalles sont irréguliers")
    stats = [s["stats"] for s in good]
    uptimes = [s["uptime_seconds"] for s in stats]
    reset = any(a is not None and b is not None and b < a for a, b in zip(uptimes, uptimes[1:]))
    if reset:
        warnings.append("Redémarrage miner détecté : deltas de shares non fiables")
    modes = sorted({str(s["mode"]) for s in stats})
    if len(modes) != 1 or (mode == "synthetic" and modes != ["benchmark"]):
        warnings.append("Mode API incohérent avec le mode demandé")
    if mode == "pool" and modes != ["stratum"]:
        warnings.append("Mesures pool demandées mais le miner n'utilise pas Stratum")
    if mode == "pool" and any(s["connected"] is not True for s in stats):
        warnings.append("Connexion Stratum interrompue ou inconnue")
    profiles = sorted({str(s["tenq_mode"]) for s in stats})
    if profiles != ["full"]:
        warnings.append("Profil TenQ non exclusivement full")
    networks = sorted({str(s["network"]) for s in stats})
    epochs = sorted({s["epoch"] for s in stats if s["epoch"] is not None})
    if len(epochs) > 1:
        warnings.append("Changement d’époque dans la fenêtre de mesure")
    groups = {}
    for stat in stats:
        for d in stat["devices"]:
            if d["kind"] == "gpu":
                key = d["pci_id"] or f"unresolved:{d['pci_bus']}:{d['index']}"
                groups.setdefault(key, []).append(d)
            elif d["kind"] == "cpu" and (d.get("hashrate_hs") or 0) > 0:
                if "Minage CPU détecté" not in warnings:
                    warnings.append("Minage CPU détecté")
    gpu = {}
    for key, rows in groups.items():
        hr = median([r["hashrate_1m_hs"] for r in rows])
        power = median([r["power_w"] for r in rows])
        states = sorted({str(r["state"]) for r in rows})
        backends = sorted({str(r["backend"]) for r in rows})
        drivers = sorted({str(r["driver"]) for r in rows})
        if len(rows) != len(stats) or any(r["pci_id"] is None for r in rows):
            warnings.append(f"GPU non apparié par PCI ou snapshots incomplets : {key}")
        if len(backends) != 1 or "cuda" not in backends[0].lower():
            warnings.append(f"Backend non exclusivement CUDA : {key}")
        if states != ["mining"]:
            warnings.append(f"GPU en état autre que mining : {key} {states}")
        gpu[key] = {
            "name": rows[0]["name"], "uuid": rows[0]["uuid"],
            "backends": backends, "drivers": drivers, "states": states,
            "samples": len(rows),
            "hashrate_hs_median": hr, "power_w_median": power,
            "efficiency_hs_per_w": hr/power if hr is not None and power else None,
            "sm_clock_mhz_median": median([r["sm_clock_mhz"] for r in rows]),
            "memory_clock_mhz_median": median([r["memory_clock_mhz"] for r in rows]),
            "temperature_c_median": median([r["temperature_c"] for r in rows]),
            **{field: None if reset else counter_delta(rows, field) for field in FIELDS},
        }
    deltas = {key: None if reset else counter_delta(stats, key) for key in FIELDS}
    if not gps_valid(gpu):
        warnings.append("Inventaire GPU PCI incomplet")
    if mode == "pool" and deltas.get("accepted") == 0:
        warnings.append("Aucune share acceptée pendant la fenêtre : prolonger le test pool")
    if mode == "synthetic":
        warnings.append("Synthétique : aucune validation de shares par une pool")
    la = [[s["loadavg"][i] for s in samples if s.get("loadavg")] for i in range(3)]
    elapsed = samples[-1]["elapsed_s"] - samples[0]["elapsed_s"] if len(samples) > 1 else 0
    if elapsed < 900:
        warnings.append("Fenêtre < 15 min : LA15 reflète aussi l'activité antérieure")
    return {
        "samples": len(samples), "valid_api_samples": len(good), "elapsed_s": elapsed,
        "api_modes": modes, "tenq_modes": profiles, "networks": networks, "epochs": epochs,
        "share_difficulty_median": median([s["share_difficulty"] for s in stats]),
        "errors": errors,
        "loadavg_median": [median(x) for x in la],
        "loadavg_peak": [max(x) if x else None for x in la],
        "system_cpu_pct_median": median([s.get("system_cpu_pct") for s in samples]),
        "miner_cpu_pct_one_core_median": median([s.get("miner_cpu_pct_one_core") for s in samples]),
        "hashrate_1m_hs_median": median([s.get("hashrate_1m_hs") for s in stats]),
        "shares": deltas, "gpu": gpu, "warnings": warnings,
    }


def gps_valid(gpu):
    return bool(gpu) and all(not key.startswith("unresolved:") for key in gpu)


def dump_new(path, data):
    # Avoid silently replacing a previous baseline.
    with Path(path).open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def capture(args):
    samples, errors = [], []
    print(f"Capture en lecture seule : échauffement {args.warmup}s, puis {args.duration}s.")
    time.sleep(args.warmup)
    start = time.monotonic()
    previous_cpu = cpu_times()
    previous_process = process_ticks(args.pid)
    previous_at = start
    for offset in range(0, args.duration + 1, args.interval):
        next_at = start + offset
        remaining = next_at - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        now = time.monotonic()
        if offset and now - next_at >= args.interval:
            errors.append(f"Snapshot sauté, collecte précédente trop lente : {offset}s")
            continue
        cpu = cpu_times()
        proc = process_ticks(args.pid)
        try:
            load = list(os.getloadavg())
        except OSError:
            load = None
        hardware, hardware_error = nvidia()
        stats = None
        try:
            stats = normalize(snapshot(args.port), hardware)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(str(exc))
        samples.append({
            "elapsed_s": now - start, "timestamp_unix": time.time(),
            "loadavg": load, "system_cpu_pct": cpu_util(previous_cpu, cpu),
            "miner_cpu_pct_one_core": process_util(previous_process, proc, now-previous_at,
                                                 os.sysconf("SC_CLK_TCK")),
            "stats": stats, "nvidia_error": hardware_error,
        })
        previous_cpu, previous_process, previous_at = cpu, proc, now
    result = {
        "schema": 1, "label": args.label, "mode": args.mode,
        "parameters": {"duration_s": args.duration, "warmup_s": args.warmup,
                       "interval_s": args.interval, "logical_cpus": os.cpu_count()},
        "samples": samples,
        "summary": describe(samples, args.mode, errors),
    }
    dump_new(args.output, result)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    if result["summary"]["valid_api_samples"] < 2:
        return 2
    return 0


def percent_delta(base, candidate):
    return 100 * (candidate/base-1) if base and candidate is not None else None


def compare_data(a, b):
    if a.get("schema") != 1 or b.get("schema") != 1:
        raise ValueError("Unsupported capture schema")
    sa, sb = a["summary"], b["summary"]
    aa, bb = sa["gpu"], sb["gpu"]
    flags = []
    if a["mode"] != b["mode"]:
        flags.append("Mode de test différent")
    if a["parameters"] != b["parameters"]:
        flags.append("Paramètres de collecte différents")
    if sa["tenq_modes"] != sb["tenq_modes"] or sa["networks"] != sb["networks"]:
        flags.append("Mode TenQ ou réseau différent")
    if sa["epochs"] != sb["epochs"]:
        flags.append("Époque TenQ différente : les templates peuvent changer les performances")
    if a["mode"] == b["mode"] == "pool":
        da, db = sa["share_difficulty_median"], sb["share_difficulty_median"]
        if not da or not db or abs(percent_delta(da, db) or 0) > 10:
            flags.append("Difficulté de shares inconnue ou différente > 10 %")
    if set(aa) != set(bb) or not gps_valid(aa) or not gps_valid(bb):
        flags.append("Inventaire GPU différent ou ambigu")
    if any(s["valid_api_samples"] < 2 or s["errors"] for s in (sa, sb)):
        flags.append("Snapshots API incomplets")
    for s in (sa, sb):
        flags.extend(w for w in s["warnings"] if not
                     (w.startswith("Synthétique :") or w.startswith("Fenêtre <")))
    result = {}
    for key in sorted(aa.keys() & bb.keys()):
        x, y = aa[key], bb[key]
        for field in ("name", "uuid", "drivers", "backends"):
            if x[field] != y[field]:
                flags.append(f"{key} : {field} différent")
        for field in ("sm_clock_mhz_median", "memory_clock_mhz_median"):
            before, after = x[field], y[field]
            if before is None or after is None:
                flags.append(f"{key} : horloge non mesurée")
            elif abs(percent_delta(before, after) or 0) > 3:
                flags.append(f"{key} : variation horloge > 3 %")
        result[key] = {
            "before": x, "after": y,
            "hashrate_change_pct": percent_delta(x["hashrate_hs_median"], y["hashrate_hs_median"]),
            "efficiency_change_pct": percent_delta(x["efficiency_hs_per_w"], y["efficiency_hs_per_w"]),
        }
    return {
        "labels": [a["label"], b["label"]], "mode": [a["mode"], b["mode"]],
        "comparable_without_detected_mismatch": not flags,
        "warnings": list(dict.fromkeys(flags)),
        "gpu": result,
        "rig_hashrate_change_pct": percent_delta(sa["hashrate_1m_hs_median"], sb["hashrate_1m_hs_median"]),
        "loadavg_median_before_after": [sa["loadavg_median"], sb["loadavg_median"]],
        "loadavg_peak_before_after": [sa["loadavg_peak"], sb["loadavg_peak"]],
        "system_cpu_pct_before_after": [sa["system_cpu_pct_median"], sb["system_cpu_pct_median"]],
        "miner_cpu_pct_one_core_before_after": [sa["miner_cpu_pct_one_core_median"],
                                              sb["miner_cpu_pct_one_core_median"]],
        "shares_before_after": [sa["shares"], sb["shares"]],
        "la1_median_target_le_3_candidate": None if sb["loadavg_median"][0] is None
             else sb["loadavg_median"][0] <= 3,
        "note": "La cible LA est mesurée, non garantie. Synthétique ne valide pas les shares pool.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("capture")
    p.add_argument("--label", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--mode", choices=["synthetic", "pool"], default="synthetic")
    p.add_argument("--port", type=int, default=28770)
    p.add_argument("--warmup", type=int, default=120)
    p.add_argument("--duration", type=int, default=900)
    p.add_argument("--interval", type=int, default=10)
    p.add_argument("--pid", type=int, help="PID du miner, lecture /proc facultative")
    c = sub.add_parser("compare")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        if args.action == "capture":
            if not (1 <= args.port <= 65535 and args.warmup >= 0 and
                    2 <= args.interval <= args.duration and
                    (args.pid is None or args.pid > 0)):
                parser.error("port, durée, intervalle, échauffement ou PID invalide")
            if Path(args.output).exists():
                parser.error("le fichier de sortie existe déjà")
            return capture(args)
        a = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        b = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
        result = compare_data(a, b)
        if args.output:
            dump_new(args.output, result)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"benchmark: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
