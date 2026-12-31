"""Simulazioni senza radio, socket Podman, chiamate o richieste di rete."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, AsyncMock, Mock
import main
import modem_service
from link_events import LinkEvents


class Actions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def replace(obj, name, value):
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
            return value
        self.phone = replace(main, 'phone_busy', Mock(return_value=False))
        self.speed = replace(main.speedtest_source, 'status', Mock(return_value={'running':False}))
        self.start = replace(main.speedtest_source,'start',AsyncMock(return_value={'ok':True}))
        replace(modem_service,'DEFAULT_APN','test.example')
        self.s = replace(main,'service',modem_service.ModemService())
        replace(self.s,'ensure_modem',AsyncMock(return_value=True))
        replace(modem_service.mm,'get_status',AsyncMock(return_value={'state':'connected'}))
        # Abort before any real command or recovery loop.
        self.reset = replace(modem_service.mm,'action_reset',AsyncMock(side_effect=modem_service.mm.MmcliError('mock')))
        self.connect = replace(modem_service.mm,'action_reconnect',AsyncMock(side_effect=modem_service.mm.MmcliError('mock')))
        self.confirm = main.ActionOptions(confirm_unavailable=True)
        self.both = (main.api_reconnect,main.api_reset)

    async def test_call_never_override(self):
        self.phone.return_value=True
        for op in self.both:
            for opts in (None,self.confirm):
                self.assertEqual((await op(opts)).status_code,409)
        self.reset.assert_not_awaited()
        self.connect.assert_not_awaited()

    async def test_speed_never_override(self):
        self.speed.return_value={'running':True}
        for op in self.both:
            self.assertEqual((await op(self.confirm)).status_code,409)
        self.phone.assert_not_called()
        self.reset.assert_not_awaited()
        self.connect.assert_not_awaited()

    async def test_phone_unavailable(self):
        for error in (TimeoutError(),ValueError(),OSError(),main.HTTPClientError()):
            self.phone.side_effect=error
            for op in self.both:
                result=await op()
                self.assertEqual(result.status_code,412)
                self.assertTrue(json.loads(result.body)['confirm_unavailable'])
        self.reset.assert_not_awaited()
        self.connect.assert_not_awaited()

    async def test_voluntary_recovery(self):
        self.phone.return_value=None
        for op in self.both:
            self.assertEqual((await op()).status_code,412)
            self.assertEqual((await op(self.confirm))['error'],'mock')
        self.reset.assert_awaited_once()
        self.connect.assert_awaited_once()

    async def test_call_during_preparation(self):
        for op in self.both:
            self.phone.side_effect=[False,True]
            self.assertEqual((await op(self.confirm)).status_code,409)
            self.assertIsNone(self.s.action_in_progress)
        self.reset.assert_not_awaited()
        self.connect.assert_not_awaited()

    async def test_never_queue(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        async def hold():
            entered.set()
            await release.wait()
            return True
        self.s.ensure_modem=hold
        pending=asyncio.create_task(main.api_reset())
        await asyncio.wait_for(entered.wait(),2)
        try:
            self.assertEqual((await main.api_reconnect()).status_code,409)
            self.assertEqual((await main.api_speedtest_start()).status_code,409)
        finally:
            release.set()
            await pending
        self.start.assert_not_awaited()
        self.connect.assert_not_awaited()
        self.reset.assert_awaited_once()
        self.assertEqual((await main.api_speedtest_start()).status_code,202)

    async def test_idle_access(self):
        for op in self.both:
            self.assertEqual((await op())['error'],'mock')
        self.reset.assert_awaited_once()
        self.connect.assert_awaited_once()

    async def test_health(self):
        task=Mock()
        task.done.return_value=False
        with patch.object(main,'poll_task',task), patch.object(main,'poll_beat',time.monotonic()):
            self.s.last_snapshot={'status':None,'errors':['offline']}
            r=await main.healthz()
            self.assertEqual(r.status_code,200)
            self.assertTrue(json.loads(r.body)['poller'])
            main.poll_beat-=10000
            self.assertEqual((await main.healthz()).status_code,503)
            main.poll_beat=time.monotonic()
            task.done.return_value=True
            self.assertEqual((await main.healthz()).status_code,503)
            main.poll_task=None
            self.assertEqual((await main.healthz()).status_code,503)


class LineStatus(unittest.TestCase):
    def test_phone_states(self):
        now=time.time()
        base=dict(ready=True,call=None,updated=now)
        with patch.object(main.urllib.request,'urlopen'), patch.object(main.json,'load') as reader:
            for change, expected in [({},False),({'ready':False},None),({'updated':now-15},None),
                                     ({'updated':None},None),({'call':{}},None),({'updated':now+90},None)]:
                reader.return_value=dict(base,**change)
                self.assertIs(main.phone_busy(),expected)
            for phase in ('ringing','dialing','active','held','disconnecting'):
                reader.return_value=dict(base,ready=False,call={'state':phase})
                self.assertIs(main.phone_busy(),True)
            reader.return_value=dict(ready=True,updated=now)
            self.assertIsNone(main.phone_busy())


class LinkHistory(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'events.json'
        self.l=LinkEvents(self.path,'wwan0')
        self.row='9: wwan0    inet 192.0.2.1/30 brd 192.0.2.3 scope global noprefixroute wwan0'
        self.drop='Deleted '+self.row

    def test_brief_gap_and_privacy(self):
        self.l.event(self.row,99)
        self.l.event(self.drop,100)
        self.l.event(self.drop,100.1)
        self.l.event(self.row.replace('192.0.2.1','192.0.2.2'),100.4)
        self.assertEqual(self.l.gaps,[[100,100.4]])
        self.assertFalse(self.l.changes)
        self.assertNotIn('192.0.2',self.path.read_text()+str(self.l.snapshot()))
        self.assertEqual(LinkEvents(self.path).gaps,self.l.gaps)

    def test_multiple_addresses_and_noise(self):
        self.l.event(self.drop,95)
        self.l.event(self.row,96)
        self.l.event(self.row.replace('192.0.2.1','192.0.2.2'),97)
        self.l.event(self.drop,98)
        self.l.event(self.drop.replace('wwan0','eth0'),99)
        self.l.event(self.row,100)
        self.assertIsNone(self.l.pending)
        self.assertFalse(self.l.gaps)

    def test_carrier_and_healing_are_independent_of_ipv4(self):
        self.l.lan='eth2'
        on='3: eth2: <BROADCAST,UP,LOWER_UP> mtu 1500'
        off='3: eth2: <NO-CARRIER,BROADCAST,UP> mtu 1500'
        for i,line in enumerate((off,on,off,off,on.replace('eth2','eth3'),on)):
            self.l.event(line,100+i)
        self.assertEqual(self.l.ethernet,[[102,105]])
        self.assertFalse(self.l.gaps)
        data='[02/07/2026 10:11:12] [orchestrator] [WARN] [5G] Avvio reconnect sul solo modulo cellulare'
        self.l.update_repairs(data)
        self.l.update_repairs(data)
        self.assertFalse(self.l.changes)
        saved=LinkEvents(self.path)
        self.assertEqual(saved.ethernet,[[102,105]])
        self.assertEqual(len(saved.repairs),1)

    def test_ip_without_gap(self):
        changes='[02/07/2026 10:11:12]\n[02/07/2026 10:11:12]\n[00/00/2026 00:11:22]\ndone'
        self.l.update_changes(changes)
        self.assertEqual(len(self.l.changes),1)
        self.assertFalse(self.l.gaps)
        self.l.update_changes('done')
        self.assertEqual(LinkEvents(self.path).changes,self.l.changes)
        with self.assertRaises(ValueError):self.l.update_changes('bad')

    def test_bound_and_no_join_on_restart(self):
        for i in range(53):
            self.l.event(self.row,1+2*i)
            self.l.event(self.drop,2+2*i)
        self.assertEqual(len(self.l.gaps),50)
        self.assertEqual(len(self.l.snapshot()['gaps']),10)
        other=LinkEvents(self.path)
        other.event(self.row,200)
        self.assertEqual(other.gaps,self.l.gaps)

    def test_unwritable(self):
        l=LinkEvents(self.path/'missing')
        l.update_changes('[02/07/2026 10:11:12]\ndone')
        self.assertFalse(l.saved)
        self.assertEqual(len(l.changes),1)
