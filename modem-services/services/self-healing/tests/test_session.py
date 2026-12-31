"""Synthetic radio telemetry. No network or process control."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker'))
import line_quality as quality
import sqm


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.base = 1800000000
        self.q = quality.SessionQuality()
        self.hours = {}
        for hour in (1, 2):
            row = dict(idle={}, down={})
            for _ in range(45):
                quality.add(row['idle'], 24)
                quality.add(row['down'], 160)
            self.hours[self.base-hour*3600,'b7'] = row

    def simulate(self, snr=-4, ping=130, high=19, low=1, call=False, busy=0, missing=False, end=930):
        for elapsed in range(0,end+1,30):
            now = self.base+elapsed
            self.q.radio(now,now,snr,busy,0)
            load = high if elapsed%150==0 else low
            probes = [ping,None if missing else ping+6]
            self.q.observe(now,elapsed,[load,.1],probes,call,self.hours,'b7')
        return self.q.report(now)['state']

    def test_shared_degradation(self):
        self.assertEqual(self.simulate(), 'degraded')
        self.assertEqual(self.q.metrics['windows'],3)

    def test_warmup(self):
        self.assertEqual(self.simulate(end=870), 'waiting')

    def test_weak_signal_alone(self):
        self.assertEqual(self.simulate(ping=22), 'watch')

    def test_saturated_download(self):
        self.assertNotEqual(self.simulate(low=21), 'degraded')

    def test_fast_peak(self):
        self.assertNotEqual(self.simulate(high=145), 'degraded')

    def test_no_demand(self):
        self.assertNotEqual(self.simulate(high=1), 'degraded')

    def test_idle_without_signal(self):
        self.assertEqual(self.simulate(snr=None), 'waiting')

    def test_unknown_voice(self):
        self.assertEqual(self.simulate(call=None), 'waiting')

    def test_voice_in_use(self):
        self.assertEqual(self.simulate(call=True), 'waiting')

    def test_busy_or_speed_test(self):
        self.assertNotEqual(self.simulate(busy=1), 'degraded')

    def test_single_probe(self):
        self.assertNotEqual(self.simulate(missing=True), 'degraded')

    def test_no_comparable_history(self):
        self.hours.clear()
        self.assertNotEqual(self.simulate(), 'degraded')

    def test_normal(self):
        self.assertEqual(self.simulate(snr=5,ping=20), 'normal')

    def test_new_session_same_address(self):
        self.simulate()
        now = self.base+935
        self.q.radio(now,now,4,0,now-1)
        self.assertEqual(self.q.report(now)['state'],'waiting')
        self.assertFalse(self.q.rows)

    def test_invalid_signal_and_clock(self):
        for stamp,snr,busy,gap in [(85,1,1,0),(101,0,1,0),(100,float('nan'),0,0),
                                   (100,70,0,0),(100,1,2,0),(100,1,0,101)]:
            with self.assertRaises(ValueError):
                self.q.radio(100,stamp,snr,busy,gap)

    def test_socket_accepts_only_metrics(self):
        manager = sqm.Manager.__new__(sqm.Manager)
        manager.quality = type('Stub',(),dict(delivery=self.q))()
        now = int(sqm.time.time())
        self.assertTrue(manager.control(f'radio {now} -3.0 0 0')['ok'])
        self.assertEqual(self.q.report(now)['snr'],-3)
        self.assertEqual(self.q.report(now+13),{'state':'waiting'})
        with self.assertRaises(ValueError):
            manager.control(f'radio {now} 1 0 0 extra')
