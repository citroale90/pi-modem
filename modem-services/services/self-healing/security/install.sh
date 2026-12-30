#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/../../.."
dir=$(pwd -P)
case "$dir" in *[!A-Za-z0-9_./-]*) echo 'Use a simple absolute path' >&2; exit 1;; esac
test -s local/crowdsec-state/routes.json
test -s local/crowdsec.yaml
test "$(loginctl show-user "$(id -un)" -p Linger --value)" = yes
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units"
cat > "$units/pdm-security.service" <<UNIT
[Unit]
Description=Pi Modem security self-healing
ConditionPathExists=$dir/local/crowdsec.yaml
[Service]
Type=oneshot
WorkingDirectory=$dir
ExecStart=/usr/bin/python3 -B $dir/crowdsec/manage.py supervise
ExecStartPost=-/usr/bin/python3 -IB $dir/ops/check_access.py --if-configured
TimeoutStartSec=15min
UMask=0077
UNIT
cat > "$units/pdm-security.timer" <<'UNIT'
[Unit]
Description=Check Pi Modem protection
[Timer]
OnStartupSec=120s
OnUnitInactiveSec=120s
AccuracySec=5s
[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now pdm-security.timer
systemctl --user start pdm-security.service
