"""Single owner of voice operations. Web process reaches only this small IPC API."""
import collections
import concurrent.futures
import datetime
import fcntl
import json
import logging
import os
import queue
import re
import signal
import socket
import struct
import threading
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo
from audio import Audio, check_browser, close_browser
from ringer import Ringer, available as ringer_available, sound_device
from domain import number, quiet_at, dtmf
from modem import Modem, calls, control, AudioControlRejected, VoiceOperationRejected
from store import Store

IPC = '/run/telephone-service/control.sock'
STATES = {1:'dialing',2:'ringing',3:'active',4:'dialing',5:'dialing',6:'held',7:'ringing',8:'ending'}


class Controller:
    def __init__(self, store, modem_factory=Modem, audio_factory=Audio):
        self.store = store
        self.preferences = store.preferences()
        self.modem_factory = modem_factory
        self.audio_factory = audio_factory
        self.modem = None
        self.audio = None
        self.ring = None
        self.ring_test = None
        self.ring_test_state = None
        self.ringer_error = None
        self.local_ring_failed = False
        self.call = None
        self.ready = False
        self.audio_service_ready = False
        self.error = None
        self.muted = False
        self.ring_muted = False
        self.route_dirty = False
        self.last_route_restore = 0
        self.stop = threading.Event()
        self.requests = queue.Queue(maxsize=32)
        self.lock = threading.Lock()
        self.public = {}
        self.request_cache = collections.OrderedDict()
        self.last_media_check = 0
        self.last_session_check = 0
        self.dial_uncertain_until = 0
        self.pending_number = None
        self.pending_session = None
        self.last_data_check = 0
        self.data = {'connected':False,'addresses':[]}
        self.dtmf_available = False
        self.publish()

    def publish(self):
        self.service_ring_test()
        current = {k:v for k,v in self.call.items() if not k.startswith('_')} if self.call else None
        if current:
            self.capture_codec()
            current.update({k:self.call[k] for k in ('network_codec','encoder_rate') if k in self.call})
            if self.call.get('_transfer_until',0)>time.monotonic() and current['state']=='active':
                current['transfer_id']=self.call['_transfer_id']
            current.update(audio_ready=bool(self.audio and self.audio.connected.is_set()), muted=self.muted,
                           audio_tx_bytes=self.audio.transmitted if self.audio else 0,
                           audio_rx_bytes=self.audio.received if self.audio else 0,
                           audio_latency=self.audio.latency() if self.audio else None)
        if getattr(self,'_book',None) is None:
            self._book=self.store.contacts()
            self._revision=uuid.uuid4().hex
        value = dict(ready=self.ready, audio_service_ready=self.audio_service_ready, error=self.error, call=current,
                     ringer_available=ringer_available(), ringer_device=sound_device(), ringer_error=self.ringer_error,
                     ring_test=self.ring_test_state, settings=self.preferences, contacts=self._book, book=self._revision, history=self.store.history(),
                     data=self.data, ring_muted=self.ring_muted, missed_calls=self.store.missed(), dtmf_available=self.dtmf_available, updated=time.time(), version='2.7.1',
                     audio_transport='internal-alsa' if getattr(self.modem,'internal',None) else 'usb-pcm' if getattr(self.modem,'usb_pcm',None) else 'sdk' if self.ready else None)
        with self.lock:
            self.public = value

    def capture_codec(self):
        if self.call:
            info=getattr(getattr(self.modem,'qmi',None),'speech',None)
            if isinstance(info,dict) and self.call['id'] in info:
                self.call.update(info[self.call['id']])

    def status(self):
        with self.lock:
            return self.public

    def submit(self, action, data, identity):
        if action == 'status':
            value=self.status()
            if data.get('book') in ('omit',value.get('book')) and data.get('book'):
                return {k:v for k,v in value.items() if k!='contacts'}
            return value
        if not isinstance(identity,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,64}',identity):
            raise ValueError('Identificatore non valido')
        future = concurrent.futures.Future()
        try:
            self.requests.put_nowait((action,data,identity,time.monotonic()+10,future))
        except queue.Full:
            raise RuntimeError('Servizio occupato, attendi')
        try:
            return future.result(timeout=12)
        except concurrent.futures.TimeoutError:
            raise RuntimeError('Operazione in corso: controlla lo stato senza ripetere la chiamata')

    def selected(self, data):
        if not self.call or data.get('token') != self.call['token']:
            raise ValueError('La chiamata è cambiata: aggiorna il pannello')
        return self.call

    def stop_ring_test(self, result='stopped'):
        if not self.ring_test:
            return
        test = self.ring_test
        self.ring_test = None
        test.close()
        self.ringer_error = test.error
        self.ring_test_state = {**self.ring_test_state, 'state':'error' if test.error else result, 'error':test.error}

    def service_ring_test(self):
        if self.ring_test and (self.ring_test.stop.is_set() or time.time() >= self.ring_test_state['ends_at']):
            self.stop_ring_test('completed')

    def stop_audio(self):
        self.stop_ring_test()
        if self.audio:
            try:
                if not getattr(self.modem,'internal',None):
                    control('CPCMREG' if getattr(self.modem,'usb_pcm',None) else 'CPCMREGMODE',0)
            except Exception:
                logging.info('Audio ended before native disable; closing stream')
            self.audio.close()
            self.audio = None
        if self.ring:
            self.ring.close()
            self.ring = None

    def restore_route(self):
        if self.route_dirty:
            self.last_route_restore=time.monotonic()
            try:
                control('CAUDIOMODE',0)
                if control('CAUDIOMODE').strip()!='0':
                    raise RuntimeError('Audio route did not return to idle')
                self.route_dirty=False
            except Exception:
                logging.warning('Audio route restore pending network call completion')

    def finish(self, outcome, hangup=False):
        ended=self.call
        if ended:
            if hangup:self.modem.end(ended['id'])
            if self.audio:
                try:
                    v=self.audio.latency()
                    ended['_quality']={k:v[k] for k in ('tx_counts','tx_mean_age_ms','tx_peak_depth','tx_close_arrivals','tx_peak_age_ms','tx_discarded_frames','gaps','pcm_rate','pcm_fallback') if k in v}
                    ended['_quality'].update(network_codec=ended.get('network_codec'), encoder_rate=ended.get('encoder_rate'),
                                             tx_bytes=self.audio.transmitted,rx_bytes=self.audio.received,
                                             start_ms=ended.get('audio_start_ms'))
                except Exception:
                    logging.warning('Metriche audio non disponibili')
            self.store.end(ended,outcome)
        info=getattr(getattr(self.modem,'qmi',None),'speech',None)
        if ended and isinstance(info,dict):info.pop(ended['id'],None)
        self.call = None
        self.muted = False
        self.ring_muted = False
        self.local_ring_failed = False
        self.clear_pending_dial()
        # Publish the terminal state before potentially slow SDK controls.
        self.publish()
        if ended:
            try:close_browser(ended.get('_media_session'))
            except Exception:logging.info('Browser end notification unavailable; status polling will reconcile')
        self.stop_audio()
        self.restore_route()

    def clear_pending_dial(self):
        self.pending_number = None
        self.pending_session = None
        self.dial_uncertain_until = 0

    def action(self, action, data):
        self.service_ring_test()
        if action == 'ring_test':
            if self.call or self.audio or self.ring or self.ring_test or any(c['state'] != 9 for c in calls(self.modem.qmi)):
                raise RuntimeError('Attendi la fine della chiamata o della prova suoneria')
            volume = data.get('volume', self.preferences['ring_volume'])
            if isinstance(volume, bool) or not isinstance(volume, int) or not 1 <= volume <= 100:
                raise ValueError('Scegli un volume avvisi tra 1 e 100%')
            if not ringer_available():
                raise RuntimeError('Scheda audio o file della suoneria sul Raspberry non disponibile')
            token = uuid.uuid4().hex
            self.ringer_error = None
            self.ring_test = Ringer({**self.preferences, 'ring_volume':volume}, max_seconds=4)
            self.ring_test_state = {'token':token, 'state':'playing', 'ends_at':time.time()+4, 'error':None}
            return self.ring_test_state
        if action == 'ring_test_stop':
            if self.ring_test_state and data.get('token') == self.ring_test_state['token']:
                self.stop_ring_test()
                return {'stopped':True}
            raise ValueError('La prova suoneria è cambiata; aggiorna il pannello')
        if action in ('dial', 'answer'):
            self.stop_ring_test()
        if action == 'settings':
            self.preferences = self.store.save_preferences(data)
            for stream in (self.audio,self.ring):
                if stream:
                    stream.preferences = self.preferences
            return self.preferences
        if action.startswith('contact'):self._book=None
        if action == 'contact_sync':return self.store.sync_contacts(data)
        if action == 'contact':
            return self.store.save_contact(data)
        if action == 'contact_delete':
            return self.store.delete_contact(data)
        if action == 'contact_import':
            return self.store.import_contacts(data)
        if action == 'history_read':
            return self.store.read_history()
        if action == 'dial':
            destination = number(data.get('number'))
            if not self.ready or not self.audio_service_ready:
                raise RuntimeError('Modem o servizio audio non pronto')
            if self.call or time.monotonic() < self.dial_uncertain_until or any(c['state'] != 9 for c in calls(self.modem.qmi)):
                raise RuntimeError('È già presente una chiamata o un invio da verificare')
            session=data.get('media_session')
            if not isinstance(session,str) or not check_browser(session):
                raise RuntimeError('Attiva il microfono della pagina prima di chiamare')
            self.pending_number = destination
            self.pending_session = session
            self.dial_uncertain_until = time.monotonic()+30
            try:
                identity = self.modem.dial(destination)
            except VoiceOperationRejected:
                self.clear_pending_dial()
                raise
            self.track(dict(id=identity,state=1,type=2,direction=1,mode=4,number=destination),owned=True)
            self.call['_media_session']=session
            self.clear_pending_dial()
            self.error = None
            return {'started':True,'token':self.call['token']}
        selected = self.selected(data)
        revision=selected.get('handover',0)
        if data.get('handover',0)!=revision and action in ('mute','dtmf','hangup','transfer','transfer_offer'):
            raise ValueError('La chiamata è passata a un altro dispositivo')
        if action in ('transfer_offer','transfer'):
            owner=selected.get('_media_session')
            target=data.get('media_session')
            if not (selected['state']=='active' and selected['owned'] and owner and self.audio and self.audio.connected.is_set()):
                raise ValueError('La conversazione non è pronta')
            if action=='transfer_offer':
                if owner!=target or type(data.get('enable')) is not bool:
                    raise ValueError('Solo il dispositivo in uso può proporre il passaggio')
                selected['_transfer_until']=time.monotonic()+45 if data['enable'] else 0
                selected['_transfer_id']=uuid.uuid4().hex
                return {'ok':True}
            if (time.monotonic()>=selected.get('_transfer_until',0) or data.get('transfer_id')!=selected.get('_transfer_id')
                    or not isinstance(target,str) or not re.fullmatch('[a-f0-9]{32}',target) or target==owner
                    or not isinstance(data.get('receipt'),str) or not re.fullmatch('[a-f0-9]{32}',data['receipt'])):
                raise ValueError('Passaggio annullato o scaduto')
            if not check_browser(owner,target):
                raise ValueError('Nuovo audio non pronto. Continua sul primo dispositivo.')
            selected.update(_media_session=target,_transfer_until=0,handover=revision+1,transfer_receipt=data['receipt'])
            return {'ok':True,'token':selected['token'],'handover':revision+1}
        if action == 'answer':
            if selected['state'] == 'ringing':
                session=data.get('media_session')
                if not self.audio_service_ready or not isinstance(session,str) or not check_browser(session):
                    raise RuntimeError('Attiva il microfono della pagina prima di rispondere')
                if self.ring:
                    self.ring.close(); self.ring=None
                self.modem.answer(selected['id'])
                self.call['owned'] = True
                self.call['_media_session']=session
                self.error = None
            elif selected['state'] == 'active' and not selected['owned']:
                session=data.get('media_session')
                if not isinstance(session,str) or not check_browser(session):
                    raise RuntimeError('Audio del browser non pronto')
                self.call['owned'] = True
                self.call['_media_session']=session
            else:
                raise ValueError('La chiamata non è in attesa di risposta')
        elif action == 'dtmf':
            digit=dtmf(data.get('digit'))
            if selected['state']!='active' or not selected['owned'] or not self.dtmf_available:
                raise ValueError('I toni sono disponibili soltanto durante una chiamata gestita attiva')
            return self.modem.tone(selected['id'],digit)
        elif action == 'hangup':
            outcome = 'rejected' if selected['state']=='ringing' else 'completed' if selected['connected'] else 'cancelled'
            self.finish(outcome,hangup=True)
        elif action == 'mute':
            if type(data.get('muted')) is not bool:
                raise ValueError('Valore microfono non valido')
            self.muted = data['muted']
            if self.audio:
                self.audio.muted = self.muted
        elif action == 'ring_mute':
            self.ring_muted = True
            if self.ring:
                self.ring.close(); self.ring=None
        else:
            raise ValueError('Azione non disponibile')
        return {'ok':True}

    def track(self, value, owned=False):
        self.call = dict(id=value['id'],token=uuid.uuid4().hex,number=value.get('number'),
                         direction='out' if value['direction']==1 else 'in', state=STATES.get(value['state'],'unknown'),
                         started=time.time(),connected=None,owned=owned,remote_ringing=value['direction']==1 and value['state']==5)
        self.store.start(self.call)
        if owned:self.call['_media_session']=self.pending_session

    def audio_route_ready(self):
        now=time.monotonic();elapsed=now-self.call['_connected_at']
        retry=self.call.get('_audio_retry_after')
        if retry is not None:
            if now<retry:return False
            self.call['audio_start_method']='compatibility_retry'
            return True
        if elapsed<.1 or now-self.call.get('_route_checked',0)<.1:return False
        self.call['_route_checked']=now
        try:ready=control('CPCMREG').strip()=='1'
        except Exception:ready=False
        if not ready:
            self.call.pop('_route_observed',None)
            # The SDK owns its own PCM route. CPCMREG=0 is the normal idle
            # state, not a reason to discard the first two seconds of speech.
            if elapsed<.25:return False
            self.call['audio_start_method']='native_handover'
            return True
        first=self.call.setdefault('_route_observed',now)
        if now-first<.15:return False
        self.call['audio_start_method']='modem_ready'
        return True

    def start_call_audio(self):
        # Prepare the bridge on answer; only an explicit early SDK rejection
        # retains the old two-second compatibility retry. Never redial a call.
        internal=getattr(self.modem,'internal',None)
        if not self.audio:
            if self.ring:self.ring.close();self.ring=None
            self.call['audio_phase']='waiting_modem'
            usb_pcm = getattr(self.modem, 'usb_pcm', None)
            options = {'internal':internal} if internal else {'usb_pcm':usb_pcm} if usb_pcm else {}
            self.audio=self.audio_factory(self.preferences,session=self.call.get('_media_session'), **options)
            self.audio.muted=self.muted
        if internal:
            self.call['audio_start_method']='internal_alsa'
            self.call['audio_phase']='starting'
            self.audio.usb_enabled.set()
            if self.audio.connected.is_set() and not self.audio.stop.is_set():
                self.call['_audio_enabled']=True
                self.call['audio_phase']='ready'
                self.call['audio_start_ms']=round((time.monotonic()-self.call['_connected_at'])*1000)
            return
        if not self.call.get('_audio_enabled') and self.audio_route_ready():
            self.call['audio_phase']='starting'
            self.publish()
            self.route_dirty=True
            started=time.monotonic();timings={}
            try:
                usb_pcm = getattr(self.modem, 'usb_pcm', None)
                commands = [('CAUDIOMODE',1), ('CPCMREG',1)] if usb_pcm else [
                    ('CAUDIOMODE',1),('CPCMREG',0),('CPCMREGMODE',1)]
                for name,value in commands:
                    step=time.monotonic();control(name,value)
                    timings[name]=round((time.monotonic()-step)*1000,1)
            except AudioControlRejected:
                if self.call.get('_audio_retry_after') is not None or time.monotonic()-self.call['_connected_at']>=2 or self.audio.connected.is_set() or self.audio.stop.is_set():raise
                self.call['_audio_retry_after']=self.call['_connected_at']+2
                self.call['audio_phase']='waiting_modem'
                self.call['audio_start_method']='compatibility_retry'
                return
            if usb_pcm:
                if control('CPCMREG').strip() != '1':
                    raise RuntimeError('Il modem non ha confermato il percorso PCM USB')
                self.audio.usb_enabled.set()
                self.call['audio_start_method']='usb_pcm'
            self.call['audio_control_ms']=timings
            self.call['audio_handover_ms']=round((time.monotonic()-started)*1000,1)
            if not self.audio.connected.wait(2) or self.audio.stop.is_set():
                raise RuntimeError('Il modem non ha aperto il canale audio. La chiamata viene chiusa; puoi riprovare dal pannello.')
            self.audio.muted=self.muted;self.call['_audio_enabled']=True
            self.call['audio_phase']='ready'
            self.call['audio_start_ms']=round((time.monotonic()-self.call['_connected_at'])*1000)

    def poll(self):
        self.service_ring_test()
        if self.dial_uncertain_until and time.monotonic() >= self.dial_uncertain_until:
            self.clear_pending_dial()
        current = [c for c in calls(self.modem.qmi) if c['state'] not in (8,9)]
        if current:
            self.stop_ring_test()
        if self.call:
            mine = next((c for c in current if c['id']==self.call['id']),None)
            if mine is None:
                self.finish('completed' if self.call['connected'] else 'missed' if self.call['direction']=='in' else 'unanswered')
        if not self.call and current:
            incoming = sorted(current,key=lambda c:(c['direction']!=2,c['id']))[0]
            recovered = (incoming['direction'] == 1 and self.pending_number is not None
                         and incoming.get('number') == self.pending_number)
            self.track(incoming, owned=recovered)
            if recovered:
                self.clear_pending_dial()
        if self.call:
            mine = next((c for c in current if c['id']==self.call['id']),None)
            if not mine:
                return
            self.call['state'] = STATES.get(mine['state'],'unknown')
            self.call['remote_ringing'] = mine['direction']==1 and mine['state']==5
            if self.call['owned'] and not self.audio and time.monotonic()-self.last_session_check>2:
                self.last_session_check=time.monotonic()
                if not check_browser(self.call.get('_media_session')):
                    self.call['_cause']='session'
                    self.error='La pagina ha chiuso il collegamento audio'
                    self.finish('interrupted',hangup=True)
                    return
            if mine.get('number') and not self.call['number']:
                self.call['number'] = mine['number']
                with self.store.db:
                    self.store.db.execute('UPDATE calls SET number=? WHERE id=?',(mine['number'],self.call['token']))
            if mine['state']==3 and self.call['connected'] is None:
                self.call['connected'] = time.time()
                self.call['_connected_at']=time.monotonic()
                self.store.connected(self.call)
            if self.call['owned'] and mine['state']==3 and (mine['type'] != 2 or mine['mode'] not in (4,6)):
                self.error = 'La rete non ha avviato una chiamata LTE compatibile'
                self.call['_cause']='network'
                self.finish('unsupported',hangup=True)
                return
            if self.call['owned'] and mine['state']==3 and not self.call.get('_audio_enabled'):
                self.start_call_audio()
            should_ring = mine['state'] in (2,7) and not self.ring_muted and self.preferences['ring_volume']>0 and not quiet_at(self.preferences,datetime.datetime.now(ZoneInfo(os.getenv('TZ','Etc/UTC'))).strftime('%H:%M'))
            if self.ring and self.ring.stop.is_set():
                failed = self.ring
                self.ring = None
                failed.close()
                self.ringer_error = failed.error or 'Riproduzione della suoneria sul Raspberry interrotta'
                self.local_ring_failed = True
            if should_ring and not self.local_ring_failed and not self.ring and ringer_available():
                try:
                    self.ring = Ringer(self.preferences)
                except Exception:
                    self.ringer_error = 'Suoneria locale non disponibile; puoi rispondere dal pannello'
                    self.local_ring_failed = True
            elif not should_ring and self.ring:
                self.ring.close(); self.ring=None
            if self.audio and self.audio.stop.is_set():
                detail=self.audio.error or ''
                self.call['_cause']='session' if 'browser' in detail.lower() else 'audio'
                if 'Browser' in detail or 'browser' in detail:
                    raise RuntimeError('Collegamento con il browser perso. Verifica LAN o NetBird, poi riapri l’audio per una nuova chiamata.')
                if getattr(self.modem,'internal',None):
                    raise RuntimeError(detail if detail.startswith('Audio interno') else 'Canale audio interno del modem interrotto')
                raise RuntimeError('Canale audio USB del modem interrotto. La chiamata è stata chiusa; attendi “Modem pronto” prima di riprovare.')
            if self.call['owned'] and self.call['state']=='dialing' and time.time()-self.call['started']>45:
                self.call['_cause']='timeout'
                self.finish('unanswered',hangup=True)
        if not current and self.route_dirty and time.monotonic()-self.last_route_restore>1:
            self.restore_route()
        if time.monotonic()-self.last_media_check>5 and not self.call:
            self.last_media_check = time.monotonic()
            try:
                self.audio_service_ready = check_browser()
            except Exception:
                self.audio_service_ready = False
        if time.monotonic()-self.last_data_check>15:
            self.last_data_check = time.monotonic()
            result = subprocess_run_network()
            self.data = result

    def run(self):
        try:
            while not self.stop.is_set():
                if not self.ready:
                    try:
                        self.modem = self.modem_factory()
                        self.modem.prepare()
                        try:
                            self.dtmf_available=self.modem.dtmf_support()
                        except Exception:
                            self.dtmf_available=False
                        self.ready = True
                        self.error = None
                    except Exception as exc:
                        logging.warning('Modem preparation failed: %s',exc)
                        self.error = str(exc) if isinstance(exc,RuntimeError) else 'Il modem non è pronto. Riprovo automaticamente.'
                        if self.modem:
                            self.modem.close();self.modem=None
                        self.publish()
                        self.stop.wait(5)
                        continue
                try:
                    action,data,identity,deadline,future = self.requests.get(timeout=.15 if self.call else .3)
                    signature=json.dumps([action,data],sort_keys=True,separators=(',',':'))
                    if identity in self.request_cache:
                        old_signature,ok,result = self.request_cache[identity]
                        if signature!=old_signature:
                            ok,result=False,'Identificatore già usato per un’altra operazione'
                    else:
                        try:
                            if time.monotonic()>deadline:
                                raise RuntimeError('Richiesta scaduta; nessuna azione eseguita')
                            result = self.action(action,data);ok=True
                        except Exception as exc:
                            result=str(exc);ok=False
                        self.request_cache[identity]=(signature,ok,result)
                        while len(self.request_cache)>128:
                            self.request_cache.popitem(last=False)
                    # A client may immediately read status and release a stale audio owner.
                    # Publish the new revision before acknowledging a successful handover.
                    if ok and action=='transfer':self.publish()
                    if ok:
                        future.set_result(result)
                    else:
                        future.set_exception(RuntimeError(result))
                    if not (ok and action=='transfer'):self.publish()
                except queue.Empty:
                    pass
                try:
                    self.poll()
                except Exception as exc:
                    self.error = str(exc)
                    if self.call:
                        self.call.setdefault('_cause','audio' if 'audio' in self.error.lower() else 'service')
                    try:
                        self.finish('interrupted',hangup=bool(self.call and self.call['owned']))
                    except Exception:
                        self.stop_audio()
                        if self.call:
                            self.store.end(self.call,'interrupted')
                            self.call=None
                    self.ready = False
                    self.modem.close();self.modem=None
                self.publish()
        finally:
            try:
                if self.call:self.call['_cause']='restart'
                self.finish('interrupted',hangup=bool(self.call and self.call['owned']))
            except Exception:
                self.stop_audio()
            if self.modem:
                self.modem.close()
            self.store.close()


def subprocess_run_network():
    import subprocess
    try:
        values = json.loads(subprocess.check_output(['ip','-j','-4','addr','show','dev',os.getenv('WWAN_INTERFACE','wwan0')],text=True,timeout=2))
        addresses = [a['local'] for v in values for a in v.get('addr_info',[]) if a.get('scope')=='global']
        return dict(connected=bool(addresses),addresses=addresses)
    except Exception:
        return dict(connected=False,addresses=[])


def serve(controller):
    root = Path(IPC).parent
    root.mkdir(mode=0o750,parents=True,exist_ok=True)
    os.chown(root,0,1000)
    Path(IPC).unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(IPC)
    os.chmod(IPC,0o660);os.chown(IPC,0,1000)
    listener.listen(16);listener.settimeout(.5)

    def handle(conn):
        with conn:
            try:
                _, uid, _ = struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                if uid not in (0,1000):
                    return
                conn.settimeout(15)
                data = bytearray()
                while b'\n' not in data:
                    block=conn.recv(4096)
                    if not block:
                        return
                    data.extend(block)
                    if len(data)>196608:
                        raise ValueError('Richiesta troppo grande')
                message=json.loads(data.split(b'\n',1)[0])
                if not isinstance(message.get('data',{}),dict) or message.get('action') not in ('status','dial','answer','transfer_offer','transfer','hangup','mute','ring_mute','settings','contact','contact_delete','contact_import','contact_sync','history_read','dtmf','ring_test','ring_test_stop'):
                    raise ValueError('Richiesta non valida')
                if message['action'] not in ('contact_import','contact_sync') and len(data)>8192:
                    raise ValueError('Richiesta troppo grande')
                identity=message.get('id','')
                if message['action']!='status' and not isinstance(identity,str):
                    raise ValueError('Identificatore non valido')
                result=controller.submit(message['action'],message.get('data',{}),identity)
                answer=dict(ok=True,value=result)
            except Exception as exc:
                answer=dict(ok=False,error=str(exc))
            conn.sendall(json.dumps(answer,ensure_ascii=False).encode()+b'\n')

    pool=concurrent.futures.ThreadPoolExecutor(max_workers=8)
    try:
        while not controller.stop.is_set():
            try:
                conn,_=listener.accept()
            except socket.timeout:
                continue
            pool.submit(handle,conn)
    finally:
        listener.close();pool.shutdown(wait=False,cancel_futures=True)
        Path(IPC).unlink(missing_ok=True)


if __name__=='__main__':
    logging.basicConfig(level=logging.INFO,format='%(levelname)s %(message)s')
    os.umask(0o077)
    store=Store('/state/telephone.sqlite3')
    ownership=Path(IPC).parent.joinpath('native.lock').open('w')
    fcntl.flock(ownership,fcntl.LOCK_EX|fcntl.LOCK_NB)
    controller=Controller(store)
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:controller.stop.set())
    threading.Thread(target=serve,args=(controller,),daemon=True).start()
    controller.run()
