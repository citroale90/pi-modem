"""Policy and rollback contracts using fake decisions and an in-memory stack."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "crowdsec"))
from manage import Stack
from policy import HERE, SCENARIO, avatar, notification, profiles, revoke, validate

BASE = """name: default_ip_remediation
filters:
 - Alert.Remediation == true && Alert.GetScope() == "Ip"
decisions:
 - type: ban
   duration: 4h
on_success: break
---
name: default_range_remediation
filters:
 - Alert.Remediation == true && Alert.GetScope() == "Range"
decisions:
 - type: ban
   duration: 4h
on_success: break
"""


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.cfg = validate(yaml.safe_load((HERE / "policy.example.yaml").read_bytes()))

    def test_exact_scope_and_preservation(self):
        original = BASE.replace("4h", "72h")
        out = profiles(original, self.cfg)
        self.assertTrue(out.endswith(original))
        self.assertEqual(profiles(out, self.cfg), out)
        web, ip, net = yaml.safe_load_all(out)
        self.assertEqual(web["decisions"][0]["type"], "throttle")
        self.assertIn('Alert.GetScope() == "Ip"', web["filters"][0])
        self.assertIn('Alert.GetScenario() == "' + SCENARIO + '"', web["filters"][0])
        self.assertEqual(web["on_success"], "break")
        self.assertEqual(web["on_error"], "continue")
        for d in self.cfg["web"]["durations"]:
            self.assertIn('"' + d + '"', web["duration_expr"])
        self.assertEqual([x["decisions"][0]["type"] for x in (ip, net)], ["ban", "ban"])
        self.cfg["web"]["scenarios"] = []
        self.assertEqual(profiles(out, self.cfg), original)

    def test_notifications(self):
        n = self.cfg["notifications"]
        n["enabled"] = True
        active = profiles(BASE, self.cfg)
        self.assertTrue(
            all(x["notifications"] == [n["name"]] for x in yaml.safe_load_all(active))
        )
        self.assertEqual(profiles(active, self.cfg), active)
        n["enabled"] = False
        self.assertEqual(profiles(active, self.cfg), profiles(BASE, self.cfg))
        doc = {
            "name": n["name"],
            "type": "http",
            "method": "POST",
            "url": "https://unexpected.invalid/topic",
            "headers": {"Authorization": "Bearer " + "x" * 6},
        }
        with self.assertRaises(ValueError):
            notification(doc, n)
        doc["url"] = "https://" + n["hostname"] + "/example"
        fmt = notification(doc, n)["format"]
        for field in (".Value", ".Source", ".Events", ".Scenario", ".Message"):
            self.assertNotIn(field, fmt)

    def test_unsafe_changes_rejected(self):
        for key, field, value in [
            ("firewall", "chains", ["INPUT"]),
            ("web", "identity", self.cfg["firewall"]["identity"]),
            ("web", "durations", ["30m", "5m"]),
            ("web", "window", "24h extra"),
            ("web", "scenarios", ["crowdsecurity/http-probing"]),
            ("mail", "hostname", "bad host"),
            ("notifications", "file", "../private.yaml"),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate({**self.cfg, key: {**self.cfg[key], field: value}})
        for text in [
            BASE.split("---")[0],
            BASE.replace("type: ban", "type: captcha"),
            BASE.replace("on_success:", "notifications: [other]\non_success:"),
        ]:
            with self.assertRaises(ValueError):
                profiles(text, self.cfg)

    def test_avatar_restrictions(self):
        mail = self.cfg["mail"]
        rule = yaml.safe_load(avatar(mail))
        self.assertIn(mail["hostname"], rule["filter"])
        self.assertIn("['200', '204', '304', '499']", rule["filter"])
        self.assertIn("== 'GET'", rule["filter"])
        self.assertNotIn("whitelist", rule)
        self.assertEqual(
            rule["statics"], [{"parsed": "static_ressource", "value": "true"}]
        )

    def test_revocation_cannot_remove_bans(self):
        d = {
            "id": 42,
            "scope": "Ip",
            "value": "192.0.2.10",
            "type": "throttle",
            "origin": "crowdsec",
            "scenario": SCENARIO,
        }
        for change in (
            {"scope": "Range"},
            {"type": "ban"},
            {"origin": "cscli"},
            {"origin": "CAPI"},
            {"value": "192.0.2.11"},
            {"scenario": "other"},
            {"id": 7},
        ):
            cli = Mock(return_value=json.dumps([{"decisions": [{**d, **change}]}]))
            with self.assertRaises(ValueError):
                revoke(cli, 42, d["value"])
            self.assertEqual(cli.call_count, 1)
        cli = Mock(side_effect=[json.dumps([{"decisions": [d]}]), b"", b"[]"])
        revoke(cli, 42, d["value"])
        cli.assert_any_call("decisions", "delete", "--id", "42")

    def test_recovery_and_drift(self):
        stack = Stack(self.cfg)
        data = {"profiles": BASE.encode()}
        before = data.copy()
        after = stack.render(before)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            state = Path(tmp)
            with (
                patch.object(stack, "current", side_effect=data.copy),
                patch.object(stack, "write", side_effect=data.__setitem__),
                patch.object(stack, "sec"),
                patch.object(stack, "verify_files"),
                patch.object(stack, "reload"),
                patch.object(stack, "check") as check,
            ):
                check.side_effect = RuntimeError("test")
                with self.assertRaises(RuntimeError):
                    stack.apply(before, after, state)
                self.assertEqual(before, data)
                check.side_effect = None
                stack.apply(before, after, state)
                self.assertEqual(after, data)
                ident = next(state.iterdir()).name
                data["profiles"] = b"outside change"
                with self.assertRaises(ValueError):
                    stack.rollback(state, ident)
                data.update(after)
                stack.rollback(state, ident)
                self.assertEqual(before, data)
