#!/bin/bash
# ==============================================================================
# watchdog.sh — SOLO SENSORI
#
# Responsabilità:
#   - leggere Docker Health ufficiale di ddns-updater
#   - misurare IP pubblico / raggiungibilità esterna
#   - notificare cambio IP / degrado / recupero
#   - scrivere uno stato condiviso per l'orchestratore
#
# NON PUÒ:
#   - riavviare container
#   - riavviare Docker
#   - riapplicare NAT
#   - riavviare il Pi
#
# Single-writer policy: tutte le remediation appartengono all'orchestratore.
# ==============================================================================

if [ -f /self-healing/config/settings.conf ]; then
    source /self-healing/config/settings.conf
fi

if [ -f /self-healing/config/safety.conf ]; then
    source /self-healing/config/safety.conf
fi

DDNS_CONTAINER="${DDNS_CONTAINER:-ddns-updater}"
if [[ "${PDM_ENABLED_DDNS_UPDATER:-1}" == 0 ]]; then DDNS_CONTAINER=disabled; fi
IP_CHECK_URLS="${IP_CHECK_URLS:-${NETWORK_EGRESS_URLS:-https://api.ipify.org https://ifconfig.me https://icanhazip.com https://ipv4.icanhazip.com}}"

NETWORK_CONNECT_TIMEOUT_SECONDS="${NETWORK_CONNECT_TIMEOUT_SECONDS:-10}"
NETWORK_REQUEST_TIMEOUT_SECONDS="${NETWORK_REQUEST_TIMEOUT_SECONDS:-20}"
NETWORK_FAILURE_CONFIRMATIONS="${NETWORK_FAILURE_CONFIRMATIONS:-3}"
NETWORK_RECOVERY_CONFIRMATIONS="${NETWORK_RECOVERY_CONFIRMATIONS:-2}"
DOCKER_QUERY_TIMEOUT_SECONDS="${DOCKER_QUERY_TIMEOUT_SECONDS:-10}"

INTERVAL="${WATCHDOG_INTERVAL_SECONDS:-30}"

STATE_DIR="${STATE_DIR:-/var/lib/self-healing}"
WATCHDOG_STATE_FILE="${STATE_DIR}/watchdog.state"

LOG_FILE="${WATCHDOG_LOG_FILE:-/var/log/watchdog/watchdog.log}"
LOG_MAX_LINES="${WATCHDOG_LOG_MAX_LINES:-20000}"

TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}"
TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID:-}"
TELEGRAM_ENABLED="${SH_WATCHDOG_TELEGRAM_ENABLED:-${TELEGRAM_ENABLED:-false}}"
if [ -z "${TELEGRAM_BOT_TOKEN}" ] || [ -z "${TELEGRAM_CHAT_ID}" ]; then
    TELEGRAM_ENABLED=false
fi

last_public_ip=""
network_fail_samples=0
network_recovery_samples=0
network_state="UNKNOWN"
network_started_ts=0
LOG_WRITE_COUNT=0
# Validate even if Compose starts the reader before the first policy snapshot.
LOG_CHECK_EVERY="${SH_WATCHDOG_LOG_CHECK_EVERY:-100}"
TG_CONNECT="${SH_WATCHDOG_TELEGRAM_CONNECT_TIMEOUT_SECONDS:-5}"
TG_TIMEOUT="${SH_WATCHDOG_TELEGRAM_TIMEOUT_SECONDS:-6}"
[[ "$LOG_MAX_LINES" =~ ^[1-9][0-9]{2,6}$ ]] && (( LOG_MAX_LINES <= 1000000 )) || LOG_MAX_LINES=20000
[[ "$LOG_CHECK_EVERY" =~ ^[1-9][0-9]{0,4}$ ]] && (( LOG_CHECK_EVERY <= 10000 )) || LOG_CHECK_EVERY=100
[[ "$TG_CONNECT" =~ ^[1-9][0-9]?$ && "$TG_TIMEOUT" =~ ^[1-9][0-9]?$ ]] &&
    (( TG_CONNECT <= 30 && TG_CONNECT <= TG_TIMEOUT && TG_TIMEOUT <= 60 )) || TELEGRAM_ENABLED=false
[[ "$DDNS_CONTAINER" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$ ]] || DDNS_CONTAINER=ddns-updater

rotate_log_if_needed() {
    [ -f "${LOG_FILE}" ] || return 0
    local lines keep tmp
    lines="$(wc -l < "${LOG_FILE}" 2>/dev/null || echo 0)"
    if [ "${lines}" -gt "${LOG_MAX_LINES}" ]; then
        keep=$((LOG_MAX_LINES / 2))
        tmp="$(mktemp /tmp/watchdog-log.XXXXXX)" || return 1
        if tail -n "${keep}" "${LOG_FILE}" > "${tmp}"; then
            mv "${tmp}" "${LOG_FILE}"
        else
            rm -f "${tmp}"
            return 1
        fi
    fi
}

log() {
    local level="$1"; shift
    local msg="$*"
    local line="[$(date '+%d/%m/%Y %H:%M:%S')] [watchdog] [${level}] ${msg}"
    echo "${line}"
    mkdir -p "$(dirname "${LOG_FILE}")" 2>/dev/null || true
    echo "${line}" >> "${LOG_FILE}" 2>/dev/null || true
    LOG_WRITE_COUNT=$((LOG_WRITE_COUNT + 1))
    if [ $((LOG_WRITE_COUNT % LOG_CHECK_EVERY)) -eq 0 ]; then
        rotate_log_if_needed || true
    fi
}

telegram_send() {
    local message="$1"
    [ "${TELEGRAM_ENABLED}" = "true" ] || return 0
    local http_code
    http_code="$(
        timeout "$((TG_TIMEOUT+1))" curl -s \
            --connect-timeout "$TG_CONNECT" \
            --max-time "$TG_TIMEOUT" \
            -o /dev/null \
            -w '%{http_code}' \
            --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
            --data-urlencode "text=${message}" \
            --data-urlencode "parse_mode=HTML" \
            "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
            2>>"${LOG_FILE}"
    )"
    [ "${http_code}" = "200" ] && return 0
    log "WARN" "Invio Telegram fallito (HTTP ${http_code:-timeout})"
    return 1
}

check_ddns_health() {
    if [[ "$DDNS_CONTAINER" == disabled ]]; then echo disabled; return; fi
    local out running status health
    out="$(
        timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS}" \
        docker inspect \
        --format '{{.State.Running}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
        "${DDNS_CONTAINER}" 2>/dev/null
    )" || { echo unknown; return; }

    IFS='|' read -r running status health <<< "${out}"

    if [ "${running}" != "true" ]; then
        echo unhealthy
        return
    fi

    case "${health}" in
        healthy) echo healthy ;;
        unhealthy) echo unhealthy ;;
        starting) echo starting ;;
        none|'') echo running ;;
        *) echo unknown ;;
    esac
}

fetch_public_ip() {
    local url result
    local -a endpoints
    IFS=' ' read -ra endpoints <<< "$IP_CHECK_URLS"
    for url in "${endpoints[@]}"; do
        [[ "$url" =~ ^https://([a-zA-Z0-9][a-zA-Z0-9-]*\.)+[A-Za-z]{2,63}(/[a-zA-Z0-9_./-]*)?$ ]] || continue
        result="$(
            curl -4 -sS \
                --connect-timeout "${NETWORK_CONNECT_TIMEOUT_SECONDS}" \
                --max-time "${NETWORK_REQUEST_TIMEOUT_SECONDS}" \
                "${url}" 2>/dev/null
        )"
        if echo "${result}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
            printf '%s\n' "${result}"
            return 0
        fi
    done
    return 1
}

state_write_watchdog() {
    local ddns_health="$1"
    local public_ip="$2"
    local now tmp
    now="$(date +%s)"
    tmp="${WATCHDOG_STATE_FILE}.tmp.$$"
    {
        printf 'v1\n'
        printf 'observed_at=%s\n' "${now}"
        printf 'network_state=%s\n' "${network_state}"
        printf 'network_fail_samples=%s\n' "${network_fail_samples}"
        printf 'network_recovery_samples=%s\n' "${network_recovery_samples}"
        printf 'ddns_health=%s\n' "${ddns_health}"
        printf 'public_ip=%s\n' "${public_ip}"
        printf 'network_started_ts=%s\n' "${network_started_ts}"
    } > "${tmp}" && mv "${tmp}" "${WATCHDOG_STATE_FILE}"
}

handle_ip_change() {
    local ip="$1"
    [ -n "${ip}" ] || return 0
    [ "${ip}" != "${last_public_ip}" ] || return 0

    if [ -n "${last_public_ip}" ]; then
        local timestamp
        log "INFO" "IP pubblico cambiato: '${last_public_ip}' -> '${ip}'"
        timestamp="$(date '+%d/%m/%Y %H:%M')"
        telegram_send "🌐 <b>IP pubblico cambiato</b> — ${timestamp}

<b>Nuovo IP pubblico:</b> ${ip}
<b>Nota:</b> nessuna remediation eseguita dal watchdog" || true
    else
        log "INFO" "IP pubblico iniziale: ${ip}"
    fi

    last_public_ip="${ip}"
}

log "INFO" "avviato"
log "INFO" "modalita single-writer: watchdog solo sensore; nessuna remediation"
log "INFO" "soglie rete: KO=${NETWORK_FAILURE_CONFIRMATIONS}; recupero=${NETWORK_RECOVERY_CONFIRMATIONS}; intervallo=${INTERVAL}s"

while true; do
    ddns_health="$(check_ddns_health)"
    public_ip=""

    if public_ip="$(fetch_public_ip)"; then
        network_fail_samples=0

        if [ "${network_state}" = "SUSPECT" ] || [ "${network_state}" = "DEGRADED" ] || [ "${network_state}" = "RECOVERING" ]; then
            network_recovery_samples=$((network_recovery_samples + 1))
            if [ "${network_recovery_samples}" -ge "${NETWORK_RECOVERY_CONFIRMATIONS}" ]; then
                network_state="OK"
                network_recovery_samples=0
                network_started_ts=0
                log "INFO" "rete tornata stabile; recupero confermato"
                telegram_send "✅ <b>Rete ripristinata</b>

<b>Nota:</b> watchdog solo sensore; nessuna remediation eseguita" || true
            else
                network_state="RECOVERING"
                log "INFO" "rete in recupero: ${network_recovery_samples}/${NETWORK_RECOVERY_CONFIRMATIONS}"
            fi
        else
            network_state="OK"
            network_recovery_samples=0
        fi

        handle_ip_change "${public_ip}"
    else
        network_recovery_samples=0
        network_fail_samples=$((network_fail_samples + 1))
        [ "${network_started_ts}" -ne 0 ] || network_started_ts="$(date +%s)"

        if [ "${network_fail_samples}" -ge "${NETWORK_FAILURE_CONFIRMATIONS}" ]; then
            if [ "${network_state}" != "DEGRADED" ]; then
                network_state="DEGRADED"
                log "WARN" "degrado rete confermato: ${network_fail_samples}/${NETWORK_FAILURE_CONFIRMATIONS}"
                telegram_send "⚠️ <b>Degrado rete confermato</b>

<b>Conferme:</b> ${network_fail_samples}/${NETWORK_FAILURE_CONFIRMATIONS}
<b>Azione watchdog:</b> nessuna; remediation demandata all'orchestratore" || true
            fi
        else
            network_state="SUSPECT"
            log "WARN" "rete incerta: ${network_fail_samples}/${NETWORK_FAILURE_CONFIRMATIONS}"
        fi
    fi

    state_write_watchdog "${ddns_health}" "${public_ip}"

    sleep "${INTERVAL}"
done
