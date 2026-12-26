"""Lettura locale di contatori cumulativi. Nessuna sonda o scrittura di rete."""
from pathlib import Path
import time,os

def sample(root=Path('/')):
    net=root/'sys/class/net'/os.getenv('WWAN_INTERFACE','wwan0')
    try:
        index=int((net/'ifindex').read_text())
        mask=int((net/'queues/rx-0/rps_cpus').read_text().strip().replace(',',''),16)
        cpus={}
        for line in (root/'proc/stat').read_text().splitlines():
            name,*fields=line.split()
            if name.startswith('cpu') and name[3:].isdigit():
                a=list(map(int,fields[:8]))
                # guest e guest_nice sono già compresi in user e nice.
                if len(a)!=8 or min(a)<0:raise ValueError()
                cpus[int(name[3:])]=[sum(a),sum(a)-a[3]-a[4],a[6]]
        if not cpus or mask<0:raise ValueError()
        data={k:int((net/'statistics'/('rx_'+k)).read_text()) for k in ('bytes','dropped','errors')}
        if min(data.values())<0 or int((net/'ifindex').read_text())!=index:raise ValueError()
        return dict(ok=True,at=time.monotonic(),index=index,mask=hex(mask),
                    selected=[i for i in sorted(cpus) if mask & (1<<i)],cpu=cpus,**data)
    except (OSError,ValueError):
        return {'ok':False}
