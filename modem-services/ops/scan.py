"""Scan added text in a commit or the staged tree, without printing matches."""
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile


def git(*args):
    return sp.check_output(['git',*args],cwd=Path(__file__).resolve().parents[2])


def main():
    args = ['--cached'] if sys.argv[1:]==['--staged'] else ['HEAD^','HEAD']
    fail = False
    with tempfile.TemporaryDirectory() as tmp:
        for i,name in enumerate(git('diff','--name-only','-z',*args).decode().split('\0')):
            if not name:
                continue
            patch = git('diff','--no-ext-diff','-U0',*args,'--',name)
            if not patch:
                continue
            if re.search(r'(^|/)(?:local|private|data|state|\.env)(?:/|$)|\.(?:apk|jks|key|p12|sqlite3)$',name,re.I):
                fail=True
            added=b'\n'.join(x[1:] for x in patch.splitlines() if x.startswith(b'+') and not x.startswith(b'+++'))
            if re.search(rb'/(?:Users|home)/[^/ ]+/|(?:[a-f0-9]{2}:){5}[a-f0-9]{2}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----',added,re.I):
                fail=True
            if added:
                (Path(tmp)/('added'+str(i)+'.txt')).write_bytes(added)
        report=json.loads(sp.check_output(['detect-secrets','scan','--no-verify','--all-files','.'],cwd=tmp))
        if fail or report['results']:
            sys.exit('Review potentially private changes locally')
        print('No sensitive patterns detected in added text')


if __name__=='__main__':
    main()
