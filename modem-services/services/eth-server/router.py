"""DHCP and NAT on one preconfigured, dedicated LAN. No route changes."""
from ipaddress import IPv4Address, IPv4Interface
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import time


def plan(lan, wan, cidr, resolvers, panel=""):
    if lan == wan or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}", i)
                            and i != "lo" for i in (lan, wan)):
        raise ValueError("Check LAN and WAN interfaces")
    gateway = IPv4Interface(cidr)
    net = gateway.network
    if not net.is_private or not 16 <= net.prefixlen <= 28 or gateway.ip != net[1]:
        raise ValueError("Use a private /16 through /28 with the first host as gateway")
    dns = ",".join(str(IPv4Address(addr)) for addr in resolvers.split(","))
    rules = [
        ["-t", "nat", "-A", "POSTROUTING", "-s", str(net), "-o", wan, "-j", "MASQUERADE"],
        ["-A", "FORWARD", "-i", lan, "-o", wan, "-s", str(net), "-j", "ACCEPT"],
        ["-A", "FORWARD", "-i", wan, "-o", lan, "-d", str(net),
         "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"],
    ]
    command = ["dnsmasq", "--keep-in-foreground", "--conf-file=/dev/null", "--port=0",
               "--bind-interfaces", "--interface="+lan, "--except-interface=lo",
               f"--dhcp-range={net[10]},{net[-2]},{net.netmask},12h",
               f"--dhcp-option=3,{gateway.ip}", "--dhcp-option=6,"+dns,
               "--dhcp-leasefile=/var/lib/misc/dnsmasq.leases"]
    if panel:
        if (len(panel)>253 or "." not in panel or panel.rsplit(".",1)[-1].isdecimal()
                or not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?",label)
                           for label in panel.split(".")) or str(gateway.ip) in dns.split(",")):
            raise ValueError("Invalid local DNS name or resolver loop")
        command.remove("--port=0")
        command.remove("--dhcp-option=6,"+dns)
        command.extend(["--no-resolv","--no-hosts","--port=53",f"--local=/{panel}/",
                        f"--host-record={panel},{gateway.ip}",f"--dhcp-option=6,{gateway.ip}"])
        command.extend("--server="+addr for addr in dns.split(","))
    return rules, command


def validate(lan, wan, cidr):
    ips = json.loads(sp.check_output(["ip","-j","-4","addr","show","dev",lan]))
    routes = json.loads(sp.check_output(["ip","-j","-4","route","show","default"]))
    if not any(f"{ip['local']}/{ip['prefixlen']}" == cidr for ip in ips[0]["addr_info"]):
        sys.exit("Configure the gateway address before enabling DHCP")
    if any(r.get("dev") == lan for r in routes) or not any(r.get("dev") == wan for r in routes):
        sys.exit("Unexpected default route")
    if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        sys.exit("IPv4 forwarding is disabled on this host")


def healthy():
    # No Internet or DNS requests. The pid belongs to the private PID namespace.
    try:
        pid = Path("/run/pdm-dnsmasq.pid").read_text().strip()
        if not pid.isdecimal() or Path(f"/proc/{pid}/comm").read_text().strip() != "dnsmasq":
            return False
        lan, cidr = os.environ["LAN"], os.environ["CIDR"]
        ips = json.loads(sp.check_output(["ip","-j","-4","addr","show","dev",lan],timeout=2))
        if not any(f"{a['local']}/{a['prefixlen']}" == cidr for a in ips[0]["addr_info"]):
            return False
        ports = {int(row.split()[1].split(":")[1],16)
                 for row in Path("/proc/net/udp").read_text().splitlines()[1:] if row.strip()}
        return 67 in ports and (not os.getenv("PDM_PANEL_FQDN") or 53 in ports)
    except (OSError,ValueError,KeyError,IndexError,sp.SubprocessError):
        return False


def supervise(command, retries, recheck, stopping):
    # A finite budget for the lifetime of this process. Never restart on SIGTERM.
    pidfile = Path("/run/pdm-dnsmasq.pid")
    for attempt in range(retries + 1):
        if attempt:
            for _ in range(10 * (2 ** attempt)):
                if stopping():
                    return 0
                time.sleep(.1)
            recheck()
        if stopping():
            return 0
        with sp.Popen(command) as child:
            try:
                pidfile.write_text(str(child.pid))
                while not stopping():
                    try:
                        result = child.wait(timeout=1)
                        break
                    except sp.TimeoutExpired:
                        pass
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=3)
                    except sp.TimeoutExpired:
                        child.kill()
                pidfile.unlink(missing_ok=True)
        if stopping():
            return 0
        print(f"dnsmasq exited ({result}), restarts used {attempt}/{retries}", file=sys.stderr)
    return result or 1


def main():
    if os.getenv("PDM_ROUTER_CONFIRM") != "yes":
        sys.exit("Set PDM_ROUTER_CONFIRM=yes only for a dedicated LAN without a DHCP server")
    lan, wan, cidr = (os.environ[k] for k in ("LAN","WAN","CIDR"))
    rules, cmd = plan(lan, wan, cidr, os.environ["DNS"], os.getenv("PDM_PANEL_FQDN",""))
    retries = int(os.getenv("PDM_DHCP_RETRIES", "0"))
    if not 0 <= retries <= 3:
        sys.exit("PDM_DHCP_RETRIES must be 0..3")
    validate(lan, wan, cidr)
    added = []
    stopping = False
    def stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    try:
        for rule in rules:
            rule[rule.index("-j"):rule.index("-j")] = ["-m","comment","--comment","pi-modem:"+lan]
            check = rule.copy()
            check[check.index("-A")] = "-C"
            if sp.run(["iptables","-w","5",*check],stderr=sp.DEVNULL).returncode:
                sp.run(["iptables","-w","5",*rule],check=True)
                added.append(rule)
        if os.getenv("PDM_LAN_RTL8156") == "1":
            import rtl8156
            try:
                rtl8156.enable(lan, wan)
            except Exception as exc:
                print("Optional RTL8156 tuning skipped:", type(exc).__name__, file=sys.stderr)
        return supervise(cmd, retries, lambda: validate(lan,wan,cidr), lambda: stopping)
    finally:
        for rule in reversed(added):
            rule[rule.index("-A")] = "-D"
            sp.run(["iptables","-w","5",*rule])


if __name__ == "__main__":
    if sys.argv[1:] == ["--health"]:
        sys.exit(0 if healthy() else 1)
    sys.exit(main())
