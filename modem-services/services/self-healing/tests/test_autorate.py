"""Offline traffic replays. No interfaces, external probes or host actions."""
import os,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker'))
from unittest.mock import patch
import sqm as s
import line_quality as quality
def seq(i,series):
 reg=s.AutoRate(i,s.Adaptive())
 return [reg.update(t,*v) for t,v in enumerate(series)]
@patch.dict(os.environ, {'SQM_DELAY_MS':'25','SQM_HOLD_SECONDS':'2','SQM_RETAIN_PCT':'94'},clear=True)
class Tests(unittest.TestCase):
 def test_dominant(self):
  for i,traffic in enumerate(([180,2],[1,75])):
   self.assertIsNotNone(seq(i,[(traffic,130)]*3)[2])
   self.assertEqual(seq(1-i,[(traffic,130)]*4),[None]*4)
 def test_clear(self):
  for i in [0,1]:
   self.assertFalse(any(seq(i,[([130,50],10,True)]*6)))
 def test_spike(self):
  self.assertFalse(any(seq(0,[([100,2],n) for n in (10,200,7,90,None,31,9)])))
 def test_unlimited_above_max(self):
  self.assertGreater(seq(0,[([300,3],180)]*3)[-1],155)
  self.assertGreater(seq(1,[([3,120],160)]*3)[-1],85)
 def test_recovery(self):
  for i in (0,1):
   for end in ([([80,70],None)]*3,[([0,0],150)]*2,[([80,70],0)]*12):
    v=seq(i,[([80,70],60)]*6+end)
    self.assertIsNotNone(v[5])
    self.assertIsNone(v[-1])
 def test_separate(self):
  v=[([90,1],90)]*3+[([1,60],90)]*4
  self.assertIsNone(seq(0,v)[-1]);self.assertIsNotNone(seq(1,v)[-1])
 def test_hold(self):
  v=seq(0,[([100,1],30)]*3)
  self.assertEqual(v,[None,None,95])
 def test_idle_call(self):
  for i in [0,1]:
   self.assertFalse(any(seq(i,[([0,0],200,True)]*10)))
 def test_jump(self):
  x=s.AutoRate(0,s.Adaptive())
  for i in (0,1,2):x.update(i,[80,1],100)
  self.assertIsNone(x.update(10,[80,1],100))
 def test_guard(self):
  for i in [0,1]:
   self.assertGreaterEqual(min(x for x in seq(i,[([100,100],200)]*20) if x),94)
 def test_start_ramp(self):
  self.assertIsNone(seq(1,[([2,y],90) for y in (22,52,75)])[-1])
  self.assertGreaterEqual(seq(1,[([2,y],90) for y in (22,52,75,84)])[-1],79)
 def test_learned(self):
  from types import SimpleNamespace
  import time
  now=int(time.time())
  q=SimpleNamespace(profile='b7',rows={(now,'b7'):{'down':[150]*15+[400],'up':[75]*15},(now,'other'):{'down':[600]*20,'up':[300]*20}})
  for i,t in enumerate((150,75)):
   x=s.AutoRate(i,s.Adaptive())
   self.assertEqual(x.learned(q,now),t)
   self.assertEqual(x.learned(q,now+7200),0)
   for j in range(3):x.update(j,[60,30],140,False,q)
   self.assertEqual(x.rate,round(.94*t))
   for j in range(3,18):x.update(j,[60,30],140,False,q)
   self.assertLess(x.rate,round(.94*t))
 def test_modes(self):
  for key in ('SQM_UP_MODE','SQM_DOWN_MODE'):
   with patch.dict(os.environ,{key:'invalid'}):self.assertRaises(ValueError,s.Manager)
 def test_rules(self):
  self.assertEqual(len(set(s.priority_rules())),52)
  with patch.dict(os.environ,SQM_SSH_PORT='2222',SQM_RELAY_PORT='18084'):
   rules=list(s.priority_rules())
   self.assertEqual(len(rules),56)
   sessions=quality.session_filter()
   for port in (22,2222,5900,8443,18084):
    for side in ('sport','dport'):
     self.assertIn(f'{side} = :{port} ',sessions)
   self.assertNotIn('= :443 ',sessions)
   self.assertEqual(sum(r[3]==2222 for r in rules),4)
  with patch.dict(os.environ,SQM_RELAY_PORT='65536'):
   self.assertIsNone(quality.interactive())
 def test_voice_disabled(self):
  with patch.object(s.http.client,'HTTPConnection') as conn:
   self.assertIsNone(s.call_busy())
   conn.assert_not_called()
 def test_probes(self):
  policy=s.Adaptive()
  policy.update([0,0],[20,30])
  policy.update([1,60],[200,35])
  self.assertEqual(policy.excess,5)
  policy.update([1,60],[200,None])
  self.assertIsNone(policy.excess)
 def test_preserve_other_filters(self):
  with patch.object(s,'cmd',return_value='another filter'),patch.object(s.subprocess,'run') as run:
   s.prioritize('wwan0')
   run.assert_not_called()

class Downlink(unittest.TestCase):
 def test_does_not_ratchet_down_or_pin_forever(self):
  with patch.dict(os.environ, {'SQM_DELAY_MS':'25','SQM_HOLD_SECONDS':'2','SQM_RETAIN_PCT':'94'},clear=True):
   values=seq(0,[([160,1],90)]*4+[([140,1],120)]*32)
   self.assertEqual(values[2:32], [150]*30)
   self.assertEqual(values[32:], [None,None,None,132])


class CapacityDrop(unittest.TestCase):
 def setUp(self):
  env=patch.dict(os.environ, {'SQM_DELAY_MS':'25','SQM_HOLD_SECONDS':'2','SQM_RETAIN_PCT':'94'},clear=True)
  env.start()
  self.addCleanup(env.stop)
  self.reg=s.AutoRate(0,s.Adaptive())
  self.t=0
  self.assertEqual(self.feed([160]*3),150)

 def feed(self,speeds,delay=160,up=1,step=1):
  for speed in speeds:
   rate=self.reg.update(self.t,[speed,up],delay)
   self.t+=step
  return rate

 def test_recent_peak_once_then_release(self):
  self.assertEqual(self.feed([78,81,79]),150)
  self.assertEqual(self.feed([80]),76)
  self.assertTrue(self.reg.rebased)
  self.assertEqual(self.feed([50]*10),76)
  self.assertIsNone(self.feed([0,0]))
  self.assertFalse(self.reg.rebased)

 def test_no_downshift_on_acks_or_mixed_load(self):
  self.assertEqual(self.feed([87]*10,up=20),150)
  self.assertFalse(self.reg.rebased)
  self.assertIsNone(self.feed([2]*3,up=30))

 def test_no_downshift_on_ramp_mild_delay_or_own_cap(self):
  self.assertEqual(self.feed([40,65,58,77,105,87]),150)
  self.assertEqual(self.feed([70]*6,delay=75),150)
  self.assertEqual(self.feed([145]*7),150)
  self.assertFalse(self.reg.rebased)

 def test_missing_probe_breaks_streak(self):
  self.feed([78]*3)
  self.feed([78],delay=None)
  self.assertEqual(self.feed([78]*3),150)
  self.assertFalse(self.reg.rebased)
  self.assertIsNone(self.feed([78]*3,delay=None))

 def test_samples_must_span_three_seconds(self):
  self.assertEqual(self.feed([80]*9,step=.25),150)
  self.assertFalse(self.reg.rebased)

 def test_historical_peak_cannot_pin_the_cap(self):
  from types import SimpleNamespace
  q=SimpleNamespace(profile='b7',rows={(int(s.time.time()),'b7'):{'down':[160]*16}})
  x=s.AutoRate(0,s.Adaptive())
  rates=[x.update(t,[60,1],130,True,q) for t in range(13)]
  self.assertEqual(rates[2:6],[150]*4)
  self.assertEqual(rates[6:],[56]*7)
  self.assertTrue(x.rebased)

 def test_no_rebase_on_upload(self):
  x=s.AutoRate(1,s.Adaptive())
  for i,speed in enumerate([80]*3+[40]*8):
   x.update(i,[1,speed],190)
  self.assertFalse(x.rebased)

if __name__=='__main__':unittest.main()
