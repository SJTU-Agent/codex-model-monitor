"""Resolve only the visible conversation. Send display values through a local pipe."""
from pathlib import Path
import sys,time,json,secrets
BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE/'inside'))
from reader import Reader, model, clean
sys.path.insert(0,str((BASE if (BASE/'hotkey/route.py').is_file() else BASE.parent)/'hotkey'))
from route import candidates, norm, GENERIC

def entry(value):
    report=model(value.get('report'))
    req=model(value.get('model'))
    level=value.get('level','unknown')
    status=value.get('status','未回报')
    if value.get('kind')=='change':status='模型变化 · 降级未知'
    if value.get('kind')=='scope':return dict(source='配置',name=req or '未知',status='用途未核实',level='unknown')
    if value.get('configured') and not report:return dict(source='配置',name=req or '未知',status='未回报',level='unknown')
    # Show the target once. The red phrase already contains its full name.
    if level=='down':
        if report:return dict(source='降智到',name=report,status='回报',level=level)
        return dict(source='请求',name=req or '未知',status='已降智',level=level)
    if report and value.get('kind')=='route':return dict(source='改派到',name=report,status='降级未知',level='warn')
    if report and value.get('kind')=='same':status='同名 · 降级未知'
    if value.get('branchDifference') and level not in ('down','warn'):
        status='分支设置不同';level='warn'
    return dict(source='回报' if report else '请求',name=report or req or '未记录',status=status,level=level)
def compact(d):
    if not d.get('turn') or d.get('unavailable') or d.get('loading'):
        return dict(source='',name='等待读取',status='降级未知',level='unknown',children=0,branches=[],title='')
    nodes=d.get('nodes') or []
    by_id={x['id']:x for x in nodes}
    root=by_id.get(d.get('root')) or {}
    parent=entry(d.get('latest',{})) if d.get('root')==d.get('active') else entry(root)
    active=[x for x in nodes if x.get('parent') and x.get('active')]
    def depth(item):
        seen=set()
        while item.get('parent') and item.get('id') not in seen:
            seen.add(item.get('id'))
            item=by_id.get(item['parent'],{})
        return min(3,len(seen))
    order={'down':0,'warn':1,'unknown':2,'match':3}
    # Keep one branch per live child. Never repurpose the parent's status.
    active.sort(key=lambda x:(order.get(x.get("level"),2),-x.get('at',0)))
    branches=[]
    for x in active[:5]:
        val=entry(x)
        val.update(branch=clean(x.get('name'),26) or '子代理',depth=depth(x))
        branches.append(val)
    parent.update(children=len(active),branches=branches,title=clean(root.get('name'),40))
    return parent
class Active:
    def __init__(self):
        self.r=Reader(Path.home()/'.codex',secrets.token_bytes(32),'')
    def read(self,title):
        title=norm(title)
        if title.casefold() in GENERIC:return None
        r=self.r
        r.dirty=False;r.metadata(time.time())
        if r.dirty:return None
        # This helper has no document URL. Use the same exact name and
        # subagent aliases as the shortcut, including ambiguity rejection.
        rows=[(k,v.get('name'),v.get('title'),v.get('thread_source'),
               v.get('agent_nickname'),v.get('agent_path')) for k,v in r.names.items()]
        t,how=candidates(rows,title,[])
        if how!='title':return None
        if t not in r.edges and r.names[t].get('thread_source') not in ('user','agent_created_thread'):return None
        key=r.ref(t);deadline=time.monotonic()+.32
        data=r.snapshot(key,compact=True)
        while data.get('loading') and not data.get('unavailable') and time.monotonic()<deadline:
            data=r.snapshot(key,compact=True)
        if data.get('active')!=key or not data.get('turns'):return None
        return compact(data)
if __name__=='__main__':
    a=None
    for line in sys.stdin:
        out=None
        try:
            if a is None:a=Active()
            title=json.loads(line)
            if type(title) is str and 0<len(title)<=200:out=a.read(title)
        except Exception:a=None
        print(json.dumps(out,ensure_ascii=False,separators=(',',':')),flush=True)
