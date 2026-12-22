#!/bin/bash
set -euo pipefail
ROOT="${1:-/review/docker}"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
SH_STATE_DIR_OVERRIDE="$tmp/state"; SH_LOG_DIR_OVERRIDE="$tmp/log"
source "$ROOT/scripts/lib-common.sh"; source "$ROOT/scripts/lib-policy.sh"
# Only for these simulations. All hardware and container operations are stubbed.
SH_REMEDIATION_ENABLED=true; SH_L4_REBOOT_ENABLED=true; SH_HEARTBEAT_ENABLED=true
WWAN_RECOVERY_ENABLED=true; WWAN_USB_REBOOT_ENABLED=true; WWAN_MM_REBOOT_ENABLED=true
ALLOW_DOCKER_DAEMON_RESTART=true; ALLOW_STOPPED_CONTAINER_START=true
sh_can_act(){ [[ "$SH_REMEDIATION_ENABLED" == true ]]; }
REMOTE_SAFE_MAX_REBOOTS_24H=1
source "$ROOT/scripts/lib-remediation.sh"
source "$ROOT/scripts/lib-wwan.sh"
source "$ROOT/scripts/lib-wwan-host.sh"
CONFIG_DIR=$tmp
log(){ :; }
sync(){ [[ "$save" == yes ]]; }
date(){ if [[ "${1:-}" == +%s ]];then echo "$clock";else command date "$@";fi; }
wwan_boot(){ echo "$boot_id"; }
rescue_uptime(){ echo "$age"; }
rescue_usb(){ [[ "$device" != unknown ]] || return 1; usb=$device; }
ip(){
    case "$*" in
        '-6 route show default') [[ "$route" != v6 ]] || echo "default dev eth1";;
        '-4 route show default') case "$route" in alt) echo 'default dev eth1';; cell) echo 'default dev wwan0';; esac;;
        '-4 route get '*) echo 'default dev wwan0';;
        *) return 1;;
    esac
    return 0
}
wwan_counts(){ w_rx=$rxc; w_tx=$txc; }
timeout(){ [[ "$tcp" == yes ]] && return 0;return 124; }
network_probe(){
    case "$internet" in no) NETWORK_SAMPLE=FAILED;return 1;; yes) NETWORK_SAMPLE=OK;return 0;; *) NETWORK_SAMPLE=FAILED;return 2;; esac
}
sleep(){
    [[ "$1" == 30 ]] || return 1
    clock=$((clock+30))
    case "$during" in
      usb) device=present;; net) internet=yes;; pause) touch "$CONFIG_DIR/wwan-recovery.pause";;
      watchdog) echo 'network_state=OK' > "$STATE_DIR/watchdog.state";;
      owner) pid=4455;; mm) mm_rc=0;; other) echo "$clock" > "$REBOOT_MARKER";;
    esac
}
wwan_host(){
    case "$*" in
        *'systemctl is-system-running') echo "$system";;
        *'nmcli radio wwan') echo "$radio";;
        *'nmcli -t --escape no -f TYPE,AUTOCONNECT,DEVICE,UUID connection show') echo "gsm:yes:$mock_dev:$uuid";;
        *'systemctl show ModemManager.service'*) printf 'MainPID=%s\nActiveState=%s\nSubState=running\nUnitFileState=enabled\n' "$pid" "$svc";;
        *'GetConnectionUnixProcessID s org.freedesktop.ModemManager1') echo "u $pid";;
        *'Get ss org.freedesktop.NetworkManager Version') echo 'v s "1.52.1"';return "$nm_rc";;
        *'Get ss org.freedesktop.ModemManager1 Version') echo 'v s "1.24.0"';return "$mm_rc";;
        *'ip -4 route get '*) return "$route_rc";;
        '8 /usr/bin/systemctl --no-block try-restart ModemManager.service') echo mm >> "$tmp/actions";return "$restart_rc";;
        *) echo "forbidden" >> "$tmp/actions";return 99;;
    esac
}
run_on_host(){ [[ "$*" == /sbin/reboot ]] && echo pi >> "$tmp/actions" || echo forbidden >> "$tmp/actions"; }
expect(){
    local got
    got="$(tr '\n' ' ' < "$tmp/actions")"
    [[ "${got% }" == "$1" ]] || { echo "FAIL $scenario expected [$1] got [$got]";exit 1; }
}
tick(){
    clock=$((clock+125));age=$((age+125));txc=$((txc+10))
    NETWORK_OBSERVED_AT=$clock
    printf 'v1\nobserved_at=%s\nnetwork_state=%s\nnetwork_fail_samples=8\nnetwork_started_ts=%s\n' "$((clock-wd_age))" "$wd" "$((clock-800))" > "$STATE_DIR/watchdog.state"
    printf 'v1 %s %s idle 0 0 0 0 0 %s 0 %s none\n' "$boot_id" "$known" "$soft" "$good" > "$STATE_DIR/wwan-recovery.v1"
    rescue_cycle
}
ticks(){ local j;for ((j=0;j<$1;j++));do tick;done; }
run(){
    local scenario=$1 i
    [[ "$STATE_DIR" == "$tmp/state" ]] || exit 1
    rm -rf -- "$STATE_DIR";mkdir -p "$STATE_DIR";rm -f -- "$CONFIG_DIR/wwan-recovery.pause"
    : > "$tmp/actions"
    clock=1800000000;age=20000;boot_id=11111111-2222-3333-4444-555555555555
    known=bbbbbbbb-1111-2222-3333-aaaaaaaaaaaa;uuid=$known
    SH_DIAGNOSTIC=false;CHECK_ONLY=false;DRY_RUN=false;REBOOT_ENABLED=true
    [[ "$REMOTE_SAFE_MAX_REBOOTS_24H" == 1 ]]
    NETWORK_STATE=OK;NETWORK_SAMPLE=OK;NETWORK_FAILURE_COUNT=0
    device=present;mock_dev=cdc-wdm0;route=none;route_rc=2;radio=enabled;system=running;pid=1100;svc=active
    mm_rc=0;nm_rc=0;soft=0;good=2;wd=OK;wd_age=3;during=none;internet=no;save=yes
    rxc=4;txc=9;tcp=no;restart_rc=0
    tick
    [[ -s "$STATE_DIR/wwan-host.v1" ]] || { echo 'FAIL not armed';exit 1; }
    NETWORK_STATE=UNREACHABLE;NETWORK_SAMPLE=FAILED;NETWORK_FAILURE_COUNT=4;wd=DEGRADED
    device=missing;mock_dev='';good=0
    if [[ "$scenario" == mm_* ]];then device=present;mm_rc=124;fi
    case "$scenario" in
        usb_loss) ticks 5;expect '';tick;expect pi;ticks 25;expect pi;! remote_safe_can_reboot;return 0;;
        identity_lost) ticks 5;WWAN_USB_PORT=2-2;ticks 12;;
        mm_change_identity) ticks 2;WWAN_USB_PRODUCT_ID=9002;ticks 8;;
        usb_bounce) ticks 5;device=present;tick;device=missing;ticks 5;;
        usb_veto) during=usb;ticks 6;;
        usb_ambiguous) device=unknown;ticks 9;;
        usb_net_veto) during=net;ticks 6;;
        usb_mm_missing) svc=inactive;ticks 9;;
        mm_stuck) ticks 2;expect '';tick;expect mm;pid=1122;ticks 6;expect mm;tick;expect 'mm pi';ticks 14;expect 'mm pi';return;;
        mm_recovery) ticks 3;mm_rc=0;ticks 15;expect mm;return;;
        mm_denied) mm_rc=1;ticks 12;;
        mm_bus_fault) nm_rc=124;ticks 12;;
        mm_inactive) svc=inactive;ticks 12;;
        mm_rejected) restart_rc=1;ticks 16;expect mm;return;;
        mm_last_second) during=mm;ticks 10;expect mm;return;;
        mm_pid_change) during=owner;ticks 10;expect mm;return;;
        mm_stale) ticks 3;clock=$((clock+1900));age=$((age+1900));ticks 9;expect mm;return;;
        mm_traffic) route=cell;for i in {1..10};do rxc=$((rxc+1));tick;done;;
        mm_numeric) route=cell;tcp=yes;ticks 8;;
        mm_cell_silent) route=cell;ticks 10;expect 'mm pi';return;;
        mm_rotating) for i in {1..12}; do pid=$((pid+1));tick;done;;
        mm_last_network) during=net;ticks 10;expect mm;return;;
        mm_only_once) ticks 3;mm_rc=0;NETWORK_STATE=OK;NETWORK_SAMPLE=OK;good=2;tick
            NETWORK_STATE=UNREACHABLE;NETWORK_SAMPLE=FAILED;mm_rc=124;good=0;ticks 12;expect mm;return;;
        online) NETWORK_STATE=OK;NETWORK_SAMPLE=OK;ticks 9;;
        operator) device=present;ticks 10;;
        watchdog_ok) wd=OK;ticks 9;;
        watchdog_stale) wd_age=166;ticks 9;;
        watchdog_recovers) during=watchdog;ticks 6;;
        maintenance) touch "$CONFIG_DIR/wwan-recovery.pause";ticks 9;;
        last_pause) during=pause;ticks 6;;
        unarmed) rm -- "$STATE_DIR/wwan-host.v1";ticks 10;;
        rebooted) boot_id=aaaaaaaa-2222-3333-4444-555555555555;ticks 9;;
        startup) age=10;ticks 9;;
        settling) soft=$clock;ticks 9;;
        disabled) REBOOT_ENABLED=false;ticks 9;;
        dry_run) DRY_RUN=true;ticks 9;;
        diagnostic) SH_DIAGNOSTIC=true;ticks 9;;
        check_only) CHECK_ONLY=true;ticks 9;;
        alternative) route=alt;ticks 9;;
        ipv6) route=v6;ticks 9;;
        policy_route) route_rc=0;ticks 9;;
        ip_error) route_rc=1;ticks 9;;
        radio_off) radio=disabled;ticks 9;;
        profile_change) uuid=aaaaaaaa-1111-2222-3333-aaaaaaaaaaaa;ticks 9;;
        system_shutdown) system=stopping;ticks 9;;
        no_probe) internet=error;ticks 6;;
        previous_reboot) echo "$((clock-50000))" > "$REMOTE_SAFE_REBOOT_LEDGER";ticks 8;;
        previous_marker) echo "$((clock-50000))" > "$REBOOT_MARKER";ticks 8;;
        other_reboot) during=other;ticks 6;;
        previous_day) echo "$((clock-86500))" > "$REMOTE_SAFE_REBOOT_LEDGER";ticks 6;expect pi;return;;
        broken_ledger) echo broken > "$REMOTE_SAFE_REBOOT_LEDGER";ticks 6;;
        damaged_state) echo broken > "$STATE_DIR/wwan-host.v1";if tick; then exit 1;fi;;
        persistence) ticks 5;save=no;if tick;then exit 1;fi;;
        gap) ticks 5;age=$((age+400));clock=$((clock+400));ticks 4;;
        *) exit 2;;
    esac
    expect ''
}
for scenario in usb_loss identity_lost mm_change_identity usb_bounce usb_veto usb_ambiguous usb_net_veto usb_mm_missing mm_stuck mm_recovery mm_denied mm_bus_fault mm_inactive mm_rejected mm_last_second mm_pid_change mm_stale mm_traffic mm_numeric mm_cell_silent mm_rotating mm_last_network mm_only_once online operator watchdog_ok watchdog_stale watchdog_recovers maintenance last_pause unarmed rebooted startup settling disabled dry_run diagnostic check_only alternative ipv6 policy_route ip_error radio_off profile_change system_shutdown no_probe previous_reboot previous_marker other_reboot previous_day broken_ledger damaged_state persistence gap;do
    echo "TEST pi_$scenario"
    (run "$scenario")
    echo "PASS pi_$scenario"
done
