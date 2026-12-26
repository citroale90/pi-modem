import unittest
import rank

class TestRank(unittest.TestCase):
    def setUp(self):
        self.sample=dict(i=2,t=2,loaded=[dict(s=1,rx=[-94,-92,-93,-94],nr=640608,snr=[11,2])],mbps=88,seconds=4)
        self.session=dict(valid=[2,2,2,1],rx=[0,0,0,9],channel=[640608]*2,rc=0,exit=0,
                          rxMismatch=0,bad=0,unknown=0,rejected=0,version=131077)
        self.diag=dict(slot=2,status='ok',stamp=2.2,session=self.session,blocks=[2]*4,
                       crc_ok=[2,2,2,1],tb_bytes_ok=[11,15,12,8],mbps=88)

    def result(self):
        return rank.inspect(2,self.sample,self.diag)

    def test_valid(self):
        self.assertEqual(self.result()['quota_blocchi_validi_4_pct'],14.29)
        self.assertEqual(self.result()['crc_falliti_pct'][3],50)
        self.diag['crc_ok'][3]=self.diag['tb_bytes_ok'][3]=0
        self.assertIn('fuori',self.result()['esito'])
        self.session['valid'][3]=0
        self.assertIn('senza CRC',self.result()['esito'])
        self.diag['blocks'][3]=0
        self.assertIsNone(self.result()['crc_falliti_pct'][3])
        self.assertIn('non osservati',self.result()['esito'])

    def test_channel(self):
        for ch in [[636480]*2,[636480,640608],[640608.0]*2,[640608],[]]:
            self.session['channel']=ch
            self.assertEqual(self.result()['stato'],'acquisizione non verificata')
        for ch in [None,'640608',640608.0,619999,653334]:
            self.sample['loaded'][0]['nr']=ch
            self.session['channel']=[ch]*2
            self.assertEqual(self.result()['stato'],'acquisizione non verificata')

    def test_missing(self):
        self.assertEqual(rank.inspect(2,self.sample,None)['stato'],'senza acquisizione')
        self.session['valid'][0]=0
        self.assertEqual(self.result()['stato'],'conteggi incoerenti')
        self.session['unknown']=1
        self.assertEqual(self.result()['stato'],'acquisizione non verificata')
