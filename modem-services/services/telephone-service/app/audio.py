"""Browser WebRTC media over private Unix IPC; modem SDK over loopback.
Audio remains in memory. No microphone or speaker on the router is opened.
"""
import fcntl
import termios
import tty
import json
import os
import queue
import select
import socket
import struct
import threading
import time
from internal_pcm import InternalFrames
from protocol import Frames, StreamingPCM, packet, scale

IPC='/run/telephone-service/media/browser.sock'

def check_browser(session=None,destination=None):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2)
        connection.connect(IPC)
        connection.sendall(packet(b'C',json.dumps({'mode':'transfer' if destination else 'check' if session else 'health','session':session,'destination':destination}).encode()))
        header=bytearray()
        while len(header)<5:
            block=connection.recv(5-len(header))
            if not block:return False
            header.extend(block)
        if header[:1]!=b'R': return False
        size=struct.unpack('!I',header[1:])[0]
        if size>1024: return False
        data=bytearray()
        while len(data)<size:
            block=connection.recv(size-len(data))
            if not block:return False
            data.extend(block)
        return bool(json.loads(data).get('available'))


def close_browser(session):
    if not session:return
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(.7);connection.connect(IPC)
        connection.sendall(packet(b'C',json.dumps({'mode':'end','session':session}).encode()))
        connection.recv(1024)

class USBPCM:
    """Mono s16le at 8 kHz, as 20 ms frames, without SDK headers."""
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY | os.O_NOFOLLOW)
        self.old = None
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.old = termios.tcgetattr(self.fd)
            tty.setraw(self.fd, termios.TCSANOW)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except BaseException:
            self.close()
            raise

    def fileno(self):
        return self.fd

    def sendall(self, frame):
        pending = memoryview(frame)
        deadline = time.monotonic() + .2
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [self.fd], [], remaining)[1]:
                raise TimeoutError('Trasmissione PCM USB bloccata')
            try:
                written = os.write(self.fd, pending)
            except BlockingIOError:
                continue
            if not written:
                raise EOFError('Canale PCM USB interrotto')
            pending = pending[written:]

    def close(self):
        if self.fd >= 0:
            try:
                if self.old is not None:
                    termios.tcsetattr(self.fd, termios.TCSANOW, self.old)
            except (OSError, termios.error):
                pass
            finally:
                os.close(self.fd)
                self.fd = -1


class MicClock:
    """Pace intact 20 ms frames, keeping a fixed long-term PCM clock."""
    EARLY = .020
    GRACE = .009
    CAPACITY = 6

    def __init__(self, now):
        self.due = now
        self.last = None
        self.advanced = 0

    def deadline(self, depth, outstanding):
        if self.last is None:
            return self.due
        # Get at most one frame ahead of the nominal clock. Never grow
        # that lead while two or more writes await acknowledgement.
        if not depth:
            target = self.due + self.GRACE
        elif outstanding >= 2:
            target = self.due
        else:
            target = self.due - (self.EARLY if depth >= 2 else self.advanced)
        return max(self.last+.011,min(self.last+.029,target))

    def sent(self, now):
        self.advanced = min(self.EARLY,max(0., self.due-now))
        self.last = now
        self.due = max(self.due+.020,now+.005)


class Audio:
    def __init__(self, preferences, session=None, usb_pcm=None, internal=None):
        self.internal = internal
        self.pcm_rate = 16000 if internal and getattr(internal,'preferred_rate',8000)==16000 else 8000
        self.browser_failure = False
        self.fallback = bool(internal and self.pcm_rate==8000)
        self.alsa = InternalFrames(self.pcm_rate) if internal else None
        self.preferences = preferences
        self.muted = False
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.connected = threading.Event()
        self.microphone = queue.Queue(maxsize=MicClock.CAPACITY if self.pcm_rate==16000 else 5 if internal else 4)
        self.tx_depth_peak = 0
        self.tx_age_total_ms = 0.
        self.tx_age_count = 0
        self.tx_bursts = 0
        self.tx_last_arrival = None
        self.tx_counts = dict(input=0, startup=0, overflow=0, catchup=0, expired=0,
                              empty=0, muted=0, delivered=0)
        self.last_playout = None
        self.high_delay_since = None
        self.tx_peak_age_ms = 0
        self.microphone_dropped = 0
        self.microphone_age_ms = 0
        self.sdk_write_ms = 0
        self.rx_chunk_ms = 0
        self.rx_assembly_ms = 0
        self.rx_gap_ms = 0
        self.gaps = {'tx':0,'rx':0,'tx_max_ms':0,'rx_max_ms':0}
        self.last_rx = None
        self.first_rx_ms = None
        self.sdk_connected_ms = None
        self.created = time.monotonic()
        self.received = 0
        self.transmitted = 0
        self.rx_frames = 0
        self.error = None
        self.sdk = None
        self.listener = None
        self.transport = None
        self.threads = []
        self.write_lock = threading.Lock()
        try:
            self.usb_enabled = threading.Event()
            self.usb = USBPCM(usb_pcm) if usb_pcm else None
            if self.usb is None and not self.internal:
                self.listener = socket.socket()
                self.listener.bind(('127.0.0.1', 15041))
                self.listener.listen(1)
                self.listener.settimeout(.2)
            self.transport=socket.socket(socket.AF_UNIX)
            self.transport.settimeout(2)
            self.transport.connect(IPC)
            self.transport.setblocking(False)
            self.send(b'C',json.dumps({'mode':'call','session':session}).encode())
            self.thread(self.browser_receive)
            self.thread(self.pump)
            if not self.ready.wait(4) or self.stop.is_set():
                raise RuntimeError('Audio del browser non disponibile')
        except BaseException:
            self.close()
            raise

    def thread(self, target):
        thread = threading.Thread(target=target, daemon=True)
        self.threads.append(thread)
        thread.start()

    def send(self, kind, data):
        message = memoryview(packet(kind, data))
        with self.write_lock:
            deadline = time.monotonic() + .3
            while message:
                if not select.select([], [self.transport], [], max(0, deadline-time.monotonic()))[1]:
                    raise TimeoutError('Browser audio backpressure')
                try:
                    sent = os.write(self.transport.fileno(), message)
                except BlockingIOError:
                    continue
                if sent <= 0:
                    raise EOFError()
                message = message[sent:]

    def fail(self, exc):
        if not self.stop.is_set():
            self.error = str(exc)
        self.stop.set()

    def browser_receive(self):
        frames = Frames()
        try:
            while not self.stop.is_set():
                if not select.select([self.transport], [], [], .2)[0]:
                    if self.transport.fileno()<0:
                        raise EOFError('Collegamento browser terminato')
                    continue
                data = os.read(self.transport.fileno(), 32768)
                if not data:
                    raise EOFError('Collegamento browser chiuso')
                for kind, data in frames.feed(data):
                    if kind == b'R':
                        metadata = json.loads(data)
                        if not metadata.get('speaker_open') or not metadata.get('microphone_open'):
                            raise RuntimeError('Microfono del browser non pronto')
                        self.ready.set()
                    elif kind == b'M':
                        if len(data) != 640:
                            raise ValueError('Formato microfono non valido')
                        self.enqueue_microphone(data)
                    elif kind == b'X':
                        raise RuntimeError('Audio del browser interrotto')
        except Exception as exc:
            self.fail(exc)

    def count_tx(self, key):
        if hasattr(self, 'tx_counts'):
            self.tx_counts[key] += 1

    def enqueue_microphone(self, data):
        self.count_tx('input')
        if self.muted:
            data = bytes(len(data))
        arrival = time.monotonic()
        last = getattr(self,'tx_last_arrival',None)
        if last is not None and arrival-last < .005:
            self.tx_bursts = getattr(self,'tx_bursts',0)+1
        self.tx_last_arrival = arrival
        q = self.microphone
        try:
            q.put_nowait((arrival,data))
        except queue.Full:
            # One producer. Only remove the oldest block if the consumer
            # has not already freed a slot since put_nowait returned Full.
            with q.mutex:
                if len(q.queue) >= q.maxsize:
                    q.queue.popleft()
                    self.microphone_dropped += 1
                    self.count_tx('overflow')
            q.put_nowait((arrival,data))
        self.tx_depth_peak = max(getattr(self,'tx_depth_peak',0),q.qsize())

    def uplink(self):
        # A burst of 4 frames needs 60 ms to play. A fresh packet arriving
        # while it drains is normal. Only trim early after a real output stall.
        now = time.monotonic()
        last = getattr(self, 'last_playout', None)
        self.last_playout = now
        stalled = last is not None and now-last > .065
        preserve = bool(getattr(self, 'internal', None)) and not stalled
        while True:
            try:
                captured, frame = self.microphone.get_nowait()
            except queue.Empty:
                self.count_tx('empty')
                self.microphone_age_ms = 0
                return bytes(getattr(self,"pcm_rate",8000)//25)
            age = max(0, time.monotonic()-captured)
            if age > .100:
                self.microphone_dropped += 1
                self.count_tx('expired')
                continue
            # Trim a sustained offset one frame at a time, never an isolated burst.
            if preserve and age > .060:
                if getattr(self,'high_delay_since',None) is None:
                    self.high_delay_since = now
                if now-self.high_delay_since >= 1.0 and self.microphone.qsize() >= 2:
                    self.high_delay_since = None
                    self.microphone_dropped += 1
                    self.count_tx('catchup')
                    continue
            else:
                self.high_delay_since = None
            if not preserve and age > .040:
                with self.microphone.mutex:
                    pending = self.microphone.queue
                    skip = bool(pending and time.monotonic()-pending[-1][0] <= .020)
                if skip:
                    self.microphone_dropped += 1
                    self.count_tx('catchup')
                    continue
            break
        self.microphone_age_ms = age*1000
        self.tx_age_total_ms = getattr(self,'tx_age_total_ms',0.) + self.microphone_age_ms
        self.tx_age_count = getattr(self,'tx_age_count',0) + 1
        self.tx_peak_age_ms = max(getattr(self,'tx_peak_age_ms',0), self.microphone_age_ms)
        if self.muted:
            self.count_tx('muted')
            return bytes(getattr(self,"pcm_rate",8000)//25)
        self.count_tx('delivered')
        factor = self.preferences['microphone_gain']/100
        if getattr(self,"pcm_rate",8000)==16000:
            return frame if factor==1 else scale(frame,factor)
        values = struct.unpack('<320h', frame)
        return struct.pack('<160h', *(max(-32768, min(32767, round((values[i]+values[i+1])*.5*factor))) for i in range(0,320,2)))

    def observe_gap(self, side, ms):
        if ms >= 100:
            self.gaps[side] += 1
        key = side+'_max_ms'
        self.gaps[key] = max(self.gaps[key],round(ms,1))

    def latency(self):
        return {**(self.alsa.metrics() if getattr(self,'alsa',None) else {}),
                'pcm_rate':getattr(self,'pcm_rate',8000), 'pcm_fallback':getattr(self,'fallback',False),
                'gaps':dict(getattr(self,'gaps',{})),
                'tx_queue_ms':round(self.microphone_age_ms,1),
                'tx_mean_age_ms':round(self.tx_age_total_ms/max(1,self.tx_age_count),1),
                'tx_peak_depth':self.tx_depth_peak,
                'tx_close_arrivals':self.tx_bursts,
                'tx_queued_frames':self.microphone.qsize(),
                'tx_discarded_frames':self.microphone_dropped,
                'tx_counts':dict(self.tx_counts),
                'tx_peak_age_ms':round(self.tx_peak_age_ms,1),
                'sdk_write_ms':round(self.sdk_write_ms,1),
                'rx_chunk_ms':round(self.rx_chunk_ms,1),
                'rx_assembly_ms':round(self.rx_assembly_ms,1),
                'rx_gap_ms':round(self.rx_gap_ms,1),
                'first_rx_ms':self.first_rx_ms,
                'sdk_connected_ms':self.sdk_connected_ms,
                'sdk_first_rx_ms':None if self.first_rx_ms is None or self.sdk_connected_ms is None else round(self.first_rx_ms-self.sdk_connected_ms,1)}

    def pump(self):
        # Recover only the local PCM transport. The call and browser session stay open.
        try:
            self.pump_once()
        except Exception as exc:
            if self.stop.is_set():
                return
            if not self.internal or self.pcm_rate!=16000 or self.browser_failure:
                self.fail(exc)
                return
            self.connected.clear()
            self.fallback=True
            self.pcm_rate=8000
            with self.microphone.mutex:
                # Purge the old stream atomically before reducing capacity.
                stale=len(self.microphone.queue)
                self.microphone.queue.clear()
                self.microphone.maxsize=5
                self.microphone_dropped+=stale
                self.tx_counts['startup']+=stale
            self.alsa=InternalFrames(8000)
            self.last_rx=self.last_playout=self.high_delay_since=None
            import logging
            logging.warning('Ripiego audio locale a 8 kHz (%s)',type(exc).__name__)
            if self.stop.wait(.22):
                return
            try:
                self.pump_once()
            except Exception as retry:
                self.fail(retry)

    def pump_once(self):
        frames = self.alsa or StreamingPCM()
        try:
            if self.internal:
                while not self.usb_enabled.wait(.05):
                    if self.stop.is_set():
                        return
                if self.stop.is_set():
                    return
                stream=self.internal.open(rate=self.pcm_rate)
                self.sdk=stream
                if self.stop.is_set():
                    stream.close()
                    return
                frames.last_ack=frames.last_data=time.monotonic()
            elif self.usb:
                while not self.usb_enabled.wait(.05):
                    if self.stop.is_set():
                        return
                stream = self.usb
                pending = bytearray()
            else:
                while not self.stop.is_set():
                    try:
                        self.sdk, _ = self.listener.accept()
                        break
                    except socket.timeout:
                        continue
                if self.stop.is_set():
                    return
                self.listener.close()
                self.sdk.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                self.sdk.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,2048)
                self.sdk.settimeout(.2)
                stream = self.sdk
            while not self.microphone.empty():
                try:
                    self.microphone.get_nowait()
                    self.microphone_dropped += 1
                    self.count_tx('startup')
                except queue.Empty:
                    break
            self.sdk_connected_ms=round((time.monotonic()-self.created)*1000,1)
            if not self.usb and not self.internal:
                self.connected.set()
            last_sent = None
            next_tx = time.monotonic()
            clock = MicClock(next_tx) if self.internal and self.pcm_rate==16000 else None
            submitted = 0
            while not self.stop.is_set():
                now = time.monotonic()
                if self.internal and now-min(frames.last_ack,frames.last_data)>(1.5 if self.pcm_rate==16000 else 3):
                    raise RuntimeError('Audio interno bloccato in '+('ricezione' if frames.last_data<frames.last_ack else 'trasmissione'))
                if clock:
                    next_tx = clock.deadline(self.microphone.qsize(),submitted-frames.tx_frames)
                if now >= next_tx:
                    data = self.uplink()
                    started=time.monotonic()
                    stream.sendall(data)
                    self.sdk_write_ms=(time.monotonic()-started)*1000
                    sent=time.monotonic()
                    if last_sent is not None:self.observe_gap('tx',(sent-last_sent)*1000)
                    last_sent=sent
                    self.transmitted += len(data)
                    if clock:
                        submitted += 1
                        clock.sent(sent)
                        next_tx = clock.deadline(self.microphone.qsize(),submitted-frames.tx_frames)
                    else:
                        next_tx = max(next_tx+.02,time.monotonic()+.005)
                wait = min(.01,max(0.,next_tx-time.monotonic()))
                if clock and self.microphone.qsize()<2:
                    # Re-evaluate the deadline as new frames arrive, including
                    # during the short grace period. No blocking on an empty mic.
                    wait = min(wait,.003)
                if select.select([stream], [], [], wait)[0]:
                    if self.usb:
                        raw = os.read(stream.fileno(), 4096)
                        if not raw:
                            raise EOFError('Audio USB disconnesso')
                        pending.extend(raw)
                        size = len(pending) & ~1
                        if not size:
                            continue
                        # Reuse the validated sample pipeline with complete s16 samples.
                        block = struct.pack('<II', 1, size) + pending[:size]
                        del pending[:size]
                        self.connected.set()
                    else:
                        block = stream.recv(32768)
                    if not block:
                        raise EOFError('Canale audio del modem chiuso')
                    if not self.usb and hasattr(socket,'TCP_QUICKACK'):
                        try:self.sdk.setsockopt(socket.IPPROTO_TCP,socket.TCP_QUICKACK,1)
                        except OSError:pass
                    now=time.monotonic()
                    for _, data in frames.feed(block):
                        if self.last_rx is not None and now!=self.last_rx:
                            self.rx_gap_ms=(now-self.last_rx)*1000
                            self.observe_gap('rx',self.rx_gap_ms)
                        self.last_rx=now
                        if self.first_rx_ms is None:self.first_rx_ms=round((now-self.created)*1000,1)
                        self.received += len(data)
                        data = scale(data, self.preferences['speaker_volume']/100)
                        if self.pcm_rate==8000:
                            data = b''.join(data[i:i+2]*2 for i in range(0,len(data),2))
                        try:
                            self.send(b'A', data)
                        except Exception:
                            self.browser_failure=True
                            raise
                    if self.internal and frames.completed and frames.tx_frames:
                        self.connected.set()
                    self.rx_frames=frames.completed
                    self.rx_chunk_ms=frames.last_size*500/self.pcm_rate
                    self.rx_assembly_ms=frames.assembly_ms
                    if frames.ended:
                        raise EOFError('Audio terminato dal modem')
        finally:
            if self.internal and self.sdk:
                try:self.sdk.shutdown(socket.SHUT_RDWR)
                except OSError:pass
                self.sdk.close()

    def close(self):
        self.stop.set()
        for stream in (self.sdk, self.listener):
            if stream:
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                stream.close()
        if self.transport:
            try:self.transport.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            self.transport.close()
        for thread in self.threads:
            thread.join(timeout=.5)
        if getattr(self,"usb",None):
            self.usb.close()
