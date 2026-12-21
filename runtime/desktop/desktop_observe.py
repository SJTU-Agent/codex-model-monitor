"""Read opt-in desktop WS/SSE events on a local pipe. Persist only typed fields."""
import json,os,sys,sqlite3,time,threading,queue,re,select,secrets
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE))
from evidence import model as model_id, join_key, ref, tool_ref, SAMPLE_TOOLS, PARAMETERS, REMOVALS, STOP_REASONS
DB=BASE/'reports-v2.sqlite'
BOOT=time.time()
RUN=secrets.token_hex(12)
KEY=None
PARENT=0
queue_in=queue.Queue(maxsize=256)
done=threading.Event()
dropped=0
ignored=0
phases=('response.created','response.in_progress','response.completed','response.failed','response.incomplete')
TIMING='responsesapi.websocket_timing'
markers=tuple(x.encode() for x in (*phases,TIMING))
def token(s):return ref(KEY,"response",s)
def objdict(v):return v if isinstance(v,dict) else {}
def enum_text(s,values):return s if s in values else 'unknown'
def engines(obj):
    raw=obj.get('engine_ids')
    if isinstance(raw,str):raw=raw.split(',')
    if not isinstance(raw,list):return []
    return list(dict.fromkeys(v for v in raw[:8] if model_id(v)))
def call_count(obj):
    n=obj.get('num_engine_calls')
    return n if type(n) is int and 0<=n<=1000000 else None
def evidence(obj):
    kind=obj.get('type')
    if kind==TIMING:
        metrics=objdict(obj.get('timing_metrics'))
        cp=objdict(metrics.get('critical_path'))
        return {'scope':enum_text(metrics.get('timing_scope'),('logical_turn','response')),
                'calls':call_count(metrics),'engines':engines(metrics),
                'path_scope':enum_text(cp.get('scope'),('response','logical_turn')),
                'coverage':enum_text(cp.get('coverage'),('complete','partial')),
                'path_calls':call_count(cp),'path_engines':engines(cp)}
    b=objdict(obj.get('response'))
    report={'body_model':model_id(b.get('model'))}
    headers=[]
    for v in (b,obj):
        for k,x in objdict(v.get('headers')).items():
            if k.lower() in ('openai-model','x-openai-model'):
                for one in (x[:8] if isinstance(x,list) else [x]):
                    if model_id(one) and one not in headers:headers.append(one)
    report['header_models']=headers
    report['status']=enum_text(b.get('status'),('completed','failed','incomplete','cancelled','in_progress','queued'))
    if b.get('generate') is False:report['warmup']=True
    if kind not in ('response.completed','response.failed','response.incomplete'):return report
    # Store only a few bounded fields, never the reasoning payload, prompt,
    # error text, headers, or any unrecognized value supplied by the server.
    if kind=='response.completed' and report['status']=='completed':
        reasoning=objdict(b.get('reasoning'))
        cache=objdict(b.get('prompt_cache_diagnostics'))
        fields=dict(declared_effort=reasoning.get('effort'), reasoning_mode=reasoning.get('mode'),
                    reasoning_context=reasoning.get('context'),tier=b.get('service_tier'),
                    image_compression=objdict(b.get('image')).get('context_compression'),
                    cache_reason=cache.get('reason') if cache.get('type')=='cache_miss' else None)
        for field,accepted in PARAMETERS.values():
            if fields.get(field) in accepted:report[field]=fields[field]
        limit=b.get('max_output_tokens')
        if type(limit) is int and 0<limit<=100_000_000:
            report['output_cap']=limit
    if kind=='response.incomplete' and report['status']=='incomplete':
        reason=objdict(b.get('incomplete_details')).get('reason')
        if reason in STOP_REASONS:
            report['stop_reason']=reason
    if isinstance(b.get('system_fingerprint'),str) and re.fullmatch(r'fp_[A-Za-z0-9_.-]{3,95}',b['system_fingerprint']):
        report['config_ref']=ref(KEY,'configuration',b['system_fingerprint'])
    if isinstance(b.get('output'),list):
        items=[objdict(i) for i in b['output']]
        # An output item can link the exact final answer to this completion.
        # Omit any ambiguous or overlong list, never persist the item itself.
        msgs=[ref(KEY,'message',v.get('id')) for v in items if v.get('type')=='message' and
              v.get('role')=='assistant' and v.get('phase') in (None,'final_answer')]
        if 0<len(msgs)<=12 and all(msgs) and len(set(msgs))==len(msgs):report['message_refs']=sorted(msgs)
        tools=[tool_ref(KEY,v) for v in items if v.get('type') in SAMPLE_TOOLS]
        if tools:
            report['tool_refs']=sorted(tools) if len(tools)<=32 and all(tools) and len(set(tools))==len(tools) else []
        report['has_message']=any(i.get('type')=='message' and i.get('role')=='assistant' for i in items)
        report['has_tool']=any(i.get('type') in ('function_call','custom_tool_call','web_search_call','computer_call') for i in items)
    transforms=b.get('input_transformations')
    if isinstance(transforms,list):
        reasons={x['reason'] for x in transforms if isinstance(x,dict) and x.get('type')=='reasoning'
                 and x.get('action')=='removed' and x.get('reason') in REMOVALS}
        if reasons:report['removal_causes']=sorted(reasons)
    report['removed_mismatch']=sum(1 for x in transforms if isinstance(x,dict) and
        (x.get('type'),x.get('action'),x.get('reason'))==('reasoning','removed','model_mismatch')) if isinstance(transforms,list) else None
    diag=objdict(b.get('prompt_cache_diagnostics'))
    report['cache']=enum_text(diag.get('type'),('cache_hit','cache_miss','comparison_response_not_found','unavailable')) if diag else 'absent'
    # A baseline is only trusted when explicitly referenced. previous_response_id
    # is conversation history and never used to infer a diagnostic baseline.
    if report['cache']=='cache_miss':
        report['changed_flag']=diag.get('reason')=='model_changed'
    baseline=token(objdict(b.get('prompt_cache_options')).get('comparison_response_id'))
    alternate=token(diag.get('comparison_response_id'))
    if baseline and alternate and baseline!=alternate:
        report["invalid_baseline"]=True
    elif baseline or alternate:
        report["baseline"]=baseline or alternate
    return report

def parse_line(b):
    if len(b)>8*1024*1024 or not any(k in b for k in markers):return
    if b'Received message ' not in b and b'SSE event: ' not in b:return
    event=json.loads(b)
    target=event.get('target')
    if target not in ('tungstenite::protocol','codex_api::sse::responses'):return
    msg=event.get('fields',{}).get('message','')
    src,prefix=('WS','Received message ') if target=='tungstenite::protocol' else ('SSE','SSE event: ')
    if not msg.startswith(prefix):return
    obj=json.loads(msg[len(prefix):])
    phase=obj.get('type')
    body=obj.get('response')
    if phase==TIMING:rid=objdict(obj.get('timing_metrics')).get('response_id')
    elif phase in phases and isinstance(body,dict):rid=body.get('id')
    else:return
    tag=token(rid)
    if not tag or obj.get('response_id',rid)!=rid:return
    facts=evidence(obj)
    return RUN,tag,time.time(),src,phase,json.dumps(facts,separators=(',',':'))

def accept(b):
    global dropped,ignored
    if not b:return
    try:
        row=parse_line(b)
        if row:queue_in.put_nowait(row)
        elif b'"WARN"' in b or b'"ERROR"' in b:
            # Preserve a minimal health signal. Never forward raw warning text,
            # credentials, structured trace payloads, model deltas or command lines.
            if len(b)<65536:
                r=json.loads(b)
                if r.get('level') in ('WARN','ERROR'):ignored+=1
    except (ValueError,TypeError,KeyError,AttributeError,queue.Full,RecursionError):
        dropped+=1

def drain():
    global dropped
    buf=bytearray();skipping=False
    try:
        while True:
            chunk=os.read(0,65536)
            if not chunk:break
            if skipping:
                if b'\n' not in chunk:continue
                chunk=chunk.split(b'\n',1)[-1];skipping=False
            buf.extend(chunk);start=0
            while True:
                i=buf.find(b'\n',start)
                if i<0:break
                accept(bytes(buf[start:i]))
                start=i+1
            if start:del buf[:start]
            if len(buf)>8*1024*1024:
                dropped+=1;buf.clear();skipping=True
    except OSError:dropped+=1
    finally:done.set()

def connect():
    os.umask(0o077)
    if DB.is_symlink():raise ValueError("invalid path")
    db=sqlite3.connect(DB,timeout=.075)
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    CREATE TABLE IF NOT EXISTS frames(
        run TEXT,ref TEXT,moment REAL,transport TEXT,phase TEXT,facts TEXT,
        UNIQUE(run,ref,phase,facts));
    CREATE INDEX IF NOT EXISTS by_ref ON frames(ref);
    CREATE INDEX IF NOT EXISTS by_time ON frames(moment);
    CREATE TABLE IF NOT EXISTS health(
        run TEXT PRIMARY KEY,start REAL,pulse REAL,frames INTEGER,last_source TEXT,
        last_seen REAL,drops INTEGER,other_warnings INTEGER);
    """)
    with db:
        db.execute('delete from frames where moment<?',(time.time()-259200,))
        db.execute("delete from health where start<?",(time.time()-259200,))
        db.execute("insert or ignore into health values(?,?,?,0,'',0,0,0)",(RUN,BOOT,BOOT))
    return db

def main():
    global PARENT,KEY,dropped
    PARENT=int(sys.argv[1])
    KEY=join_key(BASE)
    db=connect()
    threading.Thread(target=drain,daemon=True).start()
    last=heartbeat=0;count=0;transport='';cleanup=BOOT+3600
    while True:
        if (BASE/'diagnostics.off').exists():break
        if (done.is_set() and queue_in.empty()) or os.getppid()!=PARENT and queue_in.empty():break
        batch=[]
        try:
            batch.append(queue_in.get(timeout=.20))
            while len(batch)<48:batch.append(queue_in.get_nowait())
        except queue.Empty:pass
        now=time.time()
        if batch or now>=heartbeat:
            try:
                with db:
                    before=db.total_changes
                    if batch:db.executemany("insert or ignore into frames values(?,?,?,?,?,?)",batch)
                    added=db.total_changes-before
                    if batch: last,transport=batch[-1][2:4]
                    db.execute("update health set pulse=?,frames=?,last_source=?,last_seen=?,drops=?,other_warnings=? where run=?",
                               (now,count+added,transport,last,dropped,ignored,RUN))
                    if now>=cleanup:
                        db.execute('delete from frames where moment<?',(now-259200,))
                        cleanup=now+3600
                count+=added;heartbeat=now+3
            except sqlite3.Error:
                dropped+=len(batch)
                heartbeat=now+1
    with db:db.execute("update health set pulse=0,drops=? where run=?",(dropped,RUN))
    db.close()
def check():
    # Only check local dependencies. No model connection and no writes.
    global KEY
    if (BASE/'diagnostics.off').exists():return False
    KEY=join_key(BASE)
    for script in ('desktop_entry.py','desktop_observe.py'):
        path=BASE/'desktop'/script
        compile(path.read_bytes(),script,'exec')
    if DB.is_symlink() or not os.access(BASE,os.W_OK):return False
    if DB.exists():
        if not os.access(DB,os.W_OK):return False
        c=sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True,timeout=.02)
        try:
            c.execute('select run,ref,moment,transport,phase,facts from frames limit 0')
            c.execute('select run,start,pulse,frames,last_source,last_seen,drops,other_warnings from health limit 0')
        finally:c.close()
    return True
if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='--check':
        try:sys.exit(0 if check() else 1)
        except Exception:sys.exit(1)
    try:main()
    except Exception:pass
