#!/bin/bash
khs=0
stats=null
z0_stats() {
 local d result
 d=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 0
 if result=$(python3 "$d/hiveos.py" stats "${CUSTOM_LOG_BASENAME:-/var/log/miner/z0-miner/z0-miner}.log"); then
   read -r khs stats <<< "$result"
 fi
}
z0_stats
