#!/bin/bash
# Confirm concurrent failure of different service families before considering L4.
# A single critical incident remains eligible for local recovery and an alert.
host_family() {
    case "$1" in
      caddy-http|porta-443) echo proxy ;;
      netbird-*) echo netbird ;;
      access-port) echo access ;;
      eth-server) echo ethernet ;;
      ddns-updater) echo ddns ;;
      *) return 1 ;;
    esac
}
host_streaks() {
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    local now boot key member failure uncertain file previous first last count window
    now="$(date +%s)" || return 1
    read -r boot < /proc/sys/kernel/random/boot_id || return 1
    window=$((2*${ORCHESTRATOR_INTERVAL:-120}+15))
    for key in "${INCIDENT_ORDER[@]}"; do
        file="$STATE_DIR/host-streak.$key"
        if ! is_critical_check "$key" || ! host_family "$key" >/dev/null; then
            [[ ! -e "$file" ]] || rm -f -- "$file" || return 1
            continue
        fi
        failure=0; uncertain=0
        for member in ${INCIDENT_MEMBERS[$key]}; do
            case "${CHECK_RESULTS[$member]:-2}" in
                0) ;; 1) failure=1 ;; *) uncertain=1 ;;
            esac
        done
        if (( ! failure || uncertain )); then
            rm -f -- "$file" "$STATE_DIR/host-wait.$key" || return 1
            continue
        fi
        previous=''; first=0; last=0; count=0
        if [[ -r "$file" ]]; then read -r previous first last count < "$file" || return 1;fi
        if [[ "$previous" != "$boot" || ! "$first" =~ ^[1-9][0-9]{9}$ || ! "$last" =~ ^[1-9][0-9]{9}$ || ! "$count" =~ ^[1-9][0-9]{0,6}$ ]] ||
           (( now<last || last<first || now-last>window ));then
            first=$now; count=0
        fi
        state_write "$file" "$boot $first $now $((count+1))" || return 1
    done
    HOST_RUN_BOOT=$boot; HOST_RUN_STAMP=$now
}
host_persistent() {
    local key=$1 prev first last count level now
    [[ -n "${HOST_RUN_BOOT:-}" && -n "${HOST_RUN_STAMP:-}" ]] || return 1
    [[ -r "$STATE_DIR/host-streak.$key" ]] || return 1
    read -r prev first last count < "$STATE_DIR/host-streak.$key" || return 1
    [[ "$prev" == "$HOST_RUN_BOOT" && "$last" == "$HOST_RUN_STAMP" ]] || return 1
    [[ "$first" =~ ^[1-9][0-9]{9}$ && "$count" =~ ^[1-9][0-9]{0,6}$ ]] || return 1
    level="$(get_current_level "$key")" || return 1
    [[ "$level" == 3 || "$level" == 4 ]] || return 1
    now="$(date +%s)" || return 1
    (( now>=last && now-last<=REMEDIATION_NETWORK_MAX_AGE_SECONDS && last-first>=L3_MIN_PERSISTENCE_SECONDS && count>=L3_PERSISTENCE_CONFIRMATIONS ))
}
host_confirm_incident() {
    local k=$1 m fail=0 rc
    for m in ${INCIDENT_MEMBERS[$k]};do
        rc=0
        run_check "${CHECK_TYPES[$m]}" "${CHECK_TARGETS[$m]}" "${CHECK_EXTRAS[$m]}" || rc=$?
        case "$rc" in 0) ;; 1) fail=1 ;; *) return 1;; esac
    done
    (( fail == 1 ))
}
host_quorum() {
    local key=$1 verify=${2:-false} family other otherfamily
    [[ "${HOST_REBOOT_ATTEMPTED:-false}" != true ]] || return 1
    family="$(host_family "$key")" || return 1
    host_persistent "$key" || return 1
    for other in "${INCIDENT_ORDER[@]}"; do
        [[ "$other" != "$key" ]] || continue
        is_critical_check "$other" || continue
        otherfamily="$(host_family "$other")" || continue
        [[ "$family" != "$otherfamily" ]] || continue
        # A pair of application-only failures is insufficient.
        case "$family,$otherfamily" in
          proxy,*|ethernet,*|access,*|*,proxy|*,ethernet|*,access) ;;
          *) continue ;;
        esac
        host_persistent "$other" || continue
        if [[ "$verify" == true ]]; then
            host_confirm_incident "$other" || continue
            host_confirm_incident "$key" || return 1
            host_persistent "$key" && host_persistent "$other" || return 1
        fi
        return 0
    done
    return 1
}
host_hold() {
    local key=$1 msg="Guasto persistente senza conferma indipendente. Riavvio host sospeso. Verificare il servizio."
    if [[ ! -f "$STATE_DIR/host-wait.$key" ]]; then
        log WARN "[L3] $key: $msg"
        if notify critical "$key" "$msg"; then state_write "$STATE_DIR/host-wait.$key" 1; fi
    fi
    return 0
}
