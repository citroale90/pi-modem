# Solo esiti sintetici. Qualsiasi errore di telemetria lascia operativo il recupero guasti.
radio_report(){
    local mask=$1 pref=$2 file=$STATE_DIR/radio-status.v1 a=0 before=none old='' at=0 reason=avvio ddns=unknown discard
    if [[ -f "$file" && ! -L "$file" ]];then
        read -r a before old at reason discard <"$file" || return 1
        [[ "$at" =~ ^[0-9]{1,10}$ && "$a" =~ ^[0-9]{1,10}$ ]] || return 1
    fi
    if [[ "$before" != "$mask" ]];then
        at=$now
        if [[ "$before" != none ]];then reason=esterno;fi
        if [[ -f "$STATE_DIR/radio-change.v1" ]];then
            local sent src dst why
            read -r sent src dst why < "$STATE_DIR/radio-change.v1" || return 1
            if [[ "$sent" =~ ^[1-9][0-9]{9}$ && "$src" == "$before" && "$dst" == "$mask" ]] && (( sent>=a && now>=sent && now-sent<=600 )); then
                at=$sent; reason=$why
            fi
        fi
    fi
    if [[ -r /run/ddns-status/updates.json ]]; then
        ddns="$(python3 -I -S "$SCRIPT_DIR/ddns-status.py")" || ddns=unknown
    fi
    [[ "$ddns" == sync || "$ddns" == pending ]] || ddns=unknown
    state_write "$file" "$now $mask $pref $at $reason $ddns"
}
radio_degraded(){
    # Mai su un profilo manuale, durante una sessione attiva o su dati vecchi.
    [[ "${SQM_DEGRADE:-0}" == 1 && ( "$current" == b7 || "$current" == multi ) && "$preferred" == b7 && "$nr" == yes ]] || return 1
    (( now-stable>=900 && now-attempt_at>=900 )) || return 1
    local stamp=0
    if [[ -e "$STATE_DIR/radio-degrade.v1" ]];then
        read -r stamp < "$STATE_DIR/radio-degrade.v1" || return 1
        [[ "$stamp" =~ ^[1-9][0-9]{9}$ ]] && (( now-stamp>=3600 )) || return 1
    fi
    timeout -k 1 4 python3 -I -S - "$current" <<'PY'
import sys,json,time,socket
try:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2);s.connect('/run/pi-sqm/control');s.sendall(b'quality\n')
        d=json.loads(s.makefile('rb').readline(32768))
    ok=all(d[k] is True for k in ('ok','active','enabled','quiet','slow','storage')) and d['profile']==sys.argv[1]
    ok=ok and d['call'] is False and d['remote'] is False and d['ddns']=='sync' and 0<=d['age']<=12 and 0<=time.time()-d['observed']<=300
    # A quiet instant at the beginning of a speed test is not a maintenance window.
    # This additional veto never requests a band change or renews the data session.
    ok=ok and d.get('session',{}).get('busy') is False
    ok=ok and d.get('comparison',{}).get('suggested')=={'b7':'multi','multi':'b3'}[sys.argv[1]]
except Exception:ok=False
sys.exit(0 if ok else 1)
PY
}
