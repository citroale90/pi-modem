"""Unprivileged WebRTC audio gateway. No recordings or hardware access."""
import asyncio,contextlib,json,logging,math,os,queue,socket,struct,time,uuid
from fractions import Fraction
from pathlib import Path
from aiohttp import web
from aiortc import RTCPeerConnection,RTCSessionDescription,RTCConfiguration,MediaStreamTrack,RTCRtpSender
from aiortc.mediastreams import MediaStreamError
from aiortc.jitterbuffer import JitterBuffer
from av import AudioFrame,AudioResampler
from protocol import packet

IPC='/run/telephone-service/media/browser.sock'
sessions={}
bindings={}  # PCM socket -> current WebRTC owner, confined to this event loop

class LatestEncoded(queue.Queue):
    def __init__(self):
        super().__init__(maxsize=4);self.dropped=0
    def put(self,value,block=True,timeout=None):
        if value is None:
            while not self.empty():
                try:self.get_nowait();self.dropped+=1
                except queue.Empty:break
        try:super().put(value,block=False)
        except queue.Full:
            try:self.get_nowait();self.dropped+=1
            except queue.Empty:pass
            super().put(value,block=False)

class LatestDecoded(asyncio.Queue):
    def __init__(self):
        super().__init__(maxsize=4);self.dropped=0
    async def put(self,value):
        if value is None:
            while not self.empty():self.get_nowait();self.dropped+=1
        elif self.full():self.get_nowait();self.dropped+=1
        self.put_nowait(value)

def tune_receiver(receiver):
    # aiortc 1.17.2 has no public audio delay setting. Keep this single guarded
    # adapter for the pinned version; audio-only RTP needs one frame of prefetch.
    current=getattr(receiver,'_RTCRtpReceiver__jitter_buffer',None)
    if not isinstance(current,JitterBuffer) or getattr(receiver,'_RTCRtpReceiver__decoder_thread',None) is not None:
        raise RuntimeError('Audio receiver implementation changed')
    receiver._RTCRtpReceiver__jitter_buffer=JitterBuffer(capacity=4,prefetch=1)
    receiver._RTCRtpReceiver__decoder_queue=LatestEncoded()

def prefer_telephony_codec(transceiver):
    # Preserve wideband speech with Opus. Retain G.711 for older clients.
    codecs=RTCRtpSender.getCapabilities('audio').codecs
    order={'audio/opus':0,'audio/pcma':1,'audio/pcmu':2}
    transceiver.setCodecPreferences(sorted(codecs,key=lambda c:order.get(c.mimeType.lower(),3)))

class Speaker(MediaStreamTrack):
    kind='audio'
    def __init__(self,session):
        super().__init__();self.session=session;self.queue=asyncio.Queue(maxsize=4);self.pending=bytearray();self.pts=0;self.origin=None;self.dropped=0;self.age_ms=0;self.schedule_skips=0
    async def recv(self):
        if self.readyState!='live':raise MediaStreamError
        now=asyncio.get_running_loop().time()
        if self.origin is None:self.origin=now
        await asyncio.sleep(max(0,self.origin+self.pts/16000-now))
        now=asyncio.get_running_loop().time()
        overdue=now-(self.origin+self.pts/16000)
        if overdue>.03:
            skipped=math.ceil(overdue/.02)
            self.pts+=skipped*320;self.schedule_skips+=skipped
        if self.session.probe and 8000<=self.pts<24000:
            raw=struct.pack('<320h',*(round(2500*math.sin(2*math.pi*440*(self.pts+i)/16000)) for i in range(320)))
        else:
            raw=bytes(640)
            # Recover a persistent offset after a stall, but preserve complete
            # 80 ms modem bursts: all frames of a burst share an arrival time.
            while self.queue.qsize()>1:
                oldest=self.queue._queue[0][0];newest=self.queue._queue[-1][0]
                now=time.monotonic()
                if now-oldest<=.04 or now-newest>.02:break
                self.queue.get_nowait();self.dropped+=1
            while not self.queue.empty():
                arrived, candidate=self.queue.get_nowait()
                self.age_ms=(time.monotonic()-arrived)*1000
                if self.age_ms<=120:
                    raw=candidate;break
                self.dropped+=1
        frame=AudioFrame(format='s16',layout='mono',samples=320);frame.planes[0].update(raw)
        frame.sample_rate=16000;frame.pts=self.pts;frame.time_base=Fraction(1,16000);self.pts+=320
        return frame
    def feed(self,raw):
        self.pending.extend(raw)
        while len(self.pending)>=640:
            frame=bytes(self.pending[:640]);del self.pending[:640]
            if self.queue.full():self.queue.get_nowait();self.dropped+=1
            self.queue.put_nowait((time.monotonic(),frame))

    def latency(self):
        return {'rx_queue_ms':round(self.age_ms,1),'rx_queued_ms':self.queue.qsize()*20,
                'rx_discarded_frames':self.dropped,'pacing_skipped_frames':self.schedule_skips,
                'rtp_prefetch_ms':20}

class Session:
    def __init__(self,probe=False):
        self.id=uuid.uuid4().hex;self.probe=probe;self.pc=RTCPeerConnection(RTCConfiguration(iceServers=[]))
        prefer_telephony_codec(self.pc.addTransceiver('audio',direction='sendrecv'))
        self.speaker=Speaker(self);self.writer=None;self.created=time.monotonic();self.last_ping=self.created;self.closed=False
        self.last_mic=0;self.mic_frames=0;self.mic_peak=0;self.task=None
        self.decoded=None;self.channel=None
    def available(self):return not self.closed and self.pc.connectionState=='connected' and not self.probe
    async def microphone(self,track):
        resampler=AudioResampler(format='s16',layout='mono',rate=16000);pending=bytearray()
        try:
            while not self.closed:
                source=await track.recv()
                for frame in resampler.resample(source):
                    raw=bytes(frame.planes[0])[:frame.samples*2];pending.extend(raw)
                    while len(pending)>=640:
                        raw=bytes(pending[:640]);del pending[:640];self.mic_frames+=1;self.last_mic=time.monotonic()
                        self.mic_peak=max(self.mic_peak,max(map(abs,struct.unpack('<320h',raw))))
                        writer=self.writer
                        if writer:
                            writer.write(packet(b'M',raw));await asyncio.wait_for(writer.drain(),.3)
        except (MediaStreamError,ConnectionError,asyncio.TimeoutError):pass
        finally:
            if not self.closed:await self.close()
    async def close(self,reason=None):
        if self.closed:return
        self.closed=True
        # Signal before DTLS/SCTP teardown. The browser closes its physical
        # microphone immediately, even while native modem cleanup is pending.
        if reason and self.channel and self.channel.readyState=='open':
            with contextlib.suppress(Exception):
                self.channel.send(json.dumps({'event':'media-ended','reason':reason}))
                await asyncio.sleep(.05)
        sessions.pop(self.id,None)
        if self.writer:self.writer.close();self.writer=None
        self.speaker.stop()
        if self.task and self.task!=asyncio.current_task():self.task.cancel()
        await self.pc.close()

async def offer(request):
    if len(sessions)>=2:return web.json_response({'error':'Il servizio audio è occupato'},status=409)
    try:
        value=await request.json()
        if not isinstance(value,dict) or value.get('type')!='offer' or not isinstance(value.get('sdp'),str) or len(value['sdp'])>60000:
            raise ValueError('Proposta audio non valida')
        if '\nm=video ' in value['sdp'] or '\nm=audio ' not in value['sdp']:
            raise ValueError('È consentito soltanto audio')
        probe=value.get('probe',False)
        if type(probe)is not bool:raise ValueError('Modalità audio non valida')
    except (ValueError,json.JSONDecodeError):return web.json_response({'error':'Proposta audio non valida'},status=400)
    session=Session(probe);sessions[session.id]=session
    @session.pc.on('connectionstatechange')
    async def changed():
        if session.pc.connectionState=='connected':session.last_ping=time.monotonic()
        if session.pc.connectionState in ('failed','closed'):await session.close()
    @session.pc.on('datachannel')
    def datachannel(channel):
        session.channel=channel
        @channel.on('message')
        def message(value):
            if value=='ping':
                session.last_ping=time.monotonic()
                if channel.readyState=='open':channel.send(json.dumps({'mic_peak':session.mic_peak,'mic_frames':session.mic_frames,'latency':dict(session.speaker.latency(),mic_discarded_frames=session.decoded.dropped if session.decoded else 0)}))
                session.mic_peak=0
    @session.pc.on('track')
    def track(track):
        if track.kind=='audio':
            if not isinstance(getattr(track,'_queue',None),asyncio.Queue):raise RuntimeError('Audio track implementation changed')
            session.decoded=LatestDecoded();track._queue=session.decoded
            session.task=asyncio.create_task(session.microphone(track))
    try:
        await asyncio.wait_for(session.pc.setRemoteDescription(RTCSessionDescription(value['sdp'],'offer')),10)
        for receiver in session.pc.getReceivers():
            if receiver.track and receiver.track.kind=='audio':tune_receiver(receiver)
        session.pc.addTrack(session.speaker)
        await asyncio.wait_for(session.pc.setLocalDescription(await session.pc.createAnswer()),10)
        return web.json_response({'sdp':session.pc.localDescription.sdp,'type':'answer','session':session.id})
    except Exception:
        await session.close();return web.json_response({'error':'Collegamento audio non riuscito'},status=400)

async def end(request):
    try:
        value=await request.json()
        if not isinstance(value,dict) or not isinstance(value.get('session'),str):raise ValueError()
    except (ValueError,json.JSONDecodeError):return web.json_response({'error':'Sessione audio non valida'},status=400)
    session=sessions.get(value['session'])
    if session:await session.close()
    return web.json_response({'ok':True})

async def frame(reader,limit=65536):
    header=await reader.readexactly(5);size=struct.unpack('!I',header[1:])[0]
    if size>limit:raise ValueError('IPC frame too large')
    return header[:1],await reader.readexactly(size)

def transfer(source,target):
    # No await between validation and the swap. Never close or reopen PCM here.
    if not source or not target or source is target or not source.available() or not target.available():
        return False
    stream=source.writer
    if not stream or stream.is_closing() or bindings.get(stream) is not source or target.writer:
        return False
    if not target.mic_frames or time.monotonic()-target.last_mic>.45 or not target.speaker.pts:
        return False
    source.writer=None
    bindings[stream]=target
    target.writer=stream
    source.speaker.pending.clear()
    while not source.speaker.queue.empty():source.speaker.queue.get_nowait()
    asyncio.create_task(source.close('transferred'))
    return True

async def hardware(reader,writer):
    session=None;bound=False
    try:
        peer=writer.get_extra_info('socket');_,uid,_=struct.unpack('3i',peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid!=0:raise ValueError('Hardware UID rejected')
        kind,raw=await asyncio.wait_for(frame(reader,1024),2)
        value=json.loads(raw)
        if kind!=b'C' or not isinstance(value,dict) or value.get('mode') not in ('health','check','call','end','transfer'):raise ValueError('Invalid handshake')
        session=sessions.get(value.get('session'))
        ready=bool(session and session.available())
        if value['mode']=='transfer':
            target=sessions.get(value.get('destination'))
            switched=transfer(session,target)
            writer.write(packet(b'R',json.dumps({'available':switched}).encode()))
            await writer.drain();return
        if value['mode']=='end':
            if session:await session.close('call-ended')
            writer.write(packet(b'R',b'{"closed":true}'));await writer.drain();return
        if value['mode'] in ('health','check'):
            writer.write(packet(b'R',json.dumps({'available':True if value['mode']=='health' else ready}).encode()))
            await writer.drain();return
        if not ready or session.writer:raise ValueError('Browser session not ready or already in use')
        session.writer=writer;bindings[writer]=session;bound=True
        writer.write(packet(b'R',b'{"microphone_open":true,"speaker_open":true}'));await writer.drain()
        while writer in bindings:
            kind,raw=await frame(reader)
            session=bindings[writer]
            if kind!=b'A' or not raw or len(raw)%2:raise ValueError('Invalid PCM')
            session.speaker.feed(raw)
    except (asyncio.IncompleteReadError,ConnectionError,asyncio.TimeoutError,ValueError):pass
    finally:
        if bound:session=bindings.pop(writer,None)
        if bound and session and session.writer is writer:
            session.writer=None
            if not session.closed:await session.close('audio-ended')
        writer.close()
        with contextlib.suppress(Exception):await writer.wait_closed()

async def reap():
    while True:
        await asyncio.sleep(2)
        for session in list(sessions.values()):
            age=time.monotonic()-session.created
            if (session.pc.connectionState=='connected' and time.monotonic()-session.last_ping>12) or (not session.writer and age>75) or age>14400:
                await session.close()

async def startup(app):
    Path(IPC).unlink(missing_ok=True)
    app['ipc']=await asyncio.start_unix_server(hardware,IPC);os.chmod(IPC,0o660)
    app['reaper']=asyncio.create_task(reap())
async def shutdown(app):
    app['reaper'].cancel();app['ipc'].close();await app['ipc'].wait_closed()
    await asyncio.gather(*(s.close() for s in list(sessions.values())))
    Path(IPC).unlink(missing_ok=True)
async def health(_):
    return web.json_response({'ready':True,'sessions':len(sessions)})

def make_app():
    app=web.Application(client_max_size=65536)
    app.router.add_post('/offer',offer);app.router.add_post('/end',end)
    app.router.add_get('/healthz',health)
    app.on_startup.append(startup);app.on_shutdown.append(shutdown)
    return app
if __name__=='__main__':
    logging.basicConfig(level=logging.WARNING)
    web.run_app(make_app(),host='127.0.0.1',port=15045,access_log=None,print=None)
