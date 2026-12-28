"""Offline recovery, privacy and application compatibility checks."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crowdsec"))
import hub_update
import supervisor as mon
from policy import HERE, SCENARIO, validate


class Supervision(unittest.TestCase):
    def setUp(self):
        self.cfg = validate(yaml.safe_load((HERE / "policy.example.yaml").read_bytes()))
        self.opts = self.cfg["supervision"]
        self.opts.update(repair=True, smart_notifications=True)
        self.stack = Mock(cfg=self.cfg, ntfy={"enabled": True})

    def test_legacy_defaults(self):
        del self.cfg["supervision"]
        self.assertFalse(validate(self.cfg)["supervision"]["repair"])

    def test_order_and_path(self):
        route = dict(
            match=[dict(host=["example.org"], path=["/api/*"])],
            handle=[dict(handler=i) for i in ("crowdsec", "appsec", "reverse_proxy")],
        )
        servers = {"s": {"routes": [route]}}
        web = dict(self.cfg["web"], require_appsec=True)
        original = mon.coverage(servers, web)
        route["match"][0]["path"] = ["/limited/*"]
        self.assertNotEqual(original, mon.coverage(servers, web))
        route["handle"].reverse()
        with self.assertRaises(ValueError):
            mon.coverage(servers, web)

    def test_hints_never_whitelist(self):
        for app, paths in mon.APPS.items():
            for path in paths:
                m = dict(
                    http_path=path + "?private=1", http_status="200", http_verb="GET"
                )

                def row():
                    return dict(
                        id=5,
                        scenario=SCENARIO,
                        start_at="2025-01-01T00:00:00Z",
                        events=[
                            dict(meta=[dict(key=k, value=v) for k, v in m.items()])
                        ],
                    )

                self.assertEqual(mon.hint(row()), app)
                self.assertIsNone(mon.hint(dict(row(), scenario="http-probing")))
                for status in ("401", "403", "404"):
                    m["http_status"] = status
                    self.assertIsNone(mon.hint(row()))
        report, last, fresh = mon.summary(
            [row()],
            [
                dict(
                    type="ban",
                    scenario="private",
                    duration="2h30m1s",
                    value="192.0.2.1",
                )
            ],
            1735689600,
            None,
        )
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn("192.0.2.", json.dumps(report))
        self.assertEqual(report["days"][-1], 1)
        self.assertEqual(report["blocks"][0]["expires"], 1735698601)
        self.assertEqual((last, len(fresh)), (5, 0))

    def test_bounded_recovery(self):
        for problem, role in (
            ("appsec", "api"),
            ("api", "api"),
            ("logs", "api"),
            ("sets", "firewall"),
            ("chains", "firewall"),
            ("filter", "firewall"),
            ("web", "proxy"),
        ):
            checks = dict(api=True, routes=True, policy=True)
            checks[problem] = False
            fail, r = mon.choose(checks, {}, self.opts, 3000)
            self.assertIsNone(r)
            old = {"failures": fail}
            self.assertEqual(mon.choose(checks, old, self.opts, 3150)[1], role)
            self.assertIsNone(
                mon.choose(checks, dict(old, attempted={role: 3120}), self.opts, 3150)[
                    1
                ]
            )
            self.assertIsNone(
                mon.choose(checks, dict(old, blocked=[role]), self.opts, 9999)[1]
            )
            self.assertIsNone(
                mon.choose(dict(checks, routes=False), old, self.opts, 3150)[1]
            )

    def test_notifications(self):
        old = dict(failures=dict(api=2))
        report = dict(checks=dict(api=False))
        with patch.object(mon, "notify", side_effect=[OSError(), None, None]) as send:
            mon.messages(self.stack, old, report, {}, 5000)
            self.assertTrue(old["pending"])
            mon.messages(self.stack, old, report, {}, 5150)
            self.assertFalse(old["pending"])
            mon.messages(self.stack, old, report, {}, 5300)
            self.assertEqual(send.call_count, 2)
            old["failures"] = {}
            mon.messages(self.stack, old, dict(checks=dict(api=True)), {}, 5450)
            self.assertIn("Ripristino", send.call_args.args[1])

    def test_hub_rollback(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(hub_update, "check") as check,
            patch("time.sleep"),
        ):
            check.side_effect = [None, ValueError(), None]
            self.stack.cli.side_effect = [b"", b"", b"old", b"", b"new"]
            with self.assertRaises(ValueError):
                hub_update.upgrade(self.stack, Path(d))
            self.assertEqual(self.stack.reload.call_count, 2)
            self.assertIn(hub_update.RESTORE, self.stack.sec.call_args_list[1].args)
            self.assertNotIn("--force", str(self.stack.cli.call_args_list))

    def test_ui_rejects_stale_or_private_data(self):
        sys.path.insert(
            0, str(Path(__file__).resolve().parents[1] / "services/modem-ui")
        )
        import protection
        import time

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "report.json"
            self.assertFalse(protection.read(path)["available"])
            data = dict(
                at=5,
                sync={},
                checks=dict(api=True, history=True),
                web=0,
                firewall=0,
                days=[0] * 7,
                blocks=[],
                categories={},
                review={},
            )
            mon.save(path, data)
            self.assertTrue(protection.read(path)["stale"])
            data.update(
                at=int(time.time()),
                private="private",
                review={"private": 1},
                blocks=[dict(kind="web", reason="private")],
            )
            mon.save(path, data)
            view = protection.read(path)
            self.assertTrue(view["available"])
            self.assertNotIn("private", json.dumps(view))

    def test_hub_filesystem(self):
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            conf = folder / "conf"
            data = folder / "data"
            for d in (conf / "hub", conf / "parsers", data):
                d.mkdir(parents=True)
            local = conf / "parsers" / "local.yaml"
            linked = conf / "parsers" / "linked.yaml"
            original = conf / "hub" / "rule.yaml"
            db = data / "crowdsec.db"
            for path in (local, original, data / "list.txt", db):
                path.write_text("before")
            linked.symlink_to("../hub/rule.yaml")
            staging = folder / "staging"
            staging.mkdir()
            staged = staging / "vendor.txt"
            staged.write_text("before")
            (data / "vendor.txt").symlink_to(staged)

            def run(script):
                cmd = script.replace("/etc/crowdsec", str(conf)).replace(
                    "/var/lib/crowdsec/data", str(data)
                )
                cmd = cmd.replace("/staging$f", str(staging) + "/${f##*/}").replace(
                    "/staging" + str(data), str(staging)
                )
                subprocess.run(["sh", "-ec", cmd], check=True)

            run(hub_update.BACKUP)
            staged.write_text("changed")
            original.write_text("broken")
            db.write_text("new events")
            (data / "list.txt").write_text("wrong")
            run(hub_update.RESTORE)
            run(hub_update.FINISH)
            self.assertTrue(linked.is_symlink())
            self.assertTrue((data / "vendor.txt").is_symlink())
            self.assertEqual(staged.read_text(), "before")
            for path in (local, linked, data / "list.txt"):
                self.assertEqual(path.read_text(), "before")
            self.assertEqual(db.read_text(), "new events")

    def test_self_healing_cycle(self):
        def snapshot(healthy):
            return {
                "checks": dict(
                    api=True,
                    policy=True,
                    routes=True,
                    enforcement=True,
                    chains=True,
                    filter=True,
                    sets=healthy,
                )
            }, {}

        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(mon, "notify") as send,
            patch.object(mon, "sample") as sample,
            patch.object(mon, "repair") as repair,
            patch.object(mon, "publish") as publish,
            patch.object(mon.time, "time") as clock,
        ):
            folder = Path(work)
            sample.side_effect = [
                snapshot(False),
                snapshot(False),
                snapshot(True),
                snapshot(True),
            ]
            clock.return_value = 10000
            mon.main(self.stack, folder, "supervise")
            repair.assert_not_called()
            clock.return_value = 10130
            mon.main(self.stack, folder, "supervise")
            repair.assert_called_once_with(self.stack, "firewall")
            self.assertTrue(publish.call_args.args[1]["checks"]["sets"])
            self.assertIn("riuscito", send.call_args.args[1])
            clock.return_value = 10260
            mon.main(self.stack, folder, "supervise")
            self.assertEqual(repair.call_count, 1)
            self.assertEqual(send.call_count, 1)
