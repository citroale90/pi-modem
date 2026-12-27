"""Opt-in tuning for a dedicated RTL8156 LAN bridge. No changes to the WAN."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys

NET = Path('/sys/class/net')
TARGET = (8192, 8192)
DEFAULT = (16354, 16354)
DEVICES = ('br0', 'eth1')
SPEC = ('dev', 'br0', 'root', 'handle', '7811:')


def compatible():
    usb = (NET / 'eth1/device/uevent').read_text().splitlines()
    return ('DRIVER=r8152' in usb and any(s.startswith('PRODUCT=bda/8156/') for s in usb)
            and [p.name for p in (NET / 'br0/brif').iterdir()] == ['eth1'])


def sizes(dev):
    link = json.loads(sp.check_output(['ip', '-d', '-j', 'link', 'show', 'dev', dev], timeout=3))[0]
    return link['gso_max_size'], link['gso_ipv4_max_size']


def apply(dev, pair):
    sp.run(['ip', 'link', 'set', 'dev', dev, 'gso_max_size', str(pair[0]),
            'gso_ipv4_max_size', str(pair[1])], check=True, timeout=3)


def root(dev):
    rows = json.loads(sp.check_output(['tc', '-j', 'qdisc', 'show', 'dev', dev], timeout=3))
    return next((row for row in rows if row.get('root')), {})


def ours(q):
    return q.get('handle') == '7811:' and q.get('kind') == 'fq'


def enable(lan, wan):
    # Never assume that the WAN is distinct just because the LAN is a bridge.
    if lan != 'br0' or wan in DEVICES or not compatible():
        return
    old = {dev: sizes(dev) for dev in DEVICES}
    if any(v not in (DEFAULT, TARGET) for v in old.values()):
        return
    changed = []
    try:
        for dev in DEVICES:
            if old[dev] != TARGET:
                changed.append(dev)
                apply(dev, TARGET)
        if not compatible() or any(sizes(dev) != TARGET for dev in DEVICES):
            raise RuntimeError('GSO verification failed')
    except Exception:
        for dev in reversed(changed):
            try:
                if compatible() and all(v in (DEFAULT[i], TARGET[i]) for i,v in enumerate(sizes(dev))):
                    apply(dev, old[dev])
            except Exception:
                print('Check GSO rollback on', dev, file=sys.stderr)
        raise
    # Keep fq strictly on the validated 6.18 RT setup. Never replace a queue.
    kernel = os.uname()
    if not kernel.release.startswith('6.18.') or 'PREEMPT_RT' not in kernel.version.split():
        return
    if root('br0').get('kind') != 'noqueue' or root('eth1').get('kind') != 'fq_codel':
        return
    sp.run(['tc', 'qdisc', 'add', *SPEC, 'fq', 'flow_limit', '1000'], timeout=3, check=True)
    try:
        q = root('br0')
        if not ours(q) or q.get('options', {}).get('flow_limit') != 1000:
            raise RuntimeError('fq verification failed')
    except Exception:
        if ours(root('br0')):
            sp.run(['tc', 'qdisc', 'del', *SPEC], timeout=3, check=True)
        raise
