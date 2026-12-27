"""Local WAN state. No live probes or modem commands."""
import json
import os
import unittest
from unittest.mock import patch
import system_source as net


class WanStatus(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.item = dict(ifname='wwan7', operstate='UNKNOWN', flags=['UP', 'LOWER_UP'])
        self.addresses = [dict(family='inet', scope='global', address='192.0.2.7')]
        self.route = dict(dev='wwan7')

    def test_mobile(self):
        for state in ('UP', 'UNKNOWN'):
            item = dict(self.item, operstate=state)
            self.assertEqual(net._wan_status(item, self.addresses, self.route, True), 'active')
            self.assertEqual(net._wan_status(item, self.addresses, self.route, False), 'no_carrier')
            self.assertEqual(net._wan_status(item, self.addresses, self.route, None), 'unverified')

    def test_no_false_positive(self):
        for changes, expected in [
            ({'flags': ['LOWER_UP']}, 'down'), ({'flags': ['UP']}, 'unverified'),
            ({'operstate':'DOWN'}, 'down'), ({'operstate':'DORMANT'}, 'pending'),
            ({'flags':['UP','LOWER_UP','NO-CARRIER']}, 'no_carrier')
        ]:
            self.assertEqual(net._wan_status(dict(self.item, **changes), self.addresses, self.route, True), expected)
        for route, expected in [({}, 'no_route'), (dict(dev='br0'), 'standby'),
                                (dict(dev='wwan7',flags=['linkdown']), 'no_route')]:
            self.assertEqual(net._wan_status(self.item, self.addresses, route, True), expected)
        for addrs in ([], [dict(self.addresses[0], scope='link')]):
            self.assertEqual(net._wan_status(self.item, addrs, self.route, True), 'no_ipv4')

    async def test_snapshot(self):
        addr = dict(family='inet',scope='global',local='192.0.2.7',prefixlen=30)
        raw = [dict(self.item,addr_info=[addr]),dict(ifname='eth1',operstate='UP')]
        async def read(*args):
            return json.dumps(raw if 'address' in args else [self.route])
        with patch.dict(os.environ, WWAN_INTERFACE='wwan7', NETWORK_INTERFACES='wwan7,eth1'), \
             patch.object(net,'_run',read), patch.object(net,'_carrier',return_value=True), \
             patch.object(net,'_counter',return_value=0), patch.object(net,'_dns_servers',return_value=[]):
            wan, lan = (await net.get_network_summary())['interfaces']
        self.assertEqual((wan['state'], wan['wan_status']), ('UNKNOWN', 'active'))
        self.assertNotIn('wan_status', lan)
        self.assertEqual(lan['state'], 'UP')
