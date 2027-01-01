"""Esecuzione serializzata di Ookla Speedtest CLI e storico locale."""
from __future__ import annotations

import asyncio
from datetime import datetime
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


_last_radio = None
_next_learning = 0


def observe_radio(snap):
    global _last_radio
    _last_radio = snap


def radio_context(q):
    import reliability
    snap = _last_radio or {}
    now = time.time()
    if (q.get('profile') not in ('b3','b7','multi') or not q.get('active')
            or q.get('call') is not False or not 0 <= now-(q.get('observed') or 0) <= 300
            or not 0 <= now-(snap.get('ts') or 0) <= 15):
        return None
    cell = reliability.serving(snap)
    if not cell or cell[0] is None or cell[3] is None or cell[7] is None:
        return None
    point = snap.get('point') or {}
    return dict(profile=q['profile'], cell=cell[0], band=cell[2], earfcn=cell[3], arfcn=cell[7],
                rsrp=point.get('nr_rsrp'), sinr=point.get('nr_snr'), source='live')


def same_radio(a,b):
    return bool(a and b and all(a.get(k)==b.get(k) for k in ('profile','cell','band','earfcn','arfcn')))


def timestamp(row):
    try:
        dt=datetime.fromisoformat(row['timestamp'].replace('Z','+00:00'))
        return int(dt.timestamp()) if dt.tzinfo else 0
    except (AttributeError,KeyError,ValueError,TypeError,OverflowError,OSError):
        return 0


def learn_rows(now):
    samples=[]
    for row in _history[-30:]:
        if not isinstance(row,dict) or row.get('adaptive') or row.get('sqm')!='active':
            continue
        rf=row.get('radio')
        t=timestamp(row)
        values=[_number(row.get(k)) for k in ('download_mbps','upload_mbps','download_latency_ms','upload_latency_ms')]
        if (not isinstance(rf,dict) or rf.get('profile') not in ('b3','multi','b7')
                or not 0<=now-t<604800 or not all(v and v<1000000 for v in values)):
            continue
        dl,ul,rd,ru=values
        samples.append([rf['profile'],t,dl,ul,(rd+ru)/2])
    return samples


async def heartbeat(op):
    global _next_learning
    await sqm_client.request(op)
    if time.monotonic()>=_next_learning:
        _next_learning=time.monotonic()+120
        snapshot=learn_rows(int(time.time()))
        await sqm_client.request('learn '+json.dumps(snapshot,separators=(',',':')))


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


class TrialStop(RuntimeError):
    """Fixed codes only. Do not copy CLI output or connection details to history."""
    def __init__(self, code, message='Prova automatica interrotta'):
        self.code = code
        super().__init__(f'{message} ({code})')


def guard_trial(q, profile, *, running=False):
    if not isinstance(q,dict) or q.get('ok') is False:
        raise TrialStop('visibility')
    if q.get('call') is not False:
        raise TrialStop('phone' if q.get('call') is True else 'phonecheck')
    # Only the measurement loop can opt in, never the start or band checks.
    lan_only = (running and q.get('ok') is True and q.get('remote') is True
                and q.get('remote_reason') == 'lan_ssh')
    if q.get('remote') is not False and not lan_only:
        if q.get('remote') is not True:
            raise TrialStop('visibility')
        raise TrialStop('relay' if q.get('remote_reason')=='relay' else 'remote')
    if q.get('active') is not True:
        raise TrialStop('sqm')
    if q.get('profile') != profile:
        raise TrialStop('profile')
    if q.get('preferred') != 'adaptive':
        raise TrialStop('policy')
    if type(q.get('age')) not in (int,float) or not 0 <= q['age'] <= 12:
        raise TrialStop('stale')


async def _adaptive_result(proc, live, profile):
    # Existing CLI and SQM controls. Bound each run by time and interface bytes.
    dev = os.getenv('WWAN_INTERFACE','wwan0')
    stats = Path('/sys/class/net') / dev / 'statistics'
    def traffic():
        try:
            return sum(int((stats/k).read_text()) for k in ('rx_bytes','tx_bytes'))
        except (OSError,ValueError) as exc:
            raise TrialStop('counter') from exc

    task = asyncio.create_task(_collect(proc,live))
    start = time.monotonic()
    try:
        first = traffic()
        while True:
            done,_ = await asyncio.wait((task,),timeout=.8)
            amount = traffic()-first
            if amount < 0:
                raise TrialStop('counter')
            if amount >= 350_000_000:
                raise TrialStop('bytes','Limite della prova automatica raggiunto')
            if time.monotonic()-start > 50:
                raise TrialStop('time','Limite della prova automatica raggiunto')
            guard_trial(await sqm_client.request('quality'), profile, running=True)
            if done:
                return task.result()
    finally:
        if not task.done():
            task.cancel()
        if proc.returncode is None:
            try: proc.kill()
            except ProcessLookupError: pass
        await asyncio.gather(task,return_exceptions=True)
        await proc.wait()


async def _run_speedtest(raw=False, probe=None) -> None:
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
        if probe:
            if raw or mode!='active':
                raise TrialStop('sqm')
            if info.get('verified_call') is not False or info.get('remote') is not False:
                guard_trial(dict(info,call=info.get('verified_call')),probe[0])
        initial = None
        if mode=='active' and _last_radio:
            try:
                initial = radio_context(await sqm_client.request('quality'))
            except Exception:
                log.warning('Contesto radio iniziale non disponibile')
        proc = await asyncio.create_subprocess_exec(
            SPEEDTEST_BIN,
            *(['--server-id='+str(probe[1])] if probe and probe[1] else []),
            "--accept-license",
            "--accept-gdpr",
            "--format=json",
            "--progress=yes",
            "--progress-update-interval=300",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        if probe:
            result = await _adaptive_result(proc,_state["live"],probe[0])
            if probe[1] and str((result.get('server') or {}).get('id')) != str(probe[1]):
                raise TrialStop('server')
            result['adaptive'] = probe[0]
        else:
            result = await _collect(proc, _state["live"])
        result['sqm']=mode
        result['sqm_down']=down_mode
        if mode=='active':
            result['sqm_start_mbps']=info.get('rates')
        result['radio']=None
        if initial:
            try:
                end=await sqm_client.request('quality')
                final=radio_context(end)
                if same_radio(initial,final) and end.get('changed',0)<=_state['started_at']:
                    result['radio']=final
            except Exception:
                log.warning('Contesto radio finale non disponibile')
        global _next_learning
        _next_learning=0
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
        if probe:
            code = exc.code if isinstance(exc,TrialStop) else 'cli'
            log.warning("Prova automatica interrotta · %s · %s",probe[0],code)
        else:
            log.exception("Speedtest fallito")
        _state = {
            "status": "error",
            "running": False,
            "available": bool(shutil.which(SPEEDTEST_BIN)),
            "started_at": _state.get("started_at"),
            "finished_at": time.time(),
            "elapsed": round(time.monotonic() - started_monotonic, 1),
            "result": None,
            "error": str(exc) if not probe or isinstance(exc,TrialStop) else 'Speedtest automatico non riuscito',
            **({"stop_code":code} if probe else {}),
        }


    finally:
        if token:
            restored=await sqm_client.request('resume '+token)
            if not restored.get('ok'):
                log.warning('Ripresa SQM non confermata, attesa scadenza automatica')


async def start(raw=False, adaptive_server=None) -> dict:
    global _task, _state
    async with _lock:
        if _task and not _task.done():
            return {**_state, "ok": False, "error": "speedtest già in corso"}
        probe = None
        if adaptive_server is not None:
            q = await sqm_client.request('quality')
            decision = q.get('adaptive') or {}
            stage = 'baseline' if adaptive_server == 0 else 'probe'
            try:
                guard_trial(q, q.get('profile'))
            except TrialStop as exc:
                return {'ok':False,'error':str(exc),'stop_code':exc.code}
            if (raw or type(adaptive_server) is not int or not 0<=adaptive_server<=99999999
                    or decision.get('phase') != stage or not 0<=time.time()-decision.get('at',0)<=15
                    or q.get('preferred')!='adaptive' or q.get('profile') not in ('b3','multi','b7')
                    or not q.get('quiet') or q.get('call') is not False or q.get('remote') is not False):
                return {'ok':False,'error':'Verifica automatica non autorizzata'}
            probe = q['profile'],adaptive_server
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
        _task = asyncio.create_task(_run_speedtest(raw,probe), name="speedtest")
        return {"ok": True, **_state}


def status() -> dict:
    out = dict(_state)
    if out.get("running") and out.get("started_at"):
        out["elapsed"] = round(time.time() - float(out["started_at"]), 1)
    return out


def history() -> list[dict]:
    return list(reversed(_history))


_load_history()
if _history:
    # Derived metadata only. Never replace or delete an uncertain historical test.
    try:
        import reliability
        reliability.recover_tests(_history, timestamp)
    except Exception as exc:
        log.warning('Recupero contesto speedtest non disponibile (%s)',type(exc).__name__)
