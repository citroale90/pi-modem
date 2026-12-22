import http.client
import json
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from domain import number,settings,quiet_at
from protocol import Frames,packet,scale
from store import Store
from native import Controller
import modem,web
from qmi_voice import Qmi


class Contacts(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/'db'
        self.store=Store(self.path)
    def tearDown(self):
        self.store.close();self.directory.cleanup()
    def test_edit_number_is_atomic_on_collision(self):
        self.store.save_contact({'name':'Anna','number':'+441234567890','favorite':True})
        self.store.save_contact({'name':'Bruno','number':'+33123456789'})
        with self.assertRaises(ValueError):
            self.store.save_contact({'name':'Anna nuova','number':'+33123456789','old_number':'+441234567890'})
        self.assertEqual(len(self.store.contacts()),2)
        self.assertTrue(self.store.contacts()[0]['favorite'])
        self.store.save_contact({'name':'Anna nuova','number':'+441234567891','old_number':'+441234567890','favorite':True})
        self.assertEqual(self.store.contacts()[0]['number'],'+441234567891')
    def test_import_is_atomic_and_preserves_existing(self):
        self.store.save_contact({'name':'Anna','number':'+441234567890'})
        with self.assertRaises(ValueError):
            self.store.import_contacts({'contacts':[{'name':'Bruno','number':'+33123456789'},{'name':'Invalid','number':'ATH;'}]})
        self.assertEqual(len(self.store.contacts()),1)
        result=self.store.import_contacts({'contacts':[{'name':'Replacement','number':'+441234567890'},{'name':'Bruno','number':'+33123456789','favorite':True}]})
        self.assertEqual(result,{'imported':1,'skipped':1})
        self.assertEqual(next(c['name'] for c in self.store.contacts() if c['number']=='+441234567890'),'Anna')
    def test_deletion_preserves_calls_and_missed_count(self):
        call={'token':'fixture','number':'+441234567890','direction':'in','started':1}
        self.store.save_contact({'name':'Anna','number':call['number']})
        self.store.start(call);self.store.end(call,'missed')
        self.assertEqual(self.store.missed(),1)
        self.store.delete_contact({'number':call['number']})
        self.assertEqual(len(self.store.history()),1)
        self.assertEqual(self.store.history()[0]['number'],call['number'])
        self.store.read_history();self.assertEqual(self.store.missed(),0)
    def test_migration_preserves_original_contacts(self):
        import sqlite3
        old=Path(self.directory.name)/'old'
        db=sqlite3.connect(old);db.execute('CREATE TABLE contacts (number TEXT PRIMARY KEY,name TEXT NOT NULL)')
        db.execute('INSERT INTO contacts VALUES (?,?)',('+441234567890','Anna'));db.commit();db.close()
        migrated=Store(old)
        try:self.assertEqual(migrated.contacts(),[{'number':'+441234567890','name':'Anna','favorite':False}])
        finally:migrated.close()


class Tones(unittest.TestCase):
    def test_qmi_burst_is_bound_to_active_target_and_validated(self):
        m=modem.Modem();m.qmi=object()
        with patch.object(modem,'calls',return_value=[{'id':7,'state':3}]),patch.object(modem,'command',return_value={'accepted':True}) as send:
            self.assertEqual(m.tone(7,'#'),{'sent':True,'digit':'#'})
            send.assert_called_once_with(m.qmi,0x28,[(1,b'\x07\x01#')],timeout=3)
            for value in ('123','ATD','',None):
                with self.assertRaises(ValueError):m.tone(7,value)
        with patch.object(modem,'calls',return_value=[{'id':8,'state':3}]),patch.object(modem,'command') as send:
            with self.assertRaises(RuntimeError):m.tone(7,'1')
            send.assert_not_called()
    def test_rejected_tone_is_never_retried(self):
        m=modem.Modem();m.qmi=object()
        with patch.object(modem,'calls',return_value=[{'id':7,'state':3}]),patch.object(modem,'command',return_value={'accepted':False}) as send:
            with self.assertRaises(RuntimeError):m.tone(7,'1')
            self.assertEqual(send.call_count,1)
    def test_supported_messages_mask_and_malformed_reply(self):
        m=modem.Modem();m.qmi=object()
        with patch.object(modem,'command',return_value={'accepted':True,'response_fields':{0x10:'0600000000000007'}}):self.assertTrue(m.dtmf_support())
        with patch.object(modem,'command',return_value={'accepted':True,'response_fields':{0x10:'060000'}}):self.assertFalse(m.dtmf_support())


class Validation(unittest.TestCase):
    def test_numbers_and_injection(self):
        self.assertEqual(number('333 000 0045'),'+393330000045')
        self.assertEqual(number('0044 1234567890'),'+441234567890')
        self.assertEqual(number('112'),'112')
        for value in ('ATD123;','+123; ATH','$(id)','123\rATH',None,'1'):
            with self.assertRaises(ValueError):number(value)

    def test_settings(self):
        for value in ({'speaker_volume':101},{'microphone_gain':True},{'quiet_start':'24:00'},{'unknown':1}):
            with self.assertRaises(ValueError):settings(value)
        config=settings({'quiet_start':'21:00','quiet_end':'09:00'})
        for clock in ('21:00','23:59','00:00','08:59'):self.assertTrue(quiet_at(config,clock))
        for clock in ('09:00','20:59'):self.assertFalse(quiet_at(config,clock))
        self.assertFalse(quiet_at(settings({'quiet_start':'21:00','quiet_end':'21:00'}),'23:00'))

    def test_fragmented_audio(self):
        data=struct.pack('<II',1,320)+bytes(320)+struct.pack('<II',0,0)
        decoder=Frames(sdk=True);frames=[]
        for byte in data:frames+=decoder.feed(bytes([byte]))
        self.assertEqual(frames,[(1,bytes(320))]);self.assertTrue(decoder.ended)
        decoder=Frames();data=packet(b'M',bytes(640));self.assertEqual(decoder.feed(data[:6]),[])
        self.assertEqual(decoder.feed(data[6:]),[(b'M',bytes(640))])
        with self.assertRaises(ValueError):Frames(sdk=True).feed(struct.pack('<II',1,65536))
        self.assertEqual(struct.unpack('<hh',scale(struct.pack('<hh',30000,-30000),2)),(32767,-32768))

    def test_qmi_layout_and_private_number(self):
        qmi = SimpleNamespace(ended_call_ids=set())
        response={'accepted':True,'response_fields':{0x10:bytes([1,7,2,2,2,4,0,0]).hex(),0x11:(bytes([1,7,0,10])+b'3330000045').hex()}}
        with patch.object(modem,'command',return_value=response):
            self.assertEqual(modem.calls(qmi)[0]['number'],'3330000045')
        response['response_fields'][0x11]=(bytes([1,7,1,10])+b'3330000045').hex()
        with patch.object(modem,'command',return_value=response):self.assertIsNone(modem.calls(qmi)[0]['number'])
        response['response_fields'][0x10]='0201'
        with patch.object(modem,'command',return_value=response):
            with self.assertRaises(RuntimeError):modem.calls(qmi)

    def test_end_is_success_when_remote_already_ended(self):
        m=modem.Modem();m.qmi=object()
        with patch.object(modem,'command',return_value={'accepted':False}),patch.object(modem,'calls',return_value=[]):
            m.end(7)
        with patch.object(modem,'command',return_value={'accepted':False}),patch.object(modem,'calls',return_value=[{'id':7,'state':3}]):
            with self.assertRaises(RuntimeError):m.end(7)


class FakeModem:
    def __init__(self):self.qmi=object();self.ended=[];self.answered=[];self.dials=[]
    def dial(self,value):self.dials.append(value);return 7
    def answer(self,value):self.answered.append(value)
    def end(self,value):self.ended.append(value)
    def tone(self,identity,digit):return {'sent':True,'digit':digit}


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.media_patch=patch('native.check_browser',return_value=True);self.media_patch.start()
        self.end_patch=patch('native.close_browser');self.end_browser=self.end_patch.start()
        self.directory=tempfile.TemporaryDirectory();self.store=Store(Path(self.directory.name)/'db')
        self.controller=Controller(self.store);self.controller.modem=FakeModem();self.controller.ready=True;self.controller.audio_service_ready=True
    def tearDown(self):self.store.close();self.directory.cleanup();self.media_patch.stop();self.end_patch.stop()
    def incoming(self):
        self.controller.track(dict(id=7,state=2,type=2,direction=2,mode=4,number='+393330000045'))
        return self.controller.call['token']
    def test_stale_action_never_hangs_up(self):
        self.incoming()
        with self.assertRaises(ValueError):self.controller.action('hangup',{'token':'stale'})
        self.assertEqual(self.controller.modem.ended,[])
    def test_tones_require_selected_active_owned_call(self):
        token=self.incoming();self.controller.dtmf_available=True
        with self.assertRaises(ValueError):self.controller.action('dtmf',{'token':token,'digit':'1'})
        self.controller.call.update(state='active',owned=True)
        with self.assertRaises(ValueError):self.controller.action('dtmf',{'token':'stale','digit':'1'})
        self.assertEqual(self.controller.action('dtmf',{'token':token,'digit':'1'}),{'sent':True,'digit':'1'})
    def test_hangup_only_selected_call(self):
        token=self.incoming();self.controller.action('hangup',{'token':token})
        self.assertEqual(self.controller.modem.ended,[7]);self.assertIsNone(self.controller.call)
        self.assertEqual(self.store.history()[0]['outcome'],'rejected')
    def test_answer_does_not_open_microphone_before_connected(self):
        token=self.incoming();self.controller.action('answer',{'token':token,'media_session':'test-session'})
        self.assertEqual(self.controller.modem.answered,[7]);self.assertIsNone(self.controller.audio)
    def test_ringback_requires_remote_alerting_and_stops_on_answer(self):
        current=[dict(id=7,state=1,type=2,direction=1,mode=4)]
        self.controller.track(current[0]);self.assertFalse(self.controller.call['remote_ringing'])
        self.controller.last_data_check=__import__('time').monotonic()
        with patch('native.calls',return_value=current),patch('native.ringer_available',return_value=False):
            for state,expected in [(4,False),(5,True),(3,False),(6,False)]:
                current[0]['state']=state;self.controller.poll();self.assertEqual(self.controller.call['remote_ringing'],expected)
    def test_incoming_waiting_is_never_outgoing_ringback(self):
        for state in [2,5,7]:
            self.controller.track(dict(id=7,state=state,type=2,direction=2,mode=4));self.assertFalse(self.controller.call['remote_ringing'])
    def test_duplicate_dial_is_blocked(self):
        with patch('native.calls',return_value=[]):
            self.controller.action('dial',{'number':'3330000045','media_session':'test-session'})
            with self.assertRaises(RuntimeError):self.controller.action('dial',{'number':'3330000045','media_session':'test-session'})
        self.assertEqual(self.controller.modem.dials,['+393330000045'])
    def test_uncertain_dial_is_not_retried(self):
        with patch('native.calls',return_value=[]),patch.object(self.controller.modem,'dial',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):self.controller.action('dial',{'number':'3330000045','media_session':'test-session'})
            with self.assertRaises(RuntimeError):self.controller.action('dial',{'number':'3330000045','media_session':'test-session'})
    def test_expired_dial_cannot_take_ownership_of_another_call(self):
        current = [dict(id=8, state=1, type=2, direction=1, mode=4, number='+393330000046')]
        with patch('native.time.monotonic', return_value=100), patch('native.calls', return_value=[]), \
             patch.object(self.controller.modem, 'dial', side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.controller.action('dial', {'number':'3330000045', 'media_session':'test-session'})
        with patch('native.time.monotonic', return_value=131), patch('native.calls', return_value=current), \
             patch('native.check_browser', return_value=False), patch('native.subprocess_run_network', return_value={}):
            self.controller.poll()
        self.assertIsNone(self.controller.pending_number)
        self.assertFalse(self.controller.call['owned'])
        self.assertEqual(self.controller.modem.ended, [])

    def test_restart_marks_unfinished_history(self):
        self.incoming();self.store.close();self.store=Store(Path(self.directory.name)/'db')
        self.assertEqual(self.store.history()[0]['outcome'],'interrupted')
    def test_call_without_browser_never_dials(self):
        with patch('native.calls',return_value=[]):
            with self.assertRaises(RuntimeError):self.controller.action('dial',{'number':'3330000045'})
        self.assertEqual(self.controller.modem.dials,[])
    def test_media_secret_is_not_exposed_in_status(self):
        self.incoming();self.controller.call['_media_session']='secret';self.controller.publish()
        self.assertNotIn('_media_session',self.controller.status()['call'])
    def test_audio_route_is_restored_after_targeted_hangup(self):
        self.incoming();self.controller.route_dirty=True;order=[]
        self.controller.modem.end=lambda identity:order.append(('end',identity))
        with patch('native.control',side_effect=lambda name,value=None:(order.append((name,value)) or '0')):
            self.controller.finish('completed',hangup=True)
        self.assertEqual(order,[('end',7),('CAUDIOMODE',0),('CAUDIOMODE',None)])
        self.assertFalse(self.controller.route_dirty)

    def test_remote_disconnecting_is_published_before_slow_audio_cleanup(self):
        token=self.incoming();self.controller.call.update(connected=123,owned=True,_media_session='selected-session')
        self.controller.publish();observed=[]
        def cleanup():
            observed.append(self.controller.status()['call'])
            self.assertEqual(self.store.history()[0]['outcome'],'completed')
        current=[dict(id=7,state=8,type=2,direction=2,mode=4)]
        with patch('native.calls',return_value=current),patch.object(self.controller,'stop_audio',side_effect=cleanup),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();self.controller.poll()
        self.assertEqual(observed,[None]);self.assertIsNone(self.controller.call)
        self.assertEqual(len(self.store.history()),1)
        self.end_browser.assert_called_once_with('selected-session')
        self.assertEqual(self.controller.modem.ended,[])

    def test_remote_end_or_disappearance_closes_only_its_browser_session(self):
        for state in [9,None]:
            self.incoming();self.controller.call.update(connected=123,_media_session='selected-session')
            current=[] if state is None else [dict(id=7,state=state,type=2,direction=2,mode=4)]
            with patch('native.calls',return_value=current),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):self.controller.poll()
            self.assertIsNone(self.controller.status()['call'])
        self.assertEqual(self.end_browser.call_count,2);self.assertEqual(self.controller.modem.ended,[])

    def test_release_indication_wins_over_stale_active_poll(self):
        self.incoming()
        self.controller.call.update(connected=123, owned=True, _media_session='selected-session')
        qmi = Qmi.__new__(Qmi)
        qmi.ended_call_ids = set()
        qmi.live_voice_ids = {7}
        qmi.speech = {7: {'network_codec': 'AMR-WB'}}
        self.controller.modem.qmi = qmi
        response = {'accepted': True, 'response_fields': {0x10: '0107030202040000'}}
        qmi.record_call_status(bytes([1, 7, 8, 2, 2, 4, 0, 0]))
        self.assertNotIn(7, qmi.speech)
        self.assertNotIn(7, qmi.live_voice_ids)

        with patch('modem.command', return_value=response), patch('native.subprocess_run_network', return_value={}):
            self.controller.poll()
            response['response_fields'][0x10] = '00'
            self.controller.poll()
            response['response_fields'][0x10] = '0107030202040000'
            self.controller.poll()
            self.assertIsNone(self.controller.status()['call'])
            self.assertEqual(len(self.store.history()), 1)
            self.assertEqual(self.store.history()[0]['outcome'], 'completed')
            self.end_browser.assert_called_once_with('selected-session')
            self.assertEqual(self.controller.modem.ended, [])

            qmi.record_call_status(bytes([1, 7, 2, 2, 2, 4, 0, 0]))
            response['response_fields'][0x10] = '0107020202040000'
            self.controller.poll()
            self.assertEqual(self.controller.call['state'], 'ringing')

    def test_failed_local_hangup_keeps_selected_call_for_retry(self):
        token=self.incoming()
        with patch.object(self.controller.modem,'end',side_effect=RuntimeError('busy')):
            with self.assertRaises(RuntimeError):self.controller.finish('completed',hangup=True)
        self.assertEqual(self.controller.call['token'],token);self.end_browser.assert_not_called()

    def active_audio(self):
        self.incoming();self.controller.call.update(owned=True,_media_session='test-session')
        stream=type('FakeAudio',(),{})();stream.connected=threading.Event();stream.stop=threading.Event();stream.error=None;stream.closed=False;stream.muted=False
        stream.transmitted=0;stream.received=0;stream.latency=lambda:{}
        stream.close=lambda:setattr(stream,'closed',True)
        self.controller.audio_factory=lambda *a,**k:stream
        current=[dict(id=7,state=3,type=2,direction=2,mode=4)]
        clock={'now':100};commands=[]
        def control(name,value=None):
            commands.append((name,value))
            if name=='CPCMREGMODE' and value==1:stream.connected.set()
            return '1' if name=='CPCMREG' and value is None else '0'
        return stream,current,clock,commands,control

    def test_audio_uses_two_ready_observations_without_fixed_two_second_wait(self):
        stream,current,clock,commands,control=self.active_audio()
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=control),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();self.assertFalse(stream.connected.is_set())
            clock['now']=100.2;self.controller.poll();self.assertNotIn(('CPCMREGMODE',1),commands)
            clock['now']=100.45;self.controller.poll()
        self.assertTrue(stream.connected.is_set());self.assertEqual(self.controller.call['audio_start_method'],'modem_ready')
        self.assertLess(self.controller.call['audio_start_ms'],1000)
        self.assertEqual(commands[-3:],[('CAUDIOMODE',1),('CPCMREG',0),('CPCMREGMODE',1)])

    def test_zero_legacy_registration_no_longer_discards_two_seconds(self):
        stream,current,clock,commands,control=self.active_audio()
        def idle_legacy(name,value=None):
            if name=='CPCMREG' and value is None:return '0'
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=idle_legacy),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.15;self.controller.poll();self.assertFalse(stream.connected.is_set())
            clock['now']=100.3;self.controller.poll()
        self.assertTrue(stream.connected.is_set());self.assertEqual(self.controller.call['audio_start_method'],'native_handover')
        self.assertLess(self.controller.call['audio_start_ms'],500)

    def test_readiness_query_failure_cannot_impose_a_two_second_delay(self):
        stream,current,clock,commands,control=self.active_audio()
        def query_failure(name,value=None):
            if name=='CPCMREG' and value is None:raise RuntimeError('Readiness unavailable')
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=query_failure),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.3;self.controller.poll()
        self.assertTrue(stream.connected.is_set());self.assertEqual(self.controller.call['audio_start_method'],'native_handover')

    def test_explicit_early_refusal_has_one_compatible_retry_and_no_redial(self):
        stream,current,clock,commands,control=self.active_audio();attempts=[]
        def early_refusal(name,value=None):
            if name=='CPCMREG' and value is None:return '0'
            if name=='CPCMREGMODE' and value==1:
                attempts.append(clock['now'])
                if len(attempts)==1:raise modem.AudioControlRejected('Not ready yet')
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=early_refusal),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.3;self.controller.poll()
            self.assertEqual(self.controller.call['audio_phase'],'waiting_modem');self.assertFalse(stream.connected.is_set())
            clock['now']=101;self.controller.poll();self.assertEqual(len(attempts),1)
            clock['now']=102.1;self.controller.poll()
        self.assertEqual(len(attempts),2);self.assertTrue(stream.connected.is_set())
        self.assertEqual(self.controller.call['audio_start_method'],'compatibility_retry');self.assertEqual(self.controller.modem.dials,[])

    def test_ambiguous_transport_failure_is_not_retried(self):
        stream,current,clock,commands,control=self.active_audio()
        def failed(name,value=None):
            if name=='CPCMREG' and value is None:return '0'
            if name=='CPCMREGMODE' and value==1:raise TimeoutError('Ambiguous control timeout')
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=failed),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.3
            with self.assertRaises(TimeoutError):self.controller.poll()
        self.assertNotIn('_audio_retry_after',self.controller.call)

    def test_second_explicit_refusal_is_terminal_not_an_endless_retry(self):
        stream,current,clock,commands,control=self.active_audio();attempts=[]
        def refused(name,value=None):
            if name=='CPCMREG' and value is None:return '0'
            if name=='CPCMREGMODE' and value==1:
                attempts.append(clock['now']);raise modem.AudioControlRejected('Not ready')
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=refused),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.3;self.controller.poll();clock['now']=102.1
            with self.assertRaises(modem.AudioControlRejected):self.controller.poll()
        self.assertEqual(len(attempts),2);self.assertEqual(self.controller.modem.dials,[])

    def test_starting_state_is_published_before_the_sdk_control_returns(self):
        stream,current,clock,commands,control=self.active_audio();observed=[]
        def delayed(name,value=None):
            if value is not None:observed.append(self.controller.status()['call']['audio_phase'])
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=delayed),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.2;self.controller.poll();clock['now']=100.45;self.controller.poll()
        self.assertEqual(observed,['starting']*3)

    def test_cancel_during_warmup_does_not_enable_native_audio(self):
        stream,current,clock,commands,control=self.active_audio()
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=control),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();self.controller.action('hangup',{'token':self.controller.call['token']})
        self.assertTrue(stream.closed);self.assertIsNone(self.controller.call);self.assertNotIn(('CPCMREGMODE',1),commands);self.assertEqual(self.controller.modem.ended,[7])

    def test_transient_registration_does_not_trigger_an_immediate_handover(self):
        stream,current,clock,commands,control=self.active_audio();ready={'value':'1'}
        def query(name,value=None):
            if name=='CPCMREG' and value is None:return ready['value']
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=query),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.1;self.controller.poll();self.assertFalse(stream.connected.is_set())
            ready['value']='0';clock['now']=100.2;self.controller.poll();self.assertFalse(stream.connected.is_set())
            clock['now']=100.35;self.controller.poll()
        self.assertTrue(stream.connected.is_set());self.assertEqual(self.controller.call['audio_start_method'],'native_handover')

    def test_refused_early_start_can_be_cancelled_before_retry(self):
        stream,current,clock,commands,control=self.active_audio()
        def reject(name,value=None):
            if name=='CPCMREG' and value is None:return '0'
            if name=='CPCMREGMODE' and value==1:raise modem.AudioControlRejected('Not ready')
            return control(name,value)
        with patch('native.calls',return_value=current),patch('native.time.monotonic',side_effect=lambda:clock['now']),patch('native.control',side_effect=reject),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]}):
            self.controller.poll();clock['now']=100.3;self.controller.poll()
            self.controller.action('hangup',{'token':self.controller.call['token']})
        self.assertTrue(stream.closed);self.assertIsNone(self.controller.call);self.assertEqual(self.controller.modem.ended,[7])


class HTTP(unittest.TestCase):
    def setUp(self):
        self.server=web.ThreadingHTTPServer(('127.0.0.1',0),web.Handler);self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever);self.thread.start()
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
    def post(self,body,headers):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        conn.request('POST','/api/dial',body=body,headers=headers);response=conn.getresponse();code=response.status;response.read();conn.close();return code
    def test_cross_origin_cannot_dial(self):
        with patch.object(web,'rpc') as rpc:
            code=self.post('{"number":"3330000045"}',{'Host':'localhost','Origin':'https://evil.example','Content-Type':'application/json','X-Telephone-UI':'1'})
            self.assertEqual(code,403);rpc.assert_not_called()
    def test_request_requires_same_origin_ui_header(self):
        with patch.object(web,'rpc') as rpc:
            self.assertEqual(self.post('{}',{'Host':'localhost','Content-Type':'application/json'}),403);rpc.assert_not_called()
    def test_valid_request_and_oversized_body(self):
        headers={'Host':'localhost','Origin':'https://localhost','Content-Type':'application/json','X-Telephone-UI':'1','X-Request-ID':'abc-123'}
        with patch.object(web,'rpc',return_value={'started':True}) as rpc:
            self.assertEqual(self.post('{"number":"3330000045"}',headers),200)
            rpc.assert_called_once_with('dial',{'number':'3330000045'},'abc-123')
            self.assertEqual(self.post('x'*8193,headers),413)
    def test_all_page_assets_are_served(self):
        from html.parser import HTMLParser
        class Assets(HTMLParser):
            def __init__(self):super().__init__();self.urls=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if tag=='script' and attrs.get('src'):self.urls.append(attrs['src'])
                if tag=='link' and attrs.get('rel')=='stylesheet':self.urls.append(attrs['href'])
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        conn.request('GET','/?embedded=1',headers={'Host':'localhost'})
        response=conn.getresponse();self.assertEqual(response.status,200)
        assets=Assets();assets.feed(response.read().decode())
        self.assertTrue(assets.urls)
        for asset in assets.urls:
            conn.request('GET','/'+asset,headers={'Host':'localhost'})
            response=conn.getresponse();self.assertEqual(response.status,200,asset)
            self.assertTrue(response.read(),asset)
        conn.request('GET','/../app/native.py',headers={'Host':'localhost'})
        response=conn.getresponse();self.assertEqual(response.status,404);response.read();conn.close()

    def test_document_and_status_share_the_installed_frontend_build(self):
        import re
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        conn.request('GET','/?embedded=1',headers={'Host':'localhost'})
        response=conn.getresponse();body=response.read().decode()
        revision=re.search(r'name="telephone-build" content="([a-f0-9]{64})"',body).group(1)
        state={'ready':True,'audio_service_ready':True,'version':'same-version','call':None}
        with patch.object(web,'rpc',return_value=state):
            conn.request('GET','/api/status',headers={'Host':'localhost'})
            response=conn.getresponse();self.assertEqual(response.getheader('Cache-Control'),'no-store');value=json.loads(response.read())
        self.assertEqual(value['web_build'],revision);self.assertNotIn('web_build',state)
        self.assertNotIn('__TELEPHONE_BUILD__',body);conn.close()

    def test_changed_assets_are_detected_even_with_the_same_release_version(self):
        with tempfile.TemporaryDirectory() as directory:
            before=Path(directory)/'before';after=Path(directory)/'after';before.mkdir();after.mkdir()
            for name in web.ASSETS:
                (before/name).write_text('same-version '+name)
                (after/name).write_text('same-version '+name)
            self.assertEqual(web.asset_build(str(before)),web.asset_build(str(after)))
            (after/'rtc.js').write_text('same-version corrected audio')
            self.assertNotEqual(web.asset_build(str(before)),web.asset_build(str(after)))

    def test_standalone_page_routes_to_persistent_dashboard(self):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        conn.request('GET','/',headers={'Host':'localhost'})
        response=conn.getresponse();self.assertEqual(response.status,302);self.assertEqual(response.getheader('Location'),'/?view=telephone');response.read();conn.close()


if __name__=='__main__':unittest.main()
