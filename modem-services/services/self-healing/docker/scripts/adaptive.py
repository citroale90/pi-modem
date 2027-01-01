"""One step per locked self-healing cycle. No sleeps, radio writes or services here."""
import http.client
import json
import os
import socket
import sys
import time

sys.path.insert(0, '/opt')
from line_quality import ADAPTIVE_STATE, BANDS, ROOT, STOP_CODES, better, decision, score, trial_plan, write

DAY = 86400


def safe(q, profile, now):
    return (type(q.get('age')) in (int,float) and type(q.get('observed')) in (int,float)
            and all(q.get(k) is True for k in ('ok','active','enabled','quiet','storage'))
            and q.get('call') is False and q.get('remote') is False
            and q.get('profile') == profile and q.get('preferred') == 'adaptive'
            and q.get('ddns') == 'sync' and q.get('session',{}).get('busy') is False
            and 0 <= q['age'] <= 12 and 0 <= now-q['observed'] <= 300)


def quality():
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2)
        s.connect('/run/pi-sqm/control')
        s.sendall(b'quality\n')
        return json.loads(s.makefile('rb').readline(65536))


def panel(server=None):
    # Use the same lock, call check, CAKE and result history as a manual test.
    c = http.client.HTTPConnection('127.0.0.1', int(os.getenv('PDM_HTTP_PORT','8900')), timeout=4)
    try:
        if server is None:
            c.request('GET', '/api/speedtest')
        else:
            c.request('POST', '/api/speedtest/start?adaptive_server='+str(int(server)),
                      body=b'', headers={'x-modem-ui':'1'})
        r = c.getresponse()
        data = json.loads(r.read(65536))
        if not isinstance(data,dict):
            return {}
        if r.status in (200,202):
            return data
        if server is not None and r.status in (409,503):
            return {'ok':False,'stop_code':data.get('stop_code','start')}
        return {}
    except (OSError,ValueError,http.client.HTTPException):
        return {}
    finally:
        c.close()


def result(data, start, profile):
    row = data.get('result') or {}
    if (data.get('status') != 'done' or row.get('adaptive') != profile
            or not start-1 <= (data.get('started_at') or 0) <= start+15
            or row.get('sqm') != 'active'):
        return None
    fields = [row.get(k) for k in ('download_mbps','upload_mbps','download_latency_ms','upload_latency_ms')]
    server = str((row.get('server') or {}).get('id'))
    if (not server.isascii() or not server.isdecimal() or not 1 <= int(server) <= 99999999
            or not all(type(v) in (float,int) and 0 < v < 1000000 for v in fields)):
        return None
    dl, ul, rd, ru = fields
    return dict(rate=dl,upload=ul,rtt=(rd+ru)/2,server=int(server))


def step(s, q, current, now, tests, api=panel, save=lambda:None):
    """Return one verified destination or hold. Reserve probes before starting."""
    if current not in BANDS or not safe(q,current,now):
        return
    phase = s.get('phase','idle')
    if phase not in ('idle','baseline','outbound','probe','return','watch'):
        return
    old, target = s.get('previous'), s.get('target')
    if phase != 'idle' and (old not in BANDS or target not in BANDS or old == target):
        return
    if now < max(s.get('at',0), s.get('tested',0), s.get('moved',0)):
        return

    def record(row):
        samples = [v for v in s.get('samples',[]) if 0 <= now-v['t'] <= 7*DAY]
        samples.append(dict(row,profile=current,t=s['at']))
        s['samples'] = samples[-32:]  # Two pairs per day over the seven-day history.

    def stopped(code, at=None):
        if not isinstance(code,str) or code not in STOP_CODES:
            code = 'metrics'
        s['last_stop'] = dict(t=at or now,profile=current,code=code)

    def read_result():
        if now-s['at'] > 600:
            stopped('expired')
            return None
        data = api()
        row = result(data,s['at'],current)
        if not row:
            start = data.get('started_at')
            if type(start) in (float,int) and s['at']-1 <= start <= s['at']+15:
                end = data.get('finished_at')
                stopped(data.get('stop_code'),int(end) if type(end) in (float,int) and start<=end<=now else None)
            else:
                stopped('metrics')
        return row

    def finish(why):
        s.pop('slot_end', None)
        s.update(phase='idle',why=why,at=now)

    def rollback():
        s.update(phase='return',why='revert',at=now)
        return old if current!=old else None

    def probe(stage, server):
        s.update(phase=stage,at=now,why='measure')
        save()
        reply = api(server)
        if not reply.get('ok'):
            stopped(reply.get('stop_code','start'))
            if stage == 'probe':
                return rollback()
            finish('incomplete')

    # A busy line may have delayed the next cycle. Never move or start the
    # second test after the slot. A pending return keeps its normal priority.
    deadline = s.get('slot_end')
    if deadline and phase in ('baseline','outbound') and now >= deadline - 60:
        stopped('expired')
        if phase == 'baseline' or current == old:
            return finish('incomplete')
        return rollback()

    # The approved QMI transitions have no direct B3 -> multi operation.
    # B7 is an intermediate step, subject to the same guards and settling time.
    if s.get('via') and current == 'b7':
        if phase == 'return':
            return old
        if phase == 'outbound':
            return target if now-s['at'] <= 900 else rollback()
    if current != 'b3':
        s.pop('via',None)

    if phase == 'return':
        if current == old:
            finish('restored')
        elif current == target:
            return old
        else:
            finish('external')
        return

    if phase == 'idle':
        if now - q['changed'] < 900 or now - s.get('at',0) < 3600:
            return
        plan = trial_plan(s, now, tests == 'pair')
        if plan.get('phase') == 'invalid':
            return
        recent = [t for t in s.get('moves',[]) if 0 <= now-t < DAY]
        if len(recent) >= 2:
            return
        comp = q['comparison']
        candidate = comp.get('suggested')
        known = comp['profiles']
        if candidate in BANDS and candidate != current:
            # Even a qualified move is provisional until measured on this line.
            points = score(known)
            if better(points,current) != candidate:
                return
            s.pop('slot_end', None)
            s.update(previous=current,target=candidate,phase='outbound',at=now,why='history',
                     points=points,base=known[current],paired=False,moved=now,moves=recent+[now])
            return candidate

        if tests not in ('active','pair') or (tests == 'active' and current in known):
            return
        if 'next_test' in plan:
            return
        # During training, favour the least observed alternative for this hour.
        # Afterwards, only fill holes in the ordinary hourly history.
        tried = s.get('tried', {})
        if 'slot_end' in plan:
            days = comp.get('days', {})
            target = min((p for p in BANDS if p != current),
                         key=lambda p: (days.get(p, 0), tried.get(p, 0)))
            s['slot_end'] = plan['slot_end']
        else:
            missing = [p for p in BANDS if p!=current and (p not in known or current not in known)]
            if not missing:
                return
            target = min(missing, key=lambda p: tried.get(p, 0))
            s.pop('slot_end', None)
        s['prior_test'] = s.get('tested', 0)
        s.update(previous=current,target=target,paired=tests=='pair',tested=now,moves=recent,
                 points={},base=None)
        return probe('baseline',0)

    if phase == 'baseline':
        if current != old:
            return finish('external')
        row = read_result()
        if not row:
            return finish('incomplete')
        record(row)
        if not s['paired'] or tests != 'pair':
            return finish('sampled')
        s.setdefault('tried',{})[target] = now
        s.update(base=row,phase='outbound',at=now,why='compare',moved=now)
        s['moves'].append(now)
        return target

    if current != target:
        # Retry an interrupted move only through the normal guarded path.
        if current != old or phase != 'outbound' or now-s['at']>600:
            return finish('external')
        return target

    if phase == 'probe':
        row = read_result()
        if not row:
            return rollback()
        if row['server'] != s['base']['server']:
            stopped('server')
            return rollback()
        record(row)
        points = score({old:s['base'],target:row})
        s.update(points=points)
        if better(points,old) != target:
            return rollback()
        return finish('kept')

    if phase == 'outbound':
        if s['paired']:
            if tests!='pair' or now-s['at']>1200:
                stopped('policy' if tests!='pair' else 'expired')
                return rollback()
            return probe('probe',s['base']['server'])
        s.update(phase='watch',at=now,why='observe')
        return

    # Compare like traffic with like traffic. Never infer capacity from an idle link.
    observed = q.get('recent')
    if observed and now-s['at'] >= 300:
        points = score({old:s['base'],target:observed})
        s.update(points=points)
        if better(points,old) != target:
            return rollback()
        return finish('kept')
    if now-s['at'] >= 1800:
        return rollback()


def run(current, check=False):
    now = int(time.time())
    q = quality()
    if not safe(q,current,now):
        return
    if check:
        print('ready')
        return
    s = decision(ROOT)
    if s.get('phase') == 'invalid':
        return
    before = json.dumps(s)
    s['v'] = 1
    def save():
        write(ROOT/ADAPTIVE_STATE,s)
    tests = os.getenv('SQM_TRIALS','off')
    dst = step(s,q,current,now,tests if tests in ('active','pair') else 'off',save=save)
    if current == 'b3' and dst == 'multi':
        s['via'] = True
        dst = 'b7'
    if json.dumps(s) != before:
        save()
    if dst in BANDS and dst != current:
        reason = {'return':'ripristino','outbound':'verifica' if s['paired'] else 'adaptive'}[s['phase']]
        print(dst, reason)


if __name__ == '__main__':
    run(sys.argv[1], len(sys.argv)>2 and sys.argv[2]=='check')
