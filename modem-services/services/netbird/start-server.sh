#!/usr/bin/bash
# Give a local identity provider time to start. NetBird remains the authority
# for OIDC validation and authentication. Never log the discovery response.
set -u
trap 'exit 143' TERM
trap 'exit 130' INT

ready() {
    local reply
    reply=$(printf 'GET %s.well-known/openid-configuration HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n' "$path" "$host" |
        timeout -k 1 "$1" openssl s_client -connect "$host:443" -servername "$host" \
            -verify_hostname "$host" -verify_return_error -quiet 2>/dev/null) || return 1
    [[ "$reply" == HTTP/1.?\ 200\ * && "$reply" == *'"issuer"'* && "$reply" == *"https://$host$path"* ]]
}

issuer=${PDM_OIDC_ISSUER:-}
limit=${PDM_OIDC_WAIT:-40}
if [[ ${1:-} == --config && $limit =~ ^([1-9]|[1-5][0-9]|60)$ &&
      $issuer =~ ^https://([a-zA-Z0-9][a-zA-Z0-9.-]*)(/[a-zA-Z0-9_/-]*)?$ ]]; then
    host=${BASH_REMATCH[1]}
    path=${BASH_REMATCH[2]:-/}
    path=${path%/}/
    if command -v timeout >/dev/null && command -v openssl >/dev/null; then
        delay=1
        end=$((SECONDS+limit))
        while (( SECONDS < end )); do
            left=$((end-SECONDS))
            (( left > 0 )) || break
            if ready "$(( left < 4 ? left : 4 ))"; then
                echo 'OIDC discovery available'
                break
            fi
            left=$((end-SECONDS))
            (( left > 0 )) || break
            sleep "$(( left < delay ? left : delay ))"
            (( delay < 4 )) && delay=$((delay*2))
        done
        if (( SECONDS >= end )); then echo 'OIDC wait expired, starting NetBird' >&2; fi
    fi
fi
exec /go/bin/netbird-server "$@"
