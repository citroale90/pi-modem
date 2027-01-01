"""Lettura locale di contatori cumulativi. Nessuna sonda o scrittura di rete."""
from pathlib import Path
import time,os

def usb_irq(root, net):
    # Multiple MSI vectors can be allocated. Show only a single active xHCI IRQ.
    try:
        pci=next(p for p in (net/'device').resolve(strict=True).parents if (p/'msi_irqs').is_dir())
        if (pci/'class').read_text().strip()!='0x0c0330':
            return {}
        irq,=(p.name for p in (pci/'msi_irqs').iterdir() if p.name.isdigit()
              and (root/'sys/kernel/irq'/p.name/'actions').read_text().strip()=='xhci_hcd')
        cpu=int((root/'proc/irq'/irq/'effective_affinity_list').read_text())
        return {'irq':int(irq),'irq_cpu':cpu} if cpu>=0 else {}
    except (OSError,ValueError,RuntimeError,StopIteration):
        return {}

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
        irq=usb_irq(root,net)
        if min(data.values())<0 or int((net/'ifindex').read_text())!=index:raise ValueError()
        return dict(ok=True,at=time.monotonic(),index=index,mask=hex(mask),
                    selected=[i for i in sorted(cpus) if mask & (1<<i)],cpu=cpus,**data,**irq)
    except (OSError,ValueError):
        return {'ok':False}
