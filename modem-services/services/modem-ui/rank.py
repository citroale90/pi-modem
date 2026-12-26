"""Analyse matched, aggregated counters offline. No device I/O."""
import statistics
from datetime import datetime, timezone

def pct(k,n):
    return round(k*100/n,2) if n else None
def vec(v):
    return isinstance(v,list) and len(v)==4 and all(type(y) is int and y>=0 for y in v)

def inspect(i,t,d):
    result={'slot':i+1,'tempo':datetime.fromtimestamp(t['t'],timezone.utc).isoformat(),'mbps':t.get('mbps')}
    z=[x for x in t.get('loaded',[]) if 0<x.get('s',999)<=(t.get('seconds') or 0)]
    # Associa i due lettori sul canale della singola prova. In caso di
    # handover durante il trasferimento il dato aggregato resta incerto.
    nr=z[0].get('nr') if z else None
    if type(nr) is not int or not 620000 <= nr <= 653333 or any(
            type(x.get('nr')) is not int or x['nr'] != nr for x in z):
        return dict(result,stato='acquisizione non verificata' if d else 'senza acquisizione')
    result['nr_arfcn']=nr
    rx=[x['rx'] for x in z if len(x.get('rx',[]))==4]
    snr=[x['snr'][1] for x in z if len(x.get('snr',[]))==2]
    if rx:
        result.update(rsrp_rami_dbm=[round(statistics.median(col),2) for col in zip(*rx)],
                      divario_mediano_db=round(statistics.median(max(v)-min(v) for v in rx),2))
    if snr:result['snr_nr_db']=round(statistics.median(snr),2)
    result['secondarie_lte_attive']=sorted(set(b for x in z for b in x.get('sec',[])))
    if not d:
        return dict(result,stato='senza acquisizione')
    s=d.get('session',{})
    valid=s.get('valid')
    r=s.get('rx')
    if not (d.get('slot')==i and d.get('status')=='ok' and t.get('i')==i and t.get('mbps')
            and z and d.get('mbps')==t['mbps'] and abs(d.get('stamp',0)-t['t'])<=2
            and s.get('version')==0x20005 and s.get('channel')==[nr,nr]
            and all(type(ch) is int for ch in s['channel'])
            and all(s.get(k)==0 for k in ('rc','exit','rxMismatch','bad','unknown','rejected'))
            and vec(r) and vec(valid) and sum(r)>0 and sum(valid)<=sum(r)):
        return dict(result,stato='acquisizione non verificata')
    n,ok,b=[d.get(k) for k in ('blocks','crc_ok','tb_bytes_ok')]
    if not (all(map(vec,(n,ok,b))) and sum(ok)>0 and sum(n)<=sum(r)
            and all(a<=c and a<=e and (a>0)==(f>0) for a,c,e,f in zip(ok,n,valid,b))):
        return dict(result,stato='conteggi incoerenti')
    return dict(result,stato='ok',rx_sessione=r,validi_sessione=valid,
                blocchi_centrali=n,validi_centrali=ok,byte_validi=b,
                quota_blocchi_validi_4_pct=pct(ok[3],sum(ok)),
                quota_byte_validi_4_pct=pct(b[3],sum(b)),
                crc_falliti_pct=[pct(a-y,a) for a,y in zip(n,ok)],
                esito='4 layer validi nel download' if ok[3] else
                      '4 layer validi solo fuori dalla finestra centrale' if valid[3] else
                      '4 layer osservati senza CRC valido nella finestra' if n[3] else
                      '4 layer non osservati nella finestra')
