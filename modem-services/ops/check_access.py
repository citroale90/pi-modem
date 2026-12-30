"""Optional host-only audit. The periodic path never changes access or sends messages."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

LOCAL = Path(__file__).resolve().parents[1] / "local"


def stale_scan(data, now):
    if (
        data.get("result") == "running"
        and 0 <= now - data.get("attempt", 0) < 11 * 3600
    ):
        return "running"
    if data.get("result") in ("error", "infected", "running"):
        return "failed"
    if 0 < data.get("success", 0) <= now and now - data["success"] <= 8 * 86400:
        return "ok"
    return "overdue"


def access_plan(text, publishers):
    """Only explicit write-only permissions on named, non-admin users."""
    issued = {}
    user = None
    blocked = set()
    for line in text.splitlines():
        if line.startswith("user "):
            user = line.split()[1]
            issued[user] = set()
            if "admin" in line.lower():
                blocked.add(user)
        elif user and "access to topic " in line:
            if "write-only access to topic " in line:
                issued[user].add(line.split()[-1])
            else:
                blocked.add(user)
    if not isinstance(publishers, dict) or not publishers:
        raise ValueError
    missing = []
    for name, topics in publishers.items():
        if (
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", name)
            or not isinstance(topics, list)
            or not topics
        ):
            raise ValueError
        if not all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}", t) for t in topics):
            raise ValueError
        if name not in issued or name in blocked or issued[name] - set(topics):
            return None
        missing.extend((name, t) for t in sorted(set(topics) - issued[name]))
    return missing


def grants(cfg, apply=False):
    if cfg["engine"] not in ("docker", "podman") or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*", cfg["container"]
    ):
        raise ValueError

    def run(*args):
        return subprocess.run(
            [cfg["engine"], "exec", cfg["container"], "ntfy", "access", *args],
            text=True,
            capture_output=True,
            timeout=10,
            check=True,
        ).stdout

    plan = access_plan(run(), cfg["publishers"])
    if apply and plan:
        for name, topic in plan:
            run(name, topic, "wo")
        plan = access_plan(run(), cfg["publishers"])
    return "ok" if plan == [] else "failed"


def load(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def audit(local, cfg, now, apply=False):
    obj = {"t": now}
    folder = local / "observe"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = folder / "assurance.json"
    if "ntfy" in cfg:
        previous = load(out)
        revision = (local / "assurance.json").stat().st_mtime_ns
        try:
            if (
                not apply
                and previous.get("revision") == revision
                and previous.get("acl") == "ok"
                and 0 <= now - previous.get("acl_t", 0) < 900
            ):
                obj.update(acl="ok", acl_t=previous["acl_t"])
            else:
                obj.update(acl=grants(cfg["ntfy"], apply), acl_t=now)
            obj["revision"] = revision
        except (
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            OSError,
            subprocess.SubprocessError,
        ):
            obj["acl"] = "unknown"
    if cfg.get("scan") is True:
        av = load(local / "antivirus/results/status.json")
        try:
            obj["scan"] = stale_scan(av, now) if av else "unknown"
        except TypeError:
            obj["scan"] = "unknown"
        if type(av.get("success")) is int and 0 < av["success"] <= now:
            obj["success"] = av["success"]
    if cfg.get("delivery") is True:
        q = load(local / "crowdsec-state/monitor.json")
        for src, key in (("sent", "sent"), ("pending_since", "pending")):
            if type(q.get(src)) is int and 0 < q[src] <= now:
                obj[key] = q[src]
        reason = q.get("delivery_error")
        if isinstance(reason, str) and re.fullmatch(
            r"http_[1-5][0-9]{2}|transport_or_config", reason
        ):
            obj["error"] = reason
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
        json.dump(obj, tmp)
        os.fchmod(tmp.fileno(), 0o644)
    os.replace(tmp.name, out)
    return obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--grant-missing",
        action="store_true",
        help="Grant only missing write-only entries in the private mapping",
    )
    parser.add_argument(
        "--if-configured",
        action="store_true",
        help="Skip a missing optional audit file",
    )
    args = parser.parse_args()
    if (
        args.if_configured
        and not args.grant_missing
        and not (LOCAL / "assurance.json").exists()
    ):
        raise SystemExit(0)
    cfg = load(LOCAL / "assurance.json")
    if not cfg or (args.grant_missing and not cfg.get("ntfy")):
        raise SystemExit("Check local/assurance.json")
    result = audit(LOCAL, cfg, int(time.time()), args.grant_missing)
    print("ACL", result.get("acl", "off"), "scan", result.get("scan", "off"))
    if args.grant_missing and result.get("acl") != "ok":
        raise SystemExit("Review account and route permissions")
