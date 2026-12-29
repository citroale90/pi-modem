"""Bidirectional WebRTC codec test; no modem, microphone, or phone call."""
import asyncio,contextlib,json,math,queue,struct,sys,tempfile,time,unittest
from unittest.mock import patch
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from aiohttp import ClientSession,web
from aiortc import RTCPeerConnection,RTCConfiguration,RTCSessionDescription,MediaStreamTrack
from av import AudioFrame
import media
import audio

class Tone(MediaStreamTrack):
    kind='audio'
    def __init__(self):super().__init__();self.pts=0;self.origin=None
    async def recv(self):
        now=asyncio.get_running_loop().time()
        if self.origin is None:self.origin=now
        await asyncio.sleep(max(0,self.origin+self.pts/16000-now))
        raw=struct.pack('<320h',*(round(3000*math.sin(2*math.pi*900*(self.pts+i)/16000)) for i in range(320)))
        frame=AudioFrame(format='s16',layout='mono',samples=320);frame.planes[0].update(raw)
        frame.sample_rate=16000;frame.pts=self.pts;frame.time_base=Fraction(1,16000);self.pts+=320;return frame

class MediaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # The isolated Linux container only has loopback. Keep real ICE, RTP
        # and peer credentials, and never advertise addresses from the host.
        self.enterContext(patch('aioice.ice.get_host_addresses', return_value=['127.0.0.1']))

    async def test_browser_to_sdk_pcm_in_both_directions(self):
        app=media.make_app();app.on_startup.clear();app.on_shutdown.clear()
        runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
        port=site._server.sockets[0].getsockname()[1]
        client=RTCPeerConnection(RTCConfiguration(iceServers=[]));client.addTrack(Tone());client.createDataChannel('telephone')
        downlink=asyncio.Event();uplink=asyncio.Event();tasks=[];bridge=None;session=None;writer=None;ipc=None
        @client.on('track')
        def track(track):
            async def read():
                while True:
                    frame=await track.recv();raw=bytes(frame.planes[0])[:frame.samples*len(frame.layout.channels)*2]
                    if max(map(abs,struct.unpack('<'+'h'*(len(raw)//2),raw)))>700:downlink.set();return
            tasks.append(asyncio.create_task(read()))
        try:
            await client.setLocalDescription(await client.createOffer())
            async with ClientSession() as http:
                async with http.post('http://127.0.0.1:'+str(port)+'/offer',json={'sdp':client.localDescription.sdp,'type':'offer','probe':False}) as response:
                    self.assertEqual(response.status,200);answer=await response.json()
            session=media.sessions[answer['session']]
            await client.setRemoteDescription(RTCSessionDescription(answer['sdp'],'answer'))
            async def connected():
                while not session.available() or session.mic_frames<10:await asyncio.sleep(.02)
            await asyncio.wait_for(connected(),8)
            with tempfile.TemporaryDirectory() as directory:
                path=directory+'/media.sock';ipc=await asyncio.start_unix_server(media.hardware,path)
                with patch.object(audio,'IPC',path):
                    self.assertTrue(await asyncio.to_thread(audio.check_browser,session.id))
                    bridge=await asyncio.to_thread(audio.Audio,{'microphone_gain':100,'speaker_volume':70},session=session.id)
                reader,writer=await asyncio.open_connection('127.0.0.1',15041)
                async def receive_sdk():
                    while True:
                        raw=await reader.readexactly(320)
                        if max(map(abs,struct.unpack('<160h',raw)))>700:uplink.set();return
                async def send_sdk():
                    position=0
                    while True:
                        raw=struct.pack('<160h',*(round(3000*math.sin(2*math.pi*1100*(position+i)/8000)) for i in range(160)))
                        writer.write(struct.pack('<II',1,len(raw))+raw);await writer.drain()
                        position+=160;await asyncio.sleep(.02)
                tasks.extend([asyncio.create_task(receive_sdk()),asyncio.create_task(send_sdk())])
                await asyncio.wait_for(asyncio.gather(downlink.wait(),uplink.wait()),5)
                self.assertGreater(bridge.received,320);self.assertGreater(bridge.transmitted,320)
                self.assertIsNone(bridge.error)
                await asyncio.to_thread(bridge.close);bridge=None
                ipc.close();await ipc.wait_closed();ipc=None
        finally:
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            if writer:
                writer.close()
                with contextlib.suppress(ConnectionError):await writer.wait_closed()
            if bridge:await asyncio.to_thread(bridge.close)
            if ipc:ipc.close();await ipc.wait_closed()
            await client.close()
            if session:await session.close()
            await runner.cleanup()

    async def test_bidirectional_codec_and_cleanup(self):
        await self.codec_cleanup(None)

    async def test_opus_only_peer_remains_bidirectional(self):
        await self.codec_cleanup('audio/opus')

    async def test_g711_pcma_fallback(self):
        await self.codec_cleanup('audio/PCMA')

    async def test_g711_pcmu_fallback(self):
        await self.codec_cleanup('audio/PCMU')

    async def codec_cleanup(self,codec):
        app=media.make_app();app.on_startup.clear();app.on_shutdown.clear()
        runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
        port=site._server.sockets[0].getsockname()[1]
        client=RTCPeerConnection(RTCConfiguration(iceServers=[]));client.addTrack(Tone());client.createDataChannel('telephone')
        if codec:
            from aiortc import RTCRtpSender
            for t in client.getTransceivers():t.setCodecPreferences([c for c in RTCRtpSender.getCapabilities('audio').codecs if c.mimeType==codec])
        received=asyncio.Event();peaks=[];task=None;session=None
        @client.on('track')
        def track(track):
            nonlocal task
            async def read():
                while True:
                    frame=await track.recv();raw=bytes(frame.planes[0])[:frame.samples*len(frame.layout.channels)*2]
                    peaks.append(max(map(abs,struct.unpack('<'+'h'*(len(raw)//2),raw))))
                    if peaks[-1]>700:received.set();return
            task=asyncio.create_task(read())
        try:
            await client.setLocalDescription(await client.createOffer())
            async with ClientSession() as http:
                async with http.post('http://127.0.0.1:'+str(port)+'/offer',json={'sdp':client.localDescription.sdp,'type':'offer','probe':True}) as response:
                    self.assertEqual(response.status,200);answer=await response.json()
                session=media.sessions[answer['session']]
                selected=next(line for line in answer['sdp'].splitlines() if line.startswith('m=audio')).split()[3]
                payloads={m[0]:m[1].lower().split('/')[0] for line in answer['sdp'].splitlines()
                          if line.startswith('a=rtpmap:') for m in [line[9:].split()]}
                self.assertEqual(payloads[selected],(codec or 'audio/opus').lower().split('/')[1])
                await client.setRemoteDescription(RTCSessionDescription(answer['sdp'],'answer'))
                await asyncio.wait_for(received.wait(),8)
                self.assertGreater(session.mic_frames,8);self.assertGreater(session.mic_peak,1000);self.assertGreater(max(peaks),700)
                self.assertFalse(session.available())
                async with http.post('http://127.0.0.1:'+str(port)+'/end',json={'session':answer['session']}) as response:self.assertEqual(response.status,200)
                self.assertNotIn(answer['session'],media.sessions)
        finally:
            await client.close()
            if task:task.cancel()
            if session:await session.close()
            await runner.cleanup()
    async def test_pcm_queue_is_bounded(self):
        session=media.Session();raw=struct.pack('<320h',*([1234]*320));session.speaker.feed(raw*30)
        self.assertEqual(session.speaker.queue.qsize(),4)
        frame=await session.speaker.recv();self.assertEqual(frame.samples,320);self.assertEqual(frame.sample_rate,16000)
        self.assertEqual(bytes(frame.planes[0])[:640],raw[:640]);await session.close()

    async def test_80ms_sdk_chunk_preserves_all_four_frames(self):
        session=media.Session();parts=[struct.pack('<320h',*([i]*320)) for i in range(1,5)]
        session.speaker.feed(b''.join(parts))
        for expected in parts:
            frame=await session.speaker.recv();self.assertEqual(bytes(frame.planes[0])[:640],expected)
        self.assertEqual(session.speaker.dropped,0);await session.close()

    async def test_new_pcm_recovers_stall_without_a_permanent_fifo_offset(self):
        session=media.Session();speaker=session.speaker
        for age,value in [(.075,1),(.055,2),(.035,3),(.005,4)]:
            speaker.queue.put_nowait((time.monotonic()-age,struct.pack('<320h',*([value]*320))))
        frame=await speaker.recv();self.assertEqual(struct.unpack('<160h',bytes(frame.planes[0])[:320])[0],3)
        self.assertEqual(speaker.dropped,2);self.assertLess(speaker.age_ms,40)
        await session.close()

    async def test_codec_preference_preserves_compatible_fallback(self):
        session=media.Session();transceiver=session.pc.addTransceiver('audio');media.prefer_telephony_codec(transceiver)
        await session.pc.setLocalDescription(await session.pc.createOffer())
        line=next(line for line in session.pc.localDescription.sdp.splitlines() if line.startswith('m=audio'))
        payloads={p[0]:p[1].lower().split('/')[0] for row in session.pc.localDescription.sdp.splitlines()
                  if row.startswith('a=rtpmap:') for p in [row[9:].split()]}
        self.assertEqual([payloads[pt] for pt in line.split()[3:6]],['opus','pcma','pcmu'])
        await session.close()

    async def test_remote_close_event_reaches_peer_before_teardown(self):
        server=media.Session();client=RTCPeerConnection(RTCConfiguration(iceServers=[]));client.addTrack(Tone());channel=client.createDataChannel('telephone');ended=asyncio.Event();messages=[]
        @channel.on('message')
        def message(raw):messages.append(json.loads(raw));ended.set()
        @server.pc.on('datachannel')
        def opened(channel):server.channel=channel
        try:
            await client.setLocalDescription(await client.createOffer())
            await server.pc.setRemoteDescription(client.localDescription);server.pc.addTrack(server.speaker)
            await server.pc.setLocalDescription(await server.pc.createAnswer());await client.setRemoteDescription(server.pc.localDescription)
            for _ in range(100):
                if channel.readyState=='open' and server.channel:break
                await asyncio.sleep(.02)
            await server.close('call-ended');await asyncio.wait_for(ended.wait(),1)
            self.assertEqual(messages,[{'event':'media-ended','reason':'call-ended'}])
            self.assertTrue(server.closed);self.assertNotIn(server.id,media.sessions)
        finally:await client.close();await server.close()

    async def test_old_audio_is_not_played_after_a_pause(self):
        session=media.Session();speaker=session.speaker
        speaker.queue.put_nowait((time.monotonic()-.3,struct.pack('<320h',*([2000]*320))))
        frame=await speaker.recv();self.assertEqual(bytes(frame.planes[0])[:640],bytes(640));self.assertEqual(speaker.dropped,1)
        speaker.origin=asyncio.get_running_loop().time()-.25
        start=time.monotonic();frame=await speaker.recv()
        self.assertGreater(speaker.schedule_skips,5)
        previous=frame.pts;frame=await speaker.recv()
        self.assertGreaterEqual(frame.pts-previous,320)
        self.assertGreater(time.monotonic()-start,.008)
        await session.close()

    async def test_decoder_congestion_keeps_latest_and_end_marker(self):
        encoded=media.LatestEncoded()
        for value in range(20):encoded.put(value)
        self.assertEqual([encoded.get_nowait() for _ in range(4)],[16,17,18,19]);self.assertEqual(encoded.dropped,16)
        for value in range(4):encoded.put(value)
        encoded.put(None);self.assertIsNone(encoded.get_nowait());self.assertTrue(encoded.empty())
        decoded=media.LatestDecoded()
        for value in range(20):await decoded.put(value)
        self.assertEqual([decoded.get_nowait() for _ in range(4)],[16,17,18,19])
        for value in range(4):await decoded.put(value)
        await decoded.put(None);self.assertIsNone(decoded.get_nowait());self.assertTrue(decoded.empty())

    async def test_missing_packet_does_not_accumulate_unlimited_jitter(self):
        from aiortc.rtp import RtpPacket
        session=media.Session();receiver=session.pc.addTransceiver('audio').receiver;media.tune_receiver(receiver)
        buffer=receiver._RTCRtpReceiver__jitter_buffer
        emitted=[]
        for index in range(30):
            if index==6:continue
            packet=RtpPacket(sequence_number=index,timestamp=index*960);packet._data=bytes([index])
            _,frames=buffer.add(packet)
            emitted.extend(frame.timestamp for frame in frames)
        self.assertGreater(len(emitted),15)
        self.assertLessEqual(29*960-emitted[-1],4*960)
        await session.close()


class UplinkFreshness(unittest.TestCase):
    def bridge(self):
        bridge=audio.Audio.__new__(audio.Audio);bridge.microphone=queue.Queue(maxsize=4)
        bridge.microphone_dropped=0;bridge.microphone_age_ms=0;bridge.sdk_write_ms=0
        bridge.muted=False;bridge.preferences={'microphone_gain':100}
        return bridge
    def test_packet_burst_preserves_every_microphone_frame(self):
        bridge=self.bridge()
        for value in (1000,2000,3000,4000):bridge.enqueue_microphone(struct.pack('<320h',*([value]*320)))
        for value in (1000,2000,3000,4000):self.assertEqual(struct.unpack('<160h',bridge.uplink()),tuple([value]*160))
        self.assertEqual(bridge.microphone_dropped,0)
    def test_microphone_recovers_a_stall_when_fresh_frames_arrive(self):
        bridge=self.bridge()
        for age,value in [(.075,1000),(.055,2000),(.035,3000),(.005,4000)]:
            bridge.microphone.put_nowait((time.monotonic()-age,struct.pack('<320h',*([value]*320))))
        self.assertEqual(struct.unpack('<160h',bridge.uplink()),tuple([3000]*160))
        self.assertEqual(bridge.microphone_dropped,2);self.assertLess(bridge.microphone_age_ms,40)
    def test_overdue_microphone_audio_is_replaced_with_silence(self):
        bridge=self.bridge();bridge.microphone.put_nowait((time.monotonic()-.2,bytes([1])*640))
        self.assertEqual(bridge.uplink(),bytes(320));self.assertEqual(bridge.microphone_dropped,1)
    def test_concurrent_capture_and_playout_remain_bounded(self):
        import threading
        bridge=self.bridge();errors=[]
        def capture():
            try:
                for value in range(1,501):
                    bridge.enqueue_microphone(struct.pack('<320h',*([value]*320)));time.sleep(.0005)
            except Exception as exc:errors.append(exc)
        worker=threading.Thread(target=capture);worker.start();last=0
        while worker.is_alive():
            value=struct.unpack('<160h',bridge.uplink())[0]
            if value:self.assertGreaterEqual(value,last);last=value
            self.assertLessEqual(bridge.microphone.qsize(),4);time.sleep(.0004)
        worker.join();self.assertEqual(errors,[]);self.assertGreater(last,400)

if __name__=='__main__':unittest.main()
