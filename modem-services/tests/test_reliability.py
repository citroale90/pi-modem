from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


def load(path):
    spec=importlib.util.spec_from_file_location('subject',ROOT/path)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


ui=load('services/modem-ui/reliability.py')
svc=load('services/self-healing/docker/scripts/service_observe.py')
ops=load('ops/update.py')
lan=load('services/eth-server/router.py')
host=load('ops/observe.py')


class Samples(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for obj,key in [(ui,'REPORT'),(svc,'ROOT'),(ops,'STATE')]:
            stack.enter_context(patch.object(obj,key,self.root))
        stack.enter_context(patch.object(ui,'DB',self.root/'data.db'))
        self.t=1800000000

    def add(self,t,up):
        sq=dict(trace=[[t,45,2,None,None,9,'dl',27]],mode='active',
                ping=[None,27 if up else None]) if up is not None else {}
        ui.store(ui.sample(t,sq,{'nr_rsrp':-90,'nr_snr':12},
                 {'ts':t,'blocks':[3,20,40,0]},dict(profile='b7',age=2,active=True)))

    def test_antenna_profiles_and_timeline(self):
        for i in range(20):
            t=self.t+i*30
            bad=i>=10
            detail=(t,int(not bad),'pending' if bad else 'sync',int(not bad),t,
                    'multi',321,630000,80,2 if bad else 3,-85,-87,-99 if bad else -86,-85)
            sq=dict(mode='active',ping=[23,26],trace=[[t,80,2,None,None,9,'dl',23]],verified_call=False)
            ui.store(ui.sample(t,sq,{'nr_rsrp':-90,'nr_snr':12},None,dict(profile='multi',age=2,active=True)),
                     sq,dict(ts=t),(321,3,'B3',1500,None,None,None,630000),detail=detail)
        gap=self.t+300
        (self.root/'link-events.json').write_text(json.dumps(dict(gaps=[[gap,gap+22]],changes=[gap+26])))
        data=ui.report(1,self.t+601)
        item=data['receivers'][0]
        self.assertEqual((item['weak'],item['delta'],item['spread']),([2],[0,0,-13,0],14))
        self.assertEqual((item['layers'],item['prior_layers']),(2,3))
        self.assertEqual(data['mttr'],22)
        steps=data['timeline'][0]['sequence']
        self.assertEqual(steps,sorted(steps))
        self.assertTrue({'ipv4','ip','address','restored','no_nr','pending','no_routes'}<=set(x[1] for x in steps))
        old=[{'sqm':'active'},{'sqm':'bypass'}]
        ui.recover_tests(old,lambda _:gap)
        self.assertNotIn('radio',old[0])
        ui.recover_tests(old,lambda _:self.t+120)
        self.assertEqual(old[0]['radio']['profile'],'multi')
        self.assertNotIn('radio',old[1])
        new=[{'sqm':'active'}]
        ui.recover_tests(new,lambda _:self.t+30)
        self.assertNotIn('radio',new[0])

    def test_missing_rx_not_inferred(self):
        with ui.sqlite3.connect(self.root/'data.db') as db:
            for i in range(10):
                ui.save_detail(db,(self.t+i,1,'sync',1,self.t,'b7',4,630000,42,None,-86,None,-86,-86))
            result=ui.receivers(db,self.t,self.t+10)[0]
            self.assertEqual(result['weak'],[])
            self.assertEqual(result['complete'],0)
            self.assertIsNone(result['rx'][1])
            self.assertIsNone(result['layers'])

    def test_outage_and_missing_samples(self):
        for i,up in enumerate([1,0,0,1,None,0,1,0,0,None,1]):
            self.add(self.t+i*30,up)
        d=ui.report(1,self.t+300)
        self.assertEqual((d['count'],d['mttr']),(2,60))
        # 90 s observed up, 120 s confirmed down. The isolated miss is inconclusive.
        self.assertEqual((d['observed_seconds'],d['down_seconds']),(210,120))
        self.assertAlmostEqual(d['availability'],100*90/210)
        self.assertEqual(d['radio'][0]['layers'],3)
        self.assertIsNone(d['events'][0]['end'])
        self.assertLess(d['coverage'],1)
        self.assertEqual(ui.incidents([(10,0),(210,0),(240,1)]),[])
        with self.assertRaises(ValueError):
            ui.report(365,self.t)

    def test_mobile_ipv4_and_probe_gaps_coincide(self):
        for i in range(10):
            self.add(self.t+i*30,None if i in (2,3) else 0 if i in (4,5) else 1)
        a,b = self.t+44.25,self.t+175.01
        (self.root/'link-events.json').write_text(json.dumps(dict(gaps=[[a,b]],changes=[b+29])))
        (self.root/'mobile-outages.json').write_text(json.dumps([dict(start=a+2,end=b+1)]))
        d = ui.report(1,self.t+300)
        self.assertEqual((d['count'],d['completed'],d['mttr']),(1,1,130.76))
        self.assertEqual(d['timeline'][0]['change'],b+29)
        self.assertEqual(d['timeline'][0]['sources'],['ipv4','mobile','probe'])
        self.assertEqual(d['down_seconds'],130.76)
        self.assertEqual(d['observed_seconds'],295.01)
        self.assertAlmostEqual(d['availability'],100*164.25/295.01,places=5)

    def test_no_sqm_during_detach(self):
        for i in range(7):
            self.add(self.t+i*30,1 if i in (0,5,6) else None)
        a,b = self.t+18,self.t+149
        (self.root/'link-events.json').write_text(json.dumps(dict(gaps=[[a,b]])))
        d=ui.report(1,self.t+210)
        self.assertEqual((d['count'],d['mttr'],d['down_seconds']),(1,131,131))
        self.assertEqual(d['observed_seconds'],209)
        self.assertAlmostEqual(d['availability'],100*78/209)

    def test_lan_and_change_are_not_outages(self):
        self.add(self.t,1)
        pair=[self.t+4,self.t+8]
        (self.root/'link-events.json').write_text(json.dumps(dict(ethernet=[pair],changes=[self.t+7])))
        (self.root/'reliability-history.json').write_text(json.dumps(dict(ethernet=[pair])))
        d=ui.report(1,self.t+30)
        self.assertEqual(d['availability'],100)
        self.assertEqual([e['kind'] for e in d['timeline']],['change','ethernet'])
        self.assertFalse(d['events'])
        self.assertIsNone(d['mttr'])
        self.assertEqual(d['count'],0)

    def test_clipped_active_and_distinct_gaps(self):
        a=self.t-ui.DAY
        gaps=[[a-15,a+5],[a+10,a+12],[a+50,a+52]]
        (self.root/'link-events.json').write_text(json.dumps(dict(gaps=gaps)))
        (self.root/'mobile-outages.json').write_text(json.dumps([dict(start=a+11,end=a+53)]))
        d=ui.report(1,self.t,dict(active=True,pending=self.t-8,lan_pending=self.t-4))
        self.assertEqual((d['count'],d['completed'],d['mttr']),(4,2,2))
        self.assertEqual(d['down_seconds'],17)
        self.assertEqual(d['bins'][0]['n'],9)
        self.assertEqual(d['bins'][-1]['n'],8)
        self.assertIsNone(d['events'][0]['end'])
        self.assertEqual(d['timeline'][0]['kind'],'ethernet')

    def test_mobile_only_and_unverified_restoration(self):
        (self.root/'mobile-outages.json').write_text(json.dumps([
            dict(start=self.t-200,end=self.t-190),dict(start=self.t-60,end=self.t-10,gap=True)]))
        d=ui.report(1,self.t)
        self.assertEqual((d['count'],d['completed'],d['mttr']),(2,1,10))
        self.assertTrue(d['events'][0]['partial'])
        self.assertIsNone(d['events'][0]['end'])

    def test_malformed_and_duplicate_records(self):
        (self.root/'link-events.json').write_text(json.dumps(dict(changes=[True,'hidden',self.t+2],
                  gaps=[[0,self.t],[self.t,self.t-10],{},[self.t-100,self.t-60]])))
        (self.root/'mobile-outages.json').write_text('{')
        svc.write('checks.json',dict(t=self.t,events=[dict(t=self.t-8,result='verified',service='termix')]))
        requests=[dict(t=self.t-10,service='termix'),dict(t=self.t-20,service='hidden')]
        (self.root/'reliability-history.json').write_text(json.dumps(dict(repairs=requests)))
        d=ui.report(1,self.t)
        self.assertEqual([e.get('result') for e in d['timeline']],['verified','unverified',None])
        self.assertNotIn('hidden',json.dumps(d))

    def test_import_only_paired_carrier_and_actual_requests(self):
        importer=load('ops/import_events.py')
        lines=['2025-01-01T00:00:0%d+00:00 host kernel: %s'%(i,text) for i,text in enumerate([
               'eth2: carrier on','eth2: carrier off','Linux version ...','eth2: carrier on',
               'eth2: carrier off','eth2: carrier off','eth1: carrier on','eth2: carrier on'])]
        pairs=importer.ethernet(lines,'eth2',1,self.t)
        self.assertEqual([b-a for a,b in pairs],[3])
        entries=importer.repairs(['[01/01/2025 00:00:01] [orchestrator] [WARN] [L2] Restart termix',
                '[01/01/2025 00:00:02] [orchestrator] [ERROR] [L2] Restart termix fallito',
                '[01/01/2025 00:00:04] [orchestrator] [WARN] [L2] Restart secret-service'],1,self.t)
        self.assertEqual([e['result'] for e in entries],['failed','unverified'])
        self.assertNotIn('secret',json.dumps(entries))

    def test_empty_stale_and_retention(self):
        self.assertIsNone(ui.report(1,self.t)['availability'])
        self.add(self.t-31*ui.DAY,True)
        stale=dict(mode='active',trace=[[self.t-100,1,1,2,2,2,1]],ping=[None,None])
        ui.store(ui.sample(self.t,stale,{},None,{}))
        self.assertIsNone(ui.report(30,self.t)['availability'])
        with ui.closing(ui.sqlite3.connect(ui.DB)) as db:
            self.assertEqual(db.execute('select count(*) from samples').fetchone()[0],1)

    def test_whitelist_and_expiry(self):
        p=self.root/'host.json'
        p.write_text(json.dumps(dict(t=self.t,power={'current':5000,'path':'hidden'},
          duo=dict(age=8,router='armed',modem='disabled',payload='hidden'))))
        d=ui.report(1,self.t)
        self.assertNotIn('hidden',json.dumps(d))
        self.assertEqual(d['duo']['modem'],'disabled')
        self.assertFalse(ui.telemetry(self.t+100)['duo'])
        p.write_text('{')
        self.assertFalse(ui.telemetry(self.t)['power'])

    def test_service_quorum_and_recheck(self):
        with patch.object(svc,'probes',return_value=[('termix',False)]):
            for expected in ('checking','checking','failed'):
                svc.main([])
                self.assertEqual(svc.read('checks.json')['checks']['termix']['state'],expected)
        svc.main(['termix','pending'])
        with patch.object(svc,'probes',return_value=[]), patch.object(svc,'outcome',return_value='verified'), \
                patch.object(svc.time,'time',return_value=svc.time.time()+90):
            svc.main([])
            self.assertEqual(svc.read('checks.json')['events'][0]['result'],'verified')

    def test_rollback_and_failure(self):
        calls=[]
        def fail():
            raise ValueError()
        for restore,out in ((lambda:calls.append(1),'rollback'),(fail,'rollback_failed')):
            with self.assertRaises(RuntimeError):
                ops.transaction('modem-ui',fail,restore)
            self.assertEqual(svc.read('updates.json')['events'][-1]['result'],out)
        self.assertEqual(calls,[1])
        with self.assertRaises(RuntimeError):
            ops.plan({},'database',{})

    def test_dns_explicit_only(self):
        args=('lan0','wan0','192.0.2.1/24','192.0.2.2')
        self.assertIn('--port=0',lan.plan(*args)[1])
        cmd=lan.plan(*args,'panel.example.org')[1]
        self.assertIn('--host-record=panel.example.org,192.0.2.1',cmd)
        self.assertIn('--interface=lan0',cmd)
        for hostname in ('bad,name','*.example.org','a..b'):
            with self.assertRaises(ValueError):
                lan.plan(*args,hostname)

    def test_partial_and_discontinuous_samples(self):
        for i in [0,1,7,30]:
            self.add(self.t+i*30,False)
        d=ui.report(1,self.t+900)
        self.assertEqual(d['count'],1)
        self.assertIsNone(d['mttr'])
        self.assertEqual(d['availability'],0)

    def test_probe_timeout_never_confirms_recovery(self):
        with patch.object(svc.subprocess,'check_output',side_effect=svc.subprocess.TimeoutExpired('inspect',1)):
            self.assertEqual(svc.outcome('termix'),'unverified')
        with patch.object(svc.subprocess,'check_output',return_value=b'{"Running":true}'):
            self.assertEqual(svc.outcome('termix'),'unverified')
        with patch.object(svc.subprocess,'check_output',return_value=b'{"Running":false}'):
            self.assertEqual(svc.outcome('termix'),'failed')

    def test_witness_command_and_boot(self):
        with patch.object(host,'HERE',self.root):
            (self.root/'local/duo').mkdir(parents=True)
            (self.root/'local/duo/config').touch()
            with patch.object(host.time,'time',return_value=self.t), patch.object(host.subprocess,'check_output') as call:
                call.return_value=json.dumps(dict(router='armed',modem='disabled',at=self.t-100))
                self.assertEqual(host.duo(),{})
                call.return_value=json.dumps(dict(router='armed',modem='disabled',at=self.t-10,extra='hidden'))
                self.assertEqual(host.duo(),dict(router='armed',modem='disabled',age=10,locked=False))
                argv=call.call_args.args[0]
                self.assertIn('ClearAllForwardings=yes',argv)
                self.assertIn('StrictHostKeyChecking=yes',argv)
                self.assertEqual(argv[-2:],['witness','status'])
