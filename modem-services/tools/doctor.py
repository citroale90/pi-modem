"""Validate resolved Compose settings from stdin without printing environment values."""
import json
from pathlib import Path
import re
import sys


def problems(services):
    ui = services.get("modem-ui")
    demo = False
    if ui is not None:
        env = ui["environment"]
        profiles = set(filter(None, env["PDM_PROFILES"].split(",")))
        demo = not profiles
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}",env.get("PDM_HOST","")):
            yield "PDM_HOST deve contenere solo il nome DNS minuscolo."
        if not re.fullmatch(r"\+[1-9][0-9]{0,2}",env.get("PDM_PREFIX","")):
            yield "PDM_PREFIX deve essere un prefisso internazionale, ad esempio +39."
        if "apk" in profiles and "." not in env.get("PDM_HOST",""):
            yield "Per Android usa il dominio HTTPS del server in PDM_HOST."
        if "modem" in profiles and not Path("/sys/class/net",env["WWAN_INTERFACE"]).exists():
            yield "Interfaccia PDM_WWAN assente. Controlla ModemManager e il nome della WAN."
        if "qmi" in profiles and not Path(env["SMS_QMI_DEVICE"]).is_char_device():
            yield "Dispositivo PDM_QMI non disponibile."
    if "telephone-service" in services:
        matches = []
        for vendor in Path("/sys/bus/usb/devices").glob("*/idVendor"):
            product = vendor.with_name("idProduct")
            if product.exists() and vendor.read_text().strip()=="1e0e" and product.read_text().strip()=="9001":
                matches.append(vendor)
        if len(matches) != 1:
            yield "Il profilo voice richiede un solo SIM8200 USB 1e0e:9001."
    if "eth-server" in services:
        router = services["eth-server"]["environment"]
        if router.get("PDM_ROUTER_CONFIRM") != "yes" or not router.get("LAN") or not router.get("CIDR"):
            yield "Router inattivo. Controlla LAN dedicata, indirizzo e conferma esplicita."
    if demo and (len(services)!=1 or ui.get("devices") or ui.get("privileged")):
        yield "La demo richiede un solo servizio privo di dispositivi e privilegi aggiuntivi."
    for service in services.values():
        for mount in service.get("volumes",[]):
            if mount.get("type")!="bind":
                continue
            target = mount["target"]
            if demo and target not in {"/etc/pi-modem/catalog/catalog.awk","/etc/pi-modem/catalog/services.env"}:
                yield "Mount non previsto per la demo."
            src = Path(mount["source"])
            if target.endswith(("/docker.sock","/system_bus_socket")):
                if not src.is_socket():
                    yield f"Socket assente per {target}."
            elif target in ("/certs","/etc/netbird/tls","/etc/pi-modem/tls"):
                if not all((src/f).is_file() for f in ("key.pem","cert.pem")):
                    yield f"Verifica la coppia di file TLS per {target}."
            elif not src.exists() or (target.endswith((".json",".env",".awk",".yaml",".apk","Caddyfile")) and not src.is_file()):
                yield f"File o directory non disponibile per {target}."


if __name__ == "__main__":
    try:
        services = json.load(sys.stdin)["services"]
        findings = list(problems(services))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        sys.exit("Verifica incompleta. Controlla i file e il supporto di Compose per config --format json.")
    if findings:
        for message in findings:
            print("•",message,file=sys.stderr)
        sys.exit(1)
    print(f"Configurazione verificata per {len(services)} servizi. Nessun container avviato.")
