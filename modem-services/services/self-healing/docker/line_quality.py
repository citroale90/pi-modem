"""Statistiche passive SQM. Nessun indirizzo o contenuto dei flussi su disco."""
from collections import deque
from datetime import date, datetime, time as time_of_day, timedelta
from pathlib import Path
import json, math, os, time, statistics, subprocess, re, ipaddress

ROOT=Path('/var/lib/self-healing')
PROFILES=('auto','b3','multi','b7','other')
REASONS=('connettivita','assenza-n78','preferenza','policy','degrado','esterno','avvio','adaptive','verifica','ripristino')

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

# Only loopback traffic on the dedicated relay port can be a keepalive.
# Track kernel socket cookies and byte counters in RAM, never peer addresses.
_relay = {}
_remote_reason = 'unknown'


_PRIVATE_LANS = tuple(map(ipaddress.IPv4Network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))


def _lan_ssh(endpoints):
    """Only incoming SSH to the configured modem IP from explicit LANs."""
    (local, port), (peer, peer_port) = endpoints
    address = os.getenv('SQM_SSH_LAN_IP')
    networks = os.getenv('SQM_SSH_LAN_CIDRS')
    if not address or not networks or int(port) != int(os.getenv('SQM_SSH_PORT',22)):
        return False
    protected = {5900,8443,int(os.getenv('SQM_RELAY_PORT',18084))}
    if int(port) in protected or int(peer_port) in protected | {22,int(port)}:
        return False

    def ipv4(addr):
        ip = ipaddress.ip_address(addr.strip('[]'))
        return ip.ipv4_mapped if ip.version == 6 else ip

    try:
        dst, src = ipv4(local), ipv4(peer)
        if not src or dst != ipaddress.IPv4Address(address) or not any(dst in n for n in _PRIVATE_LANS):
            return False
        # Reject the entire list on ambiguity, even if an earlier entry matched.
        matched = False
        for cidr in networks.split(','):
            net = ipaddress.IPv4Network(cidr)
            if str(net) != cidr or dst in net or not any(net.subnet_of(p) for p in _PRIVATE_LANS):
                return False
            matched |= src in net
        return matched
    except ValueError:
        return False


def relay_activity(lines, now, *, commit=True):
    relay = int(os.getenv('SQM_RELAY_PORT', 18084))
    current = {}
    busy = None
    lan_ssh = False
    for line in lines.splitlines():
        # ss -HntiOe state established omits the state column.
        local, peer = line.split()[2:4]
        endpoints = [entry.rsplit(':', 1) for entry in (local, peer)]
        ports = {int(port) for _, port in endpoints}
        if _lan_ssh(endpoints):
            lan_ssh = True
            continue
        if (relay not in ports or ports & {22, 5900, 8443, int(os.getenv('SQM_SSH_PORT',22))}
                or not all(ipaddress.ip_address(a.strip('[]')).is_loopback for a, _ in endpoints)):
            busy = 'interactive'
            continue
        stats = dict(re.findall(r'\b(sk|bytes_sent|bytes_received):([a-fA-F0-9]+)\b', line))
        key = stats['sk']
        tx, rx = int(stats['bytes_sent']), int(stats['bytes_received'])
        if key in current or not int(key,16):
            raise ValueError()
        previous = _relay.get(key)
        since = last = now
        if previous and 0 <= now-previous[0] <= 12:
            _, oldtx, oldrx, since, last = previous
            delta = tx-oldtx, rx-oldrx
            if delta != (0,0):
                # Require the small bidirectional heartbeat, well separated.
                if delta not in ((30,26),(26,30)) or now-last < 15:
                    since = now
                last = now
        current[key] = (now, tx, rx, since, last)
        if now-since < 90:
            busy = busy or 'relay'
    if commit:
        _relay.clear()
        _relay.update(current)
    return busy or ('lan_ssh' if lan_ssh else 'keepalive' if current else 'clear')


def _snapshot():
    p = subprocess.run(['ss','-HintOe','state','established',session_filter()],
                       capture_output=True,timeout=.7,check=True)
    return p.stdout.decode()


def _pending(lines, now):
    # Recheck only an outbound TCP connect with empty queues and no payload,
    # or one half of an established loopback heartbeat. No trusted IP list.
    probes, halves, seen = set(), set(), set()
    relay = int(os.getenv('SQM_RELAY_PORT', 18084))
    for line in lines.splitlines():
        rx, tx, local, peer = line.split()[:4]
        a, sport = local.rsplit(':', 1)
        b, dport = peer.rsplit(':', 1)
        fields = dict(re.findall(r'\b(sk|segs_in|segs_out|data_segs_in|data_segs_out|bytes_sent|bytes_received|bytes_retrans):([a-fA-F0-9]+)\b',line))
        key = fields.get('sk')
        if key in seen:
            raise ValueError('duplicate socket')
        if key:
            seen.add(key)
        if not key or not int(key,16) or (rx,tx)!=('0','0'):
            continue
        if (int(dport) in (22,int(os.getenv('SQM_SSH_PORT',22)))
                and int(sport) not in (22,5900,8443,relay,int(os.getenv('SQM_SSH_PORT',22)))
                and all(0 < int(fields.get(k,0)) <= 2 for k in ('segs_in','segs_out'))
                and all(int(fields.get(k,0))==0 for k in
                        ('data_segs_in','data_segs_out','bytes_sent','bytes_received','bytes_retrans'))):
            probes.add(key)
        old = _relay.get(key)
        if (not old or relay not in (int(sport),int(dport))
                or {int(sport),int(dport)} & {22,5900,8443,int(os.getenv('SQM_SSH_PORT',22))}
                or now-old[3]<90 or now-old[4]<15
                or not 0<=now-old[0]<=12 or not all(
                    ipaddress.ip_address(x.strip('[]')).is_loopback for x in (a,b))):
            continue
        delta = int(fields['bytes_sent'])-old[1], int(fields['bytes_received'])-old[2]
        if delta in ((30,0),(0,26),(26,0),(0,30)):
            halves.add(key)
    return probes, halves


def interactive():
    global _remote_reason
    try:
        lines = _snapshot()
        now = time.monotonic()
        probes, halves = _pending(lines, now)
        reason = None
        if probes or halves:
            # Do not advance any relay counters until the second reading.
            # An existing interactive connection in either sample always wins.
            reason = relay_activity('\n'.join(line for line in lines.splitlines()
                if not any('sk:'+key in line.split() for key in probes | halves)), now, commit=False)
            if reason in ('interactive','relay'):
                _remote_reason = reason
                return True
            time.sleep(.25)
            lines = _snapshot()
            now = time.monotonic()
            keys = set(re.findall(r'\bsk:([a-fA-F0-9]+)\b', lines))
            if not halves <= keys:
                _relay.clear()
                _remote_reason = 'relay'
                return True
        _remote_reason = relay_activity(lines,now)
        if reason == 'lan_ssh' and _remote_reason in ('clear','keepalive'):
            _remote_reason = 'lan_ssh'
        if probes and _remote_reason in ('clear','keepalive'):
            _remote_reason = 'monitor'
        # Local SSH still holds launches, changes of profile and recovery.
        return _remote_reason in ('interactive','relay','lan_ssh')
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        _relay.clear()
        _remote_reason = 'unknown'
        return None


def p95(values):
    return round(sorted(values)[math.ceil(len(values)*.95)-1],1) if values else None

METRICS = ('down','up','idle','dl','ul')
# Exact peak and count. Bounded logarithmic bins, relative step 2% above 1.
def add(hist,value):
    if type(value) not in (int,float) or not 0<=value<=1000000:
        return
    key=str(0 if value<.01 else 1+round(math.log(value*100,1.02)))
    hist[key]=hist.get(key,0)+1
    hist['max']=max(hist.get('max',0),value)
    hist['n']=hist.get('n',0)+1

def summary(hist,*,exclude_peak=False):
    if not hist:return dict(n=0)
    out=dict(n=hist['n'],peak=hist['max'])
    seen=0
    for i in sorted(int(k) for k in hist if k not in ('max','n')):
        seen+=hist[str(i)]
        for pct in (50,95,99):
            key='p'+str(pct)
            # Autorate caps the rank at the second-highest sample. Reports
            # retain the usual percentiles and the original exact peak.
            rank=(pct*hist['n']+99)//100
            if exclude_peak:rank=min(rank,max(1,hist['n']-1))
            if key not in out and seen>=rank:
                out[key]=round(min(hist['max'],0 if i==0 else .01*1.02**(i-1)),1)
    return out

def load_row(raw,legacy):
    if not isinstance(raw,dict) or raw.get('p') not in PROFILES or type(raw.get('t'))!=int:return
    row=dict(t=raw['t'],p=raw['p'],partial=legacy or raw.get('partial') is True)
    for k in METRICS:
        h=raw.get(k)
        if legacy:
            if not isinstance(h,list) or len(h)>120:return
            row[k]={}
            for v in h:add(row[k],v)
        else:
            if not isinstance(h,dict) or len(h)>940:return
            if h:
                if type(h.get('max')) not in (int,float) or not 0<=h['max']<=1000000:return
                bins={i:n for i,n in h.items() if i not in ('max','n')}
                if any(not i.isascii() or not i.isdecimal() or len(i)>3 or str(int(i))!=i or int(i)>932
                       or type(n)!=int or not 1<=n<=1000000 for i,n in bins.items()):return
                if not bins or type(h.get('n'))!=int or sum(bins.values())!=h['n']:return
            row[k]=h
    return row

def hour_summary(row):
    stats={k:summary(row[k]) for k in METRICS}
    return dict(t=row['t'],p=row['p'],partial=row.get('partial',False),
                down=stats['down'].get('peak'),up=stats['up'].get('peak'),
                **{k:stats[k].get('p95') for k in ('idle','dl','ul')},stats=stats)

BANDS = ('b7', 'multi', 'b3')
ADAPTIVE_STATE = 'adaptive-v1.json'


def score(profiles):
    """Normalise within one comparison. Higher rates and lower loaded RTT win."""
    if len(profiles) < 2:
        return {}
    down = max(p['rate'] for p in profiles.values())
    up = max(p['upload'] for p in profiles.values())
    delay = min(p['rtt'] for p in profiles.values())
    if not all(type(v) in (float, int) and 0 < v <= 1000000
               for p in profiles.values() for v in (p['rate'], p['upload'], p['rtt'])):
        return {}
    return {k: round(55*p['rate']/down + 30*p['upload']/up + 15*delay/p['rtt'], 2)
            for k, p in profiles.items()}


def better(points, current):
    if current not in points:
        return None
    best = max(points, key=points.get)
    return best if points[best]*100 > points[current]*115 else None


def adaptive_history(rows, now, current, tests=()):
    # Keep the existing hourly histograms. Do not mix downloads with idle time
    # or substitute zero for a missing upload. Give each local day one vote.
    days = {p: {} for p in BANDS}
    hour = time.localtime(now).tm_hour
    for (t, p), row in rows.items():
        local = time.localtime(t)
        if (p not in days or row.get('partial') or not 3600 <= now-t <= 7*86400
                or local.tm_hour != hour or min(row[k].get('n', 0) for k in ('down','up','dl','ul')) < 30):
            continue
        dl, ul, rd, ru = (summary(row[k])['p95'] for k in ('down','up','dl','ul'))
        if min(dl, ul, rd, ru) > 0:
            days[p][local.tm_year, local.tm_yday] = (dl, ul, (rd+ru)/2)
    # A complete, capped CLI run can supply a missing day. Never count the
    # same day twice or replace the traffic distribution with a test peak.
    for run in tests:
        if not isinstance(run,dict) or run.get('profile') not in days or type(run.get('t'))!=int:
            continue
        t = run['t']
        local = time.localtime(t)
        if not 3600<=now-t<=7*86400 or local.tm_hour!=hour:
            continue
        values = tuple(run.get(k) for k in ('rate','upload','rtt'))
        if all(type(v) in (float,int) and 0<v<1000000 for v in values):
            days[run['profile']].setdefault((local.tm_year,local.tm_yday),values)
    profiles = {}
    for p, samples in days.items():
        if len(samples) >= 2:
            dl, ul, rtt = (round(statistics.median(col), 2) for col in zip(*samples.values()))
            profiles[p] = dict(days=len(samples), rate=dl, upload=ul, rtt=rtt)
    points = score(profiles)
    for p, value in points.items():
        profiles[p]['score'] = value
    return dict(profiles=profiles, days={p:len(d) for p,d in days.items()},
                suggested=better(points,current))


def decision(root):
    path = root / ADAPTIVE_STATE
    try:
        if not path.exists():
            return {}
        if path.is_symlink() or path.stat().st_size > 8192:
            raise ValueError()
        data = json.loads(path.read_bytes())
        if not isinstance(data, dict) or data.get('v') != 1:
            raise ValueError()
        return data
    except (OSError, ValueError):
        return {'phase':'invalid'}


def trial_plan(state, now, paired):
    """Use local civil hours for the slots and elapsed seconds for the budgets."""
    last = state.get('tested', 0)
    prior = state.get('prior_test', 0)
    if not all(type(t) is int and 0 <= t <= now for t in (last, prior)) or prior > last:
        return {'phase': 'invalid'}
    daily = last + 86400
    normal = {'next_test': daily} if daily > now else {}
    start = os.getenv('SQM_LEARN_FROM', '') if paired else ''
    if not start:
        return normal
    try:
        first = date.fromisoformat(start)
        until = first + timedelta(days=7)
        if first.isoformat() != start:
            return normal
    except (ValueError, OverflowError):
        return normal
    today = date.fromtimestamp(now)
    if today >= until:
        return normal

    # An absolute start date survives restarts. An unsuccessful attempt also
    # consumes its reservation. Count the last attempt before the week began.
    plan = dict(learn_from=start, learn_until=until.isoformat(),
                learn_day=max(0, (today-first).days+1))
    if today < first and date.fromtimestamp(max(daily, now)) < first:
        return {**plan, **normal}
    ready = max(now, last + 8*3600, prior + 86400)
    moves = state.get('moves', [])
    if not isinstance(moves, list) or not all(type(t) is int and 0 <= t <= now for t in moves):
        return {'phase': 'invalid'}
    if len(moves) >= 2:
        ready = max(ready, sorted(moves)[-2] + 86400)
    for offset in range(7):
        day = first + timedelta(days=offset)
        if day < today:
            continue
        for hour in (9, 21):
            opening = int(datetime.combine(day, time_of_day(hour)).timestamp())
            closing = opening + 3600
            # Leave 15 minutes for switching, settling and the second reading.
            when = max(opening, ready)
            if when >= closing - 900:
                continue
            if when > now:
                plan['next_test'] = when
            else:
                plan['slot_end'] = closing
            return plan
    plan['next_test'] = max(daily, int(datetime.combine(until, time_of_day()).timestamp()))
    return plan


STOP_CODES = frozenset('phone phonecheck remote relay visibility stale sqm profile policy bytes time counter server metrics expired start cli'.split())


def decision_view(root):
    state = decision(root)
    out = {k:state[k] for k in ('phase','why')
           if isinstance(state.get(k),str) and state[k].isascii() and state[k].isalpha() and len(state[k])<=24}
    for key in ('previous','target'):
        if state.get(key) in BANDS:
            out[key] = state[key]
    out['points'] = {p:v for p,v in (state.get('points') or {}).items()
                     if p in BANDS and type(v) in (float,int) and 0<=v<=100} if isinstance(state.get('points'),dict) else {}
    if type(state.get('at')) is int:
        out['at'] = state['at']
    now=int(time.time())
    stop = state.get('last_stop')
    if (isinstance(stop,dict) and stop.get('profile') in BANDS and
            isinstance(stop.get('code'),str) and stop['code'] in STOP_CODES
            and type(stop.get('t')) is int and 0 < stop['t'] <= now):
        out['last_stop'] = {k:stop[k] for k in ('t','code','profile')}
    out.update(trial_plan(state, now, os.getenv('SQM_TRIALS') == 'pair'))
    if 'next_test' in out:
        out['next_local'] = time.strftime('%d/%m %H:%M', time.localtime(out['next_test']))
    if isinstance(state.get('moves'),list):
        out['moves_today']=sum(type(t) is int and 0<=now-t<86400 for t in state['moves'])
    return out


class Quality:
    def __init__(self,root=ROOT):
        self.root=root
        self.db=root/'quality-v2.json'
        self.rows={}
        self.last_save=0
        self.invalid=False
        self.profile='other'
        self.manual = []
        self.preferred='off'
        self.reason=None
        self.ddns='unknown'
        self.at=0
        self.stamp=0
        self.session()
        try:
            legacy=not self.db.exists()
            src=root/'quality-v1.json' if legacy else self.db
            if src.exists():
                if src.stat().st_size>16*1024*1024:raise ValueError()
                rows=json.loads(src.read_bytes())
                if not isinstance(rows,list) or len(rows)>900:raise ValueError()
                for raw in rows:
                    row=load_row(raw,legacy)
                    if row:self.rows[row['t'],row['p']]=row
        except (OSError,TypeError,KeyError,ValueError,RecursionError):self.invalid=True

    def session(self):
        self.since=time.monotonic()
        self.delivery=SessionQuality()
        self.observations = deque(maxlen=2400)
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
            if (mask not in PROFILES or policy not in ('prefer_b3_n78','prefer_b7_n78','auto','off','multi','adaptive')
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
        vals=[x['down']['max'] for x in self.rows.values() if x['p']==self.profile
              and 3600<=now-x['t']<=7*86400 and time.localtime(x['t']).tm_hour==hour and x['down'].get('n',0)>=6 and not x.get('partial')]
        return round(statistics.median(vals)) if vals else None

    def compare(self,now):
        if self.preferred == 'adaptive':
            tests = decision(self.root).get('samples')
            return adaptive_history(self.rows,now,self.profile,(tests if isinstance(tests,list) else []) + self.manual)
        # Only complete hours in the same local time slot. Compare independent
        # days, excluding partially imported data and low-traffic windows.
        group={}
        for (t,p),x in self.rows.items():
            if (p not in ('b3','multi','b7') or x.get('partial') or
                not 3600<=now-t<=7*86400 or time.localtime(t).tm_hour!=time.localtime(now).tm_hour or
                x['down'].get('n',0)<30 or x['dl'].get('n',0)<30):
                continue
            day=time.strftime('%Y-%j',time.localtime(t))
            group.setdefault(p,{})[day]=(summary(x['down'])['p95'],summary(x['dl'])['p95'])
        stats={p:dict(days=len(days),rate=round(statistics.median(v[0] for v in days.values()),1),
                      rtt=round(statistics.median(v[1] for v in days.values()),1)) for p,days in group.items()}
        current=stats.get(self.profile)
        options=[]
        if current and current['days']>=2:
            for p,d in stats.items():
                if p==self.profile or d['days']<2:continue
                if ((d['rate']>=1.15*current['rate'] and d['rtt']<=current['rtt'])
                    or (d['rate']>=.97*current['rate'] and d['rtt']<=.75*current['rtt']
                        and current['rtt']-d['rtt']>=15)):
                    options.append((d['rate'],-d['rtt'],p))
        return dict(profiles=stats,suggested=max(options)[2] if options else None)

    def observe(self,now,mono,loads,pings,excess,policy,call,remote,enabled,regulate=True):
        self.context(now)
        if self.last_seen is not None and (mono-self.last_seen>12 or mono<self.last_seen):
            self.session()
        self.last_seen=mono
        self.delivery.observe(now,mono,loads,pings,call,self.rows,self.profile)
        dl,ul=loads
        direction='idle' if max(loads)<2 else 'dl' if dl>=max(5,ul*4) else 'ul' if ul>=max(2,dl*4) else 'mixed'
        valid=excess is not None and all(x is not None for x in pings)
        if (self.preferred == 'adaptive' and call is False and remote is False and valid
                and direction in ('dl','ul') and not self.delivery.busy and now-self.at >= 180):
            self.observations.append((now,direction,dl if direction=='dl' else ul,min(pings)))
        if call is False and valid and direction!='mixed':
            key=now//3600*3600,self.profile
            row=self.rows.setdefault(key,dict(t=key[0],p=key[1],partial=False,**{k:{} for k in METRICS}))
            for k,val in [(direction,min(pings)),('down' if direction=='dl' else 'up' if direction=='ul' else '',dl if direction=='dl' else ul)]:
                if k:
                    add(row[k],val)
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

    def recent(self,now):
        values = [[(rate,rtt) for t,d,rate,rtt in self.observations if d==key and 0<=now-t<=1800]
                  for key in ('dl','ul')]
        if min(map(len,values)) < 30:
            return None
        return dict(rate=p95([r for r,_ in values[0]]),upload=p95([r for r,_ in values[1]]),
                    rtt=sum(p95([v for _,v in series]) for series in values)/2)

    def report(self,now,mono):
        items=sorted(self.rows.values(),key=lambda x:x['t'],reverse=True)
        view = decision_view(self.root) if self.preferred == 'adaptive' else None
        return dict(adaptive=view,manual_count=len(self.manual),remote_reason=_remote_reason,recent=self.recent(now) if view else None,session=self.delivery.report(now),profile=self.profile,preferred=self.preferred,observed=self.stamp,reason=self.reason,changed=self.at,
                    comparison=self.compare(now),ddns=self.ddns,slow=self.suspect,storage=not self.invalid,learned=self.baseline(now),
                    quiet=bool(self.free_since and mono-self.free_since>=30),
                    history=[hour_summary(x) for x in items if 0<=now-x['t']<86400][:32])

class SessionQuality:
    """Independent of CAKE policy. A quiet link is never a speed measurement."""

    def __init__(self):
        self.rows = deque(maxlen=34)
        self.signal_at = self.last_gap = self.peak = self.alarm = 0
        self.snr = None
        self.busy = True
        self.metrics = {'state': 'waiting'}

    def radio(self, now, stamp, snr, busy, gap):
        # Only the existing local SQM socket. Missing or late samples veto action.
        if (not 0 <= now-stamp <= 12 or stamp <= self.signal_at or
                not 0 <= gap <= stamp or busy not in (0, 1) or
                (snr is not None and not -40 <= snr <= 60)):
            raise ValueError('invalid observation')
        if gap < self.last_gap:
            raise ValueError('stale session')
        if gap > self.last_gap or (self.signal_at and stamp-self.signal_at > 45):
            self.__init__()
        self.signal_at, self.snr, self.busy, self.last_gap = stamp, snr, bool(busy), gap

    def observe(self, now, mono, loads, pings, call, rows, profile):
        if not 0 <= now-self.signal_at <= 12 or self.snr is None or call is not False:
            self.rows.clear()
            self.peak = 0
            self.metrics = {'state': 'waiting'}
            return
        self.peak = max(self.peak, loads[0])
        if self.rows and 0 <= mono-self.rows[-1][0] < 29:
            return
        if self.rows and not 0 < mono-self.rows[-1][0] <= 42:
            self.rows.clear()
        # Require both independent probes. Exclude upload and loaded RTT.
        idle = (max(loads) < 2 and not self.busy and len(pings) == 2 and
                all(type(p) in (float, int) and 0 < p <= 60000 for p in pings))
        self.rows.append((mono, self.snr, min(pings) if idle else None, self.peak))
        self.peak = 0
        history = [r for (t,p),r in rows.items() if p == profile
                   and 3600 <= now-t <= 86400 and not r.get('partial')]
        baseline = [summary(r['idle'])['p50'] for r in history if r['idle'].get('n',0) >= 20]
        rates = [summary(r['down'])['p95'] for r in history if r['down'].get('n',0) >= 30]
        self.metrics = self.classify(mono, statistics.median(baseline) if len(baseline)>=2 else None,
                                     max(rates, default=None))
        if self.metrics['state']=='degraded':
            self.alarm = now
        elif self.metrics['state']=='watch' and 0 <= now-self.alarm < 180 and self.snr<=-2:
            self.metrics['state'] = 'degraded'

    def classify(self, mono, baseline, reference):
        windows = [[x for x in self.rows if i*300 <= mono-x[0] < (i+1)*300] for i in range(3)]
        high = max(90, 3*(baseline or 0))
        votes = 0
        for group in windows:
            times = [r[2] for r in group if r[2] is not None]
            if (len(group)>=9 and len(times)>=5 and statistics.median(times)>=high
                    and statistics.median(r[1] for r in group)<=-2):
                votes += 1
        times = [x[2] for g in windows for x in g if x[2] is not None]
        peak = max(x[3] for g in windows for x in g)
        ready = mono-self.rows[0][0]>=900 and all(len(g)>=9 for g in windows)
        weak = statistics.median(r[1] for r in windows[0]) <= -2
        if not ready:
            state = 'waiting'
        elif votes == 3 and baseline and baseline <= 50 and reference and 5 <= peak < reference*.6:
            state = 'degraded'
        elif votes or weak:
            state = 'watch'
        else:
            state = 'normal' if len(times)>=5 else 'waiting'
        return dict(state=state, windows=votes, idle_count=len(times), peak=round(peak,1),
                    idle=round(statistics.median(times),1) if times else None,
                    reference=reference, baseline=baseline, threshold=high)

    def report(self, now):
        if not 0 <= now-self.signal_at <= 12:
            return {'state':'waiting'}
        return dict(self.metrics, snr=self.snr, busy=self.busy)
