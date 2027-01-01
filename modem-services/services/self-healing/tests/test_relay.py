"""Passive measurements, synthetic calls and loopback counters only."""
import asyncio
import os
import time
import unittest
from unittest.mock import patch
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker'))
import line_quality as quality
import sqm


class Relay(unittest.TestCase):
    def setUp(self):
        quality._relay.clear()
        self.addCleanup(quality._relay.clear)

    def poll(self,t,tx,rx,local='127.0.0.1:41234',peer='127.0.0.1:18084',sk='ace'):
        row=f'0 0 {local} {peer} ino:3 sk:{sk} bytes_sent:{tx} bytes_received:{rx}'
        return quality.relay_activity(row,t)

    @patch.dict(os.environ,{'SQM_RELAY_PORT':'18084','SQM_SSH_PORT':'2222'})
    def test_idle_heartbeat_and_real_activity(self):
        for t in range(0,101,5):
            n=t//25
            self.assertEqual(self.poll(t,30*n,26*n),'relay' if t<90 else 'keepalive')
        self.assertEqual(self.poll(105,121,104),'relay')
        self.assertEqual(self.poll(110,121,104,sk='eee'),'relay')
        self.assertEqual(self.poll(115,121,104,peer='127.0.0.1:2222'),'interactive')
        self.assertEqual(self.poll(120,121,104,local='198.51.100.2:30000'),'interactive')
        self.assertEqual(self.poll(125,121,104,peer='[::1]:5900'),'interactive')

    def samples(self,*rows):
        with patch.object(quality,'_snapshot',side_effect=rows), \
                patch.object(quality.time,'monotonic',side_effect=[105,105.25]), \
                patch.object(quality.time,'sleep'):
            return quality.interactive()

    @patch.dict(os.environ, SQM_SSH_PORT='2222', SQM_SSH_LAN_IP='10.80.0.1',
                SQM_SSH_LAN_CIDRS='10.21.0.0/24,10.22.0.0/24')
    def test_local_ssh_still_holds_band_changes(self):
        lan='0 0 10.80.0.1:2222 10.21.0.5:49000 sk:a11'
        for row in (lan,lan.replace('10.21','10.22'),
                    '0 0 [::ffff:10.80.0.1]:2222 [::ffff:10.22.0.5]:49000 sk:a11'):
            self.assertIs(self.samples(row),True)
            self.assertEqual(quality._remote_reason,'lan_ssh')
        for peer in ('10.80.0.2','100.64.0.8','203.0.113.8'):
            ext=lan.replace('10.21.0.5',peer).replace('a11','a12')
            for rows in (ext,lan+'\n'+ext,ext+'\n'+lan):
                self.assertIs(self.samples(rows),True)
                self.assertEqual(quality._remote_reason,'interactive')
        relay='0 0 127.0.0.1:41234 127.0.0.1:18084 sk:ace bytes_sent:55 bytes_received:80'
        self.assertIs(self.samples(lan+'\n'+relay),True)
        self.assertEqual(quality._remote_reason,'relay')
        probe='0 0 192.0.2.1:50000 192.0.2.2:22 sk:a02 segs_in:1 segs_out:2'
        self.assertIs(self.samples(lan+'\n'+probe,''),True)
        self.assertEqual(quality._remote_reason,'lan_ssh')

    @patch.dict(os.environ, SQM_SSH_PORT='22', SQM_SSH_LAN_IP='10.80.0.1',
                SQM_SSH_LAN_CIDRS='10.21.0.0/24')
    def test_unverified_sources_never_qualify(self):
        row='0 0 10.80.0.1:22 10.21.0.5:49000 sk:a11'
        for networks in ('','0.0.0.0/0','10.0.0.0/8','10.21.0.0/24,broken',
                         '10.21.0.0/24,203.0.113.0/24','10.21.0.5/24'):
            with patch.dict(os.environ,SQM_SSH_LAN_CIDRS=networks):
                self.assertIs(self.samples(row),True)
                self.assertEqual(quality._remote_reason,'interactive')
        for other in (row.replace(':22 ',':5900 '),row.replace('10.80.0.1','10.80.0.3'),
                      row.replace('49000','8443'),row.replace(':22 ',':41000 ').replace('49000','22')):
            self.assertIs(self.samples(other),True)
            self.assertEqual(quality._remote_reason,'interactive')

    def test_outbound_empty_connect_only(self):
        row='0 0 192.0.2.1:50000 192.0.2.2:22 sk:a02 segs_in:1 segs_out:2'
        self.assertIs(self.samples(row,''),False)
        self.assertEqual(quality._remote_reason,'monitor')
        self.assertIs(self.samples(row,OSError()),None)
        self.assertIs(self.samples(row,row),True)
        self.assertIs(self.samples(row,row+' bytes_received:1'),True)
        self.assertIs(self.samples(row+'\n'+row),None)
        for busy in [row+' data_segs_in:1',row+' bytes_sent:4',row.replace('0 0 ','1 0 '),
                     row.replace(':50000 ',':22 '),row.replace(':22 ',':5900 '),
                     row.replace('sk:a02','sk:eee').replace(':22 ',':8443 ')]:
            self.assertIs(self.samples(busy),True)
            self.assertIs(self.samples(row+'\n'+busy.replace('sk:a02','sk:eee')),True)
            self.assertIs(self.samples(row,busy),True)

    def test_split_heartbeat_requires_both_halves(self):
        row='0 0 127.0.0.1:41234 127.0.0.1:18084 sk:ace bytes_sent:55 bytes_received:106'
        self.assertIs(self.samples(row),True)
        for final,want in [(row.replace('sent:55','sent:85'),False),('',True),
                           (row,True),(row.replace('sent:55','sent:86'),True)]:
            quality._relay.clear()
            for t in range(0,101,5):
                self.poll(t,55,80)
            self.assertIs(self.samples(row,final),want)

    def test_lost_visibility(self):
        with patch.object(quality.subprocess,'run') as command:
            command.return_value.stdout=b'0 0 127.0.0.1:33333 127.0.0.1:18084 ino:42'
            self.assertIsNone(quality.interactive())
            command.return_value.stdout=b''
            self.assertFalse(quality.interactive())
        for t in range(0,101,5):
            self.poll(t,55,80)
        self.assertEqual(self.poll(117,55,80),'relay')
        self.assertEqual(self.poll(120,0,0),'relay')

    def test_manual_message_limit(self):
        async def send():
            from unittest.mock import Mock, AsyncMock
            mgr=sqm.Manager()
            reader=asyncio.StreamReader(limit=sqm.CONTROL_LIMIT)
            writer=Mock(drain=AsyncMock())
            rows=[['multi',int(time.time())-i,144.07,42.85,105.25] for i in range(30)]
            reader.feed_data(('learn '+sqm.json.dumps(rows)+'\n').encode())
            await mgr.client(reader,writer)
            self.assertTrue(sqm.json.loads(writer.write.call_args.args[0])['ok'])
            self.assertEqual(len(mgr.quality.manual),30)
            with self.assertRaises(ValueError):
                mgr.control('learn '+sqm.json.dumps(rows+rows[:1]))
        asyncio.run(send())

    def test_manual_snapshot_and_priority(self):
        now=int(time.time())
        mgr=sqm.Manager()
        mgr.degrade=True
        mgr.quality.preferred='adaptive'
        mgr.quality.profile='b7'
        rows=[[p,now-i*86400,d,40,130] for p,d in [('b7',50),('b3',150)] for i in [1,2]]
        self.assertTrue(mgr.control('learn '+sqm.json.dumps(rows))['ok'])
        d=mgr.control('quality')
        self.assertEqual(d['comparison']['suggested'],'b3')
        self.assertEqual(d['manual_count'],4)
        self.assertNotIn('server',d)
        with self.assertRaises(ValueError):mgr.control('learn [["other",1,2,3,4]]')
        self.assertEqual(len(mgr.quality.manual),4)
        mgr.state.update(mode='active',verified_call=True)
        self.assertEqual(mgr.control('quality')['hold'],'phone')
        mgr.state['verified_call']=False
        mgr.remote=False
        self.assertEqual(mgr.control('quality')['hold'],'stale')
