#!/usr/bin/env python3
"""Selective local build. Dry run by default. Never writes .env or Compose."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT/'local/observe'
SAFE = ('modem-ui','self-healing','autoheal')
COMPOSE = ('docker','compose')


def require(condition,reason):
    if not condition:
        raise RuntimeError(reason)


def run(*args,timeout=60):
    return sp.run(args,cwd=ROOT,check=True,timeout=timeout,stdin=sp.DEVNULL,
                  capture_output=True,text=True).stdout.strip()


def plan(config,service,inspect):
    require(service in SAFE,'Unsupported service')
    spec = config['services'][service]
    require(spec.get('scale',1)==1 and spec.get('image') and spec.get('build'),
            'Service disabled or no local build')
    require(spec.get('healthcheck',{}).get('test') and not spec['healthcheck'].get('disable'),
            'A health check is required')
    require(not spec.get('ports'),'Published ports require manual review')
    require(spec['container_name']==inspect['Name'].lstrip('/'),'Unexpected container')
    labels = inspect['Config'].get('Labels') or {}
    require(labels.get('com.docker.compose.service')==service and
            labels.get('com.docker.compose.project')==config['name'],'Different Compose project')
    for vol in spec.get('volumes',[]):
        if vol.get('type')=='bind':
            require(Path(vol['source']).exists(),'Missing bind mount')
    for dev in spec.get('devices',[]):
        require(isinstance(dev,dict) and Path(dev['source']).is_char_device(),'Missing device')
    require(healthy(inspect),'Initial health check failed')
    return spec['image'],inspect['Image']


def healthy(container):
    state = container['State']
    return state.get('Running') and (state.get('Health') or {}).get('Status')=='healthy'


def identity(ref):
    return ref.removeprefix('sha256:')


def check_panel(service,spec):
    if service!='modem-ui':
        return True
    args=spec.get('command') or []
    port=int(args[args.index('--port')+1]) if '--port' in args else 8900
    http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with http.open('http://127.0.0.1:%s/healthz'%port,timeout=3) as reply:
        return json.load(reply).get('ok') is True


def record(service,result):
    path=STATE/'updates.json'
    try:
        log=json.loads(path.read_bytes())['events'][-63:]
    except (OSError,ValueError,TypeError,KeyError):
        log=[]
    log.append(dict(t=int(time.time()),service=service,result=result))
    tmp=STATE/'updates.new'
    tmp.write_text(json.dumps(dict(t=int(time.time()),events=log)))
    tmp.chmod(0o644)
    tmp.replace(path)


def transaction(service,apply,restore):
    try:
        apply()
    except BaseException:
        try:
            restore()
        except BaseException:
            record(service,'rollback_failed')
            raise RuntimeError('Recovery failed. Inspect the saved local image.') from None
        record(service,'rollback')
        raise RuntimeError('New image failed checks. Previous image restored.') from None
    record(service,'verified')


def update(service,engine,execute):
    def config():
        return json.loads(run(*COMPOSE,'config','--format','json'))
    def image(ref):
        return identity(run(engine,'image','inspect','--format','{{.Id}}',ref))
    initial=config()
    spec=initial['services'][service]
    name=spec['container_name']
    def inspect():
        return json.loads(run(engine,'inspect',name))[0]
    old=inspect()
    tag,old_id=plan(initial,service,old)
    require(image(tag)==identity(old_id),'Local tag has moved')
    require(check_panel(service,spec),'Panel not ready')
    # A previous image cannot reverse edits to bind-mounted sources or Compose.
    def verify_hash():
        value=run(*COMPOSE,'config','--hash',service).split()
        require(len(value)==2 and value[0]==service and value[1]==old['Config']['Labels'].get(
            'com.docker.compose.config-hash'),'Compose configuration has changed')
    verify_hash()
    print(service,'preflight OK')
    if not execute:
        return
    backup='localhost/pdm-previous/'+service+':'+str(int(time.time()))
    run(engine,'tag',old_id,backup)
    print('Local backup',backup,flush=True)
    try:
        run(*COMPOSE,'build',service,timeout=1800)
        new=image(tag)
        require(config()==initial and inspect()['Id']==old['Id'],'Concurrent local change')
        verify_hash()
    except BaseException:
        run(engine,'tag',backup,tag)
        raise
    if new==identity(old_id):
        print('Already current')
        return
    def recreate(expected):
        require(config()==initial,'Local configuration changed')
        run(*COMPOSE,'up','-d','--no-deps','--no-build','--pull','never','--force-recreate',service,timeout=150)
        for _ in range(90):
            time.sleep(3)
            try:
                current=inspect()
                if (healthy(current) and identity(current['Image'])==identity(expected)
                        and check_panel(service,spec)):
                    return
            except (OSError,ValueError,sp.SubprocessError):
                continue
        raise RuntimeError('Readiness timed out')
    def restore():
        run(engine,'tag',backup,tag)
        recreate(old_id)
    marker=STATE/'updating'
    marker.write_text(service)
    try:
        transaction(service,lambda:recreate(new),restore)
    finally:
        marker.unlink(missing_ok=True)
    print(service,'verified')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('service',choices=SAFE)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--engine',choices=('docker','podman'),default='docker')
    args=parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'update.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        update(args.service,args.engine,args.apply)


if __name__=='__main__':
    try:
        main()
    except RuntimeError as err:
        sys.exit(str(err))
    except (ValueError,KeyError,IndexError,TypeError,OSError,sp.SubprocessError):
        sys.exit('Check Compose, runtime, local configuration and update lock.')
