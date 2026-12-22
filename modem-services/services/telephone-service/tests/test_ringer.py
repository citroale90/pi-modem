import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import ringer
from native import Controller
from store import Store


class CardDetection(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory();self.path=Path(self.root.name)
        self.sys=self.path/'sys';self.dev=self.path/'snd';self.sys.mkdir();self.dev.mkdir()
        self.mocks=[patch.object(ringer,'SOUND_SYS',self.sys),patch.object(ringer,'SOUND_DEV',self.dev),patch.dict(os.environ,{'TELEPHONE_RING_DEVICE':'auto'})]
        for p in self.mocks:p.start()
    def tearDown(self):
        for p in reversed(self.mocks):p.stop()
        self.root.cleanup()
    def card(self,index,identity,playback=True):
        p=self.sys/f'card{index}';p.mkdir();(p/'id').write_text(identity+'\n')
        if playback:(self.dev/f'pcmC{index}D0p').touch()
    def test_sysfs_detects_renumbered_card_with_masked_proc(self):
        self.card(0,'vc4hdmi0');self.card(4,'sndrpigooglevoi')
        self.assertEqual(ringer.sound_device(),'plughw:sndrpigooglevoi,0')
    def test_capture_only_card_is_not_a_ringer(self):
        self.card(0,'sndrpigooglevoi',False)
        self.assertIsNone(ringer.sound_device())
    def test_hdmi_is_not_silently_chosen(self):
        self.card(0,'vc4hdmi0');self.assertIsNone(ringer.sound_device())
    def test_asset_required_for_available(self):
        self.card(0,'sndrpigooglevoi')
        with patch.object(ringer,'ASSET',self.path/'missing'):self.assertFalse(ringer.available())


class FakeRinger:
    instances=[]
    def __init__(self,preferences,max_seconds=None):
        self.preferences=preferences;self.max_seconds=max_seconds;self.stop=threading.Event();self.error=None;self.closed=False
        self.instances.append(self)
    def close(self):self.stop.set();self.closed=True


class LocalPreview(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory();self.store=Store(Path(self.root.name)/'db')
        self.controller=Controller(self.store);self.controller.modem=type('Modem',(),{'qmi':object()})()
        self.controller.ready=True;self.controller.audio_service_ready=True
        self.mocks=[patch('native.Ringer',FakeRinger),patch('native.ringer_available',return_value=True),patch('native.calls',return_value=[]),patch('native.check_browser',return_value=True),patch('native.subprocess_run_network',return_value={'connected':True,'addresses':[]})]
        for p in self.mocks:p.start()
        FakeRinger.instances=[]
    def tearDown(self):
        self.controller.stop_ring_test()
        for p in reversed(self.mocks):p.stop()
        self.store.close();self.root.cleanup()
    def test_preview_is_bounded_does_not_save_and_ignores_quiet_hours(self):
        self.controller.preferences['quiet_enabled']=True
        before=dict(self.controller.preferences)
        result=self.controller.action('ring_test',{'volume':65})
        self.assertEqual(result['state'],'playing');self.assertEqual(self.controller.ring_test.max_seconds,4)
        self.assertEqual(self.controller.ring_test.preferences['ring_volume'],65);self.assertEqual(self.controller.preferences,before)
        self.assertIsNone(self.controller.call)
    def test_volume_is_validated(self):
        for volume in (0,-1,101,True,'65',None):
            with self.assertRaises(ValueError):self.controller.action('ring_test',{'volume':volume})
        self.assertEqual(len(FakeRinger.instances),0)
    def test_active_modem_call_and_duplicate_test_are_rejected(self):
        with patch('native.calls',return_value=[{'state':2}]):
            with self.assertRaises(RuntimeError):self.controller.action('ring_test',{'volume':40})
        self.controller.action('ring_test',{'volume':40})
        with self.assertRaises(RuntimeError):self.controller.action('ring_test',{'volume':40})
    def test_stale_stop_token_cannot_stop_another_test(self):
        result=self.controller.action('ring_test',{'volume':40});test=self.controller.ring_test
        with self.assertRaises(ValueError):self.controller.action('ring_test_stop',{'token':'stale'})
        self.assertFalse(test.closed)
        self.controller.action('ring_test_stop',{'token':result['token']});self.assertTrue(test.closed);self.assertEqual(self.controller.ring_test_state['state'],'stopped')
    def test_preview_expiration_and_error_are_visible_and_release_player(self):
        self.controller.action('ring_test',{'volume':40});test=self.controller.ring_test
        self.controller.ring_test_state['ends_at']=time.time()-1;self.controller.service_ring_test()
        self.assertTrue(test.closed);self.assertEqual(self.controller.ring_test_state['state'],'completed')
        self.controller.action('ring_test',{'volume':40});test=self.controller.ring_test
        test.error='Speaker busy';test.stop.set();self.controller.service_ring_test()
        self.assertEqual(self.controller.ring_test_state['state'],'error');self.assertEqual(self.controller.ringer_error,'Speaker busy')
        self.assertIsNone(self.controller.error);self.assertTrue(self.controller.ready)
    def test_incoming_call_preempts_preview(self):
        self.controller.preferences['quiet_enabled']=False
        self.controller.action('ring_test',{'volume':40});test=self.controller.ring_test
        incoming=dict(id=7,state=2,type=2,direction=2,mode=4,number=None)
        with patch('native.calls',return_value=[incoming]):self.controller.poll()
        self.assertTrue(test.closed);self.assertIsNone(self.controller.ring_test);self.assertEqual(self.controller.call['state'],'ringing')
        self.assertIsNotNone(self.controller.ring);self.controller.ring.close();self.controller.ring=None
    def test_local_failure_keeps_browser_ringer_enabled(self):
        self.controller.preferences['quiet_enabled']=False
        incoming=dict(id=7,state=2,type=2,direction=2,mode=4,number=None)
        with patch('native.calls',return_value=[incoming]):
            self.controller.poll();failed=self.controller.ring;failed.error='Speaker busy';failed.stop.set();self.controller.poll()
        self.assertFalse(self.controller.ring_muted);self.assertEqual(self.controller.ringer_error,'Speaker busy');self.assertTrue(self.controller.ready);self.assertIsNone(self.controller.ring)


class PlayerLifecycle(unittest.TestCase):
    def test_timer_closes_aplay_without_modem_polling(self):
        # The decoder waits just as a live ring does; the independent timer must
        # stop playback even when the QMI owner is unavailable or busy.
        class Process:
            def __init__(self,*a,**k):self.stdin=io.BytesIO();self.stderr=io.BytesIO();self.code=None
            def poll(self):return self.code
            def terminate(self):self.code=-15
            def kill(self):self.code=-9
            def wait(self,timeout=None):return self.code
        def play(player):player.stop.wait(5)
        with patch.object(ringer,'sound_device',return_value='plughw:sndrpigooglevoi,0'),patch.object(ringer.ASSET.__class__,'is_file',return_value=True),patch.object(ringer.subprocess,'Popen',Process),patch.object(ringer.Ringer,'play',play):
            player=ringer.Ringer({'ring_volume':40},max_seconds=.03)
            self.assertTrue(player.stop.wait(.5));player.close()
            self.assertFalse(player.thread.is_alive());self.assertIsNotNone(player.process.poll());self.assertTrue(player.process.stdin.closed)



class PreviewHTTPtoIPC(unittest.TestCase):
    """Exercise the real HTTP/Unix-socket boundary, not a mocked RPC wrapper."""
    def setUp(self):
        import native, web
        self.native=native;self.web=web
        self.root=tempfile.TemporaryDirectory();self.path=str(Path(self.root.name)/'control.sock')
        self.records=[]
        class Receiver:
            stop=threading.Event()
            def submit(inner,action,data,identity):
                self.records.append((action,data,identity))
                return {'token':'preview-token','state':'playing' if action=='ring_test' else 'stopped'}
        self.receiver=Receiver();self.receiver.stop=threading.Event()
        self.patches=[patch.object(native,'IPC',self.path),patch.object(web,'IPC',self.path)]
        for p in self.patches:p.start()
        self.worker=threading.Thread(target=native.serve,args=(self.receiver,),daemon=True);self.worker.start()
        until=time.monotonic()+2
        while not Path(self.path).exists() and time.monotonic()<until:time.sleep(.005)
        self.server=web.ThreadingHTTPServer(('127.0.0.1',0),web.Handler);self.server.daemon_threads=True
        self.http=threading.Thread(target=self.server.serve_forever);self.http.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.http.join();self.receiver.stop.set();self.worker.join(timeout=2)
        for p in reversed(self.patches):p.stop()
        self.root.cleanup()
    def post(self,path,data,origin='https://localhost'):
        import http.client,json
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        c.request('POST',path,json.dumps(data),{'Host':'localhost','Origin':origin,'Content-Type':'application/json','X-Telephone-UI':'1','X-Request-ID':'preview-123'})
        r=c.getresponse();result=(r.status,json.loads(r.read()));c.close();return result
    def test_preview_start_and_stop_reach_the_allowed_native_actions(self):
        self.assertEqual(self.post('/api/ring-test',{'volume':40})[0],200)
        self.assertEqual(self.records[-1],('ring_test',{'volume':40},'preview-123'))
        self.assertEqual(self.post('/api/ring-test/stop',{'token':'preview-token'})[0],200)
        self.assertEqual(self.records[-1][0],'ring_test_stop')
    def test_other_origin_cannot_play_local_audio(self):
        self.assertEqual(self.post('/api/ring-test',{'volume':40},origin='https://other.example')[0],403)
        self.assertEqual(self.records,[])

if __name__=='__main__':unittest.main()
