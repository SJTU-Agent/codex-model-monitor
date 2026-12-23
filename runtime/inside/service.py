"""Socket-activated localhost view. No outbound networking, browser control, probes or database writes."""
from pathlib import Path
import ctypes,hashlib,hmac,json,os,sys,time,socket,http.server,urllib.parse,threading,contextlib
os.umask(0o077)
if hasattr(os, 'nice'):os.nice(7)
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from reader import Reader
import diagnosis
home = Path.home()/'.codex'
portable = False
ticket = None
def configure(settings, root, launch_ticket=None):
    global cfg, home, port, origin, key, portable, ticket
    cfg, home, ticket = settings, root, launch_ticket
    portable = ticket is not None
    port = cfg['port']
    origin = 'http://127.0.0.1:' + str(port)
    key = cfg['key']

def configure_mac():
    configure(json.loads((base/'private.json').read_text()), Path.home()/'.codex')

engine=None
gate=threading.Lock()
hits=0;last=time.monotonic()
audit_lock=threading.Lock();cached=None;next_check=0
import secrets,re,stat
def session_key(now):
    # Scope a new, independent, expiring read-only monitor session to this tab.
    label='monitor-v1.'+str(int(now)+43200)+'.'+secrets.token_hex(16)
    return label+'.'+hmac.digest(key.encode(),label.encode(),'sha256').hex()
def authorized(value):
    if hmac.compare_digest(value.encode(),key.encode()):return True
    if not re.fullmatch(r'monitor-v1[.][0-9]{10}[.][a-f0-9]{32}[.][a-f0-9]{64}',value):return False
    label,sig=value.rsplit('.',1)
    if not 0<int(label.split('.')[1])-time.time()<=43200:return False
    return hmac.compare_digest(sig,hmac.digest(key.encode(),label.encode(),'sha256').hex())
claim_lock=threading.Lock()
def exchange(value):
    global ticket
    if not re.fullmatch(r'[a-zA-Z0-9_-]{43}',value):return
    # Only this one socket-activated process accepts tickets. Serialize the
    # open/validate/consume section across its concurrent HTTP handlers.
    with claim_lock:
        if portable:
            if not ticket or not hmac.compare_digest(ticket, value):return
            ticket = None
            return dict(session=session_key(time.time()),thread='',match='windows')
        return consume(value)
def consume(value):
    folder=base.parent/'hotkey/claims'
    name=hashlib.sha256(value.encode()).hexdigest()
    p=folder/name
    try:
        f=folder.lstat()
        if not stat.S_ISDIR(f.st_mode) or f.st_uid!=os.getuid() or f.st_mode&0o077:return
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as inp:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size>512 or st.st_uid!=os.getuid() or st.st_mode&0o077:return
            # Only the claimant that unlinks the file may use this capability.
            p.unlink()
            data=json.loads(inp.read())
        now=time.time()
        if not 0<=now-float(data['at'])<60:return
        selection=data['thread']
        if selection and not re.fullmatch('[0-9a-f]{20}',selection):return
        if data['match'] not in ('title','document','unknown','nonlocal','ambiguous','access','conflict','unavailable'):return
        if bool(selection)!=(data['match'] in ('title','document')):return
        return dict(session=session_key(now),thread=selection,match=data['match'])
    except (OSError,TypeError,ValueError,KeyError):return
class Web(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        self.request.settimeout(4);super().setup()
    def send(self,code,data=b'',typ='text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Cache-Control','private, no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)
    def do_GET(self):
        global engine,hits,last,cached,next_check
        u=urllib.parse.urlsplit(self.path)
        if self.headers.get('Host')!=origin[7:] or self.headers.get('Origin',origin)!=origin or self.client_address[0]!='127.0.0.1':return self.send(403)
        files={'/':('index.html','text/html'),'/screen.css':('screen.css','text/css'),'/ui.js':('ui.js','text/javascript'),'/mark.svg':('mark.svg','image/svg+xml'),
               '/checks.js':('checks.js','text/javascript'),'/modeltrace-core.mjs':('modeltrace-core.mjs','text/javascript'),
               '/modeltrace-bank.json':('modeltrace-bank.json','application/json')}
        if u.path in files:
            name,typ=files[u.path];return self.send(200,(base/name).read_bytes(),typ+'; charset=utf-8')
        if u.path not in ('/api/live','/api/coverage','/api/shortcut','/api/choices','/api/changes'):return self.send(404)
        if self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin':return self.send(403)
        if u.path=='/api/shortcut':
            if u.query:return self.send(403)
            item=exchange(self.headers.get('X-Panel-Launch',''))
            if not item:return self.send(403)
            return self.send(200,json.dumps(item).encode(),'application/json; charset=utf-8')
        if not authorized(self.headers.get('X-Panel','')):return self.send(403)
        last=time.monotonic()
        try:
            if u.path=='/api/coverage':
                with audit_lock:
                    if time.monotonic()>=next_check or cached is None:
                        cached=dict(online=False,icon='windows') if portable else diagnosis.summary(home)
                        next_check=time.monotonic()+5
                    body=json.dumps(cached,separators=(',',':')).encode()
                return self.send(200,body,'application/json; charset=utf-8')
            args=urllib.parse.parse_qs(u.query,max_num_fields=6)
            def q(n):return args.get(n,[''])[0][:64]
            with gate:
                if engine is None:engine=Reader(home,key.encode(),cfg['thread'],local_only=portable)
                last=time.monotonic()
                if u.path=='/api/changes':
                    snapshot=engine.recent_changes(q('thread'))
                elif u.path=='/api/choices':
                    engine.metadata(time.time(),force=True)
                    # Do not return a previous conversation's data when the focused
                    # window cannot be matched. Present only selectable labels.
                    snapshot=dict(roots=[dict(id=engine.ref(t),name=engine.name(t),at=z['updated_at'],status='按需读取')
                                         for t,z in engine.names.items() if z['thread_source'] in ('user','agent_created_thread')])
                else:
                    snapshot=engine.snapshot(q('thread'),q('round'),q('follow')=='1')
                hits+=1
                if not portable and (hits==1 or hits%10==0):
                    (base/'activity').write_text(str(int(time.time()))+' '+str(hits))
            data=json.dumps(snapshot,separators=(',',':'),ensure_ascii=False).encode()
        except Exception as e:
            if not portable:(base/'error-kind').write_text(type(e).__name__)
            return self.send(503,b'{}','application/json')
        self.send(200,data,'application/json; charset=utf-8')
def activation():
    lib=ctypes.CDLL(None); ptr=ctypes.POINTER(ctypes.c_int)();count=ctypes.c_size_t(0)
    err=lib.launch_activate_socket(b'Panel',ctypes.byref(ptr),ctypes.byref(count))
    if err or count.value!=1:raise RuntimeError('expected launchd listener')
    fd=ptr[0];lib.free(ptr)
    sock=socket.socket(fileno=fd)
    assert sock.getsockname()==('127.0.0.1',port)
    return sock
class Local(http.server.ThreadingHTTPServer):
    def handle_error(self,*args):pass
if __name__=='__main__':
    configure_mac()
    http=Local(('127.0.0.1',port),Web,bind_and_activate=False)
    http.socket.close();http.socket=activation();http.timeout=2
    while time.monotonic()-last<50:http.handle_request()
    http.server_close()
