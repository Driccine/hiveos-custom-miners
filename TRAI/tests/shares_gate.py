#!/usr/bin/env python3
"""Gate for live Tenrai /v1/stats before/after snapshots; no network calls."""
import argparse
import json
import math
import sys
from pathlib import Path

COUNTERS = ("accepted", "rejected", "stale", "hardware_errors")


def evaluate(before, after, *, expected_gpus, min_seconds=1800,
             min_accepted=200, min_per_gpu=20, debug_log=None, log_reviewed=False):
    """Return a result with issues and per-GPU deltas. Missing evidence is a failure."""
    issues, rows = [], []
    def devices(s):
        try:
            if len(s["devices"]) != expected_gpus:
                issues.append("unexpected device count (CPU mining or missing GPU)")
            cards = {}
            for d in s["devices"]:
                if d.get("kind") != "gpu" or d.get("index") is None:
                    issues.append("non-GPU or missing GPU index")
                    continue
                if d["index"] in cards:
                    issues.append("duplicate GPU index")
                cards[d["index"]] = d
            return cards
        except (TypeError, KeyError) as error:
            issues.append(f"missing devices: {error}")
            return {}
    def integer(d, key):
        value = d[key]
        if type(value) is not int or value < 0:
            raise ValueError(f"{key} must be a nonnegative integer")
        return value

    try:
        if before["version"] != after["version"]:
            issues.append("miner version changed during sample")
        if before["algorithm"] != "tenq" or after["algorithm"] != "tenq":
            issues.append("wrong algorithm")
        if before["tenq_mode"] != "full" or after["tenq_mode"] != "full":
            issues.append("not full dataset mode")
        elapsed = integer(after, "uptime_seconds") - integer(before, "uptime_seconds")
        if elapsed < min_seconds:
            issues.append(f"sample duration {elapsed}s < {min_seconds}s (or restart)")
        links = [s["connection"] for s in (before, after)]
        for link in links:
            if link.get("mode") != "stratum":
                issues.append("not Stratum pool mode")
            protocol = link.get("protocol")
            url = link.get("url")
            scheme = {"v1": "stratum+tls://", "v2": "stratum2+tls://"}.get(protocol)
            if not scheme or not isinstance(url, str) or not url.startswith(scheme):
                issues.append("missing or inconsistent TLS Stratum protocol")
            if link.get("connected") is not True:
                issues.append("pool not connected")
            if link.get("network", "").lower() != "mainnet":
                issues.append("not mainnet")
            if not all(link.get(k) for k in ("url", "worker", "address")):
                issues.append("missing pool identity")
        for key in ("url", "worker", "address", "protocol"):
            if links[0].get(key) != links[1].get(key):
                issues.append(f"{key} changed")
        # Upstream stats do not count local drops; the operator must review the
        # complete debug log from process start through the sampling window.
        if not log_reviewed:
            issues.append("complete debug log review is required")
        if not isinstance(debug_log, str) or not debug_log.strip():
            issues.append("missing full debug log")
        else:
            if "share answered:" not in debug_log:
                issues.append("missing debug-level share replies")
            if not any(
                "is a pool: blocks pay " in line
                and f"shares count for {links[1].get('address')}" in line
                and str(links[1].get("url")) in line
                for line in debug_log.splitlines()
            ):
                issues.append("no matching pool authorization in log")
            if any(marker in debug_log.lower() for marker in (
                "shares skipped by local processing or submission limits",
                "block candidates skipped by local processing or submission limits",
            )):
                issues.append("local processing/submission drops in log")
        # Connection uptime should grow with process uptime; a reconnect invalidates
        # this comparison even when counters survived.
        connected_elapsed = integer(links[1], "connected_seconds") - integer(links[0], "connected_seconds")
        if abs(connected_elapsed - elapsed) > 5:
            issues.append("pool connection reset or changed during sample")
        b, a = devices(before), devices(after)
        if set(b) != set(a) or len(a) != expected_gpus:
            issues.append("GPU mapping changed")
        for i in sorted(set(b) & set(a)):
            old, new = b[i], a[i]
            if any(old.get(k) != new.get(k) for k in ("name", "pci_bus")):
                issues.append(f"GPU{i} identity changed")
            if new.get("pci_bus") is None:
                issues.append(f"GPU{i} missing PCI bus")
            if not all(isinstance(d.get("backend"), str) and d["backend"].lower().startswith("cuda")
                       for d in (old, new)):
                issues.append(f"GPU{i} not using CUDA")
            if any(d.get("state") != "mining" for d in (old, new)):
                issues.append(f"GPU{i} not mining")
            for endpoint in (old, new):
                rate = endpoint.get("hashrate_1m")
                if type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0:
                    issues.append(f"GPU{i} missing positive hashrate")
            counts = {k: integer(new, k) - integer(old, k) for k in COUNTERS}
            if min(counts.values()) < 0:
                issues.append(f"GPU{i} counter reset")
            if new["hardware_errors"] != 0:
                issues.append(f"GPU{i} hardware errors present")
            if counts["accepted"] < min_per_gpu:
                issues.append(f"GPU{i} insufficient accepts")
            rows.append({"index": i, "name": new["name"], **counts})
        totals = {k: sum(row[k] for row in rows) for k in COUNTERS}
        for k in COUNTERS:
            if integer(after, k) - integer(before, k) != totals[k]:
                issues.append(f"aggregate {k} differs from per-GPU counters")
        accepted, rejected, stale = (totals[k] for k in ("accepted", "rejected", "stale"))
        if accepted < min_accepted:
            issues.append("insufficient total accepted shares")
        submitted = accepted + rejected + stale
        reject_rate = rejected / submitted if submitted > 0 else None
        stale_rate = stale / submitted if submitted > 0 else None
        if reject_rate is None or reject_rate > .01:
            issues.append("reject rate >1% or no sample")
        if stale_rate is None or stale_rate > .02:
            issues.append("stale/lost rate >2% or no sample")
        # These are screening thresholds, not evidence of exact GPU proof correctness.
        return {"pass": not issues, "issues": issues, "duration_seconds": elapsed,
                "totals": totals, "reject_rate": reject_rate, "stale_rate": stale_rate,
                "devices": rows}
    except (TypeError, KeyError, ValueError, AttributeError) as error:
        return {"pass": False, "issues": issues + [f"invalid/missing data: {error}"], "devices": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--expected-gpus", type=int, required=True)
    parser.add_argument("--debug-log", type=Path, required=True, help="complete debug log from process start")
    parser.add_argument("--log-reviewed", action="store_true", help="attest manual coverage, local-loss and pool-credit checks")
    parser.add_argument("--min-seconds", type=int, default=1800)
    parser.add_argument("--min-accepted", type=int, default=200)
    parser.add_argument("--min-per-gpu", type=int, default=20)
    a = parser.parse_args()
    if min(a.expected_gpus, a.min_seconds, a.min_accepted, a.min_per_gpu) < 1:
        parser.error("thresholds must be positive")
    try:
        result = evaluate(json.loads(a.before.read_text()), json.loads(a.after.read_text()),
                          expected_gpus=a.expected_gpus, min_seconds=a.min_seconds,
                          min_accepted=a.min_accepted, min_per_gpu=a.min_per_gpu,
                          debug_log=a.debug_log.read_text(errors="replace"), log_reviewed=a.log_reviewed)
    except (OSError, ValueError) as error:
        print(f"Invalid snapshots: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
