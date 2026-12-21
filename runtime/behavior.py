"""Local, abstaining behavior drift detector. Never emits a model name."""
import re, math, statistics, json
from pathlib import Path
from statistics import median

HAN=re.compile('[\u3400-\u9fff]')
SKIP=re.compile(r'^\s*(?:>|【?来源[：:]|\[.{0,50}\]: https?://)',re.M)
URL=re.compile(r'https?://\S+|data:[^,]{1,150},[A-Za-z0-9+/=]+|(?:/[A-Za-z0-9_.-]+){3,}')
FENCE=re.compile(r'(?ms)^ *[~\x60]{3,}[^\n]*\n(.*?)^ *[~\x60]{3,}[^\n]*$')
WORD=re.compile(r'[a-z]+')
ZI=tuple('的了在是有这可为和不一会把到需将用也对中就能来个或再上让以地得着但从')
EN='the of a to in for and is or this that if it by can as i your with are you on be at from will not so an when'.split()
PY='def class return import from try if else elif print self for except raise while in as none assert with zip list range set len sorted yield lambda enumerate'.split()
SYMS=list('。！？、，；：,.!?;:【】“”()（）%／/-*#_[]=\x60 \n')+['\n\n','  ','**','\n- ']
def norm_text(s,code=False):
    if not isinstance(s,str) or len(s)>64000:return ''
    s=URL.sub(' ',s.replace('\r',''))
    if not code:s=FENCE.sub('',s)
    return '\n'.join(line.rstrip() for line in s.split('\n') if not SKIP.match(line)).strip()

def topic(q):
    if not q:return 'unknown'
    if re.search(r'编程|写代码|代码|[Pp]ython|脚本|[Ss]wift|函数|[Bb]ug|[Gg]it[Hh]ub|仓库|开发|插件|调试|桌面端|报错|[Aa][Pp][Ii]|实现|架构|[Ss]erver|[Cc]odex|模型监控',q):return 'software'
    if re.search(r'数学|定理|证明|极限|公式|积分|方程|求解|导数|算式|例题',q):return 'math'
    if re.search(r'文献|开源|研究|调研|搜索|查询|论文|数据集|检索|调查',q):return 'research'
    if re.search(r'改写|润色|写作|翻译|撰写|总结|写稿|文案|摘要|讲稿',q):return 'writing'
    if re.search(r'视频|音频|剪辑|配音|图像|图片|剧本|分镜',q):return 'media'
    return 'other'

def features(text,code=False,minimum=150):
    s=norm_text(text,code)
    n=len(s)
    if n<minimum or len(set(s))<15:return None
    han=len(HAN.findall(s))
    lang='code' if code else 'zh' if han>n*.22 else 'en'
    if not code and lang=='en' and sum(len(w) for w in WORD.findall(s.lower()))<.35*n:return None
    line=[len(x.strip()) for x in s.splitlines() if x.strip()]
    sentences=[len(z) for z in re.split(r'[。？！.!?\n]+',s) if len(z)>2] or [n]
    base=[math.log1p(n),math.log1p(len(line)),median(line),median(sentences),s.count('\n\n')/n]
    punctuation=[s.count(c)/n for c in SYMS]
    if lang=='zh':function=[s.count(w)/n for w in ZI]
    else:
        words=WORD.findall(s.lower())
        function=[words.count(w)/max(len(words),1) for w in (PY if code else EN)]
    sx=re.sub(r'[\u3400-\u9fff]+','中',s)
    sx=re.sub(r'[A-Za-z]+','a',sx)
    sx=re.sub(r'\d+','0',sx)
    grams=['中，','，中','中。','：\n','\n#','。**','\n0',' a','a ','a.','a(','a_','0.','\n\n','a:','a=','\n ','\n-','**','\n\n#']
    style=punctuation+function+[sx.count(z)/max(len(sx),1) for z in grams]
    return lang,tuple(base+style)

def alert_runs(points,k):
    streak=0;fired=[]
    for i,x in enumerate(points):
        streak=streak+1 if x else 0
        if streak==k:fired.append(i)
    return fired

def calibration_threshold(scores,k,budget=.01,segment=6):
    candidates=[]
    for q in (.89,.91,.93,.95,.97,.98,.99,.995,1.0):
        threshold=sorted(scores)[max(0,math.ceil(len(scores)*q)-1)]
        events=sum(len(alert_runs((v>threshold for v in scores[i:i+segment]),k)) for i in range(0,len(scores),segment))
        if events<=budget*len(scores):candidates.append((threshold,q,events))
    return candidates[0]

def measure(spec,x):
    return median([abs(x[i]-m)/d for i,m,d in spec['columns']])

def fit(train,calibration,k=2,basic=False):
    if len(train)<20 or len(calibration)<20:return None
    cols=[]
    for i,col in enumerate(zip(*train)):
        if (i>=5)==basic:continue
        a,_,b=statistics.quantiles(col,n=4,method='inclusive')
        if b-a>1e-9:cols.append((i,median(col),b-a))
    if len(cols)<(2 if basic else 6):return None
    scores=[measure(dict(columns=cols),x) for x in calibration]
    cut,q,events=calibration_threshold(scores,k)
    return dict(columns=cols,threshold=cut,k=k,quantile=q,events=events,train=len(train),calibration=len(calibration))

def item_text(m):
    parts=m.get("content") or ()
    return '\n'.join(x.get('text','') for x in parts if isinstance(x,dict) and
                     x.get("type") in ('output_text','input_text','text') and isinstance(x.get("text"),str))

def sample(q,text,role,chosen,effort,version,tool=False,compacted=False):
    if not chosen or not effort or not version:return None
    if not text or not q or len(text)>64000 or len(text.strip())<150:return None
    if sum(len(m.group()) for m in FENCE.finditer(text))>len(text)*.45:return None
    job=topic(q[:3000])
    if job in ('other','unknown'):return None
    text='\n'.join(z for z in text.splitlines() if not (len(z)>24 and z.strip() in q))
    x=features(text)
    if not x:return None
    lang,vec=x
    key='|'.join((role,chosen.lower(),effort,str(version),lang,job,
                    'tools' if tool else 'text','compact' if compacted else 'original'))
    return key,vec

def assess(profile,series):
    """Same branch, chronological. A gap breaks the sequence. No identity estimates."""
    if not series or not series[-1]:
        return dict(state="insufficient",label="样本不足",why="缺少可比较的完整回答、任务类别或推理设置。")
    group=series[-1][0]
    spec=profile.get('groups',{}).get(group)
    if not spec:
        return dict(state="insufficient",label="样本不足",why="没有独立校准且同类的历史参照，未推断型号。")
    streak=0
    for pair in reversed(series):
        if not pair or pair[0]!=group:break
        score=measure(spec,pair[1])
        if score<=spec['threshold']:break
        streak+=1
    value=measure(spec,series[-1][1])
    eligible=spec.get('validated') is True and profile.get('approved') is True
    persistent=streak>=spec['k']
    return dict(state='warning' if persistent and eligible else 'shadow' if persistent else 'single' if streak else 'reference',
                label='行为异常 · 降级未知' if persistent and eligible else '持续偏离 · 验证中' if persistent else '单次偏离' if streak else '未见持续偏离',
                score=round(value,3),threshold=round(spec['threshold'],3),streak=streak,needed=spec['k'],
                why='只比较该分支同类最终回答，无法据此确认引擎或降级。' if eligible else '仅供离线验证，未通过本机盲测，不发行为警报。')

class Profiles:
    def __init__(self,base):
        self.base=Path(base)
        self.data={}
        try:
            file=self.base/'profiles.json'
            if file.stat().st_size>1024*1024:return
            data=json.loads(file.read_bytes())
            if data.get("schema")==1:self.data=data
        except (OSError,ValueError,TypeError,AttributeError):pass
    def judge(self,pairs,at,root_ref):
        if self.data and (at<=self.data.get('frozen_at',0) or root_ref in self.data.get('exclude',[])):
            return dict(state="holdout",label="历史样本",why="已用于建立参照，或早于参照冻结时间，不作事后预警。")
        try:return assess(self.data,pairs)
        except Exception:return dict(state="insufficient",label="行为分析不可用",why="保持降级未知。")
