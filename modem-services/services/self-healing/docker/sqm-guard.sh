#!/bin/bash
# Supervisione autonoma: un guasto di SQM non ferma DDNS, telefonia o recupero 5G.
set -u
beat=/tmp/self-healing/sqm-beat
worker=
stop_worker(){
    if [[ -n "$worker" ]]; then
        kill -TERM "$worker" 2>/dev/null || :
        for i in {1..20}; do kill -0 "$worker" 2>/dev/null || break; sleep .1; done
        kill -KILL "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
    fi
    worker=
    python3 -B /opt/sqm.py --cleanup || echo '[sqm] verifica ripristino necessaria' >&2
}
trap 'stop_worker; exit 0' TERM INT
while :; do
    touch "$beat"
    python3 -B /opt/sqm.py &
    worker=$!
    while kill -0 "$worker" 2>/dev/null; do
        stamp=$(stat -c %Y "$beat" 2>/dev/null || echo 0)
        (( $(date +%s) - stamp < 24 )) || break
        sleep 1
    done
    echo '[sqm] controllo fermo o scaduto, recupero locale' >&2
    stop_worker
    sleep 12
done
