"""Offline publication contracts. Do not query a daemon, ntfy or a real scan target."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ops"), str(ROOT / "ops/antivirus")]
import av
import check_access
from guard import generate


class LocalAudit(unittest.TestCase):
    def test_explicit_access(self):
        plan = check_access.access_plan
        allow = {"sample": ["events"]}
        user = "user sample (role: user)\n"
        self.assertEqual(plan(user, allow), [("sample", "events")])
        self.assertEqual(plan(user + "- write-only access to topic events", allow), [])
        for other in (
            "",
            "user sample (role: admin)",
            user + "- read-write access to topic events",
            user + "- write-only access to topic *",
        ):
            self.assertIsNone(plan(other, allow))
        with self.assertRaises(ValueError):
            plan(user, {"sample": ["*"]})

    def test_private_export_and_cache(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "assurance.json").write_text("{}")
            (base / "crowdsec-state").mkdir()
            (base / "crowdsec-state/monitor.json").write_text(
                json.dumps(
                    dict(
                        sent=5,
                        pending_since=8,
                        delivery_error="http_403",
                        pending={"sensitive": 1},
                    )
                )
            )
            cfg = {
                "ntfy": {"publishers": {"sensitive": ["sensitive"]}},
                "delivery": True,
            }
            with patch.object(check_access, "grants", return_value="ok") as run:
                for t in (1000, 1300, 1900):
                    result = check_access.audit(base, cfg, t)
                self.assertEqual(run.call_count, 2)
                run.assert_called_with(cfg["ntfy"], False)
            self.assertEqual(result["pending"], 8)
            self.assertEqual(result["error"], "http_403")
            self.assertNotIn("sensitive", (base / "observe/assurance.json").read_text())

    def test_no_implicit_grant(self):
        cfg = {
            "engine": "podman",
            "container": "sample",
            "publishers": {"sample": ["events"]},
        }
        user = "user sample (role: user)\n"
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = user
            self.assertEqual(check_access.grants(cfg), "failed")
            self.assertEqual(run.call_count, 1)
            run.side_effect = [
                subprocess.CompletedProcess([], 0, user),
                subprocess.CompletedProcess([], 0, ""),
                subprocess.CompletedProcess(
                    [], 0, user + "- write-only access to topic events"
                ),
            ]
            self.assertEqual(check_access.grants(cfg, True), "ok")
            self.assertEqual(
                run.call_args_list[2].args[0][-3:], ["sample", "events", "wo"]
            )

    def test_scan_first_boot_and_expiry(self):
        with tempfile.TemporaryDirectory() as d, patch.object(av, "db", Path(d)):
            self.assertFalse(av.ready())
            (av.db / "daily.cld").touch()
            self.assertFalse(av.ready())
            (av.db / "main.cvd").touch()
            self.assertTrue(av.ready())
            os.utime(av.db / "daily.cld", (0, 0))
            self.assertFalse(av.ready())

    def test_summary_only(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            with (
                patch.multiple(
                    av,
                    logs=directory,
                    status=directory / "status.json",
                    request=directory / "request",
                    db=directory,
                ),
                patch.object(subprocess, "Popen") as run,
            ):
                for f in ("daily.cvd", "main.cvd", "request"):
                    (directory / f).touch()
                proc = run.return_value.__enter__.return_value
                proc.stdout = [
                    "private-file: FOUND",
                    "Scanned files: 2",
                    "Infected files: 1",
                ]
                proc.wait.return_value = 1
                av.scan()
                self.assertEqual(av.read()["result"], "infected")
                self.assertNotIn("private-file", av.status.read_text())
                self.assertNotIn("success", av.read())
                self.assertFalse(av.request.exists())


@unittest.skipUnless(shutil.which("docker"), "Compose CLI unavailable")
class OptionalCompose(unittest.TestCase):
    def model(self, *files, **env):
        args = ["docker", "compose", "--env-file", ".env.example"]
        for file in files:
            args.extend(["-f", file])
        raw = subprocess.check_output(
            [*args, "config", "--format", "json"],
            text=True,
            cwd=ROOT,
            env={"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", ""), **env},
        )
        return json.loads(raw)["services"]

    def test_no_raw_fallback(self):
        with self.assertRaises(ValueError):
            generate.generate(self.model("docker-compose.yml"))
        roles = generate.generate(self.model("docker-compose.yml", "compose.guard.yml"))
        self.assertEqual(set(roles), {"modem-ui"})
        self.assertEqual(
            roles["modem-ui"],
            dict(Read=["pdm-modem-ui"], Restart=[], Action=[], Commands={}),
        )

    def test_service_switches(self):
        services = self.model(
            "docker-compose.yml",
            "compose.sqm.yml",
            "compose.qmi.yml",
            "compose.guard.yml",
            SELF_HEALING="1",
            CROWDSEC="1",
            FIREWALL="1",
            AUTOHEAL="1",
            PDM_RECOVERY_AUTOHEAL="true",
            PDM_NAME_SELF_HEALING="custom-healing",
            PDM_NAME_MODEM_UI="custom-panel",
            PDM_NAME_CROWDSEC="custom-security",
            PDM_APN="example-omitted",
            PDM_BOUNCER_KEY="fixture",
            PDM_HEAL_ACTIONS="true",
        )
        rules = generate.generate(services, beszel=True)
        self.assertEqual(rules["autoheal"]["Auto"], ["custom-healing"])
        self.assertEqual(rules["modem-ui"]["Action"], [])
        self.assertIn("custom-security", rules["modem-ui"]["Commands"])
        self.assertIn("custom-healing", rules["modem-ui"]["Commands"])
        self.assertNotIn("custom-panel", rules["self-healing"]["Restart"])
        self.assertIn("custom-security", rules["self-healing"]["Restart"])
        self.assertNotIn("example-omitted", json.dumps(rules))
        self.assertEqual(rules["beszel-agent"], {})
        for name, key in (
            ("autoheal", "DOCKER_SOCK"),
            ("self-healing", "DOCKER_HOST"),
            ("modem-ui", "DOCKER_SOCKET"),
        ):
            self.assertTrue(
                services[name]["environment"][key].endswith("/docker.sock/engine.sock")
            )

    def test_scheduler(self):
        model = self.model(
            "ops/antivirus/compose.yaml",
            "ops/antivirus/host-root.yaml",
            AV_SCAN_ROOT="/",
            AV_UID="1001",
            AV_GID="1001",
        )
        self.assertEqual(model["ofelia"]["network_mode"], "none")
        self.assertEqual(model["ofelia"]["cap_drop"], ["ALL"])
        self.assertNotIn("docker.sock", json.dumps(model))
        for mount in model["clamav"]["volumes"]:
            if mount["target"].startswith("/host_system"):
                self.assertTrue(mount["read_only"])
