"""Pure policy rendering. No engine access or credential persistence."""

import ipaddress
import json
import re
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
SCENARIO = "crowdsecurity/http-crawl-non_statics"
MARKER = "# pdm managed web v1"
NAME = r"[a-zA-Z0-9][a-zA-Z0-9_.-]*"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def seconds(value):
    match = re.fullmatch(r"([1-9][0-9]{0,4})([smh])", str(value))
    require(match, "invalid duration")
    n = int(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]]
    require(10 <= n <= 604800, "duration outside 10s .. 168h")
    return n


def validate(cfg):
    template = yaml.safe_load((HERE / "policy.example.yaml").read_bytes())
    cfg.setdefault("supervision", template["supervision"])
    v = cfg["supervision"]
    for k in ("repair", "smart_notifications", "daily_digest", "hub_updates"):
        require(type(v[k]) is bool, "expected boolean")
    for k, a, b in (
        ("confirmations", 2, 10),
        ("cooldown_minutes", 10, 1440),
        ("appsec_port", 1, 65535),
    ):
        require(type(v[k]) is int and a <= v[k] <= b, "invalid supervision setting")
    require(
        re.fullmatch(r"/var/log/[a-zA-Z0-9_./-]+", v["access_log"])
        and ".." not in v["access_log"],
        "invalid log path",
    )
    require(set(cfg) == set(template) and cfg["schema"] == 1, "invalid policy schema")
    for section, sample in template.items():
        if isinstance(sample, dict):
            require(
                set(sample) == set(cfg[section]), "unknown or missing key in " + section
            )
    require(cfg["engine"] in ("podman", "docker"), "unsupported engine")
    w, f, m, n = [cfg[k] for k in ("web", "firewall", "mail", "notifications")]
    for item in (w["require_appsec"], m["enabled"], n["enabled"]):
        require(type(item) is bool, "expected boolean")
    for token in (
        *cfg["containers"].values(),
        w["identity"],
        f["identity"],
        m["parser"],
        n["name"],
        n["file"],
    ):
        require(re.fullmatch(NAME, token), "invalid identifier")
    for host in (m["hostname"], n["hostname"]):
        require(
            re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", host),
            "invalid hostname",
        )
    require(
        re.fullmatch(r"/config/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.caddy", w["key_file"]),
        "invalid key path",
    )
    require(
        w["identity"] != f["identity"] and len(set(cfg["containers"].values())) == 4,
        "duplicate identity",
    )
    require(
        w["scenarios"] in ([], [SCENARIO]),
        "only the reviewed crawl scenario can be web-only",
    )
    durations = list(map(seconds, w["durations"]))
    require(
        1 <= len(durations) <= 8 and durations == sorted(durations),
        "invalid duration ladder",
    )
    for value in (w["window"], w["fallback"], n["wait"]):
        seconds(value)
    require(
        type(w["minimum_handlers"]) is int and w["minimum_handlers"] >= 1,
        "missing coverage",
    )
    require({"INPUT", "FORWARD"} <= set(f["chains"]), "missing firewall chain")
    require(
        n["file"].endswith(".yaml")
        and n["title"].isprintable()
        and 1 <= n["batch"] <= 100,
        "invalid notification",
    )
    return cfg


def profiles(old, cfg):
    """Preserve native network rules and comments, including custom durations."""
    w, n = cfg["web"], cfg["notifications"]
    if cfg.get("supervision", {}).get("smart_notifications"):
        n = dict(n, enabled=False)
    original = old
    # Recognize the previous installation's versioned prefix only.
    if re.fullmatch(r"# [\w-]+ managed web v1", old.splitlines()[0]):
        head, sep, old = old.partition("\n---\n")
        rule = yaml.safe_load(head)
        require(
            sep
            and rule["name"].endswith("_web_crawl")
            and rule["decisions"][0]["type"] == "throttle"
            and SCENARIO in rule["filters"][0],
            "unexpected managed rule",
        )
    old = re.sub(r"(?m)^notifications: \[[\w.-]+\] # [\w-]+ managed\n", "", old)
    native = list(yaml.safe_load_all(old))
    require(
        all(
            p
            and "notifications" not in p
            and p.get("on_success") == "break"
            and [d["type"] for d in p["decisions"]] == ["ban"]
            for p in native
        ),
        "review custom profiles before migration",
    )
    require(
        {"default_ip_remediation", "default_range_remediation"}
        <= {p["name"] for p in native},
        "missing IP or range fallback",
    )
    result = old
    if n["enabled"]:
        result = re.sub(
            r"(?m)^on_success: break *$",
            f"notifications: [{n['name']}] # pdm managed\non_success: break",
            old,
        )
    if w["scenarios"]:
        count = f'GetDecisionsSinceCount(Alert.GetValue(), "{w["window"]}", Alert.GetScenario())'
        steps = w["durations"]
        expr = "".join(
            f'{count} == {i} ? "{d}" : ' for i, d in enumerate(steps[:-1])
        ) + json.dumps(steps[-1])
        web = {
            "name": "pdm_web_crawl",
            "filters": [
                f'Alert.Remediation == true && Alert.GetScope() == "Ip" && Alert.GetScenario() == "{SCENARIO}"'
            ],
            "decisions": [{"type": "throttle", "duration": w["fallback"]}],
            "duration_expr": expr,
            "on_error": "continue",
            "on_success": "break",
        }
        if n["enabled"]:
            web["notifications"] = [n["name"]]
        result = (
            MARKER
            + "\n"
            + yaml.safe_dump(web, sort_keys=False, width=9999)
            + "---\n"
            + result
        )
    docs = list(yaml.safe_load_all(result))
    if n["enabled"]:
        require(
            all(p.pop("notifications", None) == [n["name"]] for p in docs),
            "missing notifications",
        )
    require(docs[int(bool(w["scenarios"])) :] == native, "network rules changed")
    # Keep an already equivalent deployment byte-for-byte, including its local name.
    before = list(yaml.safe_load_all(original))
    if w["scenarios"] and len(before) == len(native) + 1:
        before[0]["name"] = "pdm_web_crawl"
    return original if before == list(yaml.safe_load_all(result)) else result


def notification(doc, n):
    require(
        doc["name"] == n["name"] and doc["type"] == "http" and doc["method"] == "POST",
        "unexpected notification provider",
    )
    require(
        doc["url"].startswith("https://" + n["hostname"] + "/")
        and doc["headers"]["Authorization"].startswith("Bearer "),
        "unexpected notification target",
    )
    doc.update(group_wait=n["wait"], group_threshold=n["batch"])
    doc["headers"].update(
        {"Title": n["title"], "Content-Type": "text/plain; charset=utf-8"}
    )
    doc["format"] = (
        '{{range .}}{{range .Decisions}}{{.Type}} | {{.Duration}}{{"\\n"}}{{end}}{{end}}'
    )
    return doc


def avatar(m):
    return (
        (HERE / "avatar.yaml.in")
        .read_text()
        .replace("HOSTNAME", m["hostname"])
        .replace("PARSER_NAME", m["parser"])
    )


def decisions(cli):
    rows = json.loads(cli("decisions", "list", "--limit", "0", "-o", "json")) or []
    return [d for row in rows for d in (row.get("decisions") or [])]


def local_web(d):
    return (
        d.get("origin") == "crowdsec"
        and d.get("type") == "throttle"
        and d.get("scenario") == SCENARIO
        and d.get("scope", "").lower() == "ip"
    )


def revoke(cli, ident, address):
    found = [d for d in decisions(cli) if str(d["id"]) == str(int(ident))]
    require(
        len(found) == 1
        and local_web(found[0])
        and ipaddress.ip_address(found[0]["value"]) == ipaddress.ip_address(address),
        "refusing non-matching web decision",
    )
    cli("decisions", "delete", "--id", str(int(ident)))
    require(
        all(str(d["id"]) != str(int(ident)) for d in decisions(cli)),
        "decision still present",
    )
