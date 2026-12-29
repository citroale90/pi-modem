"""Lettura non privilegiata degli esiti locali. Nessun IP in output."""
import os,datetime,ipaddress,json,subprocess
from pathlib import Path
def check(records, local, owners=('@',)):
    # Ambiguous labels (for instance across multiple zones) are never proof of sync.
    wanted = {name.strip().lower() for name in owners}
    if not wanted or '' in wanted or len(wanted) > 64:
        return 'unknown'
    latest = {}
    for rec in records:
        name = rec['owner'].lower()
        if name not in wanted:
            continue
        if name in latest or not rec.get('ips'):
            return 'unknown'
        item = max(rec['ips'], key=lambda v: datetime.datetime.fromisoformat(v['time']))
        latest[name] = ipaddress.IPv4Address(item['ip'])
    if latest.keys() != wanted:
        return 'unknown'
    values = set(latest.values())
    if len(values) != 1 or (local.is_global and local not in values):
        return 'pending'
    return 'sync'


if __name__=='__main__':
    try:
        data=json.loads(Path('/run/ddns-status/updates.json').read_text())
        result=subprocess.check_output(['ip','-j','-4','addr','show','dev',os.getenv('WWAN_DATA_INTERFACE','wwan0')],timeout=1)
        addr,=[ipaddress.IPv4Address(a['local']) for a in json.loads(result)[0]['addr_info'] if a['scope']=='global']
        print(check(data['records'],addr,os.getenv('PDM_DDNS_OWNERS','@').split(',')))
    except Exception:print('unknown')
