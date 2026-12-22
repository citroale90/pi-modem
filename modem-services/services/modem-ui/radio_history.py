"""Normalise per-RAT readings and keep mobile data interruptions across UI restarts."""
from collections import deque
import json
import logging
import math
from pathlib import Path

log = logging.getLogger(__name__)


def number(value, lower, upper):
    try:
        n = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and lower <= n <= upper else None


def normalize(snap):
    status = snap.get('status') or {}
    raw, cell = snap.get('signal') or {}, snap.get('cell') or {}
    tech = status.get('access_tech') or []
    tags = {str(x).lower().replace('-', '') for x in (tech if isinstance(tech, list) else [tech])}
    active = {'lte':bool(tags & {'lte','lteadvanced','4g','ltecatm','ltea'}),
              'nr5g':bool(tags & {'5g','nr5g','5gnr','nr','5gnrsub6','5gnrmmwave'})}
    fresh = not (snap.get('radio') or {}).get('stale')
    result = {'refresh_rate':raw.get('refresh_rate')}
    for key in ('lte','nr5g'):
        signal, detail = raw.get(key) or {}, cell.get(key) or {}
        valid = status.get('state') in ('connected','registered','connecting') and (
            active[key] or not tags or tags <= {'unknown','--'})
        values = {}
        for metric, lo, hi in [('rsrp',-156,-31),('rsrq',-50,20),('snr',-40,60),('rssi',-160,-1)]:
            v = None
            if valid:
                for source in (signal, detail if fresh else {}):
                    v = number(source.get(metric),lo,hi)
                    if metric == 'snr' and v is None:
                        v = number(source.get('sinr'),lo,hi)
                    if v is not None:
                        break
            values[metric] = v
        result[key] = values
    snap['signal'] = result
    snap['active_radio'] = active
    return {'ts':snap['ts'], **{prefix+'_'+field:result[key][field]
            for prefix,key in (('lte','lte'),('nr','nr5g')) for field in ('rsrp','rsrq','snr')}}


class Interruptions:
    """Two successive offline readings. Browser transport never changes this state."""
    offline = {'registered','searching','enabled','disabled','disabling','disconnecting',
               'connecting','locked','failed','initializing','enabling','disconnected'}
    def __init__(self, path, period):
        self.path = Path(path)
        self.rows = deque(maxlen=50)
        self.pending = self.previous = None
        self.period = period
        self.saved = True
        try:
            rows = json.loads(self.path.read_text())
            for row in rows[:50]:
                if (isinstance(row,dict) and row.get('state') in self.offline
                        and isinstance(row.get('start'),(int,float))
                        and (row.get('end') is None or isinstance(row['end'],(int,float)))):
                    self.rows.append(row)
        except FileNotFoundError:
            pass
        except (OSError,ValueError,TypeError):
            self.saved = False
            log.warning('Storico disconnessioni non leggibile')

    def save(self):
        try:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(list(self.rows),allow_nan=False))
            tmp.replace(self.path)
            self.saved = True
        except (OSError,ValueError):
            self.saved = False
            log.warning('Salvataggio storico disconnessioni non riuscito')

    def observe(self, ts, state):
        gap = self.previous is None or not 0 < ts-self.previous <= self.period*3
        self.previous = ts
        if gap:
            self.pending = None
        current = self.rows[0] if self.rows and self.rows[0]['end'] is None else None
        dirty = False
        if current and (gap or state not in self.offline | {'connected'}) and not current.get('gap'):
            current['gap'] = True
            dirty = True
        if state == 'connected':
            self.pending = None
            if current and ts >= current['start']:
                current['end'] = ts
                dirty = True
        elif state in self.offline and not current:
            if self.pending is None:
                self.pending = (ts,state)
            else:
                start,reason = self.pending
                self.rows.appendleft(dict(start=start,end=None,state=reason,gap=False))
                self.pending = None
                dirty = True
        else:
            self.pending = None
        if dirty:
            self.save()
        return dict(events=list(self.rows)[:10],saved=self.saved,period=self.period,
                    unknown=state not in self.offline | {'connected'})
