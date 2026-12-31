#!/bin/bash
# Eseguito sotto orchestrator.lock, dopo le verifiche di policy, identità USB
# e qualifica. Conserva i tentativi sul volume di stato anche dopo un riavvio.
hierarchy_save() {
    state_write "$hfile" "v1 $boot $seen $stable $last_sample $attempt_at $from $to $failure $recent $older $nr_since $nr_last"
}
hierarchy_load() {
    local tag saved extra n
    [[ -e "$hfile" ]] || return 0
    [[ -f "$hfile" && ! -L "$hfile" ]] || return 1
    read -r tag saved seen stable last_sample attempt_at from to failure recent older nr_since nr_last extra < "$hfile" || return 1
    [[ "$tag" == v1 && "$saved" =~ ^[a-f0-9-]{36}$ && -z "$extra" ]] || return 1
    for n in "$seen" "$from" "$to"; do
        [[ "$n" =~ ^(init|other|b7|multi|b3|auto)$ ]] || return 1
    done
    for n in "$stable" "$last_sample" "$attempt_at" "$failure" "$recent" "$older" "$nr_since" "$nr_last"; do
        [[ "$n" =~ ^(0|[1-9][0-9]{9})$ ]] && (( n<=now )) || return 1
    done
    (( stable<=last_sample && older<=recent && recent<=attempt_at && failure<=attempt_at && nr_since<=nr_last )) || return 1
    if [[ "$saved" != "$boot" ]]; then
        seen=init; stable=0; last_sample=0; nr_since=0; nr_last=0
    fi
}
hierarchy_nr() {
    # Una risposta assente o non riconosciuta non dimostra la perdita del 5G.
    local raw
    raw="$(timeout -k 2 10 docker exec "${PDM_NAME_MODEM_UI:-pdm-modem-ui}" /usr/bin/timeout -k 1 7 /usr/bin/qmicli \
        -p -d "/dev/$WWAN_CONTROL_PORT" --nas-get-cell-location-info 2>/dev/null)" || return 1
    awk -F"'" '
        /Successfully got cell location info/ {complete=1}
        /Serving Cell ID:/ && $2 ~ /^[0-9]+$/ {lte=1}
        /5GNR ARFCN:/ {nr++; if ($2 ~ /^[0-9]+$/ && $2>=620000 && $2<=653333) valid++}
        END {if (valid) print "yes"; else if (complete && lte && !nr) print "no"; else exit 1}
    ' <<<"$raw"
}
hierarchy_failed() {
    wwan_failed_twice && wwan_no_connectivity && wwan_failed_twice
}
# Il confronto usa il socket SQM esistente. La scelta e il consenso a
# intervenire sono separati, così il secondo controllo non avvia altre prove.
adaptive_plan() {
    timeout -k 1 9 python3 -IBS "$SCRIPT_DIR/adaptive.py" "$current" "$@"
}
adaptive_ready() {
    if [[ "${PDM_BAND_ONLY:-false}" == true ]]; then
        band_live_lte && ip -4 route get 1.1.1.1 | grep -qw "$WWAN_DATA_INTERFACE" || return 1
    else
        band_safe_prefer || return 1
    fi
    ! wwan_paused && wwan_links_ok && band_stable && sh_can_act
}

hierarchy_cycle() {
    local hfile="$STATE_DIR/wwan-hierarchy.v1" seen=init stable=0 last_sample=0
    local attempt_at=0 from=init to=init failure=0 recent=0 older=0 nr_since=0 nr_last=0
    local current target='' action='' reason='' preferred=b7 ready=no nr=unknown result
    hierarchy_load || return 1
    current="$(band_qmi read-hierarchy)" || return 1
    case "$current" in b7|multi|b3|auto|other) ;; *) return 1;; esac
    local pref="$WWAN_BAND_POLICY"
    if [[ "$pref" == prefer_b7_n78 && "${CA_PREFERRED_ENABLED:-false}" != true ]];then pref=prefer_b3_n78;fi
    if declare -F radio_report >/dev/null;then radio_report "$current" "$pref" || :;fi
    if [[ "$seen" != "$current" ]]; then
        log INFO "[Bande] Profilo verificato $current, precedente $seen"
        seen=$current; stable=0; last_sample=0; nr_since=0; nr_last=0
        hierarchy_save || return 1
    fi
    [[ "$current" != other ]] || return 0
    if (( attempt_at && now-attempt_at<WWAN_BAND_SETTLE_SECONDS )); then return 10; fi
    case "$WWAN_BAND_POLICY" in
      adaptive)
        preferred=adaptive
        # After the normal outage ladder reaches auto, keep its existing
        # guarded and rate-limited return to the last qualified anchor.
        if [[ "$current" == auto && "$to" == auto && "$from" == b3 ]]; then preferred=b7;fi;;
      auto) preferred=auto;;
      prefer_b3_n78) preferred=b3;;
      prefer_b7_n78) if [[ "${CA_PREFERRED_ENABLED:-false}" != true ]]; then preferred=b3; fi;;
      *) return 0;;
    esac
    if band_stable; then
        ready=yes
        if (( !stable || now-last_sample>WWAN_SAMPLE_GAP_SECONDS )); then stable=$now; fi
    else
        stable=0; nr_since=0; nr_last=0
    fi
    last_sample=$now
    # In assenza di servizio radio si usano le verifiche indipendenti del
    # watchdog e della rete. Un singolo ping fallito non cambia il profilo.
    if [[ "$current" != auto && "$ready" != yes ]] && hierarchy_failed; then
        action=down; reason=connettivita
    elif [[ "$current" != auto && "$ready" == yes ]]; then
        nr="$(hierarchy_nr)" || nr=unknown
        if [[ "$nr" == no ]]; then
            if (( !nr_since || now-nr_last>WWAN_SAMPLE_GAP_SECONDS )); then nr_since=$now; fi
            nr_last=$now
            if (( now-nr_since>=600 )); then action=down; reason=assenza-n78; fi
        else
            nr_since=0; nr_last=0
        fi
    else
        nr_since=0; nr_last=0
    fi
    hierarchy_save || return 1
    if [[ -z "$action" && "$ready" == yes ]] && declare -F radio_degraded >/dev/null && radio_degraded;then
        action=down; reason=degrado
    fi
    [[ "${PDM_BAND_ONLY:-false}" != true || -z "$action" ]] || return 0
    if [[ "$preferred" == adaptive && -z "$action" ]]; then
        [[ "${SQM_DEGRADE:-0}" == 1 && "$ready" == yes && "$nr" == yes ]] || return 0
        (( stable && now-stable>=WWAN_BAND_STABLE_SECONDS )) || return 0
        adaptive_ready && [[ "$(band_qmi probe)" == ready ]] || return 0
        local plan
        plan="$(adaptive_plan)" || return 0
        [[ "$plan" =~ ^(b3|b7|multi)[[:space:]](adaptive|verifica|ripristino)$ ]] || return 0
        read -r target reason <<<"$plan"
        action=adaptive
    elif [[ "$preferred" == auto ]]; then
        [[ "$current" != auto ]] || return 0
        target=auto; action=manual; reason=policy
    elif [[ "$preferred" == b3 && ( "$current" == multi || "$current" == b7 ) ]]; then
        target=b3; action=manual; reason=policy
    elif [[ "$action" == down ]]; then
        case "$current" in
            b7) target=multi;;
            multi) target=b3;;
            b3) target=auto;;
        esac
    else
        [[ "$current" != "$preferred" && "$ready" == yes ]] || return 0
        (( now-stable>=WWAN_BAND_STABLE_SECONDS )) || return 0
        # Dopo il ripiego si attende una linea stabile per l'intero intervallo
        # di riprova. Massimo due applicazioni preferenziali in 24 ore.
        if (( failure>0 && failure>=recent && now-stable<WWAN_BAND_RETRY_SECONDS ));then return 0;fi
        (( (!recent || now-recent>=WWAN_BAND_RETRY_SECONDS) && (!older || now-older>=86400) )) || return 0
        target=$preferred; action=up; reason=preferenza
    fi
    [[ -n "$target" && "$target" != "$current" ]] || return 0
    # I passi distinti possono susseguirsi dopo l'assestamento. Un comando
    # senza effetto non deve provocare una ripetizione ad ogni ciclo.
    if [[ "$from" == "$current" && "$to" == "$target" ]] &&
       (( now-attempt_at<WWAN_BAND_RESTORE_GAP_SECONDS )); then return 0; fi
    if [[ "$action" == adaptive ]]; then
        adaptive_ready && [[ "$(adaptive_plan check)" == ready ]] || return 0
    elif [[ "$action" == up || "$reason" == degrado ]]; then
        band_safe_prefer && band_stable || return 0
    else
        band_safe_restore || return 0
    fi
    [[ "$(band_qmi probe)" == ready ]] || return 0
    ! wwan_paused && wwan_links_ok && sh_can_act || return 0
    case "$reason" in
        connettivita) hierarchy_failed || return 0;;
        assenza-n78) band_stable && [[ "$(hierarchy_nr)" == no ]] || return 0;;
        degrado) band_stable && radio_degraded || return 0;;
        adaptive|verifica|ripristino) [[ "$(band_qmi read-hierarchy)" == "$current" ]] && band_stable || return 0;;
        preferenza) band_stable || return 0;;
    esac
    now="$(wwan_now)" || return 1
    attempt_at=$now; from=$current; to=$target; stable=0; last_sample=$now; nr_since=0; nr_last=0
    if [[ "$action" == up ]]; then older=$recent; recent=$now; elif [[ "$action" != adaptive ]]; then failure=$now; fi
    hierarchy_save && sync -f "$hfile" || return 1
    log WARN "[Bande] $current -> $target ($reason), attesa $WWAN_BAND_SETTLE_SECONDS s"
    if [[ "$reason" == degrado ]];then state_write "$STATE_DIR/radio-degrade.v1" "$now" || return 1;fi
    state_write "$STATE_DIR/radio-change.v1" "$now $current $target $reason" || :
    if result="$(band_qmi "move-$current-$target")" && [[ "$result" == verified ]]; then
        log INFO "[Bande] Profilo $target confermato, verifica della linea nei prossimi cicli"
    else
        log WARN "[Bande] Cambio verso $target non confermato, rilettura al prossimo ciclo"
    fi
    return 10
}
