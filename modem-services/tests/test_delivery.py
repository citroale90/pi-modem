import sys, unittest, urllib.error
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crowdsec"))
import supervisor as s

opts = dict(smart_notifications=True, confirmations=2, daily_digest=True)
stack = SimpleNamespace(cfg={"supervision": opts}, ntfy={"enabled": True})


class NotificationDelivery(unittest.TestCase):
    def setUp(self):
        self.old = dict(failures={}, pending={"Eventi di ieri (UTC)": 171})
        self.r = dict(checks={}, days=[9, 0])
        self.msg = patch.object(s, "notify").start()
        self.addCleanup(patch.stopall)
        self.msg.side_effect = urllib.error.HTTPError(
            "private", 403, "sensitive", None, None
        )

    def step(self, dt):
        s.messages(stack, self.old, self.r, {}, 1800000000 + dt)

    def test_backoff(self):
        self.step(0)
        self.step(60)
        self.assertEqual(self.msg.call_count, 1)
        self.assertFalse(self.r["checks"]["delivery"])
        self.assertNotIn("private", str(self.old))
        self.step(120)
        self.assertEqual(self.old["retry_at"], 1800000360)
        self.msg.side_effect = None
        self.step(360)
        self.step(600)
        self.assertEqual(self.msg.call_count, 3)
        self.assertTrue(self.r["checks"]["delivery"])
        self.assertFalse(self.old["pending"])

    def test_digest(self):
        for i in range(35):
            self.step(i * 86400)
        self.assertEqual(sum(self.old["pending"].values()), 171 + 9 * 34)
        self.assertLessEqual(len(self.old["pending"]), 16)
        self.assertLessEqual(self.old["retry_at"] - 1800000000 - 34 * 86400, 3600)

    def test_idle(self):
        self.old["pending"] = {}
        self.step(0)
        self.msg.assert_not_called()

    def test_event(self):
        self.old["failures"] = {"web": 2}
        self.step(0)
        self.step(120)
        self.assertEqual(self.old["pending"]["Guasto web"], 1)


if __name__ == "__main__":
    unittest.main()
