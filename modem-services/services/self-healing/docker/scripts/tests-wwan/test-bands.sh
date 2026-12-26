#!/bin/bash
# Isolated test of the radio state machine. No QMI or access to the host.
set -euo pipefail
SCRIPT_DIR="${1:-/review/docker}/scripts"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
SH_STATE_DIR_OVERRIDE=$tmp/state; SH_LOG_DIR_OVERRIDE=$tmp/log
source "$SCRIPT_DIR/lib-common.sh"
source "$SCRIPT_DIR/lib-policy.sh"
source "$SCRIPT_DIR/lib-wwan.sh"
source "$SCRIPT_DIR/lib-bands.sh"
CONFIG_DIR=$tmp; WWAN_USB_PORT=6-1
SH_DIAGNOSTIC=false; CHECK_ONLY=false; DRY_RUN=false
SH_REMEDIATION_ENABLED=true; WWAN_RECOVERY_ENABLED=true; WWAN_BAND_POLICY=prefer_b3_n78
log(){ :; }
wwan_host(){ echo sync; }
wwan_now(){ echo "$clock"; }
wwan_boot(){ echo "$bid"; }
wwan_links_ok(){ [[ $usb == yes ]]; }
sh_can_act(){ [[ $policy == ok ]]; }
band_check_report(){ echo "$mock_decision"; }
band_safe_prefer(){ [[ $safe == yes ]]; }
band_safe_restore(){ [[ $safe == yes ]]; }
wwan_failed_twice(){ [[ $down == yes ]]; }
wwan_no_connectivity(){ [[ $tcp == fail ]]; }
band_qmi(){
    case "$1" in
      read-hierarchy|read) [[ "$radio" != unknown ]] || return 1; echo "$radio";;
      probe) echo "$phone";;
      prefer|restore) echo "$1" >> "$tmp/actions"; echo "$response";;
      *) return 1;;
    esac
}
tick(){
    local code=0
    clock=$((clock+122)); NETWORK_OBSERVED_AT=$clock
    printf 'observed_at=%s\nnetwork_state=%s\nnetwork_fail_samples=0\n' "$clock" "$watch" > "$STATE_DIR/watchdog.state"
    (band_cycle) || code=$?
    [[ $code == "${1:-0}" ]] || { echo "unexpected code $code at $clock";exit 1; }
}
ticks(){ local i;for ((i=0;i<$1;i++)); do tick;done; }
expect(){ [[ "$(paste -sd, "$tmp/actions")" == "$1" ]] || { echo "FAIL expected $1";cat "$tmp/actions";exit 1; }; }
reset_case(){
    STATE_DIR=$(mktemp -d "$tmp/state.XXXXXX")
    : > "$tmp/actions"
    bid=11111111-2222-3333-4444-555555555555
    mock_decision=approved; radio=b3; clock=1797882273; watch=OK
    safe=yes; phone=ready; down=no; tcp=fail; usb=yes; policy=ok; response=verified
    NETWORK_STATE=OK; NETWORK_SAMPLE=OK
}
band_lte_data(){ printf '%s\n' "$measurement"; }
measurement="LTE:
    RSSI: '-63 dBm'
    RSRP: '-98 dBm'
5G:
    RSRP: '-114 dBm'"
band_live_lte
for measurement in "5G:
    RSSI: '-63 dBm'
    RSRP: '-98 dBm'" "LTE:
    RSSI: '-90 dBm'
    RSRP: '-99 dBm'" "LTE:
    RSSI: '-60 dBm'
    RSRP: '-109 dBm'" "LTE:
    RSSI: '-63 dBm'
5G:
    RSRP: '-98 dBm'" "";do
    if band_live_lte;then exit 1;fi
done
reset_case
clock=1797882000; radio=auto;tick;tick;[[ ! -e "$STATE_DIR/bands-20261220.qualified" ]]
mock_decision=pending; ticks 6;expect ''
mock_decision=outage;ticks 5;mock_decision=approved;ticks 5;expect ''
reset_case
ticks 5;expect '';[[ "$(cat "$STATE_DIR/bands-20261220.qualified")" == approved ]]
down=yes;tcp=ok;ticks 4;expect ''
tcp=fail;phone=busy;tick;safe=no;phone=ready;tick;expect ''
safe=yes;tick 10;expect restore
radio=auto;down=no;tick 10;ticks 25;expect restore
watch=DEGRADED;tick;watch=OK;ticks 30;expect restore
tick 10;expect restore,prefer
radio=b3;tick 10;ticks 4;expect restore,prefer
down=yes;tick 10;radio=auto;down=no;tick 10;ticks 30;tick 10
radio=b3;down=yes;tick 10;tick 10;radio=auto;down=no;tick 10;ticks 36
expect restore,prefer,restore,prefer,restore
bid=22222222-2222-3333-4444-555555555555;ticks 32
expect restore,prefer,restore,prefer,restore
reset_case
radio=auto;ticks 2;tick 10;expect prefer
radio=b3;tick 10;tick
bid=22222222-2222-3333-4444-555555555555;clock=$((clock+3700));radio=auto
ticks 2;tick 10;expect prefer,prefer
reset_case
radio=auto;phone=busy;ticks 4;phone=ready;policy=bad;tick;expect ''
policy=ok;response=unconfirmed;tick 10;tick 10;ticks 12;expect prefer
reset_case
down=yes
for key in CHECK_ONLY SH_DIAGNOSTIC DRY_RUN;do (printf -v "$key" true;tick);done
touch "$CONFIG_DIR/wwan-recovery.pause";tick;rm "$CONFIG_DIR/wwan-recovery.pause"
usb=no;tick;usb=yes;radio=other;ticks 4;expect ''
radio=unknown;tick 1
radio=b3;down=no;WWAN_BAND_POLICY=off;tick;expect ''
WWAN_BAND_POLICY=auto;tick 10;expect restore
echo 'PASS bands: deadline, rejected report, adoption, fallback, TCP, calls, cooldown, retry limit, boot, unknown radio, pause, diagnostics, manual AUTO'
