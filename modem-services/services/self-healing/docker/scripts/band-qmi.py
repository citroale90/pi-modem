"""One short-lived libqmi NAS request via the same proxy as modem-ui."""
import ctypes as C,sys,re,json,urllib.request,os
q=C.CDLL('libqmi-glib.so.5')
P,I,U,S=C.c_void_p,C.c_int,C.c_uint64,C.c_char_p
class Err(C.Structure):
 _fields_=[('domain',C.c_uint),('code',I),('message',S)]
def invoke(name,ret,*args):
 f=getattr(q,name)
 f.restype=ret
 f.argtypes=[type(x) if x is not None else P for x in args]
 return f(*args)
def checked(name,ret,*args):
 e=C.POINTER(Err)()
 value=invoke(name,ret,*args,C.pointer(e))
 if not value:raise RuntimeError(name+': '+(e.contents.message.decode() if e else 'no result'))
 return P(value) if ret==P else value
def request(name,ret,*args):
 result=[]
 @C.CFUNCTYPE(None,P,P,P)
 def cb(src,res,unused):
  result.append(P(res))
  invoke('g_object_ref',P,result[0])
 invoke(name,None,*args,None,cb,None)
 while not result:invoke('g_main_context_iteration',I,None,I(1))
 receiver=[] if name=='qmi_device_new' else [args[0]]
 return checked(name+'_finish',ret,*receiver,result[0])
def fields():
 return [('mode_preference',I,1),('lte_band_preference',U,1),('extended_lte_band_preference',U,4),('nr5g_nsa_band_preference',U,8)]
def query():
 ans=request('qmi_client_nas_get_system_selection_preference',P,nas,None,I(5))
 prefix='qmi_message_nas_get_system_selection_preference_output_get_'
 checked(prefix+'result',I,ans)
 config={}
 for key,t,n in fields():
  vv=[t() for _ in range(n)]
  checked(prefix+key,I,ans,*(C.pointer(v) for v in vv))
  config[key]=[v.value for v in vv]
 return config
def change(want,cur):
 if set(want)!=set(cur) or want['mode_preference'] not in ([80],[16]):raise ValueError('invalid mode')
 if not want['extended_lte_band_preference'][0] or not want['lte_band_preference'][0]:raise ValueError('empty LTE bands')
 prefix='qmi_message_nas_set_system_selection_preference_input_'
 inp=P(invoke(prefix+'new',P))
 if invoke('qmi_nas_change_duration_get_string',S,I(0))!=b'power-cycle':raise RuntimeError("unsupported change duration")
 checked(prefix+'set_change_duration',I,inp,I(0))
 for key,t,n in fields():
  if len(want[key])!=n:raise ValueError(key)
  if key=='lte_band_preference':continue
  if want[key]!=cur[key]:checked(prefix+'set_'+key,I,inp,*(t(v) for v in want[key]))
 ans=request('qmi_client_nas_set_system_selection_preference',P,nas,inp,I(8))
 checked('qmi_message_nas_set_system_selection_preference_output_get_result',I,ans)

# These are the exact masks read from the modem before the field trial.
# Do not overwrite any other configuration, even if it is also multi-band.
AUTO = dict(mode_preference=[80], lte_band_preference=[536561672208383],
            extended_lte_band_preference=[536561672208383, 78, 0, 5332261958806667264],
            nr5g_nsa_band_preference=[1099511627776, 28672, 0, 0, 0, 0, 0, 0])
B3 = dict(mode_preference=[80], lte_band_preference=[4],
          extended_lte_band_preference=[4, 0, 0, 0],
          nr5g_nsa_band_preference=[0, 8192, 0, 0, 0, 0, 0, 0])


def api(endpoint):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:' + endpoint, timeout=2) as res:
        return json.load(res)


def available():
    phone = api('5000/api/status?book=omit')
    return ('call' in phone and not phone['call'] and phone.get('ready') is True and
            (phone.get('ring_test') or {}).get('state') != 'playing' and
            api(str(int(os.getenv('PDM_HTTP_PORT','8900')))+'/api/speedtest').get('running') is False)


# Maschera LTE 64 = B7. 69 = B1, B3 e B7 abilitate. Il modem e la
# rete negoziano le portanti effettive. In entrambi i casi resta n78 NSA.
B7 = dict(B3, lte_band_preference=[64], extended_lte_band_preference=[64,0,0,0])
MULTI = dict(B3, lte_band_preference=[69], extended_lte_band_preference=[69,0,0,0])
PROFILES = {'auto': AUTO, 'b3': B3, 'multi': MULTI, 'b7': B7}
TRANSITIONS = {'auto': ('b3','b7'), 'b7': ('multi','b3','auto'),
               'multi': ('b7','b3','auto'), 'b3': ('auto','b7')}


def manage(op):
    cur = query()
    if op == 'read-hierarchy':
        return next((k for k,v in PROFILES.items() if cur == v), 'other')
    if op.startswith('move-'):
        _,src,dst=op.split('-')
        if dst not in TRANSITIONS.get(src,()): return 'deferred'
        expected,want=PROFILES[src],PROFILES[dst]
        if cur!=expected or not available() or query()!=expected: return 'deferred'
        change(want,cur)
        return 'verified' if query()==want else 'unconfirmed'
    if op == 'read':
        return 'auto' if cur == AUTO else 'b3' if cur == B3 else 'other'
    if op == 'probe':
        return 'ready' if available() else 'busy'
    expected, want = {'prefer': (AUTO, B3), 'restore': (B3, AUTO)}[op]
    if cur != expected or not available() or query() != expected:
        return 'deferred'
    change(want, cur)
    return 'verified' if query() == want else 'unconfirmed'


def main(op, port):
    global nas
    if not re.fullmatch('cdc-wdm[0-9]{1,4}', port):
        raise ValueError('control port')
    file = P(invoke('g_file_new_for_path', P, S(('/dev/'+port).encode())))
    device = request('qmi_device_new', P, file)
    request('qmi_device_open', I, device, I(64), I(5))
    nas = request('qmi_device_allocate_client', P, device, I(3), C.c_ubyte(0), I(5))
    try:
        print(manage(op))
    finally:
        request('qmi_device_release_client', I, device, nas, I(1), I(4))


if __name__ == '__main__':
    main(*sys.argv[1:])
