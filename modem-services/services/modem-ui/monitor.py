"""Read-only cellular monitoring. Persist only times, counters and radio observations."""
import asyncio
from collections import deque
import json
import re
import time
import urllib.request
from pathlib import Path
import os
from contextlib import closing
import mobile

async def read(*args):
    proc=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
    try:
        out,_=await asyncio.wait_for(proc.communicate(),3)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.communicate()
    if proc.returncode:raise OSError()
    return out.decode(errors='replace')

def bands(text):
    result=[]
    for section in re.split(r"(?m)^(?=(?:Primary|Secondary) Cell (?:\d+ )?Info)",text):
        match=re.search(r"LTE Band:\s*'eutran-(\d{1,3})'",section)
        if not match:continue
        state=re.search(r"State:\s*'([^']+)'",section)
        width=re.search(r"DL Bandwidth:\s*'([\d.]+)'",section)
        result.append(dict(band='B'+match[1],width=width[1] if width else None,
            state='primary' if section.startswith('Primary') else
            {'activated':'active','deactivated':'standby','configured-activated':'active',
             'configured-deactivated':'standby'}.get(state[1] if state else '', 'unknown')))
    return result[:8]

async def unit(name):
    """Read an explicitly configured .service over the existing system bus."""
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.@-]{0,112}\.service',name):
        return 'unknown'
    encoded = ''.join(c if c.isalnum() and (i or not c.isdigit()) else f'_{ord(c):02x}'
                      for i,c in enumerate(name))
    try:
        answer=await read('dbus-send','--system','--print-reply','--reply-timeout=1500',
                          '--dest=org.freedesktop.systemd1',
                          '/org/freedesktop/systemd1/unit/'+encoded,
                          'org.freedesktop.DBus.Properties.Get',
                          'string:org.freedesktop.systemd1.Unit','string:ActiveState')
    except (OSError,asyncio.TimeoutError):
        return 'unknown'
    state=re.search(r'string "(active|inactive|failed|activating|deactivating|reloading|maintenance)"',answer)
    return state[1] if state else 'unknown'


async def supervision():
    import docker_source
    result={}
    for name in ['crowdsec','crowdsec-firewall-bouncer']:
        if name not in docker_source.MANAGED_CONTAINERS:continue
        key='PDM_CROWDSEC_UNIT' if name=='crowdsec' else 'PDM_FIREWALL_UNIT'
        service=os.getenv(key)
        configured=bool(service and os.getenv('PDM_LIVE')=='1' and os.getenv('PDM_MANAGEMENT')=='1')
        state=await unit(service) if configured else 'unknown'
        try:
            s=(await docker_source._inspect(name))['State']
            health=(s.get('Health') or s.get('Healthcheck') or {}).get('Status') or s.get('Status')
        except Exception:health='unknown'
        result[name]=dict(unit=state,health=health,unit_configured=configured)
    return result

def recent_calls():
    if os.getenv('PDM_ENABLED_TELEPHONE_SERVICE') != '1':return False,[]
    with urllib.request.urlopen('http://127.0.0.1:5000/api/status?book=omit',timeout=1.5) as r:
        v=json.load(r)
    if abs(time.time()-v['updated'])>12:raise ValueError()
    return bool(v.get('call')),[(int(h['started']),int(h['ended'])) for h in v.get('history',[])
            if h.get('ended') and h.get('connected')][:10]

def traffic():
    row=Path('/sys/class/net') / os.getenv('WWAN_INTERFACE','wwan0') / 'statistics'
    return sum(int((row/k).read_text()) for k in ('rx_bytes','tx_bytes'))

class Monitor:
    def __init__(self):
        self.last=None
        self.last_bytes=None
        self.latest=None
        self.events=deque(maxlen=32)
        self.call_ends={}
        self.raw=deque(maxlen=17300)
        self.changed=False
        self.initialized=False
        self.due=0
        self.ca=[]
        self.nsa=None
        self.units={}
        self.candidate=None
        self.known=False
        self.target=None
        self.checked=0
        self.last_saved=0

    def load(self):
        with closing(mobile.db()) as con,con:
            con.execute('CREATE TABLE IF NOT EXISTS nr_monitor (id INTEGER PRIMARY KEY, payload TEXT)')
            item=con.execute('SELECT payload FROM nr_monitor WHERE id=1').fetchone()
            rows=con.execute('SELECT t,nr_rsrp,lte_rsrp FROM radio ORDER BY t').fetchall()
        if item:
            s=json.loads(item[0])
            self.events.extend(s['events'])
            self.call_ends={int(k):v for k,v in s['calls'].items()}
            self.latest=s.get('latest')
            if self.events and not self.events[0].get('end'):self.events[0]['gap']=True
            for v in self.call_ends.values():
                if v['return'] is None:v['gap']=True
        else:
            for t,n,l in rows:
                if n is not None:
                    self.latest=t
                    if self.events and not self.events[0].get('end'):self.events[0]['end']=t
                elif l is not None and self.latest and (not self.events or self.events[0].get('end')):
                    self.events.appendleft(dict(start=t,end=None,gap=True,peak=None))
        # A call ending before the first sample has no observable recovery window.
        self.floor=rows[0][0] if rows else 0
        self.call_ends={end:c for end,c in self.call_ends.items() if end>=self.floor}
        self.seed=rows
        self.initialized=True

    def commit(self):
        payload=json.dumps(dict(events=list(self.events),calls=self.call_ends,latest=self.latest),allow_nan=False)
        with closing(mobile.db()) as con,con:
            con.execute('INSERT OR REPLACE INTO nr_monitor VALUES(1,?)',(payload,))
        self.changed=False
        self.last_saved=self.last

    def observe(self,t,valid,nr,total,calls):
        delta=t-self.last if self.last else 0
        gap=not 0<delta<=15
        speed=None
        if not gap and total is not None and self.last_bytes is not None and total>=self.last_bytes:
            speed=round((total-self.last_bytes)*8/delta/1e6,2)
        self.last,self.last_bytes=t,total
        event=self.events[0] if self.events and not self.events[0]['end'] else None
        if gap or not valid:
            self.candidate=None
            if event:event['gap']=True
        if valid and nr:
            self.latest=t
            self.known=True
            self.candidate=None
            if event:event['end']=t;self.changed=True
        elif valid and (self.latest or self.known) and not event:
            if self.candidate is not None:
                event=dict(start=self.candidate,end=None,gap=False,peak=None)
                self.events.appendleft(event)
                self.candidate=None
                self.changed=True
            else:self.candidate=t
        if event and speed is not None:event['peak']=max(event.get('peak') or 0,speed)
        if valid:
            self.raw.append((t,nr,speed))
            if not self.floor:self.floor=t
        for start,end in calls:
            if end in self.call_ends or end<max(t-86400,self.floor) or end>t:continue
            before=[v for ts,v,_ in self.raw if start-60<=ts<start]
            historic=not before
            if historic:before=[n is not None for ts,n,l in self.seed if start-180<=ts and ts+60<=start and l is not None]
            after=[ts for ts,n,l in self.seed if ts>=end and n is not None] if historic else []
            after.extend(ts for ts,n,_ in self.raw if ts>=end and n)
            self.call_ends[end]=dict(start=start,end=end,before=any(before) if before else None,
                peak=None,gap=historic or t-end>15,first=None,**{'return':min(after) if after else None})
            self.changed=True
        self.call_ends={k:self.call_ends[k] for k in sorted(self.call_ends,reverse=True)[:10] if k>=t-86400}
        for end,c in self.call_ends.items():
            if valid and speed is not None and 0<=t-end<=120:
                c['peak']=max(c['peak'] or 0,speed)
            if c['return'] is not None:continue
            if gap or not valid:c['gap']=True
            if valid:
                if c['first'] is None:c['first']=nr
                if nr:c['return']=t;self.changed=True
        return speed

    async def tick(self,snap):
        if not self.initialized:await asyncio.to_thread(self.load)
        target=mobile.radio_target(snap)
        if not mobile.port_available(target):target=None
        if self.target!=target:
            self.target=target
            self.ca=[];self.checked=0;self.nsa=None
        t=int(snap['ts'])
        try:busy,calls=await asyncio.to_thread(recent_calls)
        except (OSError,ValueError,KeyError,TypeError):busy,calls=None,[]
        try:total=traffic()
        except (OSError,ValueError):total=None
        p=snap['point']
        nr=p.get('nr_rsrp') is not None
        valid=(snap.get('status') or {}).get('state')=='connected' and (nr or p.get('lte_rsrp') is not None) and not snap.get('errors')
        speed=self.observe(t,valid,nr,total,calls)
        if self.changed or t-self.last_saved>=60:await asyncio.to_thread(self.commit)
        return dict(last=self.latest,events=list(self.events)[:6],calls=list(self.call_ends.values())[:5],
                    traffic=speed,measured=nr,valid=valid,phone=busy is not None,call_busy=busy,
                    bands=self.ca if t-self.checked<=45 else [],nsa=self.nsa if t-self.checked<=45 else None,
                    units=self.units,checked=self.checked)

    async def refresh_radio(self,get_snapshot):
        target=self.target
        def allowed():
            snap=get_snapshot() or {}
            return (target is not None and target==self.target==mobile.radio_target(snap)
                    and mobile.port_available(target)
                    and (snap.get('monitor') or {}).get('call_busy') is False
                    and not snap.get('action') and abs(time.time()-(snap.get('ts') or 0))<15)
        if not allowed():return
        busy,_=await asyncio.to_thread(recent_calls)
        if busy or not allowed():return
        path='/dev/'+target[1]
        ca=await read('qmicli','-p','-d',path,'--nas-get-lte-cphy-ca-info')
        if not allowed():return
        self.ca=bands(ca)
        self.checked=int(time.time())
        self.nsa=None
        info=await read('qmicli','-p','-d',path,'--nas-get-system-info')
        if not allowed():return
        m=re.search(r"5G NSA Available:\s*'(yes|no)'",info)
        self.nsa=m[1]=='yes' if m else None

    async def background(self,get_snapshot):
        while True:
            try:self.units=await supervision()
            except Exception:self.units={}
            try:await self.refresh_radio(get_snapshot)
            except (OSError,ValueError,KeyError,TypeError,asyncio.TimeoutError):pass
            await asyncio.sleep(20)
