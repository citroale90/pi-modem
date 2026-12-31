"""Pi modem: gestione indipendente delle code. Nessun comando radio o di routing."""
import asyncio, collections, contextlib, fcntl, ipaddress, json, os, re, secrets
import http.client
from line_quality import Quality, interactive, summary
import struct
import signal, socket, statistics, subprocess, sys, time
from pathlib import Path

clock = time.monotonic
ipc = Path('/run/pi-sqm/control')
# Up to 30 compact manual measurements in one local message.
CONTROL_LIMIT = 4096
setting = Path('/var/lib/self-healing/sqm-enabled')
beat = Path('/tmp/self-healing/sqm-beat')
ifb = 'ifbpi5g'
alias = 'pi-lab-sqm-v1'
pref = 51231

def option(name, default, low, high):
    n = int(os.getenv('SQM_'+name, default))
    if not low <= n <= high:
        raise ValueError(name)
    return n

def cmd(*args):
    p = subprocess.run(args, text=True, capture_output=True, timeout=2, env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'})
    if p.returncode:
        raise RuntimeError(' '.join(args[:5])+': '+p.stderr.strip()[:120])
    return p.stdout

def log(msg):
    print('[sqm]', msg, flush=True)

def qdiscs(dev):
    return json.loads(cmd('tc','-j','-s','qdisc','show','dev',dev))

def root(q):
    return next((x for x in q if x.get('root')),{})

def ours(q,n):
    return q.get('handle') == n+':' and q.get('kind') == 'cake'

def filters(dev):
    return json.loads(cmd('tc','-j','filter','show','dev',dev,'ingress'))

def redirects(items):
    return bool(items) and all(v.get('pref')==pref and v.get('kind')=='matchall' for v in items) and any(
        a.get('kind')=='mirred' and a.get('to_dev')==ifb and a.get('mirred_action')=='redirect'
        for v in items for a in v.get('options',{}).get('actions',[]))

def ipv4(dev):
    # L'indirizzo rimane in memoria per riconoscere una nuova sessione sulla stessa USB.
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        try:
            return fcntl.ioctl(sock,0x8915,struct.pack("256s",dev.encode()))[20:24]
        except OSError:
            return None

def link(dev):
    return Path('/sys/class/net')/dev

def tagged():
    return link(ifb).exists() and (link(ifb)/'ifalias').read_text().strip()==alias

def iface():
    name = os.getenv('SQM_IFACE','wwan0')
    if not re.fullmatch('wwan[0-9]{1,3}', name):
        raise ValueError('interfaccia WWAN non valida')
    return name

def remove_ingress(dev):
    # Non eliminare discipline o filtri di terzi.
    if link(dev).exists() and any(v['kind']=='ingress' for v in qdiscs(dev)):
        items=filters(dev)
        if redirects(items):
            cmd('tc','filter','del','dev',dev,'ingress','pref',str(pref))
            if not filters(dev):
                cmd('tc','qdisc','del','dev',dev,'ingress')
        elif tagged() and items:
            raise RuntimeError("Filtri ingress modificati esternamente")
    if tagged():
        cmd('ip','link','del',ifb)

def cleanup(dev):
    try:
        remove_ingress(dev)
    finally:
        if link(dev).exists() and ours(root(qdiscs(dev)),'51'):
            cmd('tc','qdisc','del','dev',dev,'root','handle','51:')

def cake(dev,handle,rate,down,change=False):
    # I flussi radi (SSH, voce e tunnel interattivi) beneficiano delle code separate.
    # In ingresso ignora le priorità DSCP esterne. In uscita conserva quelle locali.
    opts=['besteffort','dual-dsthost','ingress','wash'] if down else ['diffserv4','dual-srchost']
    bandwidth=['unlimited'] if rate is None else ['bandwidth',str(rate)+'mbit']
    cmd('tc','qdisc','change' if change else 'replace','dev',dev,'root','handle',handle+':',
        'cake',*bandwidth,'nat','rtt','100ms',*opts)

def add_ingress(dev,rate):
    if link(ifb).exists() or any(v['kind'] in ('ingress','clsact') for v in qdiscs(dev)):
        raise RuntimeError('Ingress già occupato')
    ingress=False
    try:
        cmd('ip','link','add',ifb,'type','ifb')
        cmd('ip','link','set',ifb,'alias',alias)
        cmd('ip','link','set',ifb,'up')
        cake(ifb,'52',rate,True)
        cmd('tc','qdisc','add','dev',dev,'handle','ffff:','ingress')
        ingress=True
        cmd('tc','filter','add','dev',dev,'ingress','protocol','all','pref',str(pref),
            'matchall','action','mirred','egress','redirect','dev',ifb)
        if not redirects(filters(dev)):
            raise RuntimeError('Verifica redirect fallita')
    except Exception:
        if ingress and not filters(dev):
            cmd('tc','qdisc','del','dev',dev,'ingress')
        remove_ingress(dev)
        raise

def priority_rules():
    # Solo pacchetti senza DSCP: conserva le classi già scelte dalle applicazioni.
    # L'ECN resta indipendente. Non modificare i bit sul filo né i mark di routing.
    ssh=option('SSH_PORT',22,1,65535)
    groups=[
        ('udp', (53,123,5060), 4,512),
        ('tcp', (53,22,ssh,5900), 4,512),
        ('udp', (443,51820,3478), 3,512),
        ('tcp', (443,8443,21116,21117), 3,384),
    ]
    seen=set()
    for family in ('ip','ipv6'):
        for proto,ports,tin,size in groups:
            for port in dict.fromkeys(ports):
                if (family,proto,port) in seen:continue
                seen.add((family,proto,port))
                for side in ('dst_port','src_port'):
                    yield family,proto,side,port,tin,size

def prioritize(dev):
    # Le azioni esistono solo finché esiste la radice CAKE 51: di SQM.
    # pass/pipe: chi supera dimensione o budget PROSEGUE nella classe
    # standard, senza attesa né scarto. Solo gli altri passano a skbedit.
    try:
        if not option('PRIORITY',1,0,1):return
        if not re.fullmatch(r'wwan[0-9]{1,3}',dev):return
        if cmd('tc','filter','show','dev',dev,'parent','51:').strip():
            log('Filtri CAKE preesistenti, priorità lasciate invariate')
            return
        batch=[]
        for family,proto,side,port,tin,size in priority_rules():
            # Raggruppa le regole con la stessa maschera nella stessa tabella.
            i=23100+4*(family=='ipv6')+2*(proto=='udp')+(side=='src_port')
            batch.append(f'filter add dev {dev} parent 51: protocol {family} pref {i} '
                         f'flower skip_hw ip_tos 0x00/0xfc ip_proto {proto} {side} {port} '
                         f'action police rate 1500kbit burst 32k mtu {size} conform-exceed pass/pipe '
                         f'action skbedit priority 51:{tin} pass')
        result=subprocess.run(['tc','-batch','-'],input='\n'.join(batch)+'\n',
            text=True,capture_output=True,timeout=4)
        if result.returncode:
            log('Priorità CAKE incomplete, servizio di base attivo: '+result.stderr.strip()[:140])
        else:
            log(f'Priorità interattive installate: {len(batch)} filtri su {dev}')
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as e:
        log('Priorità opzionali non disponibili: '+str(e)[:120])


def attach(dev,rates):
    q=qdiscs(dev)
    if root(q).get('kind') not in ('fq_codel','noqueue') or root(q).get('handle')!='0:' or len(q)!=1 or link(ifb).exists():
        raise RuntimeError('Code esistenti non gestite da SQM')
    try:
        cake(dev,'51',rates[1],False)
        prioritize(dev)
        if rates[0] is not None:
            add_ingress(dev,rates[0])
    except Exception:
        cleanup(dev)
        raise

def stats(dev,shaped=True):
    up=root(qdiscs(dev))
    down=root(qdiscs(ifb)) if shaped else None
    if not ours(up,'51') or (shaped and (not tagged() or not ours(down,'52') or not redirects(filters(dev)))):
        raise RuntimeError('Code o filtro mancanti')
    if not shaped and tagged():
        raise RuntimeError('IFB residua')
    return [dict(rate=None if q['options']['bandwidth'] in ('unlimited',0) else round(q['options']['bandwidth']/125000),drops=q.get('drops',0),
                 queue=q.get('backlog',0),bytes=q.get('bytes',0),marks=sum(t.get('ecn_mark',0) for t in q.get('tins',[]))) if q else dict(rate=None,drops=None,queue=None,bytes=None,marks=None) for q in (down,up)]

def probe(dev,host):
    try:
        out=cmd('ping','-n','-c','1','-W','1','-I',dev,host)
        return float(re.search(r'time[<=]([0-9.]+)',out)[1])
    except (OSError,RuntimeError,subprocess.TimeoutExpired,TypeError):
        return None

def call_busy():
    if os.getenv('PDM_ENABLED_TELEPHONE_SERVICE')!='1':return None
    # Solo il booleano, nessun contatto, audio o numero nei log o nello stato.
    conn=http.client.HTTPConnection('127.0.0.1',5000,timeout=.6)
    try:
        conn.request('GET','/api/status?book=omit')
        response=conn.getresponse()
        if response.status==200:
            return bool(json.loads(response.read()).get('call'))
    except (OSError,ValueError,http.client.HTTPException):
        pass
    finally:
        conn.close()
    return None

class Adaptive:
    def __init__(self):
        self.bounds=[]
        for key,default in [('DOWN',(20,68,155)),('UP',(8,46,85))]:
            limits=[option(key+'_'+label,v,4,1000) for label,v in zip(('MIN','BASE','MAX'),default)]
            if limits!=sorted(limits):raise ValueError('Limiti '+key)
            self.bounds.append(limits)
        self.rates=[b[1] for b in self.bounds]
        self.target=option('DELAY_MS',30,12,150)
        self.samples=[collections.deque(maxlen=150) for _ in range(2)]
        self.count=[0,0]
        self.history=[collections.deque(),collections.deque()]
        self.changed=[0,0]
        self.hold=option('HOLD_SECONDS',5,2,30)
        self.retain=option('RETAIN_PCT',85,60,95)/100
        self.step=option('CUT_PCT',10,5,20)/100
        self.peak_window=option('PEAK_SECONDS',90,20,300)
        self.last=[clock(),clock()]
        self.excess=None
        self.baseline=[None,None]
        self.misses=0

    def update(self,loads,pings):
        deltas=[]
        for i,ping in enumerate(pings):
            if ping is None:continue
            ref=self.samples[i]
            if max(loads)<2 or not ref:
                ref.append(ping)
            self.baseline[i]=round(sorted(ref)[len(ref)//5],1)
            deltas.append(ping-self.baseline[i])
        self.misses=0 if len(deltas)==2 else self.misses+1
        self.excess=round(max(0,min(deltas)),1) if len(deltas)==2 else None
        now=clock()
        for i,(lo,base,hi) in enumerate(self.bounds):
            rate=self.rates[i]
            # Proteggere la capacità osservata: un picco di ritardo non è una stima
            # della capacità. I campioni vecchi scadono se la cella cambia carico.
            recent=self.history[i]
            recent.append((now,min(rate,loads[i])))
            while recent and recent[0][0]<now-self.peak_window:recent.popleft()
            peak=max(x[1] for x in recent)
            floor=max(lo,round(peak*self.retain))
            # Non penalizzare ACK o traffico minimo per una congestione nell'altro senso.
            loaded=loads[i]>max(2,rate*.44,loads[1-i]*.12)
            if loaded:self.last[i]=now
            if self.excess is None:
                self.count[i]=0
                if self.misses>=8:self.rates[i]=base
            elif loaded and self.excess>self.target:
                self.count[i]=max(0,self.count[i])+1
                if self.count[i]>=2 and now-self.changed[i]>=self.hold:
                    self.rates[i]=min(rate,max(floor,round(rate*(1-self.step))))
                    self.changed[i]=now
                    self.count[i]=0
            elif loaded and self.excess<self.target*.6 and loads[i]>=rate*.74:
                self.count[i]=min(0,self.count[i])-1
                if self.count[i]<=-3 and now-self.changed[i]>=3:
                    self.rates[i]=min(hi,rate+max(2,round(rate*.08)))
                    self.changed[i]=now
                    self.count[i]=0
            else:
                self.count[i]=0
                if now-self.last[i]>=18 and rate!=base:
                    self.rates[i]=rate+max(-6,min(6,base-rate))
        return self.rates

class AutoRate:
    """Limite transitorio per una direzione. Nessuna dipendenza dal rate dell'altra."""
    def __init__(self,index,policy):
        self.i=index
        self.minimum=policy.bounds[index][0]
        self.up_min=policy.bounds[1][0]
        self.hold=policy.hold
        self.retain=policy.retain
        self.step=policy.step
        self.target=policy.target
        self.reset()

    def reset(self):
        self.rate=None
        self.samples=collections.deque(maxlen=32)
        self.bad=self.good=self.absent=self.idle=0
        self.changed=self.tick_at=None
        self.peak_at_start=None
        self.slower=collections.deque(maxlen=4)
        self.rebased=False

    def learned(self,quality,epoch):
        if not quality or quality.profile not in ('b3','multi','b7','auto'):return 0
        key=('down','up')[self.i]
        # I dati sono aggregati per ora. Ignora profili diversi e finestre
        # povere di campioni. Un picco isolato non deve diventare la capacità.
        refs=[]
        for (start,profile),row in tuple(quality.rows.items()):
            if profile!=quality.profile or not 0<=epoch-start<7200 or row.get('partial'):
                continue
            v=row.get(key)
            if isinstance(v,dict) and v.get('n',0)>=12:
                # The keys are logarithmic bin identifiers, not rates.
                refs.append(summary(v,exclude_peak=True)['p95'])
            elif isinstance(v,list) and len(v)>=12:  # pre-histogram snapshots
                refs.append(sorted(v)[min(len(v)-2,int(.95*len(v)))])
        return max(refs,default=0)

    def update(self,now,loads,delay,interactive=False,quality=None):
        if self.tick_at is not None and not 0<=now-self.tick_at<=6:
            self.reset()
        self.tick_at=now
        speed,other=loads[self.i],loads[1-self.i]
        # Evita di attribuire agli ACK il ritardo provocato dall'altra direzione.
        loaded=speed>=max(self.minimum*.65,other*.12,2)
        # Downlink only. A stale peak can leave CAKE above the actual link
        # rate. Require both probes, a quiet reverse path and room below
        # the applied cap. Never infer a new peak from our own shaping.
        if (self.i==0 and self.rate and not self.rebased and loaded
                and delay is not None and delay>self.target*3
                and other<max(2, self.up_min*.65, speed*.12)
                and self.minimum<speed<=self.rate*.85):
            self.slower.append((now,speed))
        else:
            self.slower.clear()
        if not loaded:
            self.bad=self.good=0
            self.idle+=1
            if self.idle>=2:self.reset()
            return self.rate
        self.idle=0
        if delay is None:
            self.good=self.bad=0
            self.absent+=1
            if self.absent>=3:self.reset()
            return self.rate
        self.absent=0
        self.samples.append((now,speed))
        while self.samples and now-self.samples[0][0]>20:self.samples.popleft()
        target=self.target*(.9 if interactive else 1)
        self.bad=self.bad+1 if delay>target else 0
        self.good=self.good+1 if delay<target*.6 else 0
        elapsed=now-self.changed if self.changed is not None else float('inf')
        if self.bad>=2 and len(self.samples)>=3 and elapsed>=self.hold:
            # Una rampa corta dello speedtest non deve fissare un tetto troppo basso.
            v=[x[1] for x in self.samples]
            # Attendi la fine della rampa iniziale e conserva il picco nel
            # breve periodo. Il campione più alto scade insieme alla finestra.
            if self.rate is None and v[-1]>v[-2]*1.15 and len(v)<5:
                return None
            reference=max(v)
            # All'avvio del trasferimento usa anche lo storico. Dopo 12 s
            # prevale la capacità effettiva, anche se la cella è peggiorata.
            if not self.rebased and now-self.samples[0][0]<12:
                reference=max(reference,self.learned(quality,int(time.time())))
            fraction=min(.15,max(.05,self.step*(1.5 if delay>target*4 else 1 if delay>target*2 else .5)))
            # Once per cap, accept a stable lower plateau. Discard only the
            # old reference. Keep the configured floor, hold and release rules.
            anchor=self.rate or reference
            if len(self.slower)==4 and now-self.slower[0][0]>=3:
                recent=[value for _,value in self.slower]
                if max(recent)<=min(recent)*1.20:
                    self.samples.clear()
                    self.samples.extend(self.slower)
                    v=recent
                    self.peak_at_start=anchor=reference=max(recent)
                    self.rebased=True
            # A sustained queue must not repeatedly lower its own reference
            # while the same transfer is still capped.
            if self.i==0:
                self.peak_at_start=max(self.peak_at_start or 0,max(v))
                reference=max(reference,self.peak_at_start)
            floor=max(self.minimum,round(reference*self.retain))
            candidate=max(floor,round(anchor*(1-fraction)))
            if self.rate is not None:
                candidate=min(candidate,self.rate)
                # Re-evaluate without a cap if the cell capacity has changed.
                if self.i==0 and candidate==self.rate and elapsed>=30:
                    self.reset()
                    return None
            if reference>self.minimum and candidate!=self.rate:
                self.rate=candidate
                self.changed=now
            self.bad=0
        elif self.rate and self.good>=2 and elapsed>=self.hold:
            # Consenti nuovi aumenti di capacità della cella, fino alla banda libera.
            higher=round(self.rate*1.10)+1
            if speed<self.rate*.75 or higher>max(v for _,v in self.samples)*1.12:
                self.reset()
            else:
                self.rate=higher
                self.changed=now
                self.good=0
        elif self.rate and elapsed>=30:
            self.reset()
        return self.rate


class Manager:
    def __init__(self):
        self.dev=iface()
        self.master=option('ENABLED',1,0,1)
        self.enabled=bool(self.master and (not setting.exists() or setting.read_text().strip()!='0'))
        self.hosts=[str(ipaddress.IPv4Address(os.getenv('SQM_PROBE_'+str(i+1),v))) for i,v in enumerate(['1.1.1.1','8.8.8.8'])]
        if len(set(self.hosts))!=2:raise ValueError('Sonde duplicate')
        self.period=option('INTERVAL',1,1,5)
        self.idle=option('IDLE_INTERVAL',5,2,30)
        self.profile=os.getenv('SQM_DOWN_MODE','responsive')
        self.up=os.getenv('SQM_UP_MODE','full')
        if self.up not in ('full','adaptive','autorate'):raise ValueError('SQM_UP_MODE')
        self.quality=Quality()
        self.remote=None
        self.degrade=option('DEGRADE',0,0,1)
        if self.profile not in ('full','adaptive','responsive','autorate'):
            raise ValueError('SQM_DOWN_MODE')
        self.policy=Adaptive()
        self.until=0
        self.token=''
        self.index=None
        self.rev=0
        self.wake=asyncio.Event()
        self.state={'mode':'waiting'}
        self.check_at=0
        self.prev=None
        self.probe_at=0
        self.trace=collections.deque(maxlen=60)
        self.retry=0
        self.call_at=0
        self.call=None
        self.margin=option('CALL_MARGIN',15,0,40)
        self.effective=None

    def stop(self,mode):
        self.rev+=1
        cleanup(self.dev)
        self.index=None
        self.prev=None
        self.state={'mode':mode}
        self.wake.set()

    def band_hold(self,q,now):
        state=q.get('adaptive') or {}
        if not self.degrade:return 'observe'
        if self.state.get('mode')!='active':return 'sqm'
        if not q['storage'] or state.get('phase')=='invalid':return 'storage'
        if self.state.get('verified_call') is True:return 'phone'
        if self.remote:return 'relay' if q.get('remote_reason')=='relay' else 'interactive'
        if (self.remote is not False or self.state.get('verified_call') is not False
                or not self.trace or not 0<=now-self.trace[-1][0]<=12
                or not 0<=now-q['observed']<=300):return 'stale'
        if q.get('ddns')!='sync':return 'ddns'
        if q.get('session',{}).get('busy') is not False:return 'busy'
        if not q['quiet']:return 'traffic'
        if state.get('phase','idle')!='idle':return 'check'
        if now-q['changed']<900 or now-state.get('at',0)<3600:return 'cooldown'
        if state.get('moves_today',0)>=2:return 'budget'
        if q['comparison'].get('suggested'):return 'check'
        if state.get('learn_day'):
            return 'slot' if state.get('next_test',0)>now else 'check'
        if len(q['comparison']['profiles'])<2:
            return 'daily' if state.get('next_test',0)>now else 'history'
        return 'gain'

    def control(self,op):
        if op.startswith('radio '):
            _,stamp,snr,busy,gap=op.split()
            self.quality.delivery.radio(int(time.time()),int(stamp),None if snr=='-' else float(snr),int(busy),int(gap))
            return {'ok':True}
        if op.startswith('learn '):
            # One bounded snapshot from the local panel, with no server or device IDs.
            rows=json.loads(op[6:])
            if not isinstance(rows,list) or len(rows)>30:
                raise ValueError()
            samples=[]
            now=int(time.time())
            for profile,t,dl,ul,rtt in rows:
                if (profile not in ('b3','b7','multi') or type(t)!=int or not 0<=now-t<=604800
                        or not all(type(v) in (float,int) and 0<v<1000000 for v in (dl,ul,rtt))):
                    raise ValueError()
                samples.append(dict(profile=profile,t=t,rate=dl,upload=ul,rtt=rtt))
            self.quality.manual=samples
            return {'ok':True}
        if op=='quality':
            now=int(time.time())
            data=self.quality.report(now,clock())
            data['trials']=os.getenv('SQM_TRIALS','off')
            data['hold']=self.band_hold(data,now)
            return dict(data,ok=True,active=self.state.get('mode')=='active',remote=self.remote,
                        call=self.state.get("verified_call"),age=now-self.trace[-1][0] if self.trace else None,enabled=bool(self.degrade))
        if op=='status':pass
        elif op in ('on','off'):
            if not self.master or self.until>clock():raise ValueError('Comando non disponibile')
            temp=setting.with_suffix('.tmp')
            temp.write_text('1' if op=='on' else '0')
            temp.replace(setting)
            self.enabled=op=='on'
            self.stop('waiting' if self.enabled else 'off')
            self.retry=0
        elif op=='pause':
            if self.until>clock():raise ValueError('Prova in corso')
            if not self.index or self.state.get('mode')!='active':
                raise ValueError('SQM non attivo')
            self.stop('bypass')
            self.until=clock()+180
            self.token=secrets.token_hex(16)
        elif self.token and op=='resume '+self.token:
            self.until=0
            self.token=''
            self.wake.set()
        else:raise ValueError('Comando non valido')
        return dict(self.state,down_mode=self.profile,up_mode=self.up,ok=True,enabled=self.enabled,master=bool(self.master),iface=self.dev,
            remaining=max(0,round(self.until-clock())),target=self.policy.target,
            limits=[None if mode in ('full','autorate') else self.policy.bounds[i] for i,mode in enumerate((self.profile,self.up))],trace=list(self.trace) if op=='status' and self.index else [],
            token=self.token if op=='pause' else None)

    async def client(self,reader,writer):
        try:
            op=(await asyncio.wait_for(reader.readline(),1)).decode().strip()
            result=self.control(op)
        except Exception as e:
            result=dict(ok=False,error=str(e)[:100])
        try:
            writer.write(json.dumps(result).encode()+b'\n')
            await writer.drain()
        finally:writer.close()

    async def tick(self):
        now=clock()
        if self.until and self.until<=now:
            self.until=0
            self.token=''
        mode='bypass' if self.until else 'off' if not self.enabled else 'waiting'
        p=link(self.dev)
        session=ipv4(self.dev)
        if not session or self.until or not self.enabled or not p.exists() or not (int((p/'flags').read_text(),16)&1):
            if self.index is not None:self.stop(mode)
            self.state={'mode':mode}
            return
        if now<self.retry:return
        idx=(int((p/'ifindex').read_text()),session)
        if self.index!=idx:
            cleanup(self.dev)
            self.policy=Adaptive()
            self.regulators=[AutoRate(i,self.policy) for i in range(2)]
            self.effective=list(self.policy.rates)
            self.quality.session()
            self.state={}
            self.call=self.remote=None
            if self.up in ('full','autorate'):self.effective[1]=None
            if self.profile in ('full','responsive','autorate'):
                self.effective[0]=None
            attach(self.dev,self.effective)
            self.call_at=0
            self.index=idx
            self.prev=None
            self.trace.clear()
            self.probe_at=self.check_at=0
            log('CAKE attivo su '+self.dev)
        if now>=self.check_at:
            self.state['queues']=stats(self.dev,self.effective[0] is not None)
            if [x['rate'] for x in self.state['queues']]!=self.effective:
                raise RuntimeError('Velocità non applicata')
            self.check_at=now+5
        counters=[int((p/'statistics'/name).read_text()) for name in ('rx_bytes','tx_bytes')]
        loads=[0,0] if not self.prev else [max(0,round(8e-6*(b-a)/max(.01,now-self.prev[0]),2)) for a,b in zip(self.prev[1],counters)]
        self.prev=now,counters
        self.state.update(mode='active',traffic=loads,rates=self.effective)
        rev=self.rev
        if now>=self.call_at:
            observed,self.remote=await asyncio.gather(asyncio.to_thread(call_busy),asyncio.to_thread(interactive))
            if observed is not None:
                self.call=observed
            self.call_at=now+4
            if rev!=self.rev:return
            self.state['call']=self.call
            self.state['verified_call']=observed
            if self.profile=='responsive' and bool(self.call)!=(self.effective[0] is not None):
                self.probe_at=0
        if now<self.probe_at and max(loads)<2:return
        rev=self.rev
        pings=await asyncio.gather(*(asyncio.to_thread(probe,self.dev,h) for h in self.hosts))
        if rev!=self.rev:return
        self.probe_at=now+(self.period if max(loads)>=2 else self.idle)
        before=self.effective
        self.policy.update(loads,pings)
        rates=[max(b[0],round(v*(1-self.margin/100))) if self.call else v
               for b,v in zip(self.policy.bounds,self.policy.rates)]
        # In modalità libera si evita il passaggio su IFB. Nessuna eccezione durante le chiamate.
        shadow=None
        if self.profile=='full':
            shadow=self.regulators[0].update(now,loads,self.policy.excess,self.call or self.remote,self.quality)
            rates[0]=None
            self.policy.rates[0]=self.policy.bounds[0][1]
            self.policy.count[0]=0
            self.policy.history[0].clear()
        # Il controllo dell'upload resta indipendente da chiamate, ritardi e ripristini.
        if self.up=='full':rates[1]=None
        direction=self.quality.observe(int(time.time()),now,loads,pings,self.policy.excess,self.policy,
                                       self.state.get('verified_call'),self.remote,self.degrade,
                                       regulate=self.profile=='responsive')
        if self.profile=='responsive':
            rates[0]=self.quality.limit
            if self.call:
                rates[0]=min(rates[0] or self.policy.bounds[0][2],max(self.policy.bounds[0][0],
                            round(self.policy.bounds[0][1]*(1-self.margin/100))))
        # La modalità autorate parte libera anche in chiamata. Solo un ritardo
        # confermato può ridurre temporaneamente la banda nella direzione carica.
        for i,mode in enumerate((self.profile,self.up)):
            if mode=='autorate':
                rates[i]=self.regulators[i].update(now,loads,self.policy.excess,self.call or self.remote,self.quality)
        for i,rate in enumerate(rates):
            if rate==before[i]:
                continue
            if i==1:
                cake(self.dev,'51',rate,False,True)
            elif rate is None:
                remove_ingress(self.dev)
            elif before[i] is None:
                add_ingress(self.dev,rate)
            else:
                cake(ifb if not i else self.dev,'52' if not i else '51',rate,i==0,True)
            self.check_at=0
        if before!=rates:
            self.state['queues']=stats(self.dev,rates[0] is not None)
        self.effective=rates
        self.trace.append([int(time.time()),*loads,*rates,self.policy.excess,direction,min(pings) if all(pings) else None])
        self.state['down_rebased']=self.profile=='autorate' and self.regulators[0].rebased
        self.state.update(shadow_down=shadow,direction=direction,remote=self.remote,ping=pings,base=self.policy.baseline,delay=self.policy.excess,
                          rates=list(rates),missing=self.policy.misses)

    async def run(self):
        cleanup(self.dev)
        ipc.unlink(missing_ok=True)
        srv=await asyncio.start_unix_server(self.client,path=str(ipc),limit=CONTROL_LIMIT)
        os.chmod(ipc,0o600)
        loop=asyncio.get_running_loop()
        task=asyncio.current_task()
        for sig in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(sig,task.cancel)
        try:
            async with srv:
                while True:
                    begin=clock()
                    self.wake.clear()
                    try:
                        await self.tick()
                    except Exception as e:
                        self.stop('error')
                        self.state['error']=str(e)[:130]
                        log('Ripristino code standard: '+str(e)[:130])
                        self.retry=clock()+20
                        self.wake.clear()
                    beat.touch()
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.wake.wait(),max(.15,self.period-clock()+begin))
        finally:
            cleanup(self.dev)
            ipc.unlink(missing_ok=True)

if __name__=='__main__':
    lock=open('/var/lib/self-healing/sqm.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if '--cleanup' in sys.argv:cleanup(iface())
    else:
        with contextlib.suppress(asyncio.CancelledError):asyncio.run(Manager().run())
