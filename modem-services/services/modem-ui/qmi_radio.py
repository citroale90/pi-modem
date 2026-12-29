"""Optional, read-only radio details through the shared QMI proxy.

No AT ownership, network/mode changes, persistent clients or location/GPS setup.
"""
import asyncio
import mobile
import os
import re
import time


def _integer(text, label, maximum=0xfffffffe):
    match = re.search(r"^\s*" + re.escape(label) + r":\s*'([0-9]+)'", text, re.M)
    value = int(match.group(1)) if match else None
    return value if value is not None and value <= maximum else None


def parse_radio(location, bands=''):
    result = {'lte': {}, 'nr5g': {}}
    # Only the serving LTE section: a stronger neighbour is not our cell.
    match = re.search(r'^Intrafrequency LTE Info\n(.*?)(?=^\S|\Z)', location, re.M | re.S)
    if match:
        block = match.group(1)
        lte = result['lte']
        for key, label, maximum in [('cell_id', 'Global Cell ID', 0xfffffffe), ('tac', 'Tracking Area Code', 65534), ('earfcn', 'EUTRA Absolute RF Channel Number', 262143), ('pci', 'Serving Cell ID', 503)]:
            value = _integer(block, label, maximum)
            if value is not None:
                lte[key] = value
        plmn = re.search(r"^\s*PLMN:\s*'([0-9]{5,6})'", block, re.M)
        if plmn:
            lte['plmn'] = plmn.group(1)
        band = re.search(r"EUTRA Absolute RF Channel Number:\s*'[0-9]+'\s*\(E-UTRA band ([0-9]+):", block)
        if band:
            lte['band'] = 'B' + band.group(1)
        if lte.get('pci') is not None:
            for cell in re.split(r'^\s*Cell \[[0-9]+\]:\s*$', block, flags=re.M)[1:]:
                if _integer(cell, 'Physical Cell ID', 503) != lte['pci']:
                    continue
                for key, label in [('rsrp', 'RSRP'), ('rsrq', 'RSRQ'), ('rssi', 'RSSI')]:
                    value = re.search(r"^\s*" + label + r":\s*'(-?[0-9]+(?:\.[0-9]+)?)'", cell, re.M)
                    if value:
                        lte[key] = float(value.group(1))
                break
    arfcn = _integer(location, '5GNR ARFCN', 3279165)
    if arfcn is not None and arfcn > 0:
        result['nr5g']['arfcn'] = arfcn
    # RF band reports describe an active band, never the list of enabled bands.
    for block in re.split(r"(?=^\s*Radio Interface:)", bands, flags=re.M)[1:]:
        interface = re.search(r"Radio Interface:\s*'([^']+)'", block)
        band = re.search(r"Active Band Class:\s*'(eutran|ngran)-([0-9]+)'", block)
        if not interface or not band:
            continue
        tech = interface.group(1)
        if tech == 'lte' and band.group(1) == 'eutran' and result['lte']:
            result['lte']['band'] = 'B' + band.group(2)
        elif tech in ('5gnr', 'nr5g', '5g') and band.group(1) == 'ngran':
            result['nr5g']['band'] = 'n' + band.group(2)
    return result if any(result.values()) else None


async def _query(device, option):
    if option not in ('--nas-get-cell-location-info', '--nas-get-rf-band-info'):
        raise ValueError('unsupported radio query')
    process = await asyncio.create_subprocess_exec(
        'qmicli', '--device=' + device, '--device-open-proxy', option,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env={'LC_ALL': 'C', 'LANG': 'C', 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'})
    try:
        out, _ = await asyncio.wait_for(process.communicate(), 4)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
        await process.communicate()
        raise
    if process.returncode:
        raise OSError('QMI radio query unavailable')
    return out.decode(errors='replace')


class QmiRadio:
    def __init__(self):
        self.identity = None
        self.next_poll = 0
        self.last_good = None
        self.error = None
        self.lock = asyncio.Lock()

    async def get(self, status):
        async with self.lock:
            st = status or {}
            port = str(st.get('primary_port') or '')
            identity = (st.get('modem_path'), port)
            if identity != self.identity:
                self.identity = identity
                self.next_poll = 0
                self.last_good = None
                self.error = None
            if not mobile.port_available(mobile.radio_target({'status': st})):
                self.next_poll = 0
                self.last_good = None
                return {'cell': None, 'source': 'qmi', 'updated_at': None, 'stale': False, 'error': None}
            if time.monotonic() >= self.next_poll:
                self.next_poll = time.monotonic() + 15
                try:
                    location = await _query('/dev/' + port, '--nas-get-cell-location-info')
                    if not mobile.port_available(identity):
                        self.last_good = None
                        raise OSError('QMI device changed')
                    try:
                        bands = await _query('/dev/' + port, '--nas-get-rf-band-info')
                    except (OSError, asyncio.TimeoutError):
                        bands = ''  # Keep useful cell fields if this optional query fails.
                    if not mobile.port_available(identity):
                        self.last_good = None
                        raise OSError('QMI device changed')
                    cell = parse_radio(location, bands)
                    self.last_good = {'cell': cell, 'source': 'qmi', 'updated_at': time.time(), 'stale': False, 'error': None}
                    self.error = None
                except (OSError, asyncio.TimeoutError):
                    self.error = 'Lettura radio temporaneamente non disponibile'
                    self.next_poll = time.monotonic() + 30
            if self.last_good and time.time() - self.last_good['updated_at'] <= 45:
                return {**self.last_good, 'stale': bool(self.error), 'error': self.error}
            return {'cell': None, 'source': 'qmi', 'updated_at': None, 'stale': False, 'error': self.error}
