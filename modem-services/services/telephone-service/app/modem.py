"""Fixed modem audio and voice operations. No arbitrary AT or ADB API."""
import json
import logging
import os
import re
import socket
import struct
import subprocess
import time
from pathlib import Path
from qmi_voice import Qmi, command
from domain import dtmf
from internal_pcm import InternalPCM

ADB_PORT = 15039
CONTROL_PORT = 15042
PROOF = "test -S /cache/alsa_server_socket && test ! -e /cache/pcmstream_out_socket && ! grep -qF /cache/pcmstream_out_socket /proc/net/unix"
PCM_PATH='/cache/pcmstream_out_socket'
OWNER=Path('/state/usb-socket.json')


class VoiceOperationRejected(RuntimeError):
    """The modem confirmed the requested voice action was rejected."""


class AudioControlRejected(RuntimeError):
    """An explicit SDK refusal, distinct from an ambiguous transport failure."""


def device():
    candidates = []
    for node in Path('/sys/class/usbmisc').glob('cdc-wdm*'):
        parents = list(node.joinpath('device').resolve().parents)
        if any(p.joinpath('idVendor').exists() and p.joinpath('idVendor').read_text().strip() == '1e0e'
               and p.joinpath('idProduct').read_text().strip() == '9001' for p in parents):
            candidates.append('/dev/' + node.name)
    if len(candidates) != 1:
        raise RuntimeError('Modem SIM8200 non disponibile o ambiguo')
    return candidates[0]


def usb_audio_port(physical):
    """Match only the PCM interface of the already identified QMI device."""
    ports = []
    for node in Path('/sys/class/tty').glob('ttyUSB[0-9]*'):
        interface = node.joinpath('device').resolve().parent
        if interface.parent != physical:
            continue
        if interface.joinpath('bInterfaceNumber').read_text().strip() != '04':
            continue
        path = Path('/dev', node.name)
        if path.is_char_device() and os.access(path, os.R_OK | os.W_OK):
            ports.append(str(path))
    if len(ports) != 1:
        raise RuntimeError('Porta PCM USB del modem assente o ambigua')
    return ports[0]


def calls(qmi):
    result = command(qmi, 0x2f, timeout=2)
    if not result['accepted']:
        raise RuntimeError('Stato chiamate non disponibile')
    data = bytes.fromhex(result['response_fields'].get(0x10, '00'))
    if not data or len(data) != 1 + 7*data[0]:
        raise RuntimeError('Risposta chiamate non valida')
    names = ('id','state','type','direction','mode','multiparty','als')
    values = [dict(zip(names, data[1+i*7:8+i*7])) for i in range(data[0])]
    remote = bytes.fromhex(result['response_fields'].get(0x11, '00'))
    offset = 1
    for _ in range(remote[0] if remote else 0):
        if len(remote) < offset+3:
            raise RuntimeError('Numero chiamante non valido')
        identity, presentation, size = remote[offset:offset+3]
        offset += 3
        if len(remote) < offset+size:
            raise RuntimeError('Numero chiamante troncato')
        number = remote[offset:offset+size].decode('ascii', errors='replace')
        offset += size
        for value in values:
            if value['id'] == identity:
                value['number'] = number if presentation == 0 and re.fullmatch(r'\+?[0-9]{3,15}', number) else None
    # The modem can briefly retain an active entry after a release indication.
    # An empty poll is not evidence that the modem has stopped reporting a
    # stale call. Retain terminal IDs until an explicit new call indication.
    for value in values:
        if value['id'] in qmi.ended_call_ids:
            value['state'] = 9
    return values


def control(name, value=None):
    if name not in ('CAUDIOMODE', 'CPCMREG', 'CPCMREGMODE') or value not in (None, 0, 1):
        raise ValueError('Operazione audio non consentita')
    data = bytearray(4144)
    data[:7] = b'TELSDK2'
    encoded = name.encode('ascii')
    data[16:16+len(encoded)] = encoded
    data[32] = ord('?') if value is None else ord(str(value))
    if name == 'CPCMREGMODE' and value is not None:
        data[0x421] = ord('0')
    data[0x1028] = 1
    struct.pack_into('<I', data, 0x102c, 5000)
    with socket.create_connection(('127.0.0.1', CONTROL_PORT), timeout=2) as connection:
        connection.settimeout(5)
        connection.sendall(data)
        answer = bytearray()
        while len(answer) < 4144:
            block = connection.recv(4144-len(answer))
            if not block:
                raise RuntimeError('Servizio audio interno non disponibile')
            answer.extend(block)
    if answer[:16].split(b'\0',1)[0] != b'TELSDK2' or answer[16:32].split(b'\0',1)[0] != encoded:
        raise RuntimeError('Risposta audio interna non valida')
    status = struct.unpack_from('<i', answer, 0x1024)[0]
    if status != 0:
        raise AudioControlRejected('Il modem ha rifiutato il controllo audio: '+name)
    return answer[32:0x1024].split(b'\0',1)[0].decode('ascii', errors='replace')


class Modem:
    def __init__(self):
        self.server = None
        self.serial = None
        self.qmi = None
        self.reverse = False
        self.forward = False
        self.usb_pcm = None
        self.internal = None
        self.inode = None
        self.env = dict(os.environ, ADB_SERVER_SOCKET='tcp:localhost:'+str(ADB_PORT),
                        ADB_LIBUSB='1', ADB_MDNS_AUTO_CONNECT='0')

    def dtmf_support(self):
        result=command(self.qmi,0x1e,timeout=2)
        raw=bytes.fromhex(result.get('response_fields',{}).get(0x10,''))
        if not result['accepted'] or len(raw)<2 or struct.unpack_from('<H',raw)[0]!=len(raw)-2:
            return False
        mask=raw[2:]
        return bool(len(mask)>5 and mask[5]&1)

    def tone(self, identity, digit):
        digit=dtmf(digit)
        if not any(c['id']==identity and c['state']==3 for c in calls(self.qmi)):
            raise RuntimeError('La chiamata non è più attiva')
        # libqmi VOICE Burst DTMF 0x0028: call ID, 8-bit length, ASCII digits.
        # A bounded burst cannot leave a continuous tone active after a dropped request.
        result=command(self.qmi,0x28,[(1,bytes([identity,1])+digit.encode('ascii'))],timeout=3)
        if not result['accepted']:
            raise RuntimeError('Il modem non ha accettato il tono. Non è stato ripetuto.')
        return {'sent':True,'digit':digit}

    def adb(self, args, timeout=5):
        result = subprocess.run(['adb','-P',str(ADB_PORT)]+args, env=self.env,
                                capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            # ADB failures can contain serials: expose a fixed message only.
            raise RuntimeError('Collegamento USB audio non disponibile')
        return result.stdout

    def prepare(self):
        with socket.socket() as probe:
            probe.settimeout(.2)
            if probe.connect_ex(('127.0.0.1', ADB_PORT)) == 0:
                raise RuntimeError('La porta audio USB è occupata da un altro servizio')
        self.server = subprocess.Popen(['adb','-L','tcp:localhost:'+str(ADB_PORT),'nodaemon','server'],
                                        env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ready = time.monotonic()+4
        while True:
            with socket.socket() as probe:
                probe.settimeout(.1)
                if probe.connect_ex(('127.0.0.1', ADB_PORT)) == 0:
                    break
            if self.server.poll() is not None or time.monotonic() > ready:
                raise RuntimeError('Avvio collegamento audio USB fallito')
            time.sleep(.1)
        until = time.monotonic()+25
        while True:
            entries = [line.split()[0] for line in self.adb(['devices']).splitlines()[1:]
                       if len(line.split()) == 2 and line.split()[1] == 'device']
            if len(entries) > 1:
                raise RuntimeError('Più dispositivi USB: audio non avviato')
            if entries:
                self.serial = entries[0]
                break
            if time.monotonic() > until:
                raise RuntimeError('Audio USB del modem non raggiungibile: verifica la configurazione iniziale')
            time.sleep(.3)
        # Compare the ADB peer with this physical SIM8200; never select another device.
        node = Path('/sys/class/usbmisc', Path(device()).name, 'device').resolve()
        physical = next(p for p in node.parents if p.joinpath('serial').exists() and p.joinpath('idVendor').exists())
        if physical.joinpath('serial').read_text().strip() != self.serial:
            raise RuntimeError('Dispositivo USB inatteso')
        # Match the live listener, not a stale file left after a modem reboot.
        listeners = self.adb(['-s', self.serial, 'shell',
            """awk '$4=="00010000" && ($8=="/data/alsa_server_socket" || $8=="/cache/alsa_server_socket") {print $8}' /proc/net/unix"""]).split()
        if listeners == ['/cache/alsa_server_socket']:
            self.prepare_sdk()
        elif listeners == ['/data/alsa_server_socket']:
            self.adb(['-s', self.serial, 'forward', '--no-rebind',
                      'tcp:15042', 'localfilesystem:/data/alsa_server_socket'])
            self.forward = True
            if control('CPCMREG').strip() != '0' or control('CAUDIOMODE').strip() != '0':
                raise RuntimeError('Percorso voce del modem occupato')
            self.internal = InternalPCM(self, ADB_PORT)
            self.internal.prepare()
        else:
            raise RuntimeError('Servizio audio interno assente o ambiguo')
        self.qmi = Qmi()
        self.qmi.open(device())
        if not command(self.qmi, 0x44, [(1,b'\0')], timeout=2)['accepted']:
            raise RuntimeError('Registrazione controllo voce fallita')
        try:
            self.qmi.watch_call_status()
        except (RuntimeError, TimeoutError) as exc:
            logging.warning('Registrazione eventi voce non disponibile: %s', exc)
        if not self.internal and not any(c['state']!=9 for c in calls(self.qmi)) and control('CAUDIOMODE').strip()!='0':
            control('CAUDIOMODE',0)
            if control('CAUDIOMODE').strip()!='0':
                raise RuntimeError('Ripristino audio a riposo non verificato')

    def prepare_sdk(self):
        if OWNER.exists():
            saved=json.loads(OWNER.read_text())
            if saved.get('serial')==self.serial and isinstance(saved.get('inode'),int):
                existing=self.adb(['-s',self.serial,'shell',"if test -e "+PCM_PATH+"; then stat -c '%i' "+PCM_PATH+"; fi"]).strip()
                if existing and existing!=str(saved['inode']):
                    raise RuntimeError('Il canale audio è stato sostituito da un altro servizio')
                mappings=[row.split()[-2:] for row in self.adb(['-s',self.serial,'reverse','--list']).splitlines() if row.strip()]
                for source,destination in mappings:
                    if source=='localfilesystem:'+PCM_PATH:
                        if destination!='tcp:15041':
                            raise RuntimeError('Il canale audio appartiene a un altro servizio')
                        self.adb(['-s',self.serial,'reverse','--remove',source])
                self.remove_owned_socket(saved['inode'])
                OWNER.unlink()
        self.adb(['-s',self.serial,'shell',PROOF])
        self.adb(['-s',self.serial,'forward','--no-rebind','tcp:15042','localfilesystem:/cache/alsa_server_socket'])
        self.forward = True
        if control('CPCMREGMODE').strip() != '0':
            raise RuntimeError('Protocollo audio nativo non riconosciuto')
        self.adb(['-s',self.serial,'reverse','--no-rebind','localfilesystem:/cache/pcmstream_out_socket','tcp:15041'])
        self.reverse = True
        inode=self.adb(['-s',self.serial,'shell',"stat -c '%i' "+PCM_PATH]).strip()
        if not inode.isdigit():
            raise RuntimeError('Identità del canale audio non verificabile')
        self.inode=int(inode)
        temporary=OWNER.with_suffix('.tmp')
        temporary.write_text(json.dumps(dict(serial=self.serial,inode=self.inode)))
        temporary.replace(OWNER)

    def operation(self, message, fields):
        result = command(self.qmi, message, fields, timeout=3)
        if not result['accepted']:
            raise VoiceOperationRejected('Operazione voce rifiutata dal modem ('+str(result['qmi_error_code'])+')')
        return result

    def dial(self, number):
        # Previously accepted IMS/LTE voice request; no GSM fallback or radio changes.
        result = self.operation(0x20, [(1,number.encode('ascii')), (0x10,b'\2'),
                                     (0x16,struct.pack('<I',6)), (0x18,struct.pack('<Q',3))])
        identity = bytes.fromhex(result['response_fields'].get(0x10,''))
        if len(identity) != 1:
            raise RuntimeError('Identificatore chiamata non disponibile; nessun nuovo tentativo automatico')
        return identity[0]

    def answer(self, identity):
        self.operation(0x22, [(1,bytes([identity]))])

    def end(self, identity):
        result=command(self.qmi,0x21,[(1,bytes([identity]))],timeout=3)
        if not result['accepted'] and any(c['id']==identity and c['state']!=9 for c in calls(self.qmi)):
            raise RuntimeError('La rete non ha ancora chiuso la chiamata; aggiorna e riprova')

    def remove_owned_socket(self, inode):
        if not isinstance(inode,int) or inode<1:
            raise ValueError('Invalid socket ownership')
        script="test ! -e "+PCM_PATH+" || { test -S "+PCM_PATH+" && test \"$(stat -c '%i' "+PCM_PATH+")\" = "+str(inode)+" && ! grep -qF "+PCM_PATH+" /proc/net/unix && rm "+PCM_PATH+"; }"
        self.adb(['-s',self.serial,'shell',script])

    def close(self):
        if self.qmi:
            try:
                self.qmi.close()
            except Exception:
                pass
            self.qmi = None
        if self.internal:
            try:
                self.internal.close()
            except Exception:
                logging.warning('Pulizia del componente audio temporaneo non riuscita')
            self.internal=None
        if self.serial:
            try:
                if self.reverse:
                    self.adb(['-s',self.serial,'reverse','--remove','localfilesystem:/cache/pcmstream_out_socket'])
                    if self.inode:
                        self.remove_owned_socket(self.inode)
                        OWNER.unlink(missing_ok=True)
                if self.forward:
                    self.adb(['-s',self.serial,'forward','--remove','tcp:15042'])
            except Exception:
                pass
        if self.server:
            try:
                self.adb(['kill-server'])
            except Exception:
                pass
            if self.server.poll() is None:
                self.server.terminate()
            try:
                self.server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
            self.server = None
        # Keep USB mode stable for subsequent calls and container restarts.
