"""Offline contract tests and optional Compose rendering without a daemon."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/modem-ui"))
from features import dashboard_features

YAML = (ROOT / "docker-compose.yml").read_text()
EXAMPLE = (ROOT / ".env.example").read_text()
FLAGS = dict(re.findall(r"^  PDM_ENABLED_(\w+): \"\$\{(\w+):-\d\}\"", YAML, re.M))
NAMES = dict(re.findall(r"^  PDM_NAME_(\w+): &name-([\w-]+) ", YAML, re.M))
SAMPLE = dict(re.findall(r"^([A-Z_]+)=(.*)$", EXAMPLE, re.M))
CAT = ROOT / "config"


def table(**env):
    result = sp.check_output(
        ["awk", "-f", CAT / "catalog.awk", CAT / "services.env"],
        text=True, env={"PATH": os.environ["PATH"], **env})
    return dict(line.split("|")[:2] for line in result.splitlines())


class Catalog(unittest.TestCase):
    def test_one_switch_per_service(self):
        self.assertEqual(len(set(FLAGS.values())), 20)
        self.assertEqual(FLAGS.keys(), NAMES.keys())
        self.assertEqual(YAML.count("    scale:"), 20)
        self.assertEqual(YAML.count("      <<: *catalog"), 2)
        for role, flag in FLAGS.items():
            body = YAML.split("\n  " + NAMES[role] + ":\n", 1)[1]
            body = re.split(r"\n  [a-z]", body)[0]
            default = "1" if flag == "MODEM_UI" else "0"
            self.assertIn("scale: $" + "{" + flag + ":-" + default + "}", body)
            self.assertIn("container_name: *name-" + NAMES[role], body)
            self.assertIn(flag, SAMPLE)
            self.assertEqual(SAMPLE[flag] == "1", flag == "MODEM_UI")

    def test_exclusions_and_names(self):
        full = {"PDM_ENABLED_" + role: "1" for role in FLAGS}
        full["PDM_NAME_TERMIX"] = "example-terminal"
        all_services = table(**full)
        self.assertEqual(len(all_services), 20)
        self.assertEqual(all_services["termix"], "example-terminal")
        for role in FLAGS:
            selected = {**full, "PDM_ENABLED_" + role: "0"}
            self.assertEqual(set(table(**selected)), set(all_services) - {role.lower().replace("_", "-")})

    def test_capabilities(self):
        self.assertFalse(dashboard_features({}))
        flags = {"PDM_ENABLED_" + role: "1" for role in FLAGS}
        self.assertEqual(dashboard_features(flags), {"sms", "voice"})
        flags.update(PDM_LIVE="1", PDM_HAS_QMI="1", PDM_MANAGEMENT="1")
        self.assertEqual(dashboard_features(flags),
                         {"sms", "voice", "modem", "qmi", "management", "recovery", "firewall", "security"})
        flags.update(PDM_ENABLED_TELEPHONE_SERVICE="0", PDM_ENABLED_SMS_SERVICE="0")
        self.assertFalse({"sms","voice"} & dashboard_features(flags))


@unittest.skipUnless(shutil.which("docker"), "Compose CLI unavailable")
class Compose(unittest.TestCase):
    def render(self, sqm=False, qmi=False, oidc=False, **env):
        # Use a clean environment and the tracked example, never the operator's .env.
        args = ["docker", "compose", "--env-file", ".env.example", "-f", "docker-compose.yml",
                *(["-f", "compose.sqm.yml"] if sqm else []),
                *(["-f", "compose.qmi.yml"] if qmi else []),
                *(["-f","compose.oidc.yml"] if oidc else []), "config", "--format", "json"]
        safe = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
        return json.loads(sp.check_output(args, cwd=ROOT, env={**safe, **env}))["services"]

    def test_clean_install(self):
        services = self.render()
        self.assertEqual(set(services), {"modem-ui"})
        ui = services["modem-ui"]
        self.assertFalse(dashboard_features(ui["environment"]))
        self.assertTrue(all(v["source"].startswith(str(CAT) + "/")
                            for v in ui["volumes"] if v["type"] == "bind"))
        self.assertEqual(ui["devices"][0]["source"], "/dev/null")

    def test_caddy_init_is_scoped_and_optional(self):
        example = self.render(CADDY="1")
        self.assertIs(example["caddy"].pop("init"), True)
        self.assertFalse(any(s.get("init") for s in example.values()))
        for value in ("false", ""):
            with self.subTest(value=value):
                previous = self.render(CADDY="1", PDM_CADDY_INIT=value)
                self.assertFalse(previous["caddy"].pop("init", False))
                self.assertEqual(previous, example)

    def test_required_settings_for_enabled_profiles(self):
        for flag, required in (("FIREWALL","PDM_BOUNCER_KEY"),
                               ("AUTHENTIK_DATABASE","PDM_PG_PASSWORD"),
                               ("NETBIRD_RELAY","PDM_RELAY_SECRET")):
            with self.subTest(flag=flag):
                env={k:os.environ[k] for k in ("PATH","HOME") if k in os.environ}
                result=sp.run(["docker","compose","--env-file",".env.example",
                               "-f","docker-compose.yml","config","--quiet"],
                              cwd=ROOT,env={**env,flag:"1","PDM_RELAY_HOST":"relay.example.org"},
                              capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0)
                self.assertIn(required,result.stderr)

    def test_report_mount_and_recovery_ownership(self):
        services=self.render(SELF_HEALING="1",AUTOHEAL="1",PDM_RECOVERY_AUTOHEAL="true")
        for name in ("modem-ui","self-healing"):
            bind=next(v for v in services[name]["volumes"] if v["target"]=="/run/pdm-report")
            self.assertEqual(bool(bind.get("read_only")),name=="modem-ui")
            self.assertEqual(services[name]["labels"]["pdm.autoheal"],"true" if name=="self-healing" else "false")
        self.assertNotIn("PDM_RUSTDESK",services["self-healing"]["environment"])

    def test_optional_startup_and_telemetry(self):
        base=self.render(ROUTER="1", SELF_HEALING="1")
        self.assertEqual(base["eth-server"]["environment"]["PDM_DHCP_RETRIES"],"0")
        self.assertIn("--health",base["eth-server"]["healthcheck"]["test"])
        services=self.render(oidc=True, NETBIRD="1", NETBIRD_DASHBOARD="",
                             NETBIRD_PROXY="", NETBIRD_RELAY="", SELF_HEALING="1",
                             DDNS="1", PDM_DDNS_STATUS="ddns_data", PDM_DDNS_OWNERS="@,gw",
                             PDM_OIDC_ISSUER="https://id.example.org/")
        self.assertIn("/etc/netbird/start-server.sh",services["netbird"]["entrypoint"])
        self.assertEqual(services["netbird"]["command"][0],"--config")
        healing=services["self-healing"]
        self.assertEqual(healing["environment"]["PDM_DDNS_OWNERS"],"@,gw")
        target=next(v for v in healing["volumes"] if v["target"]=="/run/ddns-status")
        self.assertTrue(target["read_only"])
        self.assertEqual(target["source"],"ddns_data")
        self.assertFalse(any("ddns.json" in v["source"] for v in healing["volumes"]))

    def test_optional_qmi(self):
        base = self.render()["modem-ui"]
        self.assertNotIn("MKNOD", base.get("cap_add", []))
        services = self.render(qmi=True, SMS="1", PDM_WWAN="cell7")
        for name in ("sms-service", "modem-ui"):
            item = services[name]
            self.assertIn("-IB", item["entrypoint"])
            self.assertIn("ALL", item["cap_drop"])
            self.assertEqual(set(item["cap_add"]), {"MKNOD", "SETPCAP"})
            self.assertEqual(item["environment"]["WWAN_INTERFACE"], "cell7")
            self.assertEqual(item["environment"]["SMS_QMI_DEVICE"], "auto")
            self.assertFalse(any(v["target"].startswith("/dev") for v in item["volumes"]))
            self.assertNotIn("privileged", item)
        self.assertEqual(services["modem-ui"]["command"][0], "uvicorn")

    def test_optional_sqm(self):
        base = self.render(SELF_HEALING="1")["self-healing"]
        self.assertNotIn("SQM_ENABLED", base["environment"])
        self.assertNotIn("NET_ADMIN", base.get("cap_add", []))
        self.assertEqual(base["environment"]["WWAN_USB_IRQ_CPU"], "unmanaged")
        services = self.render(sqm=True, SELF_HEALING="1")
        env = services["self-healing"]["environment"]
        self.assertEqual((env["SQM_DOWN_MODE"], env["SQM_UP_MODE"]), ("full", "autorate"))
        self.assertEqual(services["modem-ui"]["environment"]["PDM_SQM"], "1")
        self.assertEqual((env["SQM_DELAY_MS"], env["SQM_HOLD_SECONDS"], env["SQM_RETAIN_PCT"]),
                         ("25", "2", "94"))
        old = self.render(sqm=True, SELF_HEALING="1", SQM_UP_MODE="full",
                          SQM_DOWN_MODE="responsive", SQM_PRIORITY="0", SQM_SSH_PORT="2222")
        env = old["self-healing"]["environment"]
        self.assertEqual((env["SQM_UP_MODE"], env["SQM_DOWN_MODE"]), ("full", "responsive"))
        self.assertEqual((env["SQM_PRIORITY"], env["SQM_SSH_PORT"]), ("0", "2222"))
        self.assertEqual((env["SQM_SSH_LAN_IP"],env["SQM_SSH_LAN_CIDRS"]), ("",""))
        lan = self.render(sqm=True, SELF_HEALING="1", SQM_SSH_LAN_IP="10.80.0.1",
                          SQM_SSH_LAN_CIDRS="10.21.0.0/24,10.22.0.0/24")
        self.assertEqual(lan["self-healing"]["environment"]["SQM_SSH_LAN_IP"], "10.80.0.1")
        self.assertEqual(lan["self-healing"]["environment"]["SQM_SSH_LAN_CIDRS"], "10.21.0.0/24,10.22.0.0/24")
        self.assertNotIn("SQM_SSH_LAN_IP",lan["modem-ui"]["environment"])

    def test_termix(self):
        for state in ("1", "0"):
            services = self.render(TERMIX=state, PDM_NAME_TERMIX="example-terminal")
            self.assertEqual(services["termix"].get("scale", 1), int(state))
            env = services["modem-ui"]["environment"]
            self.assertEqual("termix" in table(**env), state == "1")
            self.assertEqual(env["PDM_NAME_TERMIX"], services["termix"]["container_name"])

    def test_caddy_and_crowdsec(self):
        services = self.render(CADDY="1")
        self.assertIn("build", services["caddy"])
        self.assertNotIn("crowdsec", services)
        self.assertNotIn("CROWDSEC_API_KEY", services["caddy"]["environment"])
        services = self.render(CADDY="1", CROWDSEC="1", FIREWALL="1", PDM_BOUNCER_KEY="fixture")
        wall = services["crowdsec-firewall-bouncer"]
        self.assertEqual(wall["environment"]["CROWDSEC_API_KEY"], "fixture")
        self.assertNotIn("CROWDSEC_API_KEY", services["caddy"]["environment"])
        self.assertTrue(any(v["target"] == "/config/crowdsec-firewall-bouncer.yaml" and
                            v["read_only"] for v in wall["volumes"]))
