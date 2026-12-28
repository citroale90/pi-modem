"""DHCP and NAT on one preconfigured, dedicated LAN. No route changes."""
from ipaddress import IPv4Address, IPv4Interface
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys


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


def main():
    if os.getenv("PDM_ROUTER_CONFIRM") != "yes":
        sys.exit("Set PDM_ROUTER_CONFIRM=yes only for a dedicated LAN without a DHCP server")
    lan, wan, cidr = (os.environ[k] for k in ("LAN","WAN","CIDR"))
    rules, cmd = plan(lan, wan, cidr, os.environ["DNS"], os.getenv("PDM_PANEL_FQDN",""))
    ips = json.loads(sp.check_output(["ip","-j","-4","addr","show","dev",lan]))
    routes = json.loads(sp.check_output(["ip","-j","-4","route","show","default"]))
    if not any(f"{ip['local']}/{ip['prefixlen']}" == cidr for ip in ips[0]["addr_info"]):
        sys.exit("Configure the gateway address before enabling DHCP")
    if any(r.get("dev") == lan for r in routes) or not any(r.get("dev") == wan for r in routes):
        sys.exit("Unexpected default route")
    if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        sys.exit("IPv4 forwarding is disabled on this host")
    added = []
    child = None
    def stop(*_):
        if child:
            child.terminate()
        else:
            raise SystemExit(1)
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
        child = sp.Popen(cmd)
        return child.wait()
    finally:
        for rule in reversed(added):
            rule[rule.index("-A")] = "-D"
            sp.run(["iptables","-w","5",*rule])


if __name__ == "__main__":
    sys.exit(main())
