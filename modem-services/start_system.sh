#!/bin/bash
# Pi Modem · impostazioni host / host settings
# Il container mantiene /sys in sola lettura. Non si riavviano rete o modem.
# Keep sysfs read-only in containers. Never restart the network or modem.
set -euo pipefail
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

case ${1:-apply} in
    --help|-h)
        echo 'sudo bash start_system.sh      Installa e applica RPS e IRQ / Install and apply RPS and IRQ'
        echo 'bash start_system.sh --check   Verifica senza modifiche / Read-only check'
        echo 'WWAN_RPS_MODE=unmanaged|all|off   WWAN_USB_IRQ_CPU=unmanaged|default|0|1|2|3'
        exit 0 ;;
    --check|apply) ;;
    *) exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
fail() { echo "[ERROR] $*" >&2; exit 1; }

# Legge solo le opzioni della radio, senza eseguire .env.
# Accept simple assignments only. Never copy secrets to systemd or udev.
setting() {
    awk -v key="$1" -v fallback="$2" '
        $0 ~ "^[[:space:]]*"key"[[:space:]]*=" {
            if (++n>1) exit 2
            sub(/^[^=]*=[[:space:]]*/,"")
            sub(/[[:space:]]+#.*/,""); sub(/[[:space:]]+$/,"")
            if ($0 !~ /^[A-Za-z0-9_.-]+$/) exit 2
            value=$0
        }
        END {print n ? value : fallback}
    ' .env
}
[[ -f .env ]] || fail 'Missing .env'
mode=$(setting WWAN_RPS_MODE unmanaged)
cpu=$(setting WWAN_USB_IRQ_CPU unmanaged)
dev=$(setting WWAN_DATA_INTERFACE wwan0)
ctl=$(setting WWAN_CONTROL_PORT cdc-wdm0)
dev=$(setting PDM_WWAN "$dev")
ctl=$(setting PDM_CONTROL_PORT "$ctl")
port=$(setting WWAN_USB_PORT auto)
vendor=$(setting WWAN_USB_VENDOR_ID any)
product=$(setting WWAN_USB_PRODUCT_ID any)

[[ $dev =~ ^wwan[0-9]{1,3}$ && $ctl =~ ^cdc-wdm[0-9]{1,3}$ ]] || fail 'Invalid QMI devices'
[[ $mode =~ ^(unmanaged|all|off)$ && $cpu =~ ^(unmanaged|default|[0-3])$ ]] || fail 'Invalid RPS or IRQ policy'
[[ $port =~ ^(auto|[0-9]+-[0-9]+([.][0-9]+)*)$ ]] || fail 'Invalid USB port'
for id in "$vendor" "$product"; do
    [[ $id == any || $id =~ ^[[:xdigit:]]{4}$ ]] || fail 'Invalid USB ID'
done

# Applica solo a QMI verificato. Il numero IRQ viene ricavato a ogni avvio.
# Reuse the same QMI checks on boot, re-enumeration and manual setup.
lib=services/self-healing/docker/scripts/lib-rps.sh
bin=/usr/local/sbin/pi-modem-rx
unit=/etc/systemd/system/pi-modem-rx.service
rule=/etc/udev/rules.d/85-pi-modem-rx.rules
if [[ ${1:-} == --check ]]; then
    source "$lib"
    wwan_host_rx "$dev" "$ctl" "$port" "$vendor" "$product" "$mode" "$cpu" check
    exit
fi
if [[ $mode == unmanaged && ! -e $unit && ! -e $rule && ! -e $bin ]]; then
    echo '[INFO] RPS unmanaged'
    exit 0
fi
(( EUID == 0 )) || fail 'Run as root'
exec 9>/run/pi-modem-rx-install.lock
flock -w 10 9 || fail 'Installation busy'
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/old"
for file in "$bin" "$unit" "$rule"; do
    [[ ! -L $file ]] || fail "Symlink $file"
    if [[ -e $file ]]; then
        [[ -f $file && -O $file ]] && grep -qx '# Managed by Pi Modem start_system.sh' "$file" || fail "Unmanaged $file"
        cp -p "$file" "$tmp/old/"
    fi
done

# Servizio breve, avviato da udev. Solo codice e valori convalidati di root.
# No daemon or polling. The unit never executes files from the checkout.
{
    echo '#!/bin/bash'
    echo '# Managed by Pi Modem start_system.sh'
    echo 'set -euo pipefail'
    echo 'export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin'
    cat "$lib"
    printf '\nwwan_host_rx %q %q %q %q %q %q %q apply\n' "$dev" "$ctl" "$port" "$vendor" "$product" "$mode" "$cpu"
} > "$tmp/pi-modem-rx"
bash -n "$tmp/pi-modem-rx"
chmod 755 "$tmp/pi-modem-rx"
cat > "$tmp/pi-modem-rx.service" <<'UNIT'
# Managed by Pi Modem start_system.sh
[Unit]
Description=Pi Modem QMI receive steering
After=systemd-udevd.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/pi-modem-rx
TimeoutStartSec=20
NoNewPrivileges=yes
ProtectHome=yes
UNIT
cat > "$tmp/85-pi-modem-rx.rules" <<RULE
# Managed by Pi Modem start_system.sh
ACTION=="add", SUBSYSTEM=="net", KERNEL=="$dev", TAG+="systemd", ENV{SYSTEMD_WANTS}+="pi-modem-rx.service"
RULE
chmod 644 "$tmp/pi-modem-rx.service" "$tmp/85-pi-modem-rx.rules"

reload() {
    systemctl daemon-reload && udevadm control --reload-rules
}
rollback() {
    trap - ERR
    for file in "$bin" "$unit" "$rule"; do
        if [[ -e $tmp/old/${file##*/} ]]; then
            cp -p "$tmp/old/${file##*/}" "$file"
        else
            rm -f -- "$file"
        fi
    done
    reload
    fail 'RX setup failed, previous files restored'
}
trap rollback ERR
changed=false
for file in "$bin" "$unit" "$rule"; do
    src="$tmp/${file##*/}"
    if [[ $mode == unmanaged ]]; then
        rm -f -- "$file"
    elif cmp -s "$src" "$file" && [[ $(stat -c %a "$file") == "$(stat -c %a "$src")" ]]; then
        continue
    else
        install -o root -g root -m "$(stat -c %a "$src")" "$src" "$file.new.$$"
        mv -fT "$file.new.$$" "$file"
    fi
    changed=true
done
if $changed; then reload || rollback; fi
if [[ $mode != unmanaged ]]; then
    systemd-analyze verify "$unit"
    systemctl start pi-modem-rx.service
fi
trap - ERR
echo "[OK] $dev RPS=$mode USB_IRQ_CPU=$cpu"
