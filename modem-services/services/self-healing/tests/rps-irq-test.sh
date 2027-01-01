#!/bin/bash
set -euo pipefail
root="${1:-$(cd "$(dirname "$0")/../docker" && pwd)}"
source "$root/scripts/lib-policy.sh"
source "$root/scripts/lib-rps.sh"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
sysfs="$tmp/sys"; procfs="$tmp/proc"; STATE_DIR="$tmp/state"
WWAN_DATA_INTERFACE=wwan0; WWAN_USB_PORT=9-3
WWAN_RPS_MODE=all; WWAN_USB_IRQ_CPU=2
SH_DIAGNOSTIC=false; CHECK_ONLY=false; DRY_RUN=false; SH_REMEDIATION_ENABLED=true
wwan_sys_root(){ echo "$sysfs"; }
wwan_irq_proc(){ echo "$procfs"; }
wwan_paused(){ [[ "${pause:-0}" == 1 ]]; }
wwan_links_ok(){ [[ "${links:-1}" == 1 ]]; }
sh_can_act(){ [[ "${allow:-1}" == 1 ]]; }
log(){ :; }
for x in unmanaged default 0 1 2 3; do sh_valid_value WWAN_USB_IRQ_CPU "$x"; done
for x in 01 4 -1 0-3 abc ''; do if sh_valid_value WWAN_USB_IRQ_CPU "$x"; then exit 1;fi;done
echo 'PASS policy'
slot=0001:05:00.0
pc="$sysfs/devices/platform/$slot"; q="$sysfs/class/net/wwan0/queues"
usb="$sysfs/bus/usb/devices"; md="$pc/usb9/9-3"
mkdir -p "$STATE_DIR" "$pc/msi_irqs" "$md/9-3:1.5" "$usb" "$q/rx-0" "$sysfs/devices/system/cpu" "$procfs/sys/kernel/random"
ln -s "$md" "$usb/9-3"; ln -s "$md/9-3:1.5" "$q/../device"
echo 0x0c0330 > "$pc/class"; echo ff > "$md/idVendor"; echo DRIVER=qmi_wwan > "$q/../device/uevent"
echo test > "$procfs/sys/kernel/random/boot_id"; echo 0-3 > "$sysfs/devices/system/cpu/online"
r="$q/rx-0/rps_cpus"; echo 0 > "$r"
vector(){
    mkdir -p "$procfs/irq/$1"; touch "$pc/msi_irqs/$1"
    echo "  $1: 21 0 0 0 MIP-MSI-PCI-MSI-$slot  0 Edge xhci_hcd" > "$procfs/interrupts"
    f="$procfs/irq/$1/smp_affinity_list"; e="$procfs/irq/$1/effective_affinity_list"
    echo 0-3 > "$f"; echo 2 > "$e"
}
vector 301
DRY_RUN=true wwan_rps_cycle
CHECK_ONLY=true wwan_rps_cycle
SH_DIAGNOSTIC=true wwan_rps_cycle
pause=1 wwan_rps_cycle
links=0 wwan_rps_cycle
allow=0 wwan_rps_cycle
[[ "$(<"$r")" == 0 && "$(<"$f")" == 0-3 ]]
echo 'PASS guards'
WWAN_USB_IRQ_CPU=unmanaged wwan_rps_cycle
[[ "$(<"$r")" == f && "$(<"$f")" == 0-3 ]]
wwan_rps_cycle
wwan_rps_cycle
[[ "$(<"$f")" == 2 ]]
WWAN_USB_IRQ_CPU=default wwan_rps_cycle
[[ "$(<"$f")" == 0-3 ]]
echo 'PASS all+idempotence+default'
vector 302; echo 1 > "$e"
if wwan_rps_cycle;then exit 1;fi
[[ "$(<"$f")" == 0-3 ]]
echo 'PASS rollback'
echo 2 > "$e"; wwan_rps_cycle; [[ "$(<"$f")" == 2 ]]
echo 1 > "$f"; wwan_rps_cycle; [[ "$(<"$f")" == 1 ]]
echo 'PASS renumber+manual'
vector 303; echo "302: 1 2 3 4 MSI-$slot  0 Edge xhci_hcd" >> "$procfs/interrupts"
wwan_rps_cycle; [[ "$(<"$f")" == 0-3 ]]
vector 304; mkdir -p "$pc/usb8/8-1"; ln -s "$pc/usb8/8-1" "$usb/8-1"
echo abc > "$usb/8-1/idVendor"; echo 00 > "$usb/8-1/bDeviceClass"
wwan_rps_cycle; [[ "$(<"$f")" == 0-3 ]]
echo 09 > "$usb/8-1/bDeviceClass"
echo b > "$r"; wwan_rps_cycle; [[ "$(<"$r")" == b && "$(<"$f")" == 0-3 ]]
echo f > "$r"; wwan_rps_cycle; [[ "$(<"$f")" == 2 ]]
echo 'PASS shared+ambiguous+custom+hub'

# Test the installer entry point in a disposable tree, never the real host.
mkdir -p "$sysfs/class/usbmisc/cdc-wdm0"
ln -s "$md/9-3:1.5" "$sysfs/class/usbmisc/cdc-wdm0/device"
echo 1234 > "$md/idVendor"; echo 5678 > "$md/idProduct"
sed -e 's|local host_sys=/sys host_proc=/proc STATE_DIR=/run/pi-modem-rx|local host_sys=$sysfs host_proc=$procfs STATE_DIR=$tmp/state|' \
    -e 's/install -d -o root -g root -m 700/mkdir -p/' "$root/scripts/lib-rps.sh" > "$tmp/lib-rps.sh"
grep -Fq 'local host_sys=$sysfs host_proc=$procfs STATE_DIR=$tmp/state' "$tmp/lib-rps.sh"
source "$tmp/lib-rps.sh"
vector 305
echo 0 > "$r"
host(){ wwan_host_rx wwan0 cdc-wdm0 auto 1234 "$1" all 2 "$2"; }
host 5678 check
if host 5678 matches; then exit 1; fi
if host 9999 apply; then exit 1; fi
[[ $(<"$r") == 0 && $(<"$f") == 0-3 ]]
host 5678 apply
host 5678 apply
[[ $(<"$r") == f && $(<"$f") == 2 ]]
vector 306
host 5678 apply
[[ $(<"$f") == 2 ]]
host 5678 matches
echo 1 > "$e"
if host 5678 matches; then exit 1; fi
[[ $(<"$e") == 1 && $(<"$f") == 2 ]]
echo 2 > "$e"
echo 0-3 > "$f"
if host 5678 matches; then exit 1; fi
wwan_host_rx wwan0 cdc-wdm0 auto 1234 5678 all default matches
wwan_host_rx wwan0 cdc-wdm0 auto 1234 5678 all unmanaged matches
echo 0 > "$r"
wwan_host_rx wwan0 cdc-wdm0 auto 1234 5678 off unmanaged matches
if host 9999 matches; then exit 1; fi
echo 'PASS read-only comparison of mask, requested CPU and effective CPU'
echo 'PASS host entry point, read-only check, USB identity, idempotence and re-enumeration'
