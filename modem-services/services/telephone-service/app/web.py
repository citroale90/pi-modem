"""Unprivileged HTTP/UI; no direct device, private-key, or database access."""
import json
import os
import re
from zoneinfo import ZoneInfo
from domain import PREFIX
ZONE = os.getenv("TZ","Etc/UTC")
if not re.fullmatch(r"[a-zA-Z0-9_+./-]+", ZONE):
    raise ValueError("TZ non valido")
ZoneInfo(ZONE)
STUN_PORT=os.getenv("PDM_STUN_PORT","")
if STUN_PORT and (not STUN_PORT.isascii() or not STUN_PORT.isdecimal() or not 1<=int(STUN_PORT)<=65535):
    raise ValueError("PDM_STUN_PORT non valida")
import hashlib
from functools import lru_cache
import mimetypes
import socket
import uuid
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

WEB=Path(__file__).resolve().parents[1]/'web'
IPC='/run/telephone-service/control.sock'
ASSETS=('index.html','app.js','rtc.js','presentation.js','updates.js','style.css')

@lru_cache(maxsize=1)
def asset_build(directory):
    digest=hashlib.sha256()
    for name in ASSETS:
        digest.update(name.encode());digest.update(b'\0');digest.update((Path(directory)/name).read_bytes())
    return digest.hexdigest()

def web_build():return asset_build(str(WEB))

ACTIONS={'/api/transfer-offer':'transfer_offer','/api/transfer':'transfer','/api/contacts/sync':'contact_sync','/api/dial':'dial','/api/answer':'answer','/api/hangup':'hangup','/api/mute':'mute',
         '/api/ring-mute':'ring_mute','/api/settings':'settings','/api/contacts':'contact',
         '/api/contacts/delete':'contact_delete','/api/contacts/import':'contact_import',
         '/api/history/read':'history_read','/api/dtmf':'dtmf',
         '/api/ring-test':'ring_test','/api/ring-test/stop':'ring_test_stop'}
MEDIA={'/api/media/offer':'offer','/api/media/end':'end'}


def rpc(action='status',data=None,identity=None):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(15)
        connection.connect(IPC)
        connection.sendall(json.dumps(dict(action=action,data=data or {},id=identity or uuid.uuid4().hex),ensure_ascii=False).encode()+b'\n')
        result=bytearray()
        while b'\n' not in result:
            chunk=connection.recv(65536)
            if not chunk:
                raise RuntimeError('Controllo telefonico non disponibile')
            result.extend(chunk)
            if len(result)>4194304:
                raise RuntimeError('Risposta troppo grande')
    result=json.loads(result.split(b'\n',1)[0])
    if not result['ok']:
        raise RuntimeError(result['error'])
    return result['value']


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def setup(self):
        super().setup();self.connection.settimeout(20)

    def log_message(self,*_):
        pass  # No phone numbers or request bodies in access logs.

    def respond(self,status,body,content='application/json; charset=utf-8'):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',content)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'")
        self.end_headers();self.wfile.write(body)

    def valid_host(self):
        return self.headers.get('Host','').split(':')[0] in ('127.0.0.1','localhost',os.getenv('PDM_HOST','localhost'))

    def do_GET(self):
        if not self.valid_host():
            return self.respond(403,{'error':'Host non consentito'})
        path=urlsplit(self.path).path
        if path in ('/','/index.html') and parse_qs(urlsplit(self.path).query).get('embedded')!=['1']:
            self.send_response(302)
            self.send_header('Location','/?view=telephone')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length','0')
            self.end_headers()
            return
        if path=='/api/contacts':
            try:
                return self.respond(200,{'contacts':rpc()['contacts']})
            except (OSError,RuntimeError):
                return self.respond(503,{'error':'Rubrica temporaneamente non disponibile'})
        if path=='/api/incoming' and self.headers.get('X-Telephone-UI')=='1':
            try:
                state=rpc()
                call=state.get('call') or {}
                if call.get('state')!='ringing' or call.get('direction')!='in':return self.respond(200,{})
                n=call.get('number') or ''
                name=next((c['name'] for c in state.get('contacts',[]) if n and c['number']==n),'')
                return self.respond(200,dict(token=call['token'],number=n,name=name))
            except (OSError,RuntimeError):
                return self.respond(503,{'error':'Identità non disponibile'})
        if path in ('/healthz','/api/status'):
            try:
                rev=parse_qs(urlsplit(self.path).query).get('book',[''])[0][:40]
                state=rpc('status',{'book':rev}) if rev else rpc()
                ready=bool(state['ready'] and state.get('audio_service_ready'))
                return self.respond(200 if path=='/api/status' or ready else 503,dict(state,web_build=web_build()) if path=='/api/status' else {'ready':ready})
            except (OSError,RuntimeError) as exc:
                return self.respond(503,{'error':'Servizio telefonico in avvio o in ripresa'})
        files={'/':'index.html','/index.html':'index.html','/app.js':'app.js','/rtc.js':'rtc.js','/presentation.js':'presentation.js','/updates.js':'updates.js','/style.css':'style.css'}
        if path not in files:
            return self.respond(404,{'error':'Pagina non trovata'})
        file=WEB/files[path]
        body = file.read_bytes().replace(b"+39", PREFIX.encode())
        body = body.replace(b"PDM_STUN_PORT", STUN_PORT.encode()).replace(b"__PI_TIMEZONE__", ZONE.encode())
        if file.name=='index.html':body=body.replace(b'__TELEPHONE_BUILD__',web_build().encode())
        return self.respond(200,body,(mimetypes.guess_type(file.name)[0] or 'application/octet-stream')+'; charset=utf-8')

    def do_POST(self):
        path=urlsplit(self.path).path
        origin=self.headers.get('Origin')
        if not self.valid_host() or self.headers.get('X-Telephone-UI')!='1' or (origin and urlsplit(origin).netloc!=self.headers.get('Host')):
            return self.respond(403,{'error':'Richiesta non consentita'})
        if path not in ACTIONS and path not in MEDIA:
            return self.respond(404,{'error':'Operazione non disponibile'})
        if self.headers.get('Content-Type','').split(';')[0]!='application/json' or self.headers.get('Transfer-Encoding'):
            return self.respond(415,{'error':'Formato richiesta non valido'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 1<=size<=(196000 if path in ('/api/contacts/import','/api/contacts/sync') else 65536 if path in MEDIA else 8192):
                return self.respond(413,{'error':'Richiesta troppo grande'})
            value=json.loads(self.rfile.read(size))
            if not isinstance(value,dict):
                raise ValueError('Richiesta non valida')
            if path in MEDIA:
                request=urllib.request.Request('http://127.0.0.1:15045/'+MEDIA[path],data=json.dumps(value).encode(),headers={'Content-Type':'application/json'})
                try:
                    with urllib.request.urlopen(request,timeout=22) as response:
                        return self.respond(response.status,json.load(response))
                except urllib.error.HTTPError as exc:
                    return self.respond(exc.code,json.loads(exc.read()))
            request_id=self.headers.get('X-Request-ID','')
            if request_id and (len(request_id)>64 or not all(c.isalnum() or c=='-' for c in request_id)):
                raise ValueError('Identificatore non valido')
            result=rpc(ACTIONS[path],value,request_id or uuid.uuid4().hex)
            return self.respond(200,result)
        except (ValueError,json.JSONDecodeError) as exc:
            return self.respond(400,{'error':str(exc)})
        except (OSError,RuntimeError) as exc:
            return self.respond(409,{'error':str(exc)})


if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',5000),Handler)
    server.daemon_threads=True
    server.serve_forever()
