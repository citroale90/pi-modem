"""Validation shared by the web API and the native controller."""
import os
import re

PREFIX = os.getenv("PDM_PREFIX","+39")
if not re.fullmatch(r"\+[1-9][0-9]{0,2}", PREFIX):
    raise ValueError("PDM_PREFIX non valido")

DEFAULTS = {'speaker_volume': 70, 'microphone_gain': 100, 'ring_volume': 40,
            'quiet_enabled': True, 'quiet_start': '21:00', 'quiet_end': '09:00'}


def number(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('Numero non valido')
    value = re.sub(r'[\s().-]', '', value)
    if value.startswith('00'):
        value = '+' + value[2:]
    if not re.fullmatch(r'\+?[0-9]{3,15}', value):
        raise ValueError('Inserisci un numero di telefono valido')
    # Preserve short service numbers and explicit international destinations.
    return PREFIX + value if not value.startswith('+') and len(value) >= 9 else value


def settings(data, current=None):
    if not isinstance(data, dict) or set(data) - set(DEFAULTS):
        raise ValueError('Impostazioni non valide')
    result = dict(DEFAULTS if current is None else current)
    for key, value in data.items():
        if key.endswith(('volume', 'gain')):
            maximum = 200 if key == 'microphone_gain' else 100
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError('Volume o guadagno fuori intervallo')
        elif key == 'quiet_enabled':
            if type(value) is not bool:
                raise ValueError('Valore silenzioso non valido')
        elif not isinstance(value, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value):
            raise ValueError('Orario non valido')
        result[key] = value
    return result


def quiet_at(config, clock):
    if not config['quiet_enabled']:
        return False
    start, end = config['quiet_start'], config['quiet_end']
    if start == end:
        return False
    return start <= clock < end if start < end else clock >= start or clock < end


def contact(data):
    if not isinstance(data, dict) or set(data) - {'name','number','favorite','old_number'}:
        raise ValueError('Contatto non valido')
    name = data.get('name')
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise ValueError('Nome del contatto non valido')
    return name.strip(), number(data.get('number'))


def dtmf(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9*#]', value):
        raise ValueError('Tono non valido')
    return value
