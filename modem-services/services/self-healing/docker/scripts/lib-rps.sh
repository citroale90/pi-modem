#!/bin/bash
# Dopo aver verificato USB e controllo QMI, ripartisce i flussi in ingresso.
# Non modifica l'affinità del controller, i canali radio o le altre interfacce.
wwan_rps_cycle() {
    local sys queue target old new
    [[ "${WWAN_RPS_MODE:-unmanaged}" != unmanaged ]] || return 0
    [[ "${SH_DIAGNOSTIC:-true}" == false && "${CHECK_ONLY:-true}" == false &&
       "${DRY_RUN:-true}" == false && "${SH_REMEDIATION_ENABLED:-false}" == true ]] || return 0
    wwan_paused && return 0
    wwan_links_ok || return 0
    sys="$(wwan_sys_root)" || return 1
    [[ "$WWAN_DATA_INTERFACE" =~ ^wwan[0-9]{1,3}$ ]] || return 0
    queue="$sys/class/net/$WWAN_DATA_INTERFACE/queues"
    target="$queue/rx-0/rps_cpus"
    # La politica riguarda solo il driver QMI a coda unica del Pi a quattro core.
    [[ -e "$target" && ! -e "$queue/rx-1" && -r "$sys/devices/system/cpu/online" ]] || return 0
    grep -qx 'DRIVER=qmi_wwan' "$sys/class/net/$WWAN_DATA_INTERFACE/device/uevent" || return 0
    case "$WWAN_RPS_MODE" in
      all) [[ "$(<"$sys/devices/system/cpu/online")" == 0-3 ]] || return 0; new=f ;;
      off) new=0 ;;
      *) return 1 ;;
    esac
    read -r old < "$target" || return 1
    [[ "$old" != "$new" ]] || return 0
    # Non sovrascrivere una maschera diversa scelta da un altro gestore.
    [[ "$old" == 0 || "$old" == f ]] || return 0
    sh_can_act && wwan_links_ok || return 0
    [[ "$(<"$target")" == "$old" ]] || return 0
    printf '%s\n' "$new" > "$target" || return 1
    [[ "$(<"$target")" == "$new" ]] || return 1
    log INFO "[RPS] $WWAN_DATA_INTERFACE rx-0: $old -> $new"
}
