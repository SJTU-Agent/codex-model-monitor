'use strict';
// This script is loaded before ui.js. All helpers below run inside the existing
// authenticated, read-only panel. Samples never go into a URL or a request body.
const modelChecks = (() => {
 const kinds={
  applied_model_change:'型号变更 · 有设置记录',applied_effort_change:'档位变更 · 有设置记录',
  undocumented_model_change:'型号变更 · 未见对应设置',undocumented_effort_change:'档位变更 · 未见对应设置',
  unverified_model_change:'型号变更 · 设置记录不全',unverified_effort_change:'档位变更 · 设置记录不全',
  branch_model:'主轮与分支型号不同',branch_effort:'主轮与分支档位不同',mixed_settings:'轮内出现多种设置',
  context_window_change:'上下文窗口变化',hidden_model:'本地目录隐藏型号'
 };
 function finding(change){
  const pair=change.before!=null?esc(change.before)+' → '+esc(change.after):esc(change.after);
  return '<div class="finding"><span>'+esc(kinds[change.kind]||'设置变化')+'</span><b>'+pair+'</b></div>';
 }
 function needed(d){
  const c=d.checks;
  if(c.state==='partial')return '记录尚未读全，暂时无法判断';
  if(c.state==='excluded')return '后台任务与对话分开统计';
  if(c.lower?.length){
   if(c.alreadyChanged?.length===c.lower.length)return '较低档回报对应的客户端请求已偏离主轮选择';
   return '第 '+c.lower.join('、')+' 条响应回报较低档型号';
  }
  if(c.routes?.length)return '改派事件仅能定位到这一轮';
  if(c.state==='conflict')return '记录相互矛盾，已排除冲突项';
  if(c.state==='branch')return '主对话与分支的本地设置不同';
  if(c.state==='settings')return '点开查看本地记录中的变化';
  if(c.clientChanges?.length)return '本地型号与分支设置不同';
  if(c.stepMismatch)return '本轮出现与设置不同的请求档位';
  if(c.reportedLowerEffort?.length)return '请求和回报的推理档位不同';
  if(c.different?.length)return '服务端声明与请求名称不同';
  if(c.state==='change')return '同名响应中发现变化信号';
  if(c.linked)return '已核对 '+c.linked+' 条回报，实际计算预算未知';
  const pending=d.diagnostics?.unattributed?.samples;
  if(pending)return '未取得可归属的服务端型号，'+pending+' 条计量可能含压缩';
  const steps=Object.keys(c.steps||{});
  if(steps.length===1&&steps[0]===d.effort&&d.client&&d.client===d.expected&&
     (c.attemptModels?.length||c.usageModels?.length))return '本地型号与档位一致，未取得服务端型号';
  return '证据不足，未取得可配对的服务端型号';
 }
 function card(d){
  const c=d.checks;
  if(!c||c.state==='excluded')return '';
  return '<button class="check-card '+mode(c.level)+'" id="checkNow" aria-label="本轮检测，查看依据和历史">'+
   '<span class="check-cap"><b>本轮检测</b><strong>'+esc(c.label)+'</strong>'+icon('right')+'</span>'+
   '<small>'+esc(needed(d))+'</small></button>';
 }
 function details(d){
  const c=d.checks;
  const name=d.active===d.root?'主对话':(d.nodes.find(v=>v.id===d.active)?.name||'子代理');
  const number=d.turns.find(t=>t.id===d.turn)?.num;
  let out='<div class="check-top"><small>'+esc(name)+' · 第 '+esc(number)+' 轮</small>'+
   '<b class="result '+mode(c.level)+'">'+esc(c.label)+'</b><p>'+esc(needed(d))+'</p></div>';
  if(c.state!=='partial'&&c.state!=='excluded'){
   const line=(a,b)=>'<div class="check-line"><span>'+esc(a)+'</span><b>'+esc(b||'未记录')+'</b></div>';
   const rows=a=>'第 '+a.join('、')+' 条';
   const stepLabels=Object.keys(c.steps||{});
   const mixed=d.diagnostics?.unattributed;
   const unassigned=(d.requests||[]).filter(x=>x.unclearPurpose&&!x.background&&!x.conflict&&!x.compaction&&!x.incomplete&&!x.warmup);
   const names=field=>[...new Set(unassigned.map(x=>x[field]).filter(Boolean))].join('、');
   out+='<h3>本地设置与发送</h3>'+line('所属主轮',[d.expected,d.root===d.active?d.effort:d.rootEffort].filter(Boolean).join(' · '))+
     (d.root!==d.active?line('分支设置',[d.client,d.effort].filter(Boolean).join(' · ')):'')+
     line('发送前记录',c.attemptModels?.join('、'))+
     (c.total||!mixed?.samples?line('用量记录型号',c.usageModels?.join('、')):'')+
     line('请求日志档位',stepLabels.join('、'));
   if(c.changes?.length)out+=c.changes.map(finding).join('');
   out+='<p>同一请求可能产生多条日志。上面只列出本轮能读到的值，缺失处保留未知。</p>';
   out+='<h3>原响应核对</h3>'+line('已配对',c.total?c.linked+' / '+c.total:'暂无可归属响应')+
     line('已见回报名',[...new Set(d.requests.filter(x=>x.report&&!x.unclearPurpose&&!x.compaction&&!x.background&&!x.warmup&&!x.conflict).map(x=>x.report))].join('、')||'未回报');
   if(c.traceMatches)out+=line('来自本地入站日志',c.traceMatches+' 条');
   if(c.lower?.length)out+=line('回报较低档型号',rows(c.lower));
   if(c.alreadyChanged?.length)out+=line('发送前型号已有变化',rows(c.alreadyChanged))+
      '<p>这些条目的客户端请求已经偏离主轮选择，无法将差异归因于服务端改派。</p>';
   if(c.conflicts?.length)out+=line('冲突，未计入已配对',rows(c.conflicts));
   if(c.different?.length)out+=line('请求与回报不同',rows(c.different));
   if(c.reportedLowerEffort?.length)out+=line('回报推理档较低',rows(c.reportedLowerEffort));
   if(c.routes?.length)out+=c.routes.map(x=>line('本轮改派记录',x.request+' → '+x.target)).join('');
   if(c.unreadable)out+=line('无法解析的入站记录',c.unreadable+' 条');
   if(mixed?.samples){
    out+='<h3>另有 '+esc(mixed.samples)+' 条用途未核实</h3>'+
     line('用量记录型号',names('client'))+
     line('有型号回报',unassigned.filter(x=>x.report).length+' / '+mixed.samples)+
     (names('report')?line('回报名（可能含压缩）',names('report')):'')+
     (mixed.reasoning!=null?line('这部分推理用量',textNum(mixed.reasoning)+' tokens'):'')+
     '<p>这些记录属于本轮，无法区分对话和压缩。单列展示，不用于判定降级。</p>';
   }else out+='<p>只按响应编号配对，排除预热和无法确定用途的记录。型号档位依据本机目录。名称一致仍无法确认引擎权重。</p>';
   out+='<h3>推理预算</h3>'+line(mixed?.samples?'可归属对话的用量':'已记录推理用量',d.diagnostics?.reasoning==null?'未取得':textNum(d.diagnostics.reasoning)+' tokens')+
    line('实际分配上限','未知')+'<p>用量只反映本轮已记录的消耗。用量较低、首条为零或回复较快都不会单独触发降级判定。</p>';
  }
  out+='<div class="check-actions"><button data-check="history">回看设置与分支'+icon('right')+'</button>';
  if(location.protocol!=='file:'&&location.protocol)out+='<button data-check="fingerprint">离线指纹比对'+icon('right')+'</button>';
  return out+'</div>';
 }
 function show(d){
  showDrawer('本轮检测',details(d));
  $('drawer').scrollTop=0;
 }
 function update(d){
  if($('drawer').open&&$('drawTitle').textContent==='本轮检测'&&d.checks){
   html('drawBody',details(d));
  }
 }
 const back=()=>'<button data-check="back" class="plain check-return">'+icon('left')+'返回本轮</button>';
 async function historyView(d){
  const root=d.root;
  showDrawer('设置与分支',back()+'<p>正在核对本机轮次记录…</p>');
  $('drawer').scrollTop=0;
  const here=()=>$('drawer').open&&$('drawTitle').textContent==='设置与分支'&&snap?.root===root;
  try{
   const res=await fetch('/api/changes?thread='+encodeURIComponent(root),{headers:{'X-Panel':key},cache:'no-store',signal:AbortSignal.timeout(6000)});
   if(!res.ok)throw Error();
   const a=await res.json();
   if(!here())return;
   if(a.root!==root||a.problem)throw Error();
   const all=a.findings.flatMap(r=>r.changes);
   const branches=all.filter(x=>x.kind.startsWith('branch_')).length;
   const switches=all.filter(x=>x.kind.endsWith('_model_change')).length;
   let out=back()+'<h3>已核对 '+a.main+' 个主轮次和 '+a.paired+' 个子轮次</h3>'+
    '<p>型号变更 '+switches+' 次，主轮与分支设置差异 '+branches+' 项。点选记录可回到该轮。这里仅核对本地设置，不能确认服务端改派。</p>';
   if(a.limited||a.skipped||a.children>a.paired)out+='<p>按最近轮次回看。'+(a.limited?'仅显示部分历史。':'')+
     (a.skipped?'有 '+a.skipped+' 轮缺少配置或属于后台任务。':'')+(a.children>a.paired?'另有 '+(a.children-a.paired)+' 个子轮次缺少主轮基准。':'')+'</p>';
   out+=a.findings.map(f=>'<button class="check-history" data-dest="'+esc(f.thread)+'" data-when="'+esc(f.turn)+'">'+
     '<span class="check-cap"><b>'+esc(f.name)+'</b><time>'+esc(stamp(f.start,true))+'</time>'+icon('right')+'</span>'+
     f.changes.map(finding).join('')+'</button>').join('')||'<div class="empty">可核对范围内未见设置差异</div>';
   html('drawBody',out);
  }catch{
   if(here())html('drawBody',back()+'<p>这份历史暂时不可读。可以回到本轮重试。</p>');
  }
 }
 const challenge='Directly choose 320 integers from 1 through 355, inclusive. Allow repeats. Do not sort, balance frequencies, repair duplicates, or deliberately create an arithmetic pattern.\nReply directly with one JSON integer array and no explanation. Do not call tools, read files, execute code or ask another model. Do not continue the preceding task.';
 let library=null;
 function fingerprint(d){
  const expected=d.client||d.expected||'';
  const ref=d.turn;
  showDrawer('离线指纹比对',back()+'<h3>ModelTrace · 独立样本</h3>'+
   '<p>只比较你已有的三份数字测试回答。参照型号为本轮本地设置 <b>'+esc(expected||'未知')+'</b>。结果独立于对话检测，无法证明本轮使用的模型或计算预算。</p>'+
   '<details class="check-prompt"><summary>查看样本对应的题目</summary><pre>'+esc(challenge)+'</pre></details>'+
   '<p>每格粘贴一个 JSON 数组，含 320 个 1 到 355 的整数。数据只在当前面板计算，关闭后清除。</p>'+
   [1,2,3].map(i=>'<textarea aria-label="数字样本 '+i+'" class="sample" spellcheck="false" autocapitalize="off" autocomplete="off" rows="2" maxlength="6200" placeholder="样本 '+i+'    [ … ]"></textarea>').join('')+
   '<div class="check-actions"><button data-check="score" id="runScore">在本机比对'+icon('right')+'</button></div><p id="score" role="status"></p>');
  $('drawer').scrollTop=0;
  const result=$('score'), action=$('runScore');
  const fields=[...$('drawBody').querySelectorAll('.sample')];
  let generation=0;
  for(const node of fields)node.oninput=()=>{generation++;result.textContent='';action.disabled=false};
  action.onclick=async()=>{
   const ticket=++generation;
   let texts;
   try{
    texts=fields.map(node=>{
     const a=JSON.parse(node.value);
     if(!Array.isArray(a)||a.length!==320||!a.every(x=>Number.isInteger(x)&&x>=1&&x<=355))throw Error();
     return JSON.stringify(a);
    });
   }catch{result.textContent='请检查三份样本的格式、整数范围和长度。';return}
   if(new Set(texts).size!==3){result.textContent='样本重复，请提供三份独立回答。';return}
   if(!expected||ref!==snap?.turn){result.textContent='本轮设置已变化或缺失，请回到本轮重新打开。';return}
   action.disabled=true;
   result.textContent='正在用本机参考库比对…';
   try{
    if(!library)library=Promise.all([import('./modeltrace-core.mjs'),fetch('/modeltrace-bank.json',{credentials:'omit'}).then(x=>{
     if(!x.ok)throw Error();
     return x.json();
    })]);
    const [core,bank]=await library;
    if(ticket!==generation||!result.isConnected||!$('drawer').open)return;
    if(ref!==snap?.turn)throw Error();
    if(!bank.models.some(x=>x.id===expected)){
     result.textContent='参考库未收录此型号，无法可靠比对。';return;
    }
    const score=core.analyzeGlobalOutputs(texts.map(text=>({text,expected_count:320})),bank);
    const candidate=score.decision==='accept'&&score.used_outputs===3?score.accepted_model:'';
    result.textContent=candidate?'样本更接近 '+candidate+'。'+(candidate===expected?'与参照名相同。':'与参照名不同。')+'仅供独立样本参考。':'参考库未能可靠归类，结果未知。';
   }catch{
    library=null;
    if(ticket===generation)result.textContent='本机参考库不可用或轮次已切换，未作判断。';
   }finally{if(ticket===generation)action.disabled=false}
  };
 }
 function bind(){
  $('drawBody').addEventListener('click',e=>{
   const b=e.target.closest('button');
   if(!b||!snap)return;
   if(b.dataset.dest&&b.dataset.when){select(b.dataset.dest,b.dataset.when);return}
   if(b.dataset.check==='back'&&snap.checks)show(snap);
   if(b.dataset.check==='history')historyView(snap);
   if(b.dataset.check==='fingerprint')fingerprint(snap);
  });
  $('drawer').addEventListener('close',()=>{
   if(!$('drawer').open&&$('drawTitle').textContent==='离线指纹比对')html('drawBody','');
  });
 }
 return {bind,card,show,update};
})();
