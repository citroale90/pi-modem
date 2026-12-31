import os,sys,asyncio
# Run only in a disposable container with its own empty network namespace.
if not __debug__ or os.environ.get('PDM_ISOLATED_TEST') != '1':
 raise SystemExit('Use the isolated test command in the guide')
sys.path.insert(0,'/review/docker')
import sqm as s
assert [i['ifname'] for i in s.json.loads(s.cmd('ip','-j','link'))]==['lo']
dev='wwan99'
s.cmd('ip','link','add',dev,'type','dummy')
s.cmd('ip','link','set',dev,'up')
s.cmd('ip','addr','add','198.18.0.1/24','dev',dev)
os.environ.update(SQM_IFACE=dev,SQM_DELAY_MS='25',SQM_HOLD_SECONDS='2',SQM_RETAIN_PCT='94',SQM_SSH_PORT='2222')
os.makedirs('/var/lib/self-healing',exist_ok=True)
async def test(dl,ul):
 os.environ.update(SQM_DOWN_MODE=dl,SQM_UP_MODE=ul)
 m=s.Manager()
 s.probe=lambda *args:20
 s.call_busy=lambda:False
 s.interactive=lambda:True
 await m.tick()
 assert m.state['rates']==[None,None]
 def verify():
  assert m.state['rates']==[q['rate'] for q in s.stats(dev,s.link(s.ifb).exists())]
  assert len([r for r in s.json.loads(s.cmd('tc','-j','filter','show','dev',dev,'parent','51:')) if r.get('options')])==len(list(s.priority_rules()))
 verify()
 s.probe=lambda *args:190
 for ds,us in [(100,1),(1,60),(100,60),(0,0)]:
  for _ in range(3):
   m.prev=(s.clock()-1,[-ds*125000,-us*125000]);m.probe_at=0
   await m.tick();verify()
  v=m.state['rates']
  assert (v[0] is not None)==(dl=='autorate' and ds>5),v
  assert (v[1] is not None)==(ul=='autorate' and us>5),v
 if dl=='autorate':
  # Drive the actual IFB through a simulated drop. No WAN traffic.
  from unittest.mock import patch
  started=s.clock()
  with patch.object(s,'clock',side_effect=lambda:stamp):
   for j,ds in enumerate([160]*3+[80]*4):
    stamp=started+j
    m.prev=(stamp-1,[-ds*125000,-125000]);m.probe_at=0
    await m.tick();verify()
   assert m.control('status')['down_rebased']
   assert m.state['rates']==[75,None],m.state['rates']
 token=m.control('pause')['token']; assert m.state['mode']=='bypass'
 m.control('resume '+token);await m.tick();verify()
 m.stop('off')
 assert not s.link(s.ifb).exists() and not s.ours(s.root(s.qdiscs(dev)),'51')
 print('OK',dl,ul)
for d in ['full','autorate']:
 for u in ['full','autorate']:
  asyncio.run(test(d,u))
