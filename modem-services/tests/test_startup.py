"""Local-only fixtures. No bind, firewall, TLS connection or real daemon."""

import importlib.util
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch, Mock, MagicMock

services = Path(__file__).resolve().parents[1] / "services"
spec = importlib.util.spec_from_file_location(
    "gateway", services / "eth-server/router.py"
)
lan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lan)


class Gateway(unittest.TestCase):
    def setUp(self):
        self.child = MagicMock(pid=47)
        self.child.wait.return_value = 2
        self.child.poll.return_value = 2
        self.child.__enter__.return_value = self.child
        self.launch = self.enterContext(
            patch.object(lan.sp, "Popen", return_value=self.child)
        )
        self.enterContext(patch.object(lan, "Path"))
        self.sleep = self.enterContext(patch.object(lan.time, "sleep"))

    def test_budget_and_revalidate(self):
        check = Mock()
        self.assertEqual(lan.supervise(["mock"], 2, check, lambda: False), 2)
        self.assertEqual(self.launch.call_count, 3)
        self.assertEqual(check.call_count, 2)

    def test_stop_does_not_restart(self):
        stop = Mock(side_effect=[False, True, True])
        self.child.poll.return_value = None
        self.assertEqual(lan.supervise(["mock"], 2, Mock(), stop), 0)
        self.launch.assert_called_once()
        self.child.terminate.assert_called_once()

    def test_changed_route_blocks_retry(self):
        with self.assertRaises(SystemExit):
            lan.supervise(["mock"], 2, Mock(side_effect=SystemExit), lambda: False)
        self.launch.assert_called_once()

    def test_local_health(self):
        data = {
            "/run/pdm-dnsmasq.pid": "47",
            "/proc/47/comm": "dnsmasq",
            "/proc/net/udp": "header\n0: 00000000:0043",
        }

        def file(path):
            result = Mock()
            result.read_text.return_value = data[path]
            return result

        lan.Path.side_effect = file
        addr = b'[{"addr_info":[{"local":"192.0.2.1","prefixlen":24}]}]'
        with (
            patch.object(lan.sp, "check_output", return_value=addr),
            patch.dict(os.environ, {"LAN": "lan1", "CIDR": "192.0.2.1/24"}, clear=True),
        ):
            self.assertTrue(lan.healthy())
            os.environ["PDM_PANEL_FQDN"] = "panel.example.org"
            self.assertFalse(lan.healthy())
            data["/proc/net/udp"] += "\n1: 00000000:0035"
            self.assertTrue(lan.healthy())
            data["/proc/47/comm"] = "other"
            self.assertFalse(lan.healthy())


class IdentityProvider(unittest.TestCase):
    def simulate(self, arg, issuer, limit="1"):
        code = (services / "netbird/start-server.sh").read_text()
        # A shell function replaces timeout so openssl can never access the network.
        code = code.replace("exec /go/bin/netbird-server", "echo started")
        stub = r"""
timeout(){
    printf '%s\n' "$@" >> "$TRACE"
    cat >> "$TRACE"
    printf 'HTTP/1.1 200 OK\r\n\r\n{"issuer":"https://id.example.org/oidc/"}'
}
openssl(){ exit 99; }
"""
        with tempfile.TemporaryDirectory() as d:
            trace = Path(d) / "calls"
            env = {
                "PATH": "/usr/bin:/bin",
                "PDM_OIDC_ISSUER": issuer,
                "PDM_OIDC_WAIT": limit,
                "TRACE": str(trace),
            }
            out = sp.run(
                ["bash", "-c", stub + code, "server", arg],
                env=env,
                capture_output=True,
                text=True,
                timeout=4,
                check=True,
            )
            self.assertIn("started " + arg, out.stdout)
            return trace.read_text() if trace.exists() else ""

    def test_tls_and_host(self):
        call = self.simulate("--config", "https://id.example.org/oidc")
        self.assertIn("-verify_return_error", call)
        self.assertIn("-verify_hostname\nid.example.org", call)
        self.assertIn("GET /oidc/.well-known/openid-configuration HTTP/1.1", call)

    def test_no_wait(self):
        for arg, url, limit in (
            ("version", "https://id.example.org/", "5"),
            ("--config", "https://id.example.org/", "0"),
            ("--config", "http://id.example.org/", "1"),
            ("--config", "https://id.example.org/\r\nbad", "1"),
        ):
            self.assertEqual(self.simulate(arg, url, limit), "")
