"""Profiles from the existing CrowdSec snapshot, with no remote lookups."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from ipaddress import ip_address, ip_network

from alert_insights import _timestamp, normalize_ip

WINDOW_HOURS = 24
HTTP_METHODS = {'GET', 'HEAD', 'POST', 'PUT', 'DELETE', 'CONNECT', 'OPTIONS', 'TRACE', 'PATCH', 'PROPFIND'}
RULE = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._/-]{0,139}')
HOST = re.compile(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?')
DURATION = re.compile(r'(?:\d+(?:\.\d+)?(?:ms|µs|us|ns|h|m|s))+')


def _text(value, limit=120):
    return ''.join(c for c in str(value or '') if c.isprintable()).strip()[:limit]


def asn_group_label(alert):
    organization = _text(alert.get('as'))
    number = _text(alert.get('as_number'), 16).upper().removeprefix('AS')
    return organization or (f'AS{number}' if number else '')


def scenario_group_label(alert):
    return _text(alert.get('scenario'), 140) or 'unknown'


def _network(value):
    if not isinstance(value, str) or '/' not in value or '%' in value:
        return None
    try:
        return ip_network(value, strict=False)
    except ValueError:
        return None


def _host(value):
    token = _text(value, 253).lower().rstrip('.')
    if normalize_ip(token):
        return token
    return token if HOST.fullmatch(token) else None


def observed_fields(raw, meta, flatten):
    """Extract allowlisted metadata, omitting request paths, bodies and credentials."""
    hosts, rules, methods, statuses, identifiers = set(), set(), set(), set(), set()
    contexts = [meta]
    raw_events = raw.get('events')
    for event in raw_events if isinstance(raw_events, list) else []:
        if isinstance(event, dict):
            contexts.append(flatten(event.get('meta')))
    for context in contexts:
        host = _host(context.get('target_fqdn') or context.get('target_host'))
        if host:
            hosts.add(host)
        rule = _text(context.get('rule_name') or context.get('name'), 140)
        if RULE.fullmatch(rule):
            rules.add(rule)
        method = _text(context.get('http_verb') or context.get('method'), 12).upper()
        if method in HTTP_METHODS:
            methods.add(method)
        status = _text(context.get('http_status') or context.get('status'), 8)
        if re.fullmatch(r'[1-5][0-9]{2}', status):
            statuses.add(status)
        identifiers.update(re.findall(r'\bCVE-[0-9]{4}-[0-9]{4,10}\b', _text(context.get('cve'), 120).upper()))
    reported_events = raw.get('events_count')
    return {
        'events': reported_events if type(reported_events) is int and reported_events >= 0 else None,
        'hosts': sorted(hosts), 'rules': sorted(rules), 'methods': sorted(methods),
        'statuses': sorted(statuses), 'cves': sorted(identifiers),
        'reported_network': _text(meta.get('range') or meta.get('sourcerange'), 49),
        'simulated': raw.get('simulated') is True,
    }


def _most_recent(rows, key):
    return next((row[key] for row in rows if row[key]), None)


def _ranking(values):
    return [{'name': key, 'count': count} for key, count in Counter(values).most_common()]


def _summary(ip, rows):
    return {
        'ip': ip, 'count': len(rows), 'first': rows[-1]['ts'], 'last': rows[0]['ts'],
        **{key: _most_recent(rows, key) for key in ('country', 'asn', 'organization', 'network')},
        'main_scenario': Counter(row['scenario'] for row in rows).most_common(1)[0][0],
    }


class SourceCatalog:
    def __init__(self, alerts, decisions, observed_at, limited, decisions_available, pretty_origin):
        self.observed_at = observed_at
        self.limited = limited
        self.decisions_available = decisions_available
        self.alerts_by_ip = defaultdict(list)
        self.summaries = {}
        self.ip_decisions = defaultdict(list)
        self.range_decisions = []
        for alert in alerts:
            ip = alert.get('source_ip')
            stamp = _timestamp(alert.get('created_at'))
            if not ip or stamp is None or not observed_at - WINDOW_HOURS * 3600 <= stamp <= observed_at:
                continue
            extra = alert['source_fields']
            addr = ip_address(ip)
            network = _network(extra['reported_network'])
            asn = _text(alert.get('as_number'), 16).upper().removeprefix('AS')
            country = _text(alert.get('country'), 8)
            scenario = _text(alert.get('scenario'), 140)
            self.alerts_by_ip[ip].append({
                'ts': int(stamp), 'scenario': scenario or None,
                'country': country if re.fullmatch(r'[A-Z]{2}', country) else None,
                'asn': f'AS{asn}' if re.fullmatch(r'[1-9][0-9]{0,9}', asn) else None,
                'organization': _text(alert.get('as')) or None,
                'asn_group': asn_group_label(alert),
                'network': str(network) if network and addr in network else None,
                **{field: extra[field] for field in ('events', 'hosts', 'rules', 'methods', 'statuses', 'cves', 'simulated')},
            })
        for ip, rows in self.alerts_by_ip.items():
            rows.sort(key=lambda row: row['ts'], reverse=True)
            self.summaries[ip] = _summary(ip, rows)
        for row in decisions:
            scope = str(row['scope']).strip().lower()
            target = str(row['value']).strip()
            address = normalize_ip(target) if scope in {'ip', 'ips', 'ipaddress', 'ip_address'} else None
            network = _network(target) if scope == 'range' else None
            if not address and not network:
                continue
            duration = _text(row.get('duration'), 40)
            decision = {
                'scope': 'ip' if address else 'range', 'value': address or str(network),
                'type': _text(row['type'], 32),
                'origin': _text(pretty_origin(row.get('origin')), 65) or 'Origine non indicata',
                'scenario': _text(row.get('scenario'), 140) or None,
                'remaining': duration if DURATION.fullmatch(duration) else None,
            }
            if address:
                self.ip_decisions[address].append(decision)
            else:
                self.range_decisions.append((network, decision))

    def search(self, query, order, offset, limit, country='', asn_group='', scenario=''):
        term = query.strip().casefold()
        filtered = bool(country or asn_group or scenario)
        matches = []
        for ip, all_alerts in self.alerts_by_ip.items():
            alerts = all_alerts
            if filtered:
                alerts = [
                    alert for alert in all_alerts
                    if (not country or alert['country'] == country)
                    and (not asn_group or alert['asn_group'] == asn_group)
                    and (not scenario or (alert['scenario'] or 'unknown') == scenario)
                ]
            if not alerts:
                continue
            row = _summary(ip, alerts) if filtered else self.summaries[ip]
            if term:
                fields = [ip, row['country'] or '', row['asn'] or '', row['organization'] or '']
                fields.extend(alert['scenario'] or '' for alert in alerts)
                if term not in ' '.join(fields).casefold():
                    continue
            matches.append(row)
        if order == 'recent':
            matches.sort(key=lambda row: (-row['last'], -row['count'], row['ip']))
        else:
            matches.sort(key=lambda row: (-row['count'], -row['last'], row['ip']))
        return {
            'rows': matches[offset:offset + limit],
            'total': len(matches),
            'total_alerts': sum(row['count'] for row in matches),
            'limited': self.limited,
        }

    def detail(self, ip):
        summary = self.summaries.get(ip)
        if summary is None:
            return None
        alerts = self.alerts_by_ip[ip]
        address = ip_address(ip)
        active = self.ip_decisions.get(ip, []) + [
            decision for network, decision in self.range_decisions if address in network
        ]
        scenarios = _ranking(alert['scenario'] for alert in alerts if alert['scenario'])
        related = self._related(summary, {row['name'] for row in scenarios})
        events = [row['events'] for row in alerts if row['events'] is not None]
        hours = [0] * WINDOW_HOURS
        first_hour = int(self.observed_at) // 3600 - WINDOW_HOURS + 1
        for alert in alerts:
            hour = alert['ts'] // 3600 - first_hour
            hours[max(0, hour)] += 1
        return {
            **summary, 'snapshot_at': self.observed_at, 'window_hours': WINDOW_HOURS,
            'limited': self.limited, 'event_count': sum(events) if events else None,
            'event_coverage': len(events), 'simulated_alerts': sum(alert['simulated'] for alert in alerts),
            'decisions_available': self.decisions_available, 'active_decisions': active,
            'scenarios': scenarios, 'related': related[:8], 'related_total': len(related),
            'hours': [{'ts': (first_hour + i) * 3600, 'count': count} for i, count in enumerate(hours)],
            'timeline': [{key: value for key, value in alert.items() if key != 'asn_group'} for alert in alerts],
            **{key: _ranking(value for alert in alerts for value in alert[key]) for key in ('hosts', 'rules', 'cves')},
        }

    def _related(self, summary, scenarios):
        network = _network(summary['network'])
        matches = []
        for other_ip, other in self.summaries.items():
            if other_ip == summary['ip']:
                continue
            reasons = []
            if network and other['network'] == summary['network']:
                reasons.append('Stessa rete GeoIP')
            if summary['asn'] and summary['asn'] == other['asn']:
                reasons.append('Stesso ASN')
            if any(alert['scenario'] in scenarios for alert in self.alerts_by_ip[other_ip]):
                reasons.append('Scenario in comune')
            if reasons:
                matches.append({**other, 'matches': reasons})
        matches.sort(key=lambda row: (-len(row['matches']), -row['count'], -row['last'], row['ip']))
        return matches
