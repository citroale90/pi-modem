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
      prefer|restore|move-*) echo "$1" >> "$tmp/actions"; echo "$response";;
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
timeout(){
    [[ "$*" == *--nas-get-cell-location-info ]] || return 1
    [[ "$mock_nr" != unknown ]] || return 1
    echo "Successfully got cell location info"
    echo "Serving Cell ID: '100'"
    if [[ "$mock_nr" == yes ]];then echo "5GNR ARFCN: '636480'";fi
}
setup(){
    reset_case
    clock=1798346400; WWAN_BAND_POLICY=prefer_b7_n78; CA_PREFERRED_ENABLED=true
    radio=multi;mock_nr=yes
    printf 'approved\n' > "$STATE_DIR/bands-b7.qualified"
}
setup
rm "$STATE_DIR/bands-b7.qualified"
ticks 6;expect ''
setup
ticks 2;tick 10;expect move-multi-b7
radio=b7;tick 10;ticks 2;expect move-multi-b7
down=yes;watch=FAILED;tcp=ok;ticks 5;expect move-multi-b7
tcp=fail;phone=busy;tick;phone=ready;safe=no;tick;safe=yes;tick 10;expect move-multi-b7,move-b7-multi
radio=multi;tick 10;tick 10
radio=b3;tick 10;tick 10
radio=auto;tick 10;ticks 4;expect move-multi-b7,move-b7-multi,move-multi-b3,move-b3-auto
down=no;watch=OK;ticks 30;expect move-multi-b7,move-b7-multi,move-multi-b3,move-b3-auto
tick 10;expect move-multi-b7,move-b7-multi,move-multi-b3,move-b3-auto,move-auto-b7
radio=auto;tick 10;ticks 40;expect move-multi-b7,move-b7-multi,move-multi-b3,move-b3-auto,move-auto-b7
setup
radio=b7;mock_nr=no;ticks 4;mock_nr=unknown;tick;mock_nr=no;ticks 5;expect '';tick 10;expect move-b7-multi
setup
radio=b7;watch=FAILED;down=yes;response=unconfirmed
tick 10;tick 10;ticks 3;expect move-b7-multi
setup
radio=other;ticks 4;expect ''
radio=unknown;tick 1
setup
radio=auto;safe=no;ticks 5;safe=yes;phone=busy;tick;phone=ready;policy=blocked;tick
policy=ok;usb=no;tick;expect ''
setup
radio=b7;WWAN_BAND_POLICY=off;ticks 4;expect ''
WWAN_BAND_POLICY=auto;tick 10;expect move-b7-auto
setup
radio=b7;CA_PREFERRED_ENABLED=false;tick 10;expect move-b7-b3
setup
radio=b7;down=yes;watch=FAILED
for key in CHECK_ONLY SH_DIAGNOSTIC DRY_RUN;do (printf -v "$key" true;tick);done
touch "$CONFIG_DIR/wwan-recovery.pause";tick;rm "$CONFIG_DIR/wwan-recovery.pause"
expect ''
echo 'PASS hierarchy'
# Caduta di prestazioni, con risposta sintetica del controller SQM.
setup
SQM_DEGRADE=1
radio=b7
eval "$(declare -f timeout | sed '1s/timeout/mock_timeout/')"
timeout(){
    if [[ "$*" == *"python3 -I -S -"* ]];then
        [[ "$decline" == yes ]]
    else
        mock_timeout "$@"
    fi
}
decline=no;ticks 10;expect ''
decline=yes;phone=busy;tick;expect ''
phone=ready;tick 10;expect move-b7-multi
radio=multi;tick 10;ticks 12;expect move-b7-multi
setup
radio=b7;SQM_DEGRADE=0;ticks 11;expect ''
echo 'PASS persistent delay / phone / cooldown / disabled'

# Adaptive uses the normal orchestrator guards and verifies eligibility twice.
setup
radio=b7;WWAN_BAND_POLICY=adaptive;SQM_DEGRADE=1
script_plan='multi verifica';consent=no
timeout(){
    case "$*" in
        *adaptive.py*check) [[ "$consent" == yes ]] && echo ready;;
        *adaptive.py*) echo "$script_plan";;
        *) mock_timeout "$@";;
    esac
}
ticks 5;expect ''
consent=yes;phone=busy;tick;expect ''
phone=ready;safe=no;tick;expect ''
safe=yes;script_plan='auto policy';tick;expect ''
script_plan='multi verifica';tick 10;expect move-b7-multi
radio=multi;tick 10;ticks 2
script_plan='b7 ripristino';tick 10;expect move-b7-multi,move-multi-b7
setup
radio=b7;WWAN_BAND_POLICY=adaptive;SQM_DEGRADE=0
ticks 5;expect ''
down=yes;watch=FAILED;tcp=fail
tick 10;expect move-b7-multi
echo 'PASS adaptive selection, rollback and outage precedence'
