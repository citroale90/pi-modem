"""Thread SMS su filesystem, invio IMS/QMI e stato del collector."""
from __future__ import annotations
import asyncio, fcntl, json, os, re, sys, time
from contextlib import contextmanager
from sms_ims import build_pdus, normalize_number
import mobile
from pathlib import Path
THREAD_DIR=Path(os.environ.get('SMS_THREAD_DIR','/sms/threads'))
LOG_PATH=Path(os.environ.get('SMS_COLLECTOR_LOG','/sms/data/sms-collector.log'))
HEARTBEAT=LOG_PATH.with_name('sms-collector.heartbeat')
SEND_LOCK=asyncio.Lock()
class SmsError(Exception): pass

def _safe_id(v:str)->str:
    s=''.join(c for c in (v or '') if c.isalnum() or c=='+')
    if not s or len(s)>80: raise SmsError('destinatario/thread non valido')
    return s

def _thread_path(contact:str)->Path: return THREAD_DIR/f'{_safe_id(contact)}.txt'
def _parse_line(line:str):
    parts=line.rstrip('\n').split(' | ',3)
    if len(parts)<4: return {'raw':line.rstrip('\n')}
    return {'timestamp':parts[0],'direction':parts[1],'number':parts[2],'text':parts[3]}
def list_threads():
    THREAD_DIR.mkdir(parents=True,exist_ok=True); rows=[]
    for p in THREAD_DIR.glob('*.txt'):
        try:
            lines=[x for x in p.read_text(errors='replace').splitlines() if x.strip()]
            last=_parse_line(lines[-1]) if lines else {}
            rows.append({'id':p.stem,'messages':len(lines),'last':last,'mtime':p.stat().st_mtime})
        except OSError: continue
    rows.sort(key=lambda x:x['mtime'],reverse=True); return rows
def get_thread(contact:str):
    p=_thread_path(contact)
    if not p.exists(): raise SmsError('conversazione non trovata')
    return {'id':p.stem,'messages':[_parse_line(x) for x in p.read_text(errors='replace').splitlines() if x.strip()]}
@contextmanager
def _archive_lock():
    THREAD_DIR.mkdir(parents=True, exist_ok=True)
    with (THREAD_DIR / '.archive.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def delete_thread(contact:str):
    with _archive_lock():
        try:
            _thread_path(contact).unlink()
        except FileNotFoundError as exc:
            raise SmsError('conversazione non trovata') from exc
    return {'ok': True, 'id': contact}
def search_threads(q:str):
    q=(q or '').strip().lower(); out=[]
    if not q: return out
    for t in list_threads():
        try:
            for m in get_thread(t['id'])['messages']:
                if q in str(m.get('text','')).lower() or q in t['id'].lower():
                    out.append({'thread':t['id'],**m})
                    if len(out)>=100:return out
        except SmsError: pass
    return out
def collector_status():
    try:
        age = max(0, time.time() - HEARTBEAT.stat().st_mtime)
    except FileNotFoundError:
        age = None
    threads = sum(path.is_file() for path in THREAD_DIR.glob('*.txt'))
    return {'threads': threads, 'log_present': LOG_PATH.is_file(),
            'log_age_seconds': age, 'collector_healthy': age is not None and age < 30,
            'transport': 'IMS/QMI'}


def _tail_lines(path, count):
    chunks = []
    remaining = count + 1
    try:
        with path.open('rb') as stream:
            end = stream.seek(0, os.SEEK_END)
            lower_bound = max(0, end - 512 * 1024)
            while end > lower_bound and remaining > 0:
                start = max(lower_bound, end - 8192)
                stream.seek(start)
                block = stream.read(end - start)
                chunks.append(block)
                remaining -= block.count(b'\n')
                end = start
    except FileNotFoundError:
        return []
    lines = b''.join(reversed(chunks)).splitlines()
    if end > 0 and lines:
        lines = lines[1:]
    return lines[-count:]


def collector_log(tail=80):
    tail = max(1, min(int(tail), 500))
    current = _tail_lines(LOG_PATH, tail)
    if len(current) < tail:
        current = _tail_lines(LOG_PATH.with_name(LOG_PATH.name + '.1'), tail - len(current)) + current
    return b'\n'.join(current).decode(errors='replace')


async def _run(*args,timeout=30,check=True):
    p=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try: out,err=await asyncio.wait_for(p.communicate(),timeout)
    except asyncio.TimeoutError:
        p.kill(); await p.wait(); raise SmsError(f'timeout: {" ".join(args[:3])}')
    txt=(out+err).decode(errors='replace')
    if check and p.returncode!=0: raise SmsError(txt.strip() or f'comando fallito ({p.returncode})')
    return txt
def _append_out(number,text):
    THREAD_DIR.mkdir(parents=True,exist_ok=True); ts=time.strftime('%d-%m-%Y - %H:%M:%S')
    with _archive_lock():
        with _thread_path(number).open('a', encoding='utf-8') as stream:
            stream.write(f'{ts} | OUT | {number} | {text}\n')
async def send_sms(number:str,text:str,get_snapshot):
    text=(text or '').strip()
    try:
        number=normalize_number(number)
        parts=len(build_pdus(number,text))
    except ValueError as exc:
        raise SmsError(str(exc)) from exc
    async with SEND_LOCK:
        snap = get_snapshot() or {}
        target = mobile.radio_target(snap)
        if (not mobile.port_available(target) or snap.get('action')
                or abs(time.time() - (snap.get('ts') or 0)) > 30):
            raise SmsError('Porta QMI non disponibile, nessun invio eseguito')
        # A separate process owns its GLib/QMI context; both senders share
        # the lock in the conversation directory. Never change radio modes.
        out=await _run(sys.executable,str(Path(__file__).with_name('sms_ims.py')),
                       '--device','/dev/'+target[1],'--lock-file',str(THREAD_DIR/'.send.lock'),
                       '--number',number,'--text',text,'--send',timeout=parts*66+45)
        try:
            result=json.loads(out)
        except (ValueError,TypeError) as exc:
            raise SmsError('Risposta di invio non leggibile; non ritentare automaticamente') from exc
        if not result.get('ok'):
            raise SmsError('Invio SMS non confermato')
        # Preserve one conversation entry for the whole message.
        try:
            await asyncio.to_thread(_append_out, number, re.sub(r'\s+', ' ', text))
        except OSError as exc:
            result.setdefault('warnings',[]).append(f'SMS inviato, storico non salvato: {exc}')
        return {**result,'number':number,'sms_id':result['message_ids'][0]}
