"""Simulations only. No device handle is opened."""
import runpy,ctypes
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json
base=Path(__file__).resolve().parents[1]
g=runpy.run_path(str(base/'band-qualified.py'))
end=g['END']
with TemporaryDirectory() as d:
    p=Path(d)
    m=dict(begin=g['START'],end=end,generated=end,samples=8639,radio_samples=1441,gaps=[],profiles={'B3':1441},nr_detected=1441,
           last_radio={'mm':'connected','radio':{'nr':'636480'}},mm_events=[],both_failed=[[1,1,1]],self_healing=dict(cycles=701,read_errors=0,events=[]),
           latency=[dict(missed=4,without_speed={'p95':57})]*2,events=[dict(msg='monitor complete')],
           speed=[dict(valid=True,profile=f'B3-slot{i}',ts=g['START']+60+i*14400,phases=[dict(kind=k,Mbps=v) for k,v in zip(('idle','down','up'),(0,58,24))]) for i in range(6)])
    (p/'committed').touch()
    (p/'report.json').write_text(json.dumps(m))
    assert g['check'](p,end+1)=='pending'
    (p/'done').touch()
    assert g['check'](p,end-1)=='pending' and g['check'](p,end+1)=='approved'
    (p/'fallback').touch()
    assert g['check'](p,end+1)=='interrupted'
    for k,v in dict(samples=8500,nr_detected=1200,mm_events=['down'],both_failed=[[1,2,2]],self_healing=None,speed=[],generated=end-1).items():
        assert g['qualify'](dict(m,**{k:v}),end+1)!='approved'
with patch.object(ctypes,'CDLL'):
    q=runpy.run_path(str(base/'band-qmi.py'))
for op,src,dst in [('prefer',q['AUTO'],q['B3']),('restore',q['B3'],q['AUTO'])]:
    for ready,values,want in [(False,[src],'deferred'),(True,[{}],'deferred'),(True,[src,dst],'deferred'),(True,[src,src,dst],'verified'),(True,[src,src,src],'unconfirmed')]:
        changes=[]
        with patch.dict(q['manage'].__globals__,query=iter(values).__next__,available=lambda:ready,change=lambda *a: changes.append(a)):
            assert q['manage'](op)==want
            assert changes==([] if want=='deferred' else [(dst,src)])
print('PASS report constraints and QMI simulated compare / write / read-back')
