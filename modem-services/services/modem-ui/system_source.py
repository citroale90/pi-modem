"""Snapshot rete host; solo lettura e senza probe Internet bloccanti."""
from __future__ import annotations
import asyncio, json, os, time
CMD_TIMEOUT=3

async def _run(*args:str)->str:
    try:
        p=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
            env={'LC_ALL':'C','PATH':'/usr/bin:/bin:/usr/sbin:/sbin'})
        out,_=await asyncio.wait_for(p.communicate(),CMD_TIMEOUT)
        return out.decode(errors='replace') if p.returncode==0 else ''
    except Exception:
        return ''

def _counter(name,kind):
    try:
        with open(f'/sys/class/net/{name}/statistics/{kind}') as f:return int(f.read().strip())
    except Exception:return None

def _dns_servers():
    out=[]
    try:
        for line in open('/etc/resolv.conf',encoding='utf-8',errors='replace'):
            if line.strip().startswith('nameserver '): out.append(line.split()[1])
    except Exception: pass
    return out

async def get_network_summary()->dict:
    wanted=[x.strip() for x in os.environ.get('NETWORK_INTERFACES','wwan0,eth1,br0').split(',') if x.strip()]
    raw, routes = await asyncio.gather(_run('ip','-j','address','show'), _run('ip','-j','route','show','default'))
    if not raw:return {'interfaces':[],'error':'iproute2 non disponibile o comando fallito','ts':time.time()}
    try:data=json.loads(raw)
    except Exception:return {'interfaces':[],'error':'output ip non valido','ts':time.time()}
    try:rdata=json.loads(routes) if routes else []
    except Exception:rdata=[]
    default=rdata[0] if rdata else {}
    by_name={x.get('ifname'):x for x in data}; interfaces=[]
    for name in wanted:
        item=by_name.get(name)
        if not item:
            interfaces.append({'name':name,'present':False});continue
        addrs=[]
        for a in item.get('addr_info') or []:
            if a.get('family') in {'inet','inet6'}:
                addrs.append({'family':a.get('family'),'address':a.get('local'),'prefixlen':a.get('prefixlen'),'scope':a.get('scope')})
        interfaces.append({'name':name,'present':True,'state':item.get('operstate'),'mtu':item.get('mtu'),'addresses':addrs,
          'rx_bytes':_counter(name,'rx_bytes'),'tx_bytes':_counter(name,'tx_bytes'),'rx_packets':_counter(name,'rx_packets'),'tx_packets':_counter(name,'tx_packets'),
          'rx_errors':_counter(name,'rx_errors'),'tx_errors':_counter(name,'tx_errors'),'rx_dropped':_counter(name,'rx_dropped'),'tx_dropped':_counter(name,'tx_dropped')})
    return {'interfaces':interfaces,'default_route':{'dev':default.get('dev'),'gateway':default.get('gateway'),'metric':default.get('metric'),'protocol':default.get('protocol')},
      'dns':_dns_servers(),'error':None,'ts':time.time()}
