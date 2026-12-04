#!/bin/bash
# ethminer-compatible JSON RPC; do not invent statistics on API failure.
khs=0
stats=null
if raw=$(printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"miner_getstat1","params":[]}' | timeout 3 nc 127.0.0.1 3333 2>/dev/null | head -n1); then
  if jq -e '.result | type=="array" and length>=4' <<< "$raw" >/dev/null 2>&1; then
    khs=$(jq -r '.result[2]|split(";")[0]|tonumber' <<< "$raw") || khs=0
    stats=$(jq -c '{hs:(.result[3]|split(";")|map(tonumber? // 0)),hs_units:"khs",uptime:((.result[1]|tonumber)*60),ver:.result[0],ar:(.result[2]|split(";")|.[1:3]|map(tonumber)),algo:"emberpow"}' <<< "$raw") || stats=null
  fi
fi
