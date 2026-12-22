"""Read-only summaries of normalized observations already collected by CrowdSec."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from ipaddress import ip_address
from typing import Any

WINDOW_MINUTES = 15
WINDOW_SECONDS = WINDOW_MINUTES * 60


def normalize_ip(value: Any) -> str | None:
    if not isinstance(value, str) or "%" in value:
        return None
    try:
        addr = ip_address(value.strip())
    except ValueError:
        return None
    return str(getattr(addr, "ipv4_mapped", None) or addr)


def _timestamp(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def summarize_activity(alerts, now):
    by_source = defaultdict(list)
    groups = defaultdict(list)
    for alert in alerts:
        ip = alert.get("source_ip")
        when = _timestamp(alert.get("created_at"))
        if ip is None or when is None or not now - 86400 <= when <= now:
            continue
        raw_scenario = alert.get("scenario")
        scenario = raw_scenario.strip()[:140] if isinstance(raw_scenario, str) else ""
        row = {"ts": int(when), "scenario": scenario}
        by_source[ip].append(row)
        if scenario and scenario.lower() != "unknown":
            groups[(scenario, int(when) // WINDOW_SECONDS)].append(ip)

    sources = []
    for ip, rows in by_source.items():
        ordered = sorted(rows, key=lambda row: row["ts"], reverse=True)
        scenarios = Counter(row["scenario"] for row in ordered if row["scenario"])
        sources.append({
            "ip": ip,
            "count": len(ordered),
            "first": ordered[-1]["ts"],
            "last": ordered[0]["ts"],
            "scenarios": [{"name": name, "count": count} for name, count in scenarios.most_common(8)],
            "recent": ordered[:8],
        })
    sources.sort(key=lambda row: (-row["count"], -row["last"], row["ip"]))

    bursts = []
    for (scenario, bucket), addresses in groups.items():
        distinct = len(set(addresses))
        if len(addresses) >= 3 and distinct >= 2:
            bursts.append({
                "scenario": scenario, "start": bucket * WINDOW_SECONDS,
                "count": len(addresses), "source_count": distinct,
            })
    bursts.sort(key=lambda row: (-row["count"], -row["start"], row["scenario"]))
    return {"sources": sources, "bursts": bursts[:8], "window_minutes": WINDOW_MINUTES}
