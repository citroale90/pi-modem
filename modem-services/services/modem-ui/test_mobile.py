import os,tempfile,time,unittest,json
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import mobile as m

class TestMobile(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder=Path(d.name)
        mock=patch.object(m,'DB',self.folder/'test.db')
        mock.start();self.addCleanup(mock.stop)

    def test_ca(self):
        import monitor
        text="Primary Cell Info\n LTE Band: 'eutran-7'\n DL Bandwidth: '20'\nSecondary Cell 1 Info\n LTE Band: 'eutran-3'\n State: 'deactivated'\nSecondary Cell 2 Info\n LTE Band: 'eutran-1'\n State: 'activated'"
        self.assertEqual([(i['band'],i['state']) for i in monitor.bands(text)],[('B7','primary'),('B3','standby'),('B1','active')])
        self.assertEqual(monitor.bands('No Secondary Cells'),[])

    def test_postcall(self):
        import monitor
        a=monitor.Monitor();a.load()
        a.observe(1000,True,True,0,[])
        a.observe(1005,True,False,5000,[])
        self.assertFalse(a.events)
        a.observe(1010,True,False,60000,[(1002,1009)])
        self.assertTrue(a.call_ends[1009]['before'])
        self.assertEqual(a.events[0]['start'],1005)
        self.assertIsNone(a.call_ends[1009]['return'])
        a.observe(1015,True,True,70000,[])
        self.assertEqual(a.events[0]['end'],1015)
        a.commit()
        b=monitor.Monitor();b.load()
        self.assertEqual(b.call_ends[1009]['return'],1015)

    def test_no_false_outage(self):
        import monitor
        a=monitor.Monitor();a.load()
        for i,v in enumerate([True,False,None,False,True]):
            a.observe(1000+5*i,v is not None,bool(v),None,[])
        self.assertFalse(a.events)

    def test_long_call_and_no_historical_coverage(self):
        import monitor
        a=monitor.Monitor();a.load()
        for t in range(1000,1900,5):a.observe(t,True,t<1030,t,[])
        a.observe(1900,True,True,3000,[(1028,1898),(200,300)])
        self.assertTrue(a.call_ends[1898]['before'])
        self.assertNotIn(300,a.call_ends)
        a.observe(1905,True,True,5003000,[])
        self.assertEqual(a.call_ends[1898]['peak'],8.0)
        self.assertEqual(a.call_ends[1898]['return'],1900)

    def test_historical_gap(self):
        import monitor
        day=m.Daily()
        for t in (600,660,720,780):
            day.store(dict(ts=t,lte_rsrp=-100,nr_rsrp=-101 if t<720 else None))
        a=monitor.Monitor();a.load()
        a.observe(840,True,False,10,[(665,678)])
        self.assertTrue(a.events[0]['gap'])
        self.assertTrue(a.call_ends[678]['before'])
        self.assertIsNone(a.call_ends[678]['return'])
        self.assertEqual(day.read(840)['coverage'],dict(lte=4,nr=2))

    def test_missed_event(self):
        event=dict(id='b'*32,number='3330000042',outcome='missed')
        s=m.line_state(dict(ready=True,updated=time.time(),missed_calls=1,history=[event]))
        self.assertEqual(s['missed_events'][0]['tag'],m.caller_tag(event['id'],event['number']))
        self.assertNotIn('missed_events',m.alert_view(s,False))
        self.assertNotIn(event['number'],str(s))

    def test_radio(self):
        day=m.Daily()
        for minute in [0,1,1440,1441]:
            day.store(dict(ts=minute*60,lte_rsrp=-100,nr_rsrp=None,lte_snr=0))
        v=day.read(1441*60)
        self.assertEqual(len(v['points']),288)
        self.assertEqual(v['minutes'],2)
        self.assertEqual(v['points'][-1]['lte_snr'],0)
        self.assertIsNone(v['points'][-1]['nr_rsrp'])
        self.assertNotIn('nr_rsrp',v['points'][0])

    def test_minute_boundary_and_restart(self):
        day=m.Daily()
        day.store(dict(ts=120,lte_rsrp=-90,nr_snr=0))
        day.store(dict(ts=135,lte_rsrp=-100))
        day.store(dict(ts=160,lte_rsrp=-110,nr_snr=4))
        day.store(dict(ts=180))
        self.assertEqual(day.read(180)['mean']['lte_rsrp'],-100)
        fresh=m.Daily()
        fresh.store(dict(ts=175,lte_rsrp=-80))
        got=fresh.read(180)
        self.assertEqual(got['mean']['lte_rsrp'],-95)
        self.assertEqual(got['mean']['nr_snr'],2)
        self.assertIsNone(got['mean']['nr_rsrq'])

    def test_day_uses_equal_minutes_even_with_gaps(self):
        day=m.Daily()
        for minute in (0,1,2,3,4,50):
            day.store(dict(ts=minute*60,lte_snr=6 if minute==50 else 0))
        self.assertEqual(day.read(86340)['mean']['lte_snr'],1)

    def test_cache(self):
        p=self.folder/'demo.txt'
        p.write_text('{"direction":"IN"}\n')
        self.assertEqual(m.unread(self.folder,json.loads),{'demo':0})
        self.assertEqual(m.unread(self.folder,lambda _:self.fail('reparsed')),{'demo':0})
        p.write_text(p.read_text()*2)
        self.assertEqual(m.unread(self.folder,json.loads),{'demo':1})
        rows=[{'direction':'IN'}]*2
        with closing(m.db()) as con,con:
            m.sms_delta(con,'demo',rows,ack={'n':2,'tail':m.tail(rows,2)})
        self.assertEqual(m.unread(self.folder,json.loads),{'demo':0})

    def test_alerts(self):
        path=self.folder/'demo.txt'
        def events():
            data=[]
            m.unread(self.folder,json.loads,data)
            return data
        def add(d):
            with path.open('a') as f:print(json.dumps(dict(direction=d,text='private')),file=f)
        add('IN');self.assertEqual(events(),[])
        add('IN');a=events();self.assertEqual(a[0]['n'],1)
        self.assertNotIn('private',str(a))
        add('OUT');self.assertEqual(events(),a)
        add('IN');self.assertNotEqual(events()[0]['event'],a[0]['event'])

    def test_sms(self):
        def read():return m.unread(self.folder,json.loads)
        def add(d):
            with (self.folder/'demo.txt').open('a') as f:f.write(json.dumps({'direction':d})+'\n')
        add('IN');self.assertEqual(read()['demo'],0)
        add('OUT');self.assertEqual(read()['demo'],0)
        add('IN');self.assertEqual(read()['demo'],1)
        rows=[{'direction':'IN'}]*3
        add('IN')
        with closing(m.db()) as c,c:
            self.assertEqual(m.sms_delta(c,'demo',rows,ack={'n':2,'tail':m.tail(rows,2)}),1)
            self.assertEqual(m.sms_delta(c,'demo',rows,ack={'n':3,'tail':'wrong'}),1)
            self.assertEqual(m.sms_delta(c,'demo',rows,ack={'n':3,'tail':m.tail(rows,3)}),0)
        self.assertEqual(read()['demo'],0)
        self.assertNotIn(b'demo',m.DB.read_bytes())

    def test_empty_inbox(self):
        self.assertEqual(m.unread(self.folder,json.loads),{})
        (self.folder/'new.txt').write_text('{"direction":"IN"}\n')
        self.assertEqual(m.unread(self.folder,json.loads),{'new':1})

    def test_quiet(self):
        s=dict(settings=dict(quiet_enabled=True,quiet_start='21:00',quiet_end='08:00'))
        self.assertTrue(m.quiet(s,'22:00'));self.assertTrue(m.quiet(s,'07:59'))
        self.assertFalse(m.quiet(s,'08:00'))
        s['ring_muted']=True;self.assertTrue(m.quiet(s,'09:00'))

    def test_scoped_caller(self):
        token='a'*32
        tag='a725667a9fb72a73ece0a2df0410448742f22cfd1e142b4cc6380cf0244537cb'
        call=dict(state='ringing',direction='in',token=token,number='3330000042')
        state=dict(ready=True,updated=time.time(),call=call,missed_calls=2)
        for n in ('3330000042','0039 333 0000042','+393330000042','393330000042'):
            self.assertEqual(m.caller_tag(token,n),tag)
        self.assertNotEqual(m.caller_tag('b'*32,call['number']),tag)
        self.assertEqual(m.caller_tag(token,'3330000043'),'e00424797ec5b04900ef2b460db63b1e99fc0ae5923c1475ae60e8d927984afc')
        out=m.line_state(state)
        self.assertNotIn(call['number'],str(out))
        legacy=m.alert_view(out,False)
        self.assertNotIn('caller_tag',legacy)
        self.assertEqual(legacy['missed'],2)
        self.assertEqual(m.alert_view(out,True)['caller_tag'],tag)
        for change in (dict(direction='out'),dict(state='active'),dict(number=None),dict(number='private'),dict(token='')):
            self.assertNotIn('caller_tag',m.line_state(dict(state,call={**call,**change})))

    def test_line(self):
        s=dict(ready=True,updated=time.time(),call=dict(state='ringing',token='a'*32,number='private'),contacts=['private'],history=['private'])
        out=m.line_state(s)
        self.assertEqual(out['state'],'ringing')
        self.assertNotIn('private',str(out))
        s['updated']-=40
        with self.assertRaises(ValueError):m.line_state(s)

    def test_ims(self):
        val=m.ims_readings("Status: 'registered'\n Technology: 'wwan'","SMS service\n Status: 'available'\n Voice service\n   Status: 'unavailable'\n Technology: 'wwan'\n Video Telephony service\n Status: 'available'")
        self.assertEqual(val['voice']['status'],'unavailable')
        self.assertEqual(val['voice']['technology'],'wwan')
        self.assertEqual(val['ims']['status'],'registered')
        self.assertIsNone(m.ims_readings('','')['voice']['status'])

if __name__=='__main__':unittest.main()
