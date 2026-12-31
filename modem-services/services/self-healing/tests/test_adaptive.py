"""Radio and CLI are simulated. No real device, sockets or network required."""
import json
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

docker = Path(__file__).resolve().parents[1]/'docker'
sys.path[:0] = [str(docker),str(docker/'scripts')]
import adaptive as a
import line_quality as quality


def metric(dl,ul,rtt):
    return dict(rate=dl,upload=ul,rtt=rtt)


def result(profile,start,dl=90,ul=30,delay=150,server=13):
    return dict(started_at=start,status='done',result=dict(
        adaptive=profile,sqm='active',download_mbps=dl,upload_mbps=ul,
        download_latency_ms=delay,upload_latency_ms=delay,server=dict(id=server)))


class Profiles(unittest.TestCase):
    def setUp(self):
        self.now=1798739200
        self.s={}
        self.profiles={}
        self.q=dict(ok=True,active=True,enabled=True,storage=True,call=False,remote=False,
                    quiet=True,preferred='adaptive',ddns='sync',age=2,session=dict(busy=False),
                    comparison=dict(profiles=self.profiles),changed=self.now-3600)
        self.tests=[]
        self.data={}
        self.mode='pair'

    def panel(self,server=None):
        if server is None:
            return self.data
        self.tests.append(server)
        return {'ok':True}

    def tick(self,p,dt=240,**changes):
        self.now+=dt
        self.q.update(profile=p,observed=self.now)
        return a.step(self.s,{**self.q,**changes},p,self.now,self.mode,self.panel)

    def start_pair(self):
        self.assertIsNone(self.tick('b7'))
        self.data=result('b7',self.now)
        self.assertEqual(self.tick('b7'),'multi')
        self.assertIsNone(self.tick('multi'))
        self.assertEqual(self.tests,[0,13])

    def test_scoring_and_strict_threshold(self):
        points=quality.score(dict(b3=metric(100,50,100),b7=metric(50,25,200)))
        self.assertEqual(points,dict(b3=100,b7=50))
        self.assertIsNone(quality.better(dict(b3=92,b7=80),'b7'))
        self.assertEqual(quality.better(dict(b3=92.01,b7=80),'b7'),'b3')
        self.assertFalse(quality.score(dict(b3=metric(0,40,120),b7=metric(50,30,30))))
        self.assertFalse(quality.score(dict(b3=metric(35,40,120))))

    def test_same_hour_separate_days(self):
        rows={}
        now=int(time.time())//3600*3600
        for day in (1,2,8):
            for p,rate,up in [('b7',60,25),('multi',120,55),('b3',140,2)]:
                row={k:{} for k in quality.METRICS}
                for k,v in zip(('down','up','dl','ul'),(rate,up,100,60)):
                    for _ in range(29 if k=='up' and p=='b3' else 30):
                        quality.add(row[k],v)
                rows[now-day*86400,p]=row
        c=quality.adaptive_history(rows,now,'b7')
        self.assertEqual(c['suggested'],'multi')
        self.assertEqual(c['days'],dict(b7=2,multi=2,b3=0))
        self.assertFalse(quality.adaptive_history(rows,now+3600,'b7')['profiles'])
        rows[now-86400,'b7']['partial']=True
        self.assertIsNone(quality.adaptive_history(rows,now,'b7')['suggested'])

    def test_veto(self):
        for k,v in [('call',True),('remote',True),('remote',None),('quiet',False),
                    ('session',{}),('session',dict(busy=True)),('storage',False),
                    ('active',False),('age',20),('ddns','pending'),('enabled',False),
                    ('preferred','prefer_b7_n78'),('observed',self.now-500)]:
            self.assertIsNone(self.tick('b7',**{k:v}))
        self.assertFalse(self.s or self.tests)
        self.assertIsNone(self.tick('other'))
        self.assertIsNone(self.tick('auto'))

    def test_probe_pass_and_budget(self):
        self.start_pair()
        self.data=result('multi',self.now,150,60,90)
        self.assertIsNone(self.tick('multi'))
        self.assertEqual(self.s['why'],'kept')
        self.assertGreater(self.s['points']['multi'],self.s['points']['b7']*1.15)
        self.s=json.loads(json.dumps(self.s))
        self.assertIsNone(self.tick('multi',dt=80000))
        self.assertEqual(self.tests,[0,13])

    def test_probe_loss_rollback_and_cooldown(self):
        self.start_pair()
        self.data=result('multi',self.now,50,20,280)
        self.assertIsNone(self.tick('multi',call=True))
        self.assertEqual(self.tick('multi'),'b7')
        self.assertIsNone(self.tick('b7'))
        self.assertEqual(self.s['why'],'restored')
        self.tick('b7',dt=86401)
        self.assertEqual(self.s['target'],'b3')

    def test_wrong_server_or_incomplete_rollback(self):
        self.start_pair()
        self.data=result('multi',self.now,500,500,20,server=24)
        self.assertEqual(self.tick('multi'),'b7')
        self.assertFalse(a.result({},self.now,'b7'))
        self.assertFalse(a.result(self.data,self.now,'b7'))
        self.assertFalse(a.result(result('b7',self.now,0),self.now,'b7'))

    def test_unavailable_never_switches(self):
        self.tick('b7')
        self.assertIsNone(self.tick('b7'))
        self.assertEqual(self.s['why'],'incomplete')
        self.tick('b7',dt=4800)
        self.assertEqual(self.tests,[0])

    def test_opt_out_and_active_only(self):
        self.mode='off'
        self.tick('b7')
        self.assertFalse(self.tests)
        self.mode='active'
        self.tick('b7')
        self.data=result('b7',self.now)
        self.assertIsNone(self.tick('b7'))
        self.assertEqual(self.s['why'],'sampled')
        self.assertEqual(self.tests,[0])

    def test_passive_fallback(self):
        self.mode='off'
        self.profiles.update(b7=metric(60,20,140),b3=metric(110,40,130))
        self.q['comparison']['suggested']='b3'
        self.assertEqual(self.tick('b7'),'b3')
        self.assertIsNone(self.tick('b3'))
        self.assertEqual(self.tick('b3',dt=301,recent=metric(50,12,120)),'b7')
        self.assertFalse(self.tests)

    def test_comparison_view_keeps_numeric_band_names_only_for_known_profiles(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            state=dict(v=1,previous='b7',target='b3',points={'b7':50,'b3':87,'other':90})
            quality.write(root/quality.ADAPTIVE_STATE,state)
            self.assertEqual(quality.decision_view(root),
                             dict(previous='b7',target='b3',points={'b7':50,'b3':87}))
            state.update(previous='unknown',target='multi')
            quality.write(root/quality.ADAPTIVE_STATE,state)
            view=quality.decision_view(root)
            self.assertNotIn('previous',view)
            self.assertEqual(view['target'],'multi')

    def test_invalid_state(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/quality.ADAPTIVE_STATE).write_text('[')
            self.assertEqual(quality.decision_view(root)['phase'],'invalid')
            self.s=quality.decision(root)
            self.assertIsNone(self.tick('b7'))
            self.assertFalse(self.tests)

    def test_state_machine_under_real_cli(self):
        with TemporaryDirectory() as tmp, patch.object(a,'ROOT',Path(tmp)), \
                patch.object(a,'quality',return_value=self.q), patch.object(a.time,'time',return_value=self.now), \
                patch.object(a,'panel',side_effect=AssertionError):
            self.q.update(profile='b3',observed=self.now)
            self.profiles.update(b3=metric(70,20,160),multi=metric(100,40,100))
            self.q['comparison']['suggested']='multi'
            with patch('builtins.print') as output:
                a.run('b3')
                output.assert_called_once_with('b7','adaptive')
            self.q['profile']='b7'
            with patch('builtins.print') as output:
                a.run('b7')
                output.assert_called_once_with('multi','adaptive')


if __name__ == '__main__':
    unittest.main()
