#!/bin/bash
# sms-cli.sh - Gestione SMS via IMS/QMI con Monitor Log
THREAD_DIR="${SMS_DIR:-/sms/threads}"
# Puntiamo al log standard definito nel Docker Compose / Entrypoint
COLLECTOR_LOG="/var/log/sms-collector.log"
set -euo pipefail
# ---- Colori e Formattazione ----
GREEN='\033[0;32m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m'
ensure_utf8_locale() {
  local pick="C.UTF-8"
  export LC_ALL="$pick" LANG="$pick"
  export LESSCHARSET="utf-8" LESS="-R"
}
ensure_utf8_locale
mkdir -p "$THREAD_DIR"
# ---- Utility ----
pause() { echo -e "\n${YELLOW}Premi Invio per continuare...${NC}"; read -r _ || true; }
sanitize_id() { echo -n "${1:-}" | tr -cd '+0-9A-Za-z'; }
normalize_sms_text() { echo -n "$1" | tr -d '\r' | tr '\n' ' ' | sed -E 's/[[:space:]]+/ /g; s/^[[:space:]]+|[[:space:]]+$//g'; }
# ---- Thread management ----
list_thread_files() { mapfile -t FILES < <(find "$THREAD_DIR" -maxdepth 1 -type f -name '*.txt' -printf '%P\n' | sort -V); }
show_threads() {
  list_thread_files
  echo -e "${BOLD}=== LISTA CONVERSAZIONI ===${NC}"
  if ((${#FILES[@]}==0)); then
      echo -e "  ${RED}(nessun thread trovato)${NC}"
      return 1
  fi
  local i=1
  for f in "${FILES[@]}"; do
    local name="${f%.txt}"
    printf " ${GREEN}%2d.${NC} %-20s ${BLUE}(%s)${NC}\n" "$i" "$name" "$f"
    ((i++))
  done
  return 0
}
resolve_thread_path() {
  local c="$1"; list_thread_files
  [[ "$c" =~ ^[0-9]+$ ]] && ((c>=1 && c<=${#FILES[@]})) && { echo "$THREAD_DIR/${FILES[c-1]}"; return; }
  local id; id="$(sanitize_id "$c")"; [[ -n "$id" ]] && echo "$THREAD_DIR/${id}.txt"
}
append_thread_line() {
  local number="$1" direction="$2" text="$3"
  local ts_out="$(date '+%d-%m-%Y - %H:%M:%S')" id; id="$(sanitize_id "$number")"
  ( flock -x 201 && printf "%s | %s | %s | %s\n" "$ts_out" "$direction" "$number" "$text" >>"$THREAD_DIR/${id}.txt" ) 201>>"$THREAD_DIR/.archive.lock"
}
# ---- Azioni ----
action_view_logs() {
  echo -e "${CYAN}=== MONITOR COLLECTOR (Ultimi eventi) ===${NC}"
  if [ -f "$COLLECTOR_LOG" ]; then
    tail -n 15 "$COLLECTOR_LOG"
  else
    echo -e "${RED}File di log non trovato in $COLLECTOR_LOG${NC}"
    echo "Assicurati che l'entrypoint reindirizzi l'output del collector."
  fi
}
action_view() {
  show_threads || return
  echo -ne "\n${BOLD}Seleziona numero riga o ID: ${NC}"
  read -r sel
  local p; p="$(resolve_thread_path "$sel")" || return
  [[ -z "$p" || ! -f "$p" ]] && { echo -e "${RED}Errore: File non trovato.${NC}"; return; }
  clear
  local contact; contact=$(basename "$p" .txt)
  echo -e "${CYAN}==================================================${NC}"
  echo -e "${BOLD}CONVERSAZIONE CON: ${YELLOW}$contact${NC}"
  echo -e "${CYAN}==================================================${NC}"
  while IFS= read -r row; do
    data="${row%% | *}"; row="${row#* | }"
    tipo="${row%% | *}"; row="${row#* | }"
    mittente="${row%% | *}"; testo="${row#* | }"
    if [[ "$tipo" == "IN" ]]; then
        echo -e "${GREEN}[$data]${NC} ${BOLD}$mittente:${NC}"
    else
        echo -e "${BLUE}[$data]${NC} ${BOLD}TU:${NC}"
    fi
    echo -e "  $testo\n"
  done < "$p"
  echo -e "${CYAN}--------------------------------------------------${NC}"
}
action_send() {
  read -rp "Numero destinatario: " num
  num="$(sanitize_id "$num")"
  [[ -z "$num" ]] && return
  local text; read -r -p "Testo: " text
  [[ -z "$text" ]] && return
  # Invio IMS senza cambio di rete
  if send_sms_ims "$num" "$text"; then
    append_thread_line "$num" "OUT" "$text"
  fi
}
action_reply() {
  # Risposta a un thread esistente: il numero viene ricavato dal thread selezionato
  show_threads || return
  echo -ne "\n${BOLD}Seleziona numero riga o ID a cui rispondere: ${NC}"
  read -r sel
  local p; p="$(resolve_thread_path "$sel")"
  if [[ -z "$p" || ! -f "$p" ]]; then
    echo -e "${RED}Errore: thread non trovato.${NC}"
    return
  fi
  local num; num=$(basename "$p" .txt)
  echo -e "Rispondi a: ${YELLOW}$num${NC}"
  local text; read -r -p "Testo: " text
  [[ -z "$text" ]] && { echo -e "${YELLOW}Annullato (testo vuoto).${NC}"; return; }
  if send_sms_ims "$num" "$text"; then
    append_thread_line "$num" "OUT" "$text"
  fi
}
action_delete() {
  show_threads || return
  echo -ne "\n${BOLD}Seleziona numero riga o ID da eliminare: ${NC}"
  read -r sel
  local p; p="$(resolve_thread_path "$sel")"
  if [[ -z "$p" || ! -f "$p" ]]; then
    echo -e "${RED}Errore: thread non trovato.${NC}"
    return
  fi
  local contact; contact=$(basename "$p" .txt)
  read -rp "Confermi eliminazione di '$contact'? [s/N] " conf
  if [[ "$conf" =~ ^[sS]$ ]]; then
    ( flock -x 201 && rm -f -- "$p" ) 201>>"$THREAD_DIR/.archive.lock" && echo -e "${GREEN}✔ Conversazione '$contact' eliminata.${NC}"
  else
    echo -e "${YELLOW}Annullato.${NC}"
  fi
}
# ---- Invio SMS IMS con lock condiviso fra pannello e CLI ----
send_sms_ims() {
  local number="$1" text="$2"
  echo -e "${YELLOW}Invio SMS mantenendo la connessione dati...${NC}"
  if python3 /usr/local/bin/sms_ims.py \
      --device "${SMS_QMI_DEVICE:-/dev/cdc-wdm0}" \
      --lock-file "$THREAD_DIR/.send.lock" \
      --number "$number" --text "$text" --send --plain; then
    echo -e "${GREEN}✔ SMS inviato con successo.${NC}"
    return 0
  fi
  echo -e "${RED}✘ Invio non riuscito. La connessione dati resta invariata.${NC}"
  return 1
}
# ---- Menu principale ----
while true; do
  clear
  echo -e "${CYAN}==========================================${NC}"
  echo -e "${BOLD}          📬 SMS CONTROL CENTER          ${NC}"
  echo -e "${CYAN}==========================================${NC}"
  echo -e "${GREEN} 1)${NC} Leggi conversazione"
  echo -e "${GREEN} 2)${NC} Invia nuovo SMS"
  echo -e "${GREEN} 3)${NC} Rispondi a un thread"
  echo -e "${GREEN} 4)${NC} Stato ricezione (Log Collector)"
  echo -e "${GREEN} 5)${NC} Cerca nei messaggi"
  echo -e "${RED} 6)${NC} Elimina conversazione"
  echo -e "${CYAN}------------------------------------------${NC}"
  echo -e "${YELLOW} Q)${NC} Esci"
  echo -ne "\n${BOLD}Seleziona un'opzione: ${NC}"
  read -r choice
  case "${choice:-}" in
    1) action_view; pause ;;
    2) action_send; pause ;;
    3) action_reply; pause ;;
    4) action_view_logs; pause ;;
    5) read -rp "Cerca: " t; grep -Rin --color=always -E "$t" "$THREAD_DIR" || echo "Nessun risultato"; pause ;;
    6) action_delete; pause ;;
    q|Q) exit 0 ;;
    *) continue ;;
  esac
done
