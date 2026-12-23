"""Demo responses must stay independent of host identity, DNS and networking."""
import unittest
from unittest.mock import patch
import main


class Demo(unittest.IsolatedAsyncioTestCase):
    async def test_no_host_data(self):
        with patch.object(main,'live',False), \
             patch.object(main.host_source,'snapshot',side_effect=AssertionError), \
             patch.object(main.system_source,'get_network_summary',side_effect=AssertionError):
            self.assertEqual((await main.api_system())["hostname"],"pi-demo")
            self.assertEqual((await main.api_network())["dns"],["192.0.2.53"])

    def test_graph(self):
        with patch.object(main,'live',False),patch.object(main,'service',main.ModemService()):
            snap=main.demo()
            self.assertTrue(snap['demo'])
            self.assertTrue(snap['active_radio']['nr5g'])
            self.assertGreater(len(main.service.history),1)
            self.assertEqual(len(main.radio_day()['points']),288)
