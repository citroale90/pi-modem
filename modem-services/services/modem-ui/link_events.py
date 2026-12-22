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
LIMIT = 50


def valid(t):
    return type(t) in (float, int) and 0 < t <= time.time() + 5


class LinkEvents:
    def __init__(self, path='/app/data/link-events.json', interface=None):
        self.path = Path(path)
        self.interface = interface or os.getenv('WWAN_INTERFACE', 'wwan0')
        self.changes, self.gaps = [], []
        self.ready = self.watch_ok = False
        self.saved = True
        self.addresses = set()
        self.pending = None
        self.since = None
        try:
            raw = json.loads(self.path.read_text())
            self.changes = sorted({t for t in raw['changes'] if valid(t)}, reverse=True)[:LIMIT]
            self.gaps = [[a,b] for a,b in raw['gaps'] if valid(a) and valid(b) and a <= b][:LIMIT]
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
                json.dump(dict(changes=self.changes, gaps=self.gaps), out, allow_nan=False)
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
            await asyncio.sleep(60)

    def event(self, line, now):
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
        # iproute2 subscribes to address events only. No link configuration commands.
        while True:
            proc = seed = None
            self.pending = None
            self.addresses.clear()
            try:
                proc = await asyncio.create_subprocess_exec(
                    'stdbuf','-oL','ip','-o','-4','monitor','address',
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                seed = await asyncio.create_subprocess_exec(
                    'ip','-o','-4','address','show',stdout=asyncio.subprocess.PIPE)
                out, _ = await asyncio.wait_for(seed.communicate(), 5)
                if seed.returncode:
                    raise OSError('seed')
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
                    pending=self.pending, gaps=self.gaps[:10], changes=self.changes[:10],
                    watchdog=self.watch_ok, saved=self.saved)
