"""Sample existing local observations only. No probes or device controls."""
import asyncio
from contextlib import closing
import json
import logging
import math
from pathlib import Path
import sqlite3
import time

DB = Path('/app/data/reliability.sqlite3')
REPORT = Path('/run/pdm-report')
DAY = 86400
STEP = 30
STATES = ('disabled','inhibited','learning','waiting','veto','armed','observing','pending',
          'sent_unverified','verified','esp_veto','held','healthy','blocked','quiet','cooldown')
_task = None
_next = 0


def num(v, lo=0, hi=1e9):
    return v if type(v) in (float, int) and lo <= v <= hi else None


def read(name, now, lifetime):
    try:
        with (REPORT/name).open('rb') as f:
            data = json.loads(f.read(32768))
        if isinstance(data, dict) and num(data.get('t'),now-lifetime,now+5) is not None:
            return data
    except (OSError,ValueError,RecursionError):
        pass
    return {}


def telemetry(now):
    h = read('host.json',now,90)
    source = h.get('power')
    p = {}
    if isinstance(source, dict):
        p = {k:num(source.get(k),0,2**32-1) for k in ('current','usb','flags','reset','uptime','temp','volts')}
        cores = source.get('cores')
        p['cores'] = [num(x,0,10000) for x in cores] if isinstance(cores,list) and len(cores)==4 else []
    src = h.get('duo')
    duo = {}
    if isinstance(src,dict) and num(src.get('age'),0,70) is not None:
        age = max(0,now-h['t']+src['age'])
        if age <= 95:
            duo = {k:src[k] for k in ('router','modem') if src.get(k) in STATES}
            duo.update(age=age,locked=src.get('locked') is True)
    resource = h.get('resources')
    metrics = {}
    if isinstance(resource,dict):
        for k in ('available','swap_used','swap_total','zram','oom','swap_io','psi','scan_min','scan_oom','scan_io','scan_psi','scan_seconds','export'):
            value = num(resource.get(k),0,now+5 if k=='export' else 2**45)
            if value is not None:
                metrics[k] = value
    proof = read('restore.json',now,31*DAY)
    if type(proof.get('ok')) is bool:
        metrics.update(restore_at=proof['t'],restore_ok=proof['ok'])
    svc = read('checks.json',now,360).get('checks')
    probes = {}
    if isinstance(svc,dict):
        for k in ('termix','hbbs','hbbr'):
            entry = svc.get(k)
            if isinstance(entry,dict) and entry.get('state') in ('ok','checking','failed','unknown'):
                probes[k] = entry['state']
    if type(h.get('dns')) is bool:
        probes['dns'] = 'ok' if h['dns'] else 'failed'
    a = read('assurance.json',now,420)
    assurance = {k:num(a.get(k),1,now+5) for k in ('success','sent','pending')}
    for k in ('scan','acl'):
        if a.get(k) in ('ok','unknown','overdue','running','failed'):
            probes[k] = a[k]
    reason = a.get('error')
    if reason in ('transport_or_config','http_401','http_403','http_429'):
        assurance['error'] = reason
    return dict(power=p,duo=duo,resources=metrics,checks=probes,observed=h.get('t'),assurance=assurance)


def sample(now, sqm, point, mimo, quality):
    trace = sqm.get('trace') or []
    last = trace[-1] if trace and isinstance(trace[-1],list) else []
    fresh = (sqm.get('mode')=='active' and len(last)>=7 and
             num(last[0],now-15,now+2) is not None)
    pings = sqm.get('ping')
    online = rtt = None
    if fresh and isinstance(pings,list) and len(pings)>=2:
        good = [n for n in pings if num(n,0,60000) is not None]
        if good:
            online, rtt = 1, min(good)
        elif all(n is None for n in pings):
            online = 0
    radio = 'nr' if num(point.get('nr_rsrp'),-180,0) is not None else 'lte'
    freq = quality.get('profile')
    if freq not in ('b3','multi','b7') or not quality.get('active') or num(quality.get('age'),0,15) is None:
        freq = None
    layers = None
    if mimo and num(mimo.get('ts'),now-10,now+2) is not None:
        blocks = mimo.get('blocks')
        if isinstance(blocks,list) and len(blocks)==4 and all(num(x) is not None for x in blocks) and sum(blocks):
            layers = 1 + max(range(4),key=blocks.__getitem__)
    power = telemetry(now)['power']
    return (now,online,rtt,num(last[1]) if fresh else None,num(last[2]) if fresh else None,
            num(point.get(radio+'_rsrp'),-180,0),num(point.get(radio+'_snr'),-60,80),
            layers,freq,power.get('flags'),power.get('temp'),power.get('volts'),power.get('usb'),
            power.get('uptime'),power.get('current'),power.get('reset'))


def store(row,sqm=None,point=None):
    with closing(sqlite3.connect(DB,timeout=1)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS samples(t INTEGER PRIMARY KEY, ok, rtt, dl, ul,
                    rsrp, sinr, layers, profile, flags, temp, volts, usb, uptime, ma, reset)''')
        db.execute('INSERT OR IGNORE INTO samples VALUES ('+','.join(['?']*len(row))+')',row)
        if sqm is not None and point is not None and type(sqm.get('verified_call')) is bool:
            db.execute('CREATE TABLE IF NOT EXISTS context(t INTEGER PRIMARY KEY,voice INTEGER,rsrq REAL)')
            radio = 'nr' if num(point.get('nr_rsrp'),-180,0) is not None else 'lte'
            rsrq = num(point.get(radio+'_rsrq'),-50,10) if num(point.get('ts'),row[0]-15,row[0]+2) is not None else None
            db.execute('INSERT OR IGNORE INTO context VALUES(?,?,?)',(row[0],int(sqm['verified_call']),rsrq))
            db.execute('DELETE FROM context WHERE t<? OR t>?',(row[0]-30*DAY,row[0]+STEP))
        db.execute('DELETE FROM samples WHERE t<? OR t>?',(row[0]-30*DAY,row[0]+STEP))


async def collect(point,mimo):
    import sqm_client
    try:
        sq = await sqm_client.request()
        q = await sqm_client.request('quality') if sq.get('ok') else {}
        def persist():
            store(sample(int(time.time()),sq,point,mimo,q),sq,point)
        await asyncio.to_thread(persist)
    except Exception as exc:
        logging.warning('Reliability sample unavailable (%s)',type(exc).__name__)


def tick(point,mimo):
    global _next, _task
    if time.monotonic() >= _next and (_task is None or _task.done()):
        _next = time.monotonic()+STEP-1
        _task = asyncio.create_task(collect(point or {},mimo))


def incidents(rows):
    # A missing second observation cannot establish an outage or a recovery.
    start = prev = None
    events = []
    for t,ok in rows:
        if prev is None or t-prev > STEP*1.6 or ok is None:
            start = None
        if ok == 0:
            if start is None:
                start = t
            elif prev == start:
                events.append(dict(t=start,end=None))
        elif ok and start is not None:
            if prev != start:
                events[-1]['end'] = t
            start = None
        prev = t
    return events


def eventlog(now,days):
    events = []
    for file,kind in [('checks.json','repair'),('updates.json','update')]:
        actions = read(file,now,31*DAY).get('events')
        if not isinstance(actions,list):
            continue
        for e in actions[-64:]:
            if not isinstance(e,dict) or num(e.get('t'),now-days*DAY,now) is None:
                continue
            if e.get('result') in ('pending','verified','failed','unverified','rollback','rollback_failed'):
                key = e.get('service')
                events.append(dict(t=e['t'],kind=kind,result=e['result'],
                  service=key if key in ('modem-ui','self-healing','autoheal','termix','ddns-updater','caddy','eth-server') else None))
    return events


def report(days,now=None):
    if days not in (1,7,30):
        raise ValueError()
    now = int(time.time()) if now is None else now
    start = now-days*DAY
    data = telemetry(now)
    events = eventlog(now,days)
    bins = [dict(n=0,up=0) for _ in range(24)]
    data.update(days=days,now=now,bins=bins,coverage=0,availability=None,mttr=None,count=0,
                last=None,summary={},radio=[],events=events)
    if DB.is_file():
        with closing(sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT t,ok FROM samples WHERE t BETWEEN ? AND ? ORDER BY t',(start,now)).fetchall()
            outage = incidents(rows)
            completed = [e['end']-e['t'] for e in outage if e['end']]
            for t,ok in rows:
                if ok is None:
                    continue
                b = bins[min(23,int((t-start)*24/(days*DAY)))]
                b['n'] += 1
                b['up'] += ok
                data['last'] = t
            n = sum(b['n'] for b in bins)
            if n:
                data.update(availability=100*sum(b['up'] for b in bins)/n,coverage=min(100,100*n*STEP/(days*DAY)))
            data.update(count=len(outage),mttr=round(sum(completed)/len(completed)) if completed else None)
            events.extend(dict(e,kind='outage') for e in outage[-32:])
            data['summary'] = dict(db.execute('''SELECT min(volts) vmin,max(temp) peak,
              count(CASE WHEN flags & 1 THEN 1 END) low,
              count(CASE WHEN flags & 4 THEN 1 END) throttled,
              count(CASE WHEN usb > 0 THEN 1 END) usb,
              max(CASE WHEN flags & 1 OR usb > 0 THEN dl+ul END) concurrent
              FROM samples WHERE t BETWEEN ? AND ?''',(start,now)).fetchone())
            data['radio'] = [dict(x) for x in db.execute('''SELECT profile,count(*) n,
               round(avg(rsrp),1) rsrp,round(avg(sinr),1) sinr,round(avg(rtt),1) rtt,
               round(avg(dl),1) rate,max(layers) layers FROM samples
               WHERE dl>=10 AND profile IS NOT NULL AND t BETWEEN ? AND ?
               GROUP BY profile ORDER BY n DESC''',(start,now))]
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='context'").fetchone():
                data['latency'] = latency(db,start,now)
                data['signal_quality'] = [dict(x) for x in db.execute('''SELECT profile, count(*) n,
                    round(avg(rsrq),1) rsrq,round(avg(sinr),1) sinr FROM samples JOIN context USING(t)
                    WHERE t BETWEEN ? AND ? AND rsrq IS NOT NULL AND sinr IS NOT NULL AND profile IS NOT NULL
                    GROUP BY profile ORDER BY n DESC''',(start,now))]
    data['events'] = sorted(events,key=lambda e:e['t'],reverse=True)[:32]
    return data


def latency(db,start,now):
    groups = {k:[] for k in ('idle','load','call','call_load','download','upload','both')}
    for v,dl,ul,rtt in db.execute('''SELECT voice,dl,ul,rtt FROM samples JOIN context USING(t)
        WHERE t BETWEEN ? AND ? AND ok=1 AND rtt IS NOT NULL AND dl IS NOT NULL AND ul IS NOT NULL''',(start,now)):
        load = dl>=20 or ul>=5
        if v:
            groups['call_load' if load else 'call'].append(rtt)
        elif load:
            groups['load'].append(rtt)
            direction='both' if dl>=20 and ul>=5 else 'download' if dl>=20 else 'upload'
            groups[direction].append(rtt)
        elif dl<5 and ul<1:groups['idle'].append(rtt)
    out={}
    for key,vals in groups.items():
        vals.sort()
        n=len(vals)
        out[key]=dict(n=n,slow=sum(v>100 for v in vals),p50=round(vals[(n-1)//2],1) if n else None,
                      p95=round(vals[math.ceil(.95*n)-1],1) if n>=20 else None)
    return out
