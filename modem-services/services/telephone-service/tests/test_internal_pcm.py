import os, select, socket, struct, tempfile, time, threading, unittest
from unittest.mock import patch, Mock
import audio
from internal_pcm import InternalFrames, InternalPCM
from protocol import packet, Frames

class InternalTests(unittest.TestCase):
    def test_fragmentation(self):
        frames=InternalFrames()
        sample=struct.pack('<h',-1100)*160
        data=struct.pack('<II',2,500)+struct.pack('<II',1,320)+sample+struct.pack('<II',2,0)
        returned=[]
        for byte in data:
            returned.extend(frames.feed(bytes([byte])))
        self.assertEqual(returned,[(1,sample)])
        self.assertEqual(frames.metrics(),dict(alsa_tx_frames=2,alsa_rx_frames=1,tx_signal_frames=1,rx_signal_frames=1))
        with self.assertRaisesRegex(RuntimeError,'scrittura'):
            list(frames.feed(struct.pack('<II',3,4)))
        with self.assertRaises(ValueError):
            list(InternalFrames().feed(struct.pack('<II',1,420)))

    def test_disabled_until_answer_and_bidirectional(self):
        with tempfile.TemporaryDirectory() as d:
            path=d+'/test.sock'
            listener=socket.socket(socket.AF_UNIX)
            listener.bind(path)
            listener.listen(1)
            self.addCleanup(listener.close)
            local,modem=socket.socketpair()
            self.addCleanup(local.close)
            self.addCleanup(modem.close)
            modem.settimeout(1)
            bridge=Mock()
            bridge.open.return_value=local
            peers=[]
            def serve():
                client,_=listener.accept()
                peers.append(client)
                client.sendall(packet(b'R',b'{"speaker_open":true,"microphone_open":true}'))
            threading.Thread(target=serve,daemon=True).start()
            with patch.object(audio,'IPC',path):
                a=audio.Audio({'speaker_volume':100,'microphone_gain':100},session='synthetic',internal=bridge)
            peer=peers[0]
            self.addCleanup(peer.close)
            self.addCleanup(a.close)
            peer.settimeout(1)
            bridge.open.assert_not_called()
            a.usb_enabled.set()
            self.assertEqual(InternalPCM.exact(modem,320),bytes(320))
            incoming=struct.pack('<h',1211)*160
            modem.sendall(struct.pack('<II',1,320)+incoming)
            frames=Frames()
            output=[]
            while not output:
                block=peer.recv(4096)
                self.assertTrue(block)
                output.extend(data for k,data in frames.feed(block) if k==b'A')
            self.assertEqual(output,[incoming*2])
            self.assertFalse(a.connected.is_set())
            modem.sendall(struct.pack('<II',2,0))
            self.assertTrue(a.connected.wait(1))
            for muted in (False,True):
                a.muted=muted
                while select.select([modem],[],[],0)[0]:
                    InternalPCM.exact(modem,320)
                peer.sendall(packet(b'M',incoming*2))
                data=InternalPCM.exact(modem,320*5)
                self.assertEqual(incoming in data,not muted)
            self.assertEqual(a.latency()['rx_signal_frames'],1)
            self.assertIsNone(a.error)
            a.close()
            self.assertTrue(all(not t.is_alive() for t in a.threads))

class PlayoutTests(unittest.TestCase):
    def setUp(self):
        import queue
        self.b=b=audio.Audio.__new__(audio.Audio)
        b.internal=True
        b.microphone=queue.Queue(maxsize=5)
        b.microphone_dropped=0
        b.muted=False
        b.preferences={'microphone_gain':100}
        from collections import Counter
        b.tx_counts=Counter()
        self.now=5
        clk=patch.object(audio.time,'monotonic',lambda:self.now)
        clk.start()
        self.addCleanup(clk.stop)

    def push(self,n):
        self.b.enqueue_microphone(struct.pack('<h',n)*320)

    def pull(self):
        return struct.unpack_from('<h',self.b.uplink())[0]

    def test_jitter_retains_speech(self):
        for i in range(1,5):self.push(i)
        self.assertEqual(self.pull(),1)
        self.now+=.020
        self.assertEqual(self.pull(),2)
        self.now+=.023
        self.push(5)
        self.assertEqual(self.pull(),3)
        self.assertEqual(self.b.microphone_dropped,0)

    def test_expired_silence_overflow_and_mute(self):
        for i in range(6):self.push(i)
        self.now+=.2
        self.b.muted=True
        self.push(42)
        self.b.muted=False
        self.assertEqual(self.pull(),0)
        self.assertEqual(self.b.tx_counts['overflow'],2)
        self.assertEqual(self.b.tx_counts['expired'],4)
        self.assertEqual(self.b.tx_counts['empty'],0)
        self.assertEqual(self.pull(),0)
        self.assertEqual(self.b.tx_counts['empty'],1)

    def test_resume_after_real_stall(self):
        self.pull()
        self.push(1)
        self.now+=.09
        self.push(2)
        self.assertEqual(self.pull(),2)
        self.assertEqual(self.b.tx_counts['catchup'],1)

class RouteRearmTests(unittest.TestCase):
    def pcm(self, results):
        modem=Mock(serial='TESTSERIAL')
        modem.adb.side_effect=results
        return InternalPCM(modem,15039),modem

    def test_ready_routes_are_not_touched(self):
        pcm,modem=self.pcm(['On, Off\nOn, Off'])
        pcm.ensure_routes()
        self.assertEqual(modem.adb.call_count,1)

    def test_off_routes_are_rearmed_and_rechecked(self):
        pcm,modem=self.pcm(['Off, Off\nOff, Off','','On, Off\nOn, Off'])
        pcm.ensure_routes()
        self.assertEqual(modem.adb.call_count,3)
        set_cmd=modem.adb.call_args_list[1][0][0][-1]
        self.assertIn('tinymix set 1068 1 1',set_cmd)
        self.assertIn('tinymix set 1808 1 1',set_cmd)

    def test_failed_rearm_keeps_original_error(self):
        pcm,modem=self.pcm(['Off, Off\nOff, Off','','Off, Off\nOff, Off'])
        with self.assertRaisesRegex(RuntimeError,'Percorsi audio interni'):
            pcm.ensure_routes()

    def test_unknown_routes_must_not_be_written(self):
        pcm,modem=self.pcm(['unavailable'])
        with self.assertRaises(RuntimeError):
            pcm.ensure_routes()
        self.assertEqual(modem.adb.call_count,1)
