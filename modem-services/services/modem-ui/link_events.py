"""Osservazioni passive. In archivio solo orari, mai indirizzi o testo dei log."""
import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time

import docker_source
from self_healing_source import _parse_log_ts

log = logging.getLogger("modem.link")
# Read only the timestamp of explicit changes. Initial discovery is not a change.
WATCHDOG_TIMES = r"""
f=/var/log/watchdog/watchdog.log
[ -f "$f" ] && [ -r "$f" ] && [ ! -L "$f" ] || exit 1
tail -c 131072 "$f" | awk '/^\[.*\] \[watchdog\] \[INFO\] IP pubblico cambiato: / {print substr($0,1,21)}' | tail -n 50
echo done
"""
ROW = re.compile(r'^(Deleted\s+)?\d+:\s+([^\s@]+)(?:@\S+)?\s+inet\s+([0-9.]+)/\d+\s+.*?\bscope global\b')
LINK = re.compile(r'^(\d+):\s+([^\s@]+)(?:@\S+)?:\s+<([^>]*)>')
LIMIT = 50


def lan_port(wwan):
    ports = os.getenv('NETWORK_INTERFACES','').split(',')
    for port in [os.getenv('PDM_LAN',''), *ports]:
        if not re.fullmatch(r'[\w.-]{1,15}',port) or port in (wwan,'lo','.','..'):
            continue
        bridge = Path('/sys/class/net')/port/'brif'
        if bridge.is_dir():
            try:
                members = list(bridge.iterdir())
            except OSError:
                continue
            if len(members)!=1:
                continue
            return members[0].name
        return port



def valid(t):
    return type(t) in (float, int) and 0 < t <= time.time() + 5


class LinkEvents:
    def __init__(self, path='/app/data/link-events.json', interface=None):
        self.path = Path(path)
        self.interface = interface or os.getenv('WWAN_INTERFACE', 'wwan0')
        self.changes, self.gaps = [], []
        self.lan = lan_port(self.interface)
        self.lan_up = self.lan_pending = None
        self.ethernet, self.repairs = [], []
        self.ready = self.watch_ok = False
        self.saved = True
        self.addresses = set()
        self.pending = None
        self.since = None
        try:
            raw = json.loads(self.path.read_text())
            self.changes = sorted({t for t in raw['changes'] if valid(t)}, reverse=True)[:LIMIT]
            self.gaps = [[a,b] for a,b in raw['gaps'] if valid(a) and valid(b) and a <= b][:LIMIT]
            self.ethernet = [[a,b] for a,b in raw.get('ethernet',[]) if valid(a) and valid(b) and a<b][:256]
            self.repairs = [dict(t=e['t'],service=e['service']) for e in raw.get('repairs',[])
                            if isinstance(e,dict) and valid(e.get('t')) and e.get('service') in ('modem','runtime','host')][:LIMIT]
        except FileNotFoundError:
            pass
        except (KeyError, OSError, TypeError, ValueError):
            self.saved = False
            log.warning("Storico IPv4 non leggibile")

    def save(self):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as out:
                tmp = out.name
                json.dump(dict(changes=self.changes, gaps=self.gaps, ethernet=self.ethernet, repairs=self.repairs), out, allow_nan=False)
            os.replace(tmp, self.path)
            self.saved = True
        except (OSError, ValueError):
            self.saved = False
            if tmp:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
            log.warning("Salvataggio eventi IPv4 non riuscito")

    def update_changes(self, output):
        lines = output.strip().splitlines()
        if not lines or lines[-1] != 'done':
            raise ValueError('incomplete')
        times = {_parse_log_ts(s) for s in lines[:-1]}
        recent = sorted(set(self.changes) | {t for t in times if valid(t)}, reverse=True)[:LIMIT]
        if recent != self.changes:
            self.changes = recent
            self.save()

    def update_repairs(self, lines):
        # The approved watchdog command remains byte-for-byte identical. The
        # supervisor already reports service restarts in checks.json.
        actions = {(e['t'],e['service']) for e in self.repairs}
        for line in lines.splitlines():
            if re.search(r'\[5G\] Avvio [A-Za-z0-9_-]+ sul solo modulo cellulare$|'
                         r'\[5G-Pi\] ModemManager non risponde, unico tentativo di riavvio del servizio$',line):
                key = 'modem'
            elif line.endswith('[L3] Docker KO confermato: restart daemon via namespace host'):
                key = 'runtime'
            elif '[L4]' in line and line.endswith('REBOOT HOST in esecuzione'):
                key = 'host'
            else:
                continue
            stamp = _parse_log_ts(line)
            if valid(stamp):
                actions.add((stamp,key))
        repairs = [dict(t=t,service=k) for t,k in sorted(actions,reverse=True)[:LIMIT]]
        if repairs != self.repairs:
            self.repairs = repairs
            self.save()

    async def watchdog(self):
        while True:
            try:
                r = await docker_source.exec_command('self-healing', ['/bin/sh','-c',WATCHDOG_TIMES],timeout_s=4)
                if r.get('exit_code') not in (0, None) or r.get('running'):
                    raise ValueError('unavailable')
                self.update_changes(r['output'])
                self.watch_ok = True
            except Exception:
                self.watch_ok = False
            try:
                recent = await docker_source.container_logs('self-healing',120)
                self.update_repairs(recent.get('logs') or '')
            except Exception:
                log.debug('Registro degli interventi non disponibile')
            await asyncio.sleep(60)

    def event(self, line, now):
        # Reuse the same netlink listener. Ignore virtual ports and initial carrier state.
        line = re.sub(r'^\[(?:LINK|ADDR)\]\s*','',line)
        link = LINK.match(line)
        if link and link[2]==self.lan:
            up = 'LOWER_UP' in link[3].split(',')
            if self.lan_up and not up:
                self.lan_pending = now
            elif up and self.lan_pending is not None:
                if now>self.lan_pending:
                    self.ethernet = [[self.lan_pending,now], *self.ethernet[:255]]
                    self.save()
                self.lan_pending = None
            self.lan_up = up
            return
        match = ROW.match(line)
        if not match or match[2] != self.interface:
            return
        deleted, _, addr = match.groups()
        if deleted:
            if addr in self.addresses:
                self.addresses.remove(addr)
                if not self.addresses:
                    self.pending = now
        else:
            if self.pending is not None and self.pending <= now:
                self.gaps = [[self.pending, now], *self.gaps[:LIMIT-1]]
                self.save()
            self.pending = None
            self.addresses.add(addr)

    async def listen(self):
        # Passive subscription only. Seed address and carrier state after subscribing.
        while True:
            proc = seed = None
            self.pending = None
            self.addresses.clear()
            self.lan_pending = self.lan_up = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    'stdbuf','-oL','ip','-o','monitor','address','link',
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                seed = await asyncio.create_subprocess_exec(
                    'ip','-o','-4','address','show',stdout=asyncio.subprocess.PIPE)
                out, _ = await asyncio.wait_for(seed.communicate(), 5)
                if seed.returncode:
                    raise OSError('seed')
                if self.lan:
                    with contextlib.suppress(OSError):
                        self.lan_up = (Path('/sys/class/net')/self.lan/'carrier').read_text().strip()=='1'
                self.since = time.time()
                for line in out.decode(errors='replace').splitlines():
                    self.event(line, self.since)
                self.ready = True
                async for line in proc.stdout:
                    text = line.decode(errors='replace')
                    if 'buffer space' in text or 'Message truncated' in text or 'overrun' in text.lower():
                        break
                    self.event(text, time.time())
            except (OSError, ValueError, TimeoutError):
                log.warning('Lettura eventi IPv4 sospesa')
            finally:
                self.ready = False
                self.since = self.pending = None
                for child in (proc, seed):
                    if child is not None and child.returncode is None:
                        with contextlib.suppress(ProcessLookupError):
                            child.kill()
                        await child.wait()
            await asyncio.sleep(10)

    def snapshot(self):
        return dict(active=self.ready, since=self.since, ipv4=bool(self.addresses) if self.ready else None,
                    pending=self.pending, lan_pending=self.lan_pending, gaps=self.gaps[:10], changes=self.changes[:10],
                    watchdog=self.watch_ok, saved=self.saved)
