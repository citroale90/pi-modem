#!/bin/bash
# ==============================================================================
# entrypoint.sh — Avvia watchdog DDNS + self-healing orchestrator nello
# stesso container. Se uno dei due processi termina inaspettatamente,
# l'intero container esce: Docker (restart: always, già presente nel
# compose) lo fa ripartire da zero pulito, invece di continuare a girare
# con solo metà della logica attiva senza che nessuno se ne accorga.
# ==============================================================================
set -e

ORCHESTRATOR_INTERVAL="${ORCHESTRATOR_INTERVAL:-120}"

log() {
	echo "[$(date '+%d/%m/%Y %H:%M:%S')] [entrypoint] [INFO] $*"
}

PID_DIR="/tmp/self-healing"
mkdir -p "${PID_DIR}"
workers=()
if [[ "${SQM_ENABLED:-0}" == 1 ]]; then
    bash /opt/sqm-guard.sh &
    workers+=("$!")
    cleanup_sqm() {
        kill -TERM "${workers[0]}" 2>/dev/null || :
        wait "${workers[0]}" 2>/dev/null || :
    }
    trap cleanup_sqm EXIT
    trap 'exit 0' TERM INT
fi
rm -f "${PID_DIR}/last-cycle"   # creato solo dal primo ciclo riuscito

# Stagger: watchdog parte subito, orchestrator dopo 30s per evitare race
# su risorse condivise (Docker socket, checks di stato iniziali)
log "avvio watchdog.sh (monitoraggio DDNS + degrado rete)"
bash ${WATCHDOG_CMD:-/watchdog.sh} &
WATCHDOG_PID=$!
echo "${WATCHDOG_PID}" > "${PID_DIR}/watchdog.pid"
log "watchdog avviato (PID=${WATCHDOG_PID}), attesa 30s prima dell'orchestratore"
sleep 30

log "avvio self-healing orchestrator (ciclo ogni ${ORCHESTRATOR_INTERVAL}s)"
(
	# set +e qui dentro: un singolo ciclo dell'orchestratore che fallisce
	# (es. errore transitorio, variabile non definita per un edge case)
	# non deve terminare il loop intero — verrà solo loggato, e il ciclo
	# successivo riprova normalmente. set -e ereditato dal padre farebbe
	# uscire l'intero subshell al primo fallimento, con l'effetto
	# indesiderato di riavviare tutto il container (incluso il watchdog
	# DDNS sano) per un problema isolato di un solo ciclo.
	set +e
	CYCLE_TIMEOUT=$(( ORCHESTRATOR_INTERVAL * 3 ))
	while true; do
		# timeout: se un ciclo si blocca (Docker appeso, curl senza risposta,
		# ecc.) viene ucciso dopo 3 intervalli invece di stallare per sempre.
		# flock nell'orchestratore si rilascia da solo alla kill.
		timeout -k 30 "${CYCLE_TIMEOUT}" \
			bash ${ORCHESTRATOR_CMD:-/self-healing/scripts/healing-orchestrator.sh}
		rc=$?
		if [ "${rc}" -eq 124 ] || [ "${rc}" -eq 137 ]; then
			log "WARN: ciclo orchestratore ucciso per timeout (${CYCLE_TIMEOUT}s)"
		fi
		# Heartbeat per l'healthcheck Docker del container self-healing:
		# se questo file smette di aggiornarsi, il container diventa unhealthy
		# e autoheal lo riavvia.
		if [ "${rc}" -eq 0 ]; then
			touch "${PID_DIR}/last-cycle"
		else
			log "WARN: ciclo orchestratore fallito (exit=${rc}); heartbeat non aggiornato"
		fi
		sleep "${ORCHESTRATOR_INTERVAL}"
	done
) &
ORCH_PID=$!
echo "${ORCH_PID}" > "${PID_DIR}/orchestrator.pid"

log "entrambi i processi avviati (watchdog=${WATCHDOG_PID}, orchestrator=${ORCH_PID})"

# wait -n si sblocca appena UNO dei due termina, qualunque sia.
# Se muore uno dei due, non ha senso continuare con l'altro a metà:
# usciamo e lasciamo che Docker riavvii tutto pulito.
# set +e qui: senza disabilitarlo, l'errexit ereditato farebbe terminare lo
# script silenziosamente nell'istante in cui wait -n ritorna un codice non
# zero (es. un crash del watchdog con exit 42), SALTANDO le righe di log e
# l'exit esplicito sotto. L'exit code finale sarebbe comunque corretto
# (propagato automaticamente da errexit), ma perderemmo completamente la
# riga di log che spiega perché il container si è fermato — fondamentale
# per il debug quando si guarda `docker logs` dopo un riavvio imprevisto.
set +e
wait -n "${WATCHDOG_PID}" "${ORCH_PID}" "${workers[@]}"
EXIT_CODE=$?

log "un sotto-processo è terminato (exit=${EXIT_CODE}), arresto il container per permettere un riavvio pulito"
exit "${EXIT_CODE}"
