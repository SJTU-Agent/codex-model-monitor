"""Read only existing Codex desktop state. No transports to any model provider."""
from pathlib import Path
from datetime import datetime
from collections import Counter,OrderedDict,defaultdict
import hashlib,sqlite3,json,time,re,os,threading,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from compat import database, TURN_COLUMNS
import behavior, evidence as ev, passive
COLUMNS=TURN_COLUMNS
SCHEDULED={'automation_heartbeat_scheduled','automation','heartbeat','memory','memory_consolidation'}
TOOL_PREFIXES=tuple(('"'+name+'"').encode() for name in ev.SAMPLE_TOOLS)
def raw_obj(line):
    try:return json.loads(line)
    except (ValueError,UnicodeError,RecursionError):return {}

MODEL=re.compile(r'[A-Za-z0-9_./:@+-]{1,128}')
def model(s):return ev.model(s)
def clock(s):
    try:return datetime.fromisoformat(s).timestamp()
    except (ValueError,TypeError):return 0
def clean(v,n=100):
    v=' '.join(str(v or '').split())
    v=re.sub(r'(?i)\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b','',v).strip(' /-')
    if re.fullmatch(r'(?i)(?:#|0x)?[a-f0-9]{6,}',v) or re.fullmatch(r'(?i)(?:#|0x)?(?=.*\d)[a-f0-9]{5}',v):return ''
    return v[:n]
def db(path):
    x=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.07,isolation_level=None,check_same_thread=False)
    x.execute('pragma query_only=on');x.execute('pragma cache_size=-1200')
    x.row_factory=sqlite3.Row;return x
def lines(f,start,end):
    f.seek(start)
    while f.tell()<end:
        at=f.tell()
        l=f.readline(min(65536,end-at))
        if not l or not l.endswith(b'\n'):
            while l and not l.endswith(b'\n') and f.tell()<end:
                l=f.readline(min(262144,end-f.tell()))
            if not l or not l.endswith(b'\n'):return
            yield f.tell(),None
            continue
        yield f.tell(),l
class Roll:
    def __init__(self,stat,start,key=None):
        self.inode=stat.st_ino;self.pos=self.start=start;self.events={};self.signals=set()
        self.key=key;self.tool_refs=Counter()
        self.window=None;self.compactions=set();self.efforts=set();self.contexts=set()
        self.before=None
        self.trigger='';self.root_id='';self.active='';self.context='';self.effort='';self.start_time=0;self.server={};self.lost=False
    def consume(self,path,stat,t,u,start,end):
        end=min(end or stat.st_size,stat.st_size)
        if self.inode!=stat.st_ino or self.pos>end or start!=self.start:self.__init__(stat,start,self.key)
        if self.pos>=end:self.lost=False;return
        # Skip large tool outputs and media. Keep only identifiers for sampled calls.
        bound=min(end,self.pos+16*1024*1024)
        with path.open('rb') as f:
            for pos,l in lines(f,self.pos,end):
                self.pos=pos
                if l:self._take(l,t,u)
                if pos>=bound:break
        self.lost=self.pos<end
    def _take(self,l,t,u):
        head=l[:180]
        if self.key and self.active==u and b'"response_item"' in head:
            if not any(name in l[:280] for name in TOOL_PREFIXES):return
            x=raw_obj(l)
            if not isinstance(x,dict) or x.get('type')!='response_item':return
            meta=x.get('metadata')
            if not (isinstance(meta,dict) and meta.get('client_authored') is False and
                    type(meta.get('sampled_through_sequence')) is int and not meta.get('retained_source')):return
            p=x.get('payload')
            if not isinstance(p,dict) or p.get('turn_id',u)!=u or p.get('thread_id',t)!=t:return
            tag=ev.tool_ref(self.key,p)
            if tag and (tag in self.tool_refs or len(self.tool_refs)<4096):self.tool_refs[tag]+=1
            return
        if b'"token_usage_record"' not in head and b'"turn_context"' not in head:
            if b'"event_msg"' not in head:return
            if not any(k in l[:300] for k in (b'"task_started"',b'"thread_settings_applied"',b'"model_reroute"',b'"model_rerouted"',b'"task_complete"',b'"turn_aborted"')):
                if b'"item_completed"' not in l[:300] or b'"ContextCompaction"' not in l[:1024]:return
        try:x=json.loads(l)
        except (ValueError,UnicodeError):return
        p=x.get('payload');kind=x.get('type')
        if not isinstance(p,dict) or p.get('thread_id',t)!=t:return
        if kind=='event_msg':
            name=p.get('type')
            if name=='task_started':
                self.active=p.get('turn_id','')
                if self.active==u:
                    info=p.get("turn_attribution") or {}
                    window=p.get('model_context_window')
                    if type(window) is int and 0<window<=1_000_000_000:self.window=window
                    self.trigger=model(info.get('turn_trigger'))
                    self.root_id=p.get('root_turn_id') or info.get('root_turn_id') or ''
            elif (name=='thread_settings_applied' and not self.context and self.active==u
                  and p.get('thread_id')==t and p.get('turn_id',u)==u):
                self.before=passive.applied_snapshot(p)
            elif name=='item_completed' and p.get('turn_id')==u:
                item=p.get('item')
                if isinstance(item,dict) and item.get('type')=='ContextCompaction':
                    item_id=item.get('id')
                    if isinstance(item_id,str) and 0<len(item_id)<=512:self.compactions.add(item_id)
            elif name in ('task_complete','turn_aborted'):self.active=''
            elif name in ('model_reroute','model_rerouted') and p.get('turn_id',self.active)==u:
                frm=model(p.get('from_model'));to=model(p.get('to_model'))
                if frm and to:self.signals.add((frm,to,'reroute'))
            return
        if p.get('turn_id')!=u:return
        if kind=='turn_context':
            self.active=u
            if model(p.get('effort')):self.efforts.add(p['effort'])
            if model(p.get('model')):self.contexts.add(p['model'])
            if not self.context:
                self.context=model(p.get("model"));self.effort=model(p.get("effort"))
            return
        if kind!='token_usage_record' or p.get('thread_id')!=t:return
        rid=p.get('response_id')
        if not isinstance(rid,str) or not rid or len(rid)>512:return
        # In-process deduplication only. Never emit raw response, thread or turn IDs.
        usage=p.get('usage') or {}
        if not isinstance(usage,dict):return
        row=dict(at=clock(x.get('timestamp')),client=model(p.get('model')),**passive.normalize_usage(usage))
        passive.put_event(self.events,rid,row)

def feature_pair(path,turn,meta,role,version,history=None,agent_path='',parent_path=''):
    """Use exact projection IDs. Never copy other messages or tool values to disk."""
    if turn['status']!='completed' or not meta or not meta.context or not turn['final_agent_item_id']:return
    end=turn['rollout_end_byte_offset'];start=turn['rollout_byte_offset']
    if end is None or start is None or start>=end or meta.trigger in SCHEDULED:return
    user=turn['first_user_item_id'];aid=turn['final_agent_item_id']
    if not aid or not history:return
    prompt=answer='';tool=False;compacted=False
    tid=turn['thread_id'];u=turn['turn_id']
    sql="""select item_id,item_type,case when item_id in (?,?) and item_type in ('userMessage','agentMessage')
                 and length(item_json)<130000 then item_json end
           from thread_items where thread_id=? and turn_id=? order by rollout_ordinal"""
    try:
        for iid,typ,item in history.execute(sql,(user,aid,tid,u)):
            if typ in ('commandExecution','imageView','webSearch','mcpToolCall','fileChange','collabAgentToolCall','customToolCall'):tool=True
            if typ=='contextCompaction':compacted=True
            if not item:continue
            ob=raw_obj(item)
            if ob.get("id")!=iid or ob.get("type")!=typ:continue
            if user and iid==user and typ=='userMessage':
                prompt=behavior.item_text(ob)
            if iid==aid and typ=='agentMessage' and ob.get("phase") in ("final_answer",None):
                a=ob.get("text")
                if isinstance(a,str):answer=a
    except (sqlite3.Error,TypeError,AttributeError,ValueError):return
    if not answer:return
    if not user and role=='child' and agent_path and parent_path:
        # Child instructions are directed messages in the original turn.
        # Require its own turn ID, recipient, and direct parent. Never take a
        # neighbouring user/chat message or a result from another child.
        with path.open('rb') as f:
            for _,l in lines(f,start,min(end,start+500000)):
                if not l or b'"agent_message"' not in l[:180]:continue
                x=raw_obj(l);p=x.get('payload') or {}
                if x.get('type')!='response_item' or p.get('type')!='agent_message':continue
                if p.get('author')!=parent_path or p.get('recipient')!=agent_path:continue
                if (p.get('internal_chat_message_metadata_passthrough') or {}).get('turn_id')!=u:continue
                prompt=behavior.item_text(p)
                break
    if not prompt:return
    return behavior.sample(prompt,answer,role,meta.context,meta.effort,version,tool,compacted)

def initial_meta(path,turn):
    if not path.is_file() or turn['rollout_byte_offset'] is None:return None
    start=turn['rollout_byte_offset'];stat=path.stat()
    m=Roll(stat,start)
    m.consume(path,stat,turn["thread_id"],turn["turn_id"],start,
              min(turn['rollout_end_byte_offset'] or stat.st_size,start+280_000))
    return m

def is_back(meta,source,role=''):
    return (role=='memory' or source in ('automation','guardian_review','realtime_voice','voice_chat') or
            (meta and (meta.trigger in SCHEDULED or meta.trigger.startswith("automation_"))))

def assemble(events,reports,key,selected,tid,seen,catalog,background=False,attempts=(),final_item=None,effort='',prior_ok=None,tool_refs=None,trace=None):
    # The hook's model is client-side only. A post hook can add an attempt
    # number; it never contributes a server model name.
    by_tag=defaultdict(list)
    for a in attempts:
        if a['receipt']:by_tag[a['receipt']].append(a)
    inputs={}
    for rid,old in events.items():
        row=dict(old)
        tag=ev.ref(key,'response',rid)
        refs=by_tag.get(tag,[])
        if background:row['background']=True
        if len(refs)>1:row['conflict']=True
        elif refs:
            a=refs[0]
            if a['conflict'] or (row.get('client') and a['client'] and a['client']!=row.get('client')):row['conflict']=True
            if a['kind']!='sampling':row['compaction']=True
            if a['status'] in ('failed','cancelled'):row['incomplete']=True
            row['attempt']=a['attempt']
        inputs[rid]=row
    out=ev.join_rows(reports,key,inputs,selected,tid,seen,prior_ok,trace)
    mid=ev.ref(key,'message',final_item)
    matching=[x for x in out if mid and mid in x.get('_outputs',())]
    if len(matching)==1 and not any(matching[0].get(k) for k in ('conflict','warmup','compaction','incomplete','background')):
        matching[0]['finalLinked']=True
    uncertain=any(x['kind']!='sampling' and not x['receipt'] for x in attempts)
    owners=Counter(tag for row in out for tag in row.get('_tools',()))
    for row in out:
        row.pop('_outputs',None)
        tools=row.pop('_tools',())
        if (tools and tool_refs and not any(row.get(k) for k in
              ('conflict','warmup','compaction','incomplete','background')) and
              all(owners[tag]==1 and tool_refs.get(tag)==1 for tag in tools)):
            row['toolLinked']=True
        if uncertain and not any(row.get(k) for k in ('attempt','finalLinked','toolLinked')) and not background:
            row['unclearPurpose']=True
        if any(row.get(k) for k in ('background','conflict','compaction','unclearPurpose','warmup')):
            for k in (*ev.PARAMETERS,'outputLimit','removedReasons','stopReason','parameterConflict'):
                row.pop(k,None)
        req=model(row.get('client'));report=model(row.get('report'))
        delta=ev.effort_delta(row,effort) if selected and req==selected else ''
        if delta:row['effortDelta']=delta
        if row.get('conflict') or row.get('incomplete') or row.get('warmup'):
            row.pop('report',None)
        row['different']=bool(req and report and req.lower()!=report.lower())
    def comparable(x):
        return (selected and x.get('_observer') and x.get('report')==x.get('client')==selected and
                not any(x.get(k) for k in ('background','incomplete','compaction','warmup','unclearPurpose',
                                            'conflict','parameterConflict')))
    for i,row in enumerate(out):
        baseline=row.pop('_cacheBase',None)
        if not comparable(row):
            row.pop('change',None)
            continue
        if baseline is not None and comparable(out[baseline]):
            if row.get('changedRaw'):row['change']=True
            else:row['cacheComparedTo']=baseline+1
        if i==0:continue
        prev=out[i-1]
        if not comparable(prev) or row['_observer']!=prev['_observer']:continue
        for field,flag in (('engine','engineChange'),('_config','configurationChanged')):
            if row.get(field) and prev.get(field) and row[field]!=prev[field]:row[flag]=True
        changes={k:prev[k] for k in ('reasoningContext','reasoningMode','reportedEffort','outputLimit')
                 if k in row and k in prev and row[k]!=prev[k]}
        if changes:row['changedFrom']=changes
    for row in out:
        row.pop('_observer',None)
        row.pop('_config',None)
        row['decision']=ev.verdict(selected,row,catalog)
    return out

def diagnostics(roll, rows, previous=None, parent=None, background=False):
    """Turn facts stay separate from model-tier verdicts. Never fill missing usage with zero."""
    if background or not roll or not roll.context or roll.lost:return {}
    effort=roll.effort if len(roll.efforts)==1 else ''
    scoped=[(i,x) for i,x in enumerate(rows,1) if not any(x.get(k) for k in
            ('background','compaction','warmup','unclearPurpose','conflict'))]
    usable=[x for _,x in scoped if not x.get('incomplete')]
    counts=[x['reason'] for x in usable if type(x.get('reason')) is int]
    mixed=[x for x in rows if x.get('unclearPurpose') and not any(x.get(k) for k in
           ('background','conflict','compaction','incomplete','warmup'))]
    out=dict(compactions=len(roll.compactions),window=roll.window,
             usageSamples=len(counts),samples=len(usable),reasoning=sum(counts) if counts else None,
             zeros=counts.count(0),effortSamples=sum(bool(x.get('reportedEffort')) for x in usable),
             lower=[i for i,x in scoped if x.get('effortDelta')=='lower'],
             other=[i for i,x in scoped if x.get('effortDelta') in ('higher','different')],
             limits=[i for i,x in scoped if x.get('stopReason')=='max_output_tokens'],
             filters=[i for i,x in scoped if x.get('stopReason')=='content_filter'],
             deadlines=[i for i,x in scoped if x.get('stopReason')=='reasoning_deadline_exceeded'],
             messages=[i for i,x in scoped if x.get('stopReason')=='max_messages'],
             steered=[i for i,x in scoped if x.get('stopReason')=='steered'],
             changed=[i for i,x in scoped if x.get('changedFrom') or x.get('cacheComparedTo')],
             removed=[i for i,x in scoped if x.get('removedReasons')],
             conflicts=[i for i,x in scoped if x.get('parameterConflict')])
    if mixed:
        observed=[x['reason'] for x in mixed if type(x.get('reason')) is int]
        out['unattributed']=dict(samples=len(mixed),usageSamples=len(observed),
                                 reasoning=sum(observed) if observed else None,zeros=observed.count(0))
    if len(roll.efforts)>1 or len(roll.contexts)>1:out['settingsChanged']=True
    if (parent and parent.effort and effort and parent.effort!=effort and
        len(parent.efforts)==1 and parent.context==roll.context):
        out['parentEffort']=parent.effort
    if (previous and roll.window and previous.window and previous.window!=roll.window and
        previous.context==roll.context and previous.effort==effort and effort and
        not out.get('settingsChanged') and len(previous.contexts)==len(previous.efforts)==1):
        out['previousWindow']=previous.window
    return out

def latest_view(requests,pending,client,chosen,descriptions,background,behavior_info):
    row=next((z for z in reversed(requests) if not z.get('warmup') and not z.get('compaction')),None)
    if pending or not row:
        row={'client':client,'background':background}
        row['decision']=ev.verdict(chosen,row,descriptions)
    decision=dict(row['decision'])
    if row.get('unclearPurpose') and not row.get('conflict'):
        return dict(model=chosen or '',report='',configured=False,**decision)
    if (not pending and not background and row.get("finalLinked") and behavior_info.get("state")=='warning' and
        decision['kind'] in ('unknown','same') and not row.get("incomplete")):
        decision.update(status='行为异常 · 降级未知',level='warn',kind='behavior',why=behavior_info['why'])
    return dict(model=row.get("client") or '',report=row.get("report") or '',**decision)
class Reader:
    def __init__(self,home,key,initial,local_only=False):
        self.local_only=local_only
        def optional(path):
            try:return db(path)
            except sqlite3.Error:return None
        self.home=home;self.s=db(database(home,'state'));self.h=db(database(home,'thread_history'))
        try:self.l=db(database(home,'logs'))
        except sqlite3.Error:self.l=None
        self.g=None if local_only else optional(home/'model-guard/monitor.sqlite')
        self.initial=initial;self.key=key;self.lock=threading.Lock();self.cache=OrderedDict()
        self.names={};self.edges={};self.nextmeta=0;self.timing={};self.closed=set();self.byref={};self.private={};self.kids=defaultdict(list)
        self.dirty=False;self.live={}
        self.base=home/'model-guard';self.reports=None;self.check_channel=0;self.has_attempts=False
        try:self.join=key[:32] if local_only else ev.join_key(self.base)
        except OSError:self.join=None
        self.profiles=behavior.Profiles(self.base)
        self.catalog=ev.catalog(home);self.processed=OrderedDict();self.headers=OrderedDict()
        self.hidden=passive.hidden_models(home)
        self.segments=OrderedDict();self.parts={};self.segment_time=0
        self.known=OrderedDict();self.knownAt={};self.versions={};self.summary={};self.catalogAt=time.time()
    def ref(self,i):return hashlib.blake2s(i.encode(),key=self.key[:32],digest_size=10).hexdigest() if i else ''
    def rows(self,conn,sql,args=()):
        if conn is None:return []
        try:return conn.execute(sql,args).fetchall()
        except sqlite3.Error:self.dirty=True;return []
    def metadata(self,now,force=False):
        if now<self.nextmeta and not force:return
        self.nextmeta=now+0.95
        rs=self.rows(self.s,"""select id,substr(name,1,160) AS name,substr(title,1,116) AS title,agent_nickname,agent_role,agent_path,
        thread_source,rollout_path,created_at,updated_at,model,reasoning_effort,cli_version from threads
        where archived=0 and (thread_source is not null or agent_nickname is not null or id=?) order by updated_at desc""",(self.initial,))
        if not rs:
            self.names={};self.byref={};return
        self.names={x['id']:dict(x) for x in rs}
        if now-self.catalogAt>900:
            self.catalog=ev.catalog(self.home);self.hidden=passive.hidden_models(self.home);self.catalogAt=now
        self.closed=set(k['child_thread_id'] for k in self.rows(self.s,"select child_thread_id from thread_spawn_edges where status='closed'"))
        self.edges={x['child_thread_id']:x['parent_thread_id'] for x in self.rows(self.s,'select * from thread_spawn_edges') if x['parent_thread_id'] in self.names and x['child_thread_id'] in self.names}
        self.byref={self.ref(t):t for t in self.names}
        self.private={ev.ref(self.join,'thread',t):t for t in self.names} if self.join else {}
        self.kids=defaultdict(list)
        for t,p in self.edges.items():self.kids[p].append(t)
        for k in self.kids:self.kids[k].sort(key=lambda t:self.names[t]['created_at'],reverse=True)
    def name(self,t):
        x=self.names[t];src=x['thread_source'];nick=clean(x['agent_nickname'],42)
        path=clean((x['agent_path'] or '').split('/')[-1],62)
        if src=='subagent' or t in self.edges:
            return clean(x['name']) or nick or path or clean(x['agent_role']) or '子代理'
        title=clean(x['name']) or clean(x['title'],80)
        if title and not title.startswith(('<','# AGENTS','[{"')):return title
        return '未命名对话 · '+datetime.fromtimestamp(x['created_at']).strftime('%m/%d %H:%M')
    def root(self,t):
        seen=set()
        while t in self.edges and t not in seen:seen.add(t);t=self.edges[t]
        return t
    def group(self,r):
        a=[r];seen={r}
        for t in a:
            for k in self.kids.get(t,[]):
                if k not in seen:a.append(k);seen.add(k)
        return a
    def roll(self,t,turn):
        p=self.segment(t,turn)
        if not p:return None
        u=turn['turn_id'];key=(t,u)
        try:
            stat=p.stat();start=turn['rollout_byte_offset']
            if not isinstance(start,int) or start<0:return None
            r=self.cache.pop(key,None) or Roll(stat,start,self.join)
            r.consume(p,stat,t,u,start,turn['rollout_end_byte_offset'])
            self.cache[key]=r
            while len(self.cache)>65:self.cache.popitem(last=False)
            return r
        except OSError:return None
    def log_batch(self,sql,bindings):
        # Limit the peak size of a single poll even for token-rich traces.
        if self.l is None:return [],False
        rows=[];size=0
        try:
            cursor=self.l.execute(sql,bindings)
            try:
                for row in cursor:
                    rows.append(row);size+=len(row['tag'] or '')
                    if size>8*1024*1024 or len(rows)>=512:return rows,True
            finally:cursor.close()
        except sqlite3.Error:self.dirty=True
        return rows,False
    def logs(self,t,turn):
        u=turn['turn_id'];key=(t,u)
        v=self.timing.setdefault(key,dict(cursor=0,starts=[],signals=set(),transport='',client='',
                                          trace={},steps=Counter(),malformed=0))
        if len(self.timing)>180:self.timing.pop(next(iter(self.timing)))
        if v.get('done'):return v
        start=max(0,(turn['started_at'] or 0)-1);end=(turn['completed_at'] or time.time())+2
        rows,v['partial']=self.log_batch("""select id,ts+ts_nanos/1000000000.0 as instant,target,
          case when target in ('tungstenite::protocol','codex_api::sse::responses')
            then feedback_log_body else substr(feedback_log_body,1,4800) end as tag
          from logs where thread_id=? and ts>=? and ts<=? and id>? and
          (((target='feedback_tags' and instr(feedback_log_body,'endpoint="/responses"')>0 and instr(feedback_log_body,'websocket.warmup=true')=0)
           or (target='codex_core::session' and instr(feedback_log_body,'server reported model ')>0)
           or (target='codex_core::stream_events_utils' and instr(feedback_log_body,'codex.request.reasoning_effort=')>0))
            and instr(feedback_log_body,?)>0
           or (target in ('tungstenite::protocol','codex_api::sse::responses') and length(feedback_log_body)<=2000000
              and (instr(feedback_log_body,'Received message ')>0 or instr(feedback_log_body,'SSE event: ')>0)
              and (instr(feedback_log_body,'response.completed')>0 or instr(feedback_log_body,'response.created')>0
                or instr(feedback_log_body,'response.in_progress')>0 or instr(feedback_log_body,'response.failed')>0
                or instr(feedback_log_body,'response.incomplete')>0)))
           order by id limit 512""",(t,start,end,v['cursor'],u))
        for row in rows:
            v['cursor']=row['id'];s=row['tag'] or ''
            if row['target']=='codex_core::stream_events_utils':
                step=passive.step_effort(s,t,u)
                if step:v['steps'][step]+=1
                continue
            if row['target'] in ('tungstenite::protocol','codex_api::sse::responses'):
                try:passive.observe_record(v['trace'],s,row['target'],row['instant'],self.join,t,u)
                except (ValueError,AttributeError,TypeError,RecursionError,KeyError):v['malformed']+=1
                continue
            turns=set(re.findall(r'(?<![\w.])(?:turn_id|turn\.id)="?([A-Za-z0-9_-]+)',s))
            if turns!={u}:continue
            if row['target']=='feedback_tags':
                m=set(re.findall(r'(?<![\w.])model="?([A-Za-z0-9_./:@+-]+)',s))
                v['client']=model(next(iter(m))) if len(m)==1 else ''
                v['transport']='WebSocket' if 'responses_websocket' in s else ('HTTP' if 'http' in s.lower() else '')
                v['starts'].append(dict(at=row['instant'],client=v['client'],transport=v['transport']))
            else:
                match=re.search(r'server reported model ([\w./:+@-]+) (?:while requested model was ([\w./:+@-]+)|\(matches requested model\))\s*$',s)
                if match and model(match[1]):v['signals'].add((model(match[2]) or model(match[1]),model(match[1]),'log'))
        if turn['completed_at'] and time.time()-turn['completed_at']>8 and not self.dirty and not v['partial']:v['done']=True
        return v

    def channel(self,now):
        if now>=self.check_channel:
            self.check_channel=now+2
            try:
                if not self.local_only and not self.g:
                    try:self.g=db(self.base/'monitor.sqlite')
                    except sqlite3.Error:pass
                if not self.l:
                    try:self.l=db(database(self.home,'logs'))
                    except sqlite3.Error:pass
                self.has_attempts=bool(self.g and "attempts_v2" in ev.tables(self.g))
                f=self.base/'reports-v2.sqlite'
                if not self.local_only and self.reports is None and f.is_file() and not f.is_symlink() and self.join:
                    c=db(f)
                    if {"frames","health"}<=ev.tables(c):self.reports=c
                    else:c.close()
            except sqlite3.Error:pass
        if self.reports is not None:
            try:
                r=self.reports.execute('select * from health order by start desc limit 1').fetchone()
                if r and 0<=now-r['pulse']<10:
                    return dict(online=True,received=bool(r['frames']),drops=r['drops'],transport=r['last_source'],since=r['start'])
            except sqlite3.Error:
                self.reports.close();self.reports=None;return dict(online=False,dirty=True)
        return dict(online=False)
    def path(self,t):
        f=Path(self.names[t]['rollout_path'] or '').resolve()
        if f.suffix=='.jsonl' and f.is_relative_to((self.home/'sessions').resolve()):return f
    def segment(self,t,z):
        """A thread can span session segments. Select only a direct, exact
        turn-start marker at the projected byte offset. Never infer by date.
        """
        current=self.path(t);u=z['turn_id'];start=z['rollout_byte_offset']
        if not current or not isinstance(start,int) or start<0:return
        anchor=(t,u,start,z['rollout_ordinal'])
        if anchor in self.segments:
            p=self.segments[anchor]
            try:
                if p.is_file() and p.stat().st_size>start:return p
            except OSError:pass
            self.segments.pop(anchor,None)
        def matches(p,extra=False):
            try:
                if p.is_symlink() or not p.is_file() or p.stat().st_size<=start:return False
                with p.open('rb') as f:
                    if extra:
                        m=raw_obj(f.readline(4_000_000))
                        if m.get('type')!='session_meta' or m['payload']['id']!=t:return False
                    f.seek(start);entry=raw_obj(f.readline(65536))
                if entry.get('ordinal',z['rollout_ordinal'])!=z['rollout_ordinal']:return False
                p=entry.get('payload') or {}
                return (entry.get('type')=='event_msg' and p.get('type')=='task_started'
                        and p.get('thread_id',t)==t and p.get('turn_id')==u)
            except (OSError,ValueError,TypeError,AttributeError,KeyError):return False
        if matches(current):found=current
        else:
            now=time.monotonic()
            if now>=self.segment_time:
                self.segment_time=now+30
                self.parts=defaultdict(list)
                folder=(self.home/'sessions').resolve()
                for p in folder.glob('????/??/??/rollout-*.jsonl'):
                    if p.is_symlink():continue
                    m=re.search(r'([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})(?:_[a-f0-9-]+)?\.jsonl$',p.name)
                    if m and m[1] in self.names and p.resolve().is_relative_to(folder):
                        self.parts[m[1]].append(p)
            valid=[p for p in self.parts.get(t,()) if p!=current and matches(p,True)]
            if len(valid)!=1:return
            found=valid[0]
        self.segments[anchor]=found
        if len(self.segments)>500:self.segments.popitem(last=False)
        return found

    def info(self,t,z):
        k=(t,z['turn_id'])
        cached=self.cache.get(k) or self.headers.get(k)
        if cached and cached.context:return cached
        f=self.segment(t,z)
        try:
            if f:
                m=initial_meta(f,z)
                if m and m.context:self.headers[k]=m
                if len(self.headers)>200:self.headers.popitem(last=False)
                return m
        except (OSError,ValueError):return None
    def baseline(self,t,z,m):
        root=self.root(t)
        if root==t:
            if self.names[t]['thread_source']=='subagent':return '',None
            return (m.context if m else ''),None
        if m and m.root_id and z['root_turn_id'] and m.root_id!=z['root_turn_id']:return '',None
        u=z['root_turn_id'] or (m.root_id if m else '')
        if not u:return '',None
        r=self.rows(self.h,'select '+COLUMNS+' from thread_turns where thread_id=? and turn_id=?',(root,u))
        if len(r)!=1:return '',None
        ancestor=self.info(root,r[0])
        return (ancestor.context if ancestor else ''),r[0]
    def prior_ok(self,entry,tag):
        # A response tag is necessary but not sufficient. Late attempt
        # receipts can reveal that a prior turn's event was a compaction.
        t,expected,client,at,u,eligible=entry
        if not eligible:return False
        if not self.has_attempts:return True
        records=self.rows(self.g,
            "select client,kind,status,receipt,conflict from attempts_v2 where tid=? and turn=?",
            (ev.ref(self.join,'thread',t),ev.ref(self.join,'turn',u)))
        if self.dirty:return False
        linked=[a for a in records if a['receipt']==tag]
        if not linked:return not any(a['kind']!='sampling' and not a['receipt'] for a in records)
        return (len(linked)==1 and not linked[0]['conflict'] and linked[0]['kind']=='sampling'
                and linked[0]['client']==client and linked[0]['status']=='completed')
    def remember(self,t,turn,m,expected,background):
        if not self.join or not m or not m.events:return
        epoch=(t,turn['turn_id'])
        eligible=(turn['status']=='completed' and not background and not m.lost and
                  len(m.contexts)==1 and m.context==expected)
        stamp=(len(m.events),id(m),expected,background,eligible)
        if self.knownAt.get(epoch)==stamp:return
        for rid,data in m.events.items():
            tag=ev.ref(self.join,'response',rid)
            previous=self.known.get(tag,())
            entry=(t,expected,data['client'],data['at'],turn['turn_id'],eligible)
            if previous is None or (previous and (previous[0]!=t or previous[4]!=turn['turn_id'] or previous[2]!=data['client'])):
                self.known[tag]=None
            elif data.get('conflict'):self.known[tag]=None
            else:self.known[tag]=entry
        self.knownAt[epoch]=stamp
        while len(self.known)>12000:self.known.popitem(last=False)
        if len(self.knownAt)>600:self.knownAt.clear()
    def get_pair(self,t,turn):
        f=self.segment(t,turn)
        if not f or self.names[t]['thread_source']=='subagent' and t not in self.edges:return
        parent=self.edges.get(t);n=self.names[t]
        p=self.names.get(parent,{})
        parent_path=p.get('agent_path') or ('/root' if parent and parent not in self.edges and p.get('thread_source')=='user' else '')
        m=self.info(t,turn)
        if not m or is_back(m,n['thread_source']):return
        expected,_=self.baseline(t,turn,m)
        if not expected or expected!=m.context:return
        return feature_pair(f,turn,m,'child' if parent else 'main',n['cli_version'],self.h,n.get('agent_path'),parent_path)
    def branch_behavior(self,t,history,pos,background):
        z=history[pos]
        if background:return dict(state='excluded',label='后台任务',why='后台功能与对话分开。')
        if z['status']=='inProgress':return dict(state='pending',label='待最终回答',why='生成结束后才可分析本轮文字。')
        if z['status']!='completed':return dict(state='incomplete',label='未完成',why='中断或失败的回答不参与分析。')
        pairs=[]
        for turn in reversed(history[pos:pos+3]):
            k=(t,turn['turn_id'])
            if k not in self.processed:
                f=self.path(t);pair=None
                if f and turn['status']=='completed' and turn['final_agent_item_id']:
                    try:
                        pair=self.get_pair(t,turn)
                    except (OSError,TypeError,IndexError,ValueError,AttributeError):pass
                if turn["status"]!='inProgress' and turn["completed_at"] and time.time()-turn["completed_at"]>2:
                    self.processed[k]=pair
                if len(self.processed)>180:self.processed.popitem(last=False)
            else:pair=self.processed[k]
            pairs.append(pair)
        val=self.profiles.judge(pairs,z['started_at'],ev.ref(self.join,'root',self.root(t)))
        if pairs and pairs[-1] and val.get('state')=='insufficient':
            streak=0
            for p in reversed(pairs):
                if not p or p[0]!=pairs[-1][0]:break
                streak+=1
            val.update(eligible=True,comparable=streak)
            val['why']='已在本机提取本轮特征。最近最多三轮中有 '+str(streak)+' 份连续可比回答，缺少独立校准参照，不能据此判断引擎。'
        return val
    def changes(self,t,z,roll,prev,older,ancestor):
        state=roll.before if roll else None
        if state is None and prev is not None and older:
            a=self.segment(t,z)
            if a and a==self.segment(t,prev):
                state=passive.before_turn(a,prev['rollout_end_byte_offset'],z['rollout_byte_offset'],t)
        return (passive.scan_turn(roll,older,state,self.hidden)
                +passive.branch_differences(roll,ancestor))

    def recent_changes(self,which):
        """Bounded, on-demand settings review. No unscoped full-transcript scan."""
        with self.lock:
            self.dirty=False
            self.metadata(time.time(),force=True)
            if not which or which not in self.byref:return {'problem':'对话不可用'}
            root=self.root(self.byref[which])
            branches=self.group(root)
            result=dict(root=self.ref(root),main=0,children=0,paired=0,skipped=0,
                        limited=len(branches)>25,findings=[])
            limit=128
            for t in branches[:25]:
                count=min(limit,64)
                if count<=0:
                    result['limited']=True
                    break
                hist=self.rows(self.h,'select '+COLUMNS+' from thread_turns where thread_id=? order by rollout_ordinal desc limit ?',
                               (t,count+1))
                if len(hist)>count:result['limited']=True
                for i,z in enumerate(hist[:count]):
                    limit-=1
                    m=self.info(t,z)
                    if not m or not m.context or is_back(m,self.names[t]['thread_source']):
                        result['skipped']+=1
                        continue
                    branch=t!=root
                    result['children' if branch else 'main']+=1
                    parent=None
                    if branch:
                        _,parent_turn=self.baseline(t,z,m)
                        if parent_turn:
                            parent=self.info(root,parent_turn)
                            if is_back(parent,self.names[root]['thread_source']):parent=None
                        if parent and parent.context:result['paired']+=1
                    prev=hist[i+1] if i+1<len(hist) else None
                    older=self.info(t,prev) if prev is not None else None
                    if older and is_back(older,self.names[t]['thread_source']):older=None
                    changes=self.changes(t,z,m,prev,older,parent)
                    if not changes:continue
                    result['findings'].append(dict(thread=self.ref(t),turn=self.ref(z['turn_id']),
                        branch=branch,name=self.name(t) if branch else '主对话',
                        start=z['started_at'],changes=changes))
            result['findings'].sort(key=lambda item:item['start'],reverse=True)
            if self.dirty:result['limited']=True
            return result
    def turn_data(self,t,history,pos,hook,now):
        z=history[pos];u=z['turn_id']
        r=self.roll(t,z);v=self.logs(t,z)
        role=hook['role'] if hook else ''
        bg=bool(is_back(r,self.names[t]['thread_source'],role))
        expected,parent=self.baseline(t,z,r)
        if bg:expected=''
        attempts=self.rows(self.g,'''select request,attempt,kind,client,began,ended,status,receipt,conflict
             from attempts_v2 where tid=? and turn=? order by coalesce(began,ended),attempt''',(ev.ref(self.join,'thread',t),ev.ref(self.join,'turn',u))) if self.has_attempts else []
        self.remember(t,z,r,expected,bg)
        events=r.events if r else {}
        stable_effort=r.effort if (r and not r.lost and r.context==expected and
                                   len(r.efforts)==len(r.contexts)==1) else ''
        final_item=z['final_agent_item_id'] if z['status']=='completed' else None
        try:
            if self.reports is not None and self.join and pos+1<len(history) and events:
                # Seed at most one exact previous turn on a cold start. Older
                # comparisons require exact records already seen by this reader.
                older=history[pos+1]
                if (t,older['turn_id']) not in self.knownAt:
                    old=self.roll(t,older);a,_=self.baseline(t,older,old)
                    self.remember(t,older,old,a,is_back(old,self.names[t]['thread_source']))
            item_refs=r.tool_refs if r and not r.lost else None
            reqs=assemble(events,self.reports,self.join,expected,t,self.known,self.catalog,bg,attempts,final_item,
                          stable_effort,self.prior_ok,item_refs,None if v.get('partial') else v['trace'])
        except (sqlite3.Error,ValueError,KeyError,TypeError):
            self.dirty=True
            reqs=assemble(events,None,self.join,expected,t,self.known,self.catalog,bg,attempts,final_item)
        signals=set(v['signals']) | (r.signals if r else set())
        notes=set()
        for frm,to,k in signals:
            if frm.lower()!=to.lower():notes.add('仅本轮可核实改派 '+frm+' → '+to+'，无单条响应编号。')
            else:notes.add('轮次级日志曾回报 '+to+'，不能对应到某条请求。')
        if bg:notes.add('这是后台任务，未把它当作主对话改派。')
        if not expected and not bg:notes.add('没有取得该主轮的设置，无法核对用户选择。')
        if r and r.lost:notes.add('本机记录还在读取中。')
        # The outgoing hook and dispatch logs only indicate that a request is
        # pending. Never copy a completion or an engine from the previous one.
        seen=max((x['at'] for x in reqs),default=0)
        started=v['starts'][-1]['at'] if v['starts'] else 0
        hooktime=hook['moment'] if hook and hook['phase']=='request' else 0
        active=z['status']=='inProgress' and not z['completed_at'] and t not in self.closed
        latest_start=max(hooktime,started)
        # Time only *invalidates* an earlier result. It never attaches a
        # receipt. Even a failed last attempt must mask the last success.
        unpaired=latest_start if latest_start>0 and latest_start>=seen else 0
        pending=unpaired if active else 0
        current=model(hook['model']) if hook and hooktime>=started else v['client']
        own=r.context if r else ''
        request=(current or own) if unpaired else ((reqs[-1]['client'] if reqs else '') or current or own)
        pred=self.branch_behavior(t,history,pos,bg)
        latest=latest_view(reqs,unpaired,request,expected,self.catalog,bg,pred)
        if unpaired and not pending:
            notes.add('末次发送未见对应的完成记录，已清除上次回报名。')
            if z['status'] in ('failed','interrupted','cancelled'):
                latest=dict(model=request,report='',**ev.verdict(expected,{'client':request,'incomplete':True}))
        if reqs and not latest.get('report') and not unpaired and latest['status']=='未回报' and z['status'] in ('interrupted','failed','cancelled'):
            notes.add('本轮未正常结束。')
        if not reqs and not current and own:latest['configured']=True
        if (r and r.lost) or self.dirty:
            latest=dict(model=current or own,report='',**ev.verdict(expected,{'client':current or own}))
            latest.update(status='等待读取',kind='unknown',level='unknown')
        if not self.l:notes.add('发送日志暂不可用，仅按可核实记录显示。')
        if not self.local_only and not self.g:notes.add('暂时读不到钩子记录。')
        if hook and hook['phase']=='ready' and not reqs and not started:latest['configured']=True
        reports=sorted({x['report'] for x in reqs if x.get('report') and not x.get('conflict') and not x.get('compaction')})
        engines=sorted({x['engine'] for x in reqs if x.get('engine')})
        valid=[x for x in reqs if not (x.get('incomplete') or x.get('warmup') or x.get('compaction'))]
        uncertain=sum(bool(x.get('unclearPurpose')) for x in valid)
        valid=[x for x in valid if not x.get('unclearPurpose')]
        if uncertain:notes.add('有 '+str(uncertain)+' 条记录无法排除压缩用途，未计入主答。')
        linked=sum(bool(x.get('report')) for x in valid)
        if any(x.get('decision',{}).get('kind')=='downgrade' for x in reqs[:-1]) or pending and any(x.get('decision',{}).get('kind')=='downgrade' for x in reqs):
            notes.add('本轮较早的请求有降级记录，详见对应行。')
        if any(x.get('conflict') for x in reqs):notes.add('某条记录存在冲突，详见对应行。')
        if any(x.get("changedRaw") and not x.get("change") for x in valid):notes.add('有模型变化信号，但比较对象未核实。')
        if any(x.get('mismatch') for x in valid):notes.add('有推理项不兼容，不能单凭此项确认降级。')
        prior=None
        if pos+1<len(history) and history[pos+1]['status']=='completed':
            prev=history[pos+1]
            if (prev['started_at'] and z['started_at'] and prev['started_at']<z['started_at']
                and prev['completed_at'] and prev['completed_at']<=z['started_at']):
                prior=self.info(t,prev)
                if is_back(prior,self.names[t]['thread_source']):prior=None
        ancestor=self.info(self.root(t),parent) if parent is not None else None
        facts=diagnostics(r,reqs,prior,ancestor,bg) if not self.dirty else {}
        changes=self.changes(t,z,r,history[pos+1] if prior else None,prior,ancestor) if r and not bg else []
        checks=passive.assess(reqs,r,changes,v,signals,expected,attempts,bg,self.dirty or (r and r.lost))
        if checks['state']=='branch':latest['branchDifference']=True
        return dict(turn=self.ref(u),client=own or request,expected=expected,effort=(r.effort if r else ''),
            diagnostics=facts,checks=checks,rootEffort=(ancestor.effort if ancestor else ''),
            background=bg,trigger=r.trigger if r else '',behavior=pred,latest=latest,reports=reports,
            finalRow=next((i+1 for i,q in enumerate(reqs) if q.get('finalLinked')),None),
            engines=engines,notes=sorted(notes),coverage=dict(linked=linked,total=len(valid),
                conflicts=sum(bool(x.get('conflict')) for x in reqs)),
            transport=v['transport'],dispatches=len(v['starts']),sends=v['starts'],
            attempts=[dict(n=a['attempt'],kind=a['kind'],at=a['began'] or a['ended'],status=a['status'],client=a['client']) for a in attempts],
            pending=pending,pendingModel=request if pending else '',requests=reqs,
            rootKey=self.ref(parent['turn_id']) if parent else '',loading=bool(r and r.lost),noRecord=r is None)
    def snapshot(self,which='',roundkey='',auto=False,compact=False):
        with self.lock:return self._snapshot(which,roundkey,auto,compact)
    def _snapshot(self,which,roundkey,auto,compact):
        now=time.time();self.dirty=False
        self.metadata(now)
        if not self.names:return {'problem':'暂时读不到桌面对话，请稍后重试'}
        health=self.channel(now)
        recent=self.rows(self.g,"""select tid,turn,model,role,phase,moment,reported from turns
            where moment>? and run='' order by moment desc limit 500""",(now-259200,))
        hooks={};last={};jobs=[]
        for row in recent:
            t=self.private.get(row['tid'],row['tid'])
            if row['role']=='memory':
                jobs.append(dict(at=row['moment'],model=model(row['model']),label='记忆任务'))
                continue
            if t not in self.names:continue
            hooks[t,row['turn']]=row
            if self.names[t]['thread_source'] in ('automation','guardian_review','voice_chat','realtime_voice'):
                jobs.append(dict(at=row['moment'],model=model(row['model']),label='其他后台任务'))
            else:last.setdefault(t,row)
        if which and which not in self.byref:return {'problem':'对话不可用或已归档，未切换到其他对话。'}
        selected=self.byref.get(which) or (self.initial if self.initial in self.names else next(iter(self.names)))
        if auto and last:selected=self.root(next(iter(last)))
        current=self.root(selected)
        def touch(t):return max(self.names[t]['updated_at'],last[t]['moment'] if t in last else 0)
        pool={current}
        if not compact:
            pool|={self.root(t) for t in last}
            for t,x in self.names.items():
                if x['updated_at']<now-7*86400:break
                if x['thread_source'] in ('user','agent_created_thread') or t in self.edges:
                    pool.add(self.root(t))
            pool={v for v in pool if v==current or self.names[v]['thread_source'] in ('user','agent_created_thread')}
        group=self.group(current)
        history={};details={}
        # Keep the badge work bounded to the visible root and actively running children.
        def hist(t,allrows=False):
            if t not in history:
                limit='' if allrows or t==current or not compact else ' limit 5'
                history[t]=self.rows(self.h,'select '+COLUMNS+' from thread_turns where thread_id=? order by rollout_ordinal desc'+limit,(t,))
            return history[t]
        def is_live(t,z):
            return bool(z and z['status']=='inProgress' and not z['completed_at'] and t not in self.closed and
                        max(z['started_at'],touch(t))>now-21600)
        def detail(t,i=0):
            if (t,i) not in details:
                a=hist(t)
                u=a[i]['turn_id']
                h=hooks.get((t,ev.ref(self.join,'turn',u))) or hooks.get((t,u))
                details[t,i]=self.turn_data(t,a,i,h,now)
            return details[t,i]
        def visible_pos(t):
            # Tasks scheduled within a user thread must not replace its user turn.
            a=hist(t)
            for i,z in enumerate(a[:24]):
                m=self.info(t,z)
                if not is_back(m,self.names[t]['thread_source']):return i
                if i==0 and m and not compact:
                    jobs.append(dict(at=z['started_at'],model=m.context,label='定时或后台任务'))
            return 0
        hist(selected,True)
        nodes=[]
        def node(t):
            p=self.edges.get(t,'');a=hist(t);z=a[0] if a else None
            active=is_live(t,z);n=self.names[t]
            item=dict(id=self.ref(t),parent=self.ref(p),name=self.name(t),task=clean((n['agent_path'] or '').split('/')[-1],62) if p else '',
                      active=active,at=touch(t),turns=len(a),model='',report='',status='无记录',level='unknown',kind='unknown')
            if a and (active or t==selected or t==current or not compact):
                i=visible_pos(t)
                cache=self.summary.get(t)
                stamp=(a[i]['turn_id'],a[i]['status'],touch(t),self.revision)
                if t==selected or t==current or active or not cache or cache[0]!=stamp:
                    data=detail(t,i)
                    latest=data['latest']
                    if not self.dirty and not data['loading']:
                        self.summary[t]=(stamp,latest)
                else:latest=cache[1]
                item.update(latest)
                if i or (t,i) in details and details[t,i]['background']:item['active']=False
            return item
        self.revision=0
        if self.reports:
            try:self.revision=self.reports.execute('pragma data_version').fetchone()[0]
            except sqlite3.Error:pass
        included=[]
        for t in group:
            if compact and t not in (selected,current):
                if t in self.closed:continue
                a=hist(t)
                if not a or not is_live(t,a[0]):continue
            included.append(t)
        # Register the complete set of visible branches *before* classifying
        # either side of any duplicate response ID. A collision invalidates both.
        if self.join and (self.reports or self.l) and len(included)>1:
            for t in included:
                a=hist(t)
                if not a:continue
                z=a[visible_pos(t)]
                m=self.roll(t,z)
                expected,_=self.baseline(t,z,m)
                self.remember(t,z,m,expected,is_back(m,self.names[t]['thread_source']))
        for t in included:nodes.append(node(t))
        roots=[]
        for r in sorted(pool,key=touch,reverse=True):
            children=self.group(r)
            if r==current:main=nodes[0]
            elif r in last and touch(r)>now-1800:main=node(r)
            else:main={}
            roots.append(dict(id=self.ref(r),name=self.name(r),at=max(map(touch,children)),
                   children=len(children)-1,active=any(x["active"] for x in nodes) if r==current else main.get('active',False),
                   model=main.get('model',''),report=main.get('report',''),status=main.get('status','按需读取')))
        roots.sort(key=lambda x:x["at"],reverse=True)
        out=dict(at=now,active=self.ref(selected),root=self.ref(current),nodes=nodes,roots=roots,channel=health,
                 unavailable=self.dirty,revision='r2',jobs=sorted(jobs,key=lambda x:x['at'],reverse=True)[:30])
        a=hist(selected)
        if not a:return {**out,'turns':[]}
        index=next((i for i,z in enumerate(a) if self.ref(z['turn_id'])==roundkey),None)
        if roundkey and index is None:return {'problem':'所选轮次已不可读，未借用其他轮次。'}
        if index is None:index=visible_pos(selected)
        z=detail(selected,index)
        out['turns']=[dict(id=self.ref(t['turn_id']),num=len(a)-i,state=t['status'],start=t['started_at'],end=t['completed_at']) for i,t in enumerate(a)]
        out.update(z)
        if not compact and self.has_attempts:
            for job in self.rows(self.g,"select kind,client,coalesce(began,ended) as at from attempts_v2 where tid=? and kind<>'sampling' order by at desc limit 16",(ev.ref(self.join,'thread',selected),)):
                out['jobs'].append(dict(label='上下文压缩',model=model(job['client']),at=job['at']))
        out['rootTurn']=next((len(hist(current))-i for i,t in enumerate(hist(current)) if self.ref(t['turn_id'])==z['rootKey']),None)
        out['unavailable']=self.dirty
        return out
