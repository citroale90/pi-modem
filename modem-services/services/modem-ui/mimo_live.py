"""Shared visibility-bound receiver. Never schedule a transfer or change the RF configuration."""
import asyncio
import json
import re
import threading
import time
from pathlib import Path
import monitor
import mimo_device as dev

WINDOW=Path('/app/data/diagnostic-windows.json')

def reserved(now):
    if not WINDOW.is_file():return False
    try:
        cfg=json.loads(WINDOW.read_text())
        if now>int(cfg['end'])+120:return False
        return any(-120<=now-(int(cfg['start'])+int(v))<=1600 for v in cfg['offsets'])
    except (OSError,ValueError,TypeError,KeyError):return True

def record(line):
    position,channel,blocks,rx=json.loads(line)
    if not (type(position)==int and 10<=position<=2147483647 and type(channel)==int and
            (channel==0 or 620000<=channel<=653333)):raise ValueError()
    for a in (blocks,rx):
        if not isinstance(a,list) or len(a)!=4 or not all(type(v)==int and 0<=v<=100000 for v in a):raise ValueError()
    if sum(blocks)>sum(rx)+100 or (any(blocks) and not channel):raise ValueError()
    return dict(blocks=blocks,rx=rx,channel=channel,ts=time.time())

def branches(text):
    values=[None]*4
    for i,chunk in re.findall(r"(?ms)^RX Chain ([0-3]):(.*?)(?=^RX Chain |^TX:|\Z)",text):
        match=re.search(r"RSRP:\s*'(-?[\d.]+) dBm'",chunk)
        if "Radio tuned: 'yes'" in chunk and match and -160<float(match[1])<-25:
            values[int(i)]=float(match[1])
    return values

class Live:
    def __init__(self):
        self.lock=asyncio.Lock()
        self.ca=[]
        self.checked=0
        self.due=0
        self.mode='idle'
        self.viewers={}
        self.cool=0
        self.sample=None
        self.total=[0]*4
        self.task=None
        self.stop=threading.Event()
        self.target=None
        self.reason=None
        self.rx_at=0
        self.rx=[]
        self.band_cache=(0,None)
        self.identity=None

    def publish(self,s):
        self.sample=s
        self.total=[a+b for a,b in zip(self.total,s['blocks'])]

    def collect(self,loop):
        outcome='unavailable'
        if not dev.idle():return 'phone'
        if not dev.free():return 'busy'
        with dev.stage() as path:
            if self.stop.is_set() or reserved(time.time()):return 'cancelled'
            if not dev.idle():return 'phone'
            if not dev.free():return 'busy'
            self.target=path
            try:
                for line in dev.stream(path):
                    if line=='LAYER_READY':
                        self.mode='live'
                    elif line=='LAYER_LIMIT':outcome='limit'
                    elif line=='LAYER_UNKNOWN':outcome='unsupported'
                    elif line.startswith('LIVE ') and outcome!='unsupported':
                        s=record(line[5:])
                        loop.call_soon_threadsafe(self.publish,s)
                    elif line.startswith('FINISH '):
                        stats=json.loads(line[7:])
                        if stats[:3]!=[1001]*3:return 'unavailable'
                        if outcome not in ('unsupported','limit'):outcome='finished'
            finally:self.target=None
        if not dev.free():return 'busy'
        return outcome

    async def session(self):
        loop=asyncio.get_running_loop()
        worker=asyncio.create_task(asyncio.to_thread(self.collect,loop))
        result='unavailable'
        renew_at=time.monotonic()+4
        try:
            while not worker.done():
                await asyncio.wait({worker},timeout=.6)
                if worker.done():break
                if reserved(time.time()):self.reason='reserved'
                elif not self.watched():self.reason='hidden'
                elif not self.stop.is_set():
                    try:
                        if not await asyncio.to_thread(dev.idle):self.reason='phone'
                    except Exception:self.reason='phone'
                if self.reason:self.stop.set()
                if not self.stop.is_set() and self.mode=='live' and self.target and time.monotonic()>=renew_at:
                    await asyncio.to_thread(dev.renew,self.target)
                    renew_at=time.monotonic()+4
                if self.stop.is_set() and self.target:
                    self.mode='stopping'
                    await asyncio.to_thread(dev.stop,self.target)
                    break
            result=await worker
        except Exception:
            self.stop.set()
            if self.target:
                try:await asyncio.to_thread(dev.stop,self.target)
                except Exception:pass
            if not worker.done():
                try:await worker
                except Exception:pass
        finally:
            self.mode=self.reason or result
            delay={'hidden':1,'phone':3,'limit':60,'unsupported':300,'unavailable':30}.get(self.mode,8)
            self.cool=time.monotonic()+delay

    def active(self):
        return self.task is not None and not self.task.done()

    def watched(self):
        t=time.monotonic()
        self.viewers={k:v for k,v in self.viewers.items() if v>t}
        return bool(self.viewers)

    def halt(self,reason):
        if self.active():
            self.reason=reason
            self.stop.set()

    def control(self,op,key='legacy'):
        t=time.monotonic()
        self.watched()
        if op=='stop':
            self.viewers.clear()
            self.halt('stopped')
        elif op=='leave':
            self.viewers.pop(key,None)
            if not self.viewers:self.halt('hidden')
        elif op in ('watch','start'):
            if key not in self.viewers and len(self.viewers)>=32:return self.info()
            self.viewers[key]=t+6
            if not self.active() and t>=self.cool and not reserved(time.time()):
                self.mode='starting'
                self.reason=None
                self.sample=None
                self.total=[0]*4
                self.stop.clear()
                self.task=asyncio.create_task(self.session())
        return self.info()

    def info(self):
        t=time.monotonic()
        return dict(mode='reserved' if reserved(time.time()) else self.mode,active=self.active(),
                    cooldown=max(0,round(self.cool-t)),
                    sample=self.sample,total=self.total,now=time.time())

    async def passive_rx(self,snap):
        # Share QMI and its cache with the live view. No new diagnostic session.
        st=snap.get('status') or {}
        now=time.time()
        identity=monitor.mobile.radio_target(snap)
        port=st.get('primary_port') or ''
        if (st.get('state')!='connected' or not monitor.mobile.port_available(identity)
                or snap.get('action') or (snap.get('monitor') or {}).get('call_busy') is not False
                or not 0<=now-(snap.get('ts') or 0)<15 or reserved(now)
                or not re.fullmatch('cdc-wdm[0-9]{1,4}',port)):
            return None
        if identity==self.identity and 0<=now-self.rx_at<3:
            return self.rx
        if self.lock.locked():
            return None
        async with self.lock:
            data=branches(await monitor.read('qmicli','-p','-d','/dev/'+port,'--nas-get-tx-rx-info=5gnr'))
            if not monitor.mobile.port_available(identity) or time.time()-now>6:
                return None
            if identity==self.identity:
                self.rx,self.rx_at=data,time.time()
            return data

    async def current(self,snap,base,viewer=None,blocked=False):
        st=snap.get('status') or {}
        port=st.get('primary_port') or ''
        now=time.time()
        identity=monitor.mobile.radio_target(snap)
        usable=monitor.mobile.port_available(identity)
        if not usable or identity!=self.identity:
            if self.identity is not None:self.halt('cancelled')
            self.sample=None;self.total=[0]*4
            self.identity=identity if usable else None
            self.rx=[];self.ca=[];self.checked=self.rx_at=self.due=0
            self.band_cache=(0,None)
        safe=(st.get('state')=='connected' and usable
              and not snap.get('action') and (snap.get('monitor') or {}).get('call_busy') is False
              and abs(now-(snap.get('ts') or 0))<15 and not reserved(now))
        if viewer is not None:
            if safe and not blocked:self.control('watch',viewer)
            else:
                self.halt('reserved' if reserved(now) else 'phone' if (snap.get('monitor') or {}).get('call_busy') else 'cancelled')
        if safe and not blocked and time.monotonic()>=self.due and not self.lock.locked():
            async with self.lock:
                self.due=time.monotonic()+.92
                try:
                    raw=await monitor.read('qmicli','-p','-d','/dev/'+port,'--nas-get-lte-cphy-ca-info')
                    self.ca=monitor.bands(raw)
                    self.checked=time.time()
                    if self.rx_at+2.6<now:
                        self.rx=branches(await monitor.read('qmicli','-p','-d','/dev/'+port,'--nas-get-tx-rx-info=5gnr'))
                        self.rx_at=time.time()
                    if self.band_cache[0]<now:
                        self.band_cache=(now+60,None)
                        pref=await monitor.read('qmicli','-p','-d','/dev/'+port,'--nas-get-system-selection-preference')
                        match=re.search(r"NR5G NSA band preference:\s*'(\d+)'",pref)
                        if match:self.band_cache=(now+60,'n'+match[1])
                except (OSError,ValueError,asyncio.TimeoutError):pass
        if usable and (identity!=self.identity or not monitor.mobile.port_available(identity)):
            self.rx=[];self.ca=[];self.checked=self.rx_at=self.due=0
            self.band_cache=(0,None)
            usable=False
        ca,stamp=self.ca,self.checked
        if usable and base.target==identity and base.checked>stamp:ca,stamp=base.ca,base.checked
        if not usable or st.get('state')!='connected' or abs(time.time()-stamp)>35:ca,stamp=[],0
        nr=(snap.get('cell') or {}).get('nr5g') or {}
        radio=snap.get('radio') or {}
        if radio.get('stale') or abs(time.time()-(radio.get('updated_at') or 0))>35:nr={}
        arf=nr.get('arfcn')
        label=nr.get('band')
        if not label and arf and 620000<=arf<=653333 and self.band_cache[1]=='n78' and self.band_cache[0]>now:label='n78'
        point=snap.get('point') or {}
        fresh=usable and self.identity==identity and abs(time.time()-(snap.get('ts') or 0))<15 and st.get('state')=='connected'
        rx=self.rx if fresh and time.time()-self.rx_at<=6 else []
        return dict(self.info(),bands=ca,checked=stamp,nr=label if fresh else None,
                    arfcn=arf if fresh else None,rx=rx,snr=point.get('nr_snr') if fresh else None,
                    limited=not bool(safe))
