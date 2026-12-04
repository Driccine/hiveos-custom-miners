#!/bin/bash
pool="${CUSTOM_URL:-pool.nember.org:6364}"
pool="${pool#stratum+tcp://}"
wallet="${CUSTOM_TEMPLATE:-}"
if [[ ! "$wallet" =~ ^N[1-9A-HJ-NP-Za-km-z]+(\.[A-Za-z0-9_-]+)?$ ]]; then echo "Invalid NEMB wallet template" >&2; return 1; fi
if [[ ! "$pool" =~ ^[A-Za-z0-9.-]+:[0-9]+$ ]]; then echo "Invalid pool" >&2; return 1; fi
jq -n --arg uri "stratum+tcp://$wallet@$pool" --arg extra "${CUSTOM_USER_CONFIG:-}" '{uri:$uri,extra:$extra}' > "$CUSTOM_CONFIG_FILENAME"
