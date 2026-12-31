"""Offline fault injection. No sockets, host services or real credentials."""
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/x) for x in ('ops','ops/antivirus','crowdsec','services/modem-ui')]
import observe
import av
import restore_check
import supervisor as mon
import hub_update
import protection
import reliability


class Recovery(unittest.TestCase):
    def test_receipt_boundaries(self):
        start='2026-01-01T00:00:00+00:00'
        t=int(observe.datetime.fromisoformat(start).timestamp())
        with patch.object(observe, '_export', None), patch('builtins.print') as log:
            observe.export_phase({'state':'preparing','started_at':start}, t+20)
            observe.export_phase({'state':'preparing','started_at':start}, t+40)
            log.assert_not_called()
            observe.export_phase({'state':'running','phase':'untrusted','started_at':start}, t+50)
            observe.export_phase({'state':'success','completed_at':'2026-01-01T00:01:00Z'}, t+65)
            self.assertEqual(log.call_count, 2)
            self.assertNotIn('untrusted',str(log.call_args_list))
            self.assertEqual(log.call_args.args[3], 10)
            self.assertIsNone(observe._export)

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        self.file = self.path / 'monitor.json'
        self.now = 200000
        self.old = dict(hub=100, at=100)
        self.stack = Mock(cfg={'supervision':dict(confirmations=2,repair=False,hub_updates=True)},ntfy={'enabled':False})
        def stub(*_):
            return {'checks':{'api': True, 'routes': True, 'policy': True}, 'at':self.now}, {}
        for module, name, mock in [
            (mon,'publish',Mock()), (mon,'sample',Mock(side_effect=stub)),
            (mon.time,'time',lambda:self.now), (hub_update,'upgrade',Mock())]:
            p = patch.object(module, name, mock)
            p.start()
            self.addCleanup(p.stop)
        mon.save(self.file,self.old)

    def simulate(self, reason='temporary', restore='verified'):
        err = TimeoutError('no private detail') if reason=='temporary' else ValueError('private')
        err.hub_stage = 'index' if reason=='temporary' else 'validate'
        err.hub_restore = restore
        hub_update.upgrade.side_effect = err
        mon.main(self.stack,self.path,'supervise')
        return mon.load(self.file)

    def test_retry_budget(self):
        state=self.simulate()
        self.assertNotIn('private',self.file.read_text())
        self.assertEqual(state['failures']['hub'],1)
        for delta,count in [(800,1),(100,2),(3500,2),(100,3),(3600,3)]:
            self.now+=delta
            mon.main(self.stack,self.path,'supervise')
            self.assertEqual(hub_update.upgrade.call_count,count)
        self.assertNotIn('hub_retry',mon.load(self.file))

    def test_manual_success_visible_immediately(self):
        self.simulate()
        self.now+=120
        hub_update.upgrade.side_effect=None
        mon.main(self.stack,self.path,'update-hub')
        self.assertTrue(mon.publish.call_args.args[1]['checks']['hub'])
        self.now+=200
        mon.main(self.stack,self.path,'supervise')
        self.assertTrue(mon.publish.call_args.args[1]['checks']['hub'])
        self.assertEqual(hub_update.upgrade.call_count,2)

    def test_unsafe_rollback(self):
        self.assertTrue(self.simulate(restore='failed')['hub_hold'])
        self.now+=90000
        mon.main(self.stack,self.path,'supervise')
        self.assertEqual(hub_update.upgrade.call_count,1)

    def test_never_retry_invalid_rules(self):
        self.assertTrue(self.simulate('validation')['hub_hold'])

    def test_aborted_transaction(self):
        mon.save(self.file,dict(self.old,hub_running=True))
        mon.main(self.stack,self.path,'supervise')
        self.assertTrue(mon.load(self.file)['hub_hold'])
        hub_update.upgrade.assert_not_called()

    def test_private_status(self):
        f=self.path/'status.json'
        f.write_text(json.dumps(dict(checks={'api':True,'hub':False},sync={},at=self.now,
            hub=dict(stage='index',restore='leak',error='other',secret='leak',attempts=1))))
        status=protection.read(f)
        self.assertEqual(status['hub'],dict(stage='index',hold=False,attempts=1))

    def test_labels(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('create table samples(t,ok,rtt,dl,ul)')
            db.execute('create table context(t,voice)')
            for t, (dl,ul,call) in enumerate([(20,0,0),(0,5,0),(20,5,0),(20,5,1),(0,0,1)]):
                db.execute('insert into samples values (?,1,110,?,?)',(t,dl,ul))
                db.execute('insert into context values (?,?)',(t,call))
            rows=reliability.latency(db,0,10)
            self.assertEqual(rows['load']['slow'],3)
            for name in ['download','upload','both','call_load','call']:
                self.assertEqual(rows[name]['n'],1)

    def test_reap_skips_tracked_processes(self):
        with patch.object(av.os,'getpid',return_value=1),patch.object(Path,'read_text',return_value='2 3 4 5'),patch.object(av.os,'waitpid') as wait:
            av.reap_adopted([Mock(pid=2,returncode=None),Mock(pid=3,returncode=None)],Mock(pid=4,returncode=None))
            wait.assert_called_once_with(5,av.os.WNOHANG)

    def test_pressure(self):
        p=self.path
        (p/'meminfo').write_text('MemAvailable: 8192 kB\nSwapFree: 1024 kB\nSwapTotal: 4096 kB\n')
        (p/'vmstat').write_text('pswpin 10\npswpout 2\noom_kill 0\n')
        marker=p/'scan'
        marker.write_text(json.dumps(dict(result='running',attempt=self.now-300)))
        with patch.dict(observe.os.environ,{'PDM_SCAN_STATUS':str(marker)}),patch.object(observe,'_scan',{}),patch.object(observe,'_previous',None):
            a=observe.resources(self.now,p,p)
            self.assertEqual((a['swap_used'],a['scan_min']),(3,8))
            (p/'vmstat').write_text('pswpin 20\npswpout 300\noom_kill 1\n')
            b=observe.resources(self.now+30,p,p)
            self.assertEqual(b['scan_oom'],1)
            self.assertGreater(b['scan_io'],0)

    def test_real_copy_and_refusal(self):
        p=self.path/'example.db'
        with sqlite3.connect(p) as db:
            db.execute('CREATE TABLE sample(i)')
        db.close()
        before=p.read_bytes()
        self.now=int(p.stat().st_mtime)
        restore_check.verify(self.path,['example.db'],[])
        self.assertEqual(before,p.read_bytes())
        q=self.path/'alias.db'
        q.symlink_to(p)
        with self.assertRaises(ValueError):restore_check.verify(self.path,['alias.db'],[])
        p.write_bytes(b'broken')
        with self.assertRaises(sqlite3.DatabaseError):restore_check.verify(self.path,['example.db'],[])
