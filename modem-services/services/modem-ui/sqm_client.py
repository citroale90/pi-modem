"""Client per il socket privato del gestore SQM. Nessun accesso alle code dal pannello."""
import asyncio
import json
import socket


def _send(op):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3)
        s.connect('/run/pi-sqm/control')
        s.sendall((op+'\n').encode())
        return json.loads(s.makefile('rb').readline(32768))


async def request(op='status'):
    try:
        return await asyncio.to_thread(_send,op)
    except (OSError,ValueError):
        return {'ok':False,'mode':'unavailable','error':'Gestore SQM non raggiungibile'}
