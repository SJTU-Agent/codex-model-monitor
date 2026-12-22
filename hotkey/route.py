"""Resolve only the focused Codex window. No network, app controls or messages."""
from pathlib import Path
import contextlib,hashlib,json,os,re,secrets,sqlite3,stat,sys,time,unicodedata,urllib.parse
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'runtime' if (BASE/'runtime').is_dir() else BASE))
from compat import database
os.umask(0o077)
UUID=r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
GENERIC={'','chatgpt','codex','新对话','新聊天','新建对话','新建聊天','new chat','new thread','模型监控','settings','设置'}
def norm(t):
    return ' '.join(''.join(x for x in unicodedata.normalize('NFC',str(t or '')) if unicodedata.category(x)!='Cf').split())
def url_id(u):
    """Only host-owned document routes, never a link from the transcript or web content."""
    try:
        parts=urllib.parse.urlsplit(u)
        if parts.scheme=='codex' and parts.netloc=='threads':path='/threads'+parts.path
        elif parts.scheme=='app' and parts.netloc in ('-','local','localhost','codex','app',''):
            path=parts.path
            if path in ('/','/index.html','') and parts.fragment.startswith('/'):path=parts.fragment.split('?',1)[0]
        else:return ''
        m=re.fullmatch(r'/(?:threads|local)/((?:(?:client-new-thread|local-chatgpt):)?'+UUID+r')/?',urllib.parse.unquote(path),re.I)
        if m:return m[1].lower()
        if re.fullmatch('/c/'+UUID+'/?',path,re.I):return 'unsupported'
    except (ValueError,TypeError):pass
    return ''
def bound(home,identity):
    if ':' not in identity:return identity
    # Client-generated thread handles are reliable only with exactly one owner.
    file=home/'.codex-global-state.sqlite'
    if not file.exists():return 'unsupported'
    found=set()
    with contextlib.closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True,timeout=.05)) as db:
        for row in db.execute("select value from settings where key='client-thread-bindings-v1'"):
            view=json.loads(row[0])
            thread=view.get(identity) if isinstance(view,dict) else None
            if isinstance(thread,str) and re.fullmatch(UUID,thread,re.I):found.add(thread.lower())
    return next(iter(found)) if len(found)==1 else 'unsupported'
def candidates(rows,title,docs,home=None):
    name=norm(title)
    targets={bound(home,t) if home else t for d in docs if (t:=url_id(d))}
    if 'unsupported' in targets:return '','nonlocal'
    if len(targets)>1:return '','conflict'
    live={r[0] for r in rows}
    matches=set()
    if name.casefold() not in GENERIC:
        for tid,display,first,*child in rows:
            names=[display or first]
            if child and child[0]=='subagent':
                nick,branch=child[1],child[2] or ''
                names.extend([nick,branch,branch.rstrip('/').rsplit('/',1)[-1]])
            if any(x and norm(x)==name for x in names):matches.add(tid)
    if targets:
        t=next(iter(targets))
        if t not in live:return '','nonlocal'
        if matches and t not in matches:return '','conflict'
        return t,'document'
    if len(matches)==1:return next(iter(matches)),'title'
    return '',('ambiguous' if matches else 'unknown')
def trusted(p):
    s=p.lstat()
    return stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077
def choose(meta,base=BASE):
    if not meta.get('access'):return '','access'
    title=meta.get('title','')
    docs=meta.get('docs',[])
    if not isinstance(title,str) or len(title)>512 or not isinstance(docs,list):return '','unknown'
    state=database(base.parent,'state')
    c=sqlite3.connect(state.as_uri()+'?mode=ro',uri=True,timeout=.06)
    try:
        c.execute('pragma query_only=on')
        # Keep thread state local. No chat bodies, token stores or recent-activity guesses.
        rows=c.execute("""select id,name,case when name is null or name='' then substr(title,1,116) end,thread_source,agent_nickname,agent_path
         from threads where archived=0 and (thread_source in ('user','agent_created_thread','subagent') or agent_nickname is not null)""").fetchall()
    finally:c.close()
    return candidates(rows,title,docs[:4],base.parent)
def make(meta,base=BASE):
    cfg=base/'inside/private.json'
    if not trusted(cfg):raise PermissionError
    d=json.loads(cfg.read_bytes())
    if type(d['port'])!=int or not 1024<=d['port']<=65535 or not re.fullmatch(r'[\w-]{43}',d['key']):raise ValueError
    try:tid,how=choose(meta,base)
    except (sqlite3.Error,OSError,ValueError):tid,how='','unavailable'
    code=hashlib.blake2s(tid.encode(),key=d['key'].encode()[:32],digest_size=10).hexdigest() if tid else ''
    root=base/'hotkey/claims'
    root.mkdir(exist_ok=True,mode=0o700)
    a=root.lstat()
    if not stat.S_ISDIR(a.st_mode) or a.st_uid!=os.getuid() or a.st_mode&0o077:raise PermissionError
    now=time.time()
    for q in root.iterdir():
        try:
            if re.fullmatch('[0-9a-f]{64}',q.name) and trusted(q) and now-q.stat().st_mtime>65:q.unlink()
        except OSError:pass
    token=secrets.token_urlsafe(32)
    p=root/hashlib.sha256(token.encode()).hexdigest()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as fp:
        json.dump(dict(at=now,thread=code,match=how),fp)
    # Private, anonymous pipe to the shortcut helper. No URL includes the permanent key.
    return dict(port=d['port'],ticket=token,match=how)
if __name__=='__main__':
    try:
        if sys.argv[1:]==['--check']:
            meta=json.loads(sys.stdin.buffer.readline(16384))
            tid,how=choose(meta)
            print(json.dumps(dict(method=how,match=bool(tid))))
        elif sys.argv[1:]==['--pipe'] and stat.S_ISFIFO(os.fstat(1).st_mode):
            print(json.dumps(make(json.loads(sys.stdin.buffer.readline(16384)))))
        else:raise SystemExit(2)
    except Exception:raise SystemExit(1)
