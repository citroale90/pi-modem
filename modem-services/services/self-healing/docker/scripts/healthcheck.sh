#!/bin/bash
# A running worker is accepted only with recent progress, a previous successful
# cycle, and a hard limit on the elapsed time of the current attempt.
set -eu
pid_dir="${SELF_HEALING_PID_DIR:-/tmp/self-healing}"
max_age="${HEALTH_MAX_AGE_SECONDS:-240}"
interval="${ORCHESTRATOR_INTERVAL:-120}"
[[ "$max_age" =~ ^[1-9][0-9]{1,5}$ && "$interval" =~ ^[1-9][0-9]{0,5}$ ]] || exit 1
for role in watchdog orchestrator; do
    read -r pid < "$pid_dir/$role.pid" || exit 1
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || exit 1
    kill -0 "$pid" 2>/dev/null || exit 1
done
now="$(date +%s)"
watch="$(stat -c %Y "${SELF_HEALING_STATE_DIR:-/var/lib/self-healing}/watchdog.state" 2>/dev/null)" || exit 1
(( now>=watch && now-watch<max_age )) || exit 1
last="$(stat -c %Y "$pid_dir/last-cycle" 2>/dev/null)" || exit 1
(( now>=last )) || exit 1
if (( now-last<max_age )); then exit 0; fi
read -r worker start progress < "$pid_dir/cycle-progress" || exit 1
[[ "$worker" =~ ^[1-9][0-9]*$ && "$start" =~ ^[1-9][0-9]{9}$ && "$progress" =~ ^[1-9][0-9]{9}$ ]] || exit 1
kill -0 "$worker" 2>/dev/null || exit 1
(( start>=last && start-last<=interval+30 && now>=progress && progress>=start &&
   now-start<interval*3 && now-progress<interval && now-last<interval*4+30 )) || exit 1
