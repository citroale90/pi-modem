"""Bind proxy requests to a single live modem; never fall back to another port."""
import os
from pathlib import Path
import re
import stat
import sys

PORT = re.compile(r"cdc-wdm[0-9]{1,4}")


def valid(port, root="/"):
    iface = os.environ.get("WWAN_INTERFACE", "wwan0")
    if not isinstance(port, str) or not PORT.fullmatch(port):
        return False
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", iface):
        return False
    try:
        dev = (Path(root) / "dev" / port).lstat()
        bus = Path(root) / "sys/class/usbmisc" / port
        link = bus / "device"
        return (
            stat.S_ISCHR(dev.st_mode)
            and (bus / "dev").read_text().strip() == f"{os.major(dev.st_rdev)}:{os.minor(dev.st_rdev)}"
            and link.samefile(Path(root) / "sys/class/net" / iface / "device")
            and "DRIVER=qmi_wwan" in (link / "uevent").read_text().splitlines()
        )
    except (OSError, ValueError):
        return False


def resolve(requested, root="/"):
    candidates = [
        "/dev/" + p.name
        for p in (Path(root) / "sys/class/usbmisc").glob("cdc-wdm*")
        if valid(p.name, root)
    ]
    if len(candidates) != 1 or requested not in ("auto", candidates[0]):
        raise RuntimeError("Porta QMI assente, cambiata o ambigua")
    return candidates[0]


def prepare():
    # Optional proxy mode only. No host /dev bind or grant to open USB devices.
    rows = [r.split() for r in Path("/proc/self/mountinfo").read_text().splitlines()]
    mounts = [r for r in rows if r[4] == "/dev"]
    if (len(mounts) != 1 or mounts[0][3] != "/" or mounts[0][mounts[0].index("-")+1] != "tmpfs"
            or any(r[4].startswith("/dev/cdc-wdm") for r in rows)):
        raise RuntimeError("QMI automatico richiede /dev privato in tmpfs senza device mappati")
    # Standard Linux cdc-wdm minor range. libqmi checks the filenames even in
    # proxy mode. The WWAN pairing and actual device numbers are verified on use.
    for index in range(16):
        path = Path("/dev") / f"cdc-wdm{index}"
        number = os.makedev(180, 176 + index)
        try:
            os.mknod(path, stat.S_IFCHR | 0o600, number)
        except FileExistsError:
            info = path.lstat()
            if not stat.S_ISCHR(info.st_mode) or info.st_rdev != number:
                raise RuntimeError("Nodo QMI non valido")


if __name__ == "__main__":
    if os.getenv("SMS_QMI_DEVICE") != "auto" or len(sys.argv) < 2:
        raise SystemExit("Use compose.qmi.yml for proxy mode")
    prepare()
    os.execv("/usr/bin/setpriv", [
        "setpriv", "--bounding-set=-all", "--inh-caps=-all", "--ambient-caps=-all",
        "--no-new-privs", "--", *sys.argv[1:]
    ])
