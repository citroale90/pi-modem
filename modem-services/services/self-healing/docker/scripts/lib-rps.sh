#!/bin/bash
# Dopo aver verificato USB e controllo QMI, ripartisce i flussi in ingresso.
# Il bilanciamento USB è facoltativo e separato dalla maschera dei flussi.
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
    if [[ "$old" == "$new" ]]; then
        if [[ "$new" == f ]]; then wwan_usb_balance "$sys" || return 1; fi
        return 0
    fi
    # Non sovrascrivere una maschera diversa scelta da un altro gestore.
    [[ "$old" == 0 || "$old" == f ]] || return 0
    sh_can_act && wwan_links_ok || return 0
    [[ "$(<"$target")" == "$old" ]] || return 0
    tee "$target" >/dev/null <<< "$new" || return 1
    [[ "$(<"$target")" == "$new" ]] || return 1
    log INFO "[RPS] $WWAN_DATA_INTERFACE rx-0: $old -> $new"
    if [[ "$new" == f ]]; then wwan_usb_balance "$sys" || return 1; fi
}

# Il controller USB può cambiare numero dopo il boot. Risalire dal dispositivo
# QMI alla funzione PCI, accettando solo un vettore xHCI identificato in modo
# univoco. Evitare controller condivisi con altre periferiche (hub vuoti ammessi).
wwan_usb_vector() {
    local sys=$1 proc=$2 modem pci node class line num found='' slot
    modem="$(readlink -f "$sys/bus/usb/devices/$WWAN_USB_PORT")" || return 1
    [[ "$modem" == "$sys"/devices/* ]] || return 1
    pci=${modem%/*}
    while [[ "$pci" == "$sys"/devices/* && ! -d "$pci/msi_irqs" ]]; do pci=${pci%/*}; done
    slot=${pci##*/}
    [[ "$slot" =~ ^[[:xdigit:]]{4}:[[:xdigit:]]{2}:[[:xdigit:]]{2}\.[0-7]$ &&
       -r "$pci/class" && "$(<"$pci/class")" == 0x0c0330 ]] || return 1
    for node in "$sys"/bus/usb/devices/[0-9]*-*; do
        [[ -e "$node/idVendor" ]] || continue
        node="$(readlink -f "$node")" || return 1
        [[ "$node" == "$pci/"* && "$node" != "$modem" ]] || continue
        read -r class < "$node/bDeviceClass" && [[ "$class" == 09 ]] || return 1
    done
    while IFS= read -r line; do
        [[ "$line" == *"$slot "* && "$line" == *xhci_hcd* &&
           "$line" =~ ^[[:space:]]*([0-9]+): ]] || continue
        num=${BASH_REMATCH[1]}
        [[ -e "$pci/msi_irqs/$num" && -z "$found" ]] || return 1
        found=$num
    done < "$proc/interrupts"
    [[ -n "$found" ]] || return 1
    printf '%s %s\n' "$slot" "$found"
}

wwan_irq_proc() { printf '/proc\n'; }
wwan_usb_balance() {
    local sys=$1 proc requested=${WWAN_USB_IRQ_CPU:-unmanaged} key irq file eff old boot mark
    case "$requested" in
      unmanaged) return 0 ;;
      default) requested=0-3 ;;
      [0-3]) ;;
      *) return 1 ;;
    esac
    proc="$(wwan_irq_proc)" || return 1
    key="$(wwan_usb_vector "$sys" "$proc")" || return 0
    irq=${key##* }
    file="$proc/irq/$irq/smp_affinity_list"
    eff="$proc/irq/$irq/effective_affinity_list"
    mark="$STATE_DIR/wwan-usb-irq.owner"
    [[ -r "$file" && -w "$file" && -r "$eff" ]] || return 1
    read -r old < "$file" && read -r boot < "$proc/sys/kernel/random/boot_id" || return 1
    # Non prendere possesso di una scelta esplicita di irqbalance o dell'utente.
    if [[ "$old" != 0-3 ]]; then
        [[ -f "$mark" && "$(<"$mark")" == "$boot $key $old" ]] || return 0
    fi
    if [[ "$old" == "$requested" ]]; then
        [[ "$old" == 0-3 || "$(<"$eff")" == "$old" ]] || return 1
        return 0
    fi
    sh_can_act && wwan_links_ok && ! wwan_paused || return 0
    [[ "$(wwan_usb_vector "$sys" "$proc")" == "$key" && "$(<"$file")" == "$old" ]] || return 0
    # Una sola scrittura in procfs. Con musl il printf di Bash può separare
    # la nuova riga e il kernel rifiuta la seconda scrittura con EINVAL.
    tee "$file" >/dev/null <<< "$requested" || return 1
    # Controllare anche la destinazione effettiva. Ripristinare solo il nostro vettore.
    if [[ "$(<"$file")" == "$requested" && ( "$requested" == 0-3 || "$(<"$eff")" == "$requested" ) ]] &&
       printf '%s\n' "$boot $key $requested" > "$mark.tmp" && mv -f "$mark.tmp" "$mark"; then
        log INFO "[RPS] $WWAN_DATA_INTERFACE USB IRQ $irq CPU $old -> $requested"
        return 0
    fi
    if [[ "$(wwan_usb_vector "$sys" "$proc")" == "$key" && "$(<"$file")" == "$requested" ]]; then
        tee "$file" >/dev/null <<< "$old" || return 1
    fi
    return 1
}
