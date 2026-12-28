import json
import sys
import time
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker'))
import line_quality as quality
import sqm


class Statistics(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.t = int(time.time())//3600*3600
        self.q = quality.Quality(self.root)
        self.policy = sqm.Adaptive()

    def feed(self, ts, profile, rate, rtt, count):
        for i in range(count):
            (self.root/'radio-status.v1').write_text(f'{ts+i} {profile} prefer_b7_n78 {ts} avvio sync')
            self.q.observe(ts+i,time.monotonic(),[rate,1],[rtt,rtt+10],rtt-20,self.policy,False,False,True)

    def test_rollover(self):
        self.feed(self.t,'b7',180,178,20)
        self.feed(self.t+20,'b7',65,33,120)
        item = self.q.report(self.t+140,time.monotonic())['history'][0]
        self.assertEqual(item['down'],180)
        self.assertGreater(item['dl'],174)
        self.assertEqual(item['stats']['dl']['n'],140)
        self.assertEqual(self.q.baseline(self.t+86400),180)

    def test_reference(self):
        for day in (4,3):
            self.feed(self.t-day*86400,'b7',70,130,36)
            self.feed(self.t-day*86400+60,'multi',98,60,35)
        self.feed(self.t,'b7',120,40,1)
        self.assertEqual(self.q.compare(self.t)['suggested'],'multi')
        self.assertFalse(self.q.compare(self.t+3600)['suggested'])
        self.assertFalse(self.q.compare(self.t+8*86400)['suggested'])

    def test_bounded_and_partial(self):
        values={}
        for v in range(100000):quality.add(values,v)
        self.assertLess(len(values),935)
        self.assertEqual(quality.summary(values)['n'],100000)
        row=dict(t=self.t,p='b7',**{k:[200]*120 for k in quality.METRICS})
        (self.root/'quality-v1.json').write_text(json.dumps([row]))
        q=quality.Quality(self.root)
        self.assertTrue(q.report(self.t,time.monotonic())['history'][0]['partial'])
        self.assertIsNone(q.baseline(self.t+86400))
        self.assertFalse(q.compare(self.t+86400)['profiles'])
        (self.root/'quality-v2.json').write_text('[{}]')
        self.assertFalse(quality.Quality(self.root).rows)
