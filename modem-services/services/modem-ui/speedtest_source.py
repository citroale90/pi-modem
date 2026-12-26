"""Esecuzione serializzata di Ookla Speedtest CLI e storico locale."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import shutil
import sqm_client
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


def _number(value):
    if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return float(value)
    return None


def _mbps(section):
    bw = _number(section.get("bandwidth"))
    return round(bw * 8 / 1_000_000, 2) if bw is not None else None


def _latency(section):
    latency = section.get("latency")
    return _number(latency.get("iqm") if isinstance(latency, dict) else latency)


def _normalise(raw: dict) -> dict:
    ping = raw.get("ping") or {}
    download = raw.get("download") or {}
    upload = raw.get("upload") or {}
    interface = raw.get("interface") or {}
    server = raw.get("server") or {}
    result = raw.get("result") or {}

    return {
        "timestamp": raw.get("timestamp"),
        "ping_ms": round(float(ping.get("latency")), 2) if ping.get("latency") is not None else None,
        "jitter_ms": round(float(ping.get("jitter")), 2) if ping.get("jitter") is not None else None,
        "download_mbps": _mbps(download),
        "upload_mbps": _mbps(upload),
        "download_latency_ms": _latency(download),
        "upload_latency_ms": _latency(upload),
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


def _event(data, live):
    """I campioni intermedi restano in memoria solo durante la singola prova."""
    kind = data.get("type")
    if kind in (None, "result") and all(isinstance(data.get(k), dict) for k in ("download", "upload")):
        if all(_mbps(data[k]) is not None for k in ("download", "upload")):
            return data
        return None
    if kind in ("testStart", "ping", "download", "upload"):
        server = data.get("server") or {}
        if isinstance(server, dict) and server.get("name"):
            live["server"] = {k: server.get(k) for k in ("name", "location")}
        if kind == "testStart":
            return None
        section = data.get(kind)
        if not isinstance(section, dict):
            return None
        live["phase"] = kind
        progress = _number(section.get("progress"))
        live["progress"] = progress if progress is not None and progress <= 1 else None
        if kind == "ping":
            live["ping_ms"] = _latency(section)
            live["jitter_ms"] = _number(section.get("jitter"))
        else:
            rate = _mbps(section)
            if rate is not None:
                live[kind + "_mbps"] = rate
                live[kind + "_latency_ms"] = _latency(section)
                samples = live.setdefault(kind + "_samples", [])
                samples.append(rate)
                del samples[:-180]
    return None


async def _receive(stream, live):
    final = None
    async for line in stream:
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(event, dict):
            final = _event(event, live) or final
    return final


async def _collect(proc, live):
    output = asyncio.create_task(_receive(proc.stdout, live))
    errors = asyncio.create_task(proc.stderr.read())
    waiter = asyncio.create_task(proc.wait())
    try:
        # Anche alla scadenza, leggere le pipe fino alla chiusura del processo.
        done, pending = await asyncio.wait(
            (output, errors, waiter), timeout=SPEEDTEST_TIMEOUT,
            return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            task.result()
        if pending:
            raise RuntimeError(f"speedtest scaduto dopo {SPEEDTEST_TIMEOUT}s")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await asyncio.gather(output, errors, waiter, return_exceptions=True)
    if proc.returncode:
        reason = errors.result().decode("utf-8", errors="replace").strip()
        raise RuntimeError(reason[-320:] or f"speedtest terminato con codice {proc.returncode}")
    if not output.result():
        raise RuntimeError("Risultato finale di Ookla mancante o incompleto")
    return _normalise(output.result())


async def _run_speedtest(raw=False) -> None:
    global _state
    started_monotonic = time.monotonic()
    token = None
    try:
        if raw and SPEEDTEST_TIMEOUT > 170:
            raise RuntimeError("Durata configurata incompatibile con la pausa SQM")
        info=await sqm_client.request('pause' if raw else 'status')
        if raw:
            token=info.get('token')
            if not token:
                raise RuntimeError(info.get('error') or 'Pausa SQM non confermata')
        mode='bypass' if token else info.get('mode','unavailable')
        _state['sqm']=mode
        down_mode='full' if mode=='active' and info.get('down_mode')=='full' and not info.get('call') else mode
        _state['sqm_down']=down_mode
        proc = await asyncio.create_subprocess_exec(
            SPEEDTEST_BIN,
            "--accept-license",
            "--accept-gdpr",
            "--format=json",
            "--progress=yes",
            "--progress-update-interval=300",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        result = await _collect(proc, _state["live"])
        result['sqm']=mode
        result['sqm_down']=down_mode
        if mode=='active':
            result['sqm_start_mbps']=info.get('rates')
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


    finally:
        if token:
            restored=await sqm_client.request('resume '+token)
            if not restored.get('ok'):
                log.warning('Ripresa SQM non confermata, attesa scadenza automatica')


async def start(raw=False) -> dict:
    global _task, _state
    async with _lock:
        if _task and not _task.done():
            return {**_state, "ok": False, "error": "speedtest già in corso"}
        if not shutil.which(SPEEDTEST_BIN):
            _state.update({"available": False, "status": "error", "error": f"comando '{SPEEDTEST_BIN}' non installato"})
            return {"ok": False, **_state}
        _state = {
            "status": "running",
            "live": {"phase": "connecting"},
            "running": True,
            "available": True,
            "started_at": time.time(),
            "finished_at": None,
            "elapsed": None,
            "result": None,
            "error": None,
        }
        _task = asyncio.create_task(_run_speedtest(raw), name="speedtest")
        return {"ok": True, **_state}


def status() -> dict:
    out = dict(_state)
    if out.get("running") and out.get("started_at"):
        out["elapsed"] = round(time.time() - float(out["started_at"]), 1)
    return out


def history() -> list[dict]:
    return list(reversed(_history))


_load_history()
