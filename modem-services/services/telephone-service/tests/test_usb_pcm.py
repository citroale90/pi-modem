import os, pty, select, socket, struct, tempfile, time, unittest, termios
from pathlib import Path
from unittest.mock import patch
import audio
from protocol import packet, Frames

class USBTests(unittest.TestCase):
    def test_usb_bidirectional_and_mute(self):
        with tempfile.TemporaryDirectory() as d:
            path=d+'/test.sock'
            listener=socket.socket(socket.AF_UNIX)
            listener.bind(path)
            listener.listen(1)
            master,slave=pty.openpty()
            old=termios.tcgetattr(slave)
            self.addCleanup(os.close,master)
            self.addCleanup(os.close,slave)
            self.addCleanup(listener.close)
            ready=packet(b'R',b'{"speaker_open":true,"microphone_open":true}')
            import threading
            peers=[]
            def serve():
                client,_=listener.accept()
                peers.append(client)
                client.sendall(ready)
            server=threading.Thread(target=serve,daemon=True)
            server.start()
            with patch.object(audio,'IPC',path):
                a=audio.Audio({'speaker_volume':100,'microphone_gain':100},session='synthetic',usb_pcm=os.ttyname(slave))
            self.addCleanup(a.close)
            peer=peers[0]
            self.addCleanup(peer.close)
            peer.settimeout(1)
            self.assertFalse(a.connected.is_set())
            self.assertIsNone(a.listener)
            self.assertFalse(select.select([master],[],[],.08)[0])
            a.usb_enabled.set()
            self.assertTrue(select.select([master],[],[],1)[0])
            self.assertFalse(any(os.read(master,4096)))
            raw=struct.pack('<160h',*range(160))
            os.write(master,raw[:3])
            time.sleep(.025)
            os.write(master,raw[3:])
            self.assertTrue(a.connected.wait(1))
            output=bytearray()
            frames=Frames()
            while len(output)<640:
                data=peer.recv(4096)
                self.assertTrue(data)
                for k,v in frames.feed(data):
                    if k==b'A':output.extend(v)
            self.assertEqual(bytes(output),b''.join(struct.pack('<hh',i,i) for i in range(160)))
            for muted in (False,True):
                a.muted=muted
                while select.select([master],[],[],0)[0]:os.read(master,4096)
                peer.sendall(packet(b'M',struct.pack('<320h',*([2100]*320))))
                incoming=bytearray()
                while len(incoming)<960:
                    self.assertTrue(select.select([master],[],[],1)[0])
                    incoming.extend(os.read(master,4096))
                self.assertEqual(any(incoming),not muted)
            self.assertIsNone(a.error)
            a.close()
            self.assertEqual(termios.tcgetattr(slave),old)
            self.assertTrue(all(not t.is_alive() for t in a.threads))

    def test_unavailable_audio_port(self):
        with self.assertRaises(FileNotFoundError):
            audio.Audio({},usb_pcm='/dev/ttyNonexistentForTest')
