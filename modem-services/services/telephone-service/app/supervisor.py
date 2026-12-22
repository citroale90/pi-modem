"""One Compose service; hardware worker privileged, HTTP worker unprivileged."""
import os
import signal
import subprocess
import time
import sys
from pathlib import Path

stop=False
def halt(*_):
    global stop
    stop=True

def unprivileged():
    os.setgroups([1000]);os.setgid(1000);os.setuid(1000)

for signum in (signal.SIGTERM,signal.SIGINT):
    signal.signal(signum,halt)
Path('/run/telephone-service').mkdir(mode=0o750,exist_ok=True)
os.chown('/run/telephone-service',0,1000)
Path('/run/telephone-service/media').mkdir(mode=0o2750,exist_ok=True)
os.chown('/run/telephone-service/media',0,0)
os.chmod('/run/telephone-service/media',0o2750)
os.chown('/run/telephone-service/media',1000,0)
os.umask(0o077)
children={}
backoff={name:1 for name in ('native','web','media')}
started={}
restart_after={name:0 for name in ('native','web','media')}
def cleanup_group(child):
    try:os.killpg(child.pid,signal.SIGTERM)
    except ProcessLookupError:pass
try:
    while not stop:
        for name in ('native','web','media'):
            child=children.get(name)
            if child is None or child.poll() is not None:
                if child is not None:
                    print(name+' process stopped; recovering',flush=True)
                    cleanup_group(child)
                    del children[name]
                    if time.monotonic()-started[name]<30:
                        backoff[name]=min(30,backoff[name]*2)
                    else:
                        backoff[name]=1
                    restart_after[name]=time.monotonic()+backoff[name]
                if time.monotonic()<restart_after[name]:continue
                children[name]=subprocess.Popen([sys.executable,'-u','/app/app/'+name+'.py'],
                                               preexec_fn=unprivileged if name!='native' else None,start_new_session=True)
                started[name]=time.monotonic()
        time.sleep(.5)
finally:
    for child in children.values():
        if child.poll() is None:
            child.terminate()
    until=time.monotonic()+20
    for child in children.values():
        try:
            child.wait(timeout=max(.1,until-time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill();child.wait()
        cleanup_group(child)
