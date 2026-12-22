from __future__ import annotations
import asyncio, os, time

_prev_cpu = None

def _read(path, default=''):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    except Exception:
        return default

def _cpu_temp():
    for base in ('/host-sys/class/thermal','/sys/class/thermal'):
        vals=[]
        try:
            for n in os.listdir(base):
                if not n.startswith('thermal_zone'): continue
                v=_read(f'{base}/{n}/temp')
                if v:
                    try: vals.append(float(v)/1000)
                    except ValueError: pass
            if vals: return round(max(vals),1)
        except Exception: pass
    return None

def _cpu_percent():
    global _prev_cpu
    line=_read('/proc/stat').splitlines()
    if not line or not line[0].startswith('cpu '): return None
    try: vals=[int(x) for x in line[0].split()[1:]]
    except ValueError: return None
    total=sum(vals); idle=(vals[3] if len(vals)>3 else 0)+(vals[4] if len(vals)>4 else 0)
    cur=(total,idle); prev=_prev_cpu; _prev_cpu=cur
    if not prev: return None
    dt=total-prev[0]; di=idle-prev[1]
    if dt<=0: return None
    return round(max(0,min(100,(dt-di)/dt*100)),1)

def _disk(path='/'):
    try:
        st=os.statvfs(path); total=st.f_blocks*st.f_frsize; avail=st.f_bavail*st.f_frsize; used=total-avail
        return total,used,round(used/total*100,1) if total else None
    except Exception: return 0,0,None

def snapshot_sync():
    up=float((_read('/proc/uptime','0').split() or ['0'])[0] or 0)
    load=os.getloadavg(); mem={}
    for line in _read('/proc/meminfo').splitlines():
        if ':' in line:
            k,v=line.split(':',1)
            try: mem[k]=int(v.strip().split()[0])*1024
            except Exception: pass
    total=mem.get('MemTotal',0); avail=mem.get('MemAvailable',0)
    dtotal,dused,dpct=_disk('/')
    cpus=os.cpu_count() or 1
    return {
      'ts':time.time(),'uptime_seconds':up,
      'cpu_percent':_cpu_percent(),'cpu_count':cpus,
      'load1':round(load[0],2),'load5':round(load[1],2),'load15':round(load[2],2),
      'load_percent':round(load[0]/cpus*100,1),
      'memory_total_bytes':total,'memory_used_bytes':max(0,total-avail),
      'memory_percent':round((total-avail)/total*100,1) if total else None,
      'disk_total_bytes':dtotal,'disk_used_bytes':dused,'disk_percent':dpct,
      'temperature_c':_cpu_temp(),'hostname':os.uname().nodename,
    }
async def snapshot(): return await asyncio.to_thread(snapshot_sync)
