#!/usr/bin/env python3
"""Unprivileged host reader. No relay, network or container control."""
from datetime import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
FOLDER=HERE/'local'/'observe'
RUN=Path('/run/pi-power-watch/local.json')


def number(v,lo,hi):
    return v if type(v) in (float,int) and lo<=v<=hi else None


def read(path):
    try:
        with path.open('rb') as f:
            j=json.loads(f.read(8192))
        return j if isinstance(j,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}


def power(now):
    d=read(RUN)
    if not number(d.get('t'),now-15,now+2):
        d={}
    pd=Path('/proc/device-tree/chosen/power')
    def prop(name):
        try:
            v=(pd/name).read_bytes()
            if len(v)==4:return int.from_bytes(v,'big')
        except OSError:pass
    freq=[]
    for i in range(4):
        try:
            path=Path(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq')
            freq.append(int(path.read_text())//1000)
        except (ValueError,OSError):freq.append(None)
    flags=number(d.get('flags'),0,2**32-1)
    if flags is None:
        try:
            raw=subprocess.check_output(['vcgencmd','get_throttled'],timeout=2,stderr=subprocess.DEVNULL,text=True)
            flags=int(raw.strip().split('=')[1],0)
        except (OSError,ValueError,IndexError,subprocess.SubprocessError):pass
    temp=d.get('temp')
    if temp is None:
        try:temp=round(int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000,1)
        except (ValueError,OSError):pass
    return dict(current=prop('max_current'),reset=prop('power_reset'),usb=prop('usb_over_current_detected'),
                flags=flags,temp=number(temp,-40,150),volts=number(d.get('vmin',d.get('v')),0,7),
                cores=freq,uptime=int(time.clock_gettime(time.CLOCK_BOOTTIME)))


def duo():
    cfg=HERE/'local'/'duo'
    if not (cfg/'config').is_file():return {}
    try:
        # The local SSH config defines a dedicated identity and pinned host.
        raw=subprocess.check_output(['ssh','-T','-F',str(cfg/'config'),'-o','BatchMode=yes',
                  '-o','StrictHostKeyChecking=yes','-o','ClearAllForwardings=yes','-o','ConnectTimeout=3',
                  'witness','status'],stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=6)
        d=json.loads(raw)
        if type(d) is not dict or number(d.get('at'),time.time()-65,time.time()+4) is None:return {}
        if any(not isinstance(d.get(k),str) or not re.fullmatch('[a-z_]{2,22}',d[k]) for k in ('modem','router')):return {}
        return dict(modem=d['modem'],router=d['router'],locked=d.get('locked') is True,age=max(0,int(time.time()-d['at'])))
    except (OSError,ValueError,subprocess.SubprocessError):return {}


def dns():
    # Keep both the name and expected address on the host.
    try:
        from ipaddress import IPv4Address
        host,addr=(HERE/'local/panel-dns').read_text().split()
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{1,251}',host):
            return None
        addr=str(IPv4Address(addr))
        r=subprocess.run(['getent','ahostsv4',host],capture_output=True,timeout=3,text=True)
        return r.returncode==0 and {x.split()[0] for x in r.stdout.splitlines() if x.strip()}=={addr}
    except (OSError,ValueError,subprocess.SubprocessError):
        return None


_export = None


def export_phase(receipt, now):
    """Emit only known phases and durations, never raw receipt values."""
    global _export
    state = receipt.get('state')
    if state not in ('running', 'preparing', 'success', 'failed'):
        return
    phase = receipt.get('phase') if state == 'running' else state
    if phase not in ('preparing','databases','files','checksums','transfer','success','failed'):
        phase = 'running'
    terminal = state in ('success', 'failed')

    def stamp(key):
        try:
            dt = datetime.fromisoformat(str(receipt.get(key)).replace('Z','+00:00'))
            value = int(dt.timestamp()) if dt.tzinfo else 0
            return value if now-86400 <= value <= now+5 else None
        except (ValueError,TypeError,OSError,OverflowError):
            return None

    start = stamp('started_at')
    if not terminal and start is None:
        return
    if _export and not terminal and _export[0] != start:
        _export = None
    if _export and _export[1] == phase:
        return
    when = stamp('completed_at' if terminal else 'phase_at') or now
    if _export and (start is None or start == _export[0]) and when >= _export[2]:
        print('export', _export[1], 'seconds', when-_export[2], 'next', phase, flush=True)
    if terminal:
        _export = None
    else:
        _export = (start, phase, start if phase == 'preparing' else when)


_previous = None
_scan = {}


def resources(now, proc=Path('/proc'), sysblock=Path('/sys/block')):
    """MiB and differences since the previous successful host observation."""
    global _previous
    out={}
    try:
        mem={k:int(v) for k,v in re.findall(r'^(MemAvailable|SwapTotal|SwapFree):\s+(\d+)',(proc/'meminfo').read_text(),re.M)}
        out['available']=mem['MemAvailable']//1024
        out['swap_total']=mem['SwapTotal']//1024
        out['swap_used']=(mem['SwapTotal']-mem['SwapFree'])//1024
        vm={k:int(v) for k,v in re.findall(r'^(pswpin|pswpout|oom_kill) (\d+)',(proc/'vmstat').read_text(),re.M)}
        total=vm['pswpin']+vm['pswpout']
        if 'oom_kill' in vm:
            out['oom']=vm['oom_kill']
        if _previous is not None and total>=_previous:
            out['swap_io']=round((total-_previous)*os.sysconf('SC_PAGE_SIZE')/1048576,2)
        _previous=total
    except (OSError,ValueError,KeyError):
        pass
    try:
        stats=list(sysblock.glob('zram*/mm_stat'))
        if stats:
            out['zram']=sum(int(p.read_text().split()[2]) for p in stats)//1048576
    except (OSError,ValueError,IndexError):
        pass
    try:
        out['psi']=float((proc/'pressure/memory').read_text().split('some avg10=')[1].split()[0])
    except (OSError,ValueError,IndexError):
        pass
    receipt=os.getenv('PDM_EXPORT_STATUS')
    if receipt:
        export_phase(read(Path(receipt)), now)
    path=os.getenv('PDM_EXPORT_MARKER')
    if path:
        try:
            t=int(Path(path).read_text())
            if 0<t<=now+5:
                out['export']=t
        except (OSError,ValueError):
            pass
    scan=read(Path(os.getenv('PDM_SCAN_STATUS',HERE/'local/antivirus/results/status.json')))
    start=number(scan.get('attempt'),1,now+5)
    if start and scan.get('result')=='running' and now-start<=11*3600:
        if _scan.get('at')!=start:
            _scan.clear()
            _scan.update(at=start,base=out.get('oom'))
        for key,label,fn in [('available','scan_min',min),('swap_io','scan_io',max),('psi','scan_psi',max)]:
            if key in out:
                _scan[label]=fn(out[key],_scan.get(label,out[key]))
        if _scan['base'] is not None and 'oom' in out:
            _scan['scan_oom']=max(0,out['oom']-_scan['base'])
        _scan['scan_seconds']=now-start
    if start and _scan.get('at')==start:
        out.update((k,v) for k,v in _scan.items() if k.startswith('scan_'))
    return out


def collect():
    pair=duo()
    now=int(time.time())
    data=dict(t=now,power=power(now),duo=pair,dns=dns(),resources=resources(now))
    FOLDER.mkdir(mode=0o755,parents=True,exist_ok=True)
    tmp=FOLDER/'host.new'
    tmp.write_text(json.dumps(data,allow_nan=False))
    tmp.chmod(0o644)
    tmp.replace(FOLDER/'host.json')


if __name__=='__main__':
    while True:
        collect()
        if '--once' in sys.argv:break
        time.sleep(30)
