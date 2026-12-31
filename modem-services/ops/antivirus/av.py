"""One weekly request, one scan at a time. Store counts only."""

import os, time, subprocess as sp, socket, signal, sys, json, re, fcntl, pwd
from pathlib import Path
from datetime import datetime, timezone

logs = Path("/var/log/clamav")
db = Path("/var/lib/clamav")
request = Path("/schedule/request")
status = logs / "status.json"
DAY = 86400


def read():
    try:
        data = json.loads(status.read_text())
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def save(obj):
    tmp = status.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj) + "\n")
    tmp.chmod(0o644)
    tmp.replace(status)


def due(state, now, hour, wanted):
    if now - state.get("attempt", 0) < 6 * 3600:
        return False
    if state.get("result") == "infected":
        return wanted
    if wanted:
        return True
    return 1 <= hour < 6 and now - state.get("success", 0) > 8 * DAY


def scan():
    with (logs / "scan.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        now = int(time.time())
        if not fresh() or not due(
            read(), now, datetime.now(timezone.utc).hour, request.exists()
        ):
            return
        state = dict(read(), attempt=now, result="running")
        save(state)
        request.unlink(missing_ok=True)
        args = [
            "nice",
            "-n",
            "17",
            "ionice",
            "-c3",
            "clamscan",
            "--recursive",
            "--infected",
            "--cross-fs=no",
            "--exclude-dir=^/host_system/(proc|sys|dev|run)(/|$)",
            "--exclude-dir=^/host_system/var/lib/docker(/|$)",
            "--exclude-dir=^/host_system/var/lib/containers/storage/overlay/[^/]+/merged(/|$)",
            "--exclude-dir=^/host_system/var/lib/clamav(/|$)",
            "/host_system",
        ]
        # Never log paths from ClamAV. Retain the numeric summary only.
        info = {}
        try:
            with sp.Popen(
                ["timeout", "-k", "30", "10h", *args],
                stdout=sp.PIPE,
                stderr=sp.DEVNULL,
                text=True,
                errors="replace",
            ) as p:
                for line in p.stdout:
                    m = re.fullmatch(
                        r"(Scanned files|Infected files|Total errors):\s*(\d+)\s*", line
                    )
                    if m:
                        info[m[1]] = int(m[2])
                rc = p.wait()
        except OSError:
            rc = 2
        ok = (
            rc == 0
            and info.get("Scanned files", 0) > 0
            and info.get("Infected files") == 0
            and info.get("Total errors", 0) == 0
        )
        end = int(time.time())
        state.update(
            result="ok"
            if ok
            else "infected"
            if rc == 1 or info.get("Infected files")
            else "error",
            end=end,
            rc=rc,
            counts=info,
        )
        if ok:
            state["success"] = end
        save(state)
        print("scan", state["result"], rc, info, flush=True)
        for f in logs.glob("result-*.json"):
            if f.stat().st_mtime < end - 90 * DAY:
                f.unlink()
        (logs / ("result-" + str(now) + ".json")).write_text(json.dumps(state) + "\n")


def fresh():
    return any(
        (db / n).is_file() and 0 <= time.time() - (db / n).stat().st_mtime < 7 * DAY
        for n in ("daily.cvd", "daily.cld")
    )


def ready():
    return fresh() and any((db / n).is_file() for n in ("main.cvd", "main.cld"))


def health():
    if not fresh():
        return False
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(4)
        s.connect("/tmp/clamd.sock")
        s.sendall(b"nPING\n")
        return s.recv(64).strip() == b"PONG"



def reap_adopted(children, job):
    # PID 1 may inherit an orphaned timeout helper. Popen owns its own children.
    if os.getpid() != 1:
        return
    tracked = {p.pid for p in [*children, job] if p is not None and p.returncode is None}
    try:
        children_file = Path('/proc/1/task/1/children')
        for pid in map(int, children_file.read_text().split()):
            if pid not in tracked and pid > 1:
                try:
                    os.waitpid(pid, os.WNOHANG)
                except ChildProcessError:
                    pass
    except (OSError, ValueError):
        pass


def daemon():
    os.umask(0o027)
    if not status.exists():
        for f in sorted(logs.glob("scan-*.log"), reverse=True):
            text = f.read_text(errors="replace")[-2048:]
            if (
                re.search(r"(?m)^Scanned files:\s*[1-9]", text)
                and "Infected files: 0" in text
                and "End Date:" in text
                and "Total errors:" not in text
            ):
                save(dict(success=int(f.stat().st_mtime), result="legacy"))
                break
    # Foreground children, with a single clamd instance and a persistent database.
    children = []
    job = None

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        owner = pwd.getpwnam("clamav")
        os.chown(db, owner.pw_uid, owner.pw_gid)
        # A new or stale volume must be seeded before starting clamd.
        while not ready():
            seed = sp.Popen(["su-exec", "clamav", "freshclam"])
            children.append(seed)
            rc = seed.wait()
            children.pop()
            if not ready():
                print("Database update deferred", rc, flush=True)
                time.sleep(3600)
        children.append(
            sp.Popen(["su-exec", "clamav", "freshclam", "-d", "--foreground=true"])
        )
        children.append(sp.Popen(["su-exec", "clamav", "clamd", "--foreground=true"]))
        while all(p.poll() is None for p in children):
            time.sleep(30)
            reap_adopted(children, job)
            if job is not None and job.poll() is None:
                continue
            if due(
                read(),
                int(time.time()),
                datetime.now(timezone.utc).hour,
                request.exists(),
            ):
                if not fresh():
                    continue
                job = sp.Popen(
                    [sys.executable, "-B", __file__, "scan"], start_new_session=True
                )
        raise SystemExit(1)
    finally:
        if job is not None and job.poll() is None:
            os.killpg(job.pid, signal.SIGTERM)
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(6)
            except sp.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    if "check" in sys.argv:
        try:
            sys.exit(0 if health() else 1)
        except OSError:
            sys.exit(1)
    elif "scan" in sys.argv:
        scan()
    else:
        daemon()
