"""Esecuzione serializzata di Ookla Speedtest CLI e storico locale."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
from pathlib import Path

log = logging.getLogger("modem.speedtest")

SPEEDTEST_BIN = os.environ.get("SPEEDTEST_BIN", "speedtest")
SPEEDTEST_TIMEOUT = int(os.environ.get("SPEEDTEST_TIMEOUT", "150"))
HISTORY_PATH = Path(os.environ.get("SPEEDTEST_HISTORY_PATH", "/app/data/speedtests.json"))
MAX_HISTORY = int(os.environ.get("SPEEDTEST_HISTORY_MAX", "30"))

_lock = asyncio.Lock()
_task: asyncio.Task | None = None
_state: dict = {
    "status": "idle",
    "running": False,
    "available": bool(shutil.which(SPEEDTEST_BIN)),
    "started_at": None,
    "finished_at": None,
    "elapsed": None,
    "result": None,
    "error": None,
}
_history: list[dict] = []


def _load_history() -> None:
    global _history
    try:
        if HISTORY_PATH.exists():
            raw = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                _history = raw[-MAX_HISTORY:]
                if _history:
                    _state.update({
                        "status": "done",
                        "running": False,
                        "result": _history[-1],
                        "error": None,
                    })
    except Exception as exc:
        log.warning("Storico speedtest non leggibile: %s", exc)


def _save_history() -> None:
    try:
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = HISTORY_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(_history[-MAX_HISTORY:], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(HISTORY_PATH)
    except Exception as exc:
        log.warning("Impossibile salvare storico speedtest: %s", exc)


def _normalise(raw: dict) -> dict:
    ping = raw.get("ping") or {}
    download = raw.get("download") or {}
    upload = raw.get("upload") or {}
    interface = raw.get("interface") or {}
    server = raw.get("server") or {}
    result = raw.get("result") or {}

    def mbps(section: dict) -> float | None:
        bw = section.get("bandwidth")
        if bw is None:
            return None
        try:
            return round(float(bw) * 8.0 / 1_000_000.0, 2)
        except (TypeError, ValueError):
            return None

    return {
        "timestamp": raw.get("timestamp"),
        "ping_ms": round(float(ping.get("latency")), 2) if ping.get("latency") is not None else None,
        "jitter_ms": round(float(ping.get("jitter")), 2) if ping.get("jitter") is not None else None,
        "download_mbps": mbps(download),
        "upload_mbps": mbps(upload),
        "packet_loss": raw.get("packetLoss"),
        "isp": raw.get("isp"),
        "external_ip": interface.get("externalIp"),
        "interface": interface.get("name"),
        "server": {
            "id": server.get("id"),
            "name": server.get("name"),
            "location": server.get("location"),
            "country": server.get("country"),
            "host": server.get("host"),
        },
        "result_url": result.get("url"),
    }


async def _run_speedtest() -> None:
    global _state
    started_monotonic = time.monotonic()
    try:
        proc = await asyncio.create_subprocess_exec(
            SPEEDTEST_BIN,
            "--accept-license",
            "--accept-gdpr",
            "--format=json",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=SPEEDTEST_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(f"speedtest scaduto dopo {SPEEDTEST_TIMEOUT}s")
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip()
            out = stdout.decode("utf-8", errors="replace").strip()
            raise RuntimeError(err or out or f"speedtest terminato con codice {proc.returncode}")
        text = stdout.decode("utf-8", errors="replace").strip()
        # Alcune versioni possono anteporre messaggi; prendiamo l'ultima riga JSON valida.
        raw = None
        for candidate in reversed([x.strip() for x in text.splitlines() if x.strip()]):
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    raw = parsed
                    break
            except json.JSONDecodeError:
                continue
        if raw is None:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError as exc:
                raise RuntimeError("output JSON di speedtest non riconosciuto") from exc
        result = _normalise(raw)
        _history.append(result)
        del _history[:-MAX_HISTORY]
        await asyncio.to_thread(_save_history)
        _state = {
            "status": "done",
            "running": False,
            "available": True,
            "started_at": _state.get("started_at"),
            "finished_at": time.time(),
            "elapsed": round(time.monotonic() - started_monotonic, 1),
            "result": result,
            "error": None,
        }
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.exception("Speedtest fallito")
        _state = {
            "status": "error",
            "running": False,
            "available": bool(shutil.which(SPEEDTEST_BIN)),
            "started_at": _state.get("started_at"),
            "finished_at": time.time(),
            "elapsed": round(time.monotonic() - started_monotonic, 1),
            "result": None,
            "error": str(exc),
        }


async def start() -> dict:
    global _task, _state
    async with _lock:
        if _task and not _task.done():
            return {"ok": False, "error": "speedtest già in corso", **_state}
        if not shutil.which(SPEEDTEST_BIN):
            _state.update({"available": False, "status": "error", "error": f"comando '{SPEEDTEST_BIN}' non installato"})
            return {"ok": False, **_state}
        _state = {
            "status": "running",
            "running": True,
            "available": True,
            "started_at": time.time(),
            "finished_at": None,
            "elapsed": None,
            "result": None,
            "error": None,
        }
        _task = asyncio.create_task(_run_speedtest(), name="speedtest")
        return {"ok": True, **_state}


def status() -> dict:
    out = dict(_state)
    if out.get("running") and out.get("started_at"):
        out["elapsed"] = round(time.time() - float(out["started_at"]), 1)
    return out


def history() -> list[dict]:
    return list(reversed(_history))


_load_history()
