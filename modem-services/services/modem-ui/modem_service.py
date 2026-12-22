"""Servizio modem: stato ModemManager + radio AT, storico e azioni verificate."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque

import mmcli_source as mm
from at_channel import ATChannel, ATError, ATBusyError
from cpsi_parser import parse_cpsi
from qmi_radio import QmiRadio
from radio_history import Interruptions, normalize

log = logging.getLogger("modem.service")

POLL_INTERVAL = max(2, int(os.environ.get("POLL_INTERVAL", "5")))
HISTORY_SECONDS = max(300, int(os.environ.get("HISTORY_SECONDS", "3600")))
HISTORY_MAXLEN = max(60, HISTORY_SECONDS // POLL_INTERVAL)
RECONNECT_TIMEOUT = max(20, int(os.environ.get("RECONNECT_TIMEOUT", "60")))
RESET_TIMEOUT = max(60, int(os.environ.get("RESET_TIMEOUT", "120")))
DEFAULT_APN = os.environ.get("DEFAULT_APN", "")
AT_MODE = os.environ.get("AT_MODE", "off").strip().lower()  # socket | direct | auto | off
AT_RETRY_SECONDS = max(30, int(os.environ.get("AT_RETRY_SECONDS", "300")))


class ModemService:
    def __init__(self, at_port: str = "/dev/ttyUSB3"):
        self.at = ATChannel(port=at_port, mode=AT_MODE, socket_path=os.environ.get('AT_SOCKET', '/run/modem-at/at.sock'))
        self.radio = QmiRadio()
        self.modem_path: str | None = None
        self.history: deque = deque(maxlen=HISTORY_MAXLEN)
        self.interruptions = Interruptions('/app/data/mobile-outages.json', POLL_INTERVAL)
        self.last_snapshot: dict = {}
        self.action_in_progress: str | None = None
        self.started_at = time.time()
        self._action_lock = asyncio.Lock()
        self._snapshot_lock = asyncio.Lock()
        self._at_retry_after = 0.0
        self._at_busy_logged = False
        self._at_error_logged = False

    async def ensure_modem(self) -> bool:
        if self.modem_path is None:
            self.modem_path = await mm.discover_modem()
            if self.modem_path:
                log.info("Modem trovato: %s", self.modem_path)
                try:
                    await mm.setup_signal_polling(self.modem_path, POLL_INTERVAL)
                except mm.MmcliError as e:
                    log.warning("signal-setup fallito (non fatale): %s", e)
        return self.modem_path is not None

    async def snapshot(self) -> dict:
        """Snapshot resiliente: un errore mmcli o AT non oscura l'altra fonte."""
        async with self._snapshot_lock:
            snap = {
                "ts": time.time(), "errors": [],
                "action": self.action_in_progress,
                "ui_uptime": round(time.time() - self.started_at),
            }
            if not await self.ensure_modem():
                snap["errors"].append("modem non presente (ri-enumerazione in corso?)")
                snap.update(status=None, signal=None, cell=None)
                return self._publish(snap)

            path = self.modem_path
            try:
                try:
                    snap["status"] = await mm.get_status(path)
                except mm.MmcliError as e:
                    snap["status"] = None
                    snap["errors"].append(f"mmcli status: {e}")
                    raise
                try:
                    snap["signal"] = await mm.get_signal(path)
                except mm.MmcliError as e:
                    log.warning("mmcli signal fallito: %s", e)
                    snap["signal"] = None
                    snap["errors"].append(f"mmcli signal: {e}")
            except mm.MmcliError as e:
                log.warning("mmcli modem fallito: %s", e)
                snap.setdefault("signal", None)
                self.modem_path = None
                # ModemManager può rinumerare il modem (/0 -> /1) dopo reset o
                # ri-enumerazione USB. Prova subito una rediscovery una volta,
                # così la UI recupera senza attendere il ciclo successivo.
                try:
                    if await self.ensure_modem():
                        path = self.modem_path
                        try:
                            snap["status"] = await mm.get_status(path)
                        except mm.MmcliError as e2:
                            snap["errors"].append(f"mmcli status rediscovery: {e2}")
                        try:
                            snap["signal"] = await mm.get_signal(path)
                        except mm.MmcliError as e2:
                            snap["errors"].append(f"mmcli signal rediscovery: {e2}")
                except Exception as e2:
                    snap["errors"].append(f"modem rediscovery: {e2}")

            # CPSI aggiunge banda/PCI/cella, ma non deve contendere la tty a
            # ModemManager. In auto, EBUSY attiva un backoff silenzioso: lo
            # stato e il segnale MM restano pienamente disponibili.
            snap["at"] = {"mode": AT_MODE, "port": self.at.port, "socket": getattr(self.at, "socket_path", None), "available": False}
            if AT_MODE == "off":
                snap["cell"] = None
                snap["at"]["status"] = "disabled"
            elif AT_MODE != "socket" and time.monotonic() < self._at_retry_after:
                snap["cell"] = None
                snap["at"]["status"] = "busy-backoff"
                snap["at"]["retry_in"] = max(0, round(self._at_retry_after - time.monotonic()))
            else:
                try:
                    raw = await self.at.command("AT+CPSI?")
                    snap["cell"] = parse_cpsi(raw)
                    snap["cell"].pop("raw", None)
                    snap["at"].update(available=True, status="ok")
                    if self._at_busy_logged:
                        log.info("Porta AT nuovamente disponibile: %s", self.at.port)
                    self._at_busy_logged = False
                    if self._at_error_logged:
                        log.info("Canale AT nuovamente disponibile (%s)", AT_MODE)
                    self._at_error_logged = False
                except ATBusyError as e:
                    snap["cell"] = None
                    snap["at"]["status"] = "busy"
                    self._at_retry_after = time.monotonic() + AT_RETRY_SECONDS
                    snap["at"]["retry_in"] = AT_RETRY_SECONDS
                    # Una sola riga per periodo di backoff, non una ogni 5 s.
                    if not self._at_busy_logged:
                        log.warning("AT opzionale non disponibile: %s; uso ModemManager e ritento tra %ss",
                                    e, AT_RETRY_SECONDS)
                    self._at_busy_logged = True
                except ATError as e:
                    if not self._at_error_logged:
                        log.warning("AT opzionale fallito: %s", e)
                    self._at_error_logged = True
                    snap["cell"] = None
                    snap["at"]["status"] = "error"
                    snap["errors"].append(f"at: {e}")

            # Shared QMI proxy reads never take over AT ports or change registration.
            radio = await self.radio.get(snap.get('status'))
            if radio.get('cell') is not None:
                snap['cell'] = radio['cell']
            snap['radio'] = {k:v for k,v in radio.items() if k != 'cell'}
            return self._publish(snap)

    def _publish(self, snap):
        point = normalize(snap)
        self.history.append(point)
        snap['point'] = point
        snap['history_limit'] = HISTORY_MAXLEN
        snap['outages'] = self.interruptions.observe(snap['ts'], (snap.get('status') or {}).get('state'))
        self.last_snapshot = snap
        return snap

    async def reconnect(self, *, guard) -> dict:
        async with self._action_lock:
            self.action_in_progress = "reconnect"
            t0 = time.time()
            try:
                if not await self.ensure_modem():
                    return {"ok": False, "error": "modem non presente"}
                status = await mm.get_status(self.modem_path)
                apn = status.get("apn") or DEFAULT_APN
                if not apn:
                    return {"ok": False, "error": "Configura PDM_APN prima della riconnessione"}
                await guard()
                log.info("Riconnessione manuale richiesta")
                await mm.action_reconnect(self.modem_path, apn)
                deadline = time.monotonic() + RECONNECT_TIMEOUT
                while time.monotonic() < deadline:
                    await asyncio.sleep(3)
                    try:
                        st = await mm.get_status(self.modem_path)
                        if st.get("state") == "connected":
                            dt = round(time.time() - t0, 1)
                            log.info("Reconnect OK in %ss", dt)
                            return {"ok": True, "seconds": dt}
                    except mm.MmcliError:
                        continue
                return {"ok": False, "error": f"non connesso dopo {RECONNECT_TIMEOUT}s",
                        "seconds": round(time.time() - t0, 1)}
            except mm.MmcliError as e:
                return {"ok": False, "error": str(e)}
            finally:
                self.action_in_progress = None

    async def reset(self, *, guard) -> dict:
        async with self._action_lock:
            self.action_in_progress = "reset"
            t0 = time.time()
            try:
                if not await self.ensure_modem():
                    return {"ok": False, "error": "modem non presente"}
                await guard()
                log.warning("Reset manuale richiesto")
                await mm.action_reset(self.modem_path)
                self.modem_path = None
                deadline = time.monotonic() + RESET_TIMEOUT
                while time.monotonic() < deadline:
                    await asyncio.sleep(5)
                    if await self.ensure_modem():
                        break
                else:
                    return {"ok": False, "error": f"modem non riapparso in {RESET_TIMEOUT}s"}
                while time.monotonic() < deadline:
                    await asyncio.sleep(5)
                    try:
                        st = await mm.get_status(self.modem_path)
                        if st.get("state") == "connected":
                            dt = round(time.time() - t0, 1)
                            log.info("Reset completo, connesso in %ss", dt)
                            return {"ok": True, "seconds": dt}
                    except mm.MmcliError:
                        continue
                return {"ok": False,
                        "error": f"modem riapparso ma non connesso entro {RESET_TIMEOUT}s — potrebbe servire un reconnect",
                        "seconds": round(time.time() - t0, 1)}
            except mm.MmcliError as e:
                return {"ok": False, "error": str(e)}
            finally:
                self.action_in_progress = None
