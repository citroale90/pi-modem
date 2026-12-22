"""Simulazioni locali, senza accesso a servizi, rete o volumi reali."""
import unittest
from unittest.mock import patch, AsyncMock
import docker_source as docker
import self_healing_source as sh


class Supervision(unittest.TestCase):
    def setUp(self):
        self.p = dict(network_egress='v1 OK 0 0 65 9999', watchdog_state='v1|network_state=OK|observed_at=9998',
                      watchdog_ts='9998', watchdog_process='running', last_cycle_ts='9999',
                      last_observed_status='OK;KO=;ND=;CHECKS=123', restart_cooldown='150',
                      max_age='240')

    def check(self, last=9999, ok=True, **extra):
        return sh._supervision(dict(self.p, **extra), last, ok, 10000)

    def test_podman(self):
        for state in ('healthy', 'starting', 'unhealthy'):
            self.assertEqual(docker._service_health(dict(Status='Up 3 days', Health={'Status':state})),state)
        self.assertIsNone(docker._service_health(dict(Health={'Status':'none'})))

    def test_docker(self):
        self.assertEqual(docker._service_health(dict(Status='Up 3 days (unhealthy)')),'unhealthy')
        self.assertEqual(docker._service_health(dict(Status='Up 15 s (health: starting)')),'starting')
        self.assertIsNone(docker._service_health(dict(Status='Up 10 seconds')))

    def test_ok(self):
        r=self.check()
        self.assertEqual((r['network_state'], r['overall'], r['level']), ('OK','ok','L0'))

    def test_pending(self):
        r=self.check(last_observed_status='OK;KO=;ND=ddns-records,;CHECKS=abc')
        self.assertEqual((r['overall'],r['pending_checks']),('pending',['ddns-records']))

    def test_unreachable(self):
        for label in ('UNREACHABLE','SLOW','SUSPECT','RECOVERING'):
            r=self.check(network_egress=f'v1 {label} 1 0 0 9999')
            self.assertEqual(r['overall'],'problem' if label=='UNREACHABLE' else 'pending')
            self.assertFalse(r['network_ok'])

    def test_service_problem(self):
        r=self.check(last_observed_status='OK;KO=caddy-http,;ND=;CHECKS=a',
                     **{'attempt.caddy-http':'3','level.caddy-http':'2'})
        self.assertEqual((r['overall'],r['level'],r['failed_checks'],r['failure_counts']),
                         ('problem','L2',['caddy-http'],{'caddy-http':3}))

    def test_old_state(self):
        r=self.check(**{'failure.nat-dnat-443':'6','cooldown.caddy':'9000','cooldown.fresh':'9960'})
        self.assertEqual((r['failure_counts'],r['cooldowns']),({}, {'fresh':110}))

    def test_never_green_when_incomplete(self):
        for kw in [dict(last=9600),dict(last=None),dict(last=10010),dict(ok=False),dict(watchdog_ts='42'),
                   dict(watchdog_process='stopped'),dict(watchdog_state='v1|network_state=UNREACHABLE'),
                   dict(network_egress=''),dict(network_egress='v1 OK 0 0 1 555'),dict(last_observed_status='')]:
            self.assertNotEqual(self.check(**kw)['overall'],'ok')

    def test_snapshot(self):
        import asyncio, time, json
        stamp=int(time.time())
        p=dict(self.p,last_cycle_ts=str(stamp),watchdog_ts=str(stamp),last_public_ip='192.0.2.1',
               network_egress=f'v1 OK 0 0 65 {stamp}')
        service=dict(Names=['/self-healing'],State='running',Status='Up 1d',Health={'Status':'healthy'})
        response=docker.DockerResponse(200,json.dumps([service]).encode())
        with patch.object(docker.catalog,'SERVICES',{}), patch.object(sh,'_container_probe',AsyncMock(return_value=p)),patch.object(sh,'_state_value',return_value=None), \
             patch.object(docker,'_request',AsyncMock(return_value=response)),patch.object(docker,'MANAGED_CONTAINERS',('self-healing',)), \
             patch.object(sh,'_tail_file',return_value=['[ERROR] L4 ieri','Ciclo completato']):
            x=asyncio.run(sh.snapshot())
        self.assertEqual((x['container_ok'],x['overall'],x['level']),(True,'ok','L0'))

    def test_no_supervisor_input(self):
        import asyncio
        with patch.object(sh,'_container_probe',AsyncMock(return_value={})),patch.object(sh,'_state_value',return_value=None), \
             patch.object(sh,'_tail_file',return_value=[]),patch.object(docker,'container_logs',AsyncMock(return_value={})), \
             patch.object(sh.system_source,'get_network_summary',AsyncMock(return_value={})), \
             patch.object(docker,'list_services',AsyncMock(return_value={'services':[]})):
            x=asyncio.run(sh.snapshot())
        self.assertFalse(x['available'])
        self.assertEqual(x['state_source'],'unavailable')
        self.assertFalse(x['cycle_verified'])
