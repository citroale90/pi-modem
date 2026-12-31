#!/bin/bash
# self-healing pi-modem — 2026.12.21-r10
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="$(cd "${SCRIPT_DIR}/../config" && pwd)"
CHECKS_FILE="${CONFIG_DIR}/checks.conf"
SH_LOG_COMPONENT=orchestrator; SH_CONFIG_ONLY=false
DRY_RUN=false; CHECK_ONLY=false; SH_DIAGNOSTIC=false; DIAG_TMP=''; DYNAMIC_TMP=''
for arg in "$@"; do
    case "${arg}" in
        --dry-run) DRY_RUN=true; SH_DIAGNOSTIC=true;;
        --check-only) CHECK_ONLY=true; SH_DIAGNOSTIC=true;;
        --print-config) SH_CONFIG_ONLY=true;;
        --version) printf '%s\n' 'self-healing 2026.12.21-r10'; exit 0;;
        --help) printf '%s\n' 'Uso: healing-orchestrator.sh [--check-only | --dry-run | --print-config | --version]' 'Diagnostica: zero azioni e zero notifiche, stato temporaneo isolato.'; exit 0;;
        *) printf 'Argomento sconosciuto: %s\n' "${arg}" >&2; exit 2;;
    esac
done
cleanup() {
    if declare -F network_cleanup >/dev/null; then network_cleanup; fi
    [[ -z "${DYNAMIC_TMP}" ]] || rm -rf -- "${DYNAMIC_TMP}"
    [[ -z "${DIAG_TMP}" ]] || rm -rf -- "${DIAG_TMP}"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ "${SH_DIAGNOSTIC}" == true ]]; then
    DIAG_TMP="$(mktemp -d "${TMPDIR:-/tmp}/self-healing-diagnostic.XXXXXX")" || exit 2
    SH_STATE_DIR_OVERRIDE="${DIAG_TMP}/state"
    SH_LOG_DIR_OVERRIDE="${DIAG_TMP}/log"
fi
source "${SCRIPT_DIR}/lib-common.sh" || exit 2
source "${SCRIPT_DIR}/lib-checks.sh" || exit 2
source "${SCRIPT_DIR}/lib-remediation.sh" || exit 2
source "${SCRIPT_DIR}/lib-incidents.sh" || exit 2

validate_configuration() {
    local key value
    for key in CHECK_TIMEOUT_SECONDS NETWORK_CONNECT_TIMEOUT_SECONDS NETWORK_REQUEST_TIMEOUT_SECONDS \
        NETWORK_SLOW_SECONDS NETWORK_FAILURE_CONFIRMATIONS NETWORK_SLOW_CONFIRMATIONS NETWORK_RECOVERY_CONFIRMATIONS \
        NETWORK_SAMPLE_MAX_AGE_SECONDS NETWORK_PROBE_MAX_URLS DOCKER_QUERY_TIMEOUT_SECONDS DOCKER_CONFIRM_TIMEOUT_SECONDS \
        DOCKER_CONFIRM_ATTEMPTS DOCKER_CONFIRM_DELAY_SECONDS DOCKER_ACTION_TIMEOUT_SECONDS RESTART_GRACE_SECONDS \
        LOCAL_STOPPED_CONFIRMATIONS MAX_CONTAINER_ACTIONS_PER_CYCLE DOCKER_RESTART_COOLDOWN_SECONDS \
        TELEGRAM_CONNECT_TIMEOUT_SECONDS TELEGRAM_TIMEOUT_SECONDS LEVEL1_MAX_ATTEMPTS LEVEL2_MAX_ATTEMPTS \
        LEVEL1_WINDOW_MINUTES LEVEL2_WINDOW_MINUTES RESTART_COOLDOWN_SECONDS; do
        value="${!key:-}"
        [[ -n "${value}" ]] || continue
        if [[ ! "${value}" =~ ^[1-9][0-9]{0,5}$ ]]; then log ERROR "Parametro positivo non valido: ${key}"; return 1; fi
    done
    for key in TELEGRAM_ENABLED TELEGRAM_SUMMARY_ENABLED REBOOT_ENABLED ALLOW_PROTECTED_CONTAINER_RESTART ALLOW_NAT_REAPPLY \
        ALLOW_DOCKER_DAEMON_RESTART ALLOW_STOPPED_CONTAINER_START NETWORK_FORCE_IPV4 NETWORK_LOG_ALL_PROBES; do
        value="${!key:-false}"
        [[ "${value}" == true || "${value}" == false ]] || { log ERROR "Parametro booleano non valido: ${key}"; return 1; }
    done
    value="${HEARTBEAT_HOUR:-8}"
    [[ "${value}" =~ ^([0-9]|1[0-9]|2[0-3])$ ]] || { log ERROR 'HEARTBEAT_HOUR non valida'; return 1; }
    for key in SUMMARY_DEBOUNCE_SECONDS RECOVERY_DEBOUNCE_SECONDS; do
        value="${!key:-0}"
        [[ "${value}" =~ ^[0-9]{1,6}$ ]] || { log ERROR "Parametro non valido: ${key}"; return 1; }
    done
    (( ${NETWORK_CONNECT_TIMEOUT_SECONDS:-10} <= ${NETWORK_REQUEST_TIMEOUT_SECONDS:-20} )) || { log ERROR 'Timeout connessione superiore al timeout richiesta'; return 1; }
    (( ${NETWORK_PROBE_MAX_URLS:-4} <= 16 )) || { log ERROR 'Troppe sonde egress configurate'; return 1; }
}
source "$SCRIPT_DIR/lib-policy.sh" || exit 2
if ! sh_load_policy; then
    log ERROR "Configurazione .env non valida ($SH_POLICY_ERROR). Solo monitoraggio."
    if [[ "$SH_DIAGNOSTIC" == true || "$SH_CONFIG_ONLY" == true ]]; then
        printf 'POLICY_STATUS=invalid\nPOLICY_ERROR=%s\n' "$SH_POLICY_ERROR" >&2
        exit 2
    fi
fi
# One immutable snapshot per cycle for both policy and check generation.
catalog_dir="${PDM_CATALOG:-$CONFIG_DIR/catalog}"
if [[ -d "$catalog_dir" || -n "${PDM_CATALOG:-}" ]]; then
    DYNAMIC_TMP="$(mktemp -d "${TMPDIR:-/tmp}/catalog.XXXXXX")" || exit 2
    cp "$catalog_dir/services.env" "$catalog_dir/catalog.awk" "$DYNAMIC_TMP/" || exit 2
    awk -f "$DYNAMIC_TMP/catalog.awk" "$DYNAMIC_TMP/services.env" > "$DYNAMIC_TMP/services" || exit 2
    awk -v checks=1 -f "$DYNAMIC_TMP/catalog.awk" "$DYNAMIC_TMP/services.env" "$CHECKS_FILE" > "$DYNAMIC_TMP/checks.conf" || exit 2
    CHECKS_FILE="$DYNAMIC_TMP/checks.conf"
    MONITORED_CONTAINERS='' PROTECTED_CONTAINERS=''
    while IFS='|' read -r role physical flags probe rest; do
        if [[ "$probe" != off ]]; then
            MONITORED_CONTAINERS+="${MONITORED_CONTAINERS:+,}$physical"
        fi
        if [[ ",$flags," == *,protected,* ]]; then
            PROTECTED_CONTAINERS+="${PROTECTED_CONTAINERS:+ }$physical"
        fi
    done < "$DYNAMIC_TMP/services"
fi
validate_configuration || exit 2
if [[ "${SH_CONFIG_ONLY}" == true ]]; then
    print_effective_configuration
    exit 0
fi
[[ -r "${CHECKS_FILE}" ]] || { log ERROR "File check non leggibile: ${CHECKS_FILE}"; exit 2; }
if [[ "${SH_DIAGNOSTIC}" == true ]]; then
    # Copia solo file regolari: nessun lock/symlink reale e nessuna mutazione.
    for sf in "${SH_REAL_STATE_DIR}"/*; do
        [[ -f "${sf}" && ! -L "${sf}" && "${sf}" != *.lock ]] || continue
        cp -- "${sf}" "${STATE_DIR}/" || exit 2
    done
    TELEGRAM_ENABLED=false
    TELEGRAM_SUMMARY_ENABLED=false
    log INFO 'DIAGNOSTICA: stato isolato; nessuna azione e nessun Telegram'
else
    exec 200>"${STATE_DIR}/orchestrator.lock" || exit 2
    if ! flock -n 200; then log WARN 'Ciclo precedente ancora attivo: salto'; exit 75; fi
fi

log INFO '=== Ciclo di check avviato — 2026.12.21-r10 ==='
if [[ "${SH_DIAGNOSTIC}" != true ]]; then report_effective_configuration || exit 2; fi

# Merge sotto lock, file univoci e nomi verificati: niente /tmp condivisi fissi.
if [[ -z "$DYNAMIC_TMP" && -n "${MONITORED_CONTAINERS:-}" ]]; then
    DYNAMIC_TMP="$(mktemp -d "${STATE_DIR}/checks.XXXXXX")" || exit 2
    cp -- "${CHECKS_FILE}" "${DYNAMIC_TMP}/checks.conf" || exit 2
    CONTAINERS_IN_CONF="$(awk -F'|' '$2=="container_running" || $2=="container_healthy" {print $3}' "${CHECKS_FILE}")"
    IFS=',' read -ra CONTAINERS <<< "${MONITORED_CONTAINERS}"
    dynamic_count=0
    for container in "${CONTAINERS[@]}"; do
        container="${container//[[:space:]]/}"
        valid_name "${container}" || { log WARN 'Nome container dinamico non valido: ignorato'; continue; }
        grep -Fxq -- "${container}" <<< "${CONTAINERS_IN_CONF}" && continue
        # La vitalità dei processi di Termix è controllata in assenza di sonda nativa.
        printf '%s|container_healthy|%s||%s\n' "${container}" "${container}" "${container}" >> "${DYNAMIC_TMP}/checks.conf"
        CONTAINERS_IN_CONF+=$'\n'"${container}"; dynamic_count=$((dynamic_count+1))
    done
    CHECKS_FILE="${DYNAMIC_TMP}/checks.conf"
    if (( dynamic_count > 0 )); then
        log INFO "Monitoraggio dinamico: ${dynamic_count} container aggiuntivi rispetto ai check configurati"
    else
        log INFO 'Monitoraggio dinamico: nessun container aggiuntivo'
    fi
fi

# Validazione preventiva: non cancellare stato o eseguire azioni da config errata.
declare -A seen_checks=()
while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
    [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
    if ! valid_name "${name}" || [[ -n "${seen_checks[${name}]:-}" || -z "${target}" ]]; then log ERROR 'Nome check non valido, duplicato o target vuoto'; exit 2; fi
    case "${name}" in network-egress|docker-daemon|summary|heartbeat) log ERROR "Nome check riservato: ${name}"; exit 2;; esac
    seen_checks["${name}"]=1
    case "${tipo}" in container_running|container_healthy|tcp_port|http_endpoint|nat_rule|wan_policy|file_fresh|dns_public_ipv4) ;;
        observe_https|observe_expiry)
            [[ -z "$gruppo" ]] || { log ERROR "Sonda di osservazione con gruppo non ammesso"; exit 2; };; *) log ERROR "Tipo check non valido: ${tipo}"; exit 2;; esac
done < "${CHECKS_FILE}"

cycle_progress() {
    [[ "${SH_DIAGNOSTIC:-true}" != false || -z "${CYCLE_STARTED:-}" ]] && return 0
    local now
    now="$(date +%s)" || return 1
    state_write "${SELF_HEALING_PID_DIR:-/tmp/self-healing}/cycle-progress" "$$ $CYCLE_STARTED $now"
}
if [[ "$SH_DIAGNOSTIC" == false ]]; then
    CYCLE_STARTED="$(date +%s)"
    cycle_progress || log WARN 'Impossibile registrare avanzamento ciclo'
fi
prepare_incidents
# Gli osservatori non entrano in host_streaks, host_quorum o escalate.
declare -a OBSERVER_ORDER=()
split_observers || { log ERROR 'Sonde di osservazione collegate a incidenti attivi'; exit 2; }
cleanup_orphaned_state
network_observe || true
if [[ "$SH_DIAGNOSTIC" == false && "$DRY_RUN" == false && "$CHECK_ONLY" == false && -d /run/pdm-report ]]; then
    timeout -k 1 11 python3 -IB "$SCRIPT_DIR/service_observe.py" || log WARN 'Telemetria servizi non disponibile'
fi
cycle_progress || true
# Optional SQM-only band selection under the same lock. No host namespace
# access, USB reset or modem reconnection is enabled by this Compose profile.
if [[ "$SH_DIAGNOSTIC" == false && "$DRY_RUN" == false && "$CHECK_ONLY" == false &&
      "$WWAN_RECOVERY_ENABLED" == false && "$WWAN_BAND_POLICY" == adaptive &&
      "${SQM_ENABLED:-0}" == 1 && -n "${PDM_QMI_DEVICE:-}" ]]; then
    (
        source "$SCRIPT_DIR/lib-wwan.sh" && source "$SCRIPT_DIR/lib-bands.sh" &&
        source "$SCRIPT_DIR/lib-quality.sh" && source "$SCRIPT_DIR/lib-hierarchy.sh" || exit 1
        [[ "$PDM_QMI_DEVICE" == "/dev/$WWAN_CONTROL_PORT" ]] || exit 1
        PDM_BAND_ONLY=true
        WWAN_USB_PORT=auto
        wwan_select_port && wwan_links_ok || exit 1
        now=$(wwan_now) && boot=$(wwan_boot) || exit 1
        hierarchy_cycle
    ) || { rc=$?; [[ $rc == 10 ]] || log WARN '[Bande] Verifica Adaptive rinviata'; }
fi

# Cellular recovery runs under the orchestrator lock. Diagnostics never issue actions.
if [[ "$SH_DIAGNOSTIC" == false && "$DRY_RUN" == false && "$CHECK_ONLY" == false && "$WWAN_RECOVERY_ENABLED" == true ]]; then
    if source "$SCRIPT_DIR/lib-wwan.sh"; then
        # I due controlli usano la stessa porta verificata. Se la porta resta
        # indeterminata, wwan_paused blocca le azioni e interrompe le conferme.
        if ! wwan_select_port; then
            log WARN '[5G] Porta USB automatica non confermata, recupero cellulare sospeso per questo ciclo'
        elif ! (source "$SCRIPT_DIR/lib-rps.sh" && wwan_rps_cycle); then
            log WARN '[RPS] Configurazione RX non applicata, nessun riavvio'
        fi
        # La selezione delle bande precede il recupero del modulo. Se manca
        # il gestore, il recupero WWAN preesistente continua a funzionare.
        band_rc=0
        if source "$SCRIPT_DIR/lib-bands.sh"; then
            (band_cycle) || band_rc=$?
        else
            band_rc=1
        fi
        if (( band_rc != 0 && band_rc != 10 )); then
            log WARN '[Bande] Lettura incompleta, resta disponibile il recupero WWAN'
        fi
        if (( band_rc == 10 )); then
            REBOOT_ENABLED=false
            cycle_progress || true
        elif (wwan_cycle); then
            cycle_progress || true
            if ! source "$SCRIPT_DIR/lib-wwan-host.sh" || ! (rescue_cycle); then
                log WARN '[5G-Pi] Verifica incompleta, nessuna ulteriore azione sul Pi'
            fi
        else
            log WARN '[5G] Verifica sospesa per errore locale, nessuna ulteriore azione cellulare'
        fi
        if wwan_guard_host; then
            REBOOT_ENABLED=false
            log INFO '[5G] Periodo di stabilizzazione del modulo, riavvio host sospeso per questo ciclo'
        fi
    else
        log ERROR '[5G] Modulo di recupero non disponibile'
    fi
fi
SYSTEM_UPTIME_STR='?'
if read -r uptime_raw _ < /proc/uptime; then
    uptime_sec="${uptime_raw%%.*}"
    SYSTEM_UPTIME_STR="$((uptime_sec/86400))g $((uptime_sec%86400/3600))h $((uptime_sec%3600/60))m"
fi

total_checks=0; total_failed=0; total_unknown=0; total_maintenance=0
FAILED_LINES=''; UNKNOWN_LINES=''; OK_LINES=''; FAILED_NAMES=''; UNKNOWN_NAMES=''
declare -A CHECK_RESULTS=() CHECK_REASONS=() SERVICE_STARTED=() CHECK_DETAILS=()
while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
    [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
    cycle_progress || true
    if run_check "${tipo}" "${target}" "${extra}"; then rc=0; else rc=$?; fi
    CHECK_RESULTS["${name}"]="${rc}";CHECK_REASONS["${name}"]="${CHECK_REASON}";CHECK_DETAILS["${name}"]="${CHECK_DETAIL:-}"
    if [[ "${tipo}" == container_* ]]; then SERVICE_STARTED["${target}"]="${SNAP_STARTED:-}"; fi
done < "${CHECKS_FILE}"
propagate_maintenance_groups
# Evaluate dependent ports against their owner's maintenance/startup state before
# logging or notifying: one intentionally stopped service cannot create false alarms.
while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
    [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
    total_checks=$((total_checks+1));rc="${CHECK_RESULTS[${name}]}";key="${CHECK_INCIDENT[${name}]}"
    if [[ "${CHECK_TYPES[${key}]}" == container_* && "${name}" != "${key}" ]];then
        parent_rc="${CHECK_RESULTS[${key}]}"
        if (( parent_rc>=2 ));then rc="${parent_rc}";CHECK_REASONS["${name}"]="dipendenza-${CHECK_REASONS[${key}]}";CHECK_RESULTS["${name}"]="${rc}";fi
    fi
    CHECK_REASON="${CHECK_REASONS[${name}]}"
    notification_observe_check "${name}" "${rc}" || exit 2
    if (( rc == 1 ));then
        capture_failed_probe "${name}" "${tipo}" "${target}" "${CHECK_REASON}" "${CHECK_DETAILS[${name}]:-}" || log WARN "Dettaglio sonda non conservato: ${name}"
    fi
    record_check_observation "${name}" "${rc}" "${CHECK_REASON}" || exit 2
    if (( rc == 0 )); then
        OK_LINES+="✅ $(html_escape "${name}")"$'\n'
    elif (( rc == 3 ));then
        total_maintenance=$((total_maintenance+1))
        OK_LINES+="⏸ $(html_escape "${name}"): manutenzione"$'\n'
    elif (( rc == 2 )); then
        total_unknown=$((total_unknown+1)); UNKNOWN_NAMES+="${name},"
        UNKNOWN_LINES+="🟡 $(html_escape "${name}"): $(html_escape "${CHECK_REASON}")"$'\n'
    else
        total_failed=$((total_failed+1)); FAILED_NAMES+="${name},"
        FAILED_LINES+="❌ $(html_escape "${name}"): $(html_escape "${CHECK_REASON}") · incidente $(html_escape "${key}") · L$(get_current_level "${key}")"$'\n'
    fi
done < "${CHECKS_FILE}"
cycle_progress || true
process_incidents || exit 2
report_observers || exit 2
cycle_progress || true
log INFO "=== Ciclo completato: ${total_checks} check, ${total_failed} falliti, ${total_unknown} non determinati/in grazia, ${total_maintenance} in manutenzione; ${total_failed_incidents} incidenti (rete: ${NETWORK_STATE}) ==="
if [[ "${SH_DIAGNOSTIC}" == true ]]; then
    log INFO 'Diagnostica terminata: stato operativo e notifiche non modificati'
    # Compatibilità: la diagnostica completata termina con 0, anche con KO.
    # L’esito dei check è nel riepilogo, non equivale alla vitalità del processo.
    exit 0
fi
update_public_ip_from_probe
send_status_notifications
exit 0
