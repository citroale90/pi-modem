"""Statistiche passive SQM. Nessun indirizzo o contenuto dei flussi su disco."""
from collections import deque
from pathlib import Path
import json, math, os, time, statistics, subprocess

ROOT=Path('/var/lib/self-healing')
PROFILES=('auto','b3','multi','b7','other')
REASONS=('connettivita','assenza-n78','preferenza','policy','degrado','esterno','avvio')

def write(path,value):
    tmp=path.with_suffix('.new')
    tmp.write_text(json.dumps(value,separators=(',',':'),allow_nan=False))
    tmp.replace(path)

def session_filter():
    ports={22,5900,8443}
    for key,default in [('SQM_SSH_PORT',22),('SQM_RELAY_PORT',18084)]:
        port=int(os.getenv(key,default))
        if not 1<=port<=65535:raise ValueError(key)
        ports.add(port)
    return '( '+' or '.join(f'{side} = :{port}' for port in sorted(ports)
                             for side in ('sport','dport'))+' )'

def interactive():
    # Caddy parla col relay su loopback. Non trattare ogni HTTPS come NetBird.
    # Per il cambio radio proteggere anche una sessione aperta ma inattiva.
    try:
        p=subprocess.run(['ss','-Htn','state','established',session_filter()],
            capture_output=True,timeout=.7)
        if p.returncode==0:return bool(p.stdout.strip())
    except (OSError,ValueError,subprocess.TimeoutExpired):pass
    return None

def p95(values):
    return round(sorted(values)[math.ceil(len(values)*.95)-1],1) if values else None

class Quality:
    def __init__(self,root=ROOT):
        self.root=root
        self.db=root/'quality-v1.json'
        self.rows={}
        self.last_save=0
        self.invalid=False
        self.profile='other'
        self.preferred='off'
        self.reason=None
        self.ddns='unknown'
        self.at=0
        self.stamp=0
        self.session()
        try:
            rows=json.loads(self.db.read_text())
            for row in rows:
                if row['p'] in PROFILES and all(isinstance(row[k],list) and len(row[k])<=120 and all(type(v) in (float,int) and math.isfinite(v) and v>=0 for v in row[k]) for k in ('down','up','idle','dl','ul')) and type(row['t']) is int:
                    self.rows[row['t'],row['p']]=row
        except (OSError,TypeError,KeyError,ValueError):self.rows={}

    def session(self):
        self.since=time.monotonic()
        self.hot=deque()
        self.buf=deque(maxlen=12)
        self.bad=self.good=0
        self.last=0
        self.limit=None
        self.suspect=False
        self.cool=0
        self.free_since=0
        self.last_seen=None

    def context(self,now):
        try:
            a=(self.root/'radio-status.v1').read_text().split()
            t,mask,policy,at,reason,ddns=a
            if (mask not in PROFILES or policy not in ('prefer_b3_n78','prefer_b7_n78','auto','off','multi')
                or reason not in REASONS or ddns not in ('sync','unknown','pending')
                or not 0<=int(at)<=int(t) or not 0<=now-int(t)<=360):raise ValueError()
            self.preferred,self.at,self.reason,self.ddns,self.stamp=policy,int(at),reason,ddns,int(t)
        except (OSError,ValueError):
            mask='other'
            self.ddns='unknown'
            self.preferred=self.reason=None
            self.at=self.stamp=0
        if mask!=self.profile:
            self.profile=mask
            self.session()

    def baseline(self,now):
        # Il traffico sostenuto osservato è un riferimento, non la capacità della cella.
        hour=time.localtime(now).tm_hour
        vals=[max(x['down']) for x in self.rows.values() if x['p']==self.profile
              and 3600<=now-x['t']<=7*86400 and time.localtime(x['t']).tm_hour==hour and len(x['down'])>=6]
        return round(statistics.median(vals)) if vals else None

    def observe(self,now,mono,loads,pings,excess,policy,call,remote,enabled,regulate=True):
        self.context(now)
        if self.last_seen is not None and (mono-self.last_seen>12 or mono<self.last_seen):
            self.session()
        self.last_seen=mono
        dl,ul=loads
        direction='idle' if max(loads)<2 else 'dl' if dl>=max(5,ul*4) else 'ul' if ul>=max(2,dl*4) else 'mixed'
        valid=excess is not None and all(x is not None for x in pings)
        if not call and valid and direction!='mixed':
            key=now//3600*3600,self.profile
            row=self.rows.setdefault(key,dict(t=key[0],p=key[1],down=[],up=[],idle=[],dl=[],ul=[]))
            for k,val in [(direction,min(pings)),('down' if direction=='dl' else 'up' if direction=='ul' else '',dl if direction=='dl' else ul)]:
                if k:
                    row[k].append(val)
                    del row[k][:-120]
        if now-self.last_save>=300 or now<self.last_save:
            self.rows={k:r for k,r in self.rows.items() if 0<=now-k[0]<=7*86400}
            try:
                write(self.db,list(self.rows.values()))
                self.invalid=False
            except OSError:self.invalid=True
            self.last_save=now
        target=policy.target*(.7 if remote or call else 1)
        loaded=valid and direction=='dl' and dl>=10
        busy=loaded and excess>target
        if loaded:self.buf.append((mono,dl))
        while self.buf and self.buf[0][0]<mono-20:self.buf.popleft()
        if not valid or call is not False or self.profile not in ('multi','b7') or self.ddns!='sync':
            self.hot.clear()
        elif loaded:
            self.hot.append((mono,excess>=max(60,policy.target*2)))
        while self.hot and mono-self.hot[0][0]>1200:self.hot.popleft()
        # Tre finestre disgiunte. Un singolo picco o un download breve non valgono.
        self.suspect=False
        if enabled and self.hot and mono-self.since>=900 and mono-self.hot[-1][0]<=180 and mono-self.hot[0][0]>=900:
            groups=[[v for t,v in self.hot if 300*i<=mono-t<300*(i+1)] for i in range(3)]
            self.suspect=all(len(g)>=12 and sum(g)>=.7*len(g) for g in groups)
        if max(loads)<2 and remote is False and call is False and valid:
            self.free_since=self.free_since or mono
        else:self.free_since=0
        # La modalità libera conserva storico, DDNS e protezioni radio.
        if not regulate:
            self.limit=None
            self.bad=self.good=0
            return direction
        self.bad=self.bad+1 if busy else 0
        self.good=self.good+1 if valid and (excess<target*.6 or max(loads)<2) else 0
        lo,base,hi=policy.bounds[0]
        if not valid and policy.misses>=8:
            self.limit=None
        elif self.bad>=2 and mono-self.last>=policy.hold:
            recent=statistics.median(v for _,v in self.buf)
            ref=self.baseline(now) or recent
            first=min(recent*1.05,max(recent*.95,.8*recent+.2*ref))
            proposed=round((self.limit or first)*(1-policy.step))
            if self.limit is not None:
                # Proteggere la capacità sostenuta. Un picco isolato non deve
                # bloccare i tagli successivi per tutta la finestra di misura.
                values=[v for _,v in self.buf]
                sustained=max((statistics.median(values[i:i+5])
                               for i in range(len(values)-4)),default=recent)
                proposed=max(proposed,round(sustained*policy.retain))
            self.limit=max(lo,min(hi,proposed,self.limit or hi)) if recent>lo else self.limit
            self.last=mono
            self.bad=0
        elif self.limit and self.good>=3 and mono-self.last>=3:
            self.limit=None if self.limit>=hi or max(loads)<2 else min(hi,round(self.limit*1.12)+1)
            self.last=mono
            self.good=0
        elif self.limit and (not self.buf or mono-self.last>=45):
            self.limit=None
            self.last=mono
        return direction

    def report(self,now,mono):
        items=sorted(self.rows.values(),key=lambda x:x['t'],reverse=True)
        return dict(profile=self.profile,preferred=self.preferred,observed=self.stamp,reason=self.reason,changed=self.at,
                    ddns=self.ddns,slow=self.suspect,storage=not self.invalid,learned=self.baseline(now),
                    quiet=bool(self.free_since and mono-self.free_since>=30),
                    history=[dict(t=x['t'],p=x['p'],down=max(x['down'],default=None),up=max(x['up'],default=None),
                                  idle=p95(x['idle']),dl=p95(x['dl']),ul=p95(x['ul'])) for x in items if 0<=now-x['t']<86400][:32])
