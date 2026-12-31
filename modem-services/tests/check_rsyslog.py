"""Exercise the actual rsyslog rules with a temporary socket and synthetic events."""
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

RULE = Path(__file__).resolve().parents[1] / "ops" / "35-pdm-podman.conf"
DAEMON = shutil.which("rsyslogd") or shutil.which("rsyslogd", path="/usr/sbin:/sbin")


class PodmanFilter(unittest.TestCase):
    def test_only_successful_checks_are_filtered(self):
        self.assertIsNotNone(DAEMON, "This standalone check requires rsyslogd")
        ok = "container health_status (health_status=healthy, health_failing_streak=0)"
        drop = [f"<{pri}>podman: {ok} priority-{pri}" for pri in (13, 14, 15)]
        keep = [
            f"<12>podman: {ok} warning",
            f"<11>podman: {ok} critical",
            f"<13>other: {ok}",
            f"<13>podman: {ok} Error",
            f"<13>podman: {ok} FAILED",
            "<13>podman: container health_status health_status=unhealthy health_failing_streak=1",
            "<13>podman: container health_status health_status=healthy health_failing_streak=01",
            "<13>podman: container health_status health_status=healthy",
            "<13>podman: container start",
            "<13>podman: container exit",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            endpoint, output = root / "log", root / "events"
            config = root / "rsyslog.conf"
            config.write_text(
                f'global(workDirectory="{root}")\n'
                'module(load="imuxsock" SysSock.Use="off")\n'
                f'input(type="imuxsock" Socket="{endpoint}")\n'
                + RULE.read_text() + f'\naction(type="omfile" file="{output}")\n'
            )
            subprocess.run([DAEMON, "-N1", "-f", config], check=True, timeout=10)
            with subprocess.Popen([DAEMON, "-n", "-i", root / "pid", "-f", config]) as proc:
                try:
                    for _ in range(100):
                        if endpoint.is_socket() or proc.poll() is not None:
                            break
                        time.sleep(0.05)
                    self.assertTrue(endpoint.is_socket())
                    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
                        client.settimeout(3)
                        client.connect(str(endpoint))
                        for event in drop + keep:
                            client.send(event.encode())
                        client.send(b"<13>test: complete")
                    for _ in range(100):
                        if output.exists() and "test: complete" in output.read_text():
                            break
                        time.sleep(0.05)
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        raise
            lines = output.read_text().splitlines()
            self.assertEqual(len(lines), len(keep) + 1)
            for event in keep:
                self.assertTrue(any(line.endswith(event.split(">", 1)[1]) for line in lines), event)


if __name__ == "__main__":
    unittest.main(verbosity=2)
