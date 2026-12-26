"""Client locale per il solo contatore PDSCH. Nessun input del browser diventa un comando."""
import contextlib
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import time
import urllib.request

BINARY=Path(__file__).with_name('layers-arm')
DIGEST='3399e52bc61630e9710c6bc884cc94e4a2148c3d300406672070e3595e32d228'

def idle():
    # L'API esistente non include la rubrica. Non conservare né registrare la risposta.
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            'http://127.0.0.1:5000/api/status?book=omit',timeout=1.2) as reply:
        t=json.load(reply)
    return (t['ready'] is True and t['call'] is None and abs(time.time()-t['updated'])<12
            and (t.get('ring_test') or {}).get('state')!='playing')

def exact(s,n):
    out=b''
    while len(out)<n:
        part=s.recv(n-len(out))
        if not part:raise OSError('EOF')
        out+=part
    return out

@contextlib.contextmanager
def channel(command):
    # Usa solo il server USB già avviato dalla telefonia. Nessun avvio, kill o cambio porta.
    with socket.create_connection(('127.0.0.1',15039),timeout=2.5) as s:
        for msg in (b'host:transport-usb',command.encode('ascii')):
            s.sendall(('%04x'%len(msg)).encode()+msg)
            if exact(s,4)!=b'OKAY':raise OSError('ADB')
        yield s

def run(cmd):
    with channel('shell:'+cmd) as s:
        with s.makefile('rb') as f:
            data=f.read(4096)
    if len(data)>=4096:raise OSError('output')
    return data.decode('ascii').replace('\r','').strip()

def push(path,blob):
    def packet(code,b):
        return code+struct.pack('<I',len(b))+b
    with channel('sync:') as s:
        s.sendall(packet(b'SEND',(path+',33216').encode()))
        for pos in range(0,len(blob),16384):
            s.sendall(packet(b'DATA',blob[pos:pos+16384]))
        s.sendall(b'DONE'+struct.pack('<I',int(time.time())))
        if exact(s,8)!=b'OKAY'+bytes(4):raise OSError('copy')

def free():
    text=run('for n in 1 2 3 4; do dd if=/sys/kernel/debug/diag/dci_stats bs=65536 count=1 2>/dev/null |grep "^number of clients:" && break; done; echo; cat /sys/kernel/debug/diag/status |grep -E "^(Logging Mode|MD session mode|HDLC Disabled|MD session mask):"')
    keys=['number of clients','Logging Mode','MD session mode','HDLC Disabled','MD session mask']
    return all(key+': 0' in text.splitlines() for key in keys)

@contextlib.contextmanager
def stage():
    if run('uname -m && cat /sys/devices/soc0/machine').split()!=['armv7l','SDXPRAIRIE']:
        raise OSError('unrecognized modem')
    blob=BINARY.read_bytes()
    if hashlib.sha256(blob).hexdigest()!=DIGEST:raise OSError('helper')
    path=run('mktemp -d /tmp/pi-layers-XXXXXXXX')
    if not re.fullmatch('/tmp/pi-layers-[A-Za-z0-9]{8}',path):raise OSError('temporary directory')
    target=path+'/layers'
    try:
        push(target,blob)
        if run('chmod 700 '+target+' && sha256sum '+target).split()!=[DIGEST,target]:
            raise OSError('digest')
        yield path
    finally:
        run('rm -f '+target+' '+path+'/stop '+path+'/lease; rmdir '+path)

def stop(path):
    if re.fullmatch('/tmp/pi-layers-[A-Za-z0-9]{8}',path):
        run('touch '+path+'/stop')

def renew(path):
    if not re.fullmatch('/tmp/pi-layers-[A-Za-z0-9]{8}',path):raise ValueError()
    if run('touch '+path+'/lease && echo ok')!='ok':raise OSError('lease')

def stream(path):
    # Scadenza autonoma sul modulo anche se il client o il pannello si disconnettono.
    cmd='cd '+path+' && (trap "rm -f ./layers ./stop ./lease; rmdir '+path+'" EXIT; nice -n 12 ./layers live)'
    with channel('shell:'+cmd) as s:
        s.settimeout(4)
        with s.makefile('rb') as f:
            while True:
                line=f.readline(256)
                if not line:break
                yield line.decode('ascii',errors='ignore').strip()
