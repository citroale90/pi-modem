"""Only the non-secret service registry is shared with the dashboard."""
import os
import subprocess
from pathlib import Path


def load(directory):
    base = Path(directory)
    table = subprocess.run(
        ["awk", "-f", str(base / "catalog.awk"), str(base / "services.env")],
        check=True, stdout=subprocess.PIPE, text=True, timeout=5,
    ).stdout
    catalog = {}
    for line in table.splitlines():
        role, name, flags, probe, check, title, group = line.split("|")
        catalog[role] = dict(container=name, flags=set(flags.split(",")), probe=probe,
                             check=check, title=title, group=group)
    return catalog


path = os.getenv("PDM_CATALOG", "/etc/pi-modem/catalog")
SERVICES = load(path) if "PDM_CATALOG" in os.environ or Path(path).exists() else {}


def roles(flag):
    return tuple(role for role, entry in SERVICES.items() if flag in entry["flags"])


def container(role):
    return SERVICES[role]["container"] if SERVICES else role


def metadata(role, labels=None):
    info = dict(labels or {})
    if SERVICES:
        entry = SERVICES[role]
        info.update(container=entry["container"], group=entry["group"],
                    diagnostic="diag" in entry["flags"])
        if entry["title"]:
            info["title"] = entry["title"]
    return info
