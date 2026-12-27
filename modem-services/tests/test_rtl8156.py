"""Mock all network and kernel access for the optional LAN profile."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services/eth-server"))
import rtl8156 as lan


class TestLan(unittest.TestCase):
    def setUp(self):
        self.current = dict.fromkeys(lan.DEVICES, lan.DEFAULT)
        for obj, name, kwargs in [
            (lan, 'compatible', dict(return_value=True)),
            (lan, 'sizes', dict(side_effect=self.current.__getitem__)),
            (lan, 'apply', dict(side_effect=self.current.__setitem__)),
            (lan.os, 'uname', dict(return_value=SimpleNamespace(release='6.18.1', version='PREEMPT_RT'))),
            (lan, 'root', dict(side_effect=[{'kind':'noqueue'}, {'kind':'fq_codel'},
                {'kind':'fq','handle':'7811:','options':{'flow_limit':1000}}])),
            (lan.sp, 'run', {})
        ]:
            p = patch.object(obj, name, **kwargs)
            p.start()
            self.addCleanup(p.stop)

    def test_guard(self):
        lan.enable('eth0', 'wwan0')
        lan.enable('br0', 'eth1')
        lan.compatible.return_value = False
        lan.enable('br0', 'wwan0')
        lan.compatible.return_value = True
        self.current['br0'] = (4096,4096)
        lan.enable('br0', 'wwan0')
        lan.apply.assert_not_called()
        lan.sp.run.assert_not_called()

    def test_rt(self):
        lan.enable('br0', 'wwan0')
        self.assertEqual(self.current, dict.fromkeys(lan.DEVICES,lan.TARGET))
        lan.sp.run.assert_called_once_with(['tc','qdisc','add',*lan.SPEC,'fq','flow_limit','1000'],
                                           timeout=3,check=True)

    def test_other_kernel(self):
        lan.os.uname.return_value.release='7.3.10'
        lan.enable('br0','wwan0')
        self.assertEqual(self.current['br0'],lan.TARGET)
        lan.root.assert_not_called()

    def test_preserve_existing(self):
        lan.root.side_effect=[{'kind':'cake'}]
        lan.enable('br0','wwan0')
        lan.sp.run.assert_not_called()

    def test_rollback(self):
        def apply(dev,pair):
            if dev=='eth1' and pair==lan.TARGET:
                raise RuntimeError('simulated error')
            self.current[dev]=pair
        lan.apply.side_effect=apply
        with self.assertRaises(RuntimeError):
            lan.enable('br0','wwan0')
        self.assertEqual(self.current,dict.fromkeys(lan.DEVICES,lan.DEFAULT))
        lan.sp.run.assert_not_called()
