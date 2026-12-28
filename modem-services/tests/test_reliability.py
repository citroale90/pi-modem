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

    def test_outage_and_missing_samples(self):
        for i,up in enumerate([1,0,0,1,None,0,1,0,0,None,1]):
            self.add(self.t+i*30,up)
        d=ui.report(1,self.t+300)
        self.assertEqual((d['count'],d['mttr']),(2,60))
        self.assertAlmostEqual(d['availability'],400/9)
        self.assertEqual(d['radio'][0]['layers'],3)
        self.assertIsNone(d['events'][0]['end'])
        self.assertLess(d['coverage'],1)
        self.assertEqual(ui.incidents([(10,0),(210,0),(240,1)]),[])
        with self.assertRaises(ValueError):
            ui.report(365,self.t)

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
