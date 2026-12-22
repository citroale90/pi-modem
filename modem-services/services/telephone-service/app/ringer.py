"""Local playback of the original ring.wav; no microphone or router dependency."""
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from protocol import scale

ASSET = Path('/app/assets/ring.wav')
SOUND_SYS = Path('/sys/class/sound')
SOUND_DEV = Path('/dev/snd')


def sound_device():
    selected = os.environ.get('TELEPHONE_RING_DEVICE', 'auto')
    if selected != 'auto':
        return selected if SOUND_DEV.exists() else None
    # Docker masks /proc/asound by default. Read the card's stable ALSA ID
    # through the already-mounted, read-only sysfs, and verify playback exists.
    try:
        for card in sorted(SOUND_SYS.glob('card[0-9]*')):
            index = card.name.removeprefix('card')
            if not index.isdigit():
                continue
            identity = (card/'id').read_text().strip()
            if identity == 'sndrpigooglevoi' and (SOUND_DEV/f'pcmC{index}D0p').exists():
                return 'plughw:sndrpigooglevoi,0'
    except OSError:
        pass
    # Compatibility for installations without sysfs but with ALSA proc entries.
    try:
        cards = Path('/proc/asound/cards').read_text()
        match = re.search(r'^\s*(\d+)\s+\[sndrpigooglevoi\s*\]', cards, re.M)
        if match and (SOUND_DEV/f'pcmC{match.group(1)}D0p').exists():
            return 'plughw:sndrpigooglevoi,0'
    except OSError:
        pass
    return None


def available():
    return bool(sound_device() and ASSET.is_file())


class Ringer:
    def __init__(self, preferences, max_seconds=None):
        self.preferences = preferences
        self.stop = threading.Event()
        self.error = None
        self.written = 0
        self._close_lock = threading.Lock()
        self._closed = False
        self.timer = None
        device = sound_device()
        if not device:
            raise RuntimeError('Scheda audio locale non collegata')
        if not ASSET.is_file():
            raise RuntimeError('File della suoneria locale non disponibile')
        self.process = subprocess.Popen(
            ['aplay', '-q', '-D', device, '-t', 'raw', '-f', 'S16_LE', '-r', '16000', '-c', '1'],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.thread = threading.Thread(target=self.play, daemon=True)
        self.thread.start()
        if max_seconds is not None:
            self.timer = threading.Timer(max_seconds, self.close)
            self.timer.daemon = True
            self.timer.start()

    def play(self):
        import av
        try:
            while not self.stop.is_set():
                with av.open(str(ASSET)) as audio:
                    resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
                    next_frame = time.monotonic()
                    for source in audio.decode(audio=0):
                        for frame in resampler.resample(source):
                            if self.stop.is_set():
                                return
                            raw = bytes(frame.planes[0])[:frame.samples*2]
                            self.process.stdin.write(scale(raw, self.preferences['ring_volume']/100))
                            self.written += len(raw)
                            next_frame += frame.samples/16000
                            self.stop.wait(max(0, next_frame-time.monotonic()))
                self.stop.wait(.4)
        except Exception as exc:
            if not self.stop.is_set():
                self.error = 'Riproduzione della suoneria sul Raspberry non riuscita'
                logging.warning('Local ringtone playback failed: %s', exc)
        finally:
            self.close()

    def close(self):
        self.stop.set()
        with self._close_lock:
            if not self._closed:
                self._closed = True
                if self.timer:
                    self.timer.cancel()
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=1)
                detail = self.process.stderr.read(2048).decode(errors='replace').strip()
                if detail and self.error:
                    logging.warning('Local ringtone ALSA: %s', detail)
                    if 'busy' in detail.lower():
                        self.error = 'Altoparlante del Raspberry già in uso da un altro servizio'
                self.process.stdin.close()
                self.process.stderr.close()
        if threading.current_thread() is not self.thread:
            self.thread.join(timeout=.5)
