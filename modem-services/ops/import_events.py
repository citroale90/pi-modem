"""One-off recovery of confirmed carrier transitions and self-healing requests.

Run on the host. Emit only timestamps, allowlisted service categories and outcomes.
No raw journal data, addresses, client identities or configuration are copied.
"""
import argparse
from datetime import datetime
import gzip
import json
from pathlib import Path
import re
import time


def lines(folder, pattern):
    for path in folder.glob(pattern):
        if not path.is_file() or path.is_symlink():
            continue
        opener = gzip.open if path.suffix=='.gz' else open
        with opener(path,'rt',errors='replace') as f:
            yield from f


def ethernet(lines, port, start, now):
    pattern = re.compile(r'\s'+re.escape(port)+r': (carrier on|carrier off|Link is Up|Link is Down)\b')
    transitions = set()
    for line in lines:
        match = pattern.search(line)
        if not match and 'Linux version ' not in line:
            continue
        try:
            t = datetime.fromisoformat(line.split()[0]).timestamp()
        except (ValueError,IndexError):
            continue
        if start<=t<=now:
            state = 'boot' if not match else 'up' if match[1] in ('carrier on','Link is Up') else 'down'
            transitions.add((t,state))
    pending = None
    gaps = []
    for t,state in sorted(transitions):
        if state=='down':
            if pending is None:
                pending=t
        else:
            if pending is not None and state=='up' and t>pending:
                gaps.append([pending,t])
            pending=None
    return gaps


def repairs(lines, start, now):
    records = {}
    for line in lines:
        m = re.match(r'^\[(.{19})\] \[orchestrator\] \[(?:WARN|ERROR)\] \[L2\] Restart ([\w.-]+)( fallito)?\s*$',line)
        if not m:
            continue
        try:
            t = int(datetime.strptime(m[1],'%d/%m/%Y %H:%M:%S').timestamp())
        except ValueError:
            continue
        if start<=t<=now:
            records[t,m[2]] = bool(m[3])
    result = []
    last = {}
    for (t,name),failed in sorted(records.items()):
        if failed and name in last and t-last[name]['t']<=50:
            last[name]['result']='failed'
            continue
        public = name if name in ('modem-ui','self-healing','autoheal','termix','ddns-updater','caddy',
                                  'eth-server','crowdsec','crowdsec-firewall-bouncer','telephone-service') else None
        entry = dict(t=t,service=public,result='failed' if failed else 'unverified')
        last[name]=entry
        result.append(entry)
    return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lan',required=True)
    parser.add_argument('--kernel',type=Path,default=Path('/var/log'))
    parser.add_argument('--logs',type=Path,default=Path('logs'))
    args = parser.parse_args()
    now = time.time()
    since = now-30*86400
    history = dict(ethernet=ethernet(lines(args.kernel,'kern.log*'),args.lan,since,now)[-1024:],
                   repairs=repairs(lines(args.logs,'healing.log*'),since,now)[-1024:])
    print(json.dumps(history,allow_nan=False,separators=(',',':')))
