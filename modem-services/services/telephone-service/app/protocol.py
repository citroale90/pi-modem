import struct
import time


class StreamingPCM:
    """Validate SDK framing, release complete samples without waiting for a block."""
    def __init__(self):
        self.buffer=bytearray();self.remaining=0;self.ended=False
        self.completed=0;self.last_size=0;self.assembly_ms=0;self.started=0

    def feed(self,data):
        if self.ended:
            if data:raise ValueError('Audio after modem end marker')
            return []
        self.buffer.extend(data)
        if len(self.buffer)>131072:raise ValueError('Audio buffer limit')
        frames=[]
        while True:
            if not self.remaining:
                if len(self.buffer)<8:break
                kind,size=struct.unpack_from('<II',self.buffer);del self.buffer[:8]
                if kind==0:
                    if size or self.buffer:raise ValueError('Invalid modem end marker')
                    self.ended=True;break
                if kind!=1 or not 0<size<=16384 or size%2:raise ValueError('Invalid modem audio frame')
                self.remaining=size;self.last_size=size;self.started=time.monotonic()
            size=min(self.remaining,len(self.buffer)//2*2,320)
            if not size:break
            frames.append((1,bytes(self.buffer[:size])));del self.buffer[:size];self.remaining-=size
            if not self.remaining:
                self.completed+=1;self.assembly_ms=(time.monotonic()-self.started)*1000
        return frames


class Frames:
    def __init__(self, sdk=False):
        self.buffer = bytearray()
        self.sdk = sdk
        self.ended = False

    def feed(self, data):
        self.buffer.extend(data)
        if len(self.buffer) > 131072:
            raise ValueError('Audio buffer limit')
        frames = []
        header = 8 if self.sdk else 5
        while len(self.buffer) >= header:
            if self.sdk:
                kind, size = struct.unpack_from('<II', self.buffer)
                if kind == 0:
                    self.ended = True
                    self.buffer.clear()
                    break
                if kind != 1 or not 0 < size <= 16384 or size % 2:
                    raise ValueError('Invalid modem audio frame')
            else:
                kind = bytes(self.buffer[:1])
                size = struct.unpack_from('!I', self.buffer, 1)[0]
                if size > 65536:
                    raise ValueError('Invalid Aegis frame')
            if len(self.buffer) < header + size:
                break
            frames.append((kind, bytes(self.buffer[header:header+size])))
            del self.buffer[:header+size]
        return frames


def packet(kind, data):
    return kind + struct.pack('!I', len(data)) + data


def scale(data, factor):
    if len(data) % 2:
        raise ValueError('Invalid sample alignment')
    values = struct.unpack('<' + 'h'*(len(data)//2), data)
    return struct.pack('<' + 'h'*len(values), *(max(-32768, min(32767, round(v*factor))) for v in values))
