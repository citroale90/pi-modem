#!/bin/bash
# sms-collector.sh
# Colleziona SMS dal modem con ModemManager e archivia per mittente in file-thread
# De-duplica tra storage ME/SM ed evita duplicati nello stesso ciclo.
# Uso:
#   ./sms-collector.sh --once        # singolo passaggio
#   ./sms-collector.sh --foreground  # loop in foreground (log a video)
#   ./sms-collector.sh --daemon      # loop in background (log su file)
# Variabili:
#   MODEM_ID=0 SMS_DIR=/sms/threads INTERVAL=5 LOGFILE=/var/log/sms-collector.log
#   DUMP_RAW=0  (dump grezzi in /sms/raw; metti 1 per abilitarli)

set -uo pipefail

export LC_ALL=C.UTF-8
export LANG=C.UTF-8

detect_modem_id() {
  if [[ -n "$CONFIGURED_MODEM_ID" ]]; then
    echo "$CONFIGURED_MODEM_ID"
    return 0
  fi
  if ! command -v mmcli >/dev/null 2>&1; then
    return 1
  fi
  local ids=()
  while IFS= read -r line; do
    ids+=("$line")
  done < <(mmcli -L 2>/dev/null | grep -oE '/Modem/[0-9]+' | awk -F'/' '{print $NF}')
  if ((${#ids[@]} == 0)); then
    return 1
  fi
  if ((${#ids[@]} == 1)); then
    echo "${ids[0]}"
    return 0
  fi
  local id st
  for st in connected registered searching; do
    for id in "${ids[@]}"; do
      if mmcli -m "$id" 2>/dev/null | grep -qiE "state:\s*$st"; then
        echo "$id"
        return 0
      fi
    done
  done
  for id in "${ids[@]}"; do
    if mmcli -m "$id" 2>/dev/null | grep -qiE 'SIM .* present|SIM.*ready'; then
      echo "$id"
      return 0
    fi
  done
  echo "${ids[0]}"
  return 0
}

CONFIGURED_MODEM_ID="${MODEM_ID:-}"
MODEM_ID="${CONFIGURED_MODEM_ID:-auto}"
ROOT_DIR="${SMS_DIR:-/sms/threads}"
INTERVAL="${INTERVAL:-5}"
UMASK="${UMASK:-022}"
LOGFILE="${LOGFILE:-/var/log/sms-collector.log}"
STATE_DIR="${STATE_DIR:-/var/lib/sms-collector}"
SEEN_FILE="$STATE_DIR/seen.hashes"
HEARTBEAT="$(dirname "$LOGFILE")/sms-collector.heartbeat"
LOG_MAX_BYTES="${LOG_MAX_BYTES:-2097152}"
[[ "$LOG_MAX_BYTES" =~ ^[1-9][0-9]{0,9}$ ]] || exit 2
PIDFILE="${PIDFILE:-/run/sms-collector.pid}"
LOCKFILE="${LOCKFILE:-/run/sms-collector.lock}"
DUMP_RAW="${DUMP_RAW:-0}"

umask "$UMASK"
mkdir -p "$ROOT_DIR" "$(dirname "$LOGFILE")" /run "$STATE_DIR" || exit 1

log() {
  local ts size
  ts="$(date '+%d-%m-%Y %H:%M:%S')"
  if [[ "${LOG_TO_STDERR:-0}" -eq 1 ]]; then
    printf "[%s] %s\n" "$ts" "$*" >&2
  else
    size=$(stat -c %s -- "$LOGFILE" 2>/dev/null) || size=0
    if (( size >= LOG_MAX_BYTES )); then
      mv -f -- "$LOGFILE" "$LOGFILE.1" || return 1
    fi
    printf "[%s] %s\n" "$ts" "$*" >>"$LOGFILE"
  fi
}

sanitize_number() {
  local n="${1:-}"
  [[ -z "$n" ]] && n="unknown"
  n="$(echo -n "$n" | tr -cd '+0-9A-Za-z')"
  [[ -z "$n" ]] && n="unknown"
  echo "$n"
}

format_thread_ts() { local ts_fmt; ts_fmt="$(date -d "$1" '+%d-%m-%Y - %H:%M:%S' 2>/dev/null || true)"; echo "${ts_fmt:-$1}"; }

thread_path_for() { echo "$ROOT_DIR/$(sanitize_number "$1").txt"; }

append_thread() {
  local number="$1" direction="$2" text="$3" ts="$4"
  local path row temporary rc
  path="$(thread_path_for "$number")"
  printf -v row '%s | %s | %s | %s' "$(format_thread_ts "$ts")" "$direction" "$number" "$text"

  # An earlier attempt may have committed the thread before updating the ledger.
  if [[ -e "$path" ]]; then
    [[ -f "$path" && ! -L "$path" ]] || return 1
    if grep -Fxq -- "$row" "$path"; then
      sync -- "$ROOT_DIR"
      return $?
    else
      rc=$?
      [[ "$rc" == 1 ]] || return 1
    fi
  fi

  # Replace a complete file so a partial write cannot corrupt an existing SMS.
  temporary=$(mktemp -- "$ROOT_DIR/.sms.XXXXXXXX") || return 1
  if [[ -e "$path" ]]; then
    cp -p -- "$path" "$temporary" || { rm -f -- "$temporary"; return 1; }
  else
    chmod "$(printf '%03o' "$((0666 & ~8#$UMASK))")" "$temporary" ||
      { rm -f -- "$temporary"; return 1; }
  fi
  if printf '%s\n' "$row" >>"$temporary" && sync -- "$temporary" &&
     mv -f -- "$temporary" "$path" && sync -- "$ROOT_DIR"; then
    return 0
  fi
  rm -f -- "$temporary"
  return 1
}

parse_sms() {
  python3 -c '
import json
import re
import sys

sms = json.load(sys.stdin)["sms"]
content = sms.get("content", {})
properties = sms.get("properties", {})
state = properties.get("state", "")
if state not in ("received", "sent"):
    sys.exit(0)
number = re.sub(r"[^+0-9A-Za-z]", "", content.get("number", ""))
text = content.get("text")
if text in (None, "--"):
    text = "(dati binari)" if content.get("data") not in (None, "--") else "(vuoto)"
timestamp = properties.get("timestamp", "")
print(state)
print(number)
print(timestamp.strip())
print(" ".join(text.replace("\r", "").split()))
'
}

make_fingerprint() { printf "%s|%s|%s" "$1" "$2" "$3" | sha1sum | awk '{print $1}'; }

archive_sms() (
  local number="$1" direction="$2" text="$3" ts="$4" fp="$5" count
  flock -w 2 201 || return 1
  if grep -qxF -- "$fp" "$SEEN_FILE" 2>/dev/null; then
    sync -- "$SEEN_FILE" "$STATE_DIR"
    return $?
  fi
  append_thread "$number" "$direction" "$text" "$ts" || return 1
  printf '%s\n' "$fp" >>"$SEEN_FILE" && sync -- "$SEEN_FILE" "$STATE_DIR" || return 1
  count=$(wc -l <"$SEEN_FILE") || return 0
  if (( count > 6000 )); then
    if tail -n 5000 -- "$SEEN_FILE" >"$SEEN_FILE.tmp" && sync -- "$SEEN_FILE.tmp"; then
      mv -f -- "$SEEN_FILE.tmp" "$SEEN_FILE" && sync -- "$STATE_DIR"
    fi
    rm -f -- "$SEEN_FILE.tmp"
  fi
  return 0
) 201>>"$ROOT_DIR/.archive.lock"

process_once() {
  local detected list id out parsed number text ts state direction fp failed=0
  local -a ids=() sms=()
  detected="$(detect_modem_id)" || { log 'Nessun modem disponibile; ritento al prossimo ciclo.'; return 1; }
  if [[ "$MODEM_ID" != "$detected" ]]; then
    log "Modem aggiornato: $MODEM_ID -> $detected"
    MODEM_ID="$detected"
  fi
  if ! list="$(mmcli -m "$MODEM_ID" --messaging-list-sms 2>/dev/null)"; then
    log 'Impossibile leggere la lista SMS; ritento al prossimo ciclo.'
    return 1
  fi
  mapfile -t ids < <(printf '%s\n' "$list" | grep -oE '/org/freedesktop/ModemManager1/SMS/[0-9]+' | awk -F'/' '{print $NF}' | sort -un)
  for id in "${ids[@]}"; do
    if ! out="$(mmcli -m "$MODEM_ID" --sms "$id" --output-json 2>/dev/null)" ||
       ! parsed="$(printf '%s' "$out" | parse_sms 2>/dev/null)"; then
      log "SMS id=$id: lettura non riuscita; resta nel modem."
      failed=1
      continue
    fi
    [[ -n "$parsed" ]] || continue
    mapfile -t sms <<<"$parsed"
    state="${sms[0]}" number="${sms[1]}" ts="${sms[2]}" text="${sms[3]:-}"
    if [[ "$state" == received ]]; then direction=IN; else direction=OUT; fi
    if [[ "$DUMP_RAW" -eq 1 ]]; then
      mkdir -p /sms/raw && printf '%s\n' "$out" >"/sms/raw/sms-$id.dump"
    fi
    if [[ -z "$number" || -z "$ts" ]] || ! date -d "$ts" '+%s' >/dev/null 2>&1; then
      log "SMS id=$id: metadati incompleti; resta nel modem."
      failed=1
      continue
    fi
    fp="$(make_fingerprint "$number" "$ts" "$text")"
    if ! archive_sms "$number" "$direction" "$text" "$ts" "$fp"; then
      log "SMS id=$id: archivio non scrivibile; resta nel modem."
      failed=1
      continue
    fi
    [[ "${PDM_SMS_PURGE:-false}" == true ]] || continue
    if mmcli -m "$MODEM_ID" --messaging-delete-sms="$id" >/dev/null 2>&1; then
      log "Archiviato SMS id=$id dir=$direction"
    else
      log "SMS id=$id: archiviato, rimozione dal modem da ritentare."
      failed=1
    fi
  done
  (( failed == 0 ))
}

do_loop() {
  log "sms-collector: avviato (intervallo ${INTERVAL}s)"
  while true; do
    if process_once; then touch -- "$HEARTBEAT" || log "Stato del collector non scrivibile."; fi
    sleep "$INTERVAL" || sleep 5
  done
}

start_daemon() {
  exec 200>"$LOCKFILE"
  if ! flock -n 200; then log "Un'altra istanza è già in esecuzione (lock $LOCKFILE)."; exit 1; fi
  echo $$ > "$PIDFILE"
  trap 'rm -f "$PIDFILE"; log "sms-collector: terminazione"; exit 0' INT TERM EXIT
  LOG_TO_STDERR=0 do_loop
}

start_foreground() {
  exec 200>"$LOCKFILE"
  if ! flock -n 200; then log "Un'altra istanza è già in esecuzione."; exit 1; fi
  trap 'exit 0' INT TERM
  LOG_TO_STDERR="${LOG_TO_STDERR:-1}" do_loop
}

case "${1:-}" in
  --once)        process_once ;;
  --daemon)      start_daemon ;;
  --foreground|"") start_foreground ;;
  --stop)
    if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
      kill "$(cat "$PIDFILE")"
      log "Richiesta terminazione inviata a PID $(cat "$PIDFILE")."
    else
      log "Nessun PID file o processo non trovato."
    fi
    ;;
  *) echo "Uso: $0 [--once|--foreground|--daemon|--stop]"; exit 1 ;;
esac
