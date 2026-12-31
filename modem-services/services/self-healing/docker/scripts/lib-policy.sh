#!/bin/bash
# Single typed allowlist. Only these assignments cross the host/container boundary.
# Never evaluate .env as shell code. Never log any raw input line or value on error.
declare -ga SH_KEYS=()
declare -gA SH_LOW=() SH_HIGH=() SH_DEFAULT=()
SH_POLICY_STATUS=unread
SH_POLICY_ERROR=''
SH_POLICY_INPUT=''
sh_schema() {
    local k def lo hi
    while read -r k def lo hi; do
        [[ -n "$k" && "$k" != \#* ]] || continue
        SH_KEYS+=("$k")
        SH_LOW[$k]=$lo; SH_HIGH[$k]=$hi; SH_DEFAULT[$k]=$def
        if [[ "$def" != - && ! -v "$k" ]]; then printf -v "$k" '%s' "$def";fi
    done <<'POLICY'
REBOOT_ENABLED false bool
MIN_HOURS_BETWEEN_REBOOTS 4 1 720
REMOTE_SAFE_MAX_REBOOTS_24H 1 0 24
REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS 30 5 120
REMOTE_SAFE_CRITICAL_CHECKS - names
PROTECTED_CONTAINERS - names
MONITORED_CONTAINERS - csv
ALLOW_PROTECTED_CONTAINER_RESTART false bool
ALLOW_DOCKER_DAEMON_RESTART false bool
ALLOW_NAT_REAPPLY false bool
ALLOW_STOPPED_CONTAINER_START false bool
LEVEL1_MAX_ATTEMPTS 3 1 100
LEVEL1_WINDOW_MINUTES 15 1 1440
L1_NOTIFY_FROM_ATTEMPT 2 1 100
LEVEL2_MAX_ATTEMPTS 2 1 100
LEVEL2_WINDOW_MINUTES 30 1 1440
LEVEL3_WINDOW_MINUTES 30 1 1440
L3_PERSISTENCE_CONFIRMATIONS 3 2 100
L3_MIN_PERSISTENCE_SECONDS 900 60 86400
L3_DOCKER_FAILURE_CONFIRMATIONS 3 2 100
L3_DOCKER_RESTART_COOLDOWN_SECONDS 1800 60 604800
NETWORK_CONNECT_TIMEOUT_SECONDS 10 1 60
NETWORK_REQUEST_TIMEOUT_SECONDS 20 1 90
NETWORK_SLOW_SECONDS 5 1 90
NETWORK_FAILURE_CONFIRMATIONS 3 1 100
NETWORK_SLOW_CONFIRMATIONS 2 1 100
NETWORK_RECOVERY_CONFIRMATIONS 2 1 100
NETWORK_SAMPLE_MAX_AGE_SECONDS 600 30 86400
NETWORK_PROBE_MAX_URLS 4 1 16
NETWORK_FORCE_IPV4 true bool
NETWORK_LOG_ALL_PROBES false bool
REMEDIATION_NETWORK_MAX_AGE_SECONDS 90 15 900
DOCKER_QUERY_TIMEOUT_SECONDS 10 1 60
RESTART_GRACE_SECONDS 90 1 3600
RESTART_COOLDOWN_SECONDS 150 1 86400
SH_REMEDIATION_ENABLED false bool
SH_L4_REBOOT_ENABLED false bool
MAX_CONTAINER_ACTIONS_PER_CYCLE 2 1 32
DOCKER_ACTION_TIMEOUT_SECONDS 45 5 120
CHECK_TIMEOUT_SECONDS 5 1 60
DDNS_PROPAGATION_SECONDS 600 0 86400
SH_TELEGRAM_ENABLED false bool
SH_TELEGRAM_SUMMARY_ENABLED false bool
TELEGRAM_CONNECT_TIMEOUT_SECONDS 5 1 60
TELEGRAM_TIMEOUT_SECONDS 12 1 90
HEARTBEAT_HOUR 8 0 23
SUMMARY_DEBOUNCE_SECONDS 300 0 86400
WWAN_BAND_POLICY off band_policy
WWAN_RPS_MODE unmanaged rps_mode
WWAN_USB_IRQ_CPU unmanaged irq_cpu
CA_PREFERRED_ENABLED false bool
WWAN_BAND_STABLE_SECONDS 240 120 3600
WWAN_BAND_RETRY_SECONDS 3600 1800 86400
WWAN_BAND_SETTLE_SECONDS 180 120 600
WWAN_BAND_RESTORE_GAP_SECONDS 600 300 7200
WWAN_RECOVERY_ENABLED false bool
WWAN_RECONNECT_ENABLED true bool
WWAN_MODEM_RESET_ENABLED true bool
WWAN_USB_REBOOT_ENABLED false bool
WWAN_MM_RESTART_ENABLED true bool
WWAN_MM_REBOOT_ENABLED false bool
WWAN_MIN_SIGNAL 20 0 100
WWAN_FAILURE_SAMPLES 3 2 100
WWAN_SAMPLE_MAX_AGE_SECONDS 90 15 900
WWAN_WATCHDOG_SAMPLES 3 2 100
WWAN_WATCHDOG_MAX_AGE_SECONDS 165 15 900
WWAN_OUTAGE_MIN_SECONDS 180 30 3600
WWAN_GOOD_SAMPLES 2 1 20
WWAN_SAMPLE_MIN_SECONDS 100 5 600
WWAN_SAMPLE_GAP_SECONDS 360 30 3600
WWAN_DIRECT_TIMEOUT_SECONDS 4 1 20
WWAN_RECONNECT_CONFIRMATIONS 2 2 30
WWAN_RECONNECT_COOLDOWN_SECONDS 21600 60 604800
WWAN_RECONNECT_TIMEOUT_SECONDS 38 5 120
WWAN_RESET_WAIT_SECONDS 300 30 7200
WWAN_RESET_CONFIRMATIONS 3 2 30
WWAN_RESET_WINDOW_SECONDS 1800 90 86400
WWAN_RESET_COOLDOWN_SECONDS 86400 60 2592000
WWAN_RESET_TIMEOUT_SECONDS 20 5 90
WWAN_STABILIZE_SECONDS 1200 30 86400
WWAN_PI_BOOT_GRACE_SECONDS 900 60 86400
WWAN_PI_MAX_GAP_SECONDS 300 30 3600
WWAN_USB_CONFIRMATIONS 4 2 60
WWAN_USB_PERSIST_SECONDS 600 60 7200
WWAN_MM_TIMEOUT_SECONDS 4 1 20
WWAN_MM_RESTART_CONFIRMATIONS 3 2 60
WWAN_MM_RESTART_PERSIST_SECONDS 240 30 7200
WWAN_MM_RESTART_COOLDOWN_SECONDS 86400 60 2592000
WWAN_MM_SETTLE_SECONDS 180 30 7200
WWAN_MM_REBOOT_CONFIRMATIONS 4 2 60
WWAN_MM_REBOOT_PERSIST_SECONDS 600 60 7200
WWAN_MM_REBOOT_WINDOW_SECONDS 1800 120 86400
WWAN_USB_VENDOR_ID 1e0e usb
WWAN_USB_PRODUCT_ID 9001 usb
WWAN_USB_PORT 2-1 port
WWAN_USB_HUB_VENDOR_ID 1d6b usb
WWAN_USB_HUB_PRODUCT_ID 0003 usb
WWAN_DATA_INTERFACE wwan0 netdev
WWAN_CONTROL_PORT cdc-wdm0 control
WWAN_MM_PLUGIN simtech plugin
WWAN_DIRECT_PROBES 1.1.1.1:443,8.8.8.8:53 pairs
WWAN_QUERY_TIMEOUT_SECONDS 4 2 15
WWAN_INVENTORY_TIMEOUT_SECONDS 5 2 20
WWAN_ROUTE_TIMEOUT_SECONDS 3 1 10
WWAN_MM_RESTART_TIMEOUT_SECONDS 8 3 30
NETWORK_EGRESS_URLS - urls
SH_NTFY_ENABLED false bool
SH_NTFY_CONNECT_TIMEOUT_SECONDS 5 1 30
SH_NTFY_TIMEOUT_SECONDS 15 1 60
SH_NOTIFY_CONFIRMATIONS 2 1 20
SH_NOTIFY_MAX_GAP_CYCLES 3 2 12
SH_HEARTBEAT_ENABLED false bool
SH_DAEMON_SETTLE_SECONDS 20 5 90
SH_WATCHDOG_DDNS_CONTAINER ddns-updater name
SH_WATCHDOG_TELEGRAM_ENABLED false bool
SH_WATCHDOG_LOG_MAX_LINES 20000 100 1000000
SH_WATCHDOG_LOG_CHECK_EVERY 100 1 10000
SH_WATCHDOG_TELEGRAM_CONNECT_TIMEOUT_SECONDS 5 1 30
SH_WATCHDOG_TELEGRAM_TIMEOUT_SECONDS 6 1 60
SH_HEALTH_INTERVAL_SECONDS 30 10 600
SH_HEALTH_TIMEOUT_SECONDS 5 2 60
SH_HEALTH_RETRIES 2 1 10
SH_HEALTH_START_PERIOD_SECONDS 180 60 3600
POLICY
}
sh_schema
# Read the container environment once. Never source the operator's .env.
SH_REMEDIATION_ENABLED=${PDM_HEAL_ACTIONS:-false}
REMOTE_SAFE_CRITICAL_CHECKS=${REMOTE_SAFE_CRITICAL_CHECKS:-modem-ui}
PROTECTED_CONTAINERS=${PROTECTED_CONTAINERS:-modem-ui}
MONITORED_CONTAINERS=${MONITORED_CONTAINERS:-modem-ui}
NETWORK_EGRESS_URLS=${NETWORK_EGRESS_URLS:-https://api.ipify.org https://ifconfig.me https://icanhazip.com}
sh_snapshot() {
    local k
    for k in "${SH_KEYS[@]}"; do
        [[ "${!k}" != *$'\n'* ]] || return 1
        printf '%s=%s\n' "$k" "${!k}"
    done
}
SH_ENV_SNAPSHOT="$(sh_snapshot)" || return 1
sh_read_policy() {
    printf '%s\n' "$SH_ENV_SNAPSHOT"
}
sh_valid_pairs() {
    local list=$1 pair addr octet first='' a b c d
    local -a pairs
    [[ "$list" =~ ^[0-9.:]+(,[0-9.:]+)+$ ]] || return 1
    IFS=, read -ra pairs <<< "$list"
    (( ${#pairs[@]} >= 2 && ${#pairs[@]} <= 4 )) || return 1
    for pair in "${pairs[@]}"; do
        [[ "$pair" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}:[1-9][0-9]{0,4}$ ]] || return 1
        (( ${pair##*:} <= 65535 )) || return 1
        addr=${pair%:*}
        IFS=. read -r a b c d <<< "$addr"
        for octet in "$a" "$b" "$c" "$d"; do
            [[ "$octet" =~ ^(0|[1-9][0-9]{0,2})$ ]] && ((octet<=255)) || return 1
        done
        (( a>0 && a<224 && a!=127 && a!=10 && !(a==169 && b==254) &&
           !(a==172 && b>=16 && b<=31) && !(a==192 && b==168) && !(a==100 && b>=64 && b<=127) )) || return 1
        [[ " $first " != *" $a.$b.$c "* ]] || return 1
        first="$first $a.$b.$c"
    done
}
sh_valid_urls() {
    local item host names=''
    local -a urls
    [[ "$1" != *$'\t'* && ${#1} -lt 2048 ]] || return 1
    IFS=' ' read -ra urls <<< "$1"
    (( ${#urls[@]} >= 2 && ${#urls[@]} <= 16 )) || return 1
    for item in "${urls[@]}"; do
        [[ "$item" =~ ^https://([a-zA-Z0-9][a-zA-Z0-9-]*\.)+[A-Za-z]{2,63}(/[a-zA-Z0-9_./-]*)?$ ]] || return 1
        host=${item#https://};host=${host%%/*};host=${host,,}
        [[ " $names " != *" $host "* ]] || return 1
        names="$names $host"
    done
}
sh_valid_value() {
    local k=$1 val=$2 lo=${SH_LOW[$1]} hi=${SH_HIGH[$1]}
    case "$lo" in
      irq_cpu) [[ "$val" == unmanaged || "$val" == default || "$val" =~ ^[0-3]$ ]];;
      rps_mode) [[ "$val" == all || "$val" == off || "$val" == unmanaged ]];;
      band_policy) [[ "$val" == off || "$val" == auto || "$val" == prefer_b3_n78 || "$val" == prefer_b7_n78 || "$val" == adaptive ]];;
      usb) [[ "$val" =~ ^[[:xdigit:]]{4}$ ]];;
      port) [[ "$val" == auto || "$val" =~ ^[1-9][0-9]{0,2}-[1-9][0-9]{0,2}(\.[1-9][0-9]{0,2}){0,6}$ ]];;
      control) [[ "$val" =~ ^cdc-wdm[0-9]{1,4}$ ]];;
      netdev) [[ "$val" =~ ^[a-zA-Z][a-zA-Z0-9_-]{0,14}$ && "$val" != lo ]];;
      plugin) [[ "$val" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$ ]];;
      name) [[ "$val" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$ ]];;
      pairs) sh_valid_pairs "$val";;
      urls) sh_valid_urls "$val";;
      bool) [[ "$val" == true || "$val" == false ]];;
      names) [[ "$val" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*([[:blank:],]+[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*$ && ${#val} -le 4096 ]];;
      csv) [[ "$val" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*(,[[:blank:]]*[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*$ && ${#val} -le 4096 ]];;
      *) [[ "$val" =~ ^(0|[1-9][0-9]{0,7})$ ]] && (( val>=lo && val<=hi ));;
    esac
}
sh_parse_policy() {
    local raw=$1 line k val quote
    local -A setting=()
    local rx='^[[:blank:]]*(export[[:blank:]]+)?([A-Z][A-Z_0-9]*)[[:blank:]]*=[[:blank:]]*(.*)$'
    local suffix='^([^#]*)[[:blank:]]+#.*$'
    SH_POLICY_ERROR=format
    while IFS= read -r line;do
        line=${line%$'\r'}
        [[ "$line" =~ $rx ]] || return 1
        k=${BASH_REMATCH[2]};val=${BASH_REMATCH[3]}
        [[ -v "SH_LOW[$k]" ]] || return 1
        SH_POLICY_ERROR="duplicate-$k"
        [[ ! -v "setting[$k]" ]] || return 1
        if [[ "$val" =~ $suffix ]];then val=${BASH_REMATCH[1]};fi
        val="${val%"${val##*[![:blank:]]}"}"
        quote="${val:0:1}"
        if [[ "$quote" == '"' || "$quote" == "'" ]]; then
            [[ "${val: -1}" == "$quote" && ${#val} -ge 2 ]] || { SH_POLICY_ERROR="quote-$k";return 1; }
            val=${val:1:${#val}-2}
        fi
        SH_POLICY_ERROR="invalid-$k"
        sh_valid_value "$k" "$val" || return 1
        if [[ "${SH_LOW[$k]}" == usb ]];then val=${val,,};fi
        setting[$k]=$val
    done <<< "$raw"
    for k in "${SH_KEYS[@]}";do
        [[ -v "setting[$k]" ]] || { SH_POLICY_ERROR="missing-$k";return 1; }
    done
    SH_POLICY_ERROR=usb-identita
    [[ "${setting[WWAN_USB_VENDOR_ID]}" != "${setting[WWAN_USB_HUB_VENDOR_ID]}" ]] || return 1
    SH_POLICY_ERROR=ntfy-timeout
    (( setting[SH_NTFY_CONNECT_TIMEOUT_SECONDS]<=setting[SH_NTFY_TIMEOUT_SECONDS] )) || return 1
    SH_POLICY_ERROR=watchdog-timeout
    (( setting[SH_WATCHDOG_TELEGRAM_CONNECT_TIMEOUT_SECONDS]<=setting[SH_WATCHDOG_TELEGRAM_TIMEOUT_SECONDS] )) || return 1
    SH_POLICY_ERROR=health-timeout
    (( setting[SH_HEALTH_INTERVAL_SECONDS]>setting[SH_HEALTH_TIMEOUT_SECONDS] )) || return 1
    SH_POLICY_ERROR=network-timeouts
    (( setting[NETWORK_CONNECT_TIMEOUT_SECONDS]<=setting[NETWORK_REQUEST_TIMEOUT_SECONDS] )) || return 1
    SH_POLICY_ERROR=notification-timeouts
    (( setting[TELEGRAM_CONNECT_TIMEOUT_SECONDS]<=setting[TELEGRAM_TIMEOUT_SECONDS] )) || return 1
    SH_POLICY_ERROR=notice-vs-sample-age
    (( setting[REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS]<setting[REMEDIATION_NETWORK_MAX_AGE_SECONDS] )) || return 1
    SH_POLICY_ERROR=wwan-sampling
    local interval="${ORCHESTRATOR_INTERVAL:-120}" spacing
    [[ "$interval" =~ ^[1-9][0-9]{0,5}$ ]] || return 1
    spacing=$(( (setting[WWAN_SAMPLE_MIN_SECONDS]+interval-1)/interval*interval ))
    (( setting[WWAN_SAMPLE_GAP_SECONDS]>spacing && setting[WWAN_PI_MAX_GAP_SECONDS]>spacing )) || return 1
    SH_POLICY_ERROR=reset-window
    (( setting[WWAN_RESET_WINDOW_SECONDS] > setting[WWAN_RESET_WAIT_SECONDS]+(setting[WWAN_RESET_CONFIRMATIONS]-1)*spacing )) || return 1
    SH_POLICY_ERROR=mm-window
    local mm_time=$(((setting[WWAN_MM_REBOOT_CONFIRMATIONS]-1)*spacing))
    if (( setting[WWAN_MM_REBOOT_PERSIST_SECONDS]>mm_time ));then mm_time=${setting[WWAN_MM_REBOOT_PERSIST_SECONDS]};fi
    (( setting[WWAN_MM_REBOOT_WINDOW_SECONDS] > setting[WWAN_MM_SETTLE_SECONDS]+mm_time+setting[REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS] )) || return 1
    # Commit only after validating the complete snapshot.
    for k in "${SH_KEYS[@]}";do
        printf -v "$k" '%s' "${setting[$k]}"
        SH_CONFIG_ORIGINS[$k]=modem-services.env
    done
    TELEGRAM_ENABLED=$SH_TELEGRAM_ENABLED
    TELEGRAM_SUMMARY_ENABLED=$SH_TELEGRAM_SUMMARY_ENABLED
    SH_POLICY_INPUT=$raw
    SH_POLICY_STATUS=ok
    SH_POLICY_ERROR=''
}
sh_load_policy() {
    local raw
    SH_POLICY_ERROR=read
    if raw="$(sh_read_policy)" && sh_parse_policy "$raw"; then return 0;fi
    SH_POLICY_STATUS=invalid
    SH_POLICY_INPUT=''
    SH_REMEDIATION_ENABLED=false; REBOOT_ENABLED=false; WWAN_RECOVERY_ENABLED=false
    SH_CONFIG_ORIGINS[REBOOT_ENABLED]=invalid-env
    return 1
}
sh_can_act() {
    if [[ -n "${PDM_CATALOG:-}" ]]; then
        [[ -n "${DYNAMIC_TMP:-}" ]] && cmp -s "$PDM_CATALOG/services.env" "$DYNAMIC_TMP/services.env" || return 1
    fi
    local current
    [[ "${SH_REMEDIATION_ENABLED:-false}" == true && "${SH_POLICY_STATUS:-}" == ok &&
       "${SH_DIAGNOSTIC:-true}" == false && "${DRY_RUN:-true}" == false && "${CHECK_ONLY:-true}" == false ]] || return 1
    if ! current="$(sh_read_policy)" || [[ "$current" != "$SH_POLICY_INPUT" ]]; then
        log WARN 'Configurazione .env cambiata o non leggibile. Azione sospesa fino al prossimo ciclo.'
        return 1
    fi
}
sh_policy_report() {
    local k
    printf 'POLICY_STATUS=%s\nPOLICY_ERROR=%s\n' "$SH_POLICY_STATUS" "$SH_POLICY_ERROR"
    for k in "${SH_KEYS[@]}";do
        # The remaining keys are already listed by print_effective_configuration.
        case "$k" in
          REBOOT_ENABLED|MIN_HOURS_BETWEEN_REBOOTS|REMOTE_SAFE_MAX_REBOOTS_24H|REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS|REMOTE_SAFE_CRITICAL_CHECKS|PROTECTED_CONTAINERS|ALLOW_PROTECTED_CONTAINER_RESTART|ALLOW_DOCKER_DAEMON_RESTART|ALLOW_NAT_REAPPLY|ALLOW_STOPPED_CONTAINER_START|NETWORK_CONNECT_TIMEOUT_SECONDS|NETWORK_REQUEST_TIMEOUT_SECONDS|NETWORK_SLOW_SECONDS|NETWORK_FAILURE_CONFIRMATIONS|NETWORK_SLOW_CONFIRMATIONS|NETWORK_RECOVERY_CONFIRMATIONS|NETWORK_SAMPLE_MAX_AGE_SECONDS|NETWORK_PROBE_MAX_URLS|NETWORK_FORCE_IPV4|NETWORK_LOG_ALL_PROBES|DOCKER_QUERY_TIMEOUT_SECONDS|RESTART_GRACE_SECONDS) continue;;
        esac
        printf '%s=%s\n' "$k" "${!k:-}"
    done
}
