"""Lettura non privilegiata degli esiti locali. Nessun IP in output."""
import os,datetime,ipaddress,json,subprocess
from pathlib import Path
def check(records,local):
    latest={x['owner']:max(x['ips'],key=lambda item:datetime.datetime.fromisoformat(item['time'])) for x in records if x['owner'] in ('@','mail')}
    if set(latest)!={'@','mail'}:return 'unknown'
    a,b=(ipaddress.IPv4Address(v['ip']) for v in latest.values())
    if a!=b or (local.is_global and a!=local):return 'pending'
    return 'sync'
if __name__=='__main__':
    try:
        data=json.loads(Path('/run/ddns-status/updates.json').read_text())
        result=subprocess.check_output(['ip','-j','-4','addr','show','dev',os.getenv('WWAN_DATA_INTERFACE','wwan0')],timeout=1)
        addr,=[ipaddress.IPv4Address(a['local']) for a in json.loads(result)[0]['addr_info'] if a['scope']=='global']
        print(check(data['records'],addr))
    except Exception:print('unknown')
