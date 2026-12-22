"""Sorgente ModemManager resiliente via mmcli JSON.

Nessun accesso diretto alle ttyUSB: ModemManager resta proprietario del modem.
"""
import asyncio, json, logging, re, math
log=logging.getLogger('modem.mmcli')
MMCLI_TIMEOUT=10
class MmcliError(Exception): pass

def _num(v):
    if v is None or v == '--': return None
    if isinstance(v, dict): v=v.get('value')
    try:
        n = float(str(v).replace(',','.'))
        return n if math.isfinite(n) else None
    except (ValueError,TypeError): return None

def _first(d,*keys,default=None):
    for k in keys:
        if isinstance(d,dict) and k in d and d[k] not in (None,''): return d[k]
    return default

def _list(v):
    if v is None: return []
    if isinstance(v,list): return v
    if isinstance(v,str): return [x.strip() for x in v.split(',') if x.strip()]
    return [v]

async def _proc(args,json_out=True,timeout=MMCLI_TIMEOUT):
    cmd=['mmcli',*args]
    if json_out: cmd.append('--output-json')
    try:
        p=await asyncio.create_subprocess_exec(*cmd,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
            env={'LC_ALL':'C','LANG':'C','PATH':'/usr/bin:/bin:/usr/sbin:/sbin'})
    except OSError as e: raise MmcliError(f'impossibile avviare mmcli: {e}') from e
    try: out,err=await asyncio.wait_for(p.communicate(),timeout)
    except asyncio.TimeoutError:
        p.kill(); await p.communicate(); raise MmcliError(f"mmcli {' '.join(args)}: timeout {timeout}s")
    if p.returncode!=0: raise MmcliError(f"mmcli {' '.join(args)}: {err.decode(errors='replace').strip()}")
    if not json_out: return out.decode(errors='replace')
    try: return json.loads(out.decode())
    except json.JSONDecodeError as e: raise MmcliError(f"mmcli {' '.join(args)}: JSON non valido: {e}")

async def _run(args): return await _proc(args,True)
async def _run_plain(args,timeout=60): return await _proc(args,False,timeout)

async def discover_modem():
    try: data=await _run(['-L'])
    except MmcliError: return None
    mods=data.get('modem-list') or data.get('modems') or []
    return mods[0] if mods else None

async def get_status(path):
    data=await _run(['-m',path]); m=data.get('modem') or {}
    gen=m.get('generic') or {}; g3=m.get('3gpp') or {}; eps=(g3.get('eps') or {})
    ib=eps.get('initial-bearer') or {}; settings=ib.get('settings') or {}
    hw=m.get('hardware') or {}
    # mmcli versioni diverse collocano molti campi hardware in generic.
    ports=_list(_first(gen,'ports',default=[]))
    status={
      'state':_first(gen,'state'), 'failed_reason':_first(gen,'state-failed-reason'),
      'operator':_first(g3,'operator-name'), 'operator_code':_first(g3,'operator-code'),
      'registration':_first(g3,'registration-state'), 'packet_service':_first(g3,'packet-service-state'),
      'access_tech':_list(_first(gen,'access-technologies','access-technology',default=[])),
      'signal_quality':_num(_first(gen,'signal-quality')), 'modes':_first(gen,'current-modes'),
      'supported_modes':_first(gen,'supported-modes'), 'bands':_first(gen,'current-bands'),
      'supported_bands':_first(gen,'supported-bands'), 'apn':_first(settings,'apn'),
      'power':_first(gen,'power-state'), 'modem_path':path,
      'manufacturer':_first(gen,'manufacturer',default=_first(hw,'manufacturer')),
      'model':_first(gen,'model',default=_first(hw,'model')),
      'revision':_first(gen,'revision',default=_first(hw,'revision')),
      'equipment_id':_first(gen,'equipment-identifier',default=_first(hw,'equipment-identifier')),
      'device_id':_first(gen,'device-identifier'), 'primary_port':_first(gen,'primary-port'),
      'ports':ports, 'plugin':_first(gen,'plugin'), 'drivers':_list(_first(gen,'drivers',default=[])),
      'unlock_required':_first(gen,'unlock-required'),
      'sim_path':_first((m.get('sim') or {}),'path','primary-sim-path'),
      'bearers':_list(_first(gen,'bearers',default=m.get('bearers') or [])),
    }
    raw_model=status['model']
    status['model_raw']=raw_model
    status['model']=None if str(raw_model or '').strip().lower() in {'','0','--','unknown','n/a'} else raw_model
    status['model_note']='Il firmware restituisce 0 come modello' if str(raw_model).strip()=='0' else None
    chipset=re.search(r'(?<![A-Za-z0-9])SDX[0-9]+(?=[^A-Za-z0-9]|$)',str(status.get('revision') or ''),re.I)
    status['chipset']=chipset.group(0).upper() if chipset else None
    return status

async def get_signal(path):
    data=await _run(['-m',path,'--signal-get']); sig=(data.get('modem') or {}).get('signal') or {}
    def metrics(*keys):
        result = {}
        for metric in ('rsrp','rsrq','rssi','snr'):
            fields=('snr','sinr') if metric=='snr' else (metric,)
            candidates=(_num((sig.get(key) or {}).get(f)) for key in keys for f in fields)
            result[metric]=next((v for v in candidates if v is not None), None)
        return result
    return {'lte':metrics('lte'), 'nr5g':metrics('5g','nr5g','5gnr','nr'),
            'refresh_rate':_num((sig.get('refresh') or {}).get('rate') if isinstance(sig.get('refresh'),dict) else sig.get('refresh-rate'))}

async def setup_signal_polling(path,rate_s=5):
    await _run_plain(['-m',path,f'--signal-setup={rate_s}'])

async def action_reconnect(path,apn,ip_type='ipv4'):
    try: await _run_plain(['-m',path,'--simple-disconnect'])
    except MmcliError as e: log.warning('simple-disconnect: %s (proseguo col connect)',e)
    await _run_plain(['-m',path,f'--simple-connect=apn={apn},ip-type={ip_type}'])

async def action_reset(path): await _run_plain(['-m',path,'-r'])
