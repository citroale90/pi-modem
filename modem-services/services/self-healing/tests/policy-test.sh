#!/bin/bash
set -euo pipefail
ROOT="${1:-/review/docker}"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
SH_STATE_DIR_OVERRIDE="$tmp/state"; SH_LOG_DIR_OVERRIDE="$tmp/log"
SH_DIAGNOSTIC=false;CHECK_ONLY=false;DRY_RUN=false
source "$ROOT/scripts/lib-common.sh"
source "$ROOT/scripts/lib-policy.sh"
source "$ROOT/scripts/lib-checks.sh"
source "$ROOT/scripts/lib-remediation.sh"
source "$ROOT/scripts/lib-wwan.sh"
source "$ROOT/scripts/lib-wwan-host.sh"
log(){ :; }
fixture(){
  local name val
  for name in "${SH_KEYS[@]}";do
    val="${SH_DEFAULT[$name]}"
    case "$name" in
      REBOOT_ENABLED|SH_L4_REBOOT_ENABLED|SH_REMEDIATION_ENABLED|WWAN_RECOVERY_ENABLED|WWAN_USB_REBOOT_ENABLED|WWAN_MM_REBOOT_ENABLED|ALLOW_DOCKER_DAEMON_RESTART|ALLOW_PROTECTED_CONTAINER_RESTART|ALLOW_STOPPED_CONTAINER_START|SH_NTFY_ENABLED|SH_HEARTBEAT_ENABLED|SH_TELEGRAM_SUMMARY_ENABLED) val=true;;
      NETWORK_EGRESS_URLS) val='"https://api.ipify.org https://ifconfig.me https://icanhazip.com https://ipv4.icanhazip.com"' ;;
      PROTECTED_CONTAINERS) val=eth-server;;
      REMOTE_SAFE_CRITICAL_CHECKS) val='"caddy-http netbird-server"' ;;
      MONITORED_CONTAINERS) val='caddy,termix';;
    esac
    echo "$name=$val"
  done
}
run_on_host(){ echo forbidden >> "$tmp/forbidden";return 99; }
sh_read_policy(){ printf '%s\n' "$input"; }
load(){ sh_load_policy || { echo "config=$SH_POLICY_ERROR";exit 1; }; }
deny(){ if "$@";then echo "unexpected acceptance $1";exit 1;fi;return 0; }
reject(){
    if sh_load_policy;then echo "unexpected acceptance";exit 1;fi
    [[ "$SH_POLICY_STATUS" == invalid && "$REBOOT_ENABLED" == false && "$SH_REMEDIATION_ENABLED" == false ]]
    if sh_can_act;then exit 1;fi
}
check(){
    local input key v scenario=$1
    input="$(fixture)"
    case "$scenario" in
      default) load;sh_can_act;rescue_pi_allowed usb;rescue_pi_allowed mm;remote_safe_can_reboot
        [[ "$DDNS_PROPAGATION_SECONDS" == 600 && "$REMOTE_SAFE_MAX_REBOOTS_24H" == 1 ]];;
      quoted) input="${input/REBOOT_ENABLED=true/REBOOT_ENABLED=\"false\" # off}";load
        [[ "$REBOOT_ENABLED" == false ]];deny rescue_pi_allowed usb;deny rescue_pi_allowed mm;;
      duplicate) input+=$'\nREBOOT_ENABLED=false';reject;;
      incomplete) input="${input/REBOOT_ENABLED=true/}";reject;;
      empty) input="";reject;;
      invalid_number) input="${input/WWAN_MIN_SIGNAL=20/WWAN_MIN_SIGNAL=101}";reject;;
      negative) input="${input/MIN_HOURS_BETWEEN_REBOOTS=4/MIN_HOURS_BETWEEN_REBOOTS=-1}";reject;;
      malformed) input="${input/REBOOT_ENABLED=true/REBOOT_ENABLED=tru}";reject;;
      reset_window) input="${input/WWAN_RESET_WINDOW_SECONDS=1800/WWAN_RESET_WINDOW_SECONDS=150}";reject;;
      mm_window) input="${input/WWAN_MM_REBOOT_WINDOW_SECONDS=1800/WWAN_MM_REBOOT_WINDOW_SECONDS=160}";reject;;
      delay) input="${input/REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS=30/REMOTE_SAFE_PRE_REBOOT_DELAY_SECONDS=100}";reject;;
      monitor) input="${input/SH_REMEDIATION_ENABLED=true/SH_REMEDIATION_ENABLED=false}";load;deny sh_can_act; wwan_paused;;
      wwan) input="${input/WWAN_RECOVERY_ENABLED=true/WWAN_RECOVERY_ENABLED=false}";load;wwan_paused;sh_can_act;;
      usb) input="${input/WWAN_USB_REBOOT_ENABLED=true/WWAN_USB_REBOOT_ENABLED=false}";load;deny rescue_pi_allowed usb;rescue_pi_allowed mm;;
      mm) input="${input/WWAN_MM_REBOOT_ENABLED=true/WWAN_MM_REBOOT_ENABLED=false}";load;deny rescue_pi_allowed mm;rescue_pi_allowed usb;;
      mm_restart) input="${input/WWAN_MM_RESTART_ENABLED=true/WWAN_MM_RESTART_ENABLED=false}";load;deny rescue_pi_allowed mm;;
      l4) input="${input/SH_L4_REBOOT_ENABLED=true/SH_L4_REBOOT_ENABLED=false}";load;deny remediate_level4 sample a b c;rescue_pi_allowed usb;;
      reload) load;sh_can_act;input="${input/WWAN_USB_PERSIST_SECONDS=600/WWAN_USB_PERSIST_SECONDS=1200}";deny sh_can_act;load;sh_can_act;[[ "$WWAN_USB_PERSIST_SECONDS" == 1200 ]];;
      one) load;echo "$(($(date +%s)-20000))" > "$REMOTE_SAFE_REBOOT_LEDGER";deny remote_safe_can_reboot;;
      two) input="${input/REMOTE_SAFE_MAX_REBOOTS_24H=1/REMOTE_SAFE_MAX_REBOOTS_24H=2}";load
        echo "$(($(date +%s)-25000))" > "$REMOTE_SAFE_REBOOT_LEDGER";cp "$REMOTE_SAFE_REBOOT_LEDGER" "$REBOOT_MARKER";remote_safe_can_reboot
        echo "$(($(date +%s)-20000))" >> "$REMOTE_SAFE_REBOOT_LEDGER";deny remote_safe_can_reboot;;
      zero) input="${input/REMOTE_SAFE_MAX_REBOOTS_24H=1/REMOTE_SAFE_MAX_REBOOTS_24H=0}";load;deny remote_safe_can_reboot;deny rescue_pi_allowed usb;;
      no_stale) load;input="${input/REBOOT_ENABLED=true/REBOOT_ENABLED=false}";deny remote_safe_can_reboot;load;deny remote_safe_can_reboot;;
      read_error) sh_read_policy(){ return 1; };reject;;
      ledger_roundtrip)
        load
        local fake=1800000000
        date(){ echo "$fake"; }
        sync(){ :; }
        mark_remote_safe_reboot
        [[ $(wc -l < "$REMOTE_SAFE_REBOOT_LEDGER") == 1 && $(cat "$REMOTE_SAFE_REBOOT_LEDGER") == "$fake" ]]
        [[ $(cat "$REBOOT_MARKER") == "$fake" ]]
        deny remote_safe_can_reboot
        fake=$((fake+86410));remote_safe_can_reboot
        mark_remote_safe_reboot
        [[ $(wc -l < "$REMOTE_SAFE_REBOOT_LEDGER") == 1 && $(cat "$REMOTE_SAFE_REBOOT_LEDGER") == "$fake" ]]
        deny remote_safe_can_reboot;;
      counters) input="${input/WWAN_GOOD_SAMPLES=2/WWAN_GOOD_SAMPLES=4}";load;[[ "$WWAN_GOOD_SAMPLES" == 4 ]];;
      output) load;print_effective_configuration > "$tmp/policy";for key in "${SH_KEYS[@]}"; do [[ "$(grep -c "^$key=" "$tmp/policy")" == 1 ]] || { echo "missing $key";exit 1; }; done;;
      *) exit 2;;
    esac
    [[ ! -s "$tmp/forbidden" ]]
}
for scenario in default quoted duplicate incomplete empty invalid_number negative malformed reset_window mm_window delay monitor wwan usb mm mm_restart l4 reload one two zero no_stale read_error ledger_roundtrip counters output;do
    rm -f -- "$REMOTE_SAFE_REBOOT_LEDGER" "$REBOOT_MARKER"
    echo "TEST policy_$scenario"
    (check "$scenario")
    echo "PASS policy_$scenario"
done
