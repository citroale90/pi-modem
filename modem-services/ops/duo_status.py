#!/usr/bin/env python3
"""Forced read-only command on the witness. No request parameters."""
import json
import time
from pathlib import Path

STATES = ('disabled','inhibited','learning','waiting','veto','armed','observing','pending',
          'sent_unverified','verified','esp_veto','held','healthy','blocked','quiet','cooldown')

def status():
    base = Path('/run/watchdog-duo/stato.json')
    doc = json.loads(base.read_bytes())
    if doc['boot'] != Path('/proc/sys/kernel/random/boot_id').read_text().strip():
        return {}
    age = time.monotonic() - doc['monotonic']
    if not 0 <= age < 45:
        return {}
    result = {k:doc[k] if doc.get(k) in STATES else 'unknown' for k in ('modem','router')}
    return dict(result, at=int(time.time()-age), locked=doc.get('locked') is True)


if __name__ == '__main__':
    try:
        print(json.dumps(status()))
    except (OSError,ValueError,TypeError,KeyError):
        print('{}')
