#!/busybox/sh
# NetBird 0.80 loads TLS files at startup. Caddy remains the certificate issuer.
# Restart only the relay child when this domain's certificate pair changes.
set -eu
export PATH=/busybox:/usr/bin:/bin
relay_pid=
sleeper=
stop() {
    [ -z "$sleeper" ] || kill "$sleeper" 2>/dev/null || true
    [ -z "$relay_pid" ] || kill -TERM "$relay_pid" 2>/dev/null || true
    [ -z "$relay_pid" ] || wait "$relay_pid" 2>/dev/null || true
}
trap 'stop; exit 0' TERM INT
fingerprint() { sha256sum "$NB_TLS_CERT_FILE" "$NB_TLS_KEY_FILE"; }
while :; do
    previous=$(fingerprint)
    /go/bin/netbird-relay &
    relay_pid=$!
    while kill -0 "$relay_pid" 2>/dev/null; do
        sleep 30 &
        sleeper=$!
        wait "$sleeper" || true
        sleeper=
        current=$(fingerprint)
        if [ "$current" != "$previous" ]; then
            # Wait for both Caddy files to finish changing before restarting.
            sleep 2
            stable=$(fingerprint)
            [ "$stable" = "$current" ] || continue
            echo "Caddy certificate changed; restarting the relay child."
            kill -TERM "$relay_pid" 2>/dev/null || true
            wait "$relay_pid" 2>/dev/null || true
            relay_pid=
            break
        fi
    done
    if [ -n "$relay_pid" ]; then
        wait "$relay_pid" || exit $?
        exit 1
    fi
done
