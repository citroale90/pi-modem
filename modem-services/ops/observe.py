#!/usr/bin/env python3
"""Unprivileged host reader. No relay, network or container control."""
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


def collect():
    pair=duo()
    now=int(time.time())
    data=dict(t=now,power=power(now),duo=pair,dns=dns())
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
