"""Generate a private policy from the resolved service registry. No engine connection."""

import argparse
import ast
import json
import os
from pathlib import Path
import subprocess as sp

BASE = Path(__file__).resolve().parents[2]
UI = BASE / "services/modem-ui"
SCRIPTS = BASE / "services/self-healing/docker/scripts"
ROLES = ("modem-ui", "self-healing", "autoheal")


def literal(file, name):
    values = [
        ast.literal_eval(node.value)
        for node in ast.walk(ast.parse((UI / file).read_text()))
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name
    ]
    if len(values) != 1:
        raise ValueError("Check diagnostic definitions")
    return values[0]


def registry(service):
    mounts = {m["target"]: m.get("source") for m in service["volumes"]}
    catalog = "/etc/pi-modem/catalog/"
    awk = BASE / "config/catalog.awk"
    if Path(mounts[catalog + "catalog.awk"]).resolve() != awk.resolve():
        raise ValueError("Review custom catalog generator separately")
    env = {
        k: v
        for k, v in service["environment"].items()
        if k.startswith(("PDM_ENABLED_", "PDM_NAME_"))
    }
    if "PDM_ENABLED_MODEM_UI" not in env:
        raise ValueError("Missing catalog")
    table = sp.check_output(
        ["awk", "-f", awk, mounts[catalog + "services.env"]],
        env={"PATH": os.environ["PATH"], **env},
        text=True,
        timeout=5,
    )
    result = {}
    for line in table.splitlines():
        role, name, flags, probe, *_ = line.split("|")
        result[role] = (name, set(flags.split(",")), probe)
    return result


def generate(services, beszel=False):
    for role in ROLES:
        service = services.get(role)
        if not service:
            continue
        mounts = [
            m for m in service["volumes"] if m["target"] == "/var/run/docker.sock"
        ]
        if (
            len(mounts) != 1
            or not mounts[0].get("read_only")
            or mounts[0]["source"] != str(BASE / "local/guard" / role)
            or mounts[0].get("bind", {}).get("create_host_path") is not False
        ):
            raise ValueError("Enable compose.guard.yml and review the resolved binds")
    ui = services["modem-ui"]
    entries = registry(ui)
    names = {role: data[0] for role, data in entries.items()}

    def allowed(flag):
        return [
            name
            for name, flags, _ in entries.values()
            if flag in flags and (flag == "view" or "protected" not in flags)
        ]

    actions = ui["environment"].get("PDM_ACTIONS") == "true"
    commands = {}
    if "self-healing" in entries:
        commands[names["self-healing"]] = [
            ["/bin/sh", "-lc", literal("self_healing_source.py", "script")],
            ["/bin/sh", "-c", literal("link_events.py", "WATCHDOG_TIMES")],
        ]
    if "crowdsec-firewall-bouncer" in entries:
        commands[names["crowdsec-firewall-bouncer"]] = [
            ["sh", "-c", cmd + " 2>/dev/null"]
            for cmd in ("nft -j list ruleset", "iptables-save -c", "ip6tables-save -c")
        ]
    if "crowdsec" in entries:
        limit = literal("security_source.py", "ALERT_LIMIT_24H") + 1
        commands[names["crowdsec"]] = [
            s.split()
            for s in (
                "cscli metrics show acquisition parsers scenarios alerts decisions bouncers -o json --no-unit",
                f"cscli alerts list --since 24h --limit {limit} -o json",
                "cscli decisions list --limit 0 --no-simu -o json",
            )
        ]
    read = allowed("view")
    rules = {
        "modem-ui": dict(
            Read=read,
            Action=allowed("action") if actions else [],
            Restart=allowed("restart") if actions else [],
            Commands={k: v for k, v in commands.items() if k in read},
        )
    }
    if "self-healing" in entries:
        healing = services["self-healing"]
        if registry(healing) != entries:
            raise ValueError("Registry mismatch")
        env = healing["environment"]
        active = env.get("PDM_HEAL_ACTIONS") == "true"
        rules["self-healing"] = dict(
            Read=[
                n
                for n, _, probe in entries.values()
                if probe != "off" or n == names["self-healing"]
            ],
            Restart=allowed("heal") if active else [],
            Commands={names["eth-server"]: [["/bin/iptables-rules.sh"]]}
            if active
            and "eth-server" in entries
            and env.get("ALLOW_NAT_REAPPLY") == "true"
            else {},
            Termix=names.get("termix", ""),
            Modem=names.get("modem-ui", ""),
            Device=env.get("WWAN_CONTROL_PORT", ""),
            Band=(SCRIPTS / "band-qmi.py").read_text(),
            AllowChanges=active and env.get("WWAN_BAND_POLICY", "off") != "off",
        )
    if "autoheal" in entries:
        rules["autoheal"] = dict(
            Auto=[
                names[r]
                for r in ("modem-ui", "self-healing")
                if r in entries
                and services[r].get("labels", {}).get("pdm.autoheal") == "true"
            ]
        )
    if beszel:
        rules["beszel-agent"] = {}
    return rules


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--beszel",
        action="store_true",
        help="Include the external read-only monitoring role",
    )
    args = parser.parse_args()
    os.umask(0o077)
    output = BASE / "local/guard"
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Keep rendered Compose and all environment variables in memory only.
    try:
        model = json.loads(
            sp.check_output(
                ["docker", "compose", "config", "--format", "json"],
                cwd=BASE,
                timeout=30,
                stderr=sp.DEVNULL,
            )
        )
        policy = generate(model["services"], args.beszel)
    except (OSError, ValueError, TypeError, KeyError, sp.SubprocessError):
        raise SystemExit(
            "Check Compose, guard overlay and registry. Policy unchanged."
        ) from None
    with (output / "policy.next").open("x") as f:
        json.dump(policy, f, indent=2, sort_keys=True)
    print("Review local/guard/policy.next", ", ".join(sorted(policy)))


if __name__ == "__main__":
    main()
