#!/bin/bash
set -euo pipefail
mkdir -p /var/log /var/lib/sms-collector /sms/threads
touch /var/log/sms-collector.log

echo "[INFO] Avvio SMS collector via ModemManager (nessuna TTY diretta)..."
export LOG_TO_STDERR=0
exec /usr/local/bin/sms-collector.sh --foreground
