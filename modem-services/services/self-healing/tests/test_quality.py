import os,tempfile,unittest,time,sys,json,importlib.util,ipaddress
from pathlib import Path
from unittest.mock import patch
src=Path(__file__).resolve().parents[1]/'docker'
sys.path.insert(0,str(src))
import line_quality as q
import sqm
spec=importlib.util.spec_from_file_location('ddns',src/'scripts/ddns-status.py')
ddns=importlib.util.module_from_spec(spec);spec.loader.exec_module(ddns)

class TestQuality(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.path=Path(self.tmp.name)
    self.policy=sqm.Adaptive()
    self.obj=q.Quality(self.path)
    # Keep the simulated session away from an hourly rollover.
    self.t=int(time.time())//3600*3600+60
    self.start=time.monotonic()+self.policy.hold
    self.sec=0

 def feed(self,n,down=110,up=1,delay=100,call=False,remote=False,profile='b7',sync='sync'):
    for _ in range(n):
        self.sec+=1;stamp=self.t+self.sec
        (self.path/'radio-status.v1').write_text(f'{stamp} {profile} prefer_b7_n78 {self.t} avvio {sync}')
        self.obj.observe(stamp,self.start+self.sec,[down,up],[30+delay,28+delay],delay,self.policy,call,remote,True)
 def test_steady(self):
    self.feed(100,delay=1)
    self.assertIsNone(self.obj.limit)
    self.feed(1)
    self.assertIsNone(self.obj.limit)
    self.feed(1)
    self.assertTrue(20<=self.obj.limit<110)
    self.feed(40,delay=2)
    self.assertIsNone(self.obj.limit)
 def test_upload_and_mixed(self):
    self.feed(15,down=1,up=100)
    self.feed(15,down=100,up=70)
    self.assertIsNone(self.obj.limit)
    self.assertEqual(len(next(iter(self.obj.rows.values()))['dl']),0)
 def test_delay_trigger(self):
    self.feed(10,delay=25)
    self.assertIsNone(self.obj.limit)
    self.feed(10,delay=25,remote=True)
    self.assertIsNotNone(self.obj.limit)
 def test_session(self):
    self.feed(4)
    self.assertIsNotNone(self.obj.limit)
    self.obj.session()
    self.assertIsNone(self.obj.limit)
    self.assertFalse(self.obj.hot)
 def test_degrade(self):
    self.feed(880)
    self.assertFalse(self.obj.suspect)
    self.feed(50)
    self.assertTrue(self.obj.suspect)
    self.assertFalse(self.obj.report(self.sec+self.t,self.start+self.sec)['quiet'])
    self.feed(33,down=.1,delay=1)
    self.assertTrue(self.obj.report(self.sec+self.t,self.start+self.sec)['quiet'])
    self.assertTrue(self.obj.suspect)
    self.feed(1,sync='pending')
    self.assertFalse(self.obj.suspect)
    self.feed(40,call=True)
    self.assertFalse(self.obj.hot)
 def test_separate(self):
    self.feed(120)
    self.feed(15,profile='multi')
    self.assertEqual(len(self.obj.hot),15)
    self.assertEqual({k[1] for k in self.obj.rows},{'multi','b7'})
 def test_history(self):
    self.feed(30)
    key=next(iter(self.obj.rows))
    row=self.obj.rows.pop(key)
    row['t']-=86400
    self.obj.rows[row['t'],'b7']=row
    self.assertEqual(self.obj.baseline(self.t),110)
    self.obj.last_save=0
    self.feed(1)
    self.assertEqual(q.Quality(self.path).rows,self.obj.rows)
    self.assertLess(len(json.dumps(self.obj.report(self.t+31,self.start+31))),32768)
 def test_ddns(self):
    x=[dict(owner=k,ips=[dict(ip='192.0.2.31',time='2026-12-26T19:46:03+01:00')]) for k in ('@','mail')]
    ip=ipaddress.ip_address('192.0.2.31')
    self.assertEqual(ddns.check(x,ip,('@','mail')),'sync')
    self.assertEqual(ddns.check(x,ipaddress.ip_address('1.1.1.1')),'pending')
    self.assertEqual(ddns.check(x,ip,('gateway',)),'unknown')
    self.assertEqual(ddns.check(x+x,ip),'unknown')
    self.assertEqual(ddns.check(x,ip,('',)),'unknown')
    x[1]['ips'][0]['ip']='192.0.2.32'
    self.assertEqual(ddns.check(x,ip),'sync')
    self.assertEqual(ddns.check(x,ip,('@','mail')),'pending')
 def test_upload(self):
    with patch.object(sqm,'cmd') as cmd:
        sqm.cake('wwan0','51',None,False)
        args=cmd.call_args.args
        self.assertIn('unlimited',args)
        self.assertIn('diffserv4',args)
        self.assertNotIn('bandwidth',args)
if __name__=='__main__':unittest.main()
