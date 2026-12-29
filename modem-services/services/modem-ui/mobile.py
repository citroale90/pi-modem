"""Private radio statistics, SMS cursors and read-only call indications."""
import asyncio
import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
import threading
import urllib.request
from zoneinfo import ZoneInfo
from contextlib import closing

LOG = logging.getLogger(__name__)
FIELDS = ('lte_rsrp','lte_snr','lte_rsrq','nr_rsrp','nr_snr','nr_rsrq')
DB = Path('/app/data/monitor-390.sqlite')
ZONE = ZoneInfo(os.getenv('TZ','Etc/UTC'))


def db():
    con = sqlite3.connect(DB,timeout=3)
    con.execute('CREATE TABLE IF NOT EXISTS radio(t INTEGER PRIMARY KEY,'+
                ','.join(k+' REAL' for k in FIELDS)+')')
    con.execute('CREATE TABLE IF NOT EXISTS cursors(k TEXT PRIMARY KEY, n INTEGER, tail TEXT)')
    return con


class Daily:
    def __init__(self):
        self.bucket = None
        self.values = []
        self.first=True
        self.lock = threading.RLock()

    def store(self, point):
        t = int(point['ts']//60)*60
        with self.lock:
            if t != self.bucket:
                self.write()
                self.bucket=t
                self.first=True
            self.values.append(point)
            if self.first or point['ts']%60>=55:
                # The first snapshot survives an abrupt restart.
                self.write()
                self.first=False

    def write(self):
        with self.lock:
            if not self.values:return
            with closing(db()) as con, con:
                con.execute('BEGIN IMMEDIATE')
                con.execute('CREATE TABLE IF NOT EXISTS samples(t INTEGER PRIMARY KEY, counts TEXT)')
                old=con.execute('SELECT '+','.join(FIELDS)+',counts FROM radio LEFT JOIN samples USING(t) WHERE t=?',
                                (self.bucket,)).fetchone()
                counts=json.loads(old[-1]) if old and old[-1] else [int(bool(old and old[i] is not None)) for i in range(len(FIELDS))]
                means=[]
                for i,key in enumerate(FIELDS):
                    vals=[p[key] for p in self.values if p.get(key) is not None]
                    total=(old[i]*counts[i] if counts[i] else 0)+sum(vals)
                    counts[i]+=len(vals)
                    means.append(total/counts[i] if counts[i] else None)
                con.execute('INSERT OR REPLACE INTO radio VALUES (?,?,?,?,?,?,?)',(self.bucket,*means))
                con.execute('INSERT OR REPLACE INTO samples VALUES (?,?)',(self.bucket,json.dumps(counts)))
                con.execute('DELETE FROM radio WHERE t<=?',(self.bucket-86400,))
                con.execute('DELETE FROM samples WHERE t<=?',(self.bucket-86400,))
            self.values.clear()

    @staticmethod
    def read(now=None):
        end=int((now or time.time())//60)*60
        first=end-86340
        cols=','.join('round(avg('+k+'),1)' for k in FIELDS)
        with closing(db()) as con:
            rows=con.execute('SELECT (t-?)/300,'+cols+',count(*) FROM radio WHERE t BETWEEN ? AND ? GROUP BY 1 ORDER BY 1',
                             (first,first,end)).fetchall()
            avg=con.execute('SELECT '+cols+' FROM radio WHERE t BETWEEN ? AND ?',(first,end)).fetchone()
            coverage=con.execute('SELECT count(lte_rsrp),count(nr_rsrp) FROM radio WHERE t BETWEEN ? AND ?',(first,end)).fetchone()
        points=[dict(ts=first+i*300) for i in range(288)]
        for i,*values in rows:
            points[i].update(zip(FIELDS,values))
        return dict(points=points,coverage=dict(lte=coverage[0],nr=coverage[1]),mean=dict(zip(FIELDS,avg)),minutes=sum(row[-1] for row in rows),until=end)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def inbox(messages):
    return [m for m in messages if str(m.get('direction','')).upper()=='IN']


def tail(rows,n):
    if not n:return ''
    return digest(json.dumps(rows[n-1],sort_keys=True,ensure_ascii=False))


def sms_delta(con,contact,rows,baseline=False,ack=None):
    key=digest(contact)
    record=con.execute('SELECT n,tail FROM cursors WHERE k=?',(key,)).fetchone()
    n=record[0] if record else 0
    if n>len(rows) or (n and tail(rows,n)!=record[1]):
        n=0
    if baseline:
        n=len(rows)
    if ack and type(ack.get('n')) is int and n<ack['n']<=len(rows) and ack.get('tail')==tail(rows,ack['n']):
        n=ack['n']
    if not record or record[0]!=n or record[1]!=tail(rows,n):
        con.execute('INSERT OR REPLACE INTO cursors VALUES(?,?,?)',(key,n,tail(rows,n)))
    return len(rows)-n


# Only file fingerprints, hashed cursor and count. Never retain message text.
_unread_cache={}
def unread(folder,parse,events=None):
    counts={}
    with closing(db()) as con, con:
        con.execute('BEGIN IMMEDIATE')
        initial=not con.execute("SELECT 1 FROM cursors WHERE k='initialized'").fetchone()
        fresh={}
        for p in folder.glob('*.txt'):
            try:
                stat=p.stat()
                key=digest(p.stem)
                fingerprint=(stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
                old=_unread_cache.get(key)
                if old and not initial and old[0]==fingerprint:
                    cursor=con.execute('SELECT n,tail FROM cursors WHERE k=?',(key,)).fetchone()
                    if cursor==old[1]:
                        counts[p.stem]=old[2]
                        if events is not None and old[2]:events.append(dict(id=p.stem,n=old[2],event=old[3]))
                        fresh[key]=old
                        continue
                with p.open(errors='replace') as stream:
                    rows=inbox(parse(line) for line in stream if line.strip())
            except FileNotFoundError:
                continue
            counts[p.stem]=sms_delta(con,p.stem,rows,baseline=initial)
            cursor=con.execute('SELECT n,tail FROM cursors WHERE k=?',(key,)).fetchone()
            event=digest(key+':'+str(len(rows))+':'+tail(rows,len(rows)))
            fresh[key]=(fingerprint,cursor,counts[p.stem],event)
            if events is not None and counts[p.stem]:events.append(dict(id=p.stem,n=counts[p.stem],event=event))
        _unread_cache.clear()
        _unread_cache.update(fresh)
        con.execute("INSERT OR IGNORE INTO cursors VALUES('initialized',0,'')")
    return counts


def quiet(s,clock=None):
    settings=s.get('settings') or {}
    if s.get('ring_muted') or settings.get('ring_volume')==0:return True
    if not settings.get('quiet_enabled'):return False
    clock=clock or datetime.datetime.now(ZONE).strftime('%H:%M')
    a,b=settings.get('quiet_start',''),settings.get('quiet_end','')
    return a!=b and (a<=clock<b if a<b else clock>=a or clock<b)


def caller_tag(token,number):
    """Call-scoped comparison only. Keep the actual caller out of the alert feed."""
    if not isinstance(number,str) or not re.fullmatch('[a-f0-9]{32}',token or ''):
        return None
    n=re.sub(r'[\s().-]','',number)
    if n.startswith('00'):n='+'+n[2:]
    if os.getenv('PDM_PREFIX','+39')=='+39' and re.fullmatch(r'393[0-9]{9}',n):n='+'+n
    elif re.fullmatch(r'[0-9]{9,13}',n):n=os.getenv('PDM_PREFIX','+39')+n
    if not re.fullmatch(r'\+[1-9][0-9]{5,14}',n):return None
    return digest('incoming|'+token+'|'+n)


def line_state(s):
    if not s.get('ready') or abs(time.time()-s.get('updated',0))>12:
        raise ValueError('Linea in aggiornamento')
    c=s.get('call') or {}
    latency=c.get('audio_latency') or {}
    result={'state':c.get('state','idle'),'missed':s.get('missed_calls',0),
            'quiet':quiet(s),'audio_ready':bool(c.get('audio_ready')),'muted':bool(c.get('muted'))}
    events=[]
    for h in (s.get('history') or []):
        if len(events)>=min(result['missed'],12):break
        key=h.get('id')
        if h.get('outcome')=='missed' and isinstance(key,str) and re.fullmatch('[a-f0-9]{32}',key):
            events.append(dict(id=key,tag=caller_tag(key,h.get('number')) or ''))
    if events:result['missed_events']=events
    if c.get('token'):
        result['id']=c['token']
    if c.get('state')=='ringing' and c.get('direction')=='in':
        tag=caller_tag(c.get('token'),c.get('number'))
        if tag:result['caller_tag']=tag
    if c.get('state')=='active':
        result['audio']={k:latency.get(k) for k in ('tx_counts','tx_queue_ms','alsa_tx_frames','alsa_rx_frames','rx_gap_ms')}
    return result


def line_sync():
    with urllib.request.urlopen('http://127.0.0.1:5000/api/status?book=omit',timeout=2) as res:
        return line_state(json.load(res))


line_lock=asyncio.Lock()
cached_line=None
line_time=0.0
def alert_view(value,match):
    if match:return value
    return {k:v for k,v in value.items() if k not in ('caller_tag','missed_events')}


async def line(wait,request):
    global cached_line,line_time
    initial=None
    end=time.monotonic()+17 if wait else 0
    while True:
        async with line_lock:
            if cached_line is None or time.monotonic()-line_time>.65:
                cached_line=await asyncio.to_thread(line_sync)
                line_time=time.monotonic()
            value=cached_line
        changes=(value['missed'],value['quiet'],(value.get('missed_events') or [{}])[0].get('id'))
        if initial is None:initial=changes
        if changes!=initial or value['state']!='idle' or time.monotonic()>=end or await request.is_disconnected():
            return alert_view(value,request.headers.get('x-pi-caller')=='1')
        await asyncio.sleep(.95)


async def qmi(target,*args):
    if not port_available(target):raise OSError('QMI unavailable')
    proc=await asyncio.create_subprocess_exec('qmicli','-p','-d','/dev/'+target[1],*args,
           env={'LC_ALL':'C','PATH':'/usr/bin:/bin:/usr/sbin:/sbin'},
           stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        out,_=await asyncio.wait_for(proc.communicate(),5)
    except (asyncio.TimeoutError,asyncio.CancelledError):
        if proc.returncode is None:proc.kill()
        await proc.communicate()
        raise
    if proc.returncode:raise OSError('IMSA')
    return out.decode(errors='replace')


async def imsa(target,read):
    if read not in ('registration','services'):raise ValueError()
    allocated=await qmi(target,'--imsa-bind=0','--client-no-release-cid')
    match=re.search(r"CID:\s*'(\d+)'",allocated)
    if not match:raise ValueError('CID')
    # The second invocation releases its own temporary client.
    return await qmi(target,'--client-cid='+match.group(1),'--imsa-get-ims-'+read+'-status')


def ims_readings(reg,services):
    def item(data):
        status=re.search(r"Status:\s*'([a-z -]+)'",data)
        tech=re.search(r"Technology:\s*'([a-z0-9 -]+)'",data)
        return {'status':status[1] if status else None,'technology':tech[1] if tech else None}
    voice=re.search(r'(?im)^\s*Voice service\s*\n((?:\s*(?:Status|Technology):[^\n]*\n?)+)',services)
    return dict(ims=item(reg),voice=item(voice[1] if voice else ''),ts=time.time())


ims_lock=asyncio.Lock()
last_ims=None
ims_target=None

async def diagnostics(get_snapshot):
    global last_ims,ims_target
    async with ims_lock:
        snap=get_snapshot() or {}
        target=radio_target(snap)
        if target!=ims_target:
            ims_target=target
            last_ims=None
        def unavailable(cause):
            return dict(ims={},voice={},ts=None,reason=cause)
        def allowed():
            s=get_snapshot() or {}
            return (target==radio_target(s) and not s.get('action')
                    and (s.get('monitor') or {}).get('call_busy') is False
                    and abs(time.time()-(s.get('ts') or 0))<15)
        if not target or not allowed():return unavailable('paused')
        if not port_available(target):return unavailable('port')
        if last_ims is None or not 0<=time.time()-last_ims['ts']<30:
            try:
                reg=await imsa(target,'registration')
                if not allowed() or not port_available(target):return unavailable('paused')
                services=await imsa(target,'services')
                if not allowed() or not port_available(target):return unavailable('paused')
                last_ims=ims_readings(reg,services)
            except (OSError,ValueError,asyncio.TimeoutError):
                return unavailable('read')
        return last_ims

def radio_target(snap):
    st = snap.get('status') or {}
    port = st.get('primary_port')
    if not isinstance(port, str) or not re.fullmatch(r'cdc-wdm[0-9]{1,4}', port):
        return None
    if st.get('state') not in ('connected', 'registered', 'enabled'):
        return None
    return st.get('modem_path'), port


def valid_qmi(port, root='/'):
    from qmi_nodes import valid
    return valid(port, root)


def port_available(target, root='/'):
    if not target:
        return False
    from qmi_nodes import resolve
    try:
        return resolve(os.getenv('SMS_QMI_DEVICE', '/dev/cdc-wdm0'), root) == '/dev/' + target[1]
    except (OSError, RuntimeError):
        return False
