#!/bin/bash
set -euo pipefail
ROOT="${1:-/review/docker}"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
fake_epoch="$(date +%s)"
date(){ if [[ "$1" == +%s ]]; then echo "$fake_epoch";else command date "$@";fi; }
SH_DIAGNOSTIC=false; CHECK_ONLY=false; DRY_RUN=false
SH_STATE_DIR_OVERRIDE="$tmp/state"; SH_LOG_DIR_OVERRIDE="$tmp/log"
source "$ROOT/scripts/lib-common.sh"; source "$ROOT/scripts/lib-policy.sh"
# Only for these simulations. All hardware and container operations are stubbed.
SH_REMEDIATION_ENABLED=true; SH_L4_REBOOT_ENABLED=true; SH_HEARTBEAT_ENABLED=true
WWAN_RECOVERY_ENABLED=true; WWAN_USB_REBOOT_ENABLED=true; WWAN_MM_REBOOT_ENABLED=true
ALLOW_DOCKER_DAEMON_RESTART=true; ALLOW_STOPPED_CONTAINER_START=true
sh_can_act(){ [[ "$SH_REMEDIATION_ENABLED" == true ]]; }
REMOTE_SAFE_MAX_REBOOTS_24H=1
source "$ROOT/scripts/lib-checks.sh"
source "$ROOT/scripts/lib-remediation.sh"
source "$ROOT/scripts/lib-incidents.sh"
REBOOT_ENABLED=true
RESTART_COOLDOWN_SECONDS=150
REMOTE_SAFE_CRITICAL_CHECKS="porta-443 caddy-http netbird-server netbird-proxy ddns-updater"
NETWORK_STATE=OK; NETWORK_OK=true; NETWORK_PUBLIC_IP=192.0.2.2
ORCHESTRATOR_INTERVAL=120
log(){ :; }
telegram_send(){ echo delivered >> "$tmp/messages"; }
run_on_host(){ echo forbidden >> "$tmp/host"; return 99; }
timeout(){ shift 3; "$@"; }
docker(){
    case "$1" in
      restart) echo "$2" >> "$tmp/actions";;
      top) printf 'STAT COMMAND\nSs nginx\n%s node-MainThread\n' "$node";;
      info) return 0;;
      *) return 99;;
    esac
}
getent(){ if [[ "$dns" == unknown ]];then return 2;fi;echo "$dns STREAM"; }
container_snapshot(){ SNAP_RUNNING=true;SNAP_STATUS=running;SNAP_HEALTH="$health";SNAP_STARTED='2020-01-01T00:00:00Z'; }
expect(){ local actual=0 want=$1;shift; "$@" || actual=$?; [[ "$actual" == "$want" ]] || { echo "FAIL $scenario expected $want got $actual";exit 1; }; }
declare -A CHECK_RESULTS=() CHECK_REASONS=()
setup(){
  : > "$tmp/actions";: > "$tmp/messages";: > "$tmp/host"
  [[ "$STATE_DIR" == "$tmp/state" ]] || exit 1
  rm -rf -- "$tmp/state"; mkdir -p "$tmp/state"
  CHECKS_FILE="$tmp/checks"
  cat > "$CHECKS_FILE" <<'LIST'
porta-443|tcp_port|127.0.0.1:443||caddy
caddy-http|container_healthy|caddy||caddy
netbird-server|container_healthy|netbird-server||netbird-server
netbird-proxy|container_healthy|netbird-proxy||netbird-proxy
ddns-updater|container_healthy|ddns-updater||ddns-updater
sample|container_healthy|sample||sample
LIST
  prepare_incidents
  for k in "${!CHECK_INCIDENT[@]}";do CHECK_RESULTS[$k]=0;done
  health=unhealthy;node=Sl;dns=192.0.2.1
}
bad(){
    for k in "$@";do CHECK_RESULTS[$k]=1;set_current_level "$k" 3;done
    for ((i=0;i<9;i++)); do host_streaks;fake_epoch=$((fake_epoch+125));done
    host_streaks
}
health_files(){
    export SELF_HEALING_PID_DIR="$tmp/h" SELF_HEALING_STATE_DIR="$tmp/h"
    mkdir -p "$tmp/h";for f in watchdog orchestrator;do echo "$$" > "$tmp/h/$f.pid";done
    touch "$tmp/h/watchdog.state"
    real="$(command date +%s)"
    touch -d "@$((real-290))" "$tmp/h/last-cycle"
    echo "$$ $((real-168)) $((real-10))" > "$tmp/h/cycle-progress"
}
run(){
    local scenario=$1 k i
    setup
    case "$scenario" in
      cooldown) set_current_level sample 2;expect 0 escalate sample container_healthy sample '' sample
        fake_epoch=$((fake_epoch+122));expect 0 escalate sample container_healthy sample '' sample
        [[ $(get_current_level sample) == 2 && $(wc -l < "$tmp/actions") == 1 ]]
        fake_epoch=$((fake_epoch+122));expect 0 escalate sample container_healthy sample '' sample
        [[ $(get_current_level sample) == 3 && $(wc -l < "$tmp/actions") == 2 ]];;
      per_cycle_limit) for k in one two three;do expect 0 remediate_level2 "$k" "$k" container_healthy "$k" '';done
        [[ $(wc -l < "$tmp/actions") == 2 && "$L2_ATTEMPTED" == false ]];;
      stale_alert) touch "$STATE_DIR/notification-alerted.sample"; process_incidents;flush_recoveries
        [[ ! -s "$tmp/messages" && ! -f "$STATE_DIR/notification-alerted.sample" && -d "$STATE_DIR/old-alerts" ]];;
      early_recovery) CHECK_RESULTS[sample]=1
        for i in 1 2;do notification_observe_check sample 1;process_incidents;fake_epoch=$((fake_epoch+120));done
        [[ -f "$STATE_DIR/notification-alerted.sample" && $(wc -l < "$tmp/messages") == 1 ]]
        CHECK_RESULTS[sample]=0;notification_observe_check sample 0;process_incidents;flush_recoveries
        [[ ! -f "$STATE_DIR/notification-alerted.sample" && $(wc -l < "$tmp/messages") == 2 ]]
        process_incidents;flush_recoveries; [[ $(wc -l < "$tmp/messages") == 2 ]];;
      no_wrong_resolution) touch "$STATE_DIR/notification-alerted.caddy-http"; queue_recovery caddy-http container_healthy caddy 2
        CHECK_RESULTS[porta-443]=2;flush_recoveries;[[ ! -s "$tmp/messages" ]];;
      one_failure) bad ddns-updater; expect 1 host_quorum ddns-updater;;
      same_group) bad netbird-server netbird-proxy; expect 1 host_quorum netbird-server;;
      same_proxy) bad caddy-http porta-443; expect 1 host_quorum caddy-http;;
      apps_only) bad netbird-server ddns-updater;expect 1 host_quorum netbird-server;;
      independent) bad netbird-server caddy-http;expect 0 host_quorum netbird-server;;
      interrupted) bad netbird-server caddy-http;CHECK_RESULTS[netbird-server]=2;host_streaks
        fake_epoch=$((fake_epoch+125));CHECK_RESULTS[netbird-server]=1;host_streaks;expect 1 host_quorum caddy-http;;
      gap) bad netbird-server caddy-http;fake_epoch=$((fake_epoch+500));host_streaks;expect 1 host_quorum caddy-http;;
      stale_check) bad netbird-server caddy-http;fake_epoch=$((fake_epoch+91));expect 1 host_quorum caddy-http;;
      final_veto) bad netbird-server caddy-http;run_check(){ if [[ "$2" == caddy || "$2" == 127.0.0.1:443 ]];then return 0;else return 1;fi; }; expect 1 host_quorum netbird-server true;;
      recovered_during_notice) bad netbird-server caddy-http;set_current_level netbird-server 4
        NETWORK_OBSERVED_AT=$fake_epoch; state_write "$STATE_DIR/first-failure-ts.netbird-server" "$((fake_epoch-2000))"
        local recovered=false
        sleep(){ recovered=true; }
        run_check(){ if [[ "$recovered" == true && "$2" != netbird-server ]];then return 0;else return 1;fi; }
        expect 1 remediate_level4 netbird-server container_healthy netbird-server ''
        [[ "$recovered" == true && $(get_current_level netbird-server) == 3 && ! -e "$STATE_DIR/last-self-reboot" ]];;
      stable_confirmation) bad netbird-server caddy-http; run_check(){ return 1; }; expect 0 host_quorum netbird-server true;;
      no_action_l4) bad ddns-updater;set_current_level ddns-updater 4
        NETWORK_OBSERVED_AT=$fake_epoch;state_write "$STATE_DIR/first-failure-ts.ddns-updater" "$((fake_epoch-2000))"
        expect 1 remediate_level4 ddns-updater container_healthy ddns-updater ''; [[ $(get_current_level ddns-updater) == 3 ]];;
      ddns_change) state_write "$STATE_DIR/last-public-ip" "$dns";expect 2 check_dns_public_ipv4 example.test '';[[ "$CHECK_REASON" == ddns-propagazione ]];;
      ddns_window) state_write "$STATE_DIR/last-public-ip" "$NETWORK_PUBLIC_IP";state_write "$STATE_DIR/last-ip-change-ts" "$((fake_epoch-599))"
        expect 2 check_dns_public_ipv4 example.test '';fake_epoch=$((fake_epoch+1));expect 1 check_dns_public_ipv4 example.test '';;
      ddns_ready) state_write "$STATE_DIR/last-public-ip" "$dns";dns=$NETWORK_PUBLIC_IP;expect 0 check_dns_public_ipv4 example.test '';;
      dns_uncertain) dns=unknown;expect 2 check_dns_public_ipv4 example.test '';;
      termix_external) health=none;expect 0 check_container_healthy termix;[[ "$CHECK_REASON" == processi-termix-attivi ]];;
      termix_dead) health=none;node=Z;expect 2 check_container_healthy termix;;
      missing_health) health=none;expect 2 check_container_healthy other;;
      long_cycle) health_files;expect 0 bash "$ROOT/scripts/healthcheck.sh";;
      stalled_cycle) health_files;echo "$$ $((real-168)) $((real-150))" > "$tmp/h/cycle-progress";expect 1 bash "$ROOT/scripts/healthcheck.sh";;
      dead_worker) health_files;echo "99999999 $((real-168)) $real" > "$tmp/h/cycle-progress";expect 1 bash "$ROOT/scripts/healthcheck.sh";;
      stopped_watchdog) health_files;touch -d "@$((real-300))" "$tmp/h/watchdog.state";expect 1 bash "$ROOT/scripts/healthcheck.sh";;
      *) exit 2;;
    esac
    [[ ! -s "$tmp/host" ]]
}
for scenario in cooldown per_cycle_limit stale_alert early_recovery no_wrong_resolution one_failure same_group same_proxy apps_only independent interrupted gap stale_check final_veto recovered_during_notice stable_confirmation no_action_l4 ddns_change ddns_window ddns_ready dns_uncertain termix_external termix_dead missing_health long_cycle stalled_cycle dead_worker stopped_watchdog;do
    (run "$scenario")
    echo "PASS $scenario"
done
