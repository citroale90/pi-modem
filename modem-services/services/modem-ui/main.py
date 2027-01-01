"""FastAPI per la console locale pi-modem: modem, rete, Docker e speedtest."""
from __future__ import annotations

import asyncio
import reliability
import contextlib
import json
from http.client import HTTPException as HTTPClientError
import urllib.request
from link_events import LinkEvents
from features import dashboard_features
from ui_assets import Bundle
import logging
import os
import time
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles

import docker_source
import speedtest_source
import rx_source, sqm_client, mimo_live
import system_source
import security_source
from alert_insights import normalize_ip
import host_source
import demo_source
import sms_source
import mobile
import monitor
radio_monitor = monitor.Monitor()
live_radio = mimo_live.Live()
monitor_task = None
from contextlib import closing
import sqlite3
daily = mobile.Daily()
import self_healing_source
from modem_service import ModemService, POLL_INTERVAL

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s",
    datefmt="%d/%m/%Y %H:%M:%S",
)
log = logging.getLogger("modem.main")

AT_PORT = os.environ.get("AT_PORT", "/dev/ttyUSB3")


class SmsSendRequest(BaseModel):
    number: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=1600)

static_dir = os.path.join(os.path.dirname(__file__), "static")
assets = Bundle(static_dir) if os.path.isfile(os.path.join(static_dir, "index.html")) else None
app = FastAPI(title="pi-modem admin", version="3.23.2", docs_url=None, redoc_url=None, openapi_url=None)
service = ModemService(at_port=AT_PORT)
ws_clients: set[WebSocket] = set()
poll_task: asyncio.Task | None = None
poll_beat = None
manual_lock = asyncio.Lock()
link_events = LinkEvents()
link_tasks = []
security_task: asyncio.Task | None = None


from fastapi.responses import Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
import re

profiles = dashboard_features(os.environ)
live = "modem" in profiles
actions = os.getenv("PDM_ACTIONS")=="true" and (live or "management" in profiles)
enable_mimo = (live and actions and {"voice","qmi"} <= profiles and os.getenv("PDM_MIMO")=="1")
enable_sqm = live and "recovery" in profiles and os.getenv("PDM_SQM")=="1"
prefix = os.getenv("PDM_PREFIX","+39")
if not re.fullmatch(r"\+[1-9][0-9]{0,2}",prefix):
    raise ValueError("PDM_PREFIX non valido")
host = os.getenv("PDM_HOST","localhost")
if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}",host):
    raise ValueError("PDM_HOST non valido")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1",host])
apk = "/app/android/Pi-Modem.apk"
routes = {"sms":"sms", "line":"voice", "security":"security", "services":"management",
          "docker":"management", "self-healing":"recovery", "actions":"modem", "speedtest":"modem"}


@app.get("/features.js")
def features():
    public = dict(profiles=sorted(profiles), mimo=enable_mimo, sqm=enable_sqm, live=live, actions=actions,
                  apk=os.path.isfile(apk), prefix=prefix, wan=os.getenv("WWAN_INTERFACE","wwan0"),
                  lan=os.getenv("PDM_LAN","eth0"))
    return Response("window.PDM="+json.dumps(public)+";", media_type="application/javascript")


def demo():
    now = time.time()
    if not service.history:
        size = min(360, service.history.maxlen - 1)
        service.history.extend(demo_source.history(now, size, POLL_INTERVAL))
    snap = demo_source.sample(now)
    snap["ui_uptime"] = round(now - service.started_at)
    return service._publish(snap)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    if ((path.startswith("/api/radio/live") and not enable_mimo)
            or (path.startswith("/api/sqm") and not enable_sqm)
            or (path=="/api/diagnostics/rx" and not live)):
        return JSONResponse({"error":"Profilo disattivato"},status_code=404)
    module = routes.get(path.split("/")[2]) if path.startswith("/api/") else None
    if module and module not in profiles:
        return JSONResponse({"error":"Profilo disattivato"},status_code=404)
    if request.method not in {"GET","HEAD"} and not actions and module != "sms":
        return JSONResponse({"error":"Azioni disattivate"},status_code=403)
    # Header custom obbligatorio sulle mutazioni: evita CSRF classico da form e
    # richieste cross-origin "simple". CORS non viene abilitato.
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.headers.get("x-modem-ui") != "1":
        return JSONResponse({"ok": False, "error": "richiesta azione non valida"}, status_code=403)
    try:
        response = await call_next(request)
    finally:
        if request.method == 'POST' and path.startswith('/api/services/'):
            self_healing_source.invalidate_overview()
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), speaker-selection=(self), geolocation=()"
    response.headers["Cache-Control"] = assets.policy(request, response.status_code) if assets else "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self' ws: wss:; "
        "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"
    )
    return response


@app.on_event("startup")
async def startup():
    global poll_task, security_task, monitor_task, poll_beat
    if "sms" in profiles:
        try:
            await asyncio.to_thread(mobile.unread,sms_source.THREAD_DIR,sms_source._parse_line)
        except (sqlite3.Error,OSError):
            log.warning("Contatore SMS temporaneamente non disponibile")
    if live:
        monitor_task = asyncio.create_task(radio_monitor.background(lambda: service.last_snapshot),name="radio-health")
        link_tasks[:] = [asyncio.create_task(link_events.listen(), name="wwan-address")]
        if "recovery" in profiles:
            link_tasks.append(asyncio.create_task(link_events.watchdog(), name="public-ip-events"))
    poll_beat = time.monotonic()
    poll_task = asyncio.create_task(_poll_and_push(), name="modem-poller")
    if "security" in profiles:
        security_task = asyncio.create_task(_security_sampler(), name="security-sampler")
    log.info("modem-ui avviata: AT_MODE=%s AT=%s poll=%ss", os.environ.get("AT_MODE", "off"), AT_PORT, POLL_INTERVAL)


@app.on_event("shutdown")
async def shutdown():
    if live_radio.active():
        live_radio.control('stop')
        await asyncio.wait({live_radio.task},timeout=4)
    for task in (poll_task, security_task, monitor_task, *link_tasks):
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    with contextlib.suppress(sqlite3.Error,OSError):
        if live:
            await asyncio.to_thread(daily.write)


_radio_feed = None


def feed_session(snap):
    # One short, non-blocking heartbeat on the existing local socket.
    global _radio_feed
    if _radio_feed and not _radio_feed.done():
        return
    links = snap.get('link_events') or {}
    monitor = snap.get('monitor') or {}
    busy = (manual_lock.locked() or service.action_in_progress or snap['speed_running']
            or monitor.get('call_busy') is not False or not links.get('active') or not links.get('ipv4'))
    snr = (snap.get('point') or {}).get('nr_snr') if monitor.get('valid') else None
    signal = snr if reliability.num(snr,-40,60) is not None else '-'
    gap = int(links['gaps'][0][1]) if links.get('gaps') else 0
    op = f"radio {int(snap['ts'])} {signal} {int(bool(busy))} {gap}"
    speedtest_source.observe_radio(snap)
    _radio_feed = asyncio.create_task(speedtest_source.heartbeat(op))


async def _poll_and_push():
    global poll_beat
    while True:
        started = time.monotonic()
        try:
            snap = await service.snapshot() if live else demo()
            # A sample with no radio or Internet still establishes poller progress.
            poll_beat = time.monotonic()
            snap["link_events"] = link_events.snapshot() if live else {}
            try:
                if live:
                    await asyncio.to_thread(daily.store,snap['point'])
            except (OSError,sqlite3.Error):
                log.warning("Storico giornaliero non salvato")
            try:
                snap['monitor']=await radio_monitor.tick(snap) if live else {}
            except Exception:
                log.exception('Monitoraggio radio temporaneamente non disponibile')
            snap["speed_running"] = speedtest_source.status().get("running") is True
            if live: reliability.tick(snap.get('point'),live_radio.sample,snap,
                    live_radio.passive_rx if enable_mimo and not manual_lock.locked() and not service.action_in_progress else None)
            if enable_sqm:
                feed_session(snap)
            payload = {"type": "modem", "data": snap}
            async def push(ws):
                try:
                    await asyncio.wait_for(ws.send_json(payload), 2)
                except Exception:
                    ws_clients.discard(ws)
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(ws.close(code=1013), 1)
            await asyncio.gather(*(push(ws) for ws in tuple(ws_clients)))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore nel ciclo poll+push")
        elapsed = time.monotonic() - started
        await asyncio.sleep(max(0.2, POLL_INTERVAL - elapsed))


async def _security_sampler():
    while True:
        try:
            await security_source.snapshot(force=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Errore campionamento sicurezza")
        await asyncio.sleep(60)


@app.get("/healthz")
async def healthz():
    age = time.monotonic() - poll_beat if poll_beat is not None else None
    alive = bool(poll_task and not poll_task.done())
    ok = alive and age is not None and 0 <= age < max(120, 6 * POLL_INTERVAL)
    return JSONResponse({"ok": ok, "version": app.version, "poller": ok,
                         "poller_alive": alive, "poll_age_s": round(age, 1) if age is not None else None},
                        status_code=200 if ok else 503)


@app.get("/api/status")
async def api_status():
    return service.last_snapshot or {"errors": ["nessuno snapshot ancora"], "action": None}


@app.get("/download/pi-modem.apk")
def android_app():
    if not os.path.isfile(apk):
        raise HTTPException(404, "APK non installato")
    return FileResponse(apk,
                        media_type="application/vnd.android.package-archive",
                        filename="Pi-Modem-1.9.2.apk")


@app.get("/api/radio/day")
def radio_day():
    return daily.read() if live else demo_source.day(time.time())


@app.get("/api/line/diagnostics")
async def line_diagnostics():
    return await mobile.diagnostics(lambda: service.last_snapshot if live and 'qmi' in profiles else None)


@app.get("/api/line/state")
async def mobile_line(request: Request, wait: bool=False):
    if request.headers.get("x-modem-ui") != "1":
        raise HTTPException(status_code=403,detail="Richiesta non valida")
    try:
        return await mobile.line(wait,request)
    except (OSError,ValueError,TimeoutError):
        raise HTTPException(status_code=503,detail="Linea in aggiornamento")


@app.get("/api/history")
async def api_history(since: float | None = None):
    points = list(service.history)
    if since is None:
        return {"points": points}
    for i in range(len(points) - 1, -1, -1):
        if points[i]["ts"] == since:
            return {"points": points[i + 1:], "reset": False}
    return {"points": points, "reset": True}


@app.get("/api/network")
async def api_network():
    if not live:
        return demo_source.network(os.getenv("WWAN_INTERFACE","wwan0"), os.getenv("PDM_LAN","eth0"))
    return await system_source.get_network_summary()


@app.get("/api/system")
async def api_system():
    return await host_source.snapshot() if live else demo_source.system()


@app.get("/api/self-healing")
async def api_self_healing(tail: int = 18, compact: bool = False):
    if compact:
        return await self_healing_source.overview()
    return await self_healing_source.snapshot(tail)


@app.get("/api/reliability")
def connection_reliability(days: int = 1):
    from fastapi.responses import JSONResponse
    if days not in (1, 7, 30):
        raise HTTPException(status_code=422, detail="Periodo non valido")
    return JSONResponse(reliability.report(days,links=link_events.snapshot()), headers={"Cache-Control": "no-store"})


@app.get("/api/security/protection")
def security_protection():
    import protection
    from pathlib import Path
    return protection.read(Path("/app/data/security-report.json"))


@app.get("/api/security")
async def api_security():
    return await security_source.snapshot()


@app.get("/api/security/sources")
async def api_security_sources(
    q: str = Query("", max_length=120), order: str = "alerts", country: str = Query("", max_length=2),
    asn_group: str = Query("", max_length=120), scenario: str = Query("", max_length=140),
    offset: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=50),
):
    if order not in ("alerts", "recent"):
        raise HTTPException(422, "Ordinamento sconosciuto")
    if country and not (len(country) == 2 and country.isascii() and country.isalpha()):
        raise HTTPException(422, "Codice paese non valido")
    catalog = await security_source.source_catalog()
    if catalog is None:
        raise HTTPException(503, "Sorgenti CrowdSec non disponibili")
    return catalog.search(q, order, offset, limit, country=country.upper(), asn_group=asn_group, scenario=scenario)


@app.get("/api/security/sources/{source_ip}")
async def api_security_source_detail(source_ip: str):
    ip = normalize_ip(source_ip)
    if ip is None:
        raise HTTPException(422, "Indirizzo IP non valido")
    catalog = await security_source.source_catalog()
    if catalog is None:
        raise HTTPException(503, "Sorgenti CrowdSec non disponibili")
    detail = catalog.detail(ip)
    if detail is None:
        raise HTTPException(404, "Sorgente assente nelle ultime 24 ore")
    return detail


@app.get("/api/security/history")
async def api_security_history(hours: int = 24):
    return {"points": security_source.history(hours)}


@app.get("/api/sms/status")
def api_sms_status():
    return sms_source.collector_status()

@app.get("/api/sms/threads")
def api_sms_threads():
    threads=sms_source.list_threads()
    try:
        counts=mobile.unread(sms_source.THREAD_DIR,sms_source._parse_line)
        for t in threads:t["unread"]=counts.get(t["id"],0)
    except (OSError,sqlite3.Error):pass
    return {"threads": threads}


@app.get("/api/sms/alerts")
def sms_alerts(request: Request):
    if request.headers.get("x-modem-ui")!="1":
        raise HTTPException(status_code=403,detail="Richiesta non valida")
    events=[]
    mobile.unread(sms_source.THREAD_DIR,sms_source._parse_line,events)
    return {"threads":events}

@app.get("/api/android/version")
def android_version():
    return {"version":"1.9.2","code":192}

@app.get("/api/sms/unread")
def unread_total():
    return {"total":sum(mobile.unread(sms_source.THREAD_DIR,sms_source._parse_line).values())}


@app.post("/api/sms/threads/{contact}/read")
def mark_read(contact: str, cursor: dict):
    try:
        thread=sms_source.get_thread(contact)
    except sms_source.SmsError:
        raise HTTPException(status_code=404,detail="Conversazione non disponibile")
    with closing(mobile.db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        count=mobile.sms_delta(con,thread["id"],mobile.inbox(thread["messages"]),ack=cursor)
    return {"unread":count}

@app.get("/api/sms/threads/{contact}")
def api_sms_thread(contact: str):
    try:
        thread=sms_source.get_thread(contact)
        received=mobile.inbox(thread["messages"])
        thread["receipt"]={"n":len(received),"tail":mobile.tail(received,len(received))}
        return thread
    except sms_source.SmsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@app.get("/api/sms/search")
def api_sms_search(q: str = ""):
    return {"results": sms_source.search_threads(q)}

@app.get("/api/sms/log")
def api_sms_log(tail: int = 100):
    return {"log": sms_source.collector_log(tail)}

@app.post("/api/sms/send")
async def api_sms_send(req: SmsSendRequest):
    try:
        if not (live and 'qmi' in profiles):
            raise sms_source.SmsError('Invio SMS non configurato')
        return await sms_source.send_sms(req.number, req.text, lambda: service.last_snapshot)
    except sms_source.SmsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.delete("/api/sms/threads/{contact}")
def api_sms_delete(contact: str):
    try:
        return sms_source.delete_thread(contact)
    except sms_source.SmsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@app.get("/api/docker")
async def api_docker_summary():
    return await docker_source.docker_summary()


@app.get("/api/services")
async def api_services():
    return await docker_source.list_services()


@app.get("/api/services/stats")
async def api_services_stats():
    return await docker_source.all_stats()


@app.get("/api/services/{name}")
async def api_service_details(name: str):
    try:
        details, stats = await asyncio.gather(
            docker_source.container_details(name),
            docker_source.container_stats(name),
            return_exceptions=True,
        )
        if isinstance(details, Exception):
            raise details
        if isinstance(stats, Exception):
            stats = {"name": name, "error": str(stats)}
        return {"details": details, "stats": stats}
    except docker_source.DockerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/services/{name}/logs")
async def api_service_logs(name: str, tail: int = 250):
    try:
        return await docker_source.container_logs(name, tail)
    except docker_source.DockerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ActionOptions(BaseModel):
    confirm_unavailable: bool = Field(False, strict=True)


class BlockedAction(Exception):
    def __init__(self, message, unavailable=False):
        self.response = JSONResponse({"ok": False, "error": message,
                                      "confirm_unavailable": unavailable},
                                     status_code=412 if unavailable else 409)


def phone_busy():
    # Read a fresh local snapshot. No contacts or call details are retained.
    with urllib.request.urlopen("http://127.0.0.1:5000/api/status?book=omit", timeout=1.5) as r:
        v = json.load(r)
    if not isinstance(v, dict) or "call" not in v:
        return None
    stamp = v.get("updated")
    if not isinstance(stamp, (float, int)) or not abs(time.time() - stamp) <= 12:
        return None
    if isinstance(v["call"], dict) and v["call"]:
        return True
    return False if v["call"] is None and v.get("ready") is True else None


def phone_busy_safe():
    try:
        return phone_busy() is True
    except (OSError,ValueError,TimeoutError,EOFError,HTTPClientError):
        return False


async def check_manual(confirmed):
    if speedtest_source.status().get("running"):
        raise BlockedAction("Speedtest in corso. Attendi la fine della prova.")
    try:
        busy = await asyncio.wait_for(asyncio.to_thread(phone_busy), 2)
    except (OSError, ValueError, TimeoutError, EOFError, HTTPClientError):
        busy = None
    if busy:
        raise BlockedAction("Chiamata in corso. Riprova dopo la chiamata.")
    if busy is None and not confirmed:
        raise BlockedAction("Stato della telefonia non verificabile.", unavailable=True)


def conflict():
    return JSONResponse({"ok": False, "error": "Altra operazione sul modem in corso."}, status_code=409)


async def manual_action(operation, options):
    if live_radio.active():
        live_radio.control('stop')
        return JSONResponse({'error':'Diagnostica in chiusura. Riprova tra pochi secondi.'}, status_code=409)
    # Reject overlapping actions, never queue a delayed disconnect.
    if manual_lock.locked() or service.action_in_progress:
        return conflict()
    async with manual_lock:
        async def guard():
            await check_manual(bool(options and options.confirm_unavailable))
        try:
            await guard()
            return await operation(guard=guard)
        except BlockedAction as exc:
            return exc.response


@app.post("/api/actions/reconnect")
async def api_reconnect(options: ActionOptions | None = None):
    return await manual_action(service.reconnect, options)


@app.post("/api/actions/reset")
async def api_reset(options: ActionOptions | None = None):
    return await manual_action(service.reset, options)


@app.post("/api/services/{name}/start")
async def api_start_service(name: str):
    try:
        return await docker_source.start_container(name)
    except docker_source.DockerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/services/{name}/stop")
async def api_stop_service(name: str):
    try:
        return await docker_source.stop_container(name)
    except docker_source.DockerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _restart_self_delayed() -> None:
    await asyncio.sleep(0.8)
    try:
        await docker_source.restart_container("modem-ui")
    except Exception:
        # Se Docker ha già iniziato il restart il processo può sparire prima di
        # poter loggare la risposta. È intenzionale.
        log.exception("Richiesta self-restart non completata")


@app.post("/api/services/{name}/restart")
async def api_restart_service(name: str, background_tasks: BackgroundTasks):
    try:
        if name == "modem-ui":
            # Restituiamo prima 202 al browser; poi chiediamo al daemon Docker il
            # restart del container che sta servendo questa stessa richiesta.
            if name not in docker_source.RESTART_CONTAINERS:
                raise docker_source.DockerError("restart modem-ui non consentito")
            background_tasks.add_task(_restart_self_delayed)
            return JSONResponse({"ok": True, "container": name, "action": "restart", "delayed": True}, status_code=202)
        return await docker_source.restart_container(name)
    except docker_source.DockerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/diagnostics/rx")
def rx_stats():
    return rx_source.sample()


@app.get("/api/radio/live")
async def radio_live():
    return await live_radio.current(service.last_snapshot or {}, radio_monitor)


@app.post("/api/radio/live/{op}")
async def radio_action(op:str,request:Request):
    if op in ('watch','leave'):
        viewer=request.headers.get('x-radio-viewer','')
        if len(viewer)!=32 or any(ch not in '0123456789abcdef' for ch in viewer):
            raise HTTPException(status_code=400)
        if op=='leave':return live_radio.control('leave',viewer)
        return await live_radio.current(service.last_snapshot or {},radio_monitor,viewer,
                                        manual_lock.locked() or service.action_in_progress)
    if op not in ('start','stop'):
        raise HTTPException(status_code=404)
    if op=='start' and (manual_lock.locked() or service.action_in_progress):
        return conflict()
    return live_radio.control(op)


@app.get("/api/sqm/quality")
async def sqm_quality():
    data = await sqm_client.request('quality')
    try:
        data.update(await asyncio.to_thread(reliability.session_history,link_events.snapshot()))
    except (OSError, sqlite3.Error, ValueError):
        data['history_error'] = True
    return data


@app.get("/api/sqm")
async def sqm_status():
    return await sqm_client.request()


@app.post("/api/sqm/{mode}")
async def sqm_toggle(mode: str):
    if mode not in ('on','off'):
        raise HTTPException(400,'Modalità non valida')
    if manual_lock.locked() or service.action_in_progress or speedtest_source.status()['running']:
        return conflict()
    async with manual_lock:
        data=await sqm_client.request(mode)
        if not data.get('ok'):
            return JSONResponse(data, status_code=409)
        return data


@app.get("/api/speedtest")
async def api_speedtest_status():
    return speedtest_source.status()


@app.get("/api/speedtest/history")
async def api_speedtest_history():
    return {"results": speedtest_source.history()}


@app.post("/api/speedtest/start")
async def api_speedtest_start(raw: bool = False, adaptive_server: int = None):
    if manual_lock.locked() or service.action_in_progress:
        return conflict()
    async with manual_lock:
        if "voice" in profiles and await asyncio.to_thread(phone_busy_safe):
            if adaptive_server is not None:
                return JSONResponse({'ok':False,'stop_code':'phone'},status_code=409)
            return JSONResponse({"error":"Chiamata in corso."},status_code=409)
        if raw and not enable_sqm:
            raise HTTPException(400,"Controllo SQM non attivo")
        if adaptive_server is not None:
            result = await speedtest_source.start(raw=raw, adaptive_server=adaptive_server)
        else:
            result = await speedtest_source.start(raw=True) if raw else await speedtest_source.start()
    if not result.get("ok"):
        return JSONResponse(result, status_code=409 if result.get("running") else 503)
    return JSONResponse(result, status_code=202)



@app.get("/api/diagnostics/sources")
async def api_diagnostics_sources():
    """Stato sintetico delle sorgenti dati, senza secret."""
    return {
        "modem": {"ok": bool(service.last_snapshot.get("status")), "errors": service.last_snapshot.get("errors", []), "at_mode": os.environ.get("AT_MODE", "off")},
        "docker": await docker_source.docker_summary() if "management" in profiles else {},
        "security": {"errors": (await security_source.snapshot()).get("errors", []), "available": (await security_source.snapshot()).get("available", False)} if "security" in profiles else {},
        "sms": await asyncio.to_thread(sms_source.collector_status) if "sms" in profiles else {},
        "speedtest": speedtest_source.status(),
    }

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    origin = ws.headers.get("origin")
    host = ws.headers.get("host")
    if origin and host and urlparse(origin).netloc != host:
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        if service.last_snapshot:
            await asyncio.wait_for(ws.send_json({"type": "modem", "data": service.last_snapshot}), 2)
        ws_clients.add(ws)
        while True:
            await asyncio.wait_for(ws.receive_text(), timeout=75)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        ws_clients.discard(ws)


# Montato per ultimo: non oscura /api, /healthz e /ws.
if os.path.isdir(static_dir):
    if assets:
        assets.install(app)
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
