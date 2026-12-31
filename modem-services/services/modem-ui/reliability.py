"""Sample existing local observations only. No probes or device controls."""
import asyncio
from contextlib import closing
import json
import logging
import math
from pathlib import Path
import sqlite3
import statistics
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


def store(row,sqm=None,point=None,cell=None,condition=None,gap=0):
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
        db.execute('''CREATE TABLE IF NOT EXISTS serving(t INTEGER PRIMARY KEY,
            lte_id,lte_pci,lte_band,earfcn,nr_id,nr_pci,nr_band,arfcn,first,alarm)''')
        db.execute('DELETE FROM serving WHERE t<? OR t>?',(row[0]-30*DAY,row[0]+2))
        if cell or condition=='degraded':
            cell = cell or (None,)*8
            last = db.execute('SELECT * FROM serving ORDER BY t DESC LIMIT 1').fetchone()
            alarm = row[0] if condition=='degraded' else None
            if last and gap<=last[0] and tuple(last[1:9])==cell and 0<row[0]-last[0]<=45:
                db.execute('UPDATE serving SET t=?,first=max(first,?),alarm=coalesce(?,alarm) WHERE t=?',
                           (row[0],row[0]-30*DAY,alarm,last[0]))
            else:
                db.execute('INSERT OR IGNORE INTO serving VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                           (row[0],*cell,row[0],alarm))
        db.execute('DELETE FROM samples WHERE t<? OR t>?',(row[0]-30*DAY,row[0]+STEP))


async def collect(point,mimo,cell=None,gap=0):
    import sqm_client
    try:
        sq = await sqm_client.request()
        q = await sqm_client.request('quality') if sq.get('ok') else {}
        def persist():
            state = (q.get('session') or {}).get('state') if q.get('active') else None
            store(sample(int(time.time()),sq,point,mimo,q),sq,point,cell,
                  state,gap)
        await asyncio.to_thread(persist)
    except Exception as exc:
        logging.warning('Reliability sample unavailable (%s)',type(exc).__name__)


def tick(point,mimo,snap=None):
    global _next, _task
    if time.monotonic() >= _next and (_task is None or _task.done()):
        _next = time.monotonic()+STEP-1
        gaps = ((snap or {}).get('link_events') or {}).get('gaps')
        _task = asyncio.create_task(collect(point or {},mimo,serving(snap or {}),gaps[0][1] if gaps else 0))


def incidents(rows):
    # Two negative probes are required. A missing observation never proves recovery.
    result = []
    first = previous = None
    for t, ok in rows:
        if previous is None or t-previous > STEP*1.6 or ok is None:
            first = None
        if ok == 0:
            if first is None:
                first = t
            elif previous == first:
                result.append(dict(t=first, end=None, seen=t))
            else:
                result[-1]['seen'] = t
        elif ok and first is not None:
            if previous != first:
                result[-1]['end'] = t
            first = None
        previous = t
    return result


SERVICES = ('modem-ui','self-healing','autoheal','termix','ddns-updater','caddy','eth-server',
            'crowdsec','crowdsec-firewall-bouncer','telephone-service','modem','runtime','host')
RESULTS = ('pending','verified','failed','unverified','rollback','rollback_failed')


def archive(name, fallback, directory=None):
    try:
        with ((directory or DB.parent)/name).open('rb') as f:
            data = json.loads(f.read(256*1024))
        if isinstance(data, type(fallback)):
            return data
    except (OSError,ValueError,RecursionError):
        pass
    return fallback


def items(value):
    return value if isinstance(value, list) else []


def eventlog(now, days, imported):
    actions = []
    for file, kind in [('checks.json','repair'),('updates.json','update')]:
        for e in items(read(file,now,31*DAY).get('events'))[-64:]:
            if isinstance(e,dict) and num(e.get('t'),now-days*DAY,now) is not None and e.get('result') in RESULTS:
                name = e.get('service')
                actions.append(dict(t=e['t'],kind=kind,result=e['result'],
                                    service=name if name in SERVICES else None))
    # Prefer the supervisor's verified result over the log of its restart request.
    recorded = [(e['t'],e['service']) for e in actions if e['kind']=='repair']
    for e in items(imported)[-1024:]:
        if not isinstance(e,dict) or num(e.get('t'),now-days*DAY,now) is None:
            continue
        service = e.get('service') if e.get('service') in SERVICES else None
        if not any(s==service and -2<=t-e['t']<=50 for t,s in recorded):
            result = 'failed' if e.get('result')=='failed' else 'unverified'
            actions.append(dict(t=e['t'],kind='repair',service=service,result=result))
    return actions


def intervals(pairs, start, now):
    for pair in items(pairs):
        if isinstance(pair,list) and len(pair)==2:
            a,b = pair
            if num(a,1,now) is not None and num(b,a,now) is not None and b>max(a,start):
                yield (a,b)


def outages(rows, links, history, mobile, start, now):
    # Prefer address timestamps to the rounded times of the 5 s and 30 s polls.
    # A polling window that spans two distinct gaps must not join them.
    wan = []
    def add(source, t, end, through, partial=False):
        if through <= start:
            return
        for e in wan:
            if t < e['through'] and through > e['t']:
                if source not in e['sources']:
                    e['sources'].append(source)
                return
        wan.append(dict(kind='outage',t=t,end=end,through=through,
                        sources=[source],partial=partial))

    for a,b in intervals(history.get('gaps'),start,now):
        add('ipv4',a,b,b)
    if links.get('active') and num(links.get('pending'),1,now) is not None:
        add('ipv4',links['pending'],None,now)
    for m in mobile[:50]:
        if not isinstance(m,dict) or num(m.get('start'),1,now) is None:
            continue
        a,b = m['start'],m.get('end')
        if b is not None and num(b,a,now) is None:
            continue
        # A break in monitoring means neither the end nor continuous downtime is proven.
        gap = bool(m.get('gap'))
        add('mobile',a,None if gap else b,min(a+5,b or now) if gap else b or now,gap)
    for e in incidents(rows):
        add('probe',e['t'],e['end'],e['end'] or min(now,e['seen']+STEP),e['end'] is None)
    return wan


def union(spans):
    merged = []
    for a,b in sorted(spans):
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1],b)
        else:
            merged.append([a,b])
    return merged


def account(data, rows, links):
    now, days = data['now'], data['days']
    start = now-days*DAY
    history = archive('link-events.json',{})
    saved = archive('reliability-history.json',{},REPORT)
    mobile = archive('mobile-outages.json',[])
    wan = outages(rows,links,history,mobile,start,now)
    events = eventlog(now,days,items(saved.get('repairs'))+items(history.get('repairs')))
    events.extend(wan)
    extra = []
    for t in sorted({v for v in items(history.get('changes')) if num(v,start,now) is not None}):
        related = max((e for e in wan if 'ipv4' in e['sources'] and e['end'] and
                       e['t']<=t<=e['end']+60 and 'change' not in e),key=lambda e:e['t'],default=None)
        if related:
            related['change'] = t
        else:
            extra.append(dict(kind='change',t=t))
    lan = items(saved.get('ethernet')) + items(history.get('ethernet'))
    for a,b in set(intervals(lan,start,now)):
        extra.append(dict(kind='ethernet',t=a,end=b))
    if links.get('active') and num(links.get('lan_pending'),1,now) is not None:
        extra.append(dict(kind='ethernet',t=links['lan_pending'],end=None))

    # Integrate known elapsed time once. WAN gaps override overlapping positive samples.
    # Never extend a previous good sample across a collection gap.
    down = [(max(start,e['t']),e['through']) for e in wan]
    observed = list(down)
    last = None
    for i,(t,ok) in enumerate(rows):
        if ok is not None and t>=start:
            last = t
        if ok == 1:
            stop = rows[i+1][0] if i+1<len(rows) else now
            observed.append((max(t,start),min(stop,t+STEP)))
    width = days*DAY//24
    bins = data['bins']
    for spans,field in ((observed,'n'),(down,'lost')):
        for a,b in union(spans):
            while a<b:
                i = min(23,int((a-start)//width))
                stop = min(b,start+(i+1)*width)
                bins[i][field] = bins[i].get(field,0)+stop-a
                a = stop
    for block in bins:
        block['up'] = max(0,block['n']-block.pop('lost',0))
    total = sum(b['n'] for b in bins)
    up = sum(b['up'] for b in bins)
    completed = [e['end']-e['t'] for e in wan if e['end'] is not None and e['t']>=start]
    for e in wan:
        e.pop('through')
    # Older Android releases understand only outage, repair and update.
    recent = lambda entries: sorted(entries,key=lambda e:e['t'],reverse=True)
    data.update(availability=100*up/total if total else None,coverage=100*total/(days*DAY),
                observed_seconds=round(total,3),down_seconds=round(total-up,3),
                count=len(wan),completed=len(completed),last=last,
                mttr=round(statistics.mean(completed),2) if completed else None,
                events=recent(events)[:32],timeline=recent(events+extra)[:256],
                event_total=len(events)+len(extra))


def report(days,now=None,links=None):
    if days not in (1,7,30):
        raise ValueError()
    now = int(time.time()) if now is None else now
    start = now-days*DAY
    data = telemetry(now)
    rows = []
    bins = [dict(n=0,up=0) for _ in range(24)]
    data.update(days=days,now=now,bins=bins,coverage=0,availability=None,mttr=None,count=0,
                last=None,summary={},radio=[],events=[])
    if DB.is_file():
        with closing(sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT t,ok FROM samples WHERE t BETWEEN ? AND ? ORDER BY t',(start-2*STEP,now)).fetchall()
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
    account(data, rows, links or {})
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

# Reuse the reliability sampling interval, SQLite transaction and retention.
# Record only serving-cell fields, never neighbouring cells, SIM identifiers or IPs.
def serving(snap):
    info, cell = snap.get('radio') or {}, snap.get('cell') or {}
    stamp = snap.get('ts')
    if ((snap.get('status') or {}).get('state') != 'connected' or info.get('stale')
            or info.get('error') or not num(stamp,1,1e11)):
        return None
    if info.get('source') == 'qmi' and not num(info.get('updated_at'),stamp-45,stamp+10):
        return None
    def integer(d,key,limit):
        v = d.get(key)
        return v if type(v) is int and 0 <= v <= limit else None
    def band(d,prefix):
        v = str(d.get('band') or '').lower().replace('lte','').replace('band','').strip()
        n = v.lstrip('bn')
        return prefix+n if n.isascii() and n.isdecimal() and len(n)<=4 and 0<int(n)<=1024 else None
    lte, nr = (cell.get(k) or {} for k in ('lte','nr5g'))
    if not isinstance(lte,dict) or not isinstance(nr,dict):
        return None
    data = (integer(lte,'cell_id',0xffffffe), integer(lte,'pci',503), band(lte,'B'),
            integer(lte,'earfcn',262143), integer(nr,'cell_id',2**36-1), integer(nr,'pci',1007),
            band(nr,'n'),integer(nr,'arfcn',3279165))
    return data if any(x is not None for x in data) else None


def frequencies(lte,nr):
    # 3GPP TS 36.101 §5.7.3 and TS 38.104 §5.4.2.1. Leave unknown EARFCNs intact.
    dl = None
    for first,last,start in ((0,599,2110),(600,1199,1930),(1200,1949,1805),
                             (1950,2399,2110),(2400,2649,869),(2750,3449,2620),
                             (3450,3799,925),(6150,6449,791),(9210,9659,758)):
        if lte is not None and first<=lte<=last:
            dl = round(start+(lte-first)/10,1)
            break
    if nr is None:
        return dl, None
    start,offset,step = ((0,0,5) if nr<600000 else
                         (3000,600000,15) if nr<2016667 else (24250.08,2016667,60))
    return dl, round(start+(nr-offset)*step/1000,3)


def session_history(links, now=None):
    """Measured IPv4 gaps only. Public IP changes alone are not reconnections."""
    now = int(time.time()) if now is None else now
    result = dict(cells=[], renewals=[], last_degraded=None)
    if not DB.is_file():
        return result
    with closing(sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=.5)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='serving'").fetchone():
            result['last_degraded'] = db.execute('SELECT max(alarm) FROM serving WHERE alarm>=?',
                                                 (now-30*DAY,)).fetchone()[0]
            for r in db.execute('SELECT * FROM serving WHERE t BETWEEN ? AND ? AND coalesce(lte_id,lte_pci,lte_band,earfcn,nr_id,nr_pci,nr_band,arfcn) IS NOT NULL ORDER BY t DESC LIMIT 12',
                                (now-30*DAY,now)):
                dl,nr = frequencies(r['earfcn'],r['arfcn'])
                result['cells'].append(dict(start=r['first'],end=r['t'],lte_mhz=dl,nr_mhz=nr,
                    **{k:r[k] for k in r.keys()[1:9]}))
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='context'").fetchone():
            return result
        def metrics(lo,hi):
            rows = db.execute("""SELECT rtt,dl,ul,sinr FROM samples JOIN context USING(t)
                WHERE t>=? AND t<? AND voice=0 AND ok=1 AND dl IS NOT NULL AND ul IS NOT NULL""",
                (lo,hi)).fetchall()
            idle = [r[0] for r in rows if r[0] and max(r[1],r[2])<2]
            signals = [r[3] for r in rows if r[3] is not None]
            return dict(n=len(rows), idle_n=len(idle),
                idle=round(statistics.median(idle),1) if len(idle)>=3 else None,
                peak=round(max(r[1] for r in rows),1) if len(rows)>=5 else None,
                sinr=round(statistics.median(signals),1) if len(signals)>=5 else None)
        gaps = [(a,b) for a,b in links.get('gaps',[]) if now-30*DAY<=a<=b<=now]
        for i,(a,b) in enumerate(gaps[:10]):
            lo = max(a-300,gaps[i+1][1] if i+1<len(gaps) else 0)
            hi = min(b+300,gaps[i-1][0] if i else now)
            result['renewals'].append(dict(start=a,end=b,pending=now<b+300,
                before=metrics(lo,a),after=metrics(b,hi)))
    return result
