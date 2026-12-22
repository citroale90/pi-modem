from __future__ import annotations

import asyncio, json, logging, os, re, sqlite3, time, ipaddress
from datetime import datetime, timezone
from collections import Counter
from pathlib import Path
from typing import Any

import docker_source
from alert_insights import normalize_ip, summarize_activity
from source_profiles import SourceCatalog, asn_group_label, observed_fields, scenario_group_label

log = logging.getLogger('modem.security')
DB_PATH = Path(os.environ.get('MODEM_UI_DB_PATH','/app/data/modem-ui.sqlite3'))
_lock = asyncio.Lock()
_last: dict[str,Any] = {'available':False,'error':'not sampled','ts':0}
_source_catalog = None

def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con=sqlite3.connect(DB_PATH)
    con.execute('''CREATE TABLE IF NOT EXISTS security_samples(
      ts REAL PRIMARY KEY, active_decisions INTEGER, alerts_24h INTEGER,
      dropped_packets INTEGER, dropped_bytes INTEGER, processed_packets INTEGER,
      processed_bytes INTEGER, crowdsec_ok INTEGER, bouncer_ok INTEGER)''')
    return con

def _save(s:dict):
    try:
        with _db() as con:
            con.execute('INSERT OR REPLACE INTO security_samples VALUES(?,?,?,?,?,?,?,?,?)',(
                s['ts'],s.get('active_decisions',0),s.get('alerts_24h',0),s.get('dropped_packets',0),
                s.get('dropped_bytes',0),s.get('processed_packets',0),s.get('processed_bytes',0),
                1 if s.get('crowdsec_ok') else 0,1 if s.get('bouncer_ok') else 0))
            con.execute('DELETE FROM security_samples WHERE ts < ?', (time.time()-90*86400,))
    except Exception as exc: log.warning('save security history: %s',exc)

def history(hours:int=24):
    hours=max(1,min(int(hours),24*90))
    try:
        with _db() as con:
            rows=con.execute('SELECT ts,active_decisions,alerts_24h,dropped_packets,dropped_bytes,processed_packets,processed_bytes,crowdsec_ok,bouncer_ok FROM security_samples WHERE ts>=? ORDER BY ts',(time.time()-hours*3600,)).fetchall()
        return [dict(zip(['ts','active_decisions','alerts_24h','dropped_packets','dropped_bytes','processed_packets','processed_bytes','crowdsec_ok','bouncer_ok'],r)) for r in rows]
    except Exception: return []

def _json(text:str):
    text=text.strip()
    for candidate in [text,*reversed([x.strip() for x in text.splitlines() if x.strip()])]:
        try: return json.loads(candidate)
        except Exception: pass
    return None

def _walk(obj:Any, path=''):
    if isinstance(obj,dict):
        yield path,obj
        for k,v in obj.items(): yield from _walk(v,f'{path}.{k}' if path else str(k))
    elif isinstance(obj,list):
        for i,v in enumerate(obj): yield from _walk(v,f'{path}[{i}]')

def _num(v):
    try: return int(float(v))
    except Exception: return 0

def _first_num(d:dict,*names):
    nk={str(k).lower().replace(' ','_'):v for k,v in d.items()}
    for n in names:
        if n in nk: return _num(nk[n])
    return 0

def _normalise_bouncers(metrics:Any):
    rows=[]
    for path,d in _walk(metrics):
        keys=' '.join(map(str,d.keys())).lower()
        if ('dropped' in keys or 'active' in keys) and ('packet' in keys or 'decision' in keys or 'byte' in keys):
            origin=d.get('origin') or d.get('Origin') or d.get('source') or d.get('name') or path.split('.')[-1]
            row={
              'origin':str(origin),
              'active_decisions':_first_num(d,'active_decisions','active_decisions_ips','decisions'),
              'dropped_packets':_first_num(d,'dropped_packets','dropped_packets_total','packets_dropped'),
              'dropped_bytes':_first_num(d,'dropped_bytes','dropped_bytes_total','bytes_dropped'),
              'processed_packets':_first_num(d,'processed_packets','processed_packets_total','packets_processed'),
              'processed_bytes':_first_num(d,'processed_bytes','processed_bytes_total','bytes_processed'),
            }
            if any(v for k,v in row.items() if k!='origin'): rows.append(row)
    # dedupe exact-ish origins
    out={}
    for r in rows: out[r['origin']]=r
    return list(out.values())

def _flatten_meta(obj:Any)->dict:
    """Normalizza i vari formati CrowdSec (dict, list key/value, source GeoIP)."""
    out={}
    if isinstance(obj,dict):
        key=obj.get('key') or obj.get('name')
        if key is not None and 'value' in obj and len(obj) <= 4:
            out[str(key).lower()]=obj.get('value')
        for k,v in obj.items():
            lk=str(k).lower()
            if isinstance(v,(str,int,float,bool)) or v is None:
                out.setdefault(lk,v)
            elif isinstance(v,(dict,list)):
                for nk,nv in _flatten_meta(v).items(): out.setdefault(nk,nv)
    elif isinstance(obj,list):
        for item in obj:
            for k,v in _flatten_meta(item).items(): out.setdefault(k,v)
    return out

def _pick(meta:dict,*keys):
    for k in keys:
        v=meta.get(k.lower())
        if v not in (None,'',[],{}): return v
    return None

def _alert_rows(raw:Any):
    if isinstance(raw,dict):
        for key in ('alerts','items','data'):
            if isinstance(raw.get(key),list): raw=raw[key]; break
    if not isinstance(raw,list): return []
    out=[]
    for a in raw:
        if not isinstance(a,dict): continue
        source=a.get('source') or {}
        meta=_flatten_meta(a.get('meta') or {})
        src=_flatten_meta(source)
        combined={**meta,**src}
        value=(a.get('value') or _pick(src,'value','ip','source_ip') or a.get('source_value'))
        country=(a.get('country') or _pick(combined,'cn','country','country_code','source_ip_country','source_country'))
        as_name=(a.get('as') or a.get('as_name') or _pick(combined,'as_name','source_ip_as_name','source_as_name','as'))
        as_number=_pick(combined,'as_number','source_ip_as_number','asn')
        out.append({
          'id':a.get('id') or a.get('ID'),
          'value':value,
          'source_ip':normalize_ip(value),
          'scope':a.get('scope') or _pick(src,'scope'),
          'scenario':a.get('scenario') or a.get('reason') or a.get('Scenario'),
          'country':str(country).upper() if country else None,
          'as':as_name, 'as_number':as_number,
          'source_fields':observed_fields(a, combined, _flatten_meta),
          'created_at':a.get('created_at') or a.get('createdAt'),
          'decisions':len(a.get('decisions') or []) if isinstance(a.get('decisions'),list) else a.get('decisions'),
        })
    return out

def _decision_rows(raw: Any):
    # cscli può restituire un elenco di alert con decisioni annidate.
    rows = {}
    def collect(node):
        if isinstance(node, list):
            for item in node:
                collect(item)
        elif isinstance(node, dict):
            row = {key.lower(): value for key, value in node.items()}
            containers = [row[key] for key in ('decisions', 'items', 'data') if key in row]
            if containers:
                for items in containers:
                    collect(items)
            elif all(row.get(key) for key in ('scope', 'value', 'type')) and row.get('simulated') is not True:
                identifier = row.get('id')
                key = ('id', str(identifier)) if identifier is not None else (
                    'fields', *(str(row.get(field)) for field in ('scope', 'value', 'type', 'origin', 'scenario', 'duration'))
                )
                rows.setdefault(key, row)
    collect(raw)
    return list(rows.values())


def _scalar_origin(v):
    if isinstance(v,(str,int,float)) and str(v).strip(): return str(v).strip()
    if isinstance(v,dict):
        flat=_flatten_meta(v)
        for k in ('origin','source','name','type'):
            x=flat.get(k)
            if isinstance(x,(str,int,float)) and str(x).strip(): return str(x).strip()
    return None

def _pretty_origin(v:str)->str:
    key=(v or '').strip().lower()
    labels={'crowdsec':'CrowdSec locale','capi':'Community CAPI','lists':'Blocklist','cscli':'Manuale cscli','cscli-import':'Import cscli','console':'CrowdSec Console','remediation_sync':'Remediation sync'}
    return labels.get(key,v or 'Origine non indicata')

def _decision_origins(rows):
    origins = Counter(_pretty_origin(_scalar_origin(row.get('origin')) or 'Origine non indicata')
                      for row in rows)
    return [{'origin': name, 'active_decisions': count, 'dropped_packets': 0,
             'dropped_bytes': 0, 'processed_packets': 0, 'processed_bytes': 0}
            for name, count in origins.most_common()]


def _hourly_activity(alerts:list[dict], hours:int=24):
    now=datetime.now(timezone.utc)
    buckets=[0]*hours
    labels=[]
    for i in range(hours):
        dt=now.timestamp()-(hours-1-i)*3600
        labels.append(datetime.fromtimestamp(dt,timezone.utc).strftime('%H:00'))
    for a in alerts:
        raw=a.get('created_at')
        if not raw: continue
        try:
            dt=datetime.fromisoformat(str(raw).replace('Z','+00:00'))
            if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
            age=(now-dt.astimezone(timezone.utc)).total_seconds()
            idx=hours-1-int(age//3600)
            if 0<=idx<hours: buckets[idx]+=1
        except Exception:
            pass
    return [{'label':labels[i],'count':buckets[i]} for i in range(hours)]




async def _exec_json(argv):
    # Per il JSON di CrowdSec una risposta tagliata perde tutti i record.
    res = await docker_source.exec_command('crowdsec', argv, 18, full_output=True)
    if res.get('exit_code') not in (0, None):
        raise RuntimeError(f'comando CrowdSec terminato con codice {res["exit_code"]}')
    text = res.get('output', '').strip()
    result = _json(text)
    if result is None and text not in ('', 'null'):
        raise RuntimeError('risposta JSON CrowdSec non valida')
    return result


async def _exec_text(container:str, argv:list[str], timeout:int=12)->str:
    res=await docker_source.exec_command(container,argv,timeout)
    if res.get('exit_code') not in (0,None):
        raise RuntimeError(res.get('output') or f'exit {res.get("exit_code")}')
    return str(res.get('output') or '')

def _sum_iptables_crowdsec(text:str)->dict:
    """Somma solo regole DROP/REJECT CrowdSec con contatori iptables-save -c."""
    packets=bytes_=0; matched=0
    rx=re.compile(r'^\[(\d+):(\d+)\]\s+-A\s+([^\s]+)\s+(.*)$')
    for line in text.splitlines():
        m=rx.match(line.strip())
        if not m: continue
        pk,bt,chain,rest=m.groups(); low=(chain+' '+rest).lower()
        if 'crowdsec' not in low: continue
        if not re.search(r'\s-j\s+(DROP|REJECT)\b', ' '+rest, re.I): continue
        packets+=int(pk); bytes_+=int(bt); matched+=1
    return {'dropped_packets':packets,'dropped_bytes':bytes_,'matched_rules':matched}

def _sum_nft_crowdsec(raw:Any)->dict:
    """Estrae contatori da regole nft CrowdSec che terminano in drop/reject."""
    packets=bytes_=0; matched=0
    rules=[]
    def collect(node):
        if isinstance(node,dict):
            if isinstance(node.get('rule'),dict): rules.append(node['rule'])
            for v in node.values(): collect(v)
        elif isinstance(node,list):
            for v in node: collect(v)
    collect(raw)
    for rule in rules:
        blob=json.dumps(rule,ensure_ascii=False).lower()
        if 'crowdsec' not in blob: continue
        expr=rule.get('expr') or []
        expr_blob=json.dumps(expr,ensure_ascii=False).lower()
        if 'drop' not in expr_blob and 'reject' not in expr_blob: continue
        counters=[]
        def counters_walk(node):
            if isinstance(node,dict):
                c=node.get('counter')
                if isinstance(c,dict): counters.append(c)
                for v in node.values(): counters_walk(v)
            elif isinstance(node,list):
                for v in node: counters_walk(v)
        counters_walk(expr)
        if not counters: continue
        # Una regola normalmente ha un solo counter. Se ce ne sono più di uno,
        # il massimo evita di sommare lo stesso traffico due volte nella stessa regola.
        best=max(counters,key=lambda c:_num(c.get('packets'))+_num(c.get('bytes')))
        packets+=_num(best.get('packets')); bytes_+=_num(best.get('bytes')); matched+=1
    return {'dropped_packets':packets,'dropped_bytes':bytes_,'matched_rules':matched}

async def _firewall_fallback()->dict:
    """Legge i contatori dell'enforcement dal bouncer senza dare NET_ADMIN a modem-ui."""
    out={'available':False,'source':None,'dropped_packets':None,'dropped_bytes':None,'error':None}
    errors=[]
    try:
        nft=await _exec_text('crowdsec-firewall-bouncer',['sh','-c','nft -j list ruleset 2>/dev/null'],10)
        raw=_json(nft)
        if raw is not None:
            c=_sum_nft_crowdsec(raw)
            if c['matched_rules']:
                return {**out,**c,'available':True,'source':'nftables'}
    except Exception as exc: errors.append(f'nft: {exc}')
    total_p=total_b=rules=0
    for cmd,label in [(['sh','-c','iptables-save -c 2>/dev/null'],'iptables'),(['sh','-c','ip6tables-save -c 2>/dev/null'],'ip6tables')]:
        try:
            data=await _exec_text('crowdsec-firewall-bouncer',cmd,10)
            c=_sum_iptables_crowdsec(data); total_p+=c['dropped_packets']; total_b+=c['dropped_bytes']; rules+=c['matched_rules']
        except Exception as exc: errors.append(f'{label}: {exc}')
    if rules:
        return {**out,'available':True,'source':'iptables','dropped_packets':total_p,'dropped_bytes':total_b,'matched_rules':rules}
    out['error']='; '.join(errors[-2:]) if errors else 'nessun contatore DROP CrowdSec individuato'
    return out

def _decision_summary(rows):
    scopes = Counter()
    values = set()
    scenarios = Counter()
    for row in rows:
        scope = str(row['scope']).strip().lower()
        if scope in {'ips', 'ipaddress', 'ip_address'}:
            scope = 'ip'
        scopes[scope] += 1
        values.add(str(row['value']))
        scenario = row.get('scenario') or row.get('reason')
        if scenario:
            scenarios[str(scenario)] += 1
    return {
        'unique_values': len(values),
        'scopes': [{'name': key, 'count': count} for key, count in scopes.most_common()],
        'top_decision_scenarios': [{'name': key, 'count': count} for key, count in scenarios.most_common(8)],
    }


ALERT_LIMIT_24H = 5000


async def snapshot(force=False):
    global _last, _source_catalog
    async with _lock:
        if not force and time.time()-float(_last.get('ts') or 0)<70: return _last
        try:
            services=await docker_source.list_services()
            smap={s['name']:s for s in services.get('services',[])}
            crowd=smap.get('crowdsec',{}); bounce=smap.get('crowdsec-firewall-bouncer',{})
            crowd_ok=crowd.get('state')=='running' and crowd.get('health')!='unhealthy'
            bouncer_ok=bounce.get('state')=='running' and bounce.get('health')!='unhealthy'
            metrics_raw, alerts_raw, decisions_raw = await asyncio.gather(
                _exec_json(['cscli','metrics','show','acquisition','parsers','scenarios','alerts','decisions','bouncers','-o','json','--no-unit']),
                _exec_json(['cscli','alerts','list','--since','24h','--limit',str(ALERT_LIMIT_24H + 1),'-o','json']),
                _exec_json(['cscli','decisions','list','--limit','0','--no-simu','-o','json']),
                return_exceptions=True)
            errors=[]
            alerts_available = not isinstance(alerts_raw, Exception)
            decisions_available = not isinstance(decisions_raw, Exception)
            if isinstance(metrics_raw,Exception): errors.append(f'metrics: {metrics_raw}'); metrics_raw={}
            if isinstance(alerts_raw,Exception): errors.append(f'alerts: {alerts_raw}'); alerts_raw=[]
            if isinstance(decisions_raw,Exception): errors.append(f'decisions: {decisions_raw}'); decisions_raw=[]
            metric_bouncers=_normalise_bouncers(metrics_raw)
            decision_rows = _decision_rows(decisions_raw)
            decision_origins = _decision_origins(decision_rows)
            decision_summary = _decision_summary(decision_rows)
            packet_rows=[r for r in metric_bouncers if any(r.get(k,0) for k in ('dropped_packets','dropped_bytes','processed_packets','processed_bytes'))]
            totals=max(packet_rows,key=lambda r:r.get('processed_packets',0)+r.get('processed_bytes',0)+r.get('dropped_packets',0),default={})
            firewall_fallback={'available':False}
            if not packet_rows and bouncer_ok:
                try:
                    firewall_fallback=await _firewall_fallback()
                except Exception as exc:
                    errors.append(f'firewall counters: {exc}')
            alerts = _alert_rows(alerts_raw)
            alert_limit_reached = len(alerts) > ALERT_LIMIT_24H
            alerts = alerts[:ALERT_LIMIT_24H]
            scenarios = Counter(map(scenario_group_label, alerts))
            known_countries = Counter(a['country'] for a in alerts
                                      if re.fullmatch(r'[A-Z]{2}', a.get('country') or ''))
            known_asns = Counter(filter(None, map(asn_group_label, alerts)))
            unique_sources=len({str(a.get('value')) for a in alerts if a.get('value')})
            active = len(decision_rows)
            firewall_metrics_available=bool(packet_rows) or bool(firewall_fallback.get('available'))
            if packet_rows:
                fw_source='CrowdSec metrics'
                fw_packets=_first_num(totals,'dropped_packets'); fw_bytes=_first_num(totals,'dropped_bytes')
                fw_processed_packets=_first_num(totals,'processed_packets'); fw_processed_bytes=_first_num(totals,'processed_bytes')
            elif firewall_fallback.get('available'):
                fw_source=firewall_fallback.get('source')
                fw_packets=firewall_fallback.get('dropped_packets'); fw_bytes=firewall_fallback.get('dropped_bytes')
                fw_processed_packets=None; fw_processed_bytes=None
            else:
                fw_source=None; fw_packets=fw_bytes=fw_processed_packets=fw_processed_bytes=None
            snap={
              'available':bool(crowd_ok), 'ts':time.time(), 'crowdsec_ok':crowd_ok,'bouncer_ok':bouncer_ok,
              'active_decisions':active,'alerts_24h':len(alerts),
              'alert_limit_reached':alert_limit_reached,
              'dropped_packets':fw_packets,
              'dropped_bytes':fw_bytes,
              'processed_packets':fw_processed_packets,
              'processed_bytes':fw_processed_bytes,
              'firewall_metrics_available':firewall_metrics_available,
              'firewall_counter_source':fw_source,
              'firewall_counter_error':firewall_fallback.get('error') if not firewall_metrics_available else None,
              'bouncer_origins':decision_origins,
              'decision_scopes':decision_summary['scopes'],
              'unique_blocked_values':decision_summary['unique_values'],
              'top_decision_scenarios':decision_summary['top_decision_scenarios'],
              'top_scenarios':[{'name':k,'count':v} for k,v in scenarios.most_common(8)],
              'top_countries':[{'name':k,'count':v} for k,v in known_countries.most_common(8)],
              'country_alert_counts':[{'code':k,'count':v} for k,v in known_countries.most_common()],
              'top_asns':[{'name':k,'count':v} for k,v in known_asns.most_common(8)],
              'country_identified':sum(known_countries.values()),'country_total':len(alerts),
              'unique_sources_24h':unique_sources,
              'activity_24h':_hourly_activity(alerts,24),
              'alert_activity':summarize_activity(alerts[:200], time.time()),
              'recent_alerts':[{k:v for k,v in alert.items() if k!='source_fields'} for alert in alerts[:50]],'errors':errors,
            }
            _source_catalog = SourceCatalog(
                alerts, decision_rows, snap['ts'], alert_limit_reached, decisions_available,
                lambda origin: _pretty_origin(_scalar_origin(origin) or 'Origine non indicata'),
            ) if alerts_available and crowd_ok else None
            _last=snap; await asyncio.to_thread(_save,snap); return snap
        except Exception as exc:
            _source_catalog = None
            log.exception('security snapshot failed'); _last={'available':False,'error':str(exc),'ts':time.time(),'crowdsec_ok':False,'bouncer_ok':False}; return _last



async def source_catalog():
    await snapshot()
    return _source_catalog
