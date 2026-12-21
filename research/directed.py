"""Can a *known alternative* be distinguished? Independent Chinese test partition.
No conversation data, provider requests, or execution of any of the text.
"""
import sys,os,math,json,statistics as st,collections,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import public as p
import behavior as b
import duckdb
from bisect import bisect_left,bisect_right
def fresh():
    c=duckdb.connect(config={'threads':'1','memory_limit':'700MB','preserve_insertion_order':'false'})
    # Exclude all questions from candidate-v1, even if duplicated under a
    # different model assignment. C is never used to train the direction.
    source=str(p.data/'zh.parquet')
    seen={p.sha(v[0]) for v in c.execute("""select instruction from read_parquet(?)
        where list_contains(models,'qwen2.5-72b') and list_contains(models,'qwen2.5-1.5b')
        and list_contains(models,'gpt-4o-mini')""",[source]).fetchall()}
    sql="""select instruction, list_transform(completions,lambda x: x.model),
             list_transform(completions,lambda x: x.response),list_transform(completions,lambda x: x.principle)
        from read_parquet(?) where list_contains(models, 'qwen2.5-72b')
        and list_contains(models, 'qwen2.5-1.5b') and not list_contains(models, 'gpt-4o-mini')"""
    items={};rows=c.execute(sql,[source])
    for q,names,texts,pr in iter(rows.fetchone,None):
        k=p.sha(q)
        if k in seen or k in items:continue
        a=names.index('qwen2.5-72b');bb=names.index('qwen2.5-1.5b')
        def x(i):
            t=b.features(texts[i]);return t and t[0]=='zh' and t[1] or None
        items[k]=k,x(a),x(bb),x(names.index('deepseek-chat')) if 'deepseek-chat' in names else None,pr[a]==pr[bb]
    c.close()
    return [items[k] for k in sorted(items)]
def score_function(t,a,bb,mode):
    # Winsorized standardized differences from only the training questions.
    v1=list(zip(*[x[a] for x in t]));v2=list(zip(*[x[bb] for x in t]))
    cols=[]
    for i,(x,y) in enumerate(zip(v1,v2)):
        if mode=='length' and i>=5 or mode=='style' and i<5:continue
        sd=st.pstdev(x+y)
        if sd<1e-9:continue
        anchor=st.mean(x);w=(st.mean(y)-anchor)/sd
        cols.append((i,anchor,sd,w))
    return lambda v: sum(w*max(-4,min(4,(v[i]-m)/s)) for i,m,s,w in cols)
def auc(left,right):
    ordered=sorted(left)
    if not left:return
    return round(sum((bisect_left(ordered,p)+bisect_right(ordered,p))*.5 for p in right)/len(left)/len(right),4)
def trial(data,title,a,bb,controls):
    train=[];cal=[];test=[]
    for row in data:
        if not row[a] or not row[bb]:continue
        n=int(row[0][:8],16)%10
        (train if n<4 else cal if n<6 else test).append(row)
    arms=[]
    for mode in ('length','style','combined'):
        fn=score_function(train,a,bb,mode)
        for name,target,condition in controls:
            sample=[x for x in test if x[target] and condition(x)]
            left=[fn(x[a]) for x in sample];right=[fn(x[target]) for x in sample]
            for k in (2,3):
                cut,q,_=b.calibration_threshold([fn(x[a]) for x in cal],k)
                count=collections.Counter();delays=[]
                n=len(sample)//6
                if not n:continue
                for j in range(n):
                    m=j*6
                    l=[x>cut for x in left[m:m+6]];r=[x>cut for x in right[m:m+6]]
                    same=b.alert_runs(l,k);single=b.alert_runs(l[:2]+r[2:3]+l[3:],k);switch=b.alert_runs(l[:2]+r[2:5]+l[5:],k)
                    valid=[x for x in switch if 1+k<=x<=4]
                    count['steady']+=bool(same);count['single']+=bool(single);count['onsets']+=len(same)
                    count['switch']+=bool(valid);count['miss']+=not valid;count['recovery']+=5 in switch
                    if valid:delays.append(valid[0]-1)
                arms.append(dict(control=name,method=mode,k=k,questions=len(sample),groups=n,counts=dict(count),
                     per_100=round(count['onsets']*100/(n*6),3),detection=round(count['switch']/n,4),
                     delay_median=st.median(delays) if delays else None,auc=auc(left,right),
                     ci=p.ci(count['switch'],n),q=q))
    return dict(title=title,total=len(data),split=list(map(len,[train,cal,test])),arms=arms)
def run():
    p.ROOT.joinpath('results').mkdir(exist_ok=True)
    p.prepare()
    zh=fresh();code=p.coding();allrows=lambda row:True
    trials=[trial(zh,'ZH 72B to 1.5B',1,2,[('known',2,allrows),('aligned principle',2,lambda x:x[4]),('out of set',3,allrows)]),
            trial(zh,'ZH 1.5B to 72B',2,1,[('known',1,allrows),('aligned principle',1,lambda x:x[4]),('out of set',3,allrows)]),
            trial(code,'SWE-IF 4.1 to mini, exploratory reuse',1,2,[('known',2,allrows),('changed instructions only',4,allrows),('out of set',3,allrows)])]
    out={'method':'directional contrast, assumed known endpoints. Independent Chinese task reserve. SWE-IF reuses the first split as a stress test. No local models trained.',
         'trials':trials}
    (p.ROOT/'results/directed.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
    for q in trials:print(q['title'],q['total'],q['split'],[(x['control'],x['method'],x['groups'],x['counts']['switch'],x['per_100'],x['auc']) for x in q['arms'] if x['k']==2])
if __name__=='__main__':run()
