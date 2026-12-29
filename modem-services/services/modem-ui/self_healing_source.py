from __future__ import annotations
import re

import asyncio
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import base64
import docker_source
import system_source

STATE_DIR = Path(os.environ.get("SELF_HEALING_STATE_DIR", "/self-healing/state"))
LOG_FILE = Path(os.environ.get("SELF_HEALING_LOG", "/self-healing/logs/healing.log"))


def _redact_probe_error(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"([a-z][a-z0-9+.-]*://)[^/\s@]+@", r"\1[redacted]@", text, flags=re.I)
    text = re.sub(r"(authorization\s*:\s*|(?:bearer|basic)\s+)[^\n]+", r"\1[redacted]", text, flags=re.I)
    # Quoted values may contain spaces. Also redact query-string credentials.
    text = re.sub(r"((?:password|passwd|pass|token|secret|api[_-]?key|cookie)[\"' ]*[:=]\s*)(?:\"[^\"\n]*\"|'[^'\n]*'|[^&\s<>]+)", r"\1[redacted]", text, flags=re.I)
    return text


def _decode_probe_record(value: str, limit: int) -> str | None:
    if len(value) > ((limit + 2) // 3) * 4:
        return None
    try:
        return base64.b64decode(value, validate=True)[:limit].decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return None


def _parse_probe_errors(probe: dict, last_cycle_ts: float | None, now: float) -> list[dict]:
    rows = []
    fresh = last_cycle_ts is not None and 0 <= now - last_cycle_ts <= 360
    for key, value in probe.items():
        if not key.startswith("probe_error.") or len(rows) >= 32:
            continue
        name = key.removeprefix("probe_error.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name):
            continue
        raw = _decode_probe_record(value, 16385)
        if raw is None:
            continue
        text = _redact_probe_error(raw)
        stamp = re.search(r"^ObservedUTC=(.+)$", text, re.M)
        meta = re.search(r"^Check=([^ ]+) Type=([^ ]+) Target=(.*)$", text, re.M)
        reason = re.search(r"^Reason=(.*)$", text, re.M)
        if not stamp or not meta or meta[1] != name:
            continue
        try:
            observed = datetime.fromisoformat(stamp[1].replace("Z", "+00:00")).timestamp()
        except (ValueError, OverflowError):
            continue
        current = _decode_probe_record(probe.get("probe_status." + name, ""), 256) or ""
        rc = current.split("|", 1)[0].strip()
        try:
            changed = float(probe.get("probe_status_ts." + name, "0"))
        except (TypeError, ValueError):
            changed = 0
        status = "unknown"
        if fresh and last_cycle_ts >= observed - 2:
            if rc == "1":
                status = "failing"
            elif rc == "0" and changed >= observed - 2:
                status = "recovered"
            elif rc == "3":
                status = "maintenance"
            elif rc == "2":
                status = "pending"
        rows.append({"check": name, "type": meta[2], "target": meta[3],
                     "observed_at": stamp[1], "observed_ts": observed,
                     "reason": reason[1] if reason else "errore sonda",
                     "status": status, "status_observed_ts": last_cycle_ts if fresh else None,
                     "detail": text, "truncated": len(raw.encode("utf-8")) >= 16384})
    return sorted(rows, key=lambda row: row["observed_ts"], reverse=True)


def _read(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
        return value or None
    except Exception:
        return None


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except Exception:
        return None


def _tail_file(path: Path, lines: int) -> list[str]:
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 524288))
            text = f.read().decode("utf-8", errors="replace")
        return [x for x in text.splitlines() if x.strip()][-lines:]
    except Exception:
        return []


def _state_value(name: str) -> str | None:
    return _read(STATE_DIR / name)


def _as_int(v: str | None) -> int | None:
    if v is None:
        return None
    m = re.search(r"-?\d+", v)
    return int(m.group(0)) if m else None


def _classify(line: str) -> str:
    low = line.lower()
    if any(x in low for x in ("error", "errore", "crit", "failed", "fallito", " ko", "[err")):
        return "bad"
    if any(x in low for x in ("warn", "warning", "degrad", "retry", "tentativo", "remediation", "restart", "riavv")):
        return "warn"
    if any(x in low for x in ("recovery", "riprist", "healthy", " ok", "success", "recuper")):
        return "good"
    return "info"


def _events(lines: list[str], limit: int = 10) -> list[dict[str, str]]:
    return [{"line": line, "level": _classify(line)} for line in lines[-limit:]]


def _parse_kv(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key:
            out[key] = value.strip()
    return out


async def _container_probe() -> dict[str, str]:
    """Legge lo stato dall'interno di self-healing tramite Docker exec.

    Non espone exec al browser: il comando è fisso e di sola lettura. Questo
    rende la diagnostica indipendente dai bind mount di modem-ui e permette di
    leggere anche /tmp/self-healing/last-cycle, usato dall'healthcheck reale.
    """
    script = r'''
flat() { if [ -r "$1" ]; then tr '\n' '|' < "$1" | sed 's/|*$//'; fi; }
echo "last_cycle_ts=$(stat -c %Y /tmp/self-healing/last-cycle 2>/dev/null || true)"
echo "last_heartbeat=$(flat /var/lib/self-healing/last-heartbeat)"
echo "last_observed_status=$(flat /var/lib/self-healing/last-observed-status)"
echo "last_summary_status=$(flat /var/lib/self-healing/last-summary-status)"
echo "network_egress=$(flat /var/lib/self-healing/network-egress.state)"
echo "watchdog_state=$(flat /var/lib/self-healing/watchdog.state)"
echo "max_age=${HEALTH_MAX_AGE_SECONDS:-240}"
echo "restart_cooldown=${RESTART_COOLDOWN_SECONDS:-150}"
echo "watchdog_ts=$(stat -c %Y /var/lib/self-healing/watchdog.state 2>/dev/null || true)"
echo "last_public_ip=$(flat /var/lib/self-healing/last-public-ip)"
echo "last_ip_change_ts=$(flat /var/lib/self-healing/last-ip-change-ts)"
if [ -r /self-healing/config/checks.conf ]; then
  echo "check_targets=$(awk -F'|' '$1 !~ /^#/ && ($2 == "container_healthy" || $2 == "container_running") {print $1 ":" $3}' /self-healing/config/checks.conf | tr '\n' ',')"
fi
# Fixed paths only. Bounded read, no symlink traversal or browser-supplied paths.
if [ ! -L /var/lib/self-healing/probe-failures ]; then
  count=0
  for f in /var/lib/self-healing/probe-failures/*.log; do
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    n=$(basename "$f" .log)
    case "$n" in ''|*[!A-Za-z0-9_.-]*) continue;; esac
    [ "${#n}" -le 100 ] || continue
    count=$((count+1)); [ "$count" -le 32 ] || break
    printf 'probe_error.%s=' "$n"
    head -c 16385 "$f" | base64 | tr -d '\n'; printf '\n'
    status="/var/lib/self-healing/check-status.$n"
    if [ -f "$status" ] && [ ! -L "$status" ]; then
      printf 'probe_status.%s=' "$n"; head -c 256 "$status" | base64 | tr -d '\n'; printf '\n'
      echo "probe_status_ts.$n=$(stat -c %Y "$status" 2>/dev/null || true)"
    fi
  done
  echo 'probe_errors_available=1'
fi
if pgrep -f '[w]atchdog.sh'  >/dev/null 2>&1; then echo 'watchdog_process=running'; else echo 'watchdog_process=stopped'; fi
for f in /var/lib/self-healing/*.attempt-count /var/lib/self-healing/*.current-level /var/lib/self-healing/cooldown.*; do
  [ -f "$f" ] && [ ! -L "$f" ] || continue
  n=${f##*/}
  case "$n" in ''|*[!A-Za-z0-9_.-]*) continue;; esac
  case "$n" in
    *.attempt-count) field="attempt.${n%.attempt-count}";;
    *.current-level) field="level.${n%.current-level}";;
    cooldown.*) field="$n";;
  esac
  v=$(head -c 16 "$f")
  case "$v" in ''|*[!0-9]*) continue;; esac
  echo "$field=$v"
done
'''
    try:
        result = await docker_source.exec_command("self-healing", ["/bin/sh", "-lc", script], timeout_s=8)
        if result.get("exit_code") not in (0, None):
            return {}
        return _parse_kv(str(result.get("output") or ""))
    except Exception:
        return {}


def _parse_log_ts(line: str) -> float | None:
    # Docker --timestamps prefix, sempre UTC.
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?Z\s+", line)
    if m:
        try:
            return datetime.fromisoformat(m.group(1)).replace(tzinfo=timezone.utc).timestamp()
        except Exception:
            pass
    # Fallback al timestamp applicativo locale. Per l'age basta che sia coerente
    # con il timezone del container/host; datetime.timestamp usa il TZ locale.
    m = re.search(r"\[(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}:\d{2})\]", line)
    if m:
        try:
            return datetime.strptime(f"{m.group(1)} {m.group(2)}", "%d/%m/%Y %H:%M:%S").timestamp()
        except Exception:
            pass
    return None


def _latest_cycle_from_log(lines: list[str]) -> float | None:
    for line in reversed(lines):
        low = line.lower()
        if "ciclo completato" in low or "ciclo di check avviato" in low:
            ts = _parse_log_ts(line)
            if ts is not None:
                return ts
    return None


def _public_ip_from_log(lines: list[str]) -> str | None:
    ip_re = re.compile(r"(?<!\d)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?!\d)")
    for line in reversed(lines):
        low = line.lower()
        if "ip pubblico" in low or "public ip" in low or "ip change" in low or "ip cambi" in low:
            m = ip_re.search(line)
            if m:
                return m.group(0)
    return None


def _supervision(probe, last, container_ok, now):
    """Stato corrente dell'orchestratore r10, indipendente dalla profondità del log."""
    def number(key, default=0):
        raw = str(probe.get(key, ""))
        return int(raw) if re.fullmatch(r"[0-9]{1,12}", raw) else default

    max_age = number("max_age", 240)
    fresh = last is not None and 0 <= now - last < max_age
    watch = dict(pair.split("=", 1) for pair in re.split(r"[|\n]", probe.get("watchdog_state", "")) if "=" in pair)
    watch_state = watch.get("network_state", "UNKNOWN")
    watch_fresh = 0 <= now - number("watchdog_ts") < max_age
    proc = probe.get("watchdog_process")
    watch_ok = (watch_state == "OK" and watch_fresh) if proc == "running" else (False if proc == "stopped" else None)
    if proc == "stopped":
        watch_state = "Fermo"
    elif proc != "running" or not watch_fresh:
        watch_state = "N/D"

    net = (probe.get("network_egress") or "").split()
    network = net[1] if len(net) == 6 and net[0] == "v1" else "UNKNOWN"
    observed = int(net[5]) if len(net) == 6 and re.fullmatch(r"[0-9]{1,12}", net[5]) else 0
    net_fresh = 0 <= now - observed < max_age
    if not fresh or not net_fresh or network not in {"OK", "SLOW", "SUSPECT", "UNREACHABLE", "RECOVERING"}:
        network = "UNKNOWN"
    net_ok = None if network == "UNKNOWN" else network == "OK"
    record = (probe.get("last_observed_status") or "").split(";")
    fields = dict(p.split("=", 1) for p in record[1:] if "=" in p)
    def names(key):
        return [s for s in fields.get(key, "").split(",") if re.fullmatch("[a-zA-Z0-9_.-]{1,100}", s)]
    failed, pending = names("KO"), names("ND")
    complete = fresh and network != "UNKNOWN" and record[0] == network and "KO" in fields and "ND" in fields
    cooldown = number("restart_cooldown", 150)
    remaining = {k[9:]: int(number(k) + cooldown - now + .999)
                 for k in probe if k.startswith("cooldown.") and 0 <= now - number(k) < cooldown}
    attempts = {k[8:]: number(k) for k in probe if k.startswith("attempt.") and number(k) > 0}
    levels = [number(k) for k in probe if k.startswith("level.") and 1 <= number(k) <= 4]
    if not container_ok or network == "UNREACHABLE" or watch_ok is False or (complete and failed):
        overall = "problem"
    elif not complete or not net_ok or not watch_ok or pending:
        overall = "pending"
    else:
        overall = "ok"
    return dict(overall=overall, network_ok=net_ok, network_state=network,
                watchdog_ok=watch_ok, watchdog_state=watch_state,
                level="L" + str(max(levels, default=1 if failed else 0)) if complete else "N/D",
                failure_counts=attempts if complete else {}, cooldowns=remaining if complete else {},
                failed_checks=failed if complete else [], pending_checks=pending if complete else [],
                cycle_verified=complete)


async def snapshot(tail: int = 18) -> dict[str, Any]:
    tail = max(5, min(int(tail), 200))

    # Fallback per i test senza catalogo.
    # MONITORED_CONTAINERS contiene nomi container separati da virgola.
    monitored_containers = [
        x.strip()
        for x in os.getenv("SELF_HEALING_MONITORED", "").split(",")
        if x.strip()
    ]

    # REMOTE_SAFE_CRITICAL_CHECKS può arrivare separato da spazi o virgole
    # e comprende sia container sia check logici (es. porta-443).
    critical_checks = [
        x.strip()
        for x in re.split(r"[\s,]+", os.getenv("SELF_HEALING_CRITICAL", "").strip())
        if x.strip()
    ]

    def _env_int(name: str, default: int) -> int:
        try:
            return int(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            return default

    autoheal_interval = _env_int("AUTOHEAL_INTERVAL", 60)
    autoheal_start_period = _env_int("AUTOHEAL_START_PERIOD", 300)

    # 1) Bind mount, quando configurato.
    state: dict[str, Any] = {
        "last_heartbeat": _state_value("last-heartbeat"),
        "last_observed_status": _state_value("last-observed-status"),
        "last_summary_status": _state_value("last-summary-status"),
        "network_egress": _state_value("network-egress.state"),
        "watchdog": _state_value("watchdog.state"),
        "last_public_ip": _state_value("last-public-ip"),
        "last_ip_change_ts": _state_value("last-ip-change-ts"),
        "last_notified_summary": _state_value("last-notified-summary"),
        "summary_debounce": _state_value("summary-debounce"),
    }
    # I vecchi *.failure-count non appartengono alla macchina a stati attuale.
    # In assenza della sonda non deduciamo dati correnti dai vecchi file.
    # 2) Stato reale dentro il container. È la sorgente più autorevole e
    # comprende /tmp/self-healing/last-cycle, che non è persistito nel bind.
    probe = await _container_probe()
    if probe:
        mapping = {
            "last_heartbeat": "last_heartbeat",
            "last_observed_status": "last_observed_status",
            "last_summary_status": "last_summary_status",
            "network_egress": "network_egress",
            "watchdog_state": "watchdog",
            "last_public_ip": "last_public_ip",
            "last_ip_change_ts": "last_ip_change_ts",
        }
        for src, dst in mapping.items():
            if probe.get(src):
                state[dst] = probe[src]
    # checks.conf is reread by the supervisor at every cycle; the container
    # environment may be older than that file. Report the effective union.
    check_targets = {}
    for pair in probe.get("check_targets", "").split(","):
        check, separator, target = pair.partition(":")
        if separator and re.fullmatch(r"[A-Za-z0-9_.-]+", check) and re.fullmatch(r"[A-Za-z0-9_.-]+", target):
            check_targets[check] = target
    if docker_source.catalog.SERVICES:
        check_targets = {row["check"]: role for role, row in docker_source.catalog.SERVICES.items()
                         if row["probe"] != "off"}
        monitored_containers = []
        critical_checks = [row["check"] for row in docker_source.catalog.SERVICES.values()
                           if "critical" in row["flags"] and row["probe"] != "off"]
    monitored_containers = sorted(set(monitored_containers) | set(check_targets.values()))
    critical_containers = sorted({target for check, target in check_targets.items() if check in critical_checks or target in critical_checks})

    # 3) Log: file bind se presente, altrimenti Docker logs.
    lines = await asyncio.to_thread(_tail_file, LOG_FILE, max(tail, 80))
    source = "healing.log"
    if not lines:
        try:
            d = await docker_source.container_logs("self-healing", max(tail, 120))
            lines = [x for x in str(d.get("logs") or "").splitlines() if x.strip()][-max(tail, 120):]
            source = "docker logs"
        except Exception:
            lines = []

    lines = [re.sub(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s+", "", x) for x in lines]
    # Ultimo ciclo: prima /tmp/last-cycle dal container, poi mount, poi log.
    last_cycle_ts: float | None = None
    try:
        if probe.get("last_cycle_ts"):
            last_cycle_ts = float(probe["last_cycle_ts"])
    except Exception:
        last_cycle_ts = None
    if not last_cycle_ts:
        last_cycle_ts = _mtime(STATE_DIR / "last-cycle") or _mtime(STATE_DIR / "last-heartbeat")
    if not last_cycle_ts:
        last_cycle_ts = _latest_cycle_from_log(lines)
    age = max(0.0, time.time() - last_cycle_ts) if last_cycle_ts else None

    container_ok = False
    container_state = "unknown"
    try:
        services = await docker_source.list_services()
        row = next((x for x in services.get("services", []) if x.get("name") == "self-healing"), None)
        if row:
            container_state = row.get("health") or row.get("state") or "unknown"
            container_ok = row.get("state") == "running" and row.get("health") == "healthy"
    except Exception:
        pass

    now = time.time()
    status = _supervision(probe, last_cycle_ts, container_ok, now)
    net_value = status["network_state"]
    watchdog_value = status["watchdog_state"]
    proc = probe.get("watchdog_process")

    public_ip = state.get("last_public_ip") or _public_ip_from_log(lines)
    public_ip_source = "self-healing" if public_ip else None
    # Se il self-healing non ha ancora scritto last-public-ip, la WAN mobile
    # fornisce comunque un valore operativo utile (nel tuo setup è wwan0).
    if not public_ip:
        try:
            net = await system_source.get_network_summary()
            wan = next((x for x in net.get("interfaces", []) if x.get("name") == os.getenv("WWAN_INTERFACE","wwan0") and x.get("present")), None)
            if wan:
                addr = next((a.get("address") for a in wan.get("addresses", []) if a.get("family") == "inet" and a.get("address")), None)
                if addr:
                    public_ip = addr
                    public_ip_source = os.getenv("WWAN_INTERFACE","wwan0")
        except Exception:
            pass

    has_mount = any(v for v in state.values())
    available = bool(container_ok or lines or probe or has_mount)
    state["network_egress"] = net_value or state.get("network_egress")
    state["watchdog"] = watchdog_value or state.get("watchdog")
    state["last_public_ip"] = public_ip

    return {
        "available": available,
        "container_ok": container_ok,
        "container_state": container_state,
        **status,
        "last_cycle_ts": last_cycle_ts,
        "last_cycle_age_s": age,
        "watchdog_process": proc,
        "public_ip": public_ip,
        "public_ip_source": public_ip_source,
        "state": state,
        "log_source": source,
        "state_source": "container" if probe else ("bind-mount" if has_mount else "log" if lines else "unavailable"),

        # Supervisione / Autoheal: usati dalla WebUI per distinguere
        # monitoraggio, copertura Docker Health e criticità L4.
        "monitored_containers": monitored_containers,
        "monitored_count": len(monitored_containers),
        "monitoring_source": "environment + checks.conf" if check_targets else "environment",
        "critical_containers": critical_containers,
        "critical_checks": critical_checks,
        "critical_count": len(critical_checks),
        "autoheal_interval": autoheal_interval,
        "autoheal_start_period": autoheal_start_period,

        "probe_errors": _parse_probe_errors(probe, last_cycle_ts, time.time()),
        "probe_errors_available": probe.get("probe_errors_available") == "1",
        "events": _events(lines[-tail:], min(tail, 12)),
        "log": "\n".join(lines[-tail:]),
        "ts": time.time(),
    }

_overview_lock=asyncio.Lock()
_overview_at=0.0
_overview_epoch=0
_overview_value=None

async def overview():
    global _overview_at,_overview_value
    async with _overview_lock:
        if _overview_value is not None and time.monotonic()-_overview_at<3:
            return _overview_value
        epoch=_overview_epoch
        data=await snapshot(12)
        keys=('available','container_ok','overall','level','last_cycle_age_s',
              'network_state','network_ok','watchdog_state','watchdog_ok',
              'monitored_containers','critical_containers','critical_checks','ts')
        result={k:data[k] for k in keys if k in data}
        result['events']=data.get('events',[])[-6:]
        if epoch==_overview_epoch and data.get('available') and data.get('container_ok'):
            _overview_value=result
            _overview_at=time.monotonic()
        return result

def invalidate_overview():
    global _overview_value,_overview_epoch
    _overview_value=None
    _overview_epoch+=1
