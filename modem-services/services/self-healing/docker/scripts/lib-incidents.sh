#!/bin/bash
# Multiple probes remain visible, but recovery state belongs to their service.
declare -gA CONTAINER_INCIDENT=() CHECK_INCIDENT=() CHECK_TYPES=() CHECK_TARGETS=() CHECK_EXTRAS=() CHECK_GROUPS=()
declare -gA INCIDENT_MEMBERS=() INCIDENT_FAILURES=() INCIDENT_UNKNOWNS=() INCIDENT_FIRST_FAILURE=()
declare -ga INCIDENT_ORDER=()

prepare_incidents() {
    local name tipo target extra gruppo owner key
    while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
        [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
        CHECK_TYPES["${name}"]="${tipo}"; CHECK_TARGETS["${name}"]="${target}"
        CHECK_EXTRAS["${name}"]="${extra}"; CHECK_GROUPS["${name}"]="${gruppo}"
        if [[ "${tipo}" == container_* && -z "${CONTAINER_INCIDENT[${target}]:-}" ]]; then
            CONTAINER_INCIDENT["${target}"]="${name}"
        fi
    done < "${CHECKS_FILE}"
    while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
        [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
        owner="${gruppo%%,*}"; owner="${owner//[[:space:]]/}"
        [[ "${tipo}" != container_* ]] || owner="${target}"
        key="${name}"
        if [[ "${tipo}" != dns_public_ipv4 && -n "${owner}" && -n "${CONTAINER_INCIDENT[${owner}]:-}" ]]; then key="${CONTAINER_INCIDENT[${owner}]}"; fi
        CHECK_INCIDENT["${name}"]="${key}"
        if [[ -z "${INCIDENT_MEMBERS[${key}]:-}" ]]; then INCIDENT_ORDER+=("${key}"); fi
        INCIDENT_MEMBERS["${key}"]+="${name} "
    done < "${CHECKS_FILE}"
}

record_check_observation() {
    local name="$1" rc="$2" reason="$3" key="${CHECK_INCIDENT[$1]}" previous='' value
    value="${rc}|${reason}"
    if [[ "${SH_DIAGNOSTIC}" != true ]]; then
        [[ ! -r "${STATE_DIR}/check-status.${name}" ]] || IFS= read -r previous < "${STATE_DIR}/check-status.${name}" || true
        [[ "${previous}" != "${value}" ]] || return 0
        state_write "${STATE_DIR}/check-status.${name}" "${value}" || return 1
    fi
    case "${rc}" in
        0) [[ -z "${previous}" || "${previous}" == 0\|* ]] || log INFO "Check RISOLTO: ${name} (incidente ${key})";;
        1) log WARN "Check FALLITO: ${name} (incidente=${key}, motivo=${reason})";;
        3) log INFO "Check IN MANUTENZIONE: ${name} (incidente=${key}, motivo=${reason}); nessuna azione";;
        2) log WARN "Check NON DETERMINATO: ${name} (incidente=${key}, motivo=${reason}); contatori invariati";;
    esac
}

process_incidents() {
    local key name failed unknown maintenance primary_unknown representative prev attempts
    total_failed_incidents=0
    SH_ACTIONS_THIS_CYCLE=0
    host_streaks || { log ERROR 'Impossibile aggiornare le conferme dei guasti host'; return 1; }
    for key in "${INCIDENT_ORDER[@]}"; do
        if declare -F cycle_progress >/dev/null; then cycle_progress || true; fi
        failed=0; unknown=0; maintenance=0; representative=''; primary_unknown=false
        for name in ${INCIDENT_MEMBERS[${key}]}; do
            case "${CHECK_RESULTS[${name}]:-2}" in
                1) failed=$((failed+1)); [[ -n "${representative}" ]] || representative="${name}";;
                2) unknown=$((unknown+1));;
                3) maintenance=$((maintenance+1));;
            esac
        done
        # Archive obsolete markers without generating a late recovery for old incidents.
        if [[ "$SH_DIAGNOSTIC" != true && "$failed" == 0 && "$unknown" == 0 && "$maintenance" == 0 &&
              -f "$STATE_DIR/notification-alerted.$key" && ! -e "$STATE_DIR/notify-log.$key" &&
              ! -e "$STATE_DIR/pending-recovery.$key" && ! -e "$STATE_DIR/$key.attempt-count" ]]; then
            mkdir -p "$STATE_DIR/old-alerts" || return 1
            mv -- "$STATE_DIR/notification-alerted.$key" "$STATE_DIR/old-alerts/$key.$(date +%s)" || return 1
        fi
        if (( maintenance > 0 )); then
            # Explicit pauses/stops terminate old remediation without a fake recovery.
            [[ "${SH_DIAGNOSTIC}" == true ]] || escalation_reset_all "${key}"
            continue
        fi
        if [[ "${CHECK_TYPES[${key}]}" == file_fresh ]];then
            # Backup age is notification-only, even if Docker is unavailable.
            [[ "${SH_DIAGNOSTIC}" != true ]] || continue
            reset_current_level "${key}"
            for level in l1 l2 l3 docker-ko;do state_reset "${key}-${level}";done
            rm -f -- "${STATE_DIR}/${key}.attempt-count" "${STATE_DIR}/first-failure-ts.${key}"
            if (( failed>0 ));then
                total_failed_incidents=$((total_failed_incidents+1))
                notify warning "${key}" 'La copia navigabile del modem non e verificata nelle ultime 36 ore. Nessuna azione sui servizi.' || true
            elif (( unknown==0 )) && [[ -f "$STATE_DIR/notify-log.$key" && -f "$STATE_DIR/notification-alerted.$key" ]]; then
                if notify info "${key}" 'La copia navigabile del modem e di nuovo aggiornata e verificata.';then
                    rm -f -- "$STATE_DIR/notification-alerted.$key"
                    escalation_reset_all "$key"
                fi
            elif (( unknown==0 ));then
                escalation_reset_all "$key"
            fi
            continue
        fi
        if (( failed == 0 && unknown == 0 )); then
            if [[ -f "$(current_level_file_for "${key}")" || ( -f "$STATE_DIR/notification-alerted.$key" && -f "$STATE_DIR/notify-log.$key" ) ]]; then
                prev="$(get_current_level "${key}")"
                log INFO "Incidente RISOLTO: ${key} (era L${prev}; tutte le sonde sane)"
                [[ "${SH_DIAGNOSTIC}" == true ]] || queue_recovery "${key}" "${CHECK_TYPES[$key]}" "${CHECK_TARGETS[$key]}" "${prev}"
            fi
            [[ "${SH_DIAGNOSTIC}" == true ]] || escalation_reset_all "${key}"
            continue
        fi
        (( failed > 0 )) || continue
        total_failed_incidents=$((total_failed_incidents+1))
        # A stopped/restarting Docker query or startup grace must not be bypassed
        # by a dependent port probe that happens to be closed at the same time.
        if [[ "${CHECK_TYPES[${key}]}" == container_* && "${CHECK_RESULTS[${key}]:-2}" == 2 ]]; then
            continue
        fi
        [[ "${SH_DIAGNOSTIC}" != true ]] || continue
        rm -f -- "${STATE_DIR}/pending-recovery.${key}"
        if [[ ! -f "${STATE_DIR}/manual-required.${key}" ]]; then
            attempts="$(state_uint "${STATE_DIR}/${key}.attempt-count")"
            state_write "${STATE_DIR}/${key}.attempt-count" "$((attempts+1))" || return 1
        fi
        [[ -f "${STATE_DIR}/first-failure-ts.${key}" ]] || state_write "${STATE_DIR}/first-failure-ts.${key}" "$(date +%s)" || return 1
        escalate "${key}" "${CHECK_TYPES[${representative}]}" "${CHECK_TARGETS[${representative}]}" "${CHECK_EXTRAS[${representative}]}" "${CHECK_GROUPS[${representative}]}" || true
    done
}

recheck_incident() {
    local key="$1" name rc failed=0 unknown=0
    for name in ${INCIDENT_MEMBERS[${key}]}; do
        if run_check "${CHECK_TYPES[${name}]}" "${CHECK_TARGETS[${name}]}" "${CHECK_EXTRAS[${name}]}"; then rc=0; else rc=$?; fi
        if (( rc == 3 ));then return 3
        elif (( rc == 2 )); then
            [[ "${name}" != "${key}" || "${CHECK_TYPES[${name}]}" != container_* ]] || return 2
            unknown=$((unknown+1))
        elif (( rc == 1 )); then failed=$((failed+1)); fi
    done
    (( failed == 0 )) || return 1
    (( unknown == 0 )) || return 2
    return 0
}

# Related service groups already describe which companions an operation affects.
# A paused/stopped primary suspends its companions too (e.g. a database restore).
propagate_maintenance_groups() {
    local changed=true name target owner related key
    while [[ "${changed}" == true ]];do
        changed=false
        for name in "${!CHECK_RESULTS[@]}";do
            [[ "${CHECK_TYPES[${name}]}" == container_* && "${CHECK_RESULTS[${name}]}" == 3 ]] || continue
            related="${CHECK_GROUPS[${name}]}";related="${related//,/ }"
            for target in ${related};do
                key="${CONTAINER_INCIDENT[${target}]:-}"
                [[ -n "${key}" && "${CHECK_RESULTS[${key}]:-2}" != 3 ]] || continue
                CHECK_RESULTS["${key}"]=3;CHECK_REASONS["${key}"]='dipendenza-in-manutenzione';changed=true
            done
        done
    done
}
