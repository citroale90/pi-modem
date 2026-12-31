"""Run under manage.py's lock. Never persist raw API responses or event metadata."""

import hashlib
import ipaddress
import json
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
from collections import Counter
from datetime import datetime, timezone

import yaml
from policy import SCENARIO, notification, require


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(json.dumps(data).encode())
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def load(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def coverage(servers, web):
    # Include order and inherited selectors, including nested groups and exclusions.
    routes = []
    count = 0

    def walk(obj):
        nonlocal count
        if isinstance(obj, list):
            for value in obj:
                walk(value)
        elif isinstance(obj, dict):
            if "handle" in obj:
                handlers = [h.get("handler") for h in obj["handle"]]
                routes.append(
                    [obj.get("match"), handlers, obj.get("terminal"), obj.get("group")]
                )
                if "crowdsec" in handlers or "appsec" in handlers:
                    require(
                        handlers[0] == "crowdsec" and handlers.count("crowdsec") == 1,
                        "unexpected HTTP handler order",
                    )
                    if web["require_appsec"] or "appsec" in handlers:
                        require(
                            handlers[1:2] == ["appsec"]
                            and handlers.count("appsec") == 1,
                            "unexpected AppSec order",
                        )
                    count += 1
            for key in ("routes", "handle", "errors"):
                walk(obj.get(key))

    for name in sorted(servers):
        routes.append([name, servers[name].get("listen")])
        walk(servers[name])
    require(count >= web["minimum_handlers"], "web coverage missing")
    return count, hashlib.sha256(
        json.dumps(routes, sort_keys=True).encode()
    ).hexdigest()


def live(stack):
    return coverage(
        json.loads(
            stack.proxy(
                "wget",
                "-qO-",
                "http://127.0.0.1:2019/config/apps/http/servers/",
                timeout=8,
            )
        ),
        stack.web,
    )


def timestamp(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def ttl(value):
    if not re.fullmatch(r"(?:\d+(?:\.\d+)?[hms])+", value):
        return 0
    return int(
        sum(
            float(v) * {"h": 3600, "m": 60, "s": 1}[unit]
            for v, unit in re.findall(r"(\d+(?:\.\d+)?)([hms])", value)
        )
    )


# Evidence for review only. Never feed these hints into enforcement.
APPS = {
    "Nextcloud": (
        "/remote.php/dav/",
        "/remote.php/webdav/",
        "/index.php/core/preview",
        "/core/preview",
        "/index.php/apps/mail/",
        "/apps/mail/",
    ),
    "Immich": ("/api/assets/", "/api/thumbnails/", "/api/albums/"),
    "Home Assistant": ("/api/states/", "/api/websocket", "/api/mobile_app/"),
    "NetBird": ("/api/peers", "/api/networks", "/api/groups"),
    "Vaultwarden": ("/api/sync", "/api/ciphers/"),
    "Mail": ("/autodiscover/", "/jmap/", "/microsoft-server-activesync"),
}


def hint(alert):
    if alert.get("scenario") != SCENARIO:
        return None
    apps = set()
    for evt in alert.get("events") or []:
        m = {i["key"]: i.get("value", "") for i in evt.get("meta") or []}
        path = m.get("http_path", "").split("?")[0].lower()
        if m.get("http_verb") not in (
            "GET",
            "HEAD",
            "PROPFIND",
            "REPORT",
            "OPTIONS",
        ) or str(m.get("http_status")) not in (
            "101",
            "200",
            "204",
            "206",
            "207",
            "304",
        ):
            return None
        app = next(
            (
                k
                for k, paths in APPS.items()
                if any(
                    path.startswith(p) if p.endswith("/") else path == p for p in paths
                )
            ),
            None,
        )
        if not app or ".." in path or "%" in path:
            return None
        apps.add(app)
    return next(iter(apps)) if len(apps) == 1 else None


def category(s):
    if s == SCENARIO:
        return "Crawl"
    for token, name in (
        ("brute", "Brute force"),
        ("bf", "Brute force"),
        ("ssh", "SSH"),
        ("appsec", "AppSec"),
        ("http", "HTTP"),
        ("scan", "Scansione"),
    ):
        if token in s.lower():
            return name
    return "Altro"


def summary(alerts, active, now, previous):
    counts = Counter()
    days = [0] * 7
    fresh = Counter()
    suspects = Counter()
    latest = previous or 0
    rows = []
    totals = Counter()
    for a in alerts:
        if a.get("simulated"):
            continue
        aid = int(a["id"])
        latest = max(latest, aid)
        age = now // 86400 - timestamp(a.get("created_at") or a["start_at"]) // 86400
        if not 0 <= age < 7:
            continue
        days[6 - age] += 1
        counts[category(a.get("scenario") or "")] += 1
        app = hint(a)
        if app:
            suspects[app] += 1
        if previous is not None and aid > previous:
            fresh["review" if app else "alert"] += 1
    for d in active:
        if d.get("simulated") or d.get("type") not in ("ban", "throttle"):
            continue
        kind = "web" if d["type"] == "throttle" else "firewall"
        totals[kind] += 1
        rows.append(
            dict(
                kind=kind,
                reason=category(d.get("scenario") or ""),
                expires=now + ttl(d.get("duration") or ""),
            )
        )
    return (
        dict(
            days=days,
            categories=dict(counts),
            review=dict(suspects),
            blocks=sorted(rows, key=lambda x: x["expires"])[:20],
            web=totals["web"],
            firewall=totals["firewall"],
        ),
        latest,
        fresh,
    )


def rules(stack, active):
    expected = set()
    for d in active:
        if (
            d.get("type") == "ban"
            and not d.get("simulated")
            and d.get("origin") == "crowdsec"
            and d.get("scope", "").lower() in ("ip", "range")
        ):
            expected.add(ipaddress.ip_network(d["value"], strict=False))
    seen = set()
    for cmd in ("iptables", "ip6tables"):
        for chain in stack.cfg["firewall"]["chains"]:
            if (
                f"-A {chain} -j CROWDSEC_CHAIN"
                not in stack.execute("firewall", cmd, "-S", chain).decode().splitlines()
            ):
                return False, False
        lines = stack.execute("firewall", cmd, "-S", "CROWDSEC_CHAIN").decode()
        if "--match-set " not in lines or "-j DROP" not in lines:
            return False, False
        for line in lines.splitlines():
            match = re.search(
                r'--match-set (crowdsec6?-blacklists-\d+) src .*"CrowdSec: crowdsec" .*?-j DROP',
                line,
            )
            if not match:
                continue
            for entry in (
                stack.execute("firewall", "ipset", "save", match[1])
                .decode()
                .splitlines()
            ):
                if entry.startswith("add "):
                    seen.add(ipaddress.ip_network(entry.split()[2], strict=False))
    return True, expected == seen


def sample(stack, state, old, now):
    checks = {}
    report = {"at": now, "checks": checks, "sync": {}}
    progress = {}

    def test(name, probe):
        try:
            checks[name] = bool(probe())
        except Exception:
            checks[name] = None

    opts = stack.cfg["supervision"]
    test("api", lambda: stack.cli("lapi", "status") is not None)
    if stack.web["require_appsec"]:

        def appsec():
            with socket.create_connection(
                ("127.0.0.1", opts["appsec_port"]), timeout=2
            ):
                return True

        test("appsec", appsec)

    def verify():
        count, key = live(stack)
        report["routes"] = count
        return key == load(state / "routes.json").get("key")

    test("routes", verify)

    def config():
        current = stack.current()
        return current == stack.render(current)

    test("policy", config)

    def enforcement():
        stack.guards(check_pulls=False)
        return True

    test("enforcement", enforcement)

    def pulls():
        clients = stack.identities()
        for role, section in (("web", "web"), ("filter", "firewall")):
            item = clients.get(stack.cfg[section]["identity"], {})
            last = timestamp(item["last_pull"]) if item.get("last_pull") else 0
            report["sync"][role] = last
            checks[role] = abs(now - last) < 90
        return True

    test("clients", pulls)

    def logs():
        data = json.loads(stack.cli("metrics", "show", "acquisition", "-o", "json"))[
            "acquisition"
        ]
        sources = [v["reads"] for k, v in data.items() if "caddy" in k.lower()]
        size = int(stack.proxy("stat", "-c", "%s", opts["access_log"]))
        progress.update(size=size, reads=sum(sources))
        if size > old.get("size", size):
            return bool(sources) and progress["reads"] != old.get("reads")
        return bool(sources) or not size

    test("logs", logs)

    def decisions():
        rows = (
            json.loads(stack.cli("decisions", "list", "--limit", "0", "-o", "json"))
            or []
        )
        active = [d for a in rows for d in a.get("decisions") or []]
        alerts = (
            json.loads(
                stack.cli(
                    "alerts", "list", "--since", "168h", "--limit", "0", "-o", "json"
                )
            )
            or []
        )
        aggregate, progress["last"], progress["fresh"] = summary(
            alerts, active, now, old.get("last")
        )
        report.update(aggregate)

        def chains():
            ok, synced = rules(stack, active)
            if ok:
                checks["sets"] = synced
            return ok

        test("chains", chains)
        return True

    test("history", decisions)
    return report, progress


def choose(checks, old, opts, now):
    failures = {
        k: old.get("failures", {}).get(k, 0) + 1
        for k, v in checks.items()
        if v is not True
    }
    confirmed = {k for k, n in failures.items() if n >= opts["confirmations"]}
    if (
        opts["repair"]
        and checks.get("routes")
        and checks.get("policy") is not False
        and checks.get("enforcement", True)
    ):
        for role, targets in (
            ("api", ("api", "appsec", "logs")),
            ("firewall", ("filter", "chains", "sets")),
            ("proxy", ("web",)),
        ):
            if role != "api" and not (checks.get("api") and checks.get("policy")):
                continue
            if role == "api" and checks.get("api") and not checks.get("policy"):
                continue
            if not any(
                k in confirmed and (checks[k] is False or k in ("api", "appsec"))
                for k in targets
            ):
                continue
            if (
                role in old.get("attempted", {})
                and now - old["attempted"][role] < opts["cooldown_minutes"] * 60
            ):
                continue
            if role in old.get("blocked", []):
                continue
            return failures, role
    return failures, None


def repair(stack, role):
    engine, name = stack.engine, stack.names[role]
    status = subprocess.run(
        [engine, "inspect", "--format", "{{.State.Status}}", name],
        check=True,
        capture_output=True,
        timeout=10,
    ).stdout.strip()
    require(status == b"running", "stopped or unavailable, defer to container recovery")
    if role == "proxy":
        config = "/etc/caddy/Caddyfile"
        candidate = json.loads(
            stack.proxy("caddy", "adapt", "--validate", "--config", config)
        )
        running = json.loads(
            stack.proxy("wget", "-qO-", "http://127.0.0.1:2019/config/")
        )
        require(candidate == running, "Caddyfile differs from running configuration")
        stack.proxy("caddy", "reload", "--force", "--config", config)
    else:
        if role == "api":
            stack.verify_files()
        subprocess.run(
            [engine, "restart", name], check=True, capture_output=True, timeout=90
        )
    time.sleep(20)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def notify(stack, body):
    doc = notification(yaml.safe_load(stack.sec("cat", stack.notice_path)), stack.ntfy)
    req = urllib.request.Request(
        doc["url"],
        body.encode(),
        headers={
            "Authorization": doc["headers"]["Authorization"],
            "Title": "CrowdSec",
            "Content-Type": "text/plain; charset=utf-8",
        },
    )
    with urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect()
    ).open(req, timeout=5) as response:
        require(200 <= response.status < 300, "notification not delivered")


def messages(stack, old, report, fresh, now):
    opts = stack.cfg["supervision"]
    if not (stack.ntfy["enabled"] and opts["smart_notifications"]):
        return
    pending = Counter(old.get("pending", {}))
    faults = {k for k, n in old["failures"].items() if n >= opts["confirmations"]}
    if report["checks"].get("hub") is False:
        faults.add("hub")
    previous = set(old.get("faults", []))
    if report.get("attempt"):
        pending[
            "Recupero "
            + report["attempt"]
            + (" da verificare" if faults else " riuscito")
        ] += 1
    for k in faults - previous:
        pending["Guasto " + k] += 1
    for k in previous - faults:
        if report["checks"].get(k):
            pending["Ripristino " + k] += 1
    old["faults"] = sorted(faults)
    if fresh.get("review"):
        pending["Possibili falsi positivi"] += fresh["review"]
    old["batch"] = old.get("batch", 0) + fresh.get("alert", 0)
    if (
        opts["daily_digest"]
        and old.get("day", now // 86400) != now // 86400
        and "days" in report
    ):
        day = datetime.fromtimestamp((now // 86400 - 1) * 86400, timezone.utc).date()
        pending[f"Eventi {day} UTC"] = report["days"][-2]
    if "days" in report or not opts["daily_digest"]:
        old["day"] = now // 86400
    # Cap the digest size on long outages, retaining aggregate counts.
    dated = sorted(k for k in pending if k.startswith("Eventi 20") and k.endswith(" UTC"))
    for key in dated[:-14]:
        pending["Eventi precedenti"] += pending.pop(key)
    if old["batch"] and now - old.get("sent", 0) >= 3600:
        pending["Eventi aggregati"] += old["batch"]
        old["batch"] = 0
    if pending:
        old.setdefault("pending_since", now)
    if old.get("retry_at", 0) > now + 3600:
        old["retry_at"] = now
    if pending and now >= old.get("retry_at", 0) and now - old.get("sent", 0) >= 120:
        try:
            notify(
                stack,
                "\n".join(f"{key} · {value}" for key, value in sorted(pending.items())),
            )
            pending.clear()
            old["sent"] = now
            for key in ("pending_since", "delivery_failures", "retry_at", "delivery_error"):
                old.pop(key, None)
        except Exception as exc:
            code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
            reason = f"http_{code}" if type(code) is int else "transport_or_config"
            failures = min(old.get("delivery_failures", 0) + 1, 6)
            retry = min(3600, 120 * 2 ** (failures - 1))
            old.update(delivery_failures=failures, retry_at=now + retry, delivery_error=reason)
            print("Notification deferred", reason, "retry_seconds", retry, flush=True)
    old["pending"] = dict(pending)
    report["checks"]["delivery"] = not bool(old.get("delivery_error"))
    report["delivery"] = dict(last_success=old.get("sent"), error=old.get("delivery_error"),
                              retry_at=old.get("retry_at"), since=old.get("pending_since"))


def publish(stack, report):
    stack.execute(
        "client",
        "sh",
        "-ec",
        """cd /app/data
umask 077
f=$(mktemp .security.XXXXXX)
trap 'rm -f "$f"' EXIT
cat > "$f"
mv -f "$f" security-report.json""",
        inp=json.dumps(report).encode(),
    )


# Elapsed intervals from the failed attempt. Legacy states keep their daily slot.
HUB_RETRY = (900, 3600)


def hub_due(old):
    if old.get("hub_hold") or old.get("hub_running"):
        return None
    return old.get("hub_retry") or old["hub"] + 86400


def refresh_hub(stack, state, old, now):
    from hub_update import upgrade

    old.update(hub=now, hub_running=True)
    old.pop("hub_retry", None)
    old.pop("hub_hold", None)
    save(state / "monitor.json", old)
    try:
        upgrade(stack, state)
    except Exception as exc:
        stage = getattr(exc, "hub_stage", "unknown")
        restore = getattr(exc, "hub_restore", "unknown")
        transient = isinstance(exc, (TimeoutError, subprocess.TimeoutExpired, ConnectionError)) or getattr(exc,"temporary",False) is True
        count = old.get("hub_attempts", 0) + 1
        reason = "temporary" if transient else "check" if stage in ("preflight", "validate", "verify") else "operation"
        old.update(hub_ok=False, hub_attempts=count, hub_stage=stage,
                   hub_restore=restore, hub_error=reason)
        if restore not in ("untouched", "verified") or stage in ("validate","verify","reload","commit") or (stage=="preflight" and not transient):
            old["hub_hold"] = True
        elif transient and count <= len(HUB_RETRY):
            old["hub_retry"] = int(time.time()) + HUB_RETRY[count - 1]
        print("Hub failed", stage, reason, restore, "attempt", count, flush=True)
    else:
        old.update(hub_ok=True, hub_success=int(time.time()), hub_attempts=0)
        for k in ("hub_stage", "hub_restore", "hub_error"):
            old.pop(k, None)
    old.pop("hub_running", None)
    save(state / "monitor.json", old)


def hub_status(old, report):
    if "hub_ok" not in old:
        return
    report["checks"]["hub"] = old["hub_ok"]
    report["hub"] = dict(at=old["hub"], success=old.get("hub_success"),
                         attempts=old.get("hub_attempts"), next=hub_due(old),
                         hold=bool(old.get("hub_hold")), stage=old.get("hub_stage"),
                         error=old.get("hub_error"), restore=old.get("hub_restore"))


def main(stack, state, action):
    if action == "pin-routes":
        stack.guards()
        count, key = live(stack)
        save(state / "routes.json", dict(key=key, count=count))
        print("Pinned", count, "protected routes")
        return
    opts = stack.cfg["supervision"]
    watch = state / "monitor.json"
    old = load(watch)
    now = int(time.time())
    report, progress = sample(stack, state, old, now)
    if action == "observe":
        print(json.dumps(report, indent=2))
        return
    manual = action == "update-hub"
    if manual:
        require(not (state/"maintenance").exists(), "maintenance active")
        require(all(report["checks"].values()), "preflight failed")
        refresh_hub(stack, state, old, now)
        report, _ = sample(stack, state, old, int(time.time()))
        hub_status(old, report)
        publish(stack, report)
        require(old["hub_ok"], "hub update failed, check local status")
        return
    if (state / "maintenance").exists():
        print("Maintenance active")
        return
    if old.get("at") and 0 <= now - old["at"] < 60:
        print("Recent sample, skipping duplicate")
        return
    if now - old.get("at", now) > 480:
        old["failures"] = {}
    old["at"] = now
    old["failures"], role = choose(report["checks"], old, opts, now)
    if role:
        old.setdefault("attempted", {})[role] = now
        old.setdefault("blocked", []).append(role)
        save(watch, old)
        print("Recovery", role, flush=True)
        try:
            repair(stack, role)
        except Exception:
            print("Recovery command failed", role)
        report, progress = sample(stack, state, old, int(time.time()))
        old["failures"] = {
            k: n
            for k, n in old["failures"].items()
            if report["checks"].get(k) is not True
        }
        report["attempt"] = role
    for r, keys in (
        ("api", ("api", "appsec", "logs")),
        ("firewall", ("chains", "filter", "sets")),
        ("proxy", ("web",)),
    ):
        if r in old.get("blocked", []) and all(
            report["checks"].get(k) is True
            for k in keys
            if k != "appsec" or stack.web["require_appsec"]
        ):
            old["blocked"].remove(r)
    old.setdefault("hub", now)
    if opts["hub_updates"]:
        if old.pop("hub_running", False):
            old.update(hub_hold=True, hub_ok=False, hub_stage="interrupted",
                       hub_error="operation", hub_restore="unknown")
        if "hub_success" not in old and (state / "hub.json").is_file():
            old["hub_success"] = load(state / "hub.json").get("at")
        due = hub_due(old)
        if due is not None and now >= due and not role and all(report["checks"].values()):
            if "hub_retry" not in old:
                old["hub_attempts"] = 0
            refresh_hub(stack, state, old, now)
            report, progress = sample(stack, state, old, int(time.time()))
        hub_status(old, report)
        if old.get("hub_ok") is False:
            old["failures"]["hub"] = old.get("hub_attempts", 1)
    fresh = progress.pop("fresh", {})
    old.update(progress)
    messages(stack, old, report, fresh, now)
    save(watch, old)
    publish(stack, report)
    print("Checks", json.dumps(report["checks"], sort_keys=True))
