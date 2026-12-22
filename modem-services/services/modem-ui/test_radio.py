import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import mmcli_source as mm
from radio_history import normalize, Interruptions

class Checks(unittest.TestCase):
    def setUp(self):
        self.snap = dict(ts=1,status=dict(state='connected',access_tech=['lte','5gnr']),
                         signal={'lte':dict(rsrp=-101,snr=0),'nr5g':dict(rsrp=-110)},
                         cell={'lte':dict(rsrp=-94,rsrq=-17,sinr=9)})
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'outages.json'
        self.log=Interruptions(self.path,5)

    def test_partial(self):
        p=normalize(self.snap)
        self.assertEqual((p['lte_snr'],p['nr_snr'],p['lte_rsrp'],p['lte_rsrq']),(0,None,-101,-17))
        self.assertEqual(self.snap['signal']['nr5g']['rsrp'],-110)
    def test_lte_only(self):
        self.snap['status']['access_tech']=['lte']
        self.assertIsNone(normalize(self.snap)['nr_rsrp'])
    def test_nr_only(self):
        self.snap['status']['access_tech']=['5gnr']
        self.assertIsNone(normalize(self.snap)['lte_rsrp'])
    def test_invalid_or_stale(self):
        self.snap.update(radio={'stale':True},signal={'lte':{'rsrp':0,'snr':float('nan')}})
        self.assertIsNone(normalize(self.snap)['lte_rsrp'])
        self.assertIsNone(self.snap['signal']['lte']['snr'])
    def test_missing_status(self):
        self.snap['status']=None
        self.assertIsNone(normalize(self.snap)['lte_rsrp'])
    def test_aliases(self):
        sig={'5g':{'rsrp':'--','snr':'--'},'nr5g':{'rsrp':'-109,5','sinr':'0'}}
        with patch.object(mm,'_run',return_value={'modem':{'signal':sig}}):
            nr=asyncio.run(mm.get_signal('/fake'))['nr5g']
        self.assertEqual((nr['rsrp'],nr['snr']),(-109.5,0))
    def test_noise(self):
        for i,k in enumerate(['connected','registered',None,'registered','connected']):
            self.log.observe(i*5,k)
        self.assertFalse(self.log.rows)
    def test_duration(self):
        for i,k in enumerate(['connected','registered','searching','connecting','connected']):
            self.log.observe(i*5,k)
        self.assertEqual(list(self.log.rows),[dict(start=5,end=20,state='registered',gap=False)])
        self.assertEqual(self.log.rows,Interruptions(self.path,5).rows)
    def test_restart(self):
        self.log.observe(5,'registered')
        self.log.observe(10,'registered')
        active=Interruptions(self.path,5)
        active.observe(35,'connected')
        self.assertTrue(active.rows[0]['gap'])
        self.assertEqual(active.rows[0]['end'],35)
    def test_bounded(self):
        for n in range(60):
            for i,k in enumerate(('registered','searching','connected')):
                self.log.observe(15*n+i*5,k)
        self.assertEqual(len(self.log.rows),50)
        self.assertEqual(len(self.log.observe(900,'connected')['events']),10)
if __name__=='__main__':unittest.main()
