#!/usr/bin/env bash
# HiveOS sources this file. Keep its working directory, traps and umask intact.
athosolo_config() (
    local tmp='' mode_tmp='' address="${CUSTOM_TEMPLATE:-}" options="${CUSTOM_USER_CONFIG:-}"
    local rpc='127.0.0.1:9010' mode=''
    local rig_pattern='^--vm --rig (auto|[1-9][0-9]?|1[0-9]{2}|2[0-4][0-9]|25[0-5])$'
    export LC_ALL=C
    umask 077
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || return 1

    # A rejected flight sheet must not leave the previous payout or mode in place.
    trap '
        rc=$?
        if ((rc != 0)); then rm -f -- wallet.txt vm-mode; fi
        if [[ -n $tmp ]]; then rm -f -- "$tmp"; fi
        if [[ -n $mode_tmp ]]; then rm -f -- "$mode_tmp"; fi
    ' EXIT
    if [[ ! $address =~ ^A[23456789ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz]{52}$ ]]; then
        printf '%s\n' 'ATHO : adresse mainnet invalide. Utiliser %WAL% seul, sans le nom du rig.' >&2
        return 1
    fi
    if [[ $options == '--vm' ]]; then
        mode='vm'
    elif [[ $options =~ $rig_pattern ]]; then
        mode="vm ${BASH_REMATCH[1]}"
    elif [[ -n $options ]]; then
        printf '%s\n' 'ATHO : laisser les arguments vides, saisir --vm, --vm --rig auto ou --vm --rig N (N de 1 à 255).' >&2
        return 1
    fi
    if [[ -n $mode ]]; then rpc='127.0.0.1:19010'; fi
    if [[ ${CUSTOM_URL:-} != "$rpc" ]]; then
        printf 'ATHO : le mode choisi exige le RPC %s.\n' "$rpc" >&2
        return 1
    fi

    tmp=$(mktemp .wallet.XXXXXXXX) || return 1
    printf '%s\n' "$address" > "$tmp" || return 1
    # Publish wallet.txt last. No previous payout may be used in a new mode.
    if [[ -n $mode ]]; then
        mode_tmp=$(mktemp .vm-mode.XXXXXXXX) || return 1
        printf '%s\n' "$mode" > "$mode_tmp" || return 1
        if [[ ! -f vm-mode || -L vm-mode ]] || ! cmp -s -- "$mode_tmp" vm-mode; then
            rm -f -- wallet.txt || return 1
        fi
        mv -fT -- "$mode_tmp" vm-mode || return 1
    elif [[ -e vm-mode || -L vm-mode ]]; then
        rm -f -- wallet.txt vm-mode || return 1
    fi
    mv -fT -- "$tmp" wallet.txt
)
athosolo_config
