import struct,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from protocol import StreamingPCM

class StreamingTests(unittest.TestCase):
    def test_audio_is_released_before_the_whole_sdk_block_arrives(self):
        parser=StreamingPCM();parts=[bytes([i,0])*160 for i in range(1,5)]
        self.assertEqual(parser.feed(struct.pack('<II',1,1280)+parts[0]),[(1,parts[0])])
        self.assertEqual(parser.completed,0)
        for part in parts[1:]:self.assertEqual(parser.feed(part),[(1,part)])
        self.assertEqual(parser.completed,1);self.assertEqual(parser.remaining,0)

    def test_every_byte_boundary_preserves_samples_and_headers(self):
        raw=struct.pack('<640h',*range(640));wire=struct.pack('<II',1,len(raw))+raw+struct.pack('<II',0,0)
        for split in (1,3,7,8,19,319,320,643,len(wire)):
            parser=StreamingPCM();output=[]
            for offset in range(0,len(wire),split):output.extend(data for _,data in parser.feed(wire[offset:offset+split]))
            self.assertEqual(b''.join(output),raw);self.assertTrue(all(len(data)%2==0 for data in output));self.assertTrue(parser.ended);self.assertEqual(parser.completed,1)

    def test_multiple_blocks_keep_order(self):
        parser=StreamingPCM();raws=[bytes([i,0])*160 for i in range(1,9)]
        wire=b''.join(struct.pack('<II',1,len(raw))+raw for raw in raws)
        self.assertEqual([raw for _,raw in parser.feed(wire)],raws);self.assertEqual(parser.completed,8)

    def test_invalid_frames_fail_before_any_audio_is_released(self):
        for kind,size in ((1,0),(1,3),(1,16386),(7,320),(0,320)):
            with self.assertRaises(ValueError):StreamingPCM().feed(struct.pack('<II',kind,size))
        with self.assertRaises(ValueError):StreamingPCM().feed(bytes(131073))

if __name__=='__main__':unittest.main()
