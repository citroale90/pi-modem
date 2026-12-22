#!/bin/bash
set -euo pipefail
ROOT="${1:-/review/docker}";SUITE="$(mktemp -d /tmp/automatic-recovery.XXXXXX)";trap 'rm -rf "$SUITE"' EXIT
setup() {
 TMP="$(mktemp -d "$SUITE/case.XXXXXX")";SH_STATE_DIR_OVERRIDE="$TMP/state";SH_LOG_DIR_OVERRIDE="$TMP/log";SH_DIAGNOSTIC=false;SH_CONFIG_ONLY=false
 unset ALLOW_STOPPED_CONTAINER_START
 source "$ROOT/scripts/lib-common.sh"; source "$ROOT/scripts/lib-policy.sh"
# Only for these simulations. All hardware and container operations are stubbed.
SH_REMEDIATION_ENABLED=true; SH_L4_REBOOT_ENABLED=true; SH_HEARTBEAT_ENABLED=true
WWAN_RECOVERY_ENABLED=true; WWAN_USB_REBOOT_ENABLED=true; WWAN_MM_REBOOT_ENABLED=true
ALLOW_DOCKER_DAEMON_RESTART=true; ALLOW_STOPPED_CONTAINER_START=true
sh_can_act(){ [[ "$SH_REMEDIATION_ENABLED" == true ]]; }
REMOTE_SAFE_MAX_REBOOTS_24H=1;source "$ROOT/scripts/lib-checks.sh";source "$ROOT/scripts/lib-remediation.sh";source "$ROOT/scripts/lib-incidents.sh"
 notify() { echo "$*" >> "$TMP/messages";return 0; }
 run_on_host() {
  local IFS=' '
  echo forbidden >> "$TMP/host-actions";return 99
 }
 timeout() { [[ "$1" == -k ]];shift 3;"$@"; }
 docker() { [[ "$1" == restart && "$#" == 2 ]] || return 99;echo "$2" >> "$TMP/actions"; }
 container_snapshot() { SNAP_RUNNING=false;SNAP_STATUS=exited;SNAP_HEALTH=none;SNAP_STARTED='2020-01-01T00:00:00Z'; }
 PROTECTED_CONTAINERS=eth-server;ALLOW_PROTECTED_CONTAINER_RESTART=true
}
expect() { local rc=0 expected="$1";shift;"$@" || rc=$?;[[ "$rc" == "$expected" ]]; }
test_recovery_fixture_enabled_and_observable() {
 setup;[[ "$ALLOW_STOPPED_CONTAINER_START" == true ]];print_effective_configuration > "$TMP/config"
 grep -qx 'ALLOW_STOPPED_CONTAINER_START=true' "$TMP/config";grep -qx 'SOURCE_ALLOW_STOPPED_CONTAINER_START=safety.conf' "$TMP/config"
}
test_all_monitored_containers_can_be_recovered() {
 setup;local name
 for name in autoheal crowdsec crowdsec-firewall-bouncer authentik-postgresql authentik-server authentik-worker caddy ddns-updater eth-server termix vaultwarden modem-ui sms-service telephone-service mail-example netbird-server netbird-relay netbird-dashboard netbird-proxy;do
  SH_ACTIONS_THIS_CYCLE=0
  expect 0 remediate_level2 "$name" "$name" container_healthy "$name"
 done
 [[ $(wc -l < "$TMP/actions") == 19 && $(grep -c "^ddns-updater$" "$TMP/actions") == 1 ]];[[ ! -e "$TMP/host-actions" ]]
}
test_ladder_observes_before_targeted_recovery() {
 setup;local i;LEVEL1_MAX_ATTEMPTS=3
 for i in 1 2 3;do expect 0 escalate crowdsec-healthy container_healthy crowdsec '' crowdsec;[[ ! -e "$TMP/actions" ]];done
 [[ $(get_current_level crowdsec-healthy) == 2 ]]
 expect 0 escalate crowdsec-healthy container_healthy crowdsec '' crowdsec
 [[ $(cat "$TMP/actions") == crowdsec ]];[[ ! -e "$TMP/host-actions" ]]
 expect 0 remediate_level2 crowdsec-healthy crowdsec container_healthy crowdsec ''
 [[ $(wc -l < "$TMP/actions") == 1 ]]
}
test_healthy_companions_and_uncertain_states_are_untouched() {
 setup
 container_snapshot() { SNAP_RUNNING=false;SNAP_STATUS=exited;SNAP_HEALTH=none;SNAP_STARTED='2020-01-01T00:00:00Z';if [[ "$1" == crowdsec-firewall-bouncer ]];then SNAP_RUNNING=true;SNAP_STATUS=running;SNAP_HEALTH=healthy;fi; }
 expect 0 remediate_level2 crowdsec-healthy crowdsec,crowdsec-firewall-bouncer container_healthy crowdsec ''
 [[ $(cat "$TMP/actions") == crowdsec ]]
 container_snapshot() { SNAP_RUNNING=false;SNAP_STATUS=paused;SNAP_HEALTH=none;SNAP_STARTED=''; }
 expect 0 remediate_level2 paused paused container_healthy paused ''
 container_snapshot() { CHECK_REASON=inspect-unknown;return 2; }
 expect 0 remediate_level2 unknown unknown container_healthy unknown ''
 [[ $(wc -l < "$TMP/actions") == 1 ]]
}
test_explicit_disable_and_protected_guards_still_work() {
 setup;ALLOW_STOPPED_CONTAINER_START=false
 expect 0 remediate_level2 crowdsec crowdsec container_healthy crowdsec ''
 ALLOW_STOPPED_CONTAINER_START=true;ALLOW_PROTECTED_CONTAINER_RESTART=false
 expect 0 remediate_level2 eth-server eth-server container_healthy eth-server ''
 [[ ! -e "$TMP/actions" && ! -e "$TMP/host-actions" ]]
}
test_failed_restart_keeps_error_without_marking_success() {
 setup;docker() { return 1; }
 expect 0 remediate_level2 crowdsec crowdsec container_healthy crowdsec ''
 grep -q 'Restart crowdsec fallito' "$LOG_FILE";[[ ! -e "$STATE_DIR/cooldown.crowdsec" ]]
}
for test in test_recovery_fixture_enabled_and_observable test_all_monitored_containers_can_be_recovered test_ladder_observes_before_targeted_recovery test_healthy_companions_and_uncertain_states_are_untouched test_explicit_disable_and_protected_guards_still_work test_failed_restart_keeps_error_without_marking_success;do ( "$test" );echo "PASS $test";done
