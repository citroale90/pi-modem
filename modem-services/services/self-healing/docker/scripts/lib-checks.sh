#!/bin/bash
# Exit: 0 OK, 1 guasto, 2 sconosciuto/in avvio, 3 manutenzione (pausa esplicita).
RESTART_GRACE_SECONDS="${RESTART_GRACE_SECONDS:-90}"
CHECK_REASON=''

container_snapshot() {
    local out
    SNAP_RUNNING=''; SNAP_STATUS=''; SNAP_HEALTH=''; SNAP_STARTED=''
    out="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" docker inspect --format \
        '{{.State.Running}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|{{.State.StartedAt}}' "$1" 2>/dev/null)" || {
        CHECK_REASON='docker-inspect-non-disponibile'; return 2;
    }
    IFS='|' read -r SNAP_RUNNING SNAP_STATUS SNAP_HEALTH SNAP_STARTED <<< "${out}"
    [[ "${SNAP_RUNNING}" == true || "${SNAP_RUNNING}" == false ]] || {
        CHECK_REASON='docker-inspect-non-valido'; return 2;
    }
}

snapshot_recent() {
    [[ "${SNAP_RUNNING:-false}" == true ]] || return 1
    local ts now elapsed
    ts="$(timestamp_epoch "${SNAP_STARTED}")" || return 1
    now="$(date +%s)"; elapsed=$((now-ts))
    (( elapsed >= 0 && elapsed < ${1:-${RESTART_GRACE_SECONDS}} ))
}

was_recently_restarted() {
    container_snapshot "$1" || return 1
    snapshot_recent "${2:-${RESTART_GRACE_SECONDS}}"
}

check_container_running() {
    local name="$1" first now marker="${STATE_DIR}/restart-observed.$1"
    container_snapshot "${name}" || return 2
    if [[ "${SNAP_RUNNING}" == true && "${SNAP_STATUS}" == running ]]; then
        rm -f -- "${marker}"
        return 0
    fi
    if [[ "${SNAP_STATUS}" == restarting ]]; then
        now="$(date +%s)";first="$(state_uint "${marker}")"
        if (( first == 0 || now < first )); then
            state_write "${marker}" "${now}" || { CHECK_REASON='stato-restart-non-scrivibile';return 2; }
            first="${now}"
        fi
        if (( now-first < ${RESTART_GRACE_SECONDS:-90} )); then
            CHECK_REASON='grazia-restart';return 2
        fi
        CHECK_REASON='container-restart-loop';return 1
    fi
    if [[ "${SNAP_STATUS}" == paused ]]; then
        CHECK_REASON='manutenzione-pausa';return 3
    fi
    if [[ "${SNAP_STATUS}" == removing ]]; then CHECK_REASON='container-in-rimozione';return 2;fi
    # A stopped container is a fault even when starting it is not authorized.
    # ALLOW_STOPPED_CONTAINER_START is enforced only by remediation.
    rm -f -- "${marker}"
    CHECK_REASON='container-fermo';return 1
}

check_container_healthy() {
    check_container_running "$1"
    local rc=$?
    (( rc == 0 )) || return "${rc}"
    case "${SNAP_HEALTH}" in
        healthy) return 0;;
        none|'')
            if [[ "$1" != "${PDM_TERMIX_CONTAINER:-termix}" ]]; then CHECK_REASON='health-interna-assente'; return 2; fi
            local processes
            if ! processes="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" docker top "$1" -eo stat,comm 2>/dev/null)";then
                CHECK_REASON='processi-termix-non-verificabili'; return 2
            fi
            if ! awk 'NR==1 && $1=="STAT" && $2=="COMMAND"{header=1} END{exit !(header&&NR>1)}' <<<"$processes"; then
                CHECK_REASON='formato-processi-termix-non-valido'; return 2
            fi
            if awk 'NR>1 && $1 !~ /^[ZXT]/ {seen[$2]=1} END{exit !(seen["nginx"]&&seen["node-MainThread"])}' <<<"$processes"; then
                CHECK_REASON='processi-termix-attivi'; return 0
            fi
            CHECK_REASON='processi-termix-incompleti'; return 2;;
        starting) CHECK_REASON='avvio-healthcheck-docker';return 2;;
        unhealthy)
            if snapshot_recent; then CHECK_REASON='grazia-post-avvio'; return 2; fi
            CHECK_REASON="health-${SNAP_HEALTH}"; return 1;;
        *) CHECK_REASON='health-non-determinata'; return 2;;
    esac
}

parse_hostport() {
    local value="$1"
    if [[ "${value}" =~ ^\[([^]]+)\]:([0-9]+)$ ]]; then
        TCP_HOST="${BASH_REMATCH[1]}"; TCP_PORT="${BASH_REMATCH[2]}"
    elif [[ "${value}" =~ ^([^:]+):([0-9]+)$ ]]; then
        TCP_HOST="${BASH_REMATCH[1]}"; TCP_PORT="${BASH_REMATCH[2]}"
    else return 1; fi
    [[ "${TCP_HOST}" =~ ^[a-zA-Z0-9_.:%-]+$ && "${#TCP_PORT}" -le 5 ]] || return 1
    TCP_PORT=$((10#${TCP_PORT}))
    (( TCP_PORT >= 1 && TCP_PORT <= 65535 ))
}

check_tcp_port() {
    parse_hostport "$1" || { CHECK_REASON='target-tcp-non-valido'; return 2; }
    # Argomenti separati: il target non viene interpolato in codice shell.
    if CHECK_DETAIL="$(timeout -k 2 "${CHECK_TIMEOUT_SECONDS:-5}" bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "${TCP_HOST}" "${TCP_PORT}" 2>&1)"; then return 0; fi
    CHECK_REASON='porta-non-risponde'; return 1
}

check_http_endpoint() {
    local code rc sample
    sample="$(timeout -k 2 "$(( ${CHECK_TIMEOUT_SECONDS:-5}+2 ))" curl -q -sS --output /dev/null --write-out '\n__SH_HTTP_CODE__%{http_code}' \
        --connect-timeout "${CHECK_TIMEOUT_SECONDS:-5}" --max-time "${CHECK_TIMEOUT_SECONDS:-5}" \
        --url "$1" 2>&1)"; rc=$?
    code="${sample##*__SH_HTTP_CODE__}";code="${code:0:3}"
    [[ "${code}" =~ ^[0-9]{3}$ ]] || code=000
    CHECK_DETAIL="${sample} HTTP=${code} curl=${rc}"
    if (( rc != 0 )); then CHECK_REASON="http-curl-${rc}"; return 1; fi
    if [[ "${2:-}" == expect_redirect ]]; then [[ "${code}" =~ ^[23][0-9]{2}$ ]]
    else [[ "${code}" =~ ^2[0-9]{2}$ ]]; fi
    rc=$?; (( rc == 0 )) || CHECK_REASON="http-${code:-000}"
    return "${rc}"
}

check_nat_rule() {
    local port="$1" proto="${2:-tcp}" rules
    [[ "${port}" =~ ^[0-9]{1,5}$ && ( "${proto}" == tcp || "${proto}" == udp ) ]] || { CHECK_REASON='nat-target-non-valido'; return 2; }
    port=$((10#${port}))
    (( port > 0 && port <= 65535 )) || { CHECK_REASON='nat-target-non-valido'; return 2; }
    # Un errore di lettura/permesse/xtables NON equivale a regola assente.
    rules="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" iptables -w 2 -t nat -S 2>/dev/null)" || {
        CHECK_REASON='nat-lettura-non-disponibile'; return 2;
    }
    if awk -v p="${port}" -v proto="${proto}" '
        $1=="-A" && $2=="modem-nat" {
            pr=0; dp=0; dn=0;
            for(i=3;i<=NF;i++){if($i=="-p" && $(i+1)==proto)pr=1;
                if($i=="--dport" && $(i+1)==p)dp=1;
                if($i=="-j" && $(i+1)=="DNAT")dn=1;}
            if(pr && dp && dn)found=1;
        } END {exit !found}' <<< "${rules}"; then return 0; fi
    CHECK_REASON='regola-nat-assente'; return 1
}

check_wan_policy() {
    local iface="$1" ports="${2:-}" binary rules message rc any_failed=false any_unknown=false reasons=''
    [[ "${iface}" =~ ^[a-zA-Z0-9_.:-]+$ && "${ports}" =~ ^[0-9]{1,5}(,[0-9]{1,5})*$ ]] || { CHECK_REASON='wan-target-non-valido'; return 2; }
    local port
    local -a expected=()
    IFS=',' read -ra expected <<< "${ports}"
    for port in "${expected[@]}"; do
        (( 10#${port} >= 1 && 10#${port} <= 65535 )) || { CHECK_REASON='wan-porta-non-valida'; return 2; }
    done
    for binary in iptables ip6tables; do
        if rules="$(timeout -k 2 "${DOCKER_QUERY_TIMEOUT_SECONDS:-10}" "${binary}" -w 2 -t mangle -S 2>/dev/null)"; then
            message="$(bash "${SCRIPT_DIR}/check-wan-policy.sh" "${iface}" "${ports}" <<< "${rules}")"; rc=$?
        else
            message='lettura-non-disponibile'; rc=2
        fi
        if (( rc == 1 )); then any_failed=true
        elif (( rc != 0 )); then any_unknown=true; fi
        (( rc == 0 )) || reasons+="${binary}:${message};"
    done
    CHECK_REASON="${reasons}"
    [[ "${any_failed}" != true ]] || return 1
    [[ "${any_unknown}" != true ]] || return 2
    return 0
}

check_file_fresh() {
    local value='' now age max_age="${2:-129600}"
    [[ "${max_age}" =~ ^[1-9][0-9]{0,6}$ ]] || { CHECK_REASON='soglia-backup-non-valida';return 2; }
    [[ -r "$1" ]] && IFS= read -r value < "$1"
    [[ "${value}" =~ ^[1-9][0-9]{8,10}$ ]] || { CHECK_REASON='backup-verificato-assente';return 1; }
    now="$(date +%s)";age=$((now-value))
    (( age>=0 )) || { CHECK_REASON='orologio-backup-nel-futuro';return 2; }
    (( age <= max_age )) || { CHECK_REASON='export-backup-oltre-36-ore';return 1; }
    return 0
}


# DDNS function is observed independently from the container's local liveness.
ddns_settling() {
    local previous='' changed=0 now
    [[ -s "$STATE_DIR/last-public-ip" ]] || return 1
    read -r previous < "$STATE_DIR/last-public-ip" || return 1
    valid_ipv4 "$previous" || return 1
    if [[ "$previous" != "$NETWORK_PUBLIC_IP" ]]; then (( DDNS_PROPAGATION_SECONDS>0 ));return;fi
    changed="$(state_uint "$STATE_DIR/last-ip-change-ts")"; now="$(date +%s)"
    (( changed>0 && now>=changed && now-changed<DDNS_PROPAGATION_SECONDS ))
}
check_dns_public_ipv4() {
    local domain result rc values ip mismatch=false unknown=false reasons='' details=''
    local -a domains=()
    if ! valid_ipv4 "${NETWORK_PUBLIC_IP:-}";then CHECK_REASON='ip-pubblico-non-verificato';return 2;fi
    if [[ -n "${2:-}" ]];then
        check_container_healthy "$2";local owner_rc=$?
        if (( owner_rc != 0 ));then CHECK_REASON='dipendenza-ddns-non-pronta';return 2;fi
    fi
    IFS=',' read -ra domains <<< "$1"
    (( ${#domains[@]} > 0 && ${#domains[@]} <= 10 )) || { CHECK_REASON='domini-ddns-non-validi';return 2; }
    for domain in "${domains[@]}";do
        [[ "${domain}" =~ ^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$ ]] || { CHECK_REASON='dominio-ddns-non-valido';return 2; }
        result="$(timeout -k 2 "${CHECK_TIMEOUT_SECONDS:-5}" getent ahostsv4 "${domain}" 2>&1)";rc=$?
        if (( rc == 2 ));then
            unknown=true;reasons+="${domain}:record-A-non-risolto;";details+="${domain}: ${result}"$'\n';continue
        elif (( rc != 0 ));then
            unknown=true;reasons+="${domain}:dns-non-verificabile;";details+="${domain}: exit=${rc} ${result}"$'\n';continue
        fi
        values="$(printf '%s\n' "${result}" | awk '{print $1}' | sort -u)"
        if [[ -z "${values}" ]];then unknown=true;reasons+="${domain}:risposta-DNS-vuota;";continue;fi
        while IFS= read -r ip;do
            if ! valid_ipv4 "${ip}";then unknown=true;reasons+="${domain}:risposta-DNS-non-valida;"
            elif [[ "${ip}" != "${NETWORK_PUBLIC_IP}" ]];then mismatch=true;reasons+="${domain}:ip-non-allineato;";fi
        done <<< "${values}"
        details+="${domain}: A=${values//$'\n'/,}; WAN=${NETWORK_PUBLIC_IP}"$'\n'
    done
    CHECK_DETAIL="${details}";CHECK_REASON="${reasons}"
    if [[ "$mismatch" == true ]] && ddns_settling; then
        CHECK_REASON='ddns-propagazione'; return 2
    fi
    [[ "$unknown" != true ]] || return 2
    [[ "${mismatch}" != true ]] || return 1
    return 0
}

# Le sonde di osservazione usano il canale di allarme esistente. Nessun gruppo
# di container, nessun accesso alle credenziali, nessun voto per il riavvio.
split_observers() {
    local k
    local -a actionable=()
    OBSERVER_ORDER=()
    for k in "${INCIDENT_ORDER[@]}"; do
        case "${CHECK_TYPES[$k]}" in
            observe_https|observe_expiry)
                [[ -z "${CHECK_GROUPS[$k]}" && "${INCIDENT_MEMBERS[$k]}" == "$k " ]] || return 1
                OBSERVER_ORDER+=("$k");;
            *) actionable+=("$k");;
        esac
    done
    INCIDENT_ORDER=("${actionable[@]}")
}

# Verifica Caddy locale conservando Host, SNI e verifica del certificato. Il
# confronto su campi pubblici distingue i metadati da HTML o pagine di login.
observe_https() {
    local url="$1" expect="${2:-}" host body rc code field value match
    [[ "$url" =~ ^https://([A-Za-z0-9.-]+)/[A-Za-z0-9_./-]*$ ]] || { CHECK_REASON=url-locale-non-valido; return 2; }
    host="${BASH_REMATCH[1]}"
    [[ "$expect" =~ ^([A-Za-z0-9_]+)=(true|false|https://[a-zA-Z0-9./_-]+)$ ]] || { CHECK_REASON=campo-atteso-non-valido; return 2; }
    field="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    body="$(timeout -k 1 "$(( ${CHECK_TIMEOUT_SECONDS:-5}+1 ))" curl -q --silent --noproxy '*' \
        --proto '=https' --resolve "$host:443:127.0.0.1" --max-filesize 65536 \
        --max-time "${CHECK_TIMEOUT_SECONDS:-5}" --write-out '%{http_code}' --url "$url" 2>/dev/null)" || {
            rc=$?; CHECK_REASON="https-curl-$rc"; return 1;
        }
    code="${body: -3}"
    [[ "$code" == 200 ]] || { CHECK_REASON="https-${code:-000}"; return 1; }
    body="${body%???}"
    [[ "$value" == https://* ]] && value="\"$value\""
    # Ammette spazi JSON attorno ai separatori. Il valore resta letterale.
    body="${body//[[:space:]]/}"
    match="\"$field\":$value"
    [[ "$body" == '{'*'}' && ( "$body" == *"$match,"* || "$body" == *"$match}" ) ]] || {
        CHECK_REASON=metadati-https-inattesi; return 1;
    }
    return 0
}

# Data UTC dichiarata, senza leggere il token. Al rinnovo aggiornare checks.conf.
observe_expiry() {
    local target="$1" days="${2:-}" stamp now
    [[ "$target" =~ ^20[0-9]{2}-[0-9]{2}-[0-9]{2}$ && "$days" =~ ^[1-9][0-9]{0,2}$ ]] || { CHECK_REASON=data-non-valida; return 2; }
    stamp="$(date -u -d "$target 00:00:00" +%s 2>/dev/null)" || { CHECK_REASON=data-non-valida; return 2; }
    [[ "$(date -u -d "@$stamp" +%F)" == "$target" ]] || { CHECK_REASON=data-non-valida; return 2; }
    now="$(date -u +%s)" || return 2
    (( now < stamp - 86400 * days )) && return 0
    CHECK_REASON="rinnovo-entro-$target"
    return 1
}

report_observers() {
    local k message marker
    for k in "${OBSERVER_ORDER[@]}"; do
        marker="$STATE_DIR/notification-alerted.$k"
        case "${CHECK_RESULTS[$k]:-2}" in
            1)
                total_failed_incidents=$((total_failed_incidents + 1))
                [[ "$SH_DIAGNOSTIC" == false && ! -f "$marker" ]] || continue
                if [[ "${CHECK_TYPES[$k]}" == observe_expiry ]]; then
                    message="Rinnovo previsto entro ${CHECK_TARGETS[$k]}. Aggiornare anche la data in checks.conf."
                else
                    message="Verifica HTTPS locale fallita (${CHECK_REASONS[$k]}). Nessun riavvio automatico."
                fi
                notify warning "$k" "$message" || true;;
            0)
                [[ "$SH_DIAGNOSTIC" == false ]] || continue
                if [[ -f "$marker" ]]; then
                    notify info "$k" "Verifica tornata regolare." || continue
                    rm -f -- "$marker"
                fi
                if [[ -e "$STATE_DIR/notify-log.$k" ]]; then escalation_reset_all "$k"; fi;;
        esac
    done
}

run_check() {
    CHECK_REASON='';CHECK_DETAIL=''
    case "$1" in
        container_running) check_container_running "$2";;
        container_healthy) check_container_healthy "$2";;
        tcp_port) check_tcp_port "$2";;
        http_endpoint) check_http_endpoint "$2" "${3:-}";;
        nat_rule) check_nat_rule "$2" "${3:-}";;
        dns_public_ipv4) check_dns_public_ipv4 "$2" "${3:-}";;
        file_fresh) check_file_fresh "$2" "${3:-}";;
        observe_https) observe_https "$2" "${3:-}";;
        observe_expiry) observe_expiry "$2" "${3:-}";;
        wan_policy) check_wan_policy "$2" "${3:-}";;
        *) CHECK_REASON='tipo-check-sconosciuto'; return 2;;
    esac
}

# === Egress e conferme temporali ===
# Misurazione rete e conferma temporale separate dalle decisioni di remediation.
# Nessuna deduzione automatica «congestione» o «modem guasto» dai timeout.
NETWORK_STATE="${NETWORK_STATE:-UNKNOWN}"
NETWORK_SAMPLE="${NETWORK_SAMPLE:-UNKNOWN}"
NETWORK_OK="${NETWORK_OK:-false}"
NETWORK_PUBLIC_IP=""
NETWORK_PROBE_PIDS=()
NETWORK_TMP=""

network_cleanup() {
    local pid
    for pid in "${NETWORK_PROBE_PIDS[@]}"; do
        kill "${pid}" 2>/dev/null || true
        wait "${pid}" 2>/dev/null || true
    done
    NETWORK_PROBE_PIDS=()
    [[ -z "${NETWORK_TMP}" ]] || rm -rf -- "${NETWORK_TMP}"
    NETWORK_TMP=""
}

valid_ipv4() {
    local ip="$1" octet
    local -a octets=()
    [[ "${ip}" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || return 1
    IFS='.' read -ra octets <<< "${ip}"
    for octet in "${octets[@]}"; do (( 10#${octet} <= 255 )) || return 1; done
}

network_probe() {
    NETWORK_SAMPLE=FAILED
    NETWORK_PUBLIC_IP=''
    NETWORK_DETAILS=''
    NETWORK_FASTEST_SECONDS=''
    local -a urls=() ipv4_args=()
    local reference_ip='' ip_conflict=false
    local url i=0 rc code dns tcp tls total ip best=999999 valid=0
    local connect="${NETWORK_CONNECT_TIMEOUT_SECONDS:-10}"
    local request="${NETWORK_REQUEST_TIMEOUT_SECONDS:-20}"

    IFS=' ' read -ra urls <<< "${NETWORK_EGRESS_URLS:-}"
    if (( ${#urls[@]} == 0 )); then
        NETWORK_DETAILS='Nessun URL configurato'
        return 2
    fi

    [[ "${NETWORK_FORCE_IPV4:-true}" != true ]] || ipv4_args=(-4)

    NETWORK_TMP="$(mktemp -d "${STATE_DIR}/egress.XXXXXX")" || {
        NETWORK_DETAILS='Impossibile creare directory temporanea egress'
        return 2
    }

    NETWORK_PROBE_PIDS=()

    # Curl diretti, non pipeline: ogni exit status appartiene alla sua richiesta.
    # Pre-creiamo i file così una probe che va in timeout prima di scriverli
    # non genera errori spurii "No such file or directory" in fase di raccolta.
    for url in "${urls[@]}"; do
        (( i < ${NETWORK_PROBE_MAX_URLS:-4} )) || break

        if [[ "${url}" != https://* ]]; then
            log WARN "URL egress non HTTPS ignorato: ${url}"
            continue
        fi

        printf '%s\n' "${url}" > "${NETWORK_TMP}/${i}.url"
        : > "${NETWORK_TMP}/${i}.body"
        : > "${NETWORK_TMP}/${i}.meta"
        : > "${NETWORK_TMP}/${i}.err"

        LC_ALL=C timeout -k 2 "$((request+2))" curl -q -sS "${ipv4_args[@]}" \
            --connect-timeout "${connect}" \
            --max-time "${request}" \
            --max-filesize 4096 \
            --output "${NETWORK_TMP}/${i}.body" \
            --write-out '%{http_code} %{time_namelookup} %{time_connect} %{time_appconnect} %{time_total}\n' \
            --url "${url}" \
            > "${NETWORK_TMP}/${i}.meta" \
            2> "${NETWORK_TMP}/${i}.err" &

        NETWORK_PROBE_PIDS+=("$!")
        i=$((i+1))
    done

    local count="${#NETWORK_PROBE_PIDS[@]}" pid

    for ((i=0; i<count; i++)); do
        pid="${NETWORK_PROBE_PIDS[0]}"

        if wait "${pid}"; then
            rc=0
        else
            rc=$?
        fi

        NETWORK_PROBE_PIDS=("${NETWORK_PROBE_PIDS[@]:1}")

        code=000
        dns=0
        tcp=0
        tls=0
        total=0
        ip=''
        url=''

        if [[ -f "${NETWORK_TMP}/${i}.meta" ]]; then
            read -r code dns tcp tls total < "${NETWORK_TMP}/${i}.meta" || true
        fi

        if [[ -f "${NETWORK_TMP}/${i}.url" ]]; then
            url="$(cat "${NETWORK_TMP}/${i}.url" 2>/dev/null || true)"
        fi

        if [[ -f "${NETWORK_TMP}/${i}.body" ]]; then
            ip="$(tr -d '[:space:]' < "${NETWORK_TMP}/${i}.body" 2>/dev/null)" || ip=''
        fi

        [[ -n "${url}" ]] || url="probe-${i}"

        NETWORK_DETAILS+="${url}: curl=${rc}, HTTP=${code:-000}, DNS=${dns:-?}s, TCP=${tcp:-?}s, TLS=${tls:-?}s, totale=${total:-?}s"

        if [[ "${rc}" -eq 0 \
              && "${code}" =~ ^2[0-9]{2}$ \
              && "${total}" =~ ^[0-9]+([.][0-9]+)?$ ]] \
              && valid_ipv4 "${ip}"; then

            if [[ -z "$reference_ip" ]];then reference_ip="$ip"
            elif [[ "$reference_ip" != "$ip" ]];then ip_conflict=true;fi
            valid=$((valid+1))

            if LC_ALL=C awk -v a="${total}" -v b="${best}" 'BEGIN {exit !(a<b)}'; then
                best="${total}"
                NETWORK_PUBLIC_IP="${ip}"
            fi
        else
            NETWORK_DETAILS+=' [verifica IP non valida]'
        fi

        NETWORK_DETAILS+=$'\n'
    done

    network_cleanup

    if (( valid > 0 )); then
        if [[ "$ip_conflict" == true ]];then
            NETWORK_PUBLIC_IP=''
            log WARN 'IP pubblico non univoco. Verifica DDNS sospesa per il ciclo corrente.'
        fi
        NETWORK_FASTEST_SECONDS="${best}"

        if LC_ALL=C awk -v a="${best}" -v b="${NETWORK_SLOW_SECONDS:-5}" 'BEGIN {exit !(a<=b)}'; then
            NETWORK_SAMPLE=OK
        else
            NETWORK_SAMPLE=SLOW
        fi
    fi

    if [[ "${NETWORK_SAMPLE}" != OK || "${NETWORK_LOG_ALL_PROBES:-false}" == true ]]; then
        while IFS= read -r url; do
            [[ -z "${url}" ]] || log INFO "[egress] ${url}"
        done <<< "${NETWORK_DETAILS}"
    fi

    [[ "${NETWORK_SAMPLE}" != FAILED ]]
}

# Compatibilità con eventuali chiamanti esterni: misura, ma NON modifica
# le conferme dell'orchestratore. SLOW significa ancora raggiungibile.
check_network_egress() {
    network_probe
}

network_observe() {
    local version='' prev=UNKNOWN failures=0 slow=0 good=0 last=0 now
    local f="${STATE_DIR}/network-egress.state"

    [[ ! -f "${f}" ]] || read -r version prev failures slow good last < "${f}" || true

    failures="$(uint_or "${failures}")"
    slow="$(uint_or "${slow}")"
    good="$(uint_or "${good}")"
    last="$(uint_or "${last}")"
    now="$(date +%s)"

    case "${prev}" in
        UNKNOWN|OK|SUSPECT|SLOW|UNREACHABLE|RECOVERING) ;;
        *) prev=UNKNOWN;;
    esac

    if [[ "${version}" != v1 ]] || (( now < last || now-last > ${NETWORK_SAMPLE_MAX_AGE_SECONDS:-600} )); then
        # Dopo un intervallo lungo non uniamo campioni vecchi a quelli nuovi.
        prev=UNKNOWN
        failures=0
        slow=0
        good=0
    fi

    network_probe || true
    now="$(date +%s)"

    case "${NETWORK_SAMPLE}" in
        OK)
            good=$((good+1))
            failures=0
            slow=0
            if [[ "${prev}" == OK || "${prev}" == UNKNOWN ]] || (( good >= ${NETWORK_RECOVERY_CONFIRMATIONS:-2} )); then
                NETWORK_STATE=OK
            else
                NETWORK_STATE=RECOVERING
            fi
            ;;
        SLOW)
            slow=$((slow+1))
            good=0
            failures=0
            if (( slow >= ${NETWORK_SLOW_CONFIRMATIONS:-2} )); then
                NETWORK_STATE=SLOW
            else
                NETWORK_STATE=SUSPECT
            fi
            ;;
        *)
            failures=$((failures+1))
            good=0
            slow=0
            if (( failures >= ${NETWORK_FAILURE_CONFIRMATIONS:-3} )); then
                NETWORK_STATE=UNREACHABLE
            else
                NETWORK_STATE=SUSPECT
            fi
            ;;
    esac

    NETWORK_OK=false
    [[ "${NETWORK_STATE}" != OK ]] || NETWORK_OK=true

    NETWORK_OBSERVED_AT="${now}"
    NETWORK_FAILURE_COUNT="${failures}"
    NETWORK_GOOD_COUNT="${good}"

    if ! state_write "${f}" "v1 ${NETWORK_STATE} ${failures} ${slow} ${good} ${now}"; then
        NETWORK_STATE=UNKNOWN
        NETWORK_OK=false
        log ERROR 'Impossibile salvare lo stato rete: remediation sospesa'
        return 1
    fi

    # Stessa macchina a stati della r1; cambia solo la descrizione del campione.
    local phase best_label='non disponibile' shown

    case "${NETWORK_SAMPLE}" in
        OK)
            if [[ "${prev}" == UNKNOWN ]]; then
                phase='prima rilevazione valida (non e un recupero)'
            elif [[ "${prev}" == OK ]]; then
                phase='verifiche regolari'
            else
                shown="${good}"
                (( shown <= ${NETWORK_RECOVERY_CONFIRMATIONS:-2} )) || shown="${NETWORK_RECOVERY_CONFIRMATIONS:-2}"
                phase="conferme recupero=${shown}/${NETWORK_RECOVERY_CONFIRMATIONS:-2}"
                [[ "${NETWORK_STATE}" != OK ]] || phase="recupero confermato; ${phase}"
            fi
            ;;
        SLOW)
            shown="${slow}"
            (( shown <= ${NETWORK_SLOW_CONFIRMATIONS:-2} )) || shown="${NETWORK_SLOW_CONFIRMATIONS:-2}"
            phase="conferme lentezza=${shown}/${NETWORK_SLOW_CONFIRMATIONS:-2}"
            ;;
        *)
            shown="${failures}"
            (( shown <= ${NETWORK_FAILURE_CONFIRMATIONS:-3} )) || shown="${NETWORK_FAILURE_CONFIRMATIONS:-3}"
            phase="conferme verifiche fallite=${shown}/${NETWORK_FAILURE_CONFIRMATIONS:-3}"
            ;;
    esac

    if [[ "${NETWORK_FASTEST_SECONDS:-}" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
        best_label="$(LC_ALL=C awk -v v="${NETWORK_FASTEST_SECONDS}" 'BEGIN {printf "%.3fs", v}')"
    fi

    log INFO "Rete: ${prev} -> ${NETWORK_STATE}; campione=${NETWORK_SAMPLE}; ${phase}; risposta migliore=${best_label}"
}

network_action_safe() {
    local now
    now="$(date +%s)"

    [[ "${NETWORK_OK:-false}" == true && "${NETWORK_STATE:-UNKNOWN}" == OK ]] || return 1

    local age=$(( now - ${NETWORK_OBSERVED_AT:-0} ))
    (( age >= 0 && age <= ${REMEDIATION_NETWORK_MAX_AGE_SECONDS:-90} ))
}

network_description() {
    case "${NETWORK_STATE:-UNKNOWN}" in
        OK) printf 'OK (verifiche esterne riuscite)' ;;
        SUSPECT) printf 'DA CONFERMARE (remediation invasive sospese)' ;;
        SLOW) printf 'LENTA (raggiungibile, senza diagnosi automatica della causa)' ;;
        UNREACHABLE) printf 'VERIFICHE ESTERNE FALLITE (non prova di modem guasto)' ;;
        RECOVERING) printf 'IN RECUPERO (attendo conferma)' ;;
        *) printf 'NON DETERMINATA (remediation invasive sospese)' ;;
    esac
}
