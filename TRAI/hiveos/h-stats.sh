#!/usr/bin/env bash
# Based on Tenrai's Apache-2.0 HiveOS integration (pinned upstream in TRAI/build.sh).
# Exposes HiveOS's khs/stats variables when sourced; emits JSON for MinerOS standalone.
_trai_stats() {
    local here summary converted port
    here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return
    . "$here/h-manifest.conf"
    port="${TRAI_API_PORT:-$CUSTOM_API_PORT}"
    khs=0
    stats=null
    if summary=$(curl --fail --silent --max-time 3 "http://127.0.0.1:$port/v1/stats") &&
        converted=$(jq -ce --arg version "$CUSTOM_VERSION" '
            select(.algorithm == "tenq" and (.devices|type) == "array")
            | [.devices[] | select(.kind=="gpu")] as $g
            | select(all($g[]; (.hashrate_1m|type)=="number" and .hashrate_1m>=0))
            | select((.uptime_seconds|type)=="number" and (.accepted|type)=="number" and
                     (.rejected|type)=="number" and (.hardware_errors|type)=="number")
            | {
                hs: [$g[].hashrate_1m], hs_units: "hs",
                temp: [$g[].temperature], fan: [$g[].fan], power: [$g[].power],
                bus_numbers: [$g[].pci_bus],
                uptime: .uptime_seconds,
                ar: [.accepted, .rejected, .hardware_errors,
                     ([$g[].hardware_errors | tostring] | join(";"))],
                stale: .stale, algo: .algorithm, ver: $version, upstream_version: .version,
                gpu_names: [$g[].name], gpu_backends: [$g[].backend],
                gpu_states: [$g[].state], gpu_accepted: [$g[].accepted],
                gpu_rejected: [$g[].rejected], gpu_stale: [$g[].stale],
                recent: .recent, tenq_mode: .tenq_mode
            }
        ' <<<"$summary" 2>/dev/null); then
        stats="$converted"
        khs=$(jq -r '((.hs|add)//0)/1000' <<<"$stats")
    fi
}
_trai_stats
unset -f _trai_stats
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    jq -cn --argjson khs "$khs" --argjson stats "$stats" '{khs:$khs, stats:$stats}'
fi
