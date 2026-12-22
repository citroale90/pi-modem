"""Canale AT diretto oppure tramite broker Unix socket."""
from __future__ import annotations
import asyncio, json, logging, os, socket
log=logging.getLogger('modem.at')
class ATError(Exception): pass
class ATBusyError(ATError): pass
class ATChannel:
    def __init__(self, port='/dev/ttyUSB3', baudrate=115200, timeout=3.0, mode=None, socket_path=None):
        self.port=port; self.baudrate=baudrate; self.timeout=timeout
        self.mode=(mode or os.environ.get('AT_MODE','socket')).strip().lower()
        self.socket_path=socket_path or os.environ.get('AT_SOCKET','/run/modem-at/at.sock')
        self._lock=asyncio.Lock()
    async def command(self, cmd:str, expect='OK')->str:
        async with self._lock:
            if self.mode=='socket': return await asyncio.to_thread(self._socket_command,cmd)
            return await asyncio.to_thread(self._direct_command,cmd,expect)
    def _socket_command(self,cmd):
        req={'action':'command','command':cmd,'timeout':self.timeout}
        s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); s.settimeout(self.timeout+2)
        try:
            s.connect(self.socket_path); s.sendall((json.dumps(req)+'\n').encode())
            buf=b''
            while b'\n' not in buf:
                chunk=s.recv(65536)
                if not chunk: break
                buf+=chunk
                if len(buf)>1024*1024: raise ATError('risposta broker troppo grande')
            data=json.loads(buf.split(b'\n',1)[0] or b'{}')
        except (OSError,TimeoutError,json.JSONDecodeError) as e:
            raise ATError(f'broker AT non disponibile ({self.socket_path}): {e}') from e
        finally: s.close()
        if not data.get('ok'): raise ATError(data.get('error') or 'comando AT rifiutato dal broker')
        lines=data.get('lines') or []
        return '\n'.join([*lines,'OK'])
    def _direct_command(self,cmd,expect):
        try: import serial
        except ImportError as e: raise ATError(f'pyserial non disponibile: {e}') from e
        try:
            with serial.Serial(self.port,self.baudrate,timeout=self.timeout) as ser:
                ser.reset_input_buffer(); ser.write((cmd+'\r\n').encode())
                lines=[]
                while True:
                    line=ser.readline()
                    if not line: break
                    text=line.decode(errors='replace').strip()
                    if not text or text==cmd: continue
                    lines.append(text)
                    if text in ('OK','ERROR') or text.startswith('+CME ERROR') or text.startswith('+CMS ERROR'): break
        except serial.SerialException as e:
            msg=str(e)
            if 'Device or resource busy' in msg or 'Errno 16' in msg: raise ATBusyError(f'porta {self.port} occupata: {e}') from e
            raise ATError(f'porta {self.port} non accessibile: {e}') from e
        raw='\n'.join(lines); last=lines[-1] if lines else ''
        if last=='ERROR' or last.startswith('+CME ERROR') or last.startswith('+CMS ERROR'): raise ATError(f"comando '{cmd}' rifiutato: {last}")
        if expect and expect not in lines: raise ATError(f"comando '{cmd}': timeout/risposta inattesa ({raw!r})")
        return raw
