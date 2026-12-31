import asyncio
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
import httpx
import main
import mobile
import monitor
import docker_source as docker
import self_healing_source as sh
import ui_assets


class Reads(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        docker.invalidate_listing()
        sh.invalidate_overview()
        mobile.ims_target = mobile.last_ims = None
        self.s = {
            "ts": time.time(),
            "status": {
                "primary_port": "cdc-wdm2",
                "modem_path": "mock",
                "state": "connected",
            },
            "monitor": {"call_busy": False},
        }

    async def test_history(self):
        rows = [{"ts": 5.25}, {"ts": 6.75}]
        with patch.object(main.service, "history", rows):
            self.assertEqual((await main.api_history())["points"], rows)
            self.assertEqual(
                await main.api_history(5.25), {"points": rows[1:], "reset": False}
            )
            self.assertEqual(
                await main.api_history(6.75), {"points": [], "reset": False}
            )
            self.assertEqual(
                await main.api_history(3.0), {"points": rows, "reset": True}
            )

    async def test_coalesce(self):
        with patch.object(
            docker, "_read_services", AsyncMock(return_value={"available": True})
        ) as f:
            await asyncio.gather(*(docker.list_services() for _ in range(4)))
            self.assertEqual(f.await_count, 1)
            docker.invalidate_listing()
            await docker.list_services()
            self.assertEqual(f.await_count, 2)

    async def test_retry(self):
        with patch.object(
            docker, "_read_services", AsyncMock(return_value={"available": False})
        ) as f:
            await docker.list_services()
            await docker.list_services()
            self.assertEqual(f.await_count, 2)

    async def test_compact(self):
        data = {
            "available": True,
            "container_ok": True,
            "log": "test",
            "probe_errors": [1],
            "critical_checks": ["test"],
            "events": list(range(11)),
        }
        with patch.object(sh, "snapshot", AsyncMock(return_value=data)) as f:
            val = await main.api_self_healing(compact=True)
            self.assertNotIn("log", val)
            self.assertNotIn("probe_errors", val)
            self.assertEqual(val["events"], list(range(5, 11)))
            self.assertEqual(val["critical_checks"], ["test"])
            await main.api_self_healing(compact=True)
            self.assertEqual(f.await_count, 1)
            self.assertEqual((await main.api_self_healing())["log"], "test")
            self.assertEqual(f.await_count, 2)

    async def test_port_change(self):
        with (
            patch.object(mobile, "port_available", return_value=True),
            patch.object(mobile, "imsa", AsyncMock(return_value="")) as q,
        ):
            await mobile.diagnostics(lambda: self.s)
            await mobile.diagnostics(lambda: self.s)
            self.assertEqual(q.await_count, 2)
            self.s["status"]["primary_port"] = "cdc-wdm4"
            await mobile.diagnostics(lambda: self.s)
            self.assertEqual(q.await_count, 4)
            self.assertEqual(q.await_args.args[0][1], "cdc-wdm4")

    async def test_ims_suspended(self):
        with (
            patch.object(mobile, "port_available", return_value=False),
            patch.object(mobile, "imsa", AsyncMock()) as q,
        ):
            self.assertEqual(
                (await mobile.diagnostics(lambda: self.s))["reason"], "port"
            )
            self.s["monitor"]["call_busy"] = True
            self.assertEqual(
                (await mobile.diagnostics(lambda: self.s))["reason"], "paused"
            )
            q.assert_not_awaited()

    async def test_call_during_read(self):
        async def change(*args):
            self.s["monitor"]["call_busy"] = True
            return ""

        with (
            patch.object(mobile, "port_available", return_value=True),
            patch.object(mobile, "imsa", AsyncMock(side_effect=change)) as q,
        ):
            self.assertEqual(
                (await mobile.diagnostics(lambda: self.s))["reason"], "paused"
            )
            self.assertEqual(q.await_count, 1)

    async def test_dynamic_ca(self):
        m = monitor.Monitor()
        m.target = mobile.radio_target(self.s)
        with (
            patch.object(mobile, "port_available", return_value=True),
            patch.object(monitor, "recent_calls", return_value=(False, [])),
            patch.object(
                monitor, "read", AsyncMock(side_effect=["", "5G NSA Available: 'yes'"])
            ) as q,
        ):
            await m.refresh_radio(lambda: self.s)
            self.assertTrue(m.nsa)
            self.assertEqual(q.await_args.args[3], "/dev/cdc-wdm2")
            self.s["monitor"]["call_busy"] = True
            await m.refresh_radio(lambda: self.s)
            self.assertEqual(q.await_count, 2)

    async def test_old_listing_does_not_survive_an_action(self):
        async def change():
            docker.invalidate_listing()
            return {"available": True}

        with patch.object(docker, "_read_services", side_effect=change) as read:
            await docker.list_services()
            await docker.list_services()
            self.assertEqual(read.await_count, 2)

    async def test_unit_lookup(self):
        with patch.object(
            monitor, "read", AsyncMock(return_value='variant string "active"')
        ) as read:
            self.assertEqual(await monitor.unit("../../untrusted"), "unknown")
            read.assert_not_awaited()
            self.assertEqual(await monitor.unit("front-end.service"), "active")
            self.assertIn(
                "/org/freedesktop/systemd1/unit/front_2dend_2eservice",
                read.await_args.args,
            )
            read.side_effect = asyncio.TimeoutError
            self.assertEqual(await monitor.unit("web.service"), "unknown")

    async def test_no_unit_by_default(self):
        with (
            patch.dict(monitor.os.environ, {}, clear=True),
            patch.object(docker, "MANAGED_CONTAINERS", ["crowdsec"]),
            patch.object(
                docker,
                "_inspect",
                AsyncMock(return_value={"State": {"Status": "running"}}),
            ),
            patch.object(monitor, "read", AsyncMock()) as read,
        ):
            status = (await monitor.supervision())["crowdsec"]
            self.assertEqual(status["health"], "running")
            self.assertFalse(status["unit_configured"])
            read.assert_not_awaited()


class Static(unittest.IsolatedAsyncioTestCase):
    async def test_cache_is_limited_to_versioned_assets(self):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://localhost"
        ) as client:
            home = await client.get("/")
            asset = main.assets.url("/app.js")
            self.assertIn(asset, home.text)
            self.assertNotIn("/features.js?v=", home.text)
            self.assertIn(
                "immutable", (await client.get(asset)).headers["cache-control"]
            )
            for path in (
                "/",
                "/index.html",
                "/features.js",
                "/api/history",
                "/app.js",
                "/app.js?v=wrong",
                asset + "&a=1",
            ):
                response = await client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertEqual(response.headers["cache-control"], "no-store", path)
            with patch.object(main, "profiles", set()):
                self.assertEqual(
                    (await client.post("/api/speedtest/start")).status_code, 404
                )
            with (
                patch.object(main, "profiles", {"modem"}),
                patch.object(main, "actions", True),
            ):
                self.assertEqual(
                    (await client.post("/api/speedtest/start")).status_code, 403
                )

    def test_hash_changes_even_at_same_version(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "index.html").write_text('<script src="/app.js?v=1"></script>')
            (base / "app.js").write_text("one")
            one = ui_assets.Bundle(base)
            (base / "app.js").write_text("two")
            self.assertNotEqual(
                one.url("/app.js"), ui_assets.Bundle(base).url("/app.js")
            )

class EngineBackpressure(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_failure_one_read_retry_afterwards(self):
        docker.invalidate_listing()
        async def fail():
            await asyncio.sleep(.01)
            return {'available':False,'services':[]}
        with patch.object(docker,'_read_services',AsyncMock(side_effect=fail)) as f:
            values=await asyncio.gather(*(docker.list_services() for _ in range(6)))
            self.assertTrue(all(not v['available'] for v in values))
            self.assertEqual(f.await_count,1)
            await docker.list_services()
            self.assertEqual(f.await_count,2)
