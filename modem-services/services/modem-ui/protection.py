"""Small fixed-schema projection. Never return the raw supervisor file."""

import json
import time

CHECKS = "api appsec web filter clients routes logs chains sets policy enforcement history delivery hub".split()
CATEGORIES = ("HTTP", "Crawl", "SSH", "AppSec", "Scansione", "Brute force", "Altro")
APPS = ("Nextcloud", "Home Assistant", "NetBird", "Vaultwarden", "Mail", "Immich")


def read(path):
    def number(x):
        if type(x) is not int or x < 0:
            raise ValueError()
        return x

    def select(data, keys):
        return {k: number(data[k]) for k in keys if k in data}

    try:
        if path.is_symlink() or path.stat().st_size > 32768:
            raise ValueError()
        data = json.loads(path.read_bytes())
        at = number(data["at"])
        if not -30 <= time.time() - at <= 360:
            return dict(available=False, stale=True)
        checks = {
            k: data["checks"][k]
            for k in CHECKS
            if k in data["checks"] and type(data["checks"][k]) in (bool, type(None))
        }
        if "api" not in checks:
            raise ValueError()
        result = dict(
            available=True,
            at=at,
            checks=checks,
            sync=select(data["sync"], ("web", "filter")),
        )
        hub = data.get("hub")
        if "hub" in checks and type(hub) is dict:
            safe = {k:v for k in ("at","success","next","attempts")
                    if type(v:=hub.get(k)) is int and 0 <= v < 2**40}
            safe["hold"] = hub.get("hold") is True
            for key, allowed in (
                ("stage", "preflight snapshot index preview upgrade validate reload verify commit interrupted unknown"),
                ("error", "temporary check operation"),
                ("restore", "untouched verified unknown failed"),
            ):
                if hub.get(key) in allowed.split():
                    safe[key]=hub[key]
            result["hub"]=safe
        if checks.get("history"):
            days = [number(x) for x in data["days"]]
            if len(days) != 7:
                raise ValueError()
            blocks = [
                dict(kind=b["kind"], reason=b["reason"], expires=number(b["expires"]))
                for b in data["blocks"][:20]
                if b["kind"] in ("web", "firewall") and b["reason"] in CATEGORIES
            ]
            result.update(
                days=days,
                web=number(data["web"]),
                firewall=number(data["firewall"]),
                blocks=blocks,
                categories=select(data["categories"], CATEGORIES),
                review=select(data["review"], APPS),
            )
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return dict(available=False)
