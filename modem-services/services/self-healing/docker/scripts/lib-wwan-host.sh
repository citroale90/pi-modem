#!/bin/bash
# Called in a subshell under the normal orchestrator lock, after wwan_cycle.
# Only a proven USB disappearance or repeated targeted MM timeouts may enter.
rescue_enabled() {
    [[ "${SH_DIAGNOSTIC:-true}" == false && "${CHECK_ONLY:-true}" == false &&
       "${DRY_RUN:-true}" == false ]] && ! wwan_paused
}
rescue_pi_allowed() {
    [[ "$REBOOT_ENABLED" == true && "$REMOTE_SAFE_MAX_REBOOTS_24H" != 0 ]] || return 1
    case "$1" in
      usb) [[ "$WWAN_USB_REBOOT_ENABLED" == true ]];;
      mm) [[ "$WWAN_MM_RESTART_ENABLED" == true && "$WWAN_MM_REBOOT_ENABLED" == true ]];;
      *) return 1;;
    esac
}
rescue_uptime() {
    local t
    read -r t _ < /proc/uptime || return 1
    printf '%s\n' "${t%%.*}"
}
rescue_usb() {
    local sys node listing hub bus=${WWAN_USB_PORT%%-*} parent
    sys="$(wwan_sys_root)" && wwan_root_ok "$sys" || return 1
    node="$sys/bus/usb/devices/$WWAN_USB_PORT"
    if [[ -e "$node" || -L "$node" ]]; then
        wwan_links_ok || return 1
        usb=present
        return 0
    fi
    # A missing intermediate hub is not proof of modem removal.
    if [[ "$WWAN_USB_PORT" == *.* ]];then
        parent="${node%.*}"
        [[ -r "$parent/bDeviceClass" && "$(<"$parent/bDeviceClass")" == 09 ]] || return 1
    fi
    for node in "$sys/class/net/$WWAN_DATA_INTERFACE" "$sys/class/usbmisc/$WWAN_CONTROL_PORT" \
                "$sys"/class/net/wwan* "$sys"/class/usbmisc/cdc-wdm*; do
        [[ ! -e "$node" && ! -L "$node" ]] || return 1
    done
    listing="$(wwan_host "$WWAN_INVENTORY_TIMEOUT_SECONDS" /usr/bin/lsusb)" || return 1
    printf -v hub 'Bus %03d Device 001: ID %s:%s' "$bus" "$WWAN_USB_HUB_VENDOR_ID" "$WWAN_USB_HUB_PRODUCT_ID"
    [[ "$listing" == *"$hub"* && "${listing,,}" != *"id $WWAN_USB_VENDOR_ID:"* ]] || return 1
    usb=missing
}
rescue_bus() {
    wwan_host "$WWAN_MM_TIMEOUT_SECONDS" /usr/bin/busctl --system --auto-start=no --timeout="$((WWAN_MM_TIMEOUT_SECONDS+8))s" call \
        "org.freedesktop.$1" "/org/freedesktop/$1" org.freedesktop.DBus.Properties Get ss "org.freedesktop.$1" Version
}
rescue_mm() {
    local detail owner response rc=0
    detail="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/systemctl show ModemManager.service -p ActiveState -p SubState -p UnitFileState -p MainPID)" || return 1
    grep -qx 'ActiveState=active' <<<"$detail" && grep -qx 'SubState=running' <<<"$detail" &&
        grep -qx 'UnitFileState=enabled' <<<"$detail" || return 1
    mm_pid="$(awk -F= '$1=="MainPID"{print $2}' <<<"$detail")"
    [[ "$mm_pid" =~ ^[1-9][0-9]{0,8}$ ]] || return 1
    owner="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/busctl --system --auto-start=no --timeout=3s call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetConnectionUnixProcessID s org.freedesktop.ModemManager1)" || return 1
    [[ "$owner" == "u $mm_pid" ]] || return 1
    response="$(rescue_bus ModemManager1)" || rc=$?
    # Only GNU timeout's deadline counts. A D-Bus denial, unknown service, bad
    # command or a failed helper is inconclusive, never evidence of a freeze.
    if [[ "$rc" == 0 && "$response" == 'v s "'*'"' ]]; then mm=ok
    elif [[ "$rc" == 124 ]]; then mm=timeout
    else return 1; fi
    response="$(rescue_bus NetworkManager)" || return 1
    [[ "$response" == 'v s "'*'"' ]]
}
rescue_profile() {
    local gsm typ auto dev id extra
    [[ "$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/systemctl is-system-running)" == running ]] || return 1
    [[ "$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli radio wwan)" == enabled ]] || return 1
    gsm="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli -t --escape no -f TYPE,AUTOCONNECT,DEVICE,UUID connection show)" || return 1
    gsm="$(awk -F: '$1=="gsm"' <<<"$gsm")"
    [[ -n "$gsm" && "$gsm" != *$'\n'* ]] || return 1
    IFS=: read -r typ auto dev id extra <<<"$gsm"
    [[ "$typ" == gsm && "$auto" == yes && "$id" == "$profile" && -z "$extra" &&
       ( -z "$dev" || "$dev" == -- || "$dev" == "$WWAN_CONTROL_PORT" ) ]] || return 1
}
rescue_silent() {
    local ipv6 routes addr rc baseline
    ipv6="$(ip -6 route show default)" && [[ -z "$ipv6" ]] || return 1
    routes="$(ip -4 route show default)" || return 1
    observed_rx=0; observed_tx=0
    if [[ -z "$routes" ]]; then
        local -a wwan_endpoints
        IFS=, read -ra wwan_endpoints <<< "$WWAN_DIRECT_PROBES"
        for addr in "${wwan_endpoints[@]}"; do
            addr=${addr%:*}
            rc=0
            wwan_host "$WWAN_ROUTE_TIMEOUT_SECONDS" /usr/sbin/ip -4 route get "$addr" >/dev/null || rc=$?
            [[ "$rc" == 2 ]] || return 1
        done
        if [[ "$usb" == present && -e "/sys/class/net/$WWAN_DATA_INTERFACE" ]]; then
            wwan_counts || return 1
            observed_rx=$w_rx; observed_tx=$w_tx
        fi
        lane=absent
        return 0
    fi
    [[ "$usb" == present ]] || return 1
    wwan_counts || return 1
    baseline=$w_rx
    w_mode=online
    wwan_no_connectivity && [[ "$w_mode" == online ]] && wwan_counts || return 1
    [[ "$baseline" == "$w_rx" ]] || return 1
    observed_rx=$w_rx; observed_tx=$w_tx; lane=wwan
}
rescue_fault() {
    rescue_enabled && wwan_failed_twice && ! wwan_guard_host || return 1
    rescue_usb && rescue_profile && rescue_mm || return 1
    if [[ "$usb" == missing ]] && rescue_pi_allowed usb; then fault=usb
    elif [[ "$usb" == present && "$mm" == timeout && "$WWAN_MM_RESTART_ENABLED" == true ]]; then fault=mm
    else return 1; fi
    rescue_silent && wwan_failed_twice && rescue_enabled
}
rescue_write() {
    state_write "$rfile" "v1 $boot $armed $kind $owner_pid $begin $last $hits $oldlane $rx $tx $tried $stage"
}
rescue_clear() {
    kind=none; owner_pid=0; begin=0; last=0; hits=0; oldlane=none; rx=0; tx=0
}
rescue_stop() {
    if [[ "$kind" != none ]]; then
        log INFO "[5G-Pi] Conferme interrotte ($kind), nessuna azione"
        rescue_clear; rescue_write || return 1
    fi
    return 0
}
rescue_persist() {
    rescue_write && sync -f "$rfile"
}
rescue_fresh() {
    # Never update the ordinary network sample counter twice in one cycle.
    local rc=0
    ( NETWORK_SAMPLE=UNKNOWN
      network_probe >/dev/null 2>&1 || rc=$?
      [[ "$rc" == 1 && "$NETWORK_SAMPLE" == FAILED ]] )
}
rescue_confirm() {
    rescue_fault && [[ "$fault" == "$kind" && "$mm_pid" == "$owner_pid" &&
        "$lane" == "$oldlane" && "$observed_rx" == "$rx" ]] &&
        rescue_enabled && wwan_failed_twice
}
rescue_restart_mm() {
    wwan_host "$WWAN_MM_RESTART_TIMEOUT_SECONDS" /usr/bin/systemctl --no-block try-restart ModemManager.service
}
rescue_restart_pi() {
    run_on_host /sbin/reboot
}
rescue_act() {
    local action=$1 t NETWORK_OBSERVED_AT="${NETWORK_OBSERVED_AT:-0}"
    rescue_confirm && sh_can_act || { rescue_stop; return; }
    if [[ "$action" == service ]]; then
        tried="$(wwan_now)" || return 1
        stage=blocked; rescue_clear
        rescue_persist && rescue_enabled || return 1
        log WARN '[5G-Pi] ModemManager non risponde, unico tentativo di riavvio del servizio'
        if rescue_restart_mm; then
            stage=accepted; rescue_persist || return 1
            log INFO '[5G-Pi] Richiesta accettata, attendo nuove verifiche'
        else
            log WARN '[5G-Pi] Richiesta di riavvio servizio non confermata, riavvio Pi escluso per questo guasto'
        fi
        return 0
    fi
    rescue_pi_allowed "$kind" && remote_safe_can_reboot || { rescue_stop; return; }
    log WARN "[5G-Pi] Guasto $kind persistente e linea assente. Ricontrollo tra $REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS secondi prima di riavviare il Pi"
    sleep "$REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS" || return 1
    if ! rescue_enabled || ! sh_can_act || ! rescue_fresh; then
        log INFO '[5G-Pi] Riavvio Pi annullato alla verifica di rete'
        rescue_stop; return
    fi
    # Local timestamp of the extra observation only. The original observation
    # and consecutive failure count of the orchestrator are unchanged.
    NETWORK_OBSERVED_AT="$(wwan_now)" || return 1
    if ! rescue_confirm; then
        log INFO '[5G-Pi] Riavvio Pi annullato alla verifica finale'
        rescue_stop; return
    fi
    t="$(wwan_now)" || return 1
    if [[ "$kind" == mm ]] && [[ "$stage" != accepted || $((t-tried)) -gt "$WWAN_MM_REBOOT_WINDOW_SECONDS" ]]; then
        rescue_stop; return
    fi
    sh_can_act && rescue_pi_allowed "$kind" && remote_safe_can_reboot && rescue_enabled && wwan_failed_twice || { rescue_stop; return; }
    # Reserve both interlocks BEFORE requesting power management. Never repeat
    # a failed command while still offline, even if the Pi did not reboot.
    stage=blocked; armed=0; rescue_clear
    rescue_persist && mark_remote_safe_reboot && sync -f "$REBOOT_MARKER" || return 1
    rescue_enabled && wwan_failed_twice || return 1
    log ERROR "[5G-Pi] Riavvio Raspberry richiesto per $fault confermato, rete assente"
    rescue_restart_pi
}
rescue_cycle() {
    [[ "${SH_DIAGNOSTIC:-true}" == false && "${CHECK_ONLY:-true}" == false && "${DRY_RUN:-true}" == false ]] || return 0
    local rfile="$STATE_DIR/wwan-host.v1" boot saved now up tag extra n oldboot profile phase first previous a b c soft hard good mode
    local armed=0 kind=none owner_pid=0 begin=0 last=0 hits=0 oldlane=none rx=0 tx=0 tried=0 stage=none
    local usb='' mm='' mm_pid=0 fault='' lane='' observed_rx=0 observed_tx=0 w_rx=0 w_tx=0 w_mode=''
    boot="$(wwan_boot)" && now="$(wwan_now)" && up="$(rescue_uptime)" || return 1
    [[ "$boot" =~ ^[a-f0-9-]{36}$ && "$now" =~ ^[1-9][0-9]{9}$ && "$up" =~ ^[0-9]{1,10}$ ]] || return 1
    if [[ -e "$rfile" ]]; then
        read -r tag saved armed kind owner_pid begin last hits oldlane rx tx tried stage extra < "$rfile" || return 1
        [[ "$tag" == v1 && -z "$extra" && "$saved" =~ ^[a-f0-9-]{36}$ && "$armed" =~ ^[01]$ &&
           "$kind" =~ ^(none|usb|mm)$ && "$oldlane" =~ ^(none|absent|wwan)$ && "$stage" =~ ^(none|blocked|accepted)$ ]] || return 1
        for n in "$owner_pid" "$begin" "$last" "$hits" "$rx" "$tx" "$tried"; do
            [[ "$n" =~ ^(0|[1-9][0-9]{0,17})$ ]] || return 1
        done
        (( now>=tried && begin<=last && hits<=100 )) || return 1
        if [[ "$saved" != "$boot" ]]; then
            armed=0; stage=none; rescue_clear; rescue_write || return 1
        fi
        (( up>=last )) || return 1
    fi
    rescue_enabled || { rescue_stop; return; }
    if wwan_identity_changed "$rfile.identity"; then
        armed=0; stage=none; rescue_clear
        rescue_write && state_write "$rfile.identity" "$(wwan_ident)" || return 1
    fi
    read -r tag oldboot profile phase first previous a b c soft hard good mode extra < "$STATE_DIR/wwan-recovery.v1" || return 1
    if [[ "$tag" != v1 || "$oldboot" != "$boot" || -n "$extra" || ! "$profile" =~ ^[0-9a-f-]{36}$ ]]; then
        rescue_stop; return
    fi
    if [[ "${NETWORK_STATE:-}" == OK && "${NETWORK_SAMPLE:-}" == OK && "$phase" == idle && "$good" == "$WWAN_GOOD_SAMPLES" ]]; then
        if [[ "$armed" == 1 && "$kind" == none && "$stage" == none ]]; then return 0; fi
        rescue_usb && [[ "$usb" == present ]] && rescue_profile && rescue_mm && [[ "$mm" == ok ]] ||
            { rescue_stop; return; }
        armed=1; stage=none; rescue_clear; rescue_write || return 1
        log INFO '[5G-Pi] Recupero armato con linea, USB e ModemManager verificati'
        return 0
    fi
    if (( !armed || up<WWAN_PI_BOOT_GRACE_SECONDS )) || ! rescue_fault; then rescue_stop; return; fi
    if [[ "$fault" == mm ]]; then
        if [[ "$stage" == accepted ]]; then
            if ! rescue_pi_allowed mm || (( tried==0 || now-tried<WWAN_MM_SETTLE_SECONDS || now-tried>WWAN_MM_REBOOT_WINDOW_SECONDS )); then rescue_stop; return; fi
        elif [[ "$stage" != none ]] || (( tried>0 && now-tried<WWAN_MM_RESTART_COOLDOWN_SECONDS )); then rescue_stop; return
        fi
    fi
    if [[ "$kind" != "$fault" || "$mm_pid" != "$owner_pid" || "$oldlane" != "$lane" ]] ||
       (( hits==0 || up-last>WWAN_PI_MAX_GAP_SECONDS )); then
        begin=$up; hits=1
    elif (( observed_rx!=rx )) || { [[ "$lane" == wwan ]] && (( observed_tx<=tx )); }; then rescue_stop; return
    elif (( up-last<WWAN_SAMPLE_MIN_SECONDS )); then return 0
    else hits=$((hits+1));fi
    last=$up; kind=$fault; owner_pid=$mm_pid; oldlane=$lane; rx=$observed_rx; tx=$observed_tx
    if [[ "$kind" == mm && "$stage" == none ]]; then
        if (( hits>=WWAN_MM_RESTART_CONFIRMATIONS && up-begin>=WWAN_MM_RESTART_PERSIST_SECONDS )); then rescue_act service; return;fi
    elif { [[ "$kind" == usb ]] && (( hits>=WWAN_USB_CONFIRMATIONS && up-begin>=WWAN_USB_PERSIST_SECONDS )); } ||
         { [[ "$kind" == mm ]] && (( hits>=WWAN_MM_REBOOT_CONFIRMATIONS && up-begin>=WWAN_MM_REBOOT_PERSIST_SECONDS )); }; then
        rescue_act pi; return
    fi
    rescue_write || return 1
    log WARN "[5G-Pi] Guasto $kind, fase $stage, $hits conferme in $((up-begin))s, linea assente"
}
