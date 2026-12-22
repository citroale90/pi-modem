#!/bin/bash
# Fake sysfs, no network/USB access or host actions.
set -euo pipefail
ROOT="${1:-/review/docker}"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
SH_STATE_DIR_OVERRIDE="$tmp/state"; SH_LOG_DIR_OVERRIDE="$tmp/log"
SH_DIAGNOSTIC=false; CHECK_ONLY=false; DRY_RUN=false
source "$ROOT/scripts/lib-common.sh"
source "$ROOT/scripts/lib-policy.sh"
source "$ROOT/scripts/lib-wwan.sh"
source "$ROOT/scripts/lib-wwan-host.sh"
wwan_sys_root(){ echo "$tmp/sys"; }
wwan_host(){ [[ "$2" == /usr/bin/lsusb ]] || return 99;echo "$devices"; }
deny(){ if "$@";then echo "unexpected acceptance: $1";exit 1;fi;return 0; }
log(){ :; }
fixture(){
    local k v
    for k in "${SH_KEYS[@]}";do
        v="${SH_DEFAULT[$k]}"
        case "$k" in
            NETWORK_EGRESS_URLS) v='"https://a.example https://b.example/ipv4"';;
            MONITORED_CONTAINERS|PROTECTED_CONTAINERS|REMOTE_SAFE_CRITICAL_CHECKS) v=sample;;
        esac
        echo "$k=$v"
    done
}
makeusb(){
    WWAN_USB_PORT=3-2.4;WWAN_USB_VENDOR_ID=1234;WWAN_USB_PRODUCT_ID=abcd
    WWAN_USB_HUB_VENDOR_ID=5678;WWAN_USB_HUB_PRODUCT_ID=0002
    WWAN_DATA_INTERFACE=wwan5;WWAN_CONTROL_PORT=cdc-wdm3
    base="$tmp/sys/bus/usb/devices";dev="$base/3-2.4";net="$tmp/sys/class/net/wwan5";ctl="$tmp/sys/class/usbmisc/cdc-wdm3"
    mkdir -p "$dev/3-2.4:1.5" "$base/usb3" "$base/3-2" "$net" "$ctl"
    echo 09 > "$base/3-2/bDeviceClass";echo 5678 > "$base/usb3/idVendor";echo 0002 > "$base/usb3/idProduct"
    echo 1234 > "$dev/idVendor";echo abcd > "$dev/idProduct"
    ln -s "$dev/3-2.4:1.5" "$net/device";ln -s "$dev/3-2.4:1.5" "$ctl/device"
    devices="Bus 003 Device 001: ID 5678:0002 Hub"
}
disconnect(){ mv "$dev" "$tmp/off";mv "$net" "$tmp/offnet";mv "$ctl" "$tmp/offctl"; }
check(){
    local input scenario=$1 devices usb base dev net ctl
    input="$(fixture)";sh_parse_policy "$input"
    case "$scenario" in
        hex) sh_parse_policy "${input/1e0e/1E0E}";[[ "$WWAN_USB_VENDOR_ID" == 1e0e ]];;
        invalid) deny sh_parse_policy "${input/1e0e/1e0z}";;
        unsafe) deny sh_parse_policy "${input/2-1/..\\/x}";;
        bus) deny sh_parse_policy "${input/2-1/02-1}";;
        collision) deny sh_parse_policy "${input/1d6b/1e0e}";;
        iface) deny sh_parse_policy "${input/wwan0/--help}";;
        control) deny sh_parse_policy "${input/cdc-wdm0/..\\/x}";;
        plug) deny sh_parse_policy "${input/simtech/sim*}";;
        url) deny sh_valid_urls 'https://a.test http://b.test';;
        auth) deny sh_valid_urls 'https://a.test https://user@b.test';;
        duplicate) deny sh_valid_urls 'https://a.test https://A.test/';;
        targets) sh_valid_pairs '9.9.9.9:443,8.8.8.8:53';;
        blocked) deny sh_valid_pairs '127.0.0.1:80,8.8.8.8:53';;
        single) deny sh_valid_pairs '1.1.1.1:443,1.1.1.2:53';;
        invalidport) deny sh_valid_pairs '1.1.1.1:0,8.8.8.8:53';;
        ntfy) deny sh_parse_policy "${input/SH_NTFY_TIMEOUT_SECONDS=15/SH_NTFY_TIMEOUT_SECONDS=3}";;
        wd_time) deny sh_parse_policy "${input/SH_WATCHDOG_TELEGRAM_TIMEOUT_SECONDS=6/SH_WATCHDOG_TELEGRAM_TIMEOUT_SECONDS=3}";;
        cadence) deny sh_parse_policy "${input/SH_WATCHDOG_LOG_CHECK_EVERY=100/SH_WATCHDOG_LOG_CHECK_EVERY=0}";;
        health) deny sh_parse_policy "${input/SH_HEALTH_TIMEOUT_SECONDS=5/SH_HEALTH_TIMEOUT_SECONDS=30}";;
        present) makeusb;rescue_usb;[[ "$usb" == present ]];;
        different) makeusb;echo fff1 > "$dev/idProduct";deny rescue_usb;;
        wrong_path) makeusb;rm "$net/device";ln -s "$base" "$net/device";deny rescue_usb;;
        root) makeusb;echo 7777 > "$base/usb3/idVendor";deny rescue_usb;;
        missing) makeusb;disconnect;rescue_usb;[[ "$usb" == missing ]];;
        hub) makeusb;disconnect;rm "$base/3-2/bDeviceClass";deny rescue_usb;;
        device_elsewhere) makeusb;disconnect;devices+=" ID 1234:dcba";deny rescue_usb;;
        unknown) makeusb;disconnect;devices='';deny rescue_usb;;
        other_modem) makeusb;disconnect;mkdir "$tmp/sys/class/net/wwan6";deny rescue_usb;;
        change) wwan_ident > "$tmp/prior";deny wwan_identity_changed "$tmp/prior";WWAN_USB_PORT=2-2;wwan_identity_changed "$tmp/prior";;
        confirmations) SH_NOTIFY_CONFIRMATIONS=3;notification_observe_check x 1;notification_observe_check x 1;deny notification_check_confirmed x
          notification_observe_check x 1;notification_check_confirmed x;;
        *) exit 2;;
    esac
}
for scenario in hex invalid unsafe bus collision iface control plug url auth duplicate targets blocked single invalidport ntfy wd_time cadence health present different wrong_path root missing hub device_elsewhere unknown other_modem change confirmations;do
    rm -rf -- "$tmp/sys" "$tmp/off" "$tmp/offnet" "$tmp/offctl"
    echo "TEST identity_$scenario"; (check "$scenario"); echo "PASS identity_$scenario"
done
