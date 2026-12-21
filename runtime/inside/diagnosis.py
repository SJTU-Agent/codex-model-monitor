"""On-demand local health check. Exact, current-run receipts only. No model calls."""
from collections import Counter,defaultdict
from pathlib import Path
import secrets,sqlite3,time,math
from reader import Reader,COLUMNS,is_back,assemble,ev
def icon_state(home):
    # Only look up the launch environment on demand, never on each label refresh.
    # No changes to launch settings, app state or user data.
    if home!=Path.home()/'.codex':return ''
    import os,subprocess,plistlib
    base=home/'model-guard'
    exe=base/'auto/codex'
    if not exe.is_file():return ''
    try:
        if (base/'auto/disabled').exists() or (base/'diagnostics.off').exists():return 'disabled'
        with open('/Applications/ChatGPT.app/Contents/Info.plist','rb') as f:meta=plistlib.load(f)
        if meta.get('CFBundleVersion')!='46709' or meta.get('CFBundleIdentifier')!='com.openai.codex':return 'version'
        if not os.access(exe,os.X_OK):return 'unavailable'
        p=subprocess.run(['/bin/launchctl','getenv','CODEX_CLI_PATH'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,timeout=.45,text=True)
        if p.returncode:return 'unavailable'
        if not p.stdout.strip():return 'unset'
        return 'armed' if p.stdout.strip()==str(exe) else 'other'
    except Exception:return 'unavailable'
def summary(home,now=None):
    r=Reader(home,secrets.token_bytes(32),'')
    try:
        ret=collect(r,now or time.time())
        if not ret.get('online'):
            state=icon_state(home)
            if state:ret['icon']=state
        return ret
    finally:
        for c in (r.g,r.s,r.h,r.l,r.reports):
            if c:c.close()
def collect(r,now):
    h=r.channel(now)
    if not h['online'] or not r.reports or not r.join:return dict(online=False)
    db=r.reports
    active=db.execute('select * from health order by start desc limit 1').fetchone()
    if not active or not 0<=now-active['pulse']<10:return dict(online=False)
    start=max(active['start'],now-21600)
    # Snapshot a completed upper bound. No retroactive filling from older boots.
    run=active['run']
    confirmed=set()
    for x in db.execute('select distinct ref from frames where run=? and moment>=? and moment<=? and phase=?',
                 (run,start,now,'response.completed')):
        confirmed.add(x['ref'])
    result=dict(online=True,received=bool(active['frames']),start=start,at=now,frames=active['frames'],
                drops=active['drops'],rawComplete=len(confirmed),transport=active['last_source'])
    # Incomplete responses can lack a metering record entirely. Count them at
    # run scope only. Never attach such a result to the nearest active thread.
    interrupted=[x[0] for x in db.execute("""select distinct ref from frames
        where run=? and moment>=? and moment<=? and phase='response.incomplete'""",(run,start,now))]
    stops=Counter()
    for receipt in ev.by_tags(db,interrupted).values():
        if (receipt.get('session')==run and receipt.get('stopReason') and
                not receipt.get('conflict') and not receipt.get('warmup')):
            stops[receipt['stopReason']]+=1
    result['stopReasons']=dict(stops)
    r.metadata(now)
    turns=r.rows(r.h,"select "+COLUMNS+" from thread_turns where started_at>=? and started_at<=? order by started_at desc limit 301",
                 (int(start),now))
    roles={name:Counter() for name in ('main','child','background')}
    budget=140*1024*1024
    skipped=max(0,len(turns)-300);names=Counter();work=[];latency=[]
    for z in reversed(turns[:300]):
        t=z['thread_id']
        if t not in r.names:skipped+=1;continue
        p=r.segment(t,z)
        if not p:skipped+=1;continue
        try:cost=(z['rollout_end_byte_offset'] or p.stat().st_size)-z['rollout_byte_offset']
        except (TypeError,OSError):skipped+=1;continue
        if cost<=0 or cost>budget:skipped+=1;continue
        budget-=cost
        role='child' if t in r.edges or r.names[t]['thread_source']=='subagent' else 'main'
        m=r.roll(t,z)
        while m and m.lost:
            old=m.pos;m=r.roll(t,z)
            if m and old==m.pos:break
        if not m or m.lost:skipped+=1;continue
        a,_=r.baseline(t,z,m)
        if is_back(m,r.names[t]['thread_source']) or r.names[t]['thread_source'] not in ('user','subagent'):role='background'
        r.remember(t,z,m,a,role=='background')
        att=[]
        if r.has_attempts:att=r.rows(r.g,'select * from attempts_v2 where tid=? and turn=?',
                 (ev.ref(r.join,'thread',t),ev.ref(r.join,'turn',z['turn_id'])))
        c=roles[role];c['turns']+=1
        c['attempts']+=len(att)
        c['retries']+=sum(x['attempt']>1 for x in att)
        c['failed']+=sum(x['status'] in ('failed','cancelled') for x in att)
        c['closedAttempts']+=sum(bool(x['ended']) for x in att)
        c['compactions']+=sum(x['kind']!='sampling' for x in att)
        subset={rid:q for rid,q in m.events.items() if start<=q['at']<=now}
        names.update(subset.keys())
        work.append((role,t,subset,a,att,z['final_agent_item_id'] if z['status']=='completed' else None,m.tool_refs))
    linked=set()
    for role,t,events,a,att,final_item,tool_refs in work:
        rows=assemble(events,db,r.join,a,t,r.known,r.catalog,role=='background',att,final_item,prior_ok=r.prior_ok,tool_refs=tool_refs)
        for rid,row in zip(events,rows):
            c=roles[role];tag=ev.ref(r.join,'response',rid)
            if names[rid]!=1:c['ambiguous']+=1;continue
            if any(row.get(k) for k in ('warmup','incomplete','compaction')):c['excluded']+=1;continue
            if row.get('unclearPurpose'):c['ambiguous']+=1;continue
            if row.get('finalLinked'):c['answers']+=1
            c['total']+=1
            if row.get('conflict'):c['conflicts']+=1;continue
            if tag not in confirmed or not row.get('report'):c['missing']+=1;continue
            linked.add(tag);c['linked']+=1
            if row.get('configurationChanged'):c['configChanges']+=1
            if row.get('engine'):c['engines']+=1
            if row.get('change'):c['changes']+=1
            if row['decision']['kind']=='downgrade':c['lower']+=1
            if row.get('different'):c['different']+=1
            if row.get('receiptAt'):
                latency.append(abs(row['receiptAt']-row['at'])*1000)
    result.update(roles=roles,unresolved=len(confirmed-linked),skipped=skipped,limited=len(turns)>300,dirty=r.dirty)
    if latency:
        latency.sort()
        result['timeGap']=dict(n=len(latency),median=round(latency[math.ceil(len(latency)*.5)-1],1),
                               p95=round(latency[math.ceil(len(latency)*.95)-1],1))
    return result
