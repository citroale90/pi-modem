#!/bin/bash
# Called under orchestrator.lock. 10 = a radio change is settling, defer escalation.
band_check_report() {
    wwan_host 6 /usr/bin/setpriv --reuid=pi --regid=pi --clear-groups --no-new-privs \
        /usr/bin/python3 -I -S - < "$SCRIPT_DIR/band-qualified.py"
}
band_qualified() {
    local f="$STATE_DIR/bands-20261220.qualified" decision=''
    if [[ -f "$f" && ! -L "$f" ]]; then
        read -r decision < "$f" || return 1
        [[ "$decision" == approved ]]
        return
    fi
    # Until 20:44:33 CET on 21 December no QMI calls, even in case of an outage.
    (( now >= 1797882273 )) || return 1
    decision="$(band_check_report)" || { log WARN '[Bande] Rapporto non leggibile, gestione sospesa'; return 1; }
    [[ "$decision" != pending ]] || return 1
    [[ "$decision" =~ ^[a-z-]+$ ]] || return 1
    state_write "$f" "$decision" || return 1
    log INFO "[Bande] Esito della prova di 24 ore: $decision"
    [[ "$decision" == approved ]]
}
band_qmi() {
    # Use the same QMI proxy and ABI as modem-ui. Both ends have timeouts.
    timeout -k 2 42 docker exec -i "${PDM_NAME_MODEM_UI:-pdm-modem-ui}" /usr/bin/timeout -k 1 36 \
        /usr/local/bin/python3 -I -S - "$1" "$WWAN_CONTROL_PORT" \
        < "$SCRIPT_DIR/band-qmi.py" 2>/dev/null
}
band_save() {
    state_write "$file" "v1 $boot $status $since $last $applied $previous $restored $attempt $retry"
}
band_stable() {
    local t='' state='' fails='' k v now
    now="$(wwan_now)" || return 1
    [[ "${NETWORK_STATE:-}" == OK && "${NETWORK_SAMPLE:-}" == OK && -r "$STATE_DIR/watchdog.state" ]] || return 1
    while IFS='=' read -r k v; do
        case "$k" in
            observed_at) t=$v ;;
            network_state) state=$v ;;
            network_fail_samples) fails=$v ;;
        esac
    done < "$STATE_DIR/watchdog.state"
    [[ "$state" == OK && "$fails" == 0 && "$t" =~ ^[0-9]{10}$ && "${NETWORK_OBSERVED_AT:-}" =~ ^[0-9]{10}$ ]] &&
        (( now>=t && now-t<=WWAN_WATCHDOG_MAX_AGE_SECONDS && now>=NETWORK_OBSERVED_AT && now-NETWORK_OBSERVED_AT<=WWAN_SAMPLE_MAX_AGE_SECONDS ))
}
band_safe_restore() {
    # In a coverage hole SignalQuality and registration may be absent.
    # Still require the matched USB modem, enabled radio, unlocked SIM and no call.
    local inv path info calls
    wwan_links_ok || return 1
    inv="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/mmcli -L -K)" || return 1
    [[ "$(wwan_key modem-list.length <<<"$inv")" == 1 ]] || return 1
    path="$(wwan_key 'modem-list.value[1]' <<<"$inv")"
    [[ "$path" =~ ^/org/freedesktop/ModemManager1/Modem/[0-9]+$ ]] || return 1
    info="$(wwan_host "$WWAN_INVENTORY_TIMEOUT_SECONDS" /usr/bin/mmcli -m "$path" -K)" || return 1
    [[ "$(wwan_key modem.generic.primary-port <<<"$info")" == "$WWAN_CONTROL_PORT" &&
       "$(wwan_key modem.generic.plugin <<<"$info")" == "$WWAN_MM_PLUGIN" &&
       "$(wwan_key modem.generic.power-state <<<"$info")" == on ]] || return 1
    case "$(wwan_key modem.generic.unlock-required <<<"$info")" in none|sim-pin2|--) ;; *) return 1;; esac
    case "$(wwan_key modem.generic.state <<<"$info")" in enabled|searching|registered|connected) ;; *) return 1;; esac
    calls="$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/mmcli -m "$path" --voice-list-calls -K)" || return 1
    [[ "${calls//[[:space:]]/}" == modem.voice.call:0 &&
       "$(wwan_host "$WWAN_QUERY_TIMEOUT_SECONDS" /usr/bin/nmcli radio wwan)" == enabled ]]
}
# Risposta fresca del modem, mai dalla cache. Una misura mancante, fuori
# scala o debole rinvia la preferenza. Non autorizza azioni di recupero.
band_lte_data() {
    timeout -k 2 10 docker exec "${PDM_NAME_MODEM_UI:-pdm-modem-ui}" /usr/bin/timeout -k 1 7 /usr/bin/qmicli \
        -p -d "/dev/$WWAN_CONTROL_PORT" --nas-get-signal-info 2>/dev/null
}
band_live_lte() {
    local strength
    strength="$(band_lte_data)" || return 1
    awk '
        /^[^[:space:]]/ {lte=($0=="LTE:")}
        lte && ($1=="RSSI:" || $1=="RSRP:") && $2 ~ /^\047-[1-9][0-9]?[0-9]?$/ && $3=="dBm\047" && NF==3 {
            n=substr($2,2)+0
            if ($1=="RSSI:" && n>=-85 && n<=-20) a++
            if ($1=="RSRP:" && n>=-105 && n<=-35) b++
        }
        END {exit !(a==1 && b==1)}
    ' <<<"$strength"
}
band_safe_prefer() {
    local tag oldboot uuid phase rest w_mode='' w_uuid='' w_path='' routes
    read -r tag oldboot uuid phase rest < "$STATE_DIR/wwan-recovery.v1" || return 1
    [[ "$tag" == v1 && "$oldboot" == "$boot" && "$phase" == idle ]] || return 1
    ! wwan_identity_changed "$STATE_DIR/wwan-recovery.v1.identity" || return 1
    routes="$(ip -4 route show default)" || return 1
    [[ "$routes" != *$'\n'* && " $routes " == *" dev $WWAN_DATA_INTERFACE "* ]] || return 1
    wwan_snapshot band-preference && [[ "$w_uuid" == "$uuid" && "$w_mode" == online ]]
}
band_cycle() {
    local file="$STATE_DIR/wwan-bands.v1" version savedboot boot now extra n
    local status=init since=0 last=0 applied=0 previous=0 restored=0 attempt=0 retry=0
    local observed='' desired='' result='' old='' wait=0 w_mode=''
    [[ "${WWAN_BAND_POLICY:-off}" != off && "${SH_DIAGNOSTIC:-true}" == false &&
       "${DRY_RUN:-true}" == false && "${CHECK_ONLY:-true}" == false ]] || return 0
    wwan_paused && return 0
    now="$(wwan_now)" && boot="$(wwan_boot)" || return 1
    [[ "$now" =~ ^[1-9][0-9]{9}$ && "$boot" =~ ^[a-f0-9-]{36}$ ]] || return 1
    band_qualified || return 0
    wwan_links_ok || return 0
    source "$SCRIPT_DIR/lib-quality.sh" || :
    # La qualifica B7 viene pubblicata solo dopo il passaggio dal supervisore
    # di prova. Fino a quel momento il ramo storico rimane invariato.
    if [[ -f "$STATE_DIR/bands-b7.qualified" && ! -L "$STATE_DIR/bands-b7.qualified" ]] &&
       [[ "$(<"$STATE_DIR/bands-b7.qualified")" == approved ]]; then
        source "$SCRIPT_DIR/lib-hierarchy.sh" || return 1
        hierarchy_cycle
        return $?
    fi
    if [[ "$WWAN_BAND_POLICY" == prefer_b7_n78 || "$WWAN_BAND_POLICY" == adaptive ]]; then return 0; fi
    if [[ -e "$file" ]]; then
        read -r version savedboot status since last applied previous restored attempt retry extra < "$file" || return 1
        [[ "$version" == v1 && "$savedboot" =~ ^[a-f0-9-]{36}$ && -z "$extra" &&
           "$status" =~ ^(init|b3|auto|other|prefer|restore)$ && "$retry" =~ ^[01]$ ]] || return 1
        for n in "$since" "$last" "$applied" "$previous" "$restored" "$attempt"; do
            [[ "$n" =~ ^(0|[1-9][0-9]{9})$ ]] && (( n<=now )) || return 1
        done
        (( previous<=applied && since<=last )) || return 1
        if [[ "$savedboot" != "$boot" ]]; then status=init; since=0; last=0; fi
    fi
    # Read-back failure never means AUTO. Leave legacy recovery available.
    observed="$(band_qmi read-hierarchy)" || return 1
    if declare -F radio_report >/dev/null;then
        local pref="$WWAN_BAND_POLICY"
        if [[ "$observed" == multi && "${CA_PREFERRED_ENABLED:-false}" == true ]];then pref=multi;fi
        radio_report "$observed" "$pref" || :
    fi
    if [[ "$observed" == b7 || "$observed" == multi ]];then observed=other;fi
    case "$observed" in auto|other|b3) ;; *) return 1 ;; esac
    old=$status
    if [[ "$status" != "$observed" ]]; then
        log INFO "[Bande] Profilo rilevato: $observed (precedente $status)"
        status=$observed; since=0
        if [[ "$observed" == auto && ( "$old" == prefer || "$old" == b3 ) ]]; then retry=1; fi
        band_save || return 1
    fi
    # A preference is volatile on the radio. Counters survive Pi and container restarts.
    if (( attempt>0 && now-attempt < WWAN_BAND_SETTLE_SECONDS )); then return 10; fi
    case "$observed" in
        other) return 0 ;;
        b3)
            if [[ "$WWAN_BAND_POLICY" == auto ]]; then
                desired=restore
            elif wwan_failed_twice && wwan_no_connectivity && wwan_failed_twice; then
                desired=restore
            else
                return 0
            fi
            (( restored==0 || now-restored>=WWAN_BAND_RESTORE_GAP_SECONDS )) || return 0
            band_safe_restore || return 0
            if [[ "$WWAN_BAND_POLICY" != auto ]]; then
                wwan_failed_twice && wwan_no_connectivity && wwan_failed_twice || return 0
            fi
            ;;
        auto)
            [[ "$WWAN_BAND_POLICY" == prefer_b3_n78 ]] || return 0
            if ! band_stable; then
                if (( since!=0 )); then since=0; band_save || return 1; fi
                return 0
            fi
            if (( since==0 || now-last>WWAN_SAMPLE_GAP_SECONDS )); then since=$now; fi
            last=$now
            band_save || return 1
            wait=$WWAN_BAND_STABLE_SECONDS
            if (( retry && WWAN_BAND_RETRY_SECONDS>wait )); then wait=$WWAN_BAND_RETRY_SECONDS; fi
            (( now-since >= wait && (previous==0 || now-previous>=86400) &&
               (applied==0 || now-applied>=WWAN_BAND_RETRY_SECONDS) )) || return 0
            band_safe_prefer && band_stable || return 0
            desired=prefer
            ;;
    esac
    [[ "$(band_qmi probe)" == ready ]] || return 0
    ! wwan_paused && wwan_links_ok && sh_can_act || return 0
    if [[ "$desired" == prefer ]]; then
        band_stable || return 0
    elif [[ "$WWAN_BAND_POLICY" != auto ]]; then
        wwan_failed_twice || return 0
    fi
    # Reserve BEFORE issuing QMI, including outcomes lost to a timeout.
    now="$(wwan_now)" || return 1
    if [[ "$desired" == prefer ]]; then
        previous=$applied; applied=$now; retry=0
    else
        restored=$now; retry=1
    fi
    attempt=$now; status=$desired; since=0; last=$now
    band_save && sync -f "$file" || return 1
    log WARN "[Bande] Richiesta $desired, sospendo escalation per $WWAN_BAND_SETTLE_SECONDS s"
    if result="$(band_qmi "$desired")" && [[ "$result" == verified ]]; then
        log INFO "[Bande] $desired confermato dal modem, connettività da verificare"
    else
        log WARN "[Bande] $desired non confermato, rilettura al prossimo ciclo"
    fi
    return 10
}
