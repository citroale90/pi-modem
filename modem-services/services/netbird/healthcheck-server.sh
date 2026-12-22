#!/usr/bin/bash
# Official API response exercises the application and its configured store.
# /health on :9000 panics upstream when the embedded relay is disabled.
set -euo pipefail
exec 3<>/dev/tcp/127.0.0.1/80
printf 'GET /api/instance HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n' >&3
IFS= read -r -t 3 status <&3
[[ "${status}" =~ ^HTTP/1\.[01][[:space:]]200[[:space:]] ]]
body=''
while IFS= read -r -t 2 line <&3; do body+="${line}"; done
[[ "${body}" =~ \"setup_required\"[[:space:]]*:[[:space:]]*false ]]
