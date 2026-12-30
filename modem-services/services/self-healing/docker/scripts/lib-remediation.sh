#!/bin/bash
# ==============================================================================
# lib-remediation.sh — escalation progressiva Remote-Safe
#
# L1 = osservazione / autoheal / rimedio non invasivo
# L2 = restart mirato del servizio o gruppo correlato
# L3 = verifica sistemica; restart Docker SOLO se Docker è realmente KO
# L4 = reboot host SOLO per check essenziali, persistenti e dopo verifica finale
#
# Questa libreria NON interpreta un singolo timeout come motivo di reboot.
# ==============================================================================

REMOTE_SAFE_CRITICAL_CHECKS="${REMOTE_SAFE_CRITICAL_CHECKS:-modem-ui}"
L3_PERSISTENCE_CONFIRMATIONS="${L3_PERSISTENCE_CONFIRMATIONS:-3}"
L3_MIN_PERSISTENCE_SECONDS="${L3_MIN_PERSISTENCE_SECONDS:-900}"
L3_DOCKER_FAILURE_CONFIRMATIONS="${L3_DOCKER_FAILURE_CONFIRMATIONS:-3}"
L3_DOCKER_RESTART_COOLDOWN_SECONDS="${L3_DOCKER_RESTART_COOLDOWN_SECONDS:-1800}"

REMOTE_SAFE_MAX_REBOOTS_24H="${REMOTE_SAFE_MAX_REBOOTS_24H:-1}"
REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS="${REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS:-30}"

REMOTE_SAFE_REBOOT_LEDGER="${STATE_DIR}/remote-safe-reboots.log"
REMOTE_SAFE_DOCKER_RESTART_MARKER="${STATE_DIR}/remote-safe-docker-restart"

# ------------------------------------------------------------------------------
# Utility
# ------------------------------------------------------------------------------

source "$(dirname "${BASH_SOURCE[0]}")/lib-continuity.sh" || return 1
word_in_list() {
    local needle="$1" item
    shift
    local IFS=$' \t\n' list="$*"
    list="${list//,/ }"
    for item in ${list}; do
        [ "${item}" = "${needle}" ] && return 0
    done
    return 1
}

is_critical_check() {
    word_in_list "$1" "${REMOTE_SAFE_CRITICAL_CHECKS}"
}

is_protected_container() {
    word_in_list "$1" "${PROTECTED_CONTAINERS:-}"
}

run_on_host() {
    nsenter --target 1 --mount --uts --ipc --net -- "$@"
}

is_docker_alive() {
    timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" docker info >/dev/null 2>&1
}

first_failure_age_seconds() {
    local check_name="$1"
    local f="${STATE_DIR}/first-failure-ts.${check_name}"
    local ts now
    [ -f "${f}" ] || { echo 0; return; }
    ts="$(cat "${f}" 2>/dev/null || echo 0)"
    case "${ts}" in ''|*[!0-9]*) echo 0; return ;; esac
    now="$(date +%s)"
    if [ "${now}" -ge "${ts}" ]; then
        echo $((now - ts))
    else
        echo 0
    fi
}

# ------------------------------------------------------------------------------
# Reboot guardrails
# ------------------------------------------------------------------------------

prune_reboot_ledger() {
    local now cutoff tmp ts
    now="$(date +%s)"
    cutoff=$((now - 86400))
    tmp="${REMOTE_SAFE_REBOOT_LEDGER}.tmp.$$"
    : > "${tmp}" || return 1

    if [ -f "${REMOTE_SAFE_REBOOT_LEDGER}" ]; then
        while IFS= read -r ts; do
            case "${ts}" in ''|*[!0-9]*) continue ;; esac
            [ "${ts}" -ge "${cutoff}" ] && printf '%s\n' "${ts}" >> "${tmp}"
        done < "${REMOTE_SAFE_REBOOT_LEDGER}"
    fi
    mv "${tmp}" "${REMOTE_SAFE_REBOOT_LEDGER}"
}

remote_safe_can_reboot() {
    sh_can_act || return 1
    if [ "${REBOOT_ENABLED:-false}" != "true" ]; then
        log "ERROR" "[L4] Reboot necessario ma REBOOT_ENABLED=false"
        return 1
    fi

    # One shared rolling quota. Account for the fallback marker too, even
    # if the ledger had to be restored separately. Reject damaged histories.
    local stamp file now count=0 marker=0 ledger_tail=0
    [[ "$REMOTE_SAFE_MAX_REBOOTS_24H" =~ ^[1-9][0-9]?$ ]] || return 1
    now="$(date +%s)" || return 1
    for file in "$REMOTE_SAFE_REBOOT_LEDGER" "$REBOOT_MARKER";do
        [[ ! -L "$file" ]] || return 1
        [[ -e "$file" ]] || continue
        [[ -f "$file" && -r "$file" ]] || return 1
        if [[ "$file" == "$REBOOT_MARKER" && ! -s "$file" ]];then return 1;fi
        while IFS= read -r stamp || [[ -n "$stamp" ]];do
            [[ "$stamp" =~ ^[1-9][0-9]{9}$ ]] && (( now>=stamp )) || { log ERROR '[Pi] Registro riavvii non valido';return 1; }
            if [[ "$file" == "$REBOOT_MARKER" ]];then
                (( marker==0 )) || return 1
                marker=$stamp
            else
                (( stamp>=ledger_tail )) || return 1
                ledger_tail=$stamp
                if (( now-stamp<=86400 ));then count=$((count+1));fi
            fi
        done < "$file"
    done
    if (( marker>0 && now-marker<=86400 && (ledger_tail==0 || marker>ledger_tail+1) )); then count=$((count+1));fi
    if (( count>=REMOTE_SAFE_MAX_REBOOTS_24H || (ledger_tail>0 && now-ledger_tail<MIN_HOURS_BETWEEN_REBOOTS*3600) )); then
        log INFO '[Pi] Limite o intervallo tra riavvii attivo'
        return 1
    fi
    prune_reboot_ledger || {
        log "ERROR" "[L4] Registro reboot non aggiornabile; reboot bloccato fail-closed"
        return 1
    }

    # Mantiene anche il guardrail storico MIN_HOURS_BETWEEN_REBOOTS.
    if ! can_reboot; then
        log "ERROR" "[L4] Reboot bloccato dal guardrail storico"
        return 1
    fi

    local count
    count="$(wc -l < "${REMOTE_SAFE_REBOOT_LEDGER}" 2>/dev/null || echo 0)"
    if [ "${count}" -ge "${REMOTE_SAFE_MAX_REBOOTS_24H}" ]; then
        log "ERROR" "[L4] Reboot bloccato: ${count}/${REMOTE_SAFE_MAX_REBOOTS_24H} nelle ultime 24h"
        return 1
    fi

    return 0
}

mark_remote_safe_reboot() {
    local stamp
    stamp="$(date +%s)" || return 1
    printf '%s\n' "$stamp" >> "$REMOTE_SAFE_REBOOT_LEDGER" || return 1
    state_write "$REBOOT_MARKER" "$stamp" || return 1
    sync 2>/dev/null || true
}

# ------------------------------------------------------------------------------
# Cooldown restart Docker
# ------------------------------------------------------------------------------

docker_restart_cooldown_active() {
    [ -f "${REMOTE_SAFE_DOCKER_RESTART_MARKER}" ] || return 1
    local ts now
    ts="$(cat "${REMOTE_SAFE_DOCKER_RESTART_MARKER}" 2>/dev/null || echo 0)"
    case "${ts}" in ''|*[!0-9]*) return 1 ;; esac
    now="$(date +%s)"
    [ $((now - ts)) -lt "${L3_DOCKER_RESTART_COOLDOWN_SECONDS}" ]
}

mark_docker_restart() {
    date +%s > "${REMOTE_SAFE_DOCKER_RESTART_MARKER}"
}

# ------------------------------------------------------------------------------
# L1 — soft remediation
# ------------------------------------------------------------------------------

remediate_level1() {
    local check_name="$1"
    local tipo="$2"
    local target="$3"
    local gruppo="$4"

    log "INFO" "[L1] ${check_name}: remediation soft (tipo=${tipo})"

    case "${tipo}" in
        container_running|container_healthy)
            log "INFO" "[L1] ${target}: attendo il prossimo campione; nessun restart diretto"
            ;;

        tcp_port)
            # Un timeout porta non prova che NAT sia errato.
            if [ "${ALLOW_NAT_REAPPLY:-false}" = "true" ]; then
                log "INFO" "[L1] ${check_name}: NAT reapply consentito dalla configurazione"
                if docker ps --filter "name=${PDM_NAME_ETH_SERVER:-eth-server}" --format '{{.Names}}' | grep -Fxq -- "${PDM_NAME_ETH_SERVER:-eth-server}"; then
                    docker exec "${PDM_NAME_ETH_SERVER:-eth-server}" /bin/iptables-rules.sh >>"${LOG_FILE}" 2>&1 || true
                fi
            else
                log "INFO" "[L1] ${check_name}: nessuna modifica NAT; attendo conferma"
            fi
            ;;

        nat_rule)
            if [ "${ALLOW_NAT_REAPPLY:-false}" = "true" ]; then
                log "INFO" "[L1] ${check_name}: riapplico regole NAT"
                docker exec "${PDM_NAME_ETH_SERVER:-eth-server}" /bin/iptables-rules.sh >>"${LOG_FILE}" 2>&1 || true
            else
                log "INFO" "[L1] ${check_name}: NAT reapply disabilitato; attendo conferma"
            fi
            ;;

        http_endpoint)
            log "INFO" "[L1] ${check_name}: endpoint HTTP KO; attendo conferma"
            ;;
    esac
}

# ------------------------------------------------------------------------------
# L2 — restart mirato servizio/gruppo
# ------------------------------------------------------------------------------

remediate_level2() {
    L2_ATTEMPTED=false
    sh_can_act || return 0
    local check_name="$1"
    local servizi_correlati="$2"
    local failed_type="${3:-}" failed_target="${4:-}" failed_extra="${5:-}" primary="${2%%,*}"
    primary="${primary//[[:space:]]/}"
    local svc

    [ -n "${servizi_correlati}" ] || {
        log "WARN" "[L2] ${check_name}: gruppo non definito; nessun restart"
        return 1
    }

    log "WARN" "[L2] ${check_name}: restart mirato gruppo (${servizi_correlati})"

    local old_ifs="${IFS}"
    IFS=','
    for svc in ${servizi_correlati}; do
        svc="$(echo "${svc}" | xargs)"
        [ -n "${svc}" ] || continue

        if [[ "${failed_type}" == dns_public_ipv4 && "${svc}" != "${failed_extra}" ]];then
            log ERROR '[L2] Gruppo DDNS estraneo alla sonda; restart bloccato'
            continue
        fi
        if is_protected_container "${svc}" && [ "${ALLOW_PROTECTED_CONTAINER_RESTART:-false}" != "true" ]; then
            log "WARN" "[L2] ${svc}: container protetto, restart non autorizzato"
            continue
        fi

        if check_restart_cooldown "${svc}"; then
            log "INFO" "[L2] ${svc}: cooldown attivo, salto restart"
            continue
        fi

        # Se è già sano/running, non riavviarlo solo perché appartiene al gruppo.
        check_container_running "${svc}" >/dev/null 2>&1
        local run_rc=$?
        if [ "${run_rc}" -eq 0 ]; then
            # Per i container con healthcheck, richiedi che sia effettivamente sano.
            check_container_healthy "${svc}" >/dev/null 2>&1
            local health_rc=$?
            if [ "${health_rc}" -eq 0 ]; then
                if [[ "${svc}" == "${primary}" && ( "${failed_type}" == tcp_port || "${failed_type}" == http_endpoint || "${failed_type}" == dns_public_ipv4 ) ]]; then
                    if snapshot_recent; then
                        log INFO "[L2] ${svc}: grazia post-avvio, nessun restart"
                        continue
                    fi
                    run_check "${failed_type}" "${failed_target}" "${failed_extra}"
                    local probe_rc=$?
                    if [[ "${probe_rc}" -ne 1 ]]; then
                        log INFO "[L2] ${svc}: sonda recuperata o incerta, nessun restart"
                        continue
                    fi
                    log WARN "[L2] ${svc}: health sano ma sonda funzionale ancora KO confermata"
                else
                    log "INFO" "[L2] ${svc}: già sano, nessun restart"
                    continue
                fi
            elif [ "${health_rc}" -ge 2 ]; then
                log "INFO" "[L2] ${svc}: stato non determinato/in grazia, nessun restart"
                continue
            fi
        elif [ "${run_rc}" -ge 2 ]; then
            log "INFO" "[L2] ${svc}: stato non determinato, nessun restart"
            continue
        fi

        if [[ "${run_rc}" -eq 1 && "${ALLOW_STOPPED_CONTAINER_START:-true}" != true && "${SNAP_STATUS:-}" != restarting ]]; then
            log INFO "[L2] ${svc}: avvio di container fermo disabilitato"
            continue
        fi
        if (( ${SH_ACTIONS_THIS_CYCLE:-0} >= ${MAX_CONTAINER_ACTIONS_PER_CYCLE:-2} )); then
            log WARN "[L2] $svc: limite azioni del ciclo raggiunto"
            continue
        fi
        sh_can_act || break
        # Reserve even when the runtime times out. A late restart is possible.
        if [[ -f /run/pdm-report/updating ]] && find /run/pdm-report/updating -mmin -15 | grep -q .; then
            log INFO "[L2] $svc: manutenzione in corso"
            continue
        fi
        set_restart_cooldown "$svc" || continue
        SH_ACTIONS_THIS_CYCLE=$((${SH_ACTIONS_THIS_CYCLE:-0}+1))
        L2_ATTEMPTED=true
        log "WARN" "[L2] Restart ${svc}"
        if timeout -k 2 "${DOCKER_ACTION_TIMEOUT_SECONDS:-45}" docker restart "${svc}" >>"${LOG_FILE}" 2>&1; then
            pdm_observe_restart "$svc" pending
        else
            pdm_observe_restart "$svc" failed
            log "ERROR" "[L2] Restart ${svc} fallito"
        fi
    done
    IFS="${old_ifs}"
}

manual_intervention_required() {
    local check_name="$1" message="$2"
    if [[ ! -f "${STATE_DIR}/manual-required.${check_name}" ]]; then
        state_write "${STATE_DIR}/manual-required.${check_name}" "$(date +%s)" || return 1
        log ERROR "[L3] ${check_name}: ${message}"
    fi
    [[ ! -f "${STATE_DIR}/manual-notified.${check_name}" ]] || return 0
    if notify critical "${check_name}" "${message}"; then
        state_write "${STATE_DIR}/manual-notified.${check_name}" "$(date +%s)"
    fi
}

# ------------------------------------------------------------------------------
# L3 — verifica sistemica / Docker
# ------------------------------------------------------------------------------

remediate_level3() {
    local check_name="$1"
    local l3_count="$2"

    log "ERROR" "[L3] ${check_name}: verifica sistemica (persistenza ${l3_count}/${L3_PERSISTENCE_CONFIRMATIONS})"

    if is_docker_alive; then
        state_reset "${check_name}-docker-ko"
        log "INFO" "[L3] Docker sano: NON riavvio Docker"

        local age
        age="$(first_failure_age_seconds "${check_name}")"

        if [ "${l3_count}" -ge "${L3_PERSISTENCE_CONFIRMATIONS}" ] \
           && [ "${age}" -ge "${L3_MIN_PERSISTENCE_SECONDS}" ]; then
            if is_critical_check "${check_name}"; then
                if [[ "$SH_L4_REBOOT_ENABLED" != true || "$REBOOT_ENABLED" != true || "$REMOTE_SAFE_MAX_REBOOTS_24H" == 0 ]];then return 0;fi
                if ! host_quorum "$check_name"; then host_hold "$check_name"; return 0; fi
                rm -f -- "$STATE_DIR/host-wait.$check_name"
                log "ERROR" "[L3] ${check_name}: guasto essenziale persistente da ${age}s; preparo L4"
                set_current_level "${check_name}" 4
                notify "critical" "${check_name}" "Servizio essenziale ancora KO dopo remediation L1/L2 e ${age}s di persistenza. Prossimo livello: reboot host con verifica finale e guardrail."
            else
                manual_intervention_required "${check_name}" "Guasto persistente non essenziale: intervento manuale richiesto; reboot host non consentito."
            fi
        else
            log "INFO" "[L3] ${check_name}: attendo persistenza minima (${age}/${L3_MIN_PERSISTENCE_SECONDS}s)"
        fi
        return 0
    fi

    # Docker non risponde: confermare più volte prima di toccare il daemon.
    local dcount
    dcount="$(state_record_failure "${check_name}-docker-ko" "${LEVEL3_WINDOW_MINUTES:-30}")"

    log "ERROR" "[L3] Docker non risponde (${dcount}/${L3_DOCKER_FAILURE_CONFIRMATIONS})"

    if [ "${dcount}" -lt "${L3_DOCKER_FAILURE_CONFIRMATIONS}" ]; then
        return 0
    fi

    if [ "${ALLOW_DOCKER_DAEMON_RESTART:-false}" != "true" ]; then
        log "ERROR" "[L3] Restart Docker necessario ma disabilitato"
        notify "critical" "${check_name}" "Docker non risponde in modo confermato, ma il restart daemon è disabilitato."
        return 1
    fi

    if docker_restart_cooldown_active; then
        log "ERROR" "[L3] Restart Docker bloccato dal cooldown"
        return 1
    fi

    if ! network_action_safe; then
        log WARN '[L3] Osservazione rete assente, non confermata o scaduta: restart Docker sospeso'
        return 1
    fi
    log "ERROR" "[L3] Docker KO confermato: restart daemon via namespace host"
    notify "critical" "${check_name}" "Docker non risponde dopo ${L3_DOCKER_FAILURE_CONFIRMATIONS} verifiche: restart del daemon."

    local -a runtime_restart=(service docker restart)
    if [[ "${PODMAN_HOST_API:-false}" == true ]]; then
        runtime_restart=(systemctl restart podman.service)
    fi
    sh_can_act || return 1
    if run_on_host "${runtime_restart[@]}" >>"${LOG_FILE}" 2>&1; then
        mark_docker_restart
        state_reset "${check_name}-docker-ko"
        sleep "${SH_DAEMON_SETTLE_SECONDS:-20}"
    else
        log "ERROR" "[L3] Restart Docker daemon fallito"
    fi
}

# ------------------------------------------------------------------------------
# L4 — reboot host, ultima istanza
# ------------------------------------------------------------------------------

remediate_level4() {
    [[ "$SH_L4_REBOOT_ENABLED" == true ]] && sh_can_act || return 1
    local check_name="$1"
    local tipo="$2"
    local target="$3"
    local extra="$4"

    if ! is_critical_check "${check_name}"; then
        log "ERROR" "[L4] ${check_name}: non essenziale, reboot host negato"
        notify "critical" "${check_name}" "L4 raggiunto ma il check non è essenziale: reboot host negato."
        return 1
    fi

    # Prima verifica: se nel frattempo il problema è rientrato, cancella L4.
    if declare -F recheck_incident >/dev/null; then
        recheck_incident "${check_name}"
    else
        run_check "${tipo}" "${target}" "${extra}"
    fi
    local rc=$?
    if [ "${rc}" -eq 0 ]; then
        log "INFO" "[L4] ${check_name}: recuperato prima del reboot; escalation azzerata"
        escalation_reset_all "${check_name}"
        return 0
    elif [ "${rc}" -ge 2 ]; then
        log "WARN" "[L4] ${check_name}: stato non determinato; reboot sospeso"
        return 1
    fi

    local age
    age="$(first_failure_age_seconds "${check_name}")"
    if [ "${age}" -lt "${L3_MIN_PERSISTENCE_SECONDS}" ]; then
        log "WARN" "[L4] ${check_name}: persistenza insufficiente (${age}/${L3_MIN_PERSISTENCE_SECONDS}s)"
        return 1
    fi

    if ! network_action_safe; then
        log WARN "[L4] ${check_name}: osservazione rete non confermata o scaduta; reboot sospeso"
        return 1
    fi
    if ! host_quorum "$check_name" true; then
        set_current_level "$check_name" 3
        host_hold "$check_name"
        return 1
    fi
    if ! remote_safe_can_reboot; then
        notify "critical" "${check_name}" "Reboot necessario ma bloccato dai guardrail. Intervento manuale richiesto."
        return 1
    fi

    notify "critical" "${check_name}" "Ultima istanza: reboot host tra ${REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS}s. Il check verrà verificato di nuovo prima del reboot."
    log "ERROR" "[L4] ${check_name}: reboot host programmato tra ${REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS}s"

    sleep "${REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS}"

    # Seconda verifica immediatamente prima del reboot.
    if declare -F recheck_incident >/dev/null; then
        recheck_incident "${check_name}"
    else
        run_check "${tipo}" "${target}" "${extra}"
    fi
    rc=$?
    if [ "${rc}" -eq 0 ]; then
        log "INFO" "[L4] ${check_name}: recuperato durante pre-reboot; reboot annullato"
        escalation_reset_all "${check_name}"
        return 0
    elif [ "${rc}" -ge 2 ]; then
        log "WARN" "[L4] ${check_name}: stato non determinato al pre-reboot; reboot annullato"
        return 1
    fi

    if ! network_action_safe; then
        log WARN "[L4] ${check_name}: osservazione rete non piu valida; reboot annullato"
        return 1
    fi
    if ! host_quorum "$check_name" true || ! network_action_safe || ! remote_safe_can_reboot; then
        log WARN "[L4] $check_name: conferma finale mancante. Riavvio annullato."
        set_current_level "$check_name" 3
        return 1
    fi
    HOST_REBOOT_ATTEMPTED=true
    mark_remote_safe_reboot || { log ERROR '[L4] Stato non salvato. Riavvio annullato.'; return 1; }
    log "ERROR" "[L4] ${check_name}: REBOOT HOST in esecuzione"
    run_on_host /sbin/reboot
}

# ------------------------------------------------------------------------------
# Livello corrente
# ------------------------------------------------------------------------------

current_level_file_for() {
    echo "${STATE_DIR}/$1.current-level"
}

get_current_level() {
    local f
    f="$(current_level_file_for "$1")"
    if [ -f "${f}" ]; then cat "${f}"; else echo 1; fi
}

set_current_level() {
    state_write "$(current_level_file_for "$1")" "$2"
}

reset_current_level() {
    rm -f "$(current_level_file_for "$1")"
}

# ------------------------------------------------------------------------------
# Escalation
# ------------------------------------------------------------------------------

escalate() {
    [[ "$SH_REMEDIATION_ENABLED" == true ]] || return 0
    local check_name="$1"
    local tipo="$2"
    local target="$3"
    local extra="$4"
    local gruppo_compose="$5"

    local level
    level="$(get_current_level "${check_name}")"

    case "${level}" in
        1)
            local l1_count
            l1_count="$(state_record_failure "${check_name}-l1" "${LEVEL1_WINDOW_MINUTES}")"

            if [ "${l1_count}" -ge "${L1_NOTIFY_FROM_ATTEMPT:-2}" ]; then
                notify "warning" "${check_name}" "Check fallito (L1 ${l1_count}/${LEVEL1_MAX_ATTEMPTS}); verifica locale."
            else
                log "WARN" "[${check_name}] Primo fallimento: solo osservazione"
            fi

            remediate_level1 "${check_name}" "${tipo}" "${target}" "${gruppo_compose}"

            if [ "${l1_count}" -ge "${LEVEL1_MAX_ATTEMPTS}" ]; then
                state_reset "${check_name}-l1"
                set_current_level "${check_name}" 2
                log "WARN" "[${check_name}] L1 esaurito -> L2"
            fi
            ;;

        2)
            local l2_count
            if [[ -z "$gruppo_compose" ]];then
                log WARN "[L2] $check_name: nessun gruppo riavviabile, solo verifica."
                set_current_level "$check_name" 3
                return 0
            fi
            remediate_level2 "$check_name" "$gruppo_compose" "$tipo" "$target" "$extra" || return 1
            [[ "$L2_ATTEMPTED" == true ]] || return 0
            l2_count="$(state_record_failure "$check_name-l2" "$LEVEL2_WINDOW_MINUTES")" || return 1
            notify warning "$check_name" "L2 ($l2_count/$LEVEL2_MAX_ATTEMPTS), tentativo di riavvio del gruppo $gruppo_compose." || true

            if [ "${l2_count}" -ge "${LEVEL2_MAX_ATTEMPTS}" ]; then
                state_reset "${check_name}-l2"
                set_current_level "${check_name}" 3
                log "ERROR" "[${check_name}] L2 esaurito -> L3"
            fi
            ;;

        3)
            if [[ -f "${STATE_DIR}/manual-required.${check_name}" ]]; then
                manual_intervention_required "${check_name}" "Guasto persistente non essenziale: intervento manuale richiesto; reboot host non consentito."
                return
            fi
            local l3_count
            l3_count="$(state_record_failure "${check_name}-l3" "${LEVEL3_WINDOW_MINUTES}")"
            remediate_level3 "${check_name}" "${l3_count}"
            ;;

        4)
            remediate_level4 "${check_name}" "${tipo}" "${target}" "${extra}"
            ;;

        *)
            log "ERROR" "[${check_name}] Livello escalation non valido: ${level}; reset a L1"
            reset_current_level "${check_name}"
            ;;
    esac
}

# ------------------------------------------------------------------------------
# Reset completo a recupero
# ------------------------------------------------------------------------------

escalation_reset_all() {
    local check_name="$1"

    reset_current_level "${check_name}"
    rm -f -- "$STATE_DIR/host-streak.$check_name" "$STATE_DIR/host-wait.$check_name"
    state_reset "${check_name}-l1"
    state_reset "${check_name}-l2"
    state_reset "${check_name}-l3"
    state_reset "${check_name}-docker-ko"

    rm -f \
        "${STATE_DIR}/${check_name}.attempt-count" \
        "${STATE_DIR}/first-failure-ts.${check_name}" \
        "${STATE_DIR}/manual-required.${check_name}" \
        "${STATE_DIR}/manual-notified.${check_name}" \
        "${STATE_DIR}/notify-log.${check_name}" \
        "${STATE_DIR}/notify-debounce.${check_name}"
}

pdm_observe_restart() {
    [[ -d /run/pdm-report ]] || return 0
    timeout -k 1 3 python3 -IB "$SCRIPT_DIR/service_observe.py" "$1" "$2" || :
}
