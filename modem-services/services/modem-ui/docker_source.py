"""Accesso ristretto al Docker Engine per amministrare lo stack modem-services.

Non espone mai un proxy Docker generico al browser. Tutte le operazioni sono
vincolate all'allow-list dei container dello stack.
"""
from __future__ import annotations

import asyncio
import time
import service_catalog as catalog
import http.client
import json
import logging
import os
import socket
import urllib.parse
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger("modem.docker")

DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
DOCKER_TIMEOUT = float(os.environ.get("DOCKER_TIMEOUT", "6"))

# Empty registry means no container access, including outside Compose.
MANAGED_CONTAINERS = catalog.roles("view")
CRITICAL_CONTAINERS = frozenset(catalog.roles("critical"))
ACTION_CONTAINERS = RESTART_CONTAINERS = frozenset()
if os.getenv("PDM_ACTIONS") == "true":
    ACTION_CONTAINERS = frozenset(catalog.roles("action"))
    RESTART_CONTAINERS = frozenset(catalog.roles("restart"))


class DockerError(RuntimeError):
    pass


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self.sock = sock


@dataclass
class DockerResponse:
    status: int
    body: bytes

    def json(self):
        if not self.body:
            return None
        return json.loads(self.body.decode("utf-8", errors="replace"))


def _request_sync(
    method: str,
    path: str,
    body: bytes | None = None,
    timeout: float | None = None,
) -> DockerResponse:
    if not os.path.exists(DOCKER_SOCKET):
        raise DockerError(f"socket Docker non disponibile: {DOCKER_SOCKET}")
    conn = UnixHTTPConnection(DOCKER_SOCKET, timeout or DOCKER_TIMEOUT)
    try:
        headers = {"Host": "localhost"}
        if body is not None:
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        if resp.status >= 400:
            detail = data.decode(errors="replace").strip()
            raise DockerError(f"Docker API {method} {path}: HTTP {resp.status} {detail}")
        return DockerResponse(resp.status, data)
    except (OSError, http.client.HTTPException) as exc:
        raise DockerError(f"Docker API non raggiungibile: {exc}") from exc
    finally:
        conn.close()


async def _request(
    method: str,
    path: str,
    body: bytes | None = None,
    timeout: float | None = None,
) -> DockerResponse:
    return await asyncio.to_thread(_request_sync, method, path, body, timeout)


def _name_of(item: dict) -> str:
    names = item.get("Names") or []
    if names:
        return str(names[0]).lstrip("/")
    return str(item.get("Id", ""))[:12]


def _health_from_status(status: str) -> str | None:
    lower = (status or "").lower()
    if "(healthy)" in lower:
        return "healthy"
    if "(unhealthy)" in lower:
        return "unhealthy"
    if "(health: starting)" in lower or "health: starting" in lower:
        return "starting"
    return None


def _service_health(item: dict) -> str | None:
    # Podman espone la salute separatamente dalla durata di esecuzione.
    raw = item.get("Health")
    if isinstance(raw, dict):
        raw = raw.get("Status")
    value = str(raw or "").strip().lower()
    if value in ("healthy", "starting", "unhealthy"):
        return value
    if value == "none":
        return None
    return _health_from_status(str(item.get("Status") or ""))


def _safe_name(name: str, *, action: str | None = None) -> str:
    if name not in MANAGED_CONTAINERS:
        raise DockerError(f"container '{name}' non gestito da modem-ui")
    if action in {"start", "stop"} and name not in ACTION_CONTAINERS:
        raise DockerError(f"azione {action} non consentita sul container '{name}'")
    if action == "restart" and name not in RESTART_CONTAINERS:
        raise DockerError(f"restart non consentito sul container '{name}'")
    return urllib.parse.quote(catalog.container(name), safe="")


_summary_lock = asyncio.Lock()
_summary_at = 0.0
_summary = None
_stats_lock = asyncio.Lock()
_stats_at = 0.0
_stats = None
_failure_at = None


async def docker_summary() -> dict:
    global _summary, _summary_at
    async with _summary_lock:
        if _summary is not None and time.monotonic()-_summary_at < 3:
            return _summary
        generation = _generation
        result = await _read_summary()
        if generation == _generation:
            _summary, _summary_at = result, time.monotonic()
        return result


async def _read_summary() -> dict:
    try:
        version, info = await asyncio.gather(
            _request("GET", "/version"),
            _request("GET", "/info"),
        )
        v = version.json() or {}
        i = info.json() or {}
        return {
            "available": True,
            "server_version": v.get("Version"),
            "api_version": v.get("ApiVersion"),
            "os": v.get("Os"),
            "arch": v.get("Arch"),
            "containers": i.get("Containers"),
            "running": i.get("ContainersRunning"),
            "paused": i.get("ContainersPaused"),
            "stopped": i.get("ContainersStopped"),
            "images": i.get("Images"),
            "cpus": i.get("NCPU"),
            "memory_bytes": i.get("MemTotal"),
            "name": i.get("Name"),
            "error": None,
        }
    except DockerError as exc:
        return {"available": False, "error": str(exc)}


def service_labels(labels: dict | None) -> dict:
    labels = labels or {}
    return {
        "autoheal": str(labels.get("pdm.autoheal", "")).lower() == "true",
        "title": labels.get("pdm.service.title"),
        "description": labels.get("pdm.service.description"),
        "group": labels.get("pdm.service.group"),
    }


_listing_lock=asyncio.Lock()
_listing=None
_listed_at=0.0
_generation=0

def invalidate_listing():
    global _listing,_generation,_stats,_summary,_failure_at
    _stats=_summary=_failure_at=None
    _listing=None
    _generation+=1

async def list_services() -> dict:
    """Single flight for the panel and monitoring. Never act on cached failures."""
    global _listing, _listed_at, _failure_at
    requested = time.monotonic()
    async with _listing_lock:
        now = time.monotonic()
        if _listing is not None and now-_listed_at < 0.8:
            return _listing
        marker = _generation
        if _failure_at is not None and requested <= _failure_at:
            result = dict(available=False, error="Engine unavailable", services=[])
        else:
            result = await _read_services()
            if marker == _generation:
                if result.get("available"):
                    _failure_at = None
                    _listing, _listed_at = result, time.monotonic()
                else:
                    _failure_at = time.monotonic()
        if not result.get("available") and _listing is not None:
            result = dict(result, last_ok_age=int(time.monotonic()-_listed_at))
        return result


async def _read_services() -> dict:
    """Elenca esclusivamente i container appartenenti a modem-services."""
    try:
        resp = await _request("GET", "/containers/json?all=1")
        items = resp.json() or []
        by_name = {_name_of(x): x for x in items}
        services = []
        for name in MANAGED_CONTAINERS:
            item = by_name.get(catalog.container(name))
            if item is None:
                services.append(
                    {
                        "name": name,
                        "present": False,
                        "metadata": catalog.metadata(name),
                        "state": "missing",
                        "status": "non presente",
                        "health": None,
                        "image": None,
                        "can_start_stop": name in ACTION_CONTAINERS,
                        "can_restart": name in RESTART_CONTAINERS,
                        "critical": name in CRITICAL_CONTAINERS,
                        "self": name == "modem-ui",
                    }
                )
                continue
            state = item.get("State") or "unknown"
            status = item.get("Status") or state
            services.append(
                {
                    "name": name,
                    "present": True,
                    "id": str(item.get("Id", ""))[:12],
                    "state": state,
                    "status": status,
                    "health": _service_health(item),
                    "image": item.get("Image"),
                    "created": item.get("Created"),
                    "network_mode": (item.get("HostConfig") or {}).get("NetworkMode"),
                    "metadata": catalog.metadata(name, service_labels(item.get("Labels"))),
                    "can_start_stop": name in ACTION_CONTAINERS,
                    "can_restart": name in RESTART_CONTAINERS,
                    "critical": name in CRITICAL_CONTAINERS,
                    "self": name == "modem-ui",
                }
            )
        return {"available": True, "services": services, "error": None}
    except DockerError as exc:
        log.warning("Stato Docker non disponibile: %s", exc)
        return {"available": False, "services": [], "error": str(exc)}


async def _inspect(name: str) -> dict:
    encoded = _safe_name(name)
    resp = await _request("GET", f"/containers/{encoded}/json")
    return resp.json() or {}


def _fmt_iso(value: str | None) -> str | None:
    if not value:
        return value
    # Manteniamo il timestamp Docker originale, ma eliminiamo i nanosecondi
    # ingestibili da molti parser JS.
    if "." in value and value.endswith("Z"):
        head, frac = value[:-1].split(".", 1)
        return f"{head}.{frac[:6]}Z"
    return value


def _ports(inspect: dict) -> list[str]:
    bindings = ((inspect.get("NetworkSettings") or {}).get("Ports") or {})
    out: list[str] = []
    for private, hosts in bindings.items():
        if not hosts:
            out.append(str(private))
            continue
        for h in hosts:
            hip = h.get("HostIp") or "0.0.0.0"
            hp = h.get("HostPort") or "?"
            out.append(f"{hip}:{hp} → {private}")
    return out


async def container_details(name: str) -> dict:
    data = await _inspect(name)
    state = data.get("State") or {}
    host = data.get("HostConfig") or {}
    config = data.get("Config") or {}
    mounts = data.get("Mounts") or []
    return {
        "name": name,
        "id": str(data.get("Id", ""))[:12],
        "image": config.get("Image"),
        "image_id": str(data.get("Image", ""))[:19],
        "created": _fmt_iso(data.get("Created")),
        "started_at": _fmt_iso(state.get("StartedAt")),
        "finished_at": _fmt_iso(state.get("FinishedAt")),
        "state": state.get("Status"),
        "running": bool(state.get("Running")),
        "paused": bool(state.get("Paused")),
        "restarting": bool(state.get("Restarting")),
        "oom_killed": bool(state.get("OOMKilled")),
        "exit_code": state.get("ExitCode"),
        "error": state.get("Error"),
        "health": ((state.get("Health") or {}).get("Status")),
        "restart_count": data.get("RestartCount", 0),
        "restart_policy": (host.get("RestartPolicy") or {}).get("Name"),
        "metadata": service_labels(config.get("Labels")),
        "healthcheck_configured": bool((config.get("Healthcheck") or {}).get("Test") and (config.get("Healthcheck") or {}).get("Test") != ["NONE"]),
        "network_mode": host.get("NetworkMode"),
        "privileged": bool(host.get("Privileged")),
        "command": " ".join(str(x) for x in (config.get("Cmd") or [])),
        "entrypoint": " ".join(str(x) for x in (config.get("Entrypoint") or [])),
        "ports": _ports(data),
        "mounts": [
            {
                "type": m.get("Type"),
                "source": m.get("Source"),
                "destination": m.get("Destination"),
                "rw": bool(m.get("RW")),
            }
            for m in mounts
        ],
        "can_start_stop": name in ACTION_CONTAINERS,
        "can_restart": name in RESTART_CONTAINERS,
        "critical": name in CRITICAL_CONTAINERS,
        "self": name == "modem-ui",
    }


def _sum_blkio(items: list[dict] | None) -> tuple[int, int]:
    read_b = write_b = 0
    for row in items or []:
        op = str(row.get("op", "")).lower()
        val = int(row.get("value") or 0)
        if op == "read":
            read_b += val
        elif op == "write":
            write_b += val
    return read_b, write_b


def _stats_from_payload(name: str, data: dict) -> dict:
    cpu = data.get("cpu_stats") or {}
    precpu = data.get("precpu_stats") or {}
    cpu_total = int(((cpu.get("cpu_usage") or {}).get("total_usage")) or 0)
    precpu_total = int(((precpu.get("cpu_usage") or {}).get("total_usage")) or 0)
    system = int(cpu.get("system_cpu_usage") or 0)
    presystem = int(precpu.get("system_cpu_usage") or 0)
    cpu_delta = cpu_total - precpu_total
    system_delta = system - presystem
    online = int(cpu.get("online_cpus") or len((cpu.get("cpu_usage") or {}).get("percpu_usage") or []) or 1)
    cpu_pct = 0.0
    if cpu_delta > 0 and system_delta > 0:
        cpu_pct = (cpu_delta / system_delta) * online * 100.0

    mem = data.get("memory_stats") or {}
    raw_usage = int(mem.get("usage") or 0)
    cache = int((mem.get("stats") or {}).get("inactive_file") or 0)
    usage = max(0, raw_usage - cache)
    limit = int(mem.get("limit") or 0)
    mem_pct = (usage / limit * 100.0) if limit else 0.0

    rx = tx = 0
    for net in (data.get("networks") or {}).values():
        rx += int(net.get("rx_bytes") or 0)
        tx += int(net.get("tx_bytes") or 0)

    read_b, write_b = _sum_blkio(((data.get("blkio_stats") or {}).get("io_service_bytes_recursive")))
    pids = int(((data.get("pids_stats") or {}).get("current")) or 0)
    return {
        "name": name,
        "cpu_percent": round(cpu_pct, 2),
        "memory_bytes": usage,
        "memory_limit_bytes": limit,
        "memory_percent": round(mem_pct, 2),
        "network_measured": bool(data.get("networks")),
        "network_rx_bytes": rx,
        "network_tx_bytes": tx,
        "block_read_bytes": read_b,
        "block_write_bytes": write_b,
        "pids": pids,
        "read": data.get("read"),
    }


async def container_stats(name: str) -> dict:
    encoded = _safe_name(name)
    resp = await _request("GET", f"/containers/{encoded}/stats?stream=false")
    return _stats_from_payload(name, resp.json() or {})


async def all_stats() -> dict:
    global _stats, _stats_at
    async with _stats_lock:
        if _stats is not None and time.monotonic()-_stats_at < 3:
            return _stats
        generation = _generation
        result = await _read_stats()
        if generation == _generation:
            _stats, _stats_at = result, time.monotonic()
        return result


async def _read_stats() -> dict:
    listing = await list_services()
    if not listing.get("available"):
        return {"available": False, "stats": {}, "error": listing.get("error")}
    running = [s["name"] for s in listing["services"] if s.get("state") == "running"]
    semaphore = asyncio.Semaphore(4)

    async def one(name: str):
        async with semaphore:
            try:
                return name, await container_stats(name)
            except DockerError as exc:
                return name, {"name": name, "error": str(exc)}

    rows = await asyncio.gather(*(one(name) for name in running))
    return {"available": True, "stats": dict(rows), "error": None}


async def start_container(name: str) -> dict:
    encoded = _safe_name(name, action="start")
    try:
        await _request("POST", f"/containers/{encoded}/start", timeout=15)
    finally:
        invalidate_listing()
    return {"ok": True, "container": name, "action": "start"}


async def stop_container(name: str, timeout_s: int = 10) -> dict:
    encoded = _safe_name(name, action="stop")
    timeout_s = max(1, min(int(timeout_s), 30))
    try:
        await _request("POST", f"/containers/{encoded}/stop?t={timeout_s}", timeout=timeout_s + 8)
    finally:
        invalidate_listing()
    return {"ok": True, "container": name, "action": "stop"}


async def restart_container(name: str, timeout_s: int = 10) -> dict:
    encoded = _safe_name(name, action="restart")
    timeout_s = max(1, min(int(timeout_s), 30))
    try:
        await _request("POST", f"/containers/{encoded}/restart?t={timeout_s}", timeout=timeout_s + 8)
    finally:
        invalidate_listing()
    return {"ok": True, "container": name, "action": "restart"}


async def container_logs(name: str, tail: int = 250) -> dict:
    encoded = _safe_name(name)
    tail = max(20, min(int(tail), 2000))
    resp = await _request(
        "GET",
        f"/containers/{encoded}/logs?stdout=1&stderr=1&timestamps=1&tail={tail}",
        timeout=10,
    )
    data = resp.body
    # Docker raw-stream: 8 byte header (stream + padding + big-endian length).
    chunks: list[bytes] = []
    pos = 0
    while pos + 8 <= len(data):
        header = data[pos : pos + 8]
        if header[0] not in (0, 1, 2) or header[1:4] != b"\x00\x00\x00":
            chunks = [data]
            break
        size = int.from_bytes(header[4:8], "big")
        if pos + 8 + size > len(data):
            chunks = [data]
            break
        chunks.append(data[pos + 8 : pos + 8 + size])
        pos += 8 + size
    if not chunks and data:
        chunks = [data]
    text = b"".join(chunks).decode("utf-8", errors="replace")
    # Limite ulteriore per evitare risposte enormi anche in presenza di righe
    # eccezionalmente lunghe.
    return {"container": name, "tail": tail, "logs": text[-500_000:]}

async def exec_command(name: str, argv: list[str], timeout_s: int = 12, *, full_output: bool = False) -> dict:
    """Esegue un comando NON interattivo in un container gestito.

    Uso solo interno ai source backend (es. CrowdSec); non esiste una route API
    generica che permetta al browser di scegliere il comando.
    """
    encoded = _safe_name(name)
    if not argv or not all(isinstance(x, str) and x for x in argv):
        raise DockerError("comando exec non valido")
    payload = json.dumps({
        "AttachStdout": True,
        "AttachStderr": True,
        "Tty": False,
        "Cmd": argv,
    }).encode("utf-8")
    created = await _request("POST", f"/containers/{encoded}/exec", body=payload, timeout=timeout_s)
    meta = created.json() or {}
    exec_id = meta.get("Id")
    if not exec_id:
        raise DockerError("Docker exec: id non restituito")
    start_body = json.dumps({"Detach": False, "Tty": False}).encode("utf-8")
    resp = await _request("POST", f"/exec/{urllib.parse.quote(exec_id, safe='')}/start", body=start_body, timeout=timeout_s)
    data = resp.body
    chunks: list[bytes] = []
    pos = 0
    while pos + 8 <= len(data):
        header = data[pos:pos + 8]
        if header[0] not in (0, 1, 2) or header[1:4] != b"\x00\x00\x00":
            chunks = [data]
            break
        size = int.from_bytes(header[4:8], "big")
        if pos + 8 + size > len(data):
            chunks = [data]
            break
        chunks.append(data[pos + 8:pos + 8 + size])
        pos += 8 + size
    if not chunks and data:
        chunks = [data]
    text = b"".join(chunks).decode("utf-8", errors="replace")
    inspect = await _request("GET", f"/exec/{urllib.parse.quote(exec_id, safe='')}/json", timeout=timeout_s)
    info = inspect.json() or {}
    return {
        "container": name,
        "exit_code": info.get("ExitCode"),
        "running": bool(info.get("Running")),
        "output": text if full_output else text[-1_000_000:],
    }
