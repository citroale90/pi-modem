#!/bin/bash
# Called only from the orchestrator's locked cycle, in a subshell.
# No polling daemon, no host reboot, no profile edits. All clocks in seconds.
wwan_now() { date +%s; }
wwan_boot() { cat /proc/sys/kernel/random/boot_id; }
wwan_paused() { [[ "$WWAN_USB_PORT" == auto || "$SH_REMEDIATION_ENABLED" != true || ( "$WWAN_RECOVERY_ENABLED" != true && "${PDM_BAND_ONLY:-false}" != true ) || -e "$CONFIG_DIR/wwan-recovery.pause" || -e "$STATE_DIR/wwan-recovery.pause" ]]; }
wwan_host() {
    local seconds=$1
    shift
    run_on_host /usr/bin/timeout -k 2 "$seconds" /usr/bin/env LC_ALL=C "$@" 2>/dev/null
}
wwan_key() {
    awk -F '[[:space:]]+:[[:space:]]+' -v key="$1" '$1==key { print $2; exit }'
}
# The filesystem root and the commands below are not configuration options.
wwan_sys_root() { printf '/sys\n'; }
wwan_ident() {
    printf '%s\n' "$WWAN_USB_PORT:$WWAN_USB_VENDOR_ID:$WWAN_USB_PRODUCT_ID:$WWAN_USB_HUB_VENDOR_ID:$WWAN_USB_HUB_PRODUCT_ID:$WWAN_DATA_INTERFACE:$WWAN_CONTROL_PORT:$WWAN_MM_PLUGIN"
}
wwan_identity_changed() {
    local previous=''
    [[ -r "$1" ]] && read -r previous < "$1" || true
    [[ "$previous" != "$(wwan_ident)" ]]
}
wwan_root_ok() {
    local sys=$1 bus=${WWAN_USB_PORT%%-*} hub v p
    hub="$sys/bus/usb/devices/usb$bus"
    [[ -r "$hub/idVendor" && -r "$hub/idProduct" ]] || return 1
    read -r v < "$hub/idVendor" && read -r p < "$hub/idProduct" || return 1
    [[ "${v,,}:${p,,}" == "$WWAN_USB_HUB_VENDOR_ID:$WWAN_USB_HUB_PRODUCT_ID" ]]
}
wwan_device_ok() {
    local sys=$1 node v p
    node="$sys/bus/usb/devices/$WWAN_USB_PORT"
    wwan_root_ok "$sys" && [[ -r "$node/idVendor" && -r "$node/idProduct" ]] || return 1
    read -r v < "$node/idVendor" && read -r p < "$node/idProduct" || return 1
    [[ "${v,,}:${p,,}" == "$WWAN_USB_VENDOR_ID:$WWAN_USB_PRODUCT_ID" ]]
}
wwan_links_ok() {
    local sys parent target path
    sys="$(wwan_sys_root)" && wwan_device_ok "$sys" || return 1
    parent="$(readlink -f "$sys/bus/usb/devices/$WWAN_USB_PORT")" || return 1
    for path in "$sys/class/net/$WWAN_DATA_INTERFACE/device" "$sys/class/usbmisc/$WWAN_CONTROL_PORT/device"; do
        [[ -d "$path" ]] || return 1
        target="$(readlink -f "$path")" || return 1
        [[ "$target" == "$parent/$WWAN_USB_PORT:"* ]] || return 1
    done
}
# In modalità auto entrambi i collegamenti sysfs devono indicare lo stesso
# dispositivo. Il numero del bus e il percorso fisico possono cambiare.
wwan_find_port() {
    local sys net ctl parent path dev vendor product count=0 candidate=''
    sys="$(wwan_sys_root)" || return 1
    net="$sys/class/net/$WWAN_DATA_INTERFACE"
    ctl="$sys/class/usbmisc/$WWAN_CONTROL_PORT"
    if [[ -d "$net/device" && -d "$ctl/device" ]]; then
        path="$(readlink -f "$net/device")" || return 1
        parent=${path%/*}
        candidate=${parent##*/}
        [[ "$candidate" != auto ]] && sh_valid_value WWAN_USB_PORT "$candidate" || return 1
        [[ "$(readlink -f "$sys/bus/usb/devices/$candidate")" == "$parent" ]] || return 1
        # La verifica delle interfacce controlla anche modulo e hub radice.
        local WWAN_USB_PORT="$candidate"
        wwan_links_ok || return 1
        # Due moduli con lo stesso VID/PID rendono ambiguo il rilevamento.
        for dev in "$sys"/bus/usb/devices/[0-9]*-*; do
            [[ -f "$dev/idVendor" && -f "$dev/idProduct" ]] || continue
            read -r vendor < "$dev/idVendor" && read -r product < "$dev/idProduct" || return 1
            if [[ "${vendor,,}:${product,,}" == "$WWAN_USB_VENDOR_ID:$WWAN_USB_PRODUCT_ID" ]]; then
                count=$((count+1))
            fi
        done
        (( count == 1 )) || return 1
        printf '%s\n' "$candidate"
        return 0
    fi
    # Durante una riconfigurazione parziale sospendi le azioni. Se entrambe
    # le interfacce spariscono, considera solo un'identità già confermata
    # in questo avvio. rescue_usb verifica poi hub, altre interfacce e lsusb.
    [[ ! -e "$net" && ! -L "$net" && ! -e "$ctl" && ! -L "$ctl" ]] || return 1
    local tag boot profile rest saved identity file="$STATE_DIR/wwan-recovery.v1"
    [[ -r "$file" && -r "$file.identity" ]] || return 1
    read -r tag saved profile rest < "$file" || return 1
    boot="$(wwan_boot)" || return 1
    [[ "$tag" == v1 && "$saved" == "$boot" && "$profile" =~ ^[0-9a-f-]{36}$ ]] || return 1
    read -r identity < "$file.identity" || return 1
    candidate=${identity%%:*}
    [[ "$candidate" != auto ]] && sh_valid_value WWAN_USB_PORT "$candidate" || return 1
    local WWAN_USB_PORT="$candidate"
    [[ "$identity" == "$(wwan_ident)" ]] && wwan_root_ok "$sys" || return 1
    [[ ! -e "$sys/bus/usb/devices/$candidate" && ! -L "$sys/bus/usb/devices/$candidate" ]] || return 1
    printf '%s\n' "$candidate"
}
# Risolve una volta per ciclo, prima dei due controlli. Non scrive nel .env.
wwan_select_port() {
    local selected
    [[ "$WWAN_USB_PORT" == auto ]] || return 0
    selected="$(wwan_find_port)" || return 1
    [[ -n "$selected" && "$selected" != auto ]] || return 1
    WWAN_USB_PORT="$selected"
}
wwan_snapshot() {
    wwan_links_ok || return 1
    local inventory info voice gsm nm state reason managed iface auto tech reg power lock signal recent
    local typ implicit dev extra
    inventory="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/mmcli -L -K)" || return 1
    [[ "$(wwan_key modem-list.length <<<"$inventory")" == 1 ]] || return 1
    w_path="$(wwan_key 'modem-list.value[1]' <<<"$inventory")"
    [[ "$w_path" =~ ^/org/freedesktop/ModemManager1/Modem/[0-9]+$ ]] || return 1
    info="$(wwan_host "$WWAN_INVENTORY_TIMEOUT_SECONDS" /usr/bin/mmcli -m "$w_path" -K)" || return 1
    [[ "$(wwan_key modem.generic.plugin <<<"$info")" == "$WWAN_MM_PLUGIN" ]] || return 1
    [[ "$(wwan_key modem.generic.primary-port <<<"$info")" == "$WWAN_CONTROL_PORT" ]] || return 1
    awk -v dev="$WWAN_DATA_INTERFACE" -F '[[:space:]]+:[[:space:]]+' '$1 ~ /^modem\.generic\.ports\.value\[[0-9]+\]$/ && $2==dev" (net)" {ok=1} END{exit !ok}' <<<"$info" || return 1
    tech="$(wwan_key modem.generic.state <<<"$info")"
    reg="$(wwan_key modem.3gpp.registration-state <<<"$info")"
    power="$(wwan_key modem.generic.power-state <<<"$info")"
    lock="$(wwan_key modem.generic.unlock-required <<<"$info")"
    signal="$(wwan_key modem.generic.signal-quality.value <<<"$info")"
    recent="$(wwan_key modem.generic.signal-quality.recent <<<"$info")"
    [[ "$power" == on && ( "$lock" == none || "$lock" == sim-pin2 || "$lock" == -- ) ]] || return 1
    [[ "$reg" == home || "$reg" == roaming ]] || return 1
    [[ "$tech" == connected || "$tech" == registered ]] || return 1
    [[ "$signal" =~ ^[0-9]{1,3}$ ]] && (( 10#$signal >= WWAN_MIN_SIGNAL && 10#$signal <= 100 )) || return 1
    # Solo la preferenza di banda su linea già sana può usare una misura
    # QMI sincrona. Riconnessione, reset e riavvio mantengono la regola MM.
    if [[ "$recent" != yes ]]; then
        [[ "$recent" == no && "${1:-}" == band-preference && "$tech" == connected ]] &&
            declare -F band_live_lte >/dev/null && band_live_lte || return 1
    fi
    voice="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/mmcli -m "$w_path" --voice-list-calls -K)" || return 1
    [[ "${voice//[[:space:]]/}" == modem.voice.call:0 ]] || return 1
    [[ "$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli radio wwan)" == enabled ]] || return 1
    gsm="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli -t --escape no -f TYPE,AUTOCONNECT,DEVICE,UUID connection show)" || return 1
    gsm="$(awk -F: '$1=="gsm"' <<<"$gsm")"
    [[ -n "$gsm" && "$gsm" != *$'\n'* ]] || return 1
    IFS=: read -r typ implicit dev w_uuid extra <<<"$gsm"
    [[ "$typ" == gsm && "$implicit" == yes && -z "$extra" ]] || return 1
    [[ "$w_uuid" =~ ^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$ ]] || return 1
    nm="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli -g GENERAL.STATE,GENERAL.REASON,GENERAL.NM-MANAGED,GENERAL.IP-IFACE,GENERAL.AUTOCONNECT device show "$WWAN_CONTROL_PORT")" || return 1
    { read -r state; read -r reason; read -r managed; read -r iface; read -r auto; } <<<"$nm" || return 1
    [[ "$managed" == yes && "$auto" == yes && "$reason" != *[Uu]ser* && "$reason" != *[Ss]leep* ]] || return 1
    case "${state%% *}" in
        100) [[ "$iface" == "$WWAN_DATA_INTERFACE" && "$dev" == "$WWAN_CONTROL_PORT" ]] || return 1
             if [[ "$tech" == connected ]]; then w_mode=online; else w_mode=incoherent; fi ;;
        30|120) [[ -z "$dev" || "$dev" == -- ]] || return 1
             [[ "$tech" == registered ]] || return 1
             w_mode=detached ;;
        *) return 1 ;;
    esac
}
wwan_counts() {
    read -r w_rx < "/sys/class/net/$WWAN_DATA_INTERFACE"/statistics/rx_packets || return 1
    read -r w_tx < "/sys/class/net/$WWAN_DATA_INTERFACE"/statistics/tx_packets || return 1
    [[ "$w_rx" =~ ^[0-9]{1,18}$ && "$w_tx" =~ ^[0-9]{1,18}$ ]]
}
wwan_failed_twice() {
    local line stamp=0 state='' fails=0 since=0 now
    now="$(wwan_now)"
    [[ "${NETWORK_STATE:-}" == UNREACHABLE && "${NETWORK_SAMPLE:-}" == FAILED ]] || return 1
    [[ "${NETWORK_FAILURE_COUNT:-}" =~ ^[0-9]{1,9}$ && "${NETWORK_OBSERVED_AT:-}" =~ ^[0-9]{10}$ ]] || return 1
    (( NETWORK_FAILURE_COUNT >= WWAN_FAILURE_SAMPLES && now >= NETWORK_OBSERVED_AT && now-NETWORK_OBSERVED_AT <= WWAN_SAMPLE_MAX_AGE_SECONDS )) || return 1
    [[ -r "$STATE_DIR/watchdog.state" ]] || return 1
    while IFS= read -r line; do
        case "$line" in
            observed_at=*) stamp="${line#*=}" ;;
            network_state=*) state="${line#*=}" ;;
            network_fail_samples=*) fails="${line#*=}" ;;
            network_started_ts=*) since="${line#*=}" ;;
        esac
    done < "$STATE_DIR/watchdog.state"
    [[ "$state" == DEGRADED && "$stamp" =~ ^[0-9]{10}$ && "$since" =~ ^[0-9]{10}$ && "$fails" =~ ^[0-9]{1,9}$ ]] || return 1
    (( now >= stamp && now-stamp <= WWAN_WATCHDOG_MAX_AGE_SECONDS && stamp >= since && now-since >= WWAN_OUTAGE_MIN_SECONDS && fails >= WWAN_WATCHDOG_SAMPLES ))
}
wwan_no_connectivity() {
    local routes pair rc addr
    routes="$(ip -4 route show default)" || return 1
    if [[ -z "$routes" ]]; then
        w_mode=no_route
        return 0
    fi
    [[ "$routes" != *$'\n'* && " $routes " == *" dev $WWAN_DATA_INTERFACE "* ]] || return 1
    local -a wwan_endpoints
    IFS=, read -ra wwan_endpoints <<< "$WWAN_DIRECT_PROBES"
    for pair in "${wwan_endpoints[@]}"; do
        addr="${pair%:*}"
        [[ " $(ip -4 route get "$addr" 2>/dev/null) " == *" dev $WWAN_DATA_INTERFACE "* ]] || return 1
        if timeout -k 1 "$WWAN_DIRECT_TIMEOUT_SECONDS" /bin/bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "$addr" "${pair#*:}" 2>/dev/null; then
            return 1
        else
            rc=$?
            case "$rc" in 1|124|143) ;; *) return 1;; esac
        fi
    done
    return 0
}
wwan_save() {
    state_write "$w_file" "v1 $boot $profile $phase $first $last $rx $tx $hits $soft $hard $good $mode" || return 1
}
wwan_clear() {
    first=0; last=0; rx=0; tx=0; hits=0; mode=none
}
wwan_hold() {
    if (( hits != 0 || good != 0 )); then
        if (( hits != 0 )); then log INFO "[5G] Conferme interrotte: $1"; fi
        wwan_clear; good=0; wwan_save || return 1
    fi
    return 0
}
wwan_sync() { sync -f "$w_file"; }
wwan_command() {
    case "$1" in
        reconnect) wwan_host "$((WWAN_RECONNECT_TIMEOUT_SECONDS+5))" /usr/bin/nmcli --wait "$WWAN_RECONNECT_TIMEOUT_SECONDS" connection up uuid "$w_uuid" ifname "$WWAN_CONTROL_PORT" ;;
        reset) wwan_host "$((WWAN_RESET_TIMEOUT_SECONDS+5))" /usr/bin/mmcli --timeout="$WWAN_RESET_TIMEOUT_SECONDS" -m "$w_path" --reset ;;
        *) return 2 ;;
    esac
}
wwan_cycle() {
    [[ "${SH_DIAGNOSTIC:-true}" == false && "${DRY_RUN:-true}" == false && "${CHECK_ONLY:-true}" == false ]] || return 0
    local w_file="$STATE_DIR/wwan-recovery.v1" boot version savedboot now extra n
    local phase=idle profile=- first=0 last=0 rx=0 tx=0 hits=0 soft=0 hard=0 good=0 mode=none
    local w_path='' w_uuid='' w_mode=none w_rx=0 w_tx=0 action='' oldpath oldmode baseline
    boot="$(wwan_boot)" || return 1
    now="$(wwan_now)" || return 1
    [[ "$boot" =~ ^[a-f0-9-]{36}$ && "$now" =~ ^[0-9]{10}$ ]] || return 1
    if [[ -e "$w_file" ]]; then
        read -r version savedboot profile phase first last rx tx hits soft hard good mode extra < "$w_file" || return 1
        [[ "$version" == v1 && -z "$extra" && "$savedboot" =~ ^[a-f0-9-]{36}$ ]] || return 1
        [[ "$phase" == idle || "$phase" == reconnect || "$phase" == reset ]] || return 1
        [[ "$profile" == - || "$profile" =~ ^[a-f0-9-]{36}$ ]] || return 1
        for n in "$first" "$last" "$rx" "$tx" "$hits" "$soft" "$hard" "$good"; do
            [[ "$n" =~ ^(0|[1-9][0-9]{0,17})$ ]] || return 1
        done
        (( now >= soft && now >= hard && now >= last && last >= first && good <= 20 && hits <= 100 )) || return 1
        if [[ "$savedboot" != "$boot" ]]; then
            profile=-; phase=idle; good=0; wwan_clear; wwan_save || return 1
        fi
    fi
    if wwan_paused; then wwan_hold manutenzione; return; fi
    if wwan_identity_changed "$w_file.identity"; then
        # A new identity cannot inherit samples, UUID or a pending reset.
        # soft and hard retain the cooldown even across configuration changes.
        profile=-; phase=idle; good=0; wwan_clear
        wwan_save && state_write "$w_file.identity" "$(wwan_ident)" || return 1
        log INFO '[5G] Identità da confermare con linea e collegamenti USB attivi'
    fi
    if [[ "${NETWORK_STATE:-}" == OK && "${NETWORK_SAMPLE:-}" == OK ]]; then
        if [[ "$phase" == idle && "$profile" != - && "$hits" == 0 && "$good" == "$WWAN_GOOD_SAMPLES" ]]; then return 0; fi
        if ! wwan_snapshot || [[ "$w_mode" != online ]]; then wwan_hold 'profilo non pronto'; return; fi
        if [[ "$profile" != "$w_uuid" ]]; then profile="$w_uuid"; good=0; fi
        wwan_clear; good=$((good+1))
        if (( good >= WWAN_GOOD_SAMPLES )); then
            if [[ "$phase" != idle ]]; then log INFO "[5G] Ripristino confermato dopo $phase"; fi
            phase=idle; good=$WWAN_GOOD_SAMPLES
        fi
        wwan_save
        return
    fi
    if [[ "$profile" == - || "$phase" == reset ]]; then wwan_hold 'in attesa di ripristino'; return; fi
    if [[ "$WWAN_RECONNECT_ENABLED" != true || ( "$phase" == reconnect && "$WWAN_MODEM_RESET_ENABLED" != true ) ]];then
        wwan_hold 'azione disabilitata da .env';return
    fi
    if ! wwan_failed_twice; then wwan_hold 'assenza di doppia conferma'; return; fi
    if [[ "$phase" == idle ]] && (( (soft>0 && now-soft<WWAN_RECONNECT_COOLDOWN_SECONDS) || (hard>0 && now-hard<WWAN_RECONNECT_COOLDOWN_SECONDS) )); then wwan_hold 'intervallo minimo'; return; fi
    if [[ "$phase" == reconnect ]] && (( soft==0 || now-soft<WWAN_RESET_WAIT_SECONDS || now-soft>WWAN_RESET_WINDOW_SECONDS || (hard>0 && now-hard<WWAN_RESET_COOLDOWN_SECONDS) )); then wwan_hold 'attesa dopo riconnessione o limite giornaliero'; return; fi
    if ! wwan_snapshot || [[ "$w_uuid" != "$profile" ]]; then wwan_hold 'modulo, copertura, chiamata o profilo'; return; fi
    if ! wwan_counts; then wwan_hold 'contatori indisponibili'; return; fi
    baseline=$w_rx
    if ! wwan_no_connectivity || ! wwan_counts || (( baseline != w_rx )); then wwan_hold 'traffico o connessione rilevati'; return; fi
    good=0
    if (( hits == 0 || now-last>WWAN_SAMPLE_GAP_SECONDS )) || [[ "$mode" != "$w_mode" ]]; then
        hits=1; first=$now
    elif (( rx != w_rx || tx > w_tx )) || { [[ "$w_mode" != no_route ]] && (( tx == w_tx )); }; then
        wwan_hold 'traffico ricevuto o contatori cambiati'; return
    elif (( now-last<WWAN_SAMPLE_MIN_SECONDS )); then
        return 0
    else
        hits=$((hits+1))
    fi
    mode=$w_mode; rx=$w_rx; tx=$w_tx; last=$now
    if [[ "$phase" == idle ]] && (( hits>=WWAN_RECONNECT_CONFIRMATIONS && now-first>=(WWAN_RECONNECT_CONFIRMATIONS-1)*WWAN_SAMPLE_MIN_SECONDS )); then action=reconnect
    elif [[ "$phase" == reconnect ]] && (( hits>=WWAN_RESET_CONFIRMATIONS && now-first>=(WWAN_RESET_CONFIRMATIONS-1)*WWAN_SAMPLE_MIN_SECONDS )); then action=reset
    else
        wwan_save || return 1
        log WARN "[5G] Possibile stallo del modulo, fase $phase, conferma $hits ($mode)"
        return 0
    fi
    oldpath=$w_path; oldmode=$w_mode
    if ! wwan_snapshot || [[ "$w_path" != "$oldpath" || "$w_uuid" != "$profile" ]] ||
       ! wwan_no_connectivity || [[ "$w_mode" != "$oldmode" ]] || ! wwan_counts || (( w_rx != rx )) ||
       ! wwan_failed_twice || wwan_paused || ! sh_can_act; then
        wwan_hold 'verifica finale non superata'; return
    fi
    now="$(wwan_now)"
    phase=$action
    if [[ "$action" == reconnect ]]; then soft=$now; else hard=$now; fi
    wwan_clear
    wwan_save && wwan_sync || return 1
    log WARN "[5G] Avvio $action sul solo modulo cellulare"
    if wwan_command "$action" >/dev/null 2>&1; then
        log INFO "[5G] Richiesta $action accettata, attendo verifica della connettività"
    else
        log WARN "[5G] Richiesta $action non confermata, attendo il prossimo campione"
    fi
    return 0
}

# Freeze legacy L4 during a confirmed cellular outage, then allow time for DDNS.
# REBOOT_ENABLED here is a process-local change only for this one locked cycle.
wwan_guard_host() {
    local file="$STATE_DIR/wwan-recovery.v1" now version b p phase first last rx tx hits soft hard rest
    [[ -e "$file" ]] || return 1
    read -r version b p phase first last rx tx hits soft hard rest < "$file" || return 0
    [[ "$version" == v1 && "$soft" =~ ^(0|[1-9][0-9]{9})$ && "$hard" =~ ^(0|[1-9][0-9]{9})$ ]] || return 0
    now="$(wwan_now)" || return 0
    (( (soft>0 && now-soft<WWAN_STABILIZE_SECONDS) || (hard>0 && now-hard<WWAN_STABILIZE_SECONDS) ))
}
