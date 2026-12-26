"""Optional capabilities must stay private until explicitly activated."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock
from starlette.requests import Request
import main

class Optional(IsolatedAsyncioTestCase):
    async def denied(self, path, status=404, method="GET"):
        req=Request(dict(type="http",path=path,method=method,headers=[],query_string=b""))
        handler=AsyncMock()
        response=await main.security_headers(req,handler)
        handler.assert_not_called()
        self.assertEqual(response.status_code,status)

    async def test_demo(self):
        with patch.multiple(main,enable_sqm=False,enable_mimo=False,live=False,actions=False):
            for path in ("/api/sqm","/api/sqm/quality","/api/radio/live","/api/radio/live/watch","/api/diagnostics/rx"):
                await self.denied(path)

    async def test_read_only(self):
        with patch.multiple(main,enable_sqm=True,actions=False,live=True):
            await self.denied("/api/sqm/on",403,"POST")
        with patch.multiple(main,enable_sqm=True,actions=True,live=True):
            await self.denied("/api/sqm/off",403,"POST")

    async def test_no_bypass(self):
        with patch.multiple(main,enable_sqm=False,profiles=set()),patch.object(main.speedtest_source,"start",AsyncMock()) as start:
            with self.assertRaises(main.HTTPException):
                await main.api_speedtest_start(raw=True)
            start.assert_not_called()

    async def test_manual(self):
        with patch.object(main.live_radio,"active",return_value=True),patch.object(main.live_radio,"control") as stop:
            op=AsyncMock()
            self.assertEqual((await main.manual_action(op,None)).status_code,409)
            stop.assert_called_once_with("stop")
            op.assert_not_called()
