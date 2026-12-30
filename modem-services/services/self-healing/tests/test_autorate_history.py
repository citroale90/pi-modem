"""Replay the upload failure using the format actually written by Quality."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker'))
import line_quality as quality
import sqm


class AutorateHistory(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.now = 1800000000
        self.row = dict(p='b7', t=self.now, **{k:{} for k in quality.METRICS})
        self.q = quality.Quality(self.root)
        self.q.profile = 'b7'
        self.q.rows[self.now,'b7'] = self.row

    def feed(self, values, key='up'):
        for value in values:
            quality.add(self.row[key],value)

    def learned(self, direction=1):
        return sqm.AutoRate(direction,sqm.Adaptive()).learned(self.q,self.now)

    def test_old_crash_on_third_sample_in_both_directions(self):
        for key in ('down','up'):
            self.feed(range(2,32),key)
            self.assertGreater(len(self.row[key]),12)
        (self.root/'quality-v2.json').write_text(json.dumps([self.row]))
        self.q = quality.Quality(self.root)
        self.q.profile = 'b7'
        for i,traffic in enumerate(([100.,1.],[1.,50.])):
            self.assertAlmostEqual(self.learned(i),30.,delta=.35)
            with patch.object(sqm.time,'time',return_value=self.now):
                for call in (False,True):
                    reg = sqm.AutoRate(i,sqm.Adaptive())
                    for sec in range(3):
                        rate = reg.update(sec,traffic,135,call,self.q)
                    self.assertGreater(rate,0)
                    self.assertLess(rate,traffic[i])

    def test_weight_and_count_are_not_bin_count(self):
        self.feed([24.]*11)
        self.assertEqual(self.learned(),0)
        self.feed([110.])
        self.assertAlmostEqual(self.learned(),24.,delta=.26)
        self.assertGreater(quality.summary(self.row['up'])['p95'],100)
        self.feed([24.]*400+[72.]*10)
        self.assertAlmostEqual(self.learned(),24.,delta=.26)

    def test_profile_age_partial_and_sparse(self):
        self.feed([38.]*15)
        self.assertEqual(self.learned(0),0)
        self.q.profile='b3'
        self.assertEqual(self.learned(),0)
        self.q.profile='b7'
        self.row['partial']=True
        self.assertEqual(self.learned(),0)
        self.row['partial']=False
        reg=sqm.AutoRate(1,sqm.Adaptive())
        self.assertGreater(reg.learned(self.q,self.now+7199),0)
        self.assertEqual(reg.learned(self.q,self.now+7200),0)
        self.assertEqual(reg.learned(self.q,self.now-1),0)

    def test_invalid_file_ignored(self):
        self.row['up']={'3':1,'n':12,'max':40.}
        (self.root/'quality-v2.json').write_text(json.dumps([self.row]))
        self.q=quality.Quality(self.root)
        self.q.profile='b7'
        self.assertEqual(self.learned(),0)
