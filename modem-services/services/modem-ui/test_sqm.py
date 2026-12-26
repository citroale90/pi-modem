import unittest
from unittest.mock import AsyncMock, patch
import speedtest_source as speed
import main

class TestSQM(unittest.IsolatedAsyncioTestCase):
    async def test_release_on_failure(self):
        with patch.object(speed,'_state',{}),patch.object(speed.sqm_client,'request',AsyncMock(side_effect=[{'token':'X'},{'ok':True}])) as req,patch.object(speed.asyncio,'create_subprocess_exec',AsyncMock(side_effect=OSError('simulazione'))),self.assertLogs('modem.speedtest'):
            await speed._run_speedtest(True)
            self.assertEqual([x.args[0] for x in req.await_args_list],['pause','resume X'])
            self.assertEqual(speed.status()['status'],'error')

    async def test_denied(self):
        with patch.object(speed,'_state',{}),patch.object(speed.sqm_client,'request',AsyncMock(return_value={'ok':False})),patch.object(speed.asyncio,'create_subprocess_exec',AsyncMock()) as run,self.assertLogs('modem.speedtest'):
            await speed._run_speedtest(True)
            run.assert_not_called()

    async def test_toggle(self):
        with patch.object(speed,'status',return_value={'running':True}),patch.object(speed.sqm_client,'request',AsyncMock()) as req:
            self.assertEqual((await main.sqm_toggle('off')).status_code,409)
            req.assert_not_called()
        with self.assertRaises(main.HTTPException):
            await main.sqm_toggle('other')

    async def test_phone(self):
        with patch.object(main,'profiles',{'voice'}),patch.object(main,'phone_busy',return_value=True),patch.object(speed,'start',AsyncMock()) as start:
            self.assertEqual((await main.api_speedtest_start(True)).status_code,409)
            start.assert_not_called()
