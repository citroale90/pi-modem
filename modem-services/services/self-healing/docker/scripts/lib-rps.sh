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
    # L'affinità effettiva può cambiare solo al prossimo interrupt.
    if [[ $requested != 0-3 ]]; then
        local attempt
        for ((attempt=0;attempt<10;attempt++)); do
            [[ $(<"$eff") == "$requested" ]] && break
            sleep .05
        done
    fi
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

# L'host usa i nomi logici di .env. Mai salvare la porta USB o l'IRQ rilevati.
# Resolve control and data to the same USB interface on every invocation.
wwan_host_rx() (
    local WWAN_DATA_INTERFACE=$1 ctl=$2 wanted=$3 vendor=$4 product=$5
    local WWAN_RPS_MODE=$6 WWAN_USB_IRQ_CPU=$7 action=$8
    local host_sys=/sys host_proc=/proc STATE_DIR=/run/pi-modem-rx
    local net=$host_sys/class/net/$1 device usb WWAN_USB_PORT key='' irq='' old mask
    local SH_DIAGNOSTIC=false CHECK_ONLY=false DRY_RUN=false SH_REMEDIATION_ENABLED=true

    wwan_sys_root() { echo "$host_sys"; }
    wwan_irq_proc() { echo "$host_proc"; }
    wwan_paused() { return 1; }
    sh_can_act() { [[ $action == apply ]]; }
    log() { echo "[$1] $2"; }
    wwan_links_ok() {
        [[ $(readlink -f "$net/device") == "$device" &&
           $(readlink -f "$host_sys/class/usbmisc/$ctl/device") == "$device" &&
           $(readlink -f "$host_sys/bus/usb/devices/$WWAN_USB_PORT") == "$usb" ]] &&
            grep -qx 'DRIVER=qmi_wwan' "$net/device/uevent"
    }
    if [[ $action == apply ]]; then
        install -d -o root -g root -m 700 "$STATE_DIR"
        exec 8>"$STATE_DIR/lock"
        flock -w 5 8 || return 1
        for ((i=0;i<20;i++)); do
            [[ -e $net/queues/rx-0/rps_cpus && -e $host_sys/class/usbmisc/$ctl/device ]] && break
            sleep .25
        done
    fi
    if [[ ! -e $net ]]; then
        log INFO 'Waiting for the modem'
        return 0
    fi
    device=$(readlink -f "$net/device") || return 1
    usb=${device%/*}
    WWAN_USB_PORT=${usb##*/}
    [[ $usb == "$host_sys"/devices/* && $WWAN_USB_PORT =~ ^[0-9]+-[0-9]+([.][0-9]+)*$ &&
       ( $wanted == auto || $wanted == "$WWAN_USB_PORT" ) &&
       ( $vendor == any || $vendor == "$(<"$usb/idVendor")" ) &&
       ( $product == any || $product == "$(<"$usb/idProduct")" ) ]] || return 1
    wwan_links_ok || return 1
    mask=$net/queues/rx-0/rps_cpus
    [[ -r $mask && ! -e $net/queues/rx-1 && $(<"$host_sys/devices/system/cpu/online") == 0-3 ]] || return 1
    old=$(<"$mask")
    if key=$(wwan_usb_vector "$host_sys" "$host_proc"); then
        irq=${key##* }
    elif [[ $WWAN_USB_IRQ_CPU != unmanaged ]]; then
        log WARN 'Shared or ambiguous xHCI controller, preserving IRQ'
    fi
    # Controllo dell'installatore. Evita di avviare il servizio se la
    # configurazione è già effettiva. Non scrive in sysfs o procfs.
    # Check live settings before requesting a one-shot reapplication.
    if [[ $action == matches ]]; then
        case "$WWAN_RPS_MODE" in
            off) [[ $old == 0 ]]; return ;;
            all) [[ $old == f ]] || return 1 ;;
            *) return 1 ;;
        esac
        [[ $WWAN_USB_IRQ_CPU != unmanaged ]] || return 0
        [[ -n $irq ]] || return 1
        local target=$WWAN_USB_IRQ_CPU
        [[ $target != default ]] || target=0-3
        [[ $(<"$host_proc/irq/$irq/smp_affinity_list") == "$target" ]] &&
            [[ $target == 0-3 || $(<"$host_proc/irq/$irq/effective_affinity_list") == "$target" ]]
        return
    fi
    if [[ $action == apply ]]; then
        if ! wwan_rps_cycle; then
            if [[ $old == 0 && $(<"$mask") == f ]] && wwan_links_ok; then
                tee "$mask" >/dev/null <<< "$old" || return 1
            fi
            return 1
        fi
    fi
    log INFO "$WWAN_DATA_INTERFACE RPS=$(<"$mask")"
    if [[ -n $irq ]]; then
        log INFO "xHCI IRQ=$irq CPU=$(<"$host_proc/irq/$irq/effective_affinity_list")"
    fi
)
