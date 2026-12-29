import os, stat, time, unittest, tempfile
from pathlib import Path
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
import mobile, mimo_live, monitor, qmi_radio, qmi_nodes, sms_source


class Assignment(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(
            os.environ, {"SMS_QMI_DEVICE": "auto", "WWAN_INTERFACE": "wwan0"}
        )
        env.start()
        self.addCleanup(env.stop)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.pair = self.root / "sys/class/net/wwan0/device"
        self.pair.mkdir(parents=True)
        (self.pair / "uevent").write_text("DRIVER=qmi_wwan\n")
        self.bus = self.root / "sys/class/usbmisc/cdc-wdm3"
        self.bus.mkdir(parents=True)
        (self.bus / "dev").write_text("180:179")
        (self.bus / "device").symlink_to(self.pair)
        self.target = ("/Modem/3", "cdc-wdm3")
        self.dev = SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=os.makedev(180, 179))

    def test_device(self):
        with patch.object(Path, "lstat", return_value=self.dev):
            self.assertTrue(mobile.port_available(self.target, self.root))
            self.assertFalse(mobile.port_available(("/Modem/0", "cdc-wdm0"), self.root))
            (self.bus / "dev").write_text("180:177")
            self.assertFalse(mobile.port_available(self.target, self.root))

    def test_other_interface(self):
        (self.bus / "device").unlink()
        (self.bus / "device").symlink_to(self.root)
        with patch.object(Path, "lstat", return_value=self.dev):
            self.assertFalse(mobile.port_available(self.target, self.root))

    def test_foreign_driver(self):
        (self.pair / "uevent").write_text("DRIVER=other")
        with patch.object(Path, "lstat", return_value=self.dev):
            self.assertFalse(mobile.port_available(self.target, self.root))

    async def test_unplugged(self):
        st = dict(primary_port="cdc-wdm3", state="connected")
        x = mimo_live.Live()
        x.ca = ["B1"]
        x.checked = time.time()
        x.rx = [1, 2, 3, 4]
        x.rx_at = time.time()
        snap = dict(
            status=st,
            ts=time.time(),
            monitor={"call_busy": False},
            cell={"nr5g": {"band": "n78"}},
            radio={"updated_at": time.time()},
        )
        with (
            patch.object(mobile, "port_available", return_value=False),
            patch.object(monitor, "read", AsyncMock()) as fn,
            patch.object(qmi_radio, "_query", AsyncMock()) as radio,
        ):
            result = await x.current(snap, monitor.Monitor(), "t1")
            self.assertEqual(result["bands"], [])
            self.assertFalse(result["active"])
            self.assertIsNone(result["nr"])
            self.assertEqual(result["rx"], [])
            await qmi_radio.QmiRadio().get(st)
            fn.assert_not_awaited()
            radio.assert_not_awaited()

    def test_hotplug(self):
        with patch.object(Path, "lstat", return_value=self.dev):
            self.assertEqual(qmi_nodes.resolve("auto", self.root), "/dev/cdc-wdm3")
            with self.assertRaises(RuntimeError):
                qmi_nodes.resolve("/dev/cdc-wdm0", self.root)
            self.bus = self.bus.rename(self.bus.with_name("cdc-wdm1"))
            (self.bus / "dev").write_text("180:177")
            self.dev.st_rdev = os.makedev(180, 177)
            self.assertFalse(mobile.port_available(self.target, self.root))
            self.assertEqual(qmi_nodes.resolve("auto", self.root), "/dev/cdc-wdm1")
            (self.bus / "device").unlink()
            with self.assertRaises(RuntimeError):
                qmi_nodes.resolve("auto", self.root)

    async def test_radio_renumbering(self):
        client = qmi_radio.QmiRadio()
        with (
            patch.object(mobile, "port_available", return_value=True),
            patch.object(qmi_radio, "_query", AsyncMock(return_value="")) as query,
        ):
            for n in (0, 0, 3):
                await client.get(dict(state="connected", primary_port=f"cdc-wdm{n}"))
            self.assertEqual(query.await_count, 4)
            self.assertEqual(query.await_args.args[0], "/dev/cdc-wdm3")

    async def test_send_blocked(self):
        with patch.object(sms_source, "_run", AsyncMock()) as run:
            with self.assertRaises(sms_source.SmsError):
                await sms_source.send_sms("+12025550123", "test", lambda: {})
            run.assert_not_awaited()

    def test_multiple_candidates_are_never_guessed(self):
        candidate = self.bus.with_name("cdc-wdm1")
        candidate.mkdir()
        with patch.object(qmi_nodes, "valid", return_value=True):
            for requested in ("auto", "/dev/cdc-wdm3"):
                with self.assertRaises(RuntimeError):
                    qmi_nodes.resolve(requested, self.root)

    def test_reject_bind_mount_before_creating_nodes(self):
        for mount in (
            "20 19 0:1 /dev /dev rw - tmpfs tmpfs rw",
            "20 19 0:1 / /dev rw - devtmpfs udev rw",
            "20 19 0:1 / /dev rw - tmpfs tmpfs rw\n21 20 0:2 / /dev/cdc-wdm0 rw - devtmpfs udev rw",
        ):
            with (
                patch.object(Path, "read_text", return_value=mount),
                patch.object(os, "mknod", create=True) as make,
            ):
                with self.assertRaises(RuntimeError):
                    qmi_nodes.prepare()
                make.assert_not_called()

    async def test_invalidated_during_radio_read(self):
        client = qmi_radio.QmiRadio()
        with (
            patch.object(mobile, "port_available", side_effect=[True, False]),
            patch.object(qmi_radio, "_query", AsyncMock(return_value="")) as query,
        ):
            data = await client.get(dict(state="connected", primary_port="cdc-wdm0"))
            self.assertIsNone(data["cell"])
            self.assertEqual(query.await_count, 1)
