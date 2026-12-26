"""Verifiche locali della CLI simulata, senza traffico della SIM."""
import asyncio
import sys
import unittest
from unittest.mock import patch
import speedtest_source as speed


class Samples(unittest.IsolatedAsyncioTestCase):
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

    async def test_duplicate(self):
        with patch.object(speed,"_task",asyncio.current_task()):
            result=await speed.start()
            self.assertFalse(result["ok"])
            self.assertIn("già",result["error"])
