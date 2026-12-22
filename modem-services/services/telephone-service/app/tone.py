"""Generate a local two-tone ringer at image build time."""
import math
import struct
import wave

if __name__ == "__main__":
    with wave.open("/app/assets/ring.wav", "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        for i in range(48000):
            t = i / 16000
            envelope = max(0, min(1, t * 80, (1 - t) * 80))
            v = sum(math.sin(2 * math.pi * hz * t) for hz in (440, 480))
            w.writeframesraw(struct.pack("<h", int(v * 5000 * envelope)))
