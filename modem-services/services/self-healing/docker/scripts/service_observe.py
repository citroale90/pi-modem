"""Passive companion to the locked healing loop. Never controls services."""
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

ROOT = Path('/run/pdm-report')


def read(file):
    try:
        with (ROOT/file).open('rb') as f:
            value = json.loads(f.read(32768))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write(file, value):
    tmp = ROOT/(file+'.tmp')
    tmp.write_text(json.dumps(value))
    tmp.chmod(0o644)
    tmp.replace(ROOT/file)


def probe_tcp(port):
    try:
        with socket.create_connection(('127.0.0.1', port), 0.6):
            return True
    except OSError:
        return False


def probes():
    if os.getenv('PDM_RUSTDESK') == '1':
        try:
            udp = bool(subprocess.check_output(['ss','-H','-lun','sport = :21116'], timeout=2).strip())
        except (OSError,subprocess.SubprocessError):
            udp = None
        yield 'hbbs', udp if not udp else all(map(probe_tcp, (21115,21116,21118)))
        yield 'hbbr', all(map(probe_tcp, (21117,21119)))
    port = os.getenv('PDM_TERMIX_PORT', '')
    if port.isdecimal() and 0 < int(port) < 65536:
        conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=1.5)
        try:
            conn.request('GET', '/')
            yield 'termix', 200 <= conn.getresponse().status < 400
        except (OSError,http.client.HTTPException):
            yield 'termix', False
        finally:
            conn.close()


def outcome(service):
    try:
        raw = subprocess.check_output(['docker','inspect','--format','{{json .State}}',service],
                                      timeout=2,stderr=subprocess.DEVNULL)
        state = json.loads(raw)
        if not state.get('Running'):
            return 'failed'
        status = (state.get('Health') or {}).get('Status')
        return {'healthy':'verified','unhealthy':'failed'}.get(status,'unverified')
    except (ValueError,OSError,subprocess.SubprocessError):
        return 'unverified'


def main(args):
    now = int(time.time())
    data = read('checks.json')
    events = data.get('events', [])[-63:]
    if args:
        service, status = args
        if status not in ('pending','failed') or not re.fullmatch(r'[\w.-]{1,90}', service):
            return
        events.append(dict(t=now, service=service, result=status))
    else:
        previous = data.get('checks', {}) if 0 <= now-data.get('t',0) < 360 else {}
        checks = {}
        for name, ok in probes():
            count = 0 if ok is not False else min(3, previous.get(name,{}).get('fails',0)+1)
            checks[name] = dict(fails=count, state='ok' if ok else 'unknown' if ok is None else
                                'failed' if count >= 3 else 'checking')
        for e in events:
            if e['result'] == 'pending' and now-e['t'] >= 45:
                e['result'] = outcome(e['service']) if now-e['t'] < 600 else 'unverified'
        data.update(t=now, checks=checks)
    data['events'] = events
    write('checks.json',data)


if __name__ == '__main__':
    if ROOT.is_dir():
        main(sys.argv[1:])
