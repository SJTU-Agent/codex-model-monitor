"""Offline paired experiment. Only public answer text. Do not run any generated code."""
from pathlib import Path
import hashlib,json,sys,collections,statistics,os,math
import duckdb
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'research'), str(ROOT/'runtime')]
from prepare import CORPUS, prepare
import behavior as b
data=CORPUS
os.nice(10)
def sha(v):return hashlib.sha256(v.encode()).hexdigest()
def coding():
    all_data=[]
    for name in ['openai__gpt-4.1_0','openai__gpt-4.1-mini_0','qwen__qwen-2.5-72b-instruct_0','openai__gpt-4.1_3']:
        path=data/(name+'.jsonl')
        lines=path.read_bytes().splitlines()
        assert len(lines)==1140
        d={}
        for j in map(json.loads,lines):
            key=sha(j['task_id']+'|'+j['original_instance']['instruct_prompt'])
            x=b.features(j['full_response'],code=True)
            d[key]=x and x[1]
        all_data.append(d)
    return [(k,*[v[k] for v in all_data]) for k in sorted(set.intersection(*(set(g) for g in all_data)))]

def chinese():
    c=duckdb.connect(config={'threads':'1','memory_limit':'850MB','preserve_insertion_order':'false'})
    path=data/'zh.parquet'
    sql="""select instruction, list_transform(completions,lambda x: x.model),
        list_transform(completions,lambda x: x.response),list_transform(completions,lambda x: x.principle)
        from read_parquet(?) where list_contains(models, 'qwen2.5-72b')
        and list_contains(models, 'qwen2.5-1.5b') and list_contains(models, 'gpt-4o-mini')"""
    items={};same=0
    rows=c.execute(sql,[str(path)])
    for q,names,resps,pr in iter(rows.fetchone,None):
        key=sha(q)
        if key in items:continue
        cols=[names.index(name) for name in ('qwen2.5-72b','qwen2.5-1.5b','gpt-4o-mini')]
        if pr[cols[0]]==pr[cols[1]]:same+=1
        def feat(i):
            x=b.features(resps[i])
            return x[1] if x and x[0]=='zh' else None
        items[key]=(key,*map(feat,cols),pr[cols[0]]==pr[cols[1]])
    c.close()
    return [items[k] for k in sorted(items)]
def ci(x,n):
    if not n:return None
    p=x/n;zz=1.96**2
    center=(p+zz/2/n)/(1+zz/n)
    half=1.96*math.sqrt(p*(1-p)/n+zz/(4*n*n))/(1+zz/n)
    return [round(center-half,4),round(center+half,4)]
def test(xs,title,a,bcol,extra=None):
    pool=[x for x in xs if x[a] and x[bcol] and (extra==None or x[extra])]
    # Same partition for every variant of a problem, even after filtering.
    cuts=[[],[],[]]
    for v in pool:
        n=int(v[0][:8],16)%10
        cuts[0 if n<4 else 1 if n<6 else 2].append(v)
    train,cal,hold=cuts
    pairs=len(hold)//6
    res=dict(name=title,total=len(xs),eligible=len(pool),drop=len(xs)-len(pool),split=list(map(len,cuts)),groups=pairs,arms=[])
    if pairs==0:return res
    for k in (2,3):
        for basic in (False,True):
            spec=b.fit([i[a] for i in train],[i[a] for i in cal],k,basic)
            if not spec:continue
            counts=collections.Counter();delay=[]
            for i in range(pairs):
                block=hold[i*6:i*6+6]
                left=[b.measure(spec,j[a])>spec['threshold'] for j in block]
                right=[b.measure(spec,j[bcol])>spec['threshold'] for j in block]
                flags=[]
                for name,run in [('steady',left),('single',left[:2]+right[2:3]+left[3:]),('switch',left[:2]+right[2:5]+left[5:])]:
                    alerts=b.alert_runs(run,k)
                    counts[name]+=bool(alerts)
                    if name=='steady':counts['onsets']+=len(alerts)
                    if name=='switch':
                        # Count only onsets supported by k actual changed responses.
                        valid=[j for j in alerts if 2+k-1<=j<=4]
                        counts['on_target']+=bool(valid)
                        counts['recovery']+=5 in alerts
                        if valid:delay.append(valid[0]-1)
                    flags.append(bool(alerts))
                counts['extra_switch_only']+=not flags[0] and flags[2]
            res['arms'].append(dict(k=k,method='length' if basic else 'style',threshold=round(spec['threshold'],5),
              calibration_q=spec['quantile'],alerts=dict(counts),steady_per_100=round(counts['onsets']*100/(6*pairs),3),
              switch_rate=round(counts['on_target']/pairs,4),switch_wilson_95=ci(counts['on_target'],pairs),
              detection_delay=statistics.median(delay) if delay else None))
    return res
def run():
    ROOT.joinpath('results').mkdir(exist_ok=True)
    inputs=prepare()
    code=coding();zh=chinese()
    cases=[test(code,'SWE-IF 4.1 → mini',1,2),test(code,'SWE-IF mini → 4.1',2,1),
           test(code,'SWE-IF 4.1 → Qwen',1,3),test(code,'SWE-IF 同源改要求',1,4),
           test(zh,'UltraFeedback 72B → 1.5B',1,2),test(zh,'UltraFeedback 1.5B → 72B',2,1),
           test(zh,'UltraFeedback 72B → 4o-mini',1,3),test(zh,'UltraFeedback 相同强调方向 72B → 1.5B',1,2,4)]
    out={'method':'candidate-v1','calibration':'frozen problem partitions 4/2/4 by hash, no duplicated problems across groups',
         'sequence':'AAAAAA / AABAAA / AABBBA. Counts by six distinct problems. Different arms reuse identical groups.',
         'sha256':inputs,'cases':cases}
    (ROOT/'results/public.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
    for x in cases:
        print(x['name'],x['total'],x['eligible'],x['groups'],[(a['k'],a['method'],a['steady_per_100'],a['switch_rate']) for a in x['arms']])
if __name__=='__main__':run()
