import asyncio
import contextlib
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
import mimo_live as m

class TestRadio(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'windows.json'
        r=patch.object(m,'WINDOW',self.path);r.start();self.addCleanup(r.stop)
    def test_digest(self):
        self.assertEqual(hashlib.sha256(m.dev.BINARY.read_bytes()).hexdigest(),m.dev.DIGEST)
    def test_branches(self):
        self.assertEqual(m.branches("RX Chain 0:\n Radio tuned: 'yes'\n RSRP: '-95.3 dBm'\nRX Chain 1:\n Radio tuned: 'no'\n RSRP: '-256 dBm'\nRX Chain 3:\n Radio tuned: 'yes'\n RSRP: '-86.7 dBm'\nTX:"),[-95.3,None,None,-86.7])
    def test_bad_rows(self):
        for row in ['[10,1,[1,2,3,4],[0,0,0,10]]','[10,640608,[0,0,0,-1],[0,0,0,0]]','[10,0,[1,0,0,0],[1,0,0,0]]','[]']:
            with self.assertRaises(ValueError):m.record(row)
    def test_windows(self):
        self.path.write_text(json.dumps(dict(start=9000,end=60000,offsets=[1000])))
        self.assertTrue(m.reserved(9881));self.assertTrue(m.reserved(11550))
        self.assertFalse(m.reserved(9800));self.assertFalse(m.reserved(60001))
        self.path.write_text('broken')
        self.assertTrue(m.reserved(10000))
    async def test_reserved(self):
        self.path.write_text(json.dumps(dict(start=time.time(),end=time.time()+1800,offsets=[0])))
        x=m.Live()
        self.assertFalse(x.control('start')['active'])
        with patch.object(m.monitor,'read',new_callable=AsyncMock) as fn:
            await x.current(self.snapshot(),m.monitor.Monitor())
            fn.assert_not_called()
    async def test_session(self):
        stream=['LAYER_READY','LIVE [10,640608,[1,3,10,8],[0,0,0,22]]','LIVE [20,640608,[0,0,1,1],[0,0,0,2]]','FINISH [1001,1001,1001,30001]']
        with patch.multiple(m.dev,idle=lambda:True,free=lambda:True,stage=lambda:contextlib.nullcontext('/tmp/example'),stream=lambda _:stream):
            x=m.Live();x.control('start');t=x.task
            x.control('start');self.assertIs(t,x.task)
            await t
            self.assertEqual(x.info()['total'],[1,3,11,9])
            self.assertEqual(x.info()['mode'],'finished')
            self.assertFalse(x.control('start')['active'])
    async def test_no_phone(self):
        with patch.object(m.dev,'idle',return_value=False):
            x=m.Live();x.control('start');await x.task
            self.assertEqual(x.mode,'phone')
    def snapshot(self):
        return dict(ts=time.time(),status=dict(state='connected',primary_port='cdc-wdm0'),
                    monitor=dict(call_busy=False),radio=dict(updated_at=time.time()),cell=dict(nr5g=dict(arfcn=640608)))
    @patch.object(m.monitor.mobile,'port_available',return_value=True)
    async def test_read(self,port_check):
        x=m.Live();b=m.monitor.Monitor()
        with patch.object(m.monitor,'read',new_callable=AsyncMock) as fn:
            fn.side_effect=["Primary Cell Info\n LTE Band: 'eutran-1'\nSecondary Cell 1 Info\n LTE Band: 'eutran-3'\n State: 'activated'","","NR5G NSA band preference: '78'"]
            s=await x.current(self.snapshot(),b)
            self.assertEqual(s['bands'][1]['state'],'active');self.assertEqual(s['nr'],'n78')
            await x.current(self.snapshot(),b);self.assertEqual(fn.await_count,3)
    async def test_no_modem(self):
        with patch.object(m.monitor,'read',new_callable=AsyncMock) as fn:
            x=m.Live();s=await x.current({},m.monitor.Monitor())
            self.assertEqual(s['bands'],[]);fn.assert_not_called()
    async def test_visible_tabs(self):
        x=m.Live()
        with patch.object(x,'session',new_callable=AsyncMock) as fn:
            x.control('watch','t1')
            t=x.task
            x.control('watch','t2')
            self.assertIs(x.task,t)
            x.control('leave','t1')
            self.assertFalse(x.stop.is_set())
            x.control('leave','t2')
            self.assertTrue(x.stop.is_set())
            await t
            fn.assert_awaited_once()
    async def test_lost_browser(self):
        x=m.Live()
        x.viewers['orphan']=time.monotonic()-1
        await x.current({},m.monitor.Monitor())
        self.assertFalse(x.watched())
        self.assertFalse(x.active())
    async def test_blocked_watch(self):
        x=m.Live()
        for snap,blocked in [(self.snapshot(),True),({},False),(dict(self.snapshot(),monitor=dict(call_busy=True)),False)]:
            await x.current(snap,m.monitor.Monitor(),'t1',blocked)
            self.assertFalse(x.active())
    async def test_interrupt_phone(self):
        x=m.Live()
        def collect(_):
            x.stop.wait(3)
            return 'finished'
        with patch.object(x,'collect',collect),patch.object(m.dev,'idle',return_value=False):
            x.control('watch','t1')
            await x.task
            self.assertEqual(x.mode,'phone')
    async def test_timeout(self):
        x=m.Live()
        def collect(_):
            x.stop.wait(3)
            return 'finished'
        with patch.object(x,'collect',collect):
            x.control('watch','t1')
            x.viewers['t1']=0
            await x.task
            self.assertEqual(x.mode,'hidden')
    def test_long_stream(self):
        self.assertEqual(m.record('[72000,640608,[0,0,0,10],[0,0,0,10]]')['blocks'][-1],10)
        with self.assertRaises(ValueError):m.dev.renew('/tmp/other')
