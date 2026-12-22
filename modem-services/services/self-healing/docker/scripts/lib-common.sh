#!/bin/bash
# Funzioni condivise. Da source; API originali conservate.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="$(cd "${SCRIPT_DIR}/../config" && pwd)"
declare -gA SH_CONFIG_ORIGINS=()
SH_POLICY_KEYS='ALLOW_STOPPED_CONTAINER_START REBOOT_ENABLED MIN_HOURS_BETWEEN_REBOOTS REMOTE_SAFE_CRITICAL_CHECKS REMOTE_SAFE_MAX_REBOOTS_24H ALLOW_DOCKER_DAEMON_RESTART ALLOW_NAT_REAPPLY ALLOW_PROTECTED_CONTAINER_RESTART'
for key in ${SH_POLICY_KEYS}; do
    [[ ! -v "${key}" ]] || SH_CONFIG_ORIGINS["${key}"]=environment
 done
source "${CONFIG_DIR}/settings.conf" || return 1
for key in ${SH_POLICY_KEYS}; do
    [[ -v "${key}" && -z "${SH_CONFIG_ORIGINS[${key}]:-}" ]] && SH_CONFIG_ORIGINS["${key}"]=settings.conf
 done
# L'origine deve essere osservabile anche con file assente: non confonderla
# con i default, che possono essere sovrascritti da settings.conf/ambiente.
SH_SAFETY_FILE="${CONFIG_DIR}/safety.conf"
SH_SAFETY_STATUS=missing
if [[ -e "${SH_SAFETY_FILE}" || -L "${SH_SAFETY_FILE}" ]]; then
    if [[ ! -f "${SH_SAFETY_FILE}" || ! -r "${SH_SAFETY_FILE}" ]]; then
        printf '[%s] [orchestrator] [ERROR] safety.conf non e un file leggibile: %s\n' \
            "$(date '+%d/%m/%Y %H:%M:%S')" "${SH_SAFETY_FILE}" >&2
        return 1
    fi
    source "${SH_SAFETY_FILE}" || return 1
    SH_SAFETY_STATUS=loaded
fi
for key in ${SH_POLICY_KEYS}; do
    [[ -v "${key}" && -z "${SH_CONFIG_ORIGINS[${key}]:-}" ]] && SH_CONFIG_ORIGINS["${key}"]=safety.conf
 done
SH_REAL_STATE_DIR="${STATE_DIR}"
STATE_DIR="${SH_STATE_DIR_OVERRIDE:-${STATE_DIR}}"
LOG_DIR="${SH_LOG_DIR_OVERRIDE:-${LOG_DIR}}"
[[ -z "${SH_LOG_DIR_OVERRIDE:-}" ]] || LOG_FILE="${LOG_DIR}/healing.log"
if [[ "${SH_CONFIG_ONLY:-false}" != true ]]; then
    mkdir -p "${STATE_DIR}" "${LOG_DIR}" || return 1
fi

log() {
    local level="${1^^}"; shift
    local component="${SH_LOG_COMPONENT:-}" message="$*" line
    case "${level}" in WARNING) level=WARN;; esac
    if [[ -z "${component}" ]]; then
        component="${0##*/}"; component="${component%.sh}"
        case "${component}" in healing-orchestrator) component=orchestrator;;
            watchdog|entrypoint) ;; *) component=self-healing;; esac
    fi
    # Ogni evento controllato occupa una riga, anche se il messaggio e multilinea.
    message="${message//$'\r'/}"
    message="${message//$'\n'/\\n}"
    line="[$(date '+%d/%m/%Y %H:%M:%S')] [${component}] [${level}] ${message}"
    if [[ "${SH_CONFIG_ONLY:-false}" != true ]]; then printf '%s\n' "${line}" >> "${LOG_FILE}"; fi
    printf '%s\n' "${line}"
}

# Lista esplicita: non stampare env, settings.conf o credenziali Telegram.
# Usa gli stessi default delle funzioni, senza assegnarli/modificare la politica.
print_effective_configuration() {
    sh_policy_report
    printf '%s\n' \
        'VERSION=2026.12.21-r10' \
        "SAFETY_STATUS=${SH_SAFETY_STATUS}" \
        "SAFETY_FILE=${SH_SAFETY_FILE}" \
        "NETWORK_CONNECT_TIMEOUT_SECONDS=${NETWORK_CONNECT_TIMEOUT_SECONDS:-10}" \
        "NETWORK_REQUEST_TIMEOUT_SECONDS=${NETWORK_REQUEST_TIMEOUT_SECONDS:-20}" \
        "NETWORK_SLOW_SECONDS=${NETWORK_SLOW_SECONDS:-5}" \
        "NETWORK_FAILURE_CONFIRMATIONS=${NETWORK_FAILURE_CONFIRMATIONS:-3}" \
        "NETWORK_SLOW_CONFIRMATIONS=${NETWORK_SLOW_CONFIRMATIONS:-2}" \
        "NETWORK_RECOVERY_CONFIRMATIONS=${NETWORK_RECOVERY_CONFIRMATIONS:-2}" \
        "NETWORK_SAMPLE_MAX_AGE_SECONDS=${NETWORK_SAMPLE_MAX_AGE_SECONDS:-600}" \
        "NETWORK_PROBE_MAX_URLS=${NETWORK_PROBE_MAX_URLS:-4}" \
        "NETWORK_FORCE_IPV4=${NETWORK_FORCE_IPV4:-true}" \
        "NETWORK_LOG_ALL_PROBES=${NETWORK_LOG_ALL_PROBES:-false}" \
        "DOCKER_QUERY_TIMEOUT_SECONDS=${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" \
        "RESTART_GRACE_SECONDS=${RESTART_GRACE_SECONDS:-90}" \
        "PROTECTED_CONTAINERS=${PROTECTED_CONTAINERS:-eth-server}" \
        "ALLOW_PROTECTED_CONTAINER_RESTART=${ALLOW_PROTECTED_CONTAINER_RESTART:-false}" \
        "ALLOW_NAT_REAPPLY=${ALLOW_NAT_REAPPLY:-false}" \
        "ALLOW_DOCKER_DAEMON_RESTART=${ALLOW_DOCKER_DAEMON_RESTART:-false}" \
        "ALLOW_STOPPED_CONTAINER_START=${ALLOW_STOPPED_CONTAINER_START:-true}" \
        "REBOOT_ENABLED=${REBOOT_ENABLED:-false}" \
        "MIN_HOURS_BETWEEN_REBOOTS=${MIN_HOURS_BETWEEN_REBOOTS:-4}" \
        "REMOTE_SAFE_CRITICAL_CHECKS=${REMOTE_SAFE_CRITICAL_CHECKS:-}" \
        "REMOTE_SAFE_MAX_REBOOTS_24H=${REMOTE_SAFE_MAX_REBOOTS_24H:-1}" \
        "REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS=${REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS:-30}" \
        "ORCHESTRATOR_INTERVAL=${ORCHESTRATOR_INTERVAL:-120}" \
        "HEALTH_MAX_AGE_SECONDS=${HEALTH_MAX_AGE_SECONDS:-240}"
    local key
    for key in ${SH_POLICY_KEYS}; do
        printf 'SOURCE_%s=%s\n' "${key}" "${SH_CONFIG_ORIGINS[${key}]:-embedded-default}"
    done
}
report_effective_configuration() {
    local effective previous=''
    effective="$(print_effective_configuration)"
    [[ ! -r "${STATE_DIR}/effective-config.txt" ]] || previous="$(cat "${STATE_DIR}/effective-config.txt")"
    [[ "${effective}" != "${previous}" ]] || return 0
    state_write "${STATE_DIR}/effective-config.txt" "${effective}" || return 1
    if [[ "${SH_SAFETY_STATUS}" == loaded ]]; then
        log INFO "Configurazione attiva"
    else
        log WARN "Configurazione: safety.conf ASSENTE in ${SH_SAFETY_FILE}; valori da settings.conf/ambiente o default incorporati"
    fi
    log INFO "Soglie rete: connessione=${NETWORK_CONNECT_TIMEOUT_SECONDS:-10}s; richiesta=${NETWORK_REQUEST_TIMEOUT_SECONDS:-20}s; lentezza>${NETWORK_SLOW_SECONDS:-5}s; conferme KO/lenta/recupero=${NETWORK_FAILURE_CONFIRMATIONS:-3}/${NETWORK_SLOW_CONFIRMATIONS:-2}/${NETWORK_RECOVERY_CONFIRMATIONS:-2}"
    log INFO "Protezioni orchestratore: container=${PROTECTED_CONTAINERS:-eth-server}; avvio/restart protetti=${ALLOW_PROTECTED_CONTAINER_RESTART:-false}; NAT=${ALLOW_NAT_REAPPLY:-false}; restart Docker=${ALLOW_DOCKER_DAEMON_RESTART:-false}; reboot=${REBOOT_ENABLED:-false}"
    log INFO "Reboot effettivo=${REBOOT_ENABLED:-false} (${SH_CONFIG_ORIGINS[REBOOT_ENABLED]:-default}); intervallo=${MIN_HOURS_BETWEEN_REBOOTS:-4}h (${SH_CONFIG_ORIGINS[MIN_HOURS_BETWEEN_REBOOTS]:-default}); massimo=${REMOTE_SAFE_MAX_REBOOTS_24H:-1}/24h; essenziali=${REMOTE_SAFE_CRITICAL_CHECKS:-}"
    if [[ "${ALLOW_PROTECTED_CONTAINER_RESTART:-false}" == true || "${ALLOW_NAT_REAPPLY:-false}" == true || "${ALLOW_DOCKER_DAEMON_RESTART:-false}" == true || "${REBOOT_ENABLED:-false}" == true ]]; then
        log INFO 'Remediation avanzate abilitate con guardrail attivi'
    fi
}

# Dati di stato scritti con rename nella stessa directory, mai source/eval.
state_write() {
    local dest="$1"; shift
    local tmp
    tmp="$(mktemp "${dest}.tmp.XXXXXX")" || return 1
    if ! printf '%s\n' "$*" > "${tmp}" || ! mv -f -- "${tmp}" "${dest}"; then
        rm -f -- "${tmp}"
        return 1
    fi
}
uint_or() {
    local value="${1:-}" default="${2:-0}"
    if [[ "${value}" =~ ^[0-9]{1,10}$ ]]; then
        printf '%s\n' "$((10#${value}))"
    else
        printf '%s\n' "${default}"
    fi
}
state_uint() {
    local value=""
    [[ ! -f "$1" ]] || IFS= read -r value < "$1" || true
    uint_or "${value}" "${2:-0}"
}
html_escape() {
    local value="$*"
    value="${value//&/\&amp;}"; value="${value//</\&lt;}"; value="${value//>/\&gt;}"
    printf '%s' "${value}"
}
valid_name() { [[ "${1:-}" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]; }

telegram_send_only() {
    local message="$1" code body rc
    [[ "${SH_DIAGNOSTIC:-false}" != true && "${TELEGRAM_ENABLED:-false}" == true ]] || return 1
    if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
        log WARN 'Telegram non configurato: invio non registrato come riuscito'
        return 1
    fi
    body="$(mktemp "${STATE_DIR}/telegram.XXXXXX")" || return 1
    code="$(timeout -k 2 "$(( ${TELEGRAM_TIMEOUT_SECONDS:-12}+2 ))" curl -q -s --connect-timeout "${TELEGRAM_CONNECT_TIMEOUT_SECONDS:-5}" \
        --max-time "${TELEGRAM_TIMEOUT_SECONDS:-12}" --max-filesize 65536 \
        -o "${body}" -w '%{http_code}' \
        --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
        --data-urlencode "text=${message}" --data-urlencode 'parse_mode=HTML' \
        "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" 2>/dev/null)"
    rc=$?
    if [[ "${rc}" -eq 0 && "${code}" == 200 ]] && grep -Eq '"ok"[[:space:]]*:[[:space:]]*true' "${body}"; then
        rm -f -- "${body}"
        return 0
    fi
    rm -f -- "${body}"
    log WARN "Invio Telegram fallito (curl=${rc}, HTTP=${code:-000}); stato non marcato come notificato"
    return 1
}

# Riepiloghi Telegram separati dagli avvisi operativi (ntfy).
# La variabile e locale alla chiamata: non riattiva Telegram per notify/recuperi.
telegram_summary_send() {
    TELEGRAM_ENABLED="${TELEGRAM_SUMMARY_ENABLED:-${TELEGRAM_ENABLED:-false}}" telegram_send_only "$@"
}


# Notification confirmation is separate from health and remediation state.
notification_observe_check() {
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    local name="$1" rc="$2" count=0 stamp=0 now file
    file="${STATE_DIR}/notification-failure.${name}"
    if (( rc != 1 )); then rm -f -- "${file}"; return 0; fi
    [[ ! -r "${file}" ]] || read -r count stamp < "${file}" || true
    count="$(uint_or "${count}")";stamp="$(uint_or "${stamp}")";now="$(date +%s)"
    if (( stamp == 0 || now < stamp || now-stamp > ${SH_NOTIFY_MAX_GAP_CYCLES:-3}*${ORCHESTRATOR_INTERVAL:-120} )); then count=0;fi
    (( count < ${SH_NOTIFY_CONFIRMATIONS:-2} )) && count=$((count+1))
    state_write "${file}" "${count} ${now}"
}
notification_check_confirmed() {
    local count=0 stamp=0 now
    [[ ! -r "${STATE_DIR}/notification-failure.$1" ]] || read -r count stamp < "${STATE_DIR}/notification-failure.$1" || true
    count="$(uint_or "${count}")";stamp="$(uint_or "${stamp}")";now="$(date +%s)"
    (( count >= ${SH_NOTIFY_CONFIRMATIONS:-2} && now >= stamp && now-stamp <= ${SH_NOTIFY_MAX_GAP_CYCLES:-3}*${ORCHESTRATOR_INTERVAL:-120} ))
}
notification_incident_confirmed() {
    local name members=''
    # Watchdog/network alerts retain their existing independent confirmations.
    declare -p INCIDENT_MEMBERS >/dev/null 2>&1 || return 0
    members="${INCIDENT_MEMBERS[$1]:-}"
    [[ -n "${members}" ]] || return 0
    for name in ${members}; do notification_check_confirmed "${name}" && return 0;done
    return 1
}

redact_probe_error() {
    sed -E \
      -e 's#([[:alpha:]][[:alnum:]+.-]*://)[^/@[:space:]]+:[^/@[:space:]]+@#\1[redacted]@#g' \
      -e 's#([Aa]uthorization:[[:space:]]*).*#\1[redacted]#g' \
      -e 's#([Bb]earer|[Bb]asic)[[:space:]]+[^[:space:]]+#\1 [redacted]#g' \
      -e 's#([Pp][Aa][Ss][Ss]([Ww][Oo][Rr][Dd])?|[Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Aa][Pp][Ii][_-]?[Kk][Ee][Yy]|[Cc][Oo][Oo][Kk][Ii][Ee])([" ]*[:=][" ]*)[^&[:space:]"<>]+#\1\3[redacted]#g'
}
capture_failed_probe() {
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    local name="$1" kind="$2" target="$3" reason="$4" detail="${5:-}" format file body LC_ALL=C
    valid_name "${name}" || return 1
    if [[ "${kind}" == container_healthy ]]; then
        format='Container={{.Name}} Id={{.Id}} Status={{.State.Status}}{{println}}{{if .State.Health}}Health={{.State.Health.Status}}{{println}}{{range .State.Health.Log}}{{if ne (printf "%v" .ExitCode) "0"}}Start={{.Start}} End={{.End}} ExitCode={{.ExitCode}}{{println}}{{.Output}}{{println}}{{end}}{{end}}{{end}}'
        if ! detail="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" docker inspect --format "${format}" "${target}" 2>&1)";then
            detail="Dettaglio Docker non disponibile; motivo osservato: ${reason}"
        fi
    fi
    file="${STATE_DIR}/probe-failures/${name}.log"
    if [[ "${kind}" == container_healthy && "${detail}" != *ExitCode=* && -f "${file}" ]];then return 0;fi
    mkdir -p "${STATE_DIR}/probe-failures" || return 1
    chmod 700 "${STATE_DIR}/probe-failures" || return 1
    body="$(printf 'ObservedUTC=%s\nCheck=%s Type=%s Target=%s\nReason=%s\n%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "${name}" "${kind}" "${target}" "${reason}" "${detail}" | redact_probe_error)" || return 1
    body="${body:0:16384}"
    (umask 077;state_write "${file}" "${body}") || return 1
    chmod 600 "${file}"
}

NOTIFY_DEBOUNCE_FILE="${STATE_DIR}/notify-debounce"
# Filtro di sola lettura. Il marker viene aggiornato SOLO dopo l'invio.
notify_debounce_filter() {
    local name="$1" key="$2" last=0 prev="" now
    local f="${NOTIFY_DEBOUNCE_FILE}.${name}"
    [[ ! -f "${f}" ]] || read -r last prev < "${f}" || true
    last="$(uint_or "${last}")"; now="$(date +%s)"
    [[ "${prev}" != "${key}" || $((now-last)) -lt 0 || $((now-last)) -ge "${SUMMARY_DEBOUNCE_SECONDS:-300}" ]]
}
ntfy_send() {
    [[ "${SH_NTFY_ENABLED:-true}" == true ]] || return 1
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 1
    [[ -r /self-healing/config/ntfy-private.conf ]] || return 1
    local clean
    clean="$(printf '%s' "$1" | sed 's/<[^>]*>//g')"
    printf '%s' "$clean" | curl --silent --show-error --fail --connect-timeout "${SH_NTFY_CONNECT_TIMEOUT_SECONDS:-5}" --max-time "${SH_NTFY_TIMEOUT_SECONDS:-15}" --config /self-healing/config/ntfy-private.conf --data-binary @- --output /dev/null
}

telegram_send() {
    local telegram_ok=false ntfy_ok=false
    telegram_send_only "$@" && telegram_ok=true
    ntfy_send "$1" && ntfy_ok=true
    [[ "$telegram_ok" == true || "$ntfy_ok" == true ]]
}

notify() {
    local severity="$1" name="$2" message="$3" level=1 key emoji
    if [[ "${severity}" != info ]] && ! notification_incident_confirmed "${name}";then return 1;fi
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    level="$(get_current_level "${name}" 2>/dev/null)" || level=1
    key="${severity}:${level}"
    local previous=''
    [[ ! -f "${STATE_DIR}/notify-log.${name}" ]] || IFS= read -r previous < "${STATE_DIR}/notify-log.${name}" || true
    if [[ "${previous}" != "${key}" ]]; then
        log "${severity^^}" "[${name}] ${message}"
        state_write "${STATE_DIR}/notify-log.${name}" "${key}" || return 1
    fi
    notify_debounce_filter "${name}" "${key}" || return 0
    case "${severity}" in critical) emoji='🔴';; warning) emoji='⚠️';; *) emoji='ℹ️';; esac
    if telegram_send "${emoji} <b>${severity^^}</b> [$(html_escape "${name}")]
$(html_escape "${message}")
<code>$(date '+%d/%m/%Y %H:%M:%S')</code>"; then
        if [[ "${severity}" != info ]];then state_write "${STATE_DIR}/notification-alerted.${name}" 1 || return 1;fi
        state_write "${NOTIFY_DEBOUNCE_FILE}.${name}" "$(date +%s) ${key}"
    else
        return 1
    fi
}

state_file_for() { printf '%s/%s.state\n' "${STATE_DIR}" "$1"; }
state_record_failure() {
    local name="$1" window="$2" f now first=0 count=0
    f="$(state_file_for "${name}")"; now="$(date +%s)"
    [[ ! -f "${f}" ]] || read -r first count < "${f}" || true
    first="$(uint_or "${first}")"; count="$(uint_or "${count}")"
    if (( first == 0 || now < first || now-first > window*60 )); then
        first="${now}"; count=1
    else
        count=$((count+1))
    fi
    state_write "${f}" "${first} ${count}" || return 1
    printf '%s\n' "${count}"
}
state_reset() { rm -f -- "$(state_file_for "$1")"; }

REBOOT_MARKER="${STATE_DIR}/last-self-reboot"
can_reboot() {
    [[ "${REBOOT_ENABLED:-false}" == true ]] || return 1
    local last now
    last="$(state_uint "${REBOOT_MARKER}")"; now="$(date +%s)"
    (( last == 0 || (now >= last && now-last >= ${MIN_HOURS_BETWEEN_REBOOTS:-4}*3600) ))
}
mark_reboot() { state_write "${REBOOT_MARKER}" "$(date +%s)"; }

# Docker restituisce RFC3339 UTC; mantiene compatibilità con awk BusyBox.
timestamp_epoch() {
    local stamp="$1"
    [[ "${stamp}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z$ ]] || return 1
    TZ=UTC awk -v s="${stamp}" 'BEGIN {
        sub(/\.[0-9]+Z$/, "Z", s); sub(/Z$/, "", s); gsub(/[-:T]/," ",s)
        split(s,a," "); if(a[1]<1970 || a[2]<1 || a[3]<1) exit 1
        t=mktime(s); if(t<=0) exit 1; printf "%.0f\n",t
    }'
}
container_uptime() {
    local started ts now elapsed
    started="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" docker inspect --format '{{.State.StartedAt}}' "$1" 2>/dev/null)" || { printf 'N/A'; return 1; }
    ts="$(timestamp_epoch "${started}")" || { printf 'N/A'; return 1; }
    now="$(date +%s)"; elapsed=$((now-ts))
    if (( elapsed < 0 )); then printf 'N/A'; return 1
    elif (( elapsed >= 86400 )); then printf '%sg %sh' "$((elapsed/86400))" "$((elapsed%86400/3600))"
    elif (( elapsed >= 3600 )); then printf '%sh %sm' "$((elapsed/3600))" "$((elapsed%3600/60))"
    else printf '%sm' "$((elapsed/60))"; fi
}
cleanup_orphaned_state() {
    local name tipo target extra gruppo f base key active='|' containers='|' count=0
    [[ -r "${CHECKS_FILE:-}" ]] || return 0
    while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
        [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
        active+="${name}|"
        if [[ "${tipo}" == container_* ]]; then containers+="${target}|"; fi
        local svc
        local -a services=()
        IFS=',' read -ra services <<< "${gruppo}"
        for svc in "${services[@]}"; do svc="${svc//[[:space:]]/}"; containers+="${svc}|"; done
    done < "${CHECKS_FILE}"
    for f in "${STATE_DIR}"/*.current-level "${STATE_DIR}"/*.attempt-count \
        "${STATE_DIR}"/*.state "${STATE_DIR}"/first-failure-ts.* \
        "${STATE_DIR}"/notify-debounce.* "${STATE_DIR}"/recovery-debounce.* \
        "${STATE_DIR}"/cooldown.* "${STATE_DIR}"/pending-recovery.* \
        "${STATE_DIR}"/manual-required.* "${STATE_DIR}"/manual-notified.* \
        "${STATE_DIR}"/notify-log.* "${STATE_DIR}"/check-status.* "${STATE_DIR}"/restart-observed.*; do
        [[ -f "${f}" && ! -L "${f}" ]] || continue
        base="${f##*/}"; key=''
        case "${base}" in
            *.tmp.*) continue;;
            *.current-level) key="${base%.current-level}";;
            *.attempt-count) key="${base%.attempt-count}";;
            *.state) key="${base%.state}"; key="${key%-l1}"; key="${key%-l2}"; key="${key%-l3}"; key="${key%-docker-ko}";;
            first-failure-ts.*) key="${base#first-failure-ts.}";;
            notify-debounce.*) key="${base#notify-debounce.}";;
            recovery-debounce.*) key="${base#recovery-debounce.}";;
            pending-recovery.*) key="${base#pending-recovery.}";;
            manual-required.*) key="${base#manual-required.}";;
            manual-notified.*) key="${base#manual-notified.}";;
            notify-log.*) key="${base#notify-log.}";;
            check-status.*) key="${base#check-status.}";;
            restart-observed.*)
                key="${base#restart-observed.}"
                [[ "${containers}" == *"|${key}|"* ]] && continue;;
            cooldown.*)
                key="${base#cooldown.}"
                [[ "${containers}" == *"|${key}|"* ]] && continue;;
        esac
        # Namespace interno riservato; non è una riga mancante in checks.conf.
        case "${key}" in network-egress|docker-daemon|summary|heartbeat|watchdog) continue;; esac
        if [[ -n "${key}" && "${active}" != *"|${key}|"* ]]; then
            rm -f -- "${f}"; count=$((count+1))
        fi
    done
    (( count == 0 )) || log INFO "Puliti ${count} file di stato orfani"
    return 0
}
set_restart_cooldown() { state_write "${STATE_DIR}/cooldown.$1" "$(date +%s)"; }
check_restart_cooldown() {
    local ts now
    ts="$(state_uint "${STATE_DIR}/cooldown.$1")"; now="$(date +%s)"
    if (( ts > 0 && (now < ts || now-ts < ${RESTART_COOLDOWN_SECONDS:-150}) )); then return 0; fi
    rm -f -- "${STATE_DIR}/cooldown.$1"
    return 1
}

# === Notifiche e stato consegnato ===
# Lo stato osservato non è lo stato consegnato a Telegram.
# Summary: ricostruisce sempre l'ultimo stato e ritenta finché inviato.
# Recuperi dei singoli check: piccola coda persistente per check.

update_public_ip_from_probe() {
    local last='' change=0 now age
    PUBLIC_IP='?'; IP_CHANGE_INFO='non verificato'; now="$(date +%s)"
    [[ ! -f "${STATE_DIR}/last-public-ip" ]] || read -r last < "${STATE_DIR}/last-public-ip" || true
    change="$(state_uint "${STATE_DIR}/last-ip-change-ts")"
    if [[ -n "${NETWORK_PUBLIC_IP:-}" ]] && valid_ipv4 "${NETWORK_PUBLIC_IP}"; then
        PUBLIC_IP="${NETWORK_PUBLIC_IP}"
        if [[ "${PUBLIC_IP}" != "${last}" ]]; then
            state_write "${STATE_DIR}/last-public-ip" "${PUBLIC_IP}"
            state_write "${STATE_DIR}/last-ip-change-ts" "${now}"
            change="${now}"
        fi
        age=$((now-change)); (( age >= 0 )) || age=0
        IP_CHANGE_INFO="verificato in questo ciclo; ultimo cambio $((age/3600))h $((age%3600/60))m fa"
    elif valid_ipv4 "${last}"; then
        PUBLIC_IP="${last}"; IP_CHANGE_INFO='ultimo IP memorizzato, NON verificato in questo ciclo'
    fi
}

queue_recovery() {
    local name="$1" tipo="$2" target="$3" prev="$4"
    [[ -f "${STATE_DIR}/notification-alerted.${name}" ]] || return 0
    state_write "${STATE_DIR}/pending-recovery.${name}" "✅ <b>Risolto</b> $(html_escape "${name}")
<b>Tipo:</b> $(html_escape "${tipo}")
<b>Target:</b> $(html_escape "${target}")
<b>Livello raggiunto:</b> L${prev} prima del recupero"
}
flush_recoveries() {
    local f name last now message
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    for f in "${STATE_DIR}"/pending-recovery.*; do
        [[ -f "${f}" && ! -L "${f}" ]] || continue
        name="${f##*/pending-recovery.}"
        # A pending recovery is valid only if every check in the incident is healthy.
        local member resolved=true
        for member in ${INCIDENT_MEMBERS[$name]:-$name}; do
            [[ "${CHECK_RESULTS[$member]:-2}" == 0 ]] || resolved=false
        done
        [[ "$resolved" == true ]] || continue
        [[ "${CHECK_RESULTS[${name}]:-2}" == 0 ]] || continue
        last="$(state_uint "${STATE_DIR}/recovery-debounce.${name}")"; now="$(date +%s)"
        # Confirmed recovery bypasses debounce; successful delivery is deduplicated.
        message="$(cat "${f}")"
        if telegram_send "${message}"; then
            state_write "${STATE_DIR}/recovery-debounce.${name}" "$(date +%s)" || continue
            rm -f -- "${f}" "${STATE_DIR}/notification-alerted.${name}"
        fi
    done
}

build_service_list() {
    local name tipo target extra gruppo icon output='' seen='|' status stamp ts elapsed uptime now
    now="$(date +%s)"
    while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]]; do
        [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
        status="${CHECK_RESULTS[${name}]:-2}"
        case "${status}" in 0) icon='🟢';; 1) icon='🔴';; *) icon='🟡';; esac
        case "${tipo}" in
            container_running|container_healthy)
                [[ "${seen}" != *"|${target}|"* ]] || continue
                seen+="${target}|"; uptime='N/A'
                stamp="${SERVICE_STARTED[${target}]:-}"
                if ts="$(timestamp_epoch "${stamp}")"; then
                    elapsed=$((now-ts)); (( elapsed >= 0 )) || elapsed=0
                    if (( elapsed>=86400 )); then uptime="$((elapsed/86400))g $((elapsed%86400/3600))h"
                    elif (( elapsed>=3600 )); then uptime="$((elapsed/3600))h $((elapsed%3600/60))m"
                    else uptime="$((elapsed/60))m"; fi
                fi
                output+="${icon} <b>$(html_escape "${target}")</b> · ${uptime}"$'\n';;
            tcp_port) output+="${icon} porta $(html_escape "${target}")"$'\n';;
            wan_policy) output+="${icon} guard WAN IPv4/IPv6 (regole, non prova esterna)"$'\n';;
            nat_rule) output+="${icon} NAT $(html_escape "${target}")"$'\n';;
            http_endpoint) output+="${icon} $(html_escape "${name}")"$'\n';;
        esac
    done < "${CHECKS_FILE}"
    printf '%s' "${output}"
}

publish_summary() {
    local signature="$1" eligible="$2" message="$3" pending="${4:-0}" observed="${5:-$1}" last='' last_time=0 now urgent=false name old_ko new_ko old_nd old_network new_network
    state_write "${STATE_DIR}/last-observed-status" "${observed}" || return 1
    [[ "${SH_DIAGNOSTIC:-false}" != true ]] || return 0
    [[ ! -f "${STATE_DIR}/last-notified-summary-telegram" ]] || IFS= read -r last < "${STATE_DIR}/last-notified-summary-telegram" || true
    old_ko="${last#*;KO=}";old_ko="${old_ko%%;*}";old_nd="${last#*;ND=}";old_nd="${old_nd%%;*}"
    new_ko="${signature#*;KO=}";new_ko="${new_ko%%;*}"
    old_network="${last%%;*}";new_network="${signature%%;*}"
    if [[ -n "${last}" ]];then
        local -a names=()
        IFS=',' read -ra names <<< "${old_ko},${old_nd}"
        for name in "${names[@]}";do
            [[ -z "${name}" ]] || [[ "${CHECK_RESULTS[${name}]:-2}" != 0 ]] || urgent=true
        done
        IFS=',' read -ra names <<< "${new_ko}"
        for name in "${names[@]}";do
            [[ -z "${name}" || ",${old_ko}," == *",${name},"* ]] || urgent=true
        done
        if [[ "${old_network}" != "${new_network}" && ( "${new_network}" == OK || "${new_network}" == UNREACHABLE || "${new_network}" == SLOW ) ]];then urgent=true;fi
    elif [[ -n "${new_ko}" ]];then urgent=true;fi
    if [[ "${urgent}" != true && ( "${eligible}" != true || "${pending}" != 0 ) ]];then return 0;fi
    if [[ "${signature}" == "${last}" ]]; then log INFO 'Stato invariato rispetto all’ultimo riepilogo Telegram consegnato'; return 0; fi
    now="$(date +%s)"; last_time="$(state_uint "${STATE_DIR}/summary-debounce-telegram")"
    if [[ "${urgent}" != true ]] && (( last_time > 0 && now >= last_time && now-last_time < ${SUMMARY_DEBOUNCE_SECONDS:-300} )); then
        log INFO 'Cambio di stato in attesa: intervallo minimo tra riepiloghi Telegram ancora attivo'; return 0
    fi
    if telegram_summary_send "${message}"; then
        # Persisti prima la firma: duplicazione possibile su crash, mai falso ACK.
        state_write "${STATE_DIR}/last-notified-summary-telegram" "${signature}" || return 1
        state_write "${STATE_DIR}/summary-debounce-telegram" "$(date +%s)" || return 1
        log INFO 'Riepilogo Telegram consegnato'
    else log WARN 'Riepilogo Telegram non consegnato: sarà rivalutato al prossimo ciclo'; fi
}

send_status_notifications() {
    local description signature checks_signature eligible=true title now message services
    local observed_ko="${FAILED_NAMES}" observed_nd="${UNKNOWN_NAMES}" pending=0 name tipo target extra gruppo rc key
    local -A observed_results=()
    for name in "${!CHECK_RESULTS[@]}";do observed_results["${name}"]="${CHECK_RESULTS[${name}]}";done
    # Local presentation only: the controller's raw health/remediation is intact.
    local -A CHECK_RESULTS=()
    local total_failed=0 total_unknown=0 total_failed_incidents=0 FAILED_NAMES='' UNKNOWN_NAMES='' FAILED_LINES='' UNKNOWN_LINES=''
    local -A notification_incidents=()
    local maintenance_names=''
    while IFS='|' read -r name tipo target extra gruppo || [[ -n "${name}" ]];do
        [[ -z "${name}" || "${name}" =~ ^[[:space:]]*# ]] && continue
        rc="${observed_results[${name}]:-2}"
        if (( rc == 1 )) && ! notification_check_confirmed "${name}";then
            rc=2;pending=$((pending+1));UNKNOWN_LINES+="🟡 $(html_escape "${name}"): in conferma (soglia ${SH_NOTIFY_CONFIRMATIONS:-2})"$'\n'
        elif (( rc == 1 ));then
            total_failed=$((total_failed+1));FAILED_NAMES+="${name},"
            key="${CHECK_INCIDENT[${name}]:-${name}}"
            if [[ -z "${notification_incidents[${key}]:-}" ]];then notification_incidents["${key}"]=1;total_failed_incidents=$((total_failed_incidents+1));fi
            FAILED_LINES+="❌ $(html_escape "${name}"): $(html_escape "${CHECK_REASONS[${name}]:-guasto-confermato}")"$'\n'
        elif (( rc == 2 )) && [[ "${CHECK_REASONS[$name]:-}" == ddns-propagazione ]]; then
            pending=$((pending+1)); UNKNOWN_LINES+="🟡 $name in assestamento dopo cambio IP"$'\n'
        elif (( rc == 2 ));then UNKNOWN_LINES+="🟡 $(html_escape "${name}"): verifica non determinata"$'\n'
        elif (( rc == 3 ));then maintenance_names+="${name},";fi
        CHECK_RESULTS["${name}"]="${rc}"
        if (( rc == 2 ));then total_unknown=$((total_unknown+1));UNKNOWN_NAMES+="${name},";fi
    done < "${CHECKS_FILE}"
    description="$(network_description)"; now="$(date '+%d/%m/%Y %H:%M')"
    # Aggiorna il riepilogo anche quando cambia la copertura dei controlli.
    # Commenti e righe vuote non sono cambiamenti di stato da notificare.
    checks_signature="$(awk -F'|' 'NF && $1 !~ /^[[:space:]]*#/ {print $1 "|" $2 "|" $3 "|" $4 "|" $5}' "${CHECKS_FILE}" | sha256sum | awk '{print $1}')"
    signature="${NETWORK_STATE};KO=${FAILED_NAMES};ND=${UNKNOWN_NAMES};MAINT=${maintenance_names};CHECKS=${checks_signature}"
    if (( total_failed == 0 && total_unknown == 0 )); then
        case "${NETWORK_STATE}" in SUSPECT|RECOVERING|UNKNOWN) eligible=false;; esac
    fi
    if [[ "${NETWORK_STATE}" == OK ]] && (( total_failed == 0 && total_unknown == 0 && ${total_maintenance:-0} == 0 )); then
        title='✅ <b>Sistema OK</b>'
    elif [[ "${NETWORK_STATE}" == OK ]] && (( ${total_maintenance:-0} > 0 && total_failed == 0 && total_unknown == 0 )); then title='⏸ <b>Manutenzione attiva</b>'
    elif [[ "${NETWORK_STATE}" == UNREACHABLE ]]; then title='⚠️ <b>Verifiche esterne fallite, confermate</b>'
    elif [[ "${NETWORK_STATE}" == SLOW ]]; then title='⚠️ <b>Rete raggiungibile ma lenta</b>'
    else title='⚠️ <b>Sistema da verificare</b>'; fi
    message="${title} — ${now}
<b>Check:</b> ${total_checks} totali · ${total_failed} falliti · ${total_unknown} non determinati/in grazia · ${total_maintenance:-0} manutenzione · ${total_failed_incidents:-0} incidenti
<b>Rete:</b> $(html_escape "${description}")
${FAILED_LINES}${UNKNOWN_LINES}${OK_LINES}
<b>Remediation:</b> solo mirata; protezioni rete attive. NAT e riavvio API Podman: $(html_escape "${ALLOW_NAT_REAPPLY:-false}/${ALLOW_DOCKER_DAEMON_RESTART:-false}")
<b>Uptime Pi:</b> ${SYSTEM_UPTIME_STR}
<b>IP:</b> <code>${PUBLIC_IP}</code> · $(html_escape "${IP_CHANGE_INFO}")"
    publish_summary "${signature}" "${eligible}" "${message}" "${pending}" "${NETWORK_STATE};KO=${observed_ko};ND=${observed_nd};CHECKS=${checks_signature}"
    flush_recoveries
    # Heartbeat reale: verde solo se ANCHE la rete è OK e nessun check è ignoto.
    local hour today last_heartbeat=''
    hour=$((10#$(date +%H))); today="$(date +%Y%m%d)"
    [[ ! -f "${STATE_DIR}/last-heartbeat-telegram" ]] || read -r last_heartbeat < "${STATE_DIR}/last-heartbeat-telegram" || true
    if [[ "${SH_HEARTBEAT_ENABLED:-true}" == true ]] && (( pending == 0 && hour >= ${HEARTBEAT_HOUR:-8} )) && [[ "${last_heartbeat}" != "${today}" ]]; then
        services="$(build_service_list)"
        if [[ "${NETWORK_STATE}" == OK ]] && (( total_failed == 0 && total_unknown == 0 && ${total_maintenance:-0} == 0 )); then title='💚 <b>Heartbeat</b>'
        else title='💛 <b>Heartbeat · verifiche da controllare</b>'; fi
        if telegram_summary_send "${title} — ${now}
<b>Check:</b> ${total_checks} totali · ${total_failed} KO · ${total_unknown} non determinati/in grazia · ${total_maintenance:-0} manutenzione
<b>Rete:</b> $(html_escape "${description}")
<b>Uptime Pi:</b> ${SYSTEM_UPTIME_STR}
<b>IP:</b> <code>${PUBLIC_IP}</code> · $(html_escape "${IP_CHANGE_INFO}")

${services}"; then
            state_write "${STATE_DIR}/last-heartbeat-telegram" "${today}"
            log INFO 'Heartbeat giornaliero consegnato'
        else log WARN 'Heartbeat non consegnato: catch-up al prossimo ciclo'; fi
    fi
}
