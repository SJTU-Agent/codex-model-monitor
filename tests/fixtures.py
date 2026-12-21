"""Fictitious Codex history plus opt-in events. No real client writes or network."""
import os,json,time,sqlite3,tempfile,sys,shutil,secrets,collections
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'runtime'/i) for i in ('','inside','compact','desktop')]
import reader,guard,evidence as ev,desktop_observe as obs,mini,behavior
A='model-test-flagship';B='model-test-small';C='model-test-other'
CAT={A:'Our most capable and intuitive model.',B:'Fast and affordable model for easier tasks.',C:'Unranked model.'}
def raw_event(rid,m=A,phase='response.completed',status='completed',transport='WS',headers=None,top=None,**other):
    obj={'type':phase,'response':dict(id=rid,model=m,status=status,**other)}
    if headers:obj['headers']=headers
    if top:obj.update(top)
    return pack(obj,transport)
def pack(obj,transport='WS'):
    target,prefix=('tungstenite::protocol','Received message ') if transport=='WS' else ('codex_api::sse::responses','SSE event: ')
    return json.dumps(dict(target=target,fields={'message':prefix+json.dumps(obj)})).encode()
def fmt(at):return datetime.fromtimestamp(at,timezone.utc).isoformat(timespec='milliseconds')
class Lab:
    def __init__(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.home=Path(self.tmp.name)/'.codex';self.base=self.home/'model-guard';self.base.mkdir(mode=0o700,parents=True)
        self.file=self.home/'sessions/2026/12/01';self.file.mkdir(parents=True)
        self.key=secrets.token_bytes(32);self.store=self.base/'join.key';self.store.write_bytes(self.key);self.store.chmod(0o600)
        self.s=sqlite3.connect(self.home/'state_5.sqlite')
        self.h=sqlite3.connect(self.home/'thread_history_1.sqlite')
        self.l=sqlite3.connect(self.home/'logs_2.sqlite')
        self.s.executescript("""create table threads(id TEXT PRIMARY KEY,name TEXT,title TEXT,agent_nickname TEXT,agent_role TEXT,agent_path TEXT,thread_source TEXT,rollout_path TEXT,created_at REAL,updated_at REAL,model TEXT,reasoning_effort TEXT,cli_version TEXT,archived INT);
            create table thread_spawn_edges(parent_thread_id TEXT,child_thread_id TEXT,status TEXT);""")
        self.h.executescript("""create table thread_turns(thread_id TEXT,turn_id TEXT,rollout_ordinal INT,root_turn_id TEXT,status TEXT,started_at REAL,completed_at REAL,rollout_byte_offset INT,rollout_end_byte_offset INT,first_user_item_id TEXT,final_agent_item_id TEXT);
        create table thread_items(thread_id TEXT,turn_id TEXT,item_id TEXT,rollout_ordinal INT,item_type TEXT,item_json TEXT);""")
        self.l.executescript("""create table logs(id INTEGER PRIMARY KEY,thread_id TEXT,ts REAL,ts_nanos INT,target TEXT,feedback_log_body TEXT);""")
        (self.home/'models_cache.json').write_text(json.dumps(dict(models=[dict(slug=k,description=v) for k,v in CAT.items()])))
        guard.BASE=obs.BASE=self.base;guard.HOME=self.home;guard.DB=self.base/'monitor.sqlite'
        guard.connect().close()
        obs.KEY=self.key;obs.DB=self.base/'reports-v2.sqlite';obs.RUN=secrets.token_hex(8);obs.BOOT=time.time()
        self.c=obs.connect()
        self.at=time.time()-300
        self.paths={};self.titles={};self.seq=collections.Counter();self.readers=[]
    def close(self):
        for r in self.readers:
            for c in (r.s,r.h,r.l,r.g,r.reports):
                if c:c.close()
        for c in (self.c,self.s,self.l,self.h):c.close()
        self.tmp.cleanup()
    def thread(self,t,title='演示对话',parent='',source='user'):
        if parent:source='subagent'
        f=self.file/('rollout-fixture-'+t+'.jsonl')
        self.paths[t]=f;self.titles[t]=title
        f.write_bytes(b'')
        self.s.execute('insert into threads values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(t,title,'title',title if parent else None,None,('/root/'+t) if parent else '/root',source,str(f),self.at,self.at,A,'high','v0',0))
        if parent:self.s.execute('insert into thread_spawn_edges values (?,?,?)',(parent,t,'open'))
        self.s.commit()
    def turn(self,t,u,events=(),choice=A,root=None,state='completed',trigger='composer',note=None,delta=0,
             effort='high',window=None,compressions=(),usage=None,updated_effort=None,tool_items=()):
        if t not in self.paths:self.thread(t)
        now=self.at+delta;path=self.paths[t];start=path.stat().st_size;ordinal=self.seq[t]
        with path.open('ab') as file:
            def add(typ,p,at,**extra):
                data={'type':typ,'payload':p,'ordinal':self.seq[t],'timestamp':fmt(at),**extra}
                file.write(json.dumps(data).encode()+b'\n');self.seq[t]+=1
            add('event_msg',dict(type='task_started',turn_id=u,root_turn_id=root or u,turn_attribution={'turn_trigger':trigger},model_context_window=window),now)
            if choice:add('turn_context',dict(turn_id=u,root_turn_id=root or u,model=choice,effort=effort),now)
            for payload,metadata in tool_items:
                add('response_item',payload,now,metadata=metadata)
            for scope,item in compressions:
                add('event_msg',dict(type='item_completed',thread_id=t,turn_id=scope,item={'type':'ContextCompaction','id':item}),now)
            if updated_effort:add('turn_context',dict(turn_id=u,model=choice,effort=updated_effort),now)
            for idx,(rid,m) in enumerate(events):
                reason=15 if usage is None else usage[idx]
                add('token_usage_record',dict(thread_id=t,turn_id=u,model=m,usage={'input_tokens':40,'output_tokens':20,'reasoning_output_tokens':reason},response_id=rid),now+idx+1)
            if note:add('event_msg',dict(type='model_reroute',turn_id=u,from_model=choice,to_model=note),now+4)
            if state!='inProgress':add('event_msg',dict(type='task_complete',turn_id=u),now+7)
            end=file.tell() if state!='inProgress' else None
        self.h.execute("insert into thread_turns values(?,?,?,?,?,?,?,?,?,?,?)",(t,u,ordinal,root or u,state,now,None if not end else now+7,start,end,'user'+u,'msg'+u if end else None))
        self.h.commit()
        self.s.execute("update threads set updated_at=? where id=?",(now+8,t));self.s.commit()
    def finish(self,t,u,close=False):
        self.h.execute("update thread_turns set completed_at=?,status='completed',rollout_end_byte_offset=? where thread_id=? and turn_id=?",(time.time(),self.paths[t].stat().st_size,t,u));self.h.commit()
        if close:
            self.s.execute("update thread_spawn_edges set status='closed' where child_thread_id=?",(t,));self.s.commit()
    def frame(self,rid,m=A,**opts):
        row=obs.parse_line(raw_event(rid,m,**opts))
        if row:self.add(row)
    def add(self,row):
        with self.c:
            self.c.execute("insert or ignore into frames values(?,?,?,?,?,?)",row)
            self.c.execute("update health set frames=frames+1,last_seen=?,pulse=?,last_source=? where run=?",(row[2],row[2],row[3],row[0]))
    def reader(self,t='main'):
        x=reader.Reader(self.home,secrets.token_bytes(32),t);self.readers.append(x);return x
    def pre(self,t='main',u='turn',m=A,n=1,evname='PreModelRequest',**extra):
        ob=dict(session_id='main',thread_id=t,turn_id=u,model=m,hook_event_name=evname,attempt_number=n,request_id='x')
        guard.inspect({**ob,**extra})
def scan(base,value):
    return any(p.is_file() and value in p.read_bytes() for p in base.rglob('*'))
