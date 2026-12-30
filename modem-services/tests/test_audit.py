import sys, json, unittest, tempfile
from pathlib import Path

src = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(src / "services/modem-ui"),
    str(src / "ops"),
    str(src / "ops/antivirus"),
]
import reliability as r, check_access as a, av


class Telemetry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, r, "DB", r.DB)
        self.addCleanup(setattr, r, "REPORT", r.REPORT)
        r.DB = Path(tmp.name) / "db"
        r.REPORT = Path(tmp.name)
        self.now = 1798619999

    def add(self, k, x, y, voice, ms=22):
        t = self.now - k
        r.store(
            (t, 1, ms, x, y, -89, 5, 2, "b7", 0, 50, 5, 0, 500, 5000, 0),
            dict(verified_call=voice),
            dict(nr_rsrp=-89, nr_rsrq=-10, ts=t),
        )

    def test_groups(self):
        for i in range(20):
            self.add(i, 4, 0, False, i + 1)
        self.add(21, 3, 6, True)
        self.add(22, 0, 0, True)
        self.add(23, 30, 1, False)
        self.add(24, 5, 1, False)
        self.add(25, 1, 0, None)
        s = r.report(1, self.now)
        x = s["latency"]
        self.assertEqual(
            [x[k]["n"] for k in ("idle", "load", "call", "call_load")], [20, 1, 1, 1]
        )
        self.assertEqual(x["idle"]["p95"], 19)
        self.assertIsNone(x["load"]["p95"])
        self.assertEqual(s["signal_quality"][0]["n"], 24)

    def test_legacy(self):
        r.store((self.now, 1, 28, 2, 1, -89, 4, 1, "b7", 0, 50, 5, 0, 1, 5000, 0))
        self.assertNotIn("latency", r.report(1, self.now))

    def test_freshness(self):
        f = r.REPORT / "assurance.json"
        f.write_text(
            json.dumps(dict(t=self.now, scan="ok", acl="failed", error="sensitive"))
        )
        self.assertNotIn("sensitive", str(r.telemetry(self.now)))
        self.assertNotIn("acl", r.telemetry(self.now + 421)["checks"])

    def test_scan(self):
        for d, tgt in [(7, "ok"), (9, "overdue")]:
            self.assertEqual(
                a.stale_scan(dict(success=self.now - d * 86400), self.now), tgt
            )
        self.assertEqual(
            a.stale_scan(dict(result="running", attempt=self.now - 60), self.now),
            "running",
        )
        self.assertEqual(
            a.stale_scan(dict(result="error", success=self.now), self.now), "failed"
        )

    def test_scheduling(self):
        d = dict(success=self.now - 9 * av.DAY)
        self.assertTrue(av.due(d, self.now, 1, False))
        self.assertFalse(av.due(d, self.now, 11, False))
        self.assertFalse(av.due(dict(d, attempt=self.now - 100), self.now, 1, True))
        self.assertFalse(av.due(dict(d, result="infected"), self.now, 1, False))
        self.assertTrue(av.due(dict(success=self.now - 7 * av.DAY), self.now, 3, True))


if __name__ == "__main__":
    unittest.main()
