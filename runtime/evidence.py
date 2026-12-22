"""Minimal local metadata and response-scoped decisions. No model/network calls."""
import hashlib, json, os, re, sqlite3
from pathlib import Path
from trace_codec import models_match

SAFE = re.compile(r'[a-zA-Z0-9_.:/@+-]{1,128}')

def model(v):
    if not isinstance(v,str) or not SAFE.fullmatch(v) or v.lower().startswith(("sk-", "bearer", "sess-")):
        return ""
    return v

def join_key(base):
    f=base/"join.key"
    st=f.stat()
    if f.is_symlink() or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size!=32:
        raise OSError("private join key unavailable")
    return f.read_bytes()

def ref(key,kind,value):
    if not key or not isinstance(value,str) or not 0<len(value)<=512: return ""
    return hashlib.blake2s((kind+"\0"+value).encode(),key=key,digest_size=16).hexdigest()

def seq_tags(key,ids):
    return [ref(key,"response",i) for i in ids]

SAMPLE_TOOLS=('function_call','custom_tool_call','web_search_call','computer_call')
def tool_ref(key,item):
    """Only a typed output-item ID. Names, arguments and results are discarded."""
    if not isinstance(item,dict) or item.get('type') not in SAMPLE_TOOLS:return ''
    if item.get('status') not in ('completed',None):return ''
    return ref(key,'tool-item/'+item['type'],item.get('id'))

def read_db(file):
    c=sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True,isolation_level=None,
                      timeout=.04,check_same_thread=False)
    c.row_factory=sqlite3.Row
    c.execute("pragma query_only=on")
    c.execute("pragma cache_size=-1000")
    return c

def catalog(home):
    # Only compare explicit role descriptions, never parse version numbers or pricing.
    try:
        entries=json.loads((home/"models_cache.json").read_bytes())["models"]
        return {e["slug"].lower():e["description"] for e in entries if model(e.get("slug")) and
                isinstance(e.get("description"),str) and len(e["description"])<260}
    except (OSError,ValueError,KeyError,AttributeError,TypeError):
        return {}

DOC="https://developers.openai.com/api/docs/guides/model-selection"
CACHE_DOC="https://developers.openai.com/api/docs/guides/prompt-caching/diagnostics"
REASON_DOC="https://developers.openai.com/api/docs/guides/reasoning#reasoning-item-removal-across-requests"

def lower_tier(a,b,descriptions):
    # Catalog roles supported by both the official model picker descriptions and
    # the OpenAI model guide. No cost/age/throughput heuristics or inferred aliases.
    high=descriptions.get(a.lower(),"")
    low=descriptions.get(b.lower(),"")
    if high=="Our most capable and intuitive model." and low in (
            "Fast and affordable model for easier tasks.", "Legacy fast model for simpler tasks."):
        return "Codex 型号目录将所选型号列为能力最高档，目标型号用于较简单任务。"
    return ""

# Only compare conventional effort labels on the SAME model. A mode label
# (Ultra, Persistent), an alias, or a different task is not a budget scale.
EFFORT_ORDER=('none','minimal','low','medium','high','xhigh','max')
EFFORT_NAMES=EFFORT_ORDER+('ultra','persistent')
STOP_REASONS=('max_output_tokens','max_messages','content_filter','reasoning_deadline_exceeded','steered')
REMOVALS=('turn_boundary','prefix_mismatch','model_mismatch','organization_mismatch','end_user_mismatch')
CACHE_CHANGES=('tools_changed','text_format_changed','reasoning_effort_changed','verbosity_changed',
               'context_compacted','service_tier_changed','input_changed','prompt_cache_key_changed')
PARAMETERS={'reportedEffort':('declared_effort',EFFORT_NAMES),
            'serviceTier':('tier',('auto','default','flex','scale','priority','ultrafast')),
            'reasoningMode':('reasoning_mode',('standard','pro')),
            'reasoningContext':('reasoning_context',('all_turns','current_turn')),
            'imageCompression':('image_compression',('enabled','disabled')),
            'cacheReason':('cache_reason',CACHE_CHANGES)}
def effort_delta(row, effort):
    declared=row.get('reportedEffort')
    if (not effort or not declared or effort==declared or not row.get('client') or
        row['client'].lower()!=(row.get('report') or '').lower() or
        any(row.get(k) for k in ('background','compaction','conflict','incomplete',
                                 'warmup','unclearPurpose','parameterConflict'))):
        return ''
    if effort not in EFFORT_ORDER or declared not in EFFORT_ORDER:return 'different'
    return 'lower' if EFFORT_ORDER.index(declared)<EFFORT_ORDER.index(effort) else 'higher'

def confirmed_downgrade(target,reason):
    """Presentation only. The caller must already have proved a lower tier.
    No current wire field implies an unknown-target downgrade on its own.
    """
    b=model(target)
    return dict(level='down',kind='downgrade',status=('降智到 '+b if b else '已降智'),
                why=reason+'按已披露的型号档位判定，无法验证权重或回答质量。',sourceUrl=DOC)

def verdict(selected, row, descriptions=None):
    """Only consume evidence belonging to this response. No turn-wide defaults."""
    descriptions=descriptions or {}
    a=model(selected)
    req=model(row.get("client"))
    b=model(row.get("report"))
    def result(level,status,detail,source="",kind="unknown"):
        return dict(level=level,status=status,why=detail,sourceUrl=source,kind=kind)
    changed_client=a and req and a.lower()!=req.lower()
    if row.get('conflict'):
        return result('warn','记录冲突','同一响应有矛盾或无法唯一归属的记录，已停止推断型号。',kind='conflict')
    if row.get('incomplete'):
        if row.get('stopReason')=='steered':
            return result('unknown','收到追加指令','响应在追加指令后停止，可以由后续响应接续。',kind='steered')
        if row.get('stopReason')=='max_messages':
            return result('warn','达到消息上限','响应因消息数量上限未完成。',kind='limit')
        if row.get('stopReason')=='reasoning_deadline_exceeded':
            return result('warn','推理时间已到','服务端明确回报推理截止时间已到。此字段不说明期限由谁设置。',kind='deadline')
        if row.get('stopReason')=='max_output_tokens':
            return result('warn','达到生成上限','响应未完成。可能用尽输出额度或上下文空间，不能确定上限是谁设置的。',kind='limit')
        if row.get('stopReason')=='content_filter':
            return result('warn','内容过滤中止','这次响应明确返回了内容过滤原因。不能据此判断模型能力。',kind='filtered')
        return result('unknown','未完成','失败、取消或未完成的响应不能当作已使用的模型。')
    if row.get('warmup'):
        return result('unknown','预热','连接预热不算作对话回答。')
    if row.get('background'):
        return result('unknown','后台任务','独立后台操作的型号不计入用户对话。')
    if row.get('unclearPurpose'):
        return result('unknown','用途未核实','本轮还有未配对的压缩尝试。这条记录不能唯一归属到对话采样。',kind='scope')
    if row.get('compaction'):
        return result('unknown','上下文压缩','压缩请求单独记录，不计入用户回答。')
    if not b:
        if row.get('mismatch') and not changed_client:
            return result('warn','推理项不兼容','服务端移除了不兼容的推理项，目标型号和能力变化均无法确定。',REASON_DOC,'incompatible')
        if changed_client:
            return result('warn','请求有变 · 未回报','该次发送的型号与主轮基准不同，未取得服务端声明。',kind='client')
        if row.get('change'):
            return result('warn','服务端报告模型变化 · 降级未知','服务端明确报告相对已核实基线的模型变化，目标未回报。',CACHE_DOC,'change')
        return result('unknown','未回报','缺少与本次完成响应唯一对应的服务端声明。')
    tier=lower_tier(a,b,descriptions) if a and a.lower()!=b.lower() else ""
    if tier:
        note="客户端请求已经变化，不能认定为服务端改派。" if changed_client else ""
        return confirmed_downgrade(b,tier+note)
    if a and b.lower()!=a.lower():
        if not changed_client and models_match(a,b)[0]:
            return result('unknown','带日期的快照 · 降级未知',
                          '回报名的主体与所选名称相同，另带日期。保留两个原名，不能确认实际引擎。',kind='snapshot')
        reason=('提交后客户端请求型号已变化。' if changed_client else '')
        explicit=row.get('rerouted') is True and not changed_client
        # Identifier mismatch alone can be an alias or a dated snapshot.
        return result('warn',('改派到 '+b if explicit else '型号不同')+' · 降级未知',
                      reason+'缺少可核实的较低档位依据，保留所选、请求和回报的原名。',kind='route' if explicit else 'different')
    if row.get('change'):
        return result('warn','服务端报告模型变化 · 降级未知','服务端报告相对已核实基线的处理模型变化。具体引擎和方向未知。',CACHE_DOC,'change')
    if changed_client or (req and req.lower()!=b.lower()):
        return result('warn','型号不同 · 降级未知','客户端请求与服务端声明或本轮选择不同，未取得更低档位的证据。',kind='different')
    if row.get('engineChange'):
        return result('warn','引擎标识有变','响应级引擎标识变了，无法据此证明型号或能力下降。',kind='engine')
    if row.get('configurationChanged'):
        return result('warn','配置标识有变','同一分支连续两条同名响应的配置指纹不同，不能据此证明模型降级。',kind='configuration')
    if row.get('mismatch'):
        return result('warn','推理项不兼容','推理项因模型不兼容被移除。跨模型家族也可能触发，降级未知。',REASON_DOC,'incompatible')
    if row.get('effortDelta')=='lower':
        return result('warn','回报推理档较低','同名响应中的推理档位低于本分支设置。回报字段无法证明内部算力或质量变化。',kind='effort')
    if req:
        return result('match','名称一致 · 降级未知','请求名与回报名一致，底层引擎和降级状态仍未知。',kind='same')
    return result('unknown','降级未知','服务端有回报，缺少可对照的请求记录。')

def combine(frames):
    """Merge duplicate evidence only within one (observer run, response ID)."""
    names=set()
    original={}
    ends=set()
    engines=set()
    flags=set()
    begin=None;completed=None
    signatures=set();output_sets=set();tool_sets=set()
    params={key:set() for key in (*PARAMETERS,'outputLimit','removedReasons')}
    stops=set();failures=set()
    for event in frames:
        phase=event["phase"]
        obj=json.loads(event["facts"])
        seen=event["moment"]
        if phase=='responsesapi.websocket_timing':
            ids=obj.get("path_engines",[])
            if (obj.get("path_scope")=="response" and obj.get("path_calls")==1
                and obj.get("coverage")=="complete" and len(ids)==1 and model(ids[0])):
                engines.add(ids[0])
            continue
        begin=min(begin,seen) if begin else seen
        if obj.get("warmup"): flags.add("warmup")
        if phase in ('response.failed','response.incomplete') or obj.get('status') in ('failed','incomplete','cancelled'):
            flags.add("incomplete")
            failures.add((phase,obj.get('status')))
        if phase=='response.incomplete' and obj.get('status')=='incomplete':
            if obj.get('stop_reason') in STOP_REASONS:stops.add(obj['stop_reason'])
        heads={model(v) for v in obj.get('header_models',[]) if model(v)}
        name=model(obj.get("body_model"))
        if name: names.add(name.lower())
        names.update(x.lower() for x in heads)
        if phase=="response.completed" and obj.get("status")=="completed":
            completed=min(completed,seen) if completed else seen
            for key,(field,allowed) in PARAMETERS.items():
                if obj.get(field) in allowed:params[key].add(obj[field])
            causes=obj.get('removal_causes')
            if isinstance(causes,list) and causes and all(reason in REMOVALS for reason in causes):
                params['removedReasons'].add(tuple(sorted(set(causes))))
            cap=obj.get('output_cap')
            if type(cap) is int and 0<cap<=100_000_000:params['outputLimit'].add(cap)
            if obj.get('config_ref'):signatures.add(obj['config_ref'])
            if obj.get('message_refs'):output_sets.add(tuple(obj['message_refs']))
            if 'tool_refs' in obj:tool_sets.add(tuple(obj['tool_refs']))
            b=name or (next(iter(heads)) if len(heads)==1 else "")
            original.setdefault(b.lower(),b)
            ends.add((b.lower(), "body" if name else "header",obj.get("cache","absent"),
                      bool(obj.get('changed_flag')) and obj.get('cache')=='cache_miss',
                      obj.get('baseline',''),bool(obj.get('removed_mismatch'))))
    ret={f:True for f in flags}
    if len(names)>1 or len(ends)>1 or (ends and 'incomplete' in flags):
        return dict(ret,conflict=True)
    if len(stops)==1 and len(failures)==1 and 'warmup' not in flags:ret['stopReason']=next(iter(stops))
    if flags or not ends:return ret
    if any(len(v)>1 for v in params.values()):ret['parameterConflict']=True
    else:ret.update({k:next(iter(v)) for k,v in params.items() if v})
    b,src,cache,changed,baseline,removed=next(iter(ends))
    ret.update(complete=True,report=original[b],carrier=src if b else '',cache=cache,
               changedRaw=changed,comparison=baseline,mismatch=removed,firstSeen=begin,receiptAt=completed)
    if len(signatures)==1:ret['_config']=next(iter(signatures))
    if len(output_sets)==1:ret['_outputs']=next(iter(output_sets))
    if len(tool_sets)==1:ret['_tools']=next(iter(tool_sets))
    if len(engines)==1:ret["engine"]=next(iter(engines))
    elif len(engines)>1:ret["ambiguousEngine"]=True
    return ret

def tables(c):
    return {x[0] for x in c.execute("select name from sqlite_master where type='table'")}

def by_tags(c, tags, trace=None):
    grouped={}
    for i in range(0,len(tags),200):
        if c is None:break
        block=tags[i:i+200]
        if not block:continue
        q="select * from frames where ref in ("+','.join('?'*len(block))+") order by rowid"
        for row in c.execute(q,block):
            grouped.setdefault(row["ref"],{}).setdefault(row["run"],[]).append(row)
    results={}
    for tag in tags:
        runs=grouped.get(tag,{})
        extra=trace.get(tag,()) if trace else ()
        if len(runs)>1 or len(extra)>16:
            results[tag]={'conflict':True}
            continue
        if not runs and not extra:continue
        primary=next(iter(runs.values()),[])
        # Both carriers must agree. A diagnostic log has no proven boot ID,
        # so it cannot establish a same-connection comparison by itself.
        record=combine([*primary,*extra])
        if primary and (not extra or any(x['phase']=='response.completed' for x in primary)):
            record['session']=next(iter(runs))
        elif extra:
            sources={x['source'] for x in extra if x['phase']=='response.completed'}
            record['traceSource']=next(iter(sources)) if len(sources)==1 else 'trace'
            record.pop('comparison',None)
        results[tag]=record
    return results

def join_rows(c,key,events,choosing,source,known,prior_ok=None,trace=None):
    """No pairing by time. A comparison needs two exact proven associations."""
    out=[dict(row) for row in events.values()]
    if (c is None and not trace) or not key or not out:return out
    tags=seq_tags(key,events)
    receipts=by_tags(c,tags,trace)
    local={tag:i for i,tag in enumerate(tags)}
    missing={r['comparison'] for r in receipts.values() if r.get('comparison') and
             r['comparison'] not in local and r['comparison'] in known}
    if missing: receipts.update(by_tags(c,list(missing)))
    for index,(tag,row) in enumerate(zip(tags,out)):
        receipt=receipts.get(tag)
        if not receipt:continue
        if row.get("conflict") or known.get(tag,"") is None:
            row["conflict"]=True
            continue
        row.update({k:v for k,v in receipt.items() if k not in ('comparison','session','firstSeen','complete')})
        if receipt.get('complete'):row['_observer']=receipt.get('session')
        if row.get('_config'):row['configurationPresent']=True
        base=receipt.get('comparison')
        if (base and base!=tag and (receipt.get('changedRaw') or receipt.get('cacheReason')) and receipt.get('complete')
            and receipt.get('report') and not row.get('background') and not row.get('incomplete')
            and not row.get('compaction') and not row.get('warmup')):
            previous=receipts.get(base,{})
            if base in local:
                j=local[base]
                valid=j<index and not out[j].get('conflict') and not out[j].get('background') and not out[j].get('compaction')
                old_req=out[j].get('client','')
            else:
                prev=known.get(base)
                valid=bool(prev and prev[0]==source and choosing and prev[1]==choosing and
                           0<prev[3]<row.get('at',0) and prior_ok and prior_ok(prev,base))
                old_req=prev[2] if prev else ''
            if (valid and not previous.get('conflict') and previous.get("complete") and previous.get('session')==receipt.get('session')
                and previous.get('report','').lower()==receipt.get('report','').lower()
                and receipt.get('report','').lower()==choosing.lower()
                and old_req and old_req==row.get('client') and choosing and choosing.lower()==old_req.lower()
                and known.get(base,"") is not None):
                # The reader resolves ambiguous compactions and final-message
                # attribution before confirming an in-turn comparison.
                if base in local:row['_cacheBase']=local[base]
                elif receipt.get('changedRaw'):row['change']=True
    return out
