"""Verifiche locali della CLI simulata, senza traffico della SIM."""
import asyncio
import sys
import unittest
from unittest.mock import patch
import speedtest_source as speed


class Samples(unittest.IsolatedAsyncioTestCase):
    def test_only_complete_manual_measurements(self):
        row=dict(timestamp='2026-01-02T00:00:00Z',sqm='active',download_mbps=80,upload_mbps=21,
                 download_latency_ms=60,upload_latency_ms=90,radio={'profile':'b3','cell':11},server={'id':22})
        t=speed.timestamp(row)
        self.assertGreater(t,0)
        with patch.object(speed,'_history',[row,dict(row,adaptive='b3'),dict(row,sqm='bypass'),
                                            dict(row,radio=None),dict(row,upload_latency_ms=None)]):
            self.assertEqual(speed.learn_rows(t+100),[['b3',t,80,21,75]])
            self.assertEqual(speed.learn_rows(t+604800),[])
        self.assertFalse(speed.same_radio(row['radio'],dict(profile='b3',cell=12)))

    def test_trial_stop_codes(self):
        q=dict(active=True,profile='b3',preferred='adaptive',call=False,remote=False,age=1)
        speed.guard_trial(q,'b3')
        for code,changes in [('phone',dict(call=True)),('phonecheck',dict(call=None)),
               ('visibility',dict(remote=None)),('relay',dict(remote=True,remote_reason='relay')),
               ('remote',dict(remote=True)),('sqm',dict(active=False)),('profile',dict(profile='multi')),
               ('policy',dict(preferred='b7')),('stale',dict(age=13)),('stale',dict(age=None))]:
            with self.assertRaises(speed.TrialStop) as caught:
                speed.guard_trial({**q,**changes},'b3')
            self.assertEqual(caught.exception.code,code)

    async def test_local_ssh_only_during_measurement(self):
        q=dict(ok=True,active=True,profile='b3',preferred='adaptive',call=False,
               remote=True,remote_reason='lan_ssh',age=1)
        with self.assertRaises(speed.TrialStop):
            speed.guard_trial(q,'b3')
        for changes in (dict(call=True),dict(call=None),dict(remote=None),dict(ok=False),
                        dict(remote_reason='interactive'),dict(remote_reason='relay'),
                        dict(active=False),dict(age=15),dict(profile='b7'),dict(preferred='off')):
            with self.assertRaises(speed.TrialStop):
                speed.guard_trial({**q,**changes},'b3',running=True)
        with patch.object(speed.sqm_client,'request',return_value=q), \
                patch.object(speed.Path,'read_text',return_value='0'):
            proc=await self.launch("""print('{"type":"result","download":{"bandwidth":5000000},"upload":{"bandwidth":250000}}')""")
            result=await speed._adaptive_result(proc,{},'b3')
            self.assertEqual(result['download_mbps'],40)

    async def test_stages(self):
        live = {}
        speed._event({"type":"testStart","server":{"name":"Vicino","ip":"hidden"}},live)
        self.assertNotIn("ip",live["server"])
        speed._event({"type":"ping","ping":{"latency":18.2,"jitter":1.5}},live)
        self.assertEqual(live["ping_ms"],18.2)
        for i in range(200):
            speed._event({"type":"download","download":{"bandwidth":25000000,"progress":.4,"latency":{"iqm":42}}},live)
        self.assertEqual(live["download_mbps"],200)
        self.assertEqual(live["download_latency_ms"],42)
        self.assertEqual(live["progress"],.4)
        self.assertEqual(len(live["download_samples"]),180)
        speed._event({"type":"upload","upload":{"bandwidth":1250000}},live)
        self.assertEqual(live["upload_mbps"],10)
        self.assertEqual(live["phase"],"upload")
        self.assertIsNone(live["progress"])
        self.assertEqual(live["download_mbps"],200)

    async def launch(self,source):
        return await asyncio.create_subprocess_exec(sys.executable,"-c",source,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)

    async def test_final(self):
        proc=await self.launch("""import sys
print("banner")
print('{"type":"download","download":{"bandwidth":750000}}')
print('{"type":"result","download":{"bandwidth":5000000},"upload":{"bandwidth":250000}}')
print('{"type":"log"}')
sys.stderr.write('x'*200000)
""")
        live={}
        r=await speed._collect(proc,live)
        self.assertEqual(live["download_mbps"],6)
        self.assertEqual(r["download_mbps"],40)
        self.assertEqual(r["upload_mbps"],2)
        self.assertNotIn("download_samples",r)

    async def test_incomplete(self):
        proc=await self.launch("""print('{"type":"download","download":{"bandwidth":2}}')""")
        with self.assertRaisesRegex(RuntimeError,'incompleto'):
            await speed._collect(proc,{})

    async def test_timeout(self):
        proc=await self.launch("import time; time.sleep(20)")
        with patch.object(speed,"SPEEDTEST_TIMEOUT",.1),self.assertRaisesRegex(RuntimeError,'scaduto'):
            await speed._collect(proc,{})
        self.assertIsNotNone(proc.returncode)

    async def test_adaptive_checks_reservation_and_server(self):
        q = dict(active=True, preferred='adaptive', profile='b3', call=False, remote=False,
                 quiet=True, age=2, adaptive=dict(phase='probe',at=int(speed.time.time())))
        status = dict(mode='active', verified_call=False, remote=False)
        async def sample(op):
            return q if op == 'quality' else status

        proc = await self.launch("""print('{"type":"result","download":{"bandwidth":6000000},"upload":{"bandwidth":2000000},"server":{"id":42}}')""")
        with patch.object(speed,'_task',None), patch.object(speed,'_state',{}), \
                patch.object(speed,'_history',[]), patch.object(speed,'_save_history'), \
                patch.object(speed.sqm_client,'request',side_effect=sample), \
                patch.object(speed.shutil,'which',return_value='speedtest'), \
                patch.object(speed.Path,'read_text',return_value='100'), \
                patch.object(asyncio,'create_subprocess_exec',return_value=proc) as command:
            for server in (0,-1,100000000,'42'):
                self.assertFalse((await speed.start(adaptive_server=server))['ok'])
            self.assertFalse((await speed.start(raw=True,adaptive_server=42))['ok'])
            q['remote']=True
            self.assertFalse((await speed.start(adaptive_server=42))['ok'])
            q['remote']=False
            command.assert_not_called()
            self.assertTrue((await speed.start(adaptive_server=42))['ok'])
            await speed._task
            self.assertIn('--server-id=42',command.call_args.args)
            row=speed.status()['result']
            self.assertEqual((row['adaptive'],row['sqm'],row['server']['id']),('b3','active',42))

    async def test_adaptive_stops_on_traffic_limit_or_call(self):
        for amount,message in ((350000000,'Limite'),(10,'interrotta')):
            proc=await self.launch("print('{}')")
            q=dict(active=True,profile='b7',preferred='adaptive',call=True,remote=False,age=1)
            with patch.object(speed.Path,'read_text',side_effect=['0','0',str(amount),'0']), \
                    patch.object(speed.sqm_client,'request',return_value=q), \
                    self.assertRaisesRegex(RuntimeError,message):
                await speed._adaptive_result(proc,{},'b7')
            self.assertIsNotNone(proc.returncode)

    async def test_duplicate(self):
        with patch.object(speed,"_task",asyncio.current_task()):
            result=await speed.start()
            self.assertFalse(result["ok"])
            self.assertIn("già",result["error"])
