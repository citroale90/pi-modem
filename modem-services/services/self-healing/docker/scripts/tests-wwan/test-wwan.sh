#!/bin/bash
# Test only. No modem, network, host namespace, runtime socket or production state.
set -euo pipefail
ROOT="${1:-/review/docker}"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
SH_STATE_DIR_OVERRIDE="$tmp/state"; SH_LOG_DIR_OVERRIDE="$tmp/log"
SH_DIAGNOSTIC=false; CHECK_ONLY=false; DRY_RUN=false
source "$ROOT/scripts/lib-common.sh"; source "$ROOT/scripts/lib-policy.sh"
# Only for these simulations. All hardware and container operations are stubbed.
SH_REMEDIATION_ENABLED=true; SH_L4_REBOOT_ENABLED=true; SH_HEARTBEAT_ENABLED=true
WWAN_RECOVERY_ENABLED=true; WWAN_USB_REBOOT_ENABLED=true; WWAN_MM_REBOOT_ENABLED=true
ALLOW_DOCKER_DAEMON_RESTART=true; ALLOW_STOPPED_CONTAINER_START=true
sh_can_act(){ [[ "$SH_REMEDIATION_ENABLED" == true ]]; }
REMOTE_SAFE_MAX_REBOOTS_24H=1
source "$ROOT/scripts/lib-wwan.sh"
CONFIG_DIR=$tmp
log(){ :; }
wwan_sync(){ return 0; }
wwan_now(){ echo "$clock"; }
wwan_boot(){ echo "$boot_id"; }
wwan_links_ok(){ return 0; } # Synthetic radio, no live sysfs in this suite.
wwan_counts(){ w_rx=$rx_count; w_tx=$tx_count; }
wwan_host(){
    case "$*" in
        *'mmcli -L -K') echo "modem-list.length : $modems";echo 'modem-list.value[1] : /org/freedesktop/ModemManager1/Modem/7' ;;
        *--voice-list-calls*) echo "modem.voice.call : $calls" ;;
        *'mmcli -m '*' -K')
            cat <<INFO
modem.generic.plugin : simtech
modem.generic.primary-port : cdc-wdm0
modem.generic.ports.value[7] : wwan0 (net)
modem.generic.state : $mm_state
modem.3gpp.registration-state : $registration
modem.generic.power-state : on
modem.generic.unlock-required : $sim
modem.generic.signal-quality.value : $mock_signal
modem.generic.signal-quality.recent : yes
INFO
        ;;
        *'nmcli radio wwan') echo "$radio" ;;
        *'nmcli -t --escape no -f TYPE,AUTOCONNECT,DEVICE,UUID connection show') echo "gsm:yes:$mock_dev:$uuid" ;;
        *'nmcli -g GENERAL.'*) printf '%s\n' "$nm_state" "$mock_reason" yes wwan0 "$auto_link" ;;
        *'nmcli --wait 38 connection up uuid '*' ifname cdc-wdm0') echo reconnect >> "$tmp/actions"; return "$cmd_rc" ;;
        *'mmcli --timeout=20 -m /org/freedesktop/ModemManager1/Modem/7 --reset') echo reset >> "$tmp/actions"; return "$cmd_rc" ;;
        *) echo "unexpected command" >> "$tmp/actions"; return 91;;
    esac
}
ip(){ if [[ "$mock_routes" == normal ]]; then echo "default dev wwan0"; elif [[ "$mock_routes" == alternate ]]; then echo 'default dev eth1'; fi; }
timeout(){
    (( tcp_tries+=1 ))
    if [[ "$direct" == yes || ( "$direct" == final && "$tcp_tries" -gt 2 ) ]]; then return 0; fi
    return 143
}
defaults(){
    clock=1800000000; rx_count=10; tx_count=20; boot_id=11111111-2222-3333-4444-555555555555
    modems=1; calls=0; mock_signal=90; registration=home; mm_state=connected; sim=sim-pin2; radio=enabled
    uuid=bbbbbbbb-1111-2222-3333-aaaaaaaaaaaa; mock_dev=cdc-wdm0; nm_state='100 (connected)'
    mock_reason='0 (no reason)'; auto_link=yes; mock_routes=normal; direct=no; cmd_rc=0
    wd=DEGRADED; age=5; delta=125; NETWORK_SAMPLE=OK; NETWORK_STATE=OK; NETWORK_FAILURE_COUNT=0
    : > "$tmp/actions"
    tick; tick
    NETWORK_SAMPLE=FAILED; NETWORK_STATE=UNREACHABLE; NETWORK_FAILURE_COUNT=4
}
tick(){
    clock=$((clock+delta));tx_count=$((tx_count+8));tcp_tries=0
    NETWORK_OBSERVED_AT=$clock
    printf 'v1\nobserved_at=%s\nnetwork_state=%s\nnetwork_fail_samples=8\nnetwork_started_ts=%s\n' "$((clock-age))" "$wd" "$((clock-800))" > "$STATE_DIR/watchdog.state"
    wwan_cycle
}
ticks(){ local i;for ((i=0;i<$1;i++)); do tick;done; }
expect(){ local actual;actual="$(tr '\n' ' ' <"$tmp/actions")"; [[ "${actual% }" == "$1" ]] || { echo "FAIL $scenario wanted [$1] got [$actual]";exit 1; }; }
run_case(){
   local scenario=$1
   rm -f "$STATE_DIR/wwan-recovery.v1" "$CONFIG_DIR/wwan-recovery.pause"
   defaults
   case "$scenario" in
      normal) NETWORK_STATE=OK; NETWORK_SAMPLE=OK; ticks 6;;
      maintenance) touch "$CONFIG_DIR/wwan-recovery.pause"; ticks 12;;
      diagnostic) SH_DIAGNOSTIC=true; ticks 12;;
      dryrun) DRY_RUN=true; ticks 12;;
      checkonly) CHECK_ONLY=true; ticks 12;;
      dns_only) direct=yes; ticks 12;;
      return_at_last_second) tick;direct=final;tick;;
      transient) tick;NETWORK_STATE=RECOVERING;tick;;
      single_monitor) wd=OK;ticks 10;;
      stale_monitor) age=166;ticks 8;;
      slow) NETWORK_STATE=SLOW;NETWORK_SAMPLE=SLOW;ticks 9;;
      operator) registration=searching;ticks 10;;
      low_signal) mock_signal=5;ticks 10;;
      sim_pin) sim=sim-pin;ticks 8;;
      voice_call) calls=1;ticks 10;;
      absent) modems=0;ticks 8;;
      ambiguous) modems=2;ticks 8;;
      different_profile) uuid=aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa;ticks 8;;
      other_route) mock_routes=alternate;ticks 6;;
      disabled) radio=disabled;ticks 8;;
      manual_stop) mock_reason='39 (User disconnected)';ticks 5;;
      identity_lost) tick;WWAN_USB_PORT=3-2;ticks 12;;
      identity_after_reconnect) ticks 2;expect reconnect;WWAN_USB_PRODUCT_ID=0123;ticks 10;expect reconnect
         [[ "$(awk '{print $10}' "$STATE_DIR/wwan-recovery.v1")" -gt 0 ]];return;;
      activity) for t in {1..10};do ((rx_count+=1));tick;done;;
      no_tx) for t in {1..6};do tx_count=0;tick;done;;
      new_boot) boot_id=99999999-2222-3333-4444-555555555555;ticks 10;;
      state_damage) echo 'corrupt' > "$STATE_DIR/wwan-recovery.v1"; if tick;then exit 1;fi;;
      state_unsaved) tick;wwan_sync(){ return 1; };if tick;then exit 1;fi;;
      lost_route) mock_routes=none;nm_state='30 (disconnected)';mock_dev='';mm_state=registered;ticks 2;expect reconnect;return;;
      ordered) tick;expect '';tick;expect reconnect;wwan_guard_host;ticks 4;expect reconnect;tick;expect 'reconnect reset';wwan_guard_host;ticks 40;expect 'reconnect reset';return;;
      reset_veto) ticks 6;calls=1;tick;expect reconnect;return;;
      reconnect_ok) ticks 2; NETWORK_SAMPLE=OK;NETWORK_STATE=OK;ticks 2;NETWORK_SAMPLE=FAILED;NETWORK_STATE=UNREACHABLE;ticks 8;expect reconnect;return;;
      command_timeout) cmd_rc=124;ticks 30;expect 'reconnect reset';return;;
      after_reset) ticks 7;NETWORK_STATE=OK;NETWORK_SAMPLE=OK;ticks 2;clock=$((clock+22000));NETWORK_SAMPLE=FAILED;NETWORK_STATE=UNREACHABLE;ticks 12;expect 'reconnect reset reconnect';return;;
      no_delayed_reset) ticks 2;clock=$((clock+1810));ticks 10;expect reconnect;return;;
      *) exit 2;;
   esac
   expect ''
}
for scenario in normal maintenance diagnostic dryrun checkonly dns_only return_at_last_second transient single_monitor stale_monitor slow operator low_signal sim_pin voice_call absent ambiguous different_profile other_route disabled manual_stop identity_lost identity_after_reconnect activity no_tx new_boot state_damage state_unsaved lost_route ordered reset_veto reconnect_ok command_timeout after_reset no_delayed_reset;do
   (run_case "$scenario")
   echo "PASS $scenario"
done

# Rilevamento dinamico su un albero USB simulato. Nessun dispositivo reale.
(
    source "$ROOT/scripts/lib-wwan.sh"
    wwan_sys_root(){ echo "$tmp/sys"; }
    wwan_boot(){ echo "$test_boot"; }
    test_boot=11111111-2222-3333-4444-555555555555
    test_profile=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee
    STATE_DIR="$tmp/auto-state"
    net="$tmp/sys/class/net/$WWAN_DATA_INTERFACE"
    ctl="$tmp/sys/class/usbmisc/$WWAN_CONTROL_PORT"
    base="$tmp/sys/bus/usb/devices"
    mkdir -p "$STATE_DIR" "$base"
    add_modem(){
        local id=$1 bus=${1%%-*}
        mkdir -p "$base/usb$bus" "$base/$id/$id:1.5" "$net" "$ctl"
        echo "$WWAN_USB_HUB_VENDOR_ID" > "$base/usb$bus/idVendor"
        echo "$WWAN_USB_HUB_PRODUCT_ID" > "$base/usb$bus/idProduct"
        echo "$WWAN_USB_VENDOR_ID" > "$base/$id/idVendor"
        echo "$WWAN_USB_PRODUCT_ID" > "$base/$id/idProduct"
        ln -sfn "$base/$id/$id:1.5" "$net/device"
        ln -sfn "$base/$id/$id:1.5" "$ctl/device"
    }
    blocked(){
        WWAN_USB_PORT=auto
        if wwan_select_port;then echo "unexpected selection $WWAN_USB_PORT ($1)";exit 1;fi
        wwan_paused
        echo "PASS auto_$1"
    }
    sh_valid_value WWAN_USB_PORT auto
    if sh_valid_value WWAN_USB_PORT auto1; then exit 1;fi
    blocked cold_start
    add_modem 2-1
    WWAN_USB_PORT=auto; wwan_select_port; [[ "$WWAN_USB_PORT" == 2-1 ]]
    echo 'PASS auto_first'
    mv "$base/2-1" "$tmp/old"
    add_modem 6-1
    WWAN_USB_PORT=auto; wwan_select_port; [[ "$WWAN_USB_PORT" == 6-1 ]]
    echo 'PASS auto_renumber'
    WWAN_USB_PORT=2-1; wwan_select_port; [[ "$WWAN_USB_PORT" == 2-1 ]]
    echo 'PASS auto_fixed'
    cp -R "$base/6-1" "$base/6-2";blocked duplicate
    mv "$base/6-2" "$tmp/second"
    echo 0000 > "$base/6-1/idProduct";blocked wrong_id
    add_modem 6-1
    echo 0000 > "$base/usb6/idProduct";blocked wrong_hub
    add_modem 6-1
    ln -sfn "$tmp/old/2-1:1.5" "$ctl/device";blocked split
    add_modem 6-1
    WWAN_USB_PORT=auto;wwan_select_port
    file="$STATE_DIR/wwan-recovery.v1"
    echo "v1 $test_boot $test_profile idle 0 0 0 0 0 0 0 2 none" >"$file"
    wwan_ident > "$file.identity"
    mv "$net" "$tmp/missing-net";blocked partial
    mv "$ctl" "$tmp/missing-control";blocked still_present
    mv "$base/6-1" "$tmp/missing-device"
    WWAN_USB_PORT=auto;wwan_select_port; [[ "$WWAN_USB_PORT" == 6-1 ]]
    echo 'PASS auto_missing_same_boot'
    ( WWAN_USB_VENDOR_ID=abcd; blocked changed_settings )
    ( test_boot=99999999-2222-3333-4444-555555555555;blocked stale_boot )
    add_modem 4-2.1
    WWAN_USB_PORT=auto;wwan_select_port; [[ "$WWAN_USB_PORT" == 4-2.1 ]]
    wwan_identity_changed "$file.identity"
    echo 'PASS auto_new_path'
)
