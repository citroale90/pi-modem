"""Private, per-call PCM transport to the SIM8200 M44A audio devices."""
import logging
import hashlib
from pathlib import Path
import re
import socket
import struct
import time

class InternalPCM:
    def __init__(self, modem, port):
        self.modem = modem
        self.port = port
        self.directory = None

    def adb(self, *args):
        return self.modem.adb(['-s', self.modem.serial, *args]).strip()

    def routes_on(self):
        rows = self.adb('shell', 'tinymix get 1068 && tinymix get 1808').splitlines()
        if len(rows) != 2 or not all(re.match(r'^(On|Off),', r.strip()) for r in rows):
            raise RuntimeError('Stato dei percorsi audio non riconosciuto')
        return all(r.strip().startswith('On,') for r in rows)

    def ensure_routes(self):
        # Called only after prepare() has identified the supported audio platform.
        if self.routes_on():
            return
        logging.warning('Ripristino dei percorsi audio interni dopo il reset')
        self.adb('shell', 'tinymix set 1068 1 1 && tinymix set 1808 1 1')
        if not self.routes_on():
            raise RuntimeError('Percorsi audio interni del modem non attivi')

    def prepare(self):
        src = Path(__file__).with_name('pcm-arm')
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        if self.adb('shell', 'uname -m && cat /sys/devices/soc0/machine').split() != ['armv7l','SDXPRAIRIE']:
            raise RuntimeError('Piattaforma audio del modem non riconosciuta')
        self.ensure_routes()
        path = self.adb('shell', 'mktemp -d /tmp/pi-tel-XXXXXXXX')
        if not re.fullmatch(r'/tmp/pi-tel-[A-Za-z0-9]{8}', path):
            raise RuntimeError('Cartella temporanea audio non disponibile')
        self.directory = path
        self.helper = path + '/pcm-arm'
        self.adb('push', str(src), self.helper)
        result = self.adb('shell', 'chmod 700 '+self.helper+' && sha256sum '+self.helper)
        if result.split() != [digest,self.helper]:
            raise RuntimeError('Componente audio interno non verificato')
        # In-memory handshake only. No PCM device opens until a call is answered.
        self.preferred_rate = 8000
        self.check_transport(8000)
        try:
            self.check_transport(16000)
            self.preferred_rate = 16000
        except (OSError, EOFError, RuntimeError):
            logging.warning('Verifica canale a 16 kHz fallita, disponibile a 8 kHz')

    def check_transport(self, rate):
        with self.open(check=True,rate=rate) as sock:
            pattern = (bytes(range(256)) + bytes(64)) * (rate//8000)
            sock.sendall(pattern)
            if self.exact(sock,len(pattern)+16) != struct.pack('<II',1,len(pattern))+pattern+struct.pack('<II',2,32638):
                raise RuntimeError('Verifica del canale audio interno fallita')

    @staticmethod
    def exact(sock, size):
        buf = bytearray()
        while len(buf)<size:
            data = sock.recv(size-len(buf))
            if not data:
                raise EOFError('Canale interno del modem chiuso')
            buf.extend(data)
        return bytes(buf)

    def open(self, check=False, rate=8000):
        if rate not in (8000,16000): raise ValueError("Frequenza non valida")
        if not self.directory:
            raise RuntimeError('Componente audio assente')
        s = socket.create_connection(('127.0.0.1',self.port),timeout=1.5)
        try:
            s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            cmd = 'exec:exec '+self.helper+(' --check' if check else ' --call')+('-hd' if rate==16000 else '')
            for request in ('host:transport:'+self.modem.serial,cmd):
                body=request.encode()
                s.sendall(('%04x'%len(body)).encode()+body)
                if self.exact(s,4)!=b'OKAY':
                    raise RuntimeError('Avvio canale interno fallito')
            if not check:
                s.settimeout(.3)
            return s
        except BaseException:
            s.close()
            raise

    def close(self):
        if self.directory:
            self.adb('shell', 'rm -f '+self.helper+' && rmdir '+self.directory)
            self.directory = None


class InternalFrames:
    """Track PCM write acknowledgements separately from downlink samples."""
    errors={1:'apertura ricezione',2:'apertura trasmissione',3:'lettura',4:'scrittura',5:'avvio ricezione'}
    def __init__(self, rate=8000):
        if rate not in (8000,16000): raise ValueError("Frequenza non valida")
        self.size=rate//25
        self.buffer=bytearray()
        self.tx_frames=self.completed=self.tx_signal=self.rx_signal=0
        self.last_size=self.assembly_ms=0
        self.ended=False
        self.started=None
        self.last_ack=self.last_data=time.monotonic()

    def metrics(self):
        return dict(alsa_tx_frames=self.tx_frames,alsa_rx_frames=self.completed,
                    tx_signal_frames=self.tx_signal,rx_signal_frames=self.rx_signal)

    def feed(self,data):
        if not self.buffer:
            self.started=time.monotonic()
        self.buffer.extend(data)
        if len(self.buffer)>65536:
            raise ValueError('Troppi dati audio interni')
        while len(self.buffer)>=8:
            kind,value=struct.unpack_from('<II',self.buffer)
            if kind==3:
                raise RuntimeError('Audio interno del modem, errore di '+self.errors.get(value,'protocollo'))
            if kind==2 and value<=32768:
                del self.buffer[:8]
                self.last_ack=time.monotonic()
                self.tx_frames+=1
                self.tx_signal+=int(value>=160)
            elif kind==1 and value==self.size:
                if len(self.buffer)<8+value:
                    break
                frame=bytes(self.buffer[8:8+value])
                del self.buffer[:8+value]
                self.completed+=1
                self.last_data=time.monotonic()
                self.assembly_ms=(self.last_data-self.started)*1000
                self.last_size=value
                self.rx_signal+=int(any(abs(x)>=160 for x in struct.unpack('<%dh'%(value//2),frame)))
                yield 1,frame
            else:
                raise ValueError('Protocollo audio interno non riconosciuto')
            self.started=time.monotonic()
