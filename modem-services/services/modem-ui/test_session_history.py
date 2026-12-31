import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
import reliability as r


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mock = patch.object(r,'DB',Path(tmp.name)/'reliability.sqlite3')
        mock.start()
        self.addCleanup(mock.stop)
        self.now = 1800000000
        self.snap = dict(ts=self.now,status=dict(state='connected'),
                         radio=dict(source='qmi',updated_at=self.now-4),
                         cell=dict(lte=dict(pci=0,band='B7',earfcn=3000,cell_id=901,plmn='excluded'),
                                   nr5g=dict(arfcn=630000)))
        self.cell = r.serving(self.snap)

    def store(self,t,dl=1,rtt=25,cell=None,voice=False,condition=None):
        row = (t,1,rtt,dl,.2,-90,4,None,'b7',0,50,5,0,1,5000,0)
        r.store(row,dict(verified_call=voice),dict(ts=t),cell,condition)

    def test_missing_and_stale(self):
        self.assertFalse(r.session_history({})['cells'])
        self.snap['radio']['updated_at']-=120
        self.assertIsNone(r.serving(self.snap))
        self.snap['radio']['updated_at']=self.now
        self.snap['radio']['stale']=True
        self.assertIsNone(r.serving(self.snap))

    def test_compact_intervals_and_privacy(self):
        for t in range(self.now-90,self.now+1,30):
            self.store(t,cell=self.cell,condition='degraded')
        data=r.session_history({},self.now)
        self.assertEqual(len(data['cells']),1)
        self.assertEqual(data['last_degraded'],self.now)
        cell=data['cells'][0]
        self.assertEqual(cell['start'],self.now-90)
        self.assertEqual(cell['lte_pci'],0)
        self.assertIsNone(cell['nr_band'])
        self.assertIsNone(cell['nr_pci'])
        self.assertNotIn('excluded',str(data))
        self.assertEqual((cell['lte_mhz'],cell['nr_mhz']),(2645,3450))

    def test_channels(self):
        self.assertEqual(r.frequencies(1500,600000),(1835,3000))
        self.assertEqual(r.frequencies(100000,2016667),(None,24250.08))
        self.assertEqual(r.frequencies(None,10000),(None,50))

    def test_change_and_retention(self):
        self.store(self.now-31*r.DAY,cell=self.cell)
        self.store(self.now-130,cell=self.cell)
        self.store(self.now-30,cell=self.cell)
        self.store(self.now,cell=(904,)+self.cell[1:])
        self.assertEqual(len(r.session_history({},self.now)['cells']),3)

    def test_comparison(self):
        for offset in range(-295,300,30):
            self.store(self.now+offset,dl=18 if offset==-25 else 1,
                       rtt=240 if offset==-25 else 112 if offset<0 else 21,voice=offset==35)
        links=dict(gaps=[[self.now,self.now+2]],changes=[self.now+18])
        data=r.session_history(links,self.now+302)
        event,=data['renewals']
        self.assertFalse(event['pending'])
        self.assertEqual(event['before']['idle'],112)
        self.assertEqual(event['before']['peak'],18)
        self.assertEqual(event['after']['idle'],21)
        self.assertEqual(event['after']['n'],9)
        self.assertEqual(r.session_history(dict(changes=[self.now]),self.now+302)['renewals'],[])

    def test_adjacent_gaps_and_missing_data(self):
        for t in range(self.now-300,self.now,30):
            self.store(t)
        x=r.session_history(dict(gaps=[[self.now-32,self.now-31],[self.now-98,self.now-96]]),self.now)
        self.assertTrue(x['renewals'][0]['pending'])
        self.assertIsNone(x['renewals'][0]['before']['idle'])
        self.assertIsNone(x['renewals'][1]['after']['peak'])

    def test_gap_splits_unchanged_cell(self):
        self.store(self.now-30,cell=self.cell)
        row=(self.now,1,25,1,.2,-90,4,None,'b7',0,50,5,0,1,5000,0)
        r.store(row,cell=self.cell,gap=self.now-10)
        self.assertEqual(len(r.session_history({},self.now)['cells']),2)
