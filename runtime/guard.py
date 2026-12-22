"""Metadata-only hook. Never print, block, override, retry or forward a request."""
import os,sys,time,sqlite3,json,hashlib,re
from pathlib import Path
BASE=Path(__file__).resolve().parent
HOME=BASE.parent
DB=BASE/'monitor.sqlite'

def clean(v):
    return v if isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_./:@+-]{1,128}',v) and not v.lower().startswith(('sk-','bearer','sess-')) else ''

def connect():
    os.umask(0o077)
    if DB.is_symlink():raise OSError("unsafe database")
    c=sqlite3.connect(DB,timeout=.018)
    if not c.execute("select 1 from sqlite_master where type='table' and name='attempts_v2'").fetchone():
        c.executescript("""
        CREATE TABLE IF NOT EXISTS turns(tid TEXT,turn TEXT,parent TEXT,expected TEXT,model TEXT,role TEXT,moment REAL,phase TEXT,run TEXT,reported TEXT DEFAULT '',PRIMARY KEY(tid,turn));
        CREATE TABLE IF NOT EXISTS attempts_v2(
          tid TEXT,turn TEXT,request TEXT,attempt INTEGER,kind TEXT,client TEXT,
          began REAL,ended REAL,status TEXT,receipt TEXT,conflict INTEGER DEFAULT 0,
          PRIMARY KEY(tid,turn,request,attempt));
        CREATE INDEX IF NOT EXISTS by_attempt_time ON attempts_v2(began);
        CREATE INDEX IF NOT EXISTS by_attempt_end ON attempts_v2(ended);
        CREATE INDEX IF NOT EXISTS recent ON turns(moment DESC);
        CREATE TABLE IF NOT EXISTS alerts(moment REAL,kind TEXT,expected TEXT,actual TEXT,run TEXT);
        """)
    return c

def parent_for(tid,sid,aid):
    if aid and sid and sid!=tid:return sid
    try:
        sys.path.insert(0,str(BASE))
        from compat import database
        c=sqlite3.connect(database(HOME,'state').as_uri()+'?mode=ro',uri=True,timeout=.008)
        try:
            row=c.execute('select parent_thread_id from thread_spawn_edges where child_thread_id=?',(tid,)).fetchone()
            if row:return clean(row[0])
        finally:c.close()
    except sqlite3.Error:pass
    return ''

def inspect(d):
    ev=d.get('hook_event_name')
    if ev not in ('PreModelRequest','SubagentStart','PostModelRequest'):return
    sid=clean(d.get('session_id'))
    aid=clean(d.get('agent_id'))
    tid=clean(d.get('thread_id')) or aid or sid
    turn=clean(d.get('turn_id'));m=clean(d.get('model'))
    if not (tid and turn and m):return
    now=time.time()
    kind=d.get("kind","sampling")
    if kind not in ("sampling","foreground_compaction","background_compaction"):return
    run=clean(os.getenv("MODEL_GUARD_RUN"))
    try:
        keyfile=BASE/'join.key'
        meta=keyfile.stat()
        if keyfile.is_symlink() or meta.st_uid!=os.getuid() or meta.st_mode&0o077 or meta.st_size!=32:return
        key=keyfile.read_bytes()
    except OSError:return
    if len(key)!=32:return
    def tag(category,x):
        if not isinstance(x,str) or not 0<len(x)<=512:return ''
        return hashlib.blake2s((category+'\0'+x).encode(),key=key,digest_size=16).hexdigest()
    tkey,ukey=tag('thread',tid),tag('turn',turn)
    c=connect()
    try:
        old=c.execute("select expected,parent,role,phase from turns where tid=? and turn=?",(tkey,ukey)).fetchone()
        if not old:
            parent=tag('thread',parent_for(tid,sid,aid))
            role='child' if parent or aid or ev=='SubagentStart' else 'main'
            if d.get("cwd") in (str(HOME/"memories_v2"),str(HOME/"memories")):role='memory'
            # Root selection is resolved by the history's root_turn_id in the reader.
            expected=m if role=='main' else ''
        else:expected,parent,role,phase=old
        with c:
            if not old:
                c.execute('delete from turns where moment<?',(now-259200,))
                c.execute('delete from attempts_v2 where began<?',(now-259200,))
                c.execute('delete from attempts_v2 where began is null and ended<?',(now-259200,))
            if kind=='sampling' and ev!='PostModelRequest' and not (old and ev=='SubagentStart' and phase=='request'):
                c.execute("""insert into turns values(?,?,?,?,?,?,?,?,?,?)
                    on conflict(tid,turn) do update set model=excluded.model,phase=excluded.phase,
                    moment=excluded.moment,reported='',run=excluded.run""",
                    (tkey,ukey,parent,expected,m,role,now,'request' if ev=='PreModelRequest' else 'ready',run,''))
            if ev=='SubagentStart' or run:return
            request=d.get('request_id');num=d.get('attempt_number')
            if not isinstance(request,str) or not 0<len(request)<=512 or type(num)!=int or not 1<=num<=100000:return
            post=ev=='PostModelRequest'
            status=d.get('status','') if post else ''
            if status not in ('','completed','cancelled','failed'):return
            receipt=tag('response',d.get('response_id')) if post else ''
            c.execute("""insert into attempts_v2 values(?,?,?,?,?,?,?,?,?,?,0)
                on conflict(tid,turn,request,attempt) do update set
                 began=coalesce(began,excluded.began),ended=coalesce(ended,excluded.ended),
                 status=case when status='' then excluded.status else status end,
                 receipt=case when receipt='' then excluded.receipt else receipt end,
                 conflict=conflict or client<>excluded.client or kind<>excluded.kind
                   or (receipt<>'' and excluded.receipt<>'' and receipt<>excluded.receipt)
                   or (status<>'' and excluded.status<>'' and status<>excluded.status)""",
                (tkey,ukey,tag('attempt',request),num,kind,m,None if post else now,now if post else None,status,receipt))
    finally:c.close()
if __name__=="__main__":
    try:inspect(json.loads(sys.stdin.buffer.read(262144)))
    except Exception:pass
