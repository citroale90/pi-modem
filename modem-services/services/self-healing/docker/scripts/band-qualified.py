"""Read-only assessment of a 24h B3 qualification window."""
import os
import json
import statistics
import time
from pathlib import Path

START = int(os.getenv("PDM_QUALIFICATION_START","0"))
END = START + 86400
ROOT = Path('/var/lib/self-healing/qualification')


def qualify(d, now):
    if (d['begin'], d['end']) != (START, END) or not END <= d['generated'] <= now:
        return 'window'
    if d['samples'] < 8554 or d['radio_samples'] < 1426 or any(
            t - s > 60 for s, t in d['gaps']):
        return 'coverage'
    if d['profiles']['B3'] != d['radio_samples'] or d['nr_detected'] < .99*d['radio_samples']:
        return 'bands'
    if d['last_radio']['mm'] != 'connected' or not d['last_radio']['radio']['nr']:
        return 'final-radio'
    if d['mm_events'] != [] or any(n > 1 for _, _, n in d['both_failed']):
        return 'outage'
    h = d['self_healing']
    if not h or h['read_errors'] or h['cycles'] < 600 or any(
            x['event'] not in ('identity_change', 'armed') for x in h['events']):
        return 'recovery'
    if any(x['missed'] > .001*d['samples'] or x['without_speed']['p95'] > 80
           for x in d['latency']) or len(d['latency']) != 2:
        return 'latency'
    if d['events'][-1]['msg'] != 'monitor complete' or any(
            not e['msg'].startswith(('monitor ', 'start B3-', 'end B3-')) for e in d['events']):
        return 'events'
    tests = d['speed']
    if len(tests) != 6:
        return 'tests'
    for i, t in enumerate(tests):
        if not t['valid'] or t['profile'] != f'B3-slot{i}' or not START <= t['ts'] < END:
            return 'test'
        if [x['kind'] for x in t['phases']] != ['idle', 'down', 'up']:
            return 'phases'
    if not (statistics.mean(t['phases'][1]['Mbps'] for t in tests) >= 50 and
            statistics.mean(t['phases'][2]['Mbps'] for t in tests) >= 20):
        return 'throughput'
    return 'approved'


def check(root, now):
    if now < END or not (root/'done').is_file():
        return 'pending'
    if (root/'fallback').exists() or (root/'aborted').exists() or not (root/'committed').is_file():
        return 'interrupted'
    p = root/'report.json'
    if not p.is_file() or p.is_symlink() or p.stat().st_size > 1048576:
        return 'missing'
    return qualify(json.loads(p.read_bytes()), now)


if __name__ == '__main__':
    try:
        print(check(ROOT, time.time()))
    except (OSError, KeyError, TypeError, IndexError, ValueError):
        print('invalid')
