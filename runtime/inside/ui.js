'use strict';
const $=id=>document.getElementById(id);
const icons={
pulse:'M2 12h5l3-9 4 18 3-9h5',pause:'M8 5v14M16 5v14',play:'M7 4l13 8-13 8Z',help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4 2.8c-.7.3-1 .9-1 2.2M12 17h.01',
list:'M3 5h18M3 12h18M3 19h12',down:'M6 9l6 6 6-6',left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',close:'M6 6l12 12M18 6L6 18',
target:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 1v4M12 19v4M1 12h4M19 12h4M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0',order:'M4 7h12M4 12h9M4 17h6M18 7v12m-3-3 3 3 3-3',
agent:'M4 18v-7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2ZM12 8V4m-2 0h4M9 13v2m6-2v2M2 13h2m16 0h2',info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v5m0-9v.2'
};
function icon(k){return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[k]+'"/></svg>'}
document.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=icon(e.dataset.icon));
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const stamp=(t,full=false)=>{if(!t)return '—';const d=new Date(t*1000),n=x=>String(x).padStart(2,'0');return (full?n(d.getMonth()+1)+'/'+n(d.getDate())+' ':'')+n(d.getHours())+':'+n(d.getMinutes())+(!full?':'+n(d.getSeconds()):'')};
const textNum=n=>n==null?'—':n.toLocaleString('zh-CN');
let key=location.hash.slice(1);
const windowsPanel=new URLSearchParams(location.search).get('platform')==='windows';
if(windowsPanel)document.querySelector('h1').textContent='模型监控 · 本地日志';
const shortcut=new URLSearchParams(location.search).get('view')==='shortcut'||key.startsWith('hk.');
let ready=!shortcut,needChoice=false;
// Retire credentials cached by earlier versions. Legacy links work only in memory.
try{localStorage.removeItem('codex-panel-key')}catch{}
if(location.hash)history.replaceState(null,'',location.pathname+location.search);
window.addEventListener('hashchange',()=>{if(location.hash)location.reload()});
const target=new URLSearchParams(location.search).get('t')||'';
let snap=null,thread=/^[0-9a-f]{20}$/.test(target)?target:'',round='',follow=false,paused=false,newFirst=true,openRow=null,working=false,next=false,version=0,success=0;
const flag={completed:'已完成',inProgress:'进行中',failed:'出错',interrupted:'已中断',cancelled:'已取消'};
function state(txt,stale=false){$('status').textContent=txt;$('status').classList.toggle('stale',stale)}
function error(s){$('error').textContent=s;$('error').hidden=!s}
function html(id,h){const el=$(id);if(el.rendered!==h){el.innerHTML=h;el.rendered=h}}
function showDrawer(title,content){
 $('drawTitle').textContent=title;$('drawBody').rendered=null;$('drawBody').innerHTML=content;$('drawer').showModal()
}
$('close').onclick=()=>$('drawer').close();
$('drawer').onclick=e=>{if(e.target===$('drawer')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}};
function mode(level){return ['down','match','warn','unknown'].includes(level)?level:'unknown'}
function status(v){return '<span class="result '+mode(v?.level)+'">'+esc(v?.status||'未回报')+'</span>'}
function asText(t){return esc(t||'未记录')}
function coverage(d){
 const c=d.coverage||{};
 if(!c.total&&d.diagnostics?.unattributed?.samples)return d.diagnostics.unattributed.samples+' 条待归属';
 return c.total?c.linked+' / '+c.total+' 条已配对'+(c.conflicts?' · '+c.conflicts+' 条冲突':''):'无可用样本'
}
function channel(d){
 const c=d.channel||{};
 if(!c.online&&d.checks?.traceMatches)return '本地入站日志 · 诊断未连接';
 if(!c.online)return c.dirty?'本机诊断暂不可读':'诊断状态与启动设置';
 if(!c.received)return '诊断已启动 · 等待首个事件';
 const src=c.transport==='WS'?'WebSocket':c.transport==='SSE'?'SSE':'诊断';
 return src+' 已收到事件'+(c.drops?' · 有采集缺口':'')
}
$('info').onclick=()=>showDrawer('判定依据',
 '<h3>对照每轮的选择</h3><p>主轮配置取自本机轮次记录。子代理按所属主轮核对，手动切换从新一轮起生效。客户端请求来自采样记录。没有主轮基准时，保留未知。</p>'+
 '<h3>读取逐条回报</h3><p>只接纳与本条响应编号匹配的完成事件。回报名与请求名相同，仍无法确认模型权重、推理预算或是否降级。轮次通知、用量图和连接握手不能填入单条回报。</p>'+
 '<h3>降级和同名变化</h3><p>回报明确指向目录中的较低档型号时显示“降智到”。仅有名称差异会保留原名和未知状态。同名变化需要服务端明确的模型变化诊断和已核实的比较对象。耗时和输出风格不会触发降级判定。</p>'+
 '<h3>本机被动分析</h3><p>只在最终回答完成后，按分支、语言、模型配置和任务类别比较。行为检测仍在验证，不发黄灯。监控不保存对话正文副本，不发额外模型请求，不阻止回复。</p>'+
 (windowsPanel?'<h3>Windows 本地日志</h3><p>点击切换对话查看其他会话。仅读取已有的本机记录。缺少配对回报时无法确定后台使用的型号。</p>':'<h3>诊断范围</h3><p>按 ⌥M 重新定位到正在看的对话。点诊断状态可查看原图标的接入设置。只有收到 WebSocket 或 SSE 事件，才说明诊断通道收到了数据。还要核对具体请求是否已配对。已经结束的连接无法补抓。</p>'));
let archiveOpen=false;
function select(t,r=''){
 if(!ready)return;
 needChoice=false;
 if(shortcut&&t){try{sessionStorage.setItem('monitor-selection',t)}catch{}}
 const changing=thread!==t||round!==r;
 thread=t;round=r;follow=false;openRow=null;version++;$('track').setAttribute('aria-pressed','false');
 if($('drawer').open)$('drawer').close();
 if(changing){html('events','');html('detail','<div class="empty">正在核对该轮记录…</div>');$('stats').textContent='';$('roundbar').hidden=true}
 refresh(true)
}
$('pick').onclick=()=>{
 if(!snap)return;
 showDrawer('切换对话','<input id="filter" class="finder" type="search" autocomplete="off" placeholder="搜索近 7 天的对话" aria-label="搜索对话"><div id="picklist"></div>');
 function fill(){
  let q=$('filter').value.trim().toLowerCase();
  $('picklist').innerHTML=snap.roots.filter(r=>r.name.toLowerCase().includes(q)).map(r=>'<button data-pick="'+r.id+'" class="pickrow '+(r.id===snap.root?'on':'')+'"><span class="pickhead">'+(r.active?'<span class="live-dot"></span>':'')+esc(r.name)+'</span><small>'+stamp(r.at,true)+'　'+(r.status==='按需读取'?'打开核对':asText(r.model)+' → '+esc(r.report||'未回报')+(r.report?'　'+esc(r.status):''))+(r.children?'　'+r.children+' 个子代理':'')+'</small></button>').join('')||'<div class="empty">没有匹配的对话</div>'
 }
 fill();$('filter').oninput=fill;$('filter').focus()
};
$('drawBody').onclick=e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.pick){archiveOpen=false;select(b.dataset.pick)}
 if(b.dataset.round&&snap)select(snap.active,b.dataset.round)
};
$('tree').onclick=e=>{
 const b=e.target.closest('[data-thread]');
 if(b){select(b.dataset.thread);return}
 if(e.target.closest('#toggleHistory')){archiveOpen=!archiveOpen;render(snap)}
};
$('track').onclick=()=>{if(!ready)return;needChoice=false;follow=!follow;round='';thread=snap?.active||'';openRow=null;archiveOpen=false;version++;$('track').setAttribute('aria-pressed',follow+'');refresh(true)};
$('rounds').onclick=()=>{
 if(!snap?.turns.length)return;
 showDrawer('选择轮次','<div id="picklist">'+snap.turns.map(t=>'<button data-round="'+t.id+'" class="pickrow '+(t.id===snap.turn?'on':'')+'">第 '+t.num+' 轮　'+stamp(t.start,true)+'　'+esc(flag[t.state]||'已记录')+'</button>').join('')+'</div>');
 $('picklist').querySelector('.on')?.scrollIntoView({block:'nearest'})
};
$('latest').onclick=()=>{if(snap)select(snap.active)};
function sends(d){
 const events=d.sends||[],attempts=d.attempts||[],jobs=d.jobs||[];
 const data=[...events].reverse().map(s=>'<div class="sent"><time>'+stamp(s.at)+'</time><span class="fig">'+asText(s.client)+'</span><small>'+esc(s.transport||'—')+'</small></div>').join('');
 const tries=[...attempts].reverse().map(s=>'<div class="sent"><time>'+stamp(s.at)+'</time><span class="fig">'+asText(s.client)+'<small>　'+(s.kind==='sampling'?'采样':'压缩')+'</small></span><small>第 '+s.n+' 次尝试'+(s.status?' · '+esc(flag[s.status]||'结束'):'')+'</small></div>').join('');
 const bg=jobs.map(s=>'<div class="sent"><time>'+stamp(s.at,true)+'</time><span>'+esc(s.label)+'</span><small>'+asText(s.model)+'</small></div>').join('');
 return '<h3>本轮采样记录 · '+attempts.length+'</h3><p>结束钩子缺失时只有请求记录。尝试次数按各自的请求单独计算。底层连接重试可能共用一次采样。</p>'+(tries||'<div class="empty">暂无可核对的尝试记录</div>')+'<h3>发送日志 · '+events.length+'</h3><p>仅供核对传输方式。预热已过滤，缺少响应编号时不与完成记录配对。</p>'+(data||'<div class="empty">暂无发送日志</div>')+'<h3>后台操作 · '+jobs.length+'</h3><p>只列出能单独识别的近期任务和当前对话的压缩请求，所示为客户端型号。</p>'+(bg||'<div class="empty">暂无可独立识别的后台记录</div>')
}
$('sendLog').onclick=()=>{if(snap)showDrawer('发送日志',sends(snap))};
function move(n){if(!snap)return;let idx=snap.turns.findIndex(t=>t.id===snap.turn)+n;if(snap.turns[idx])select(snap.active,snap.turns[idx].id)}
$('older').onclick=()=>move(1);$('newer').onclick=()=>move(-1);
$('order').onclick=()=>{newFirst=!newFirst;$('order').innerHTML=(newFirst?'最新在前':'最早在前')+icon('order');if(snap)render(snap)};
$('events').onclick=e=>{const b=e.target.closest('[data-row]');if(b&&snap){openRow=openRow===b.dataset.row?null:b.dataset.row;render(snap)}};
async function review(){
 showDrawer('诊断覆盖率','<p>正在对照本次启动的响应编号…</p>');
 const stillHere=()=>$('drawer').open&&$('drawTitle').textContent==='诊断覆盖率';
 try{
  const res=await fetch('/api/coverage',{headers:{'X-Panel':key},cache:'no-store',signal:AbortSignal.timeout(5500)});
  if(!res.ok)throw new Error();
  const q=await res.json();if(!stillHere())return;
  if(!q.online){
   const hints={
    windows:['Windows 本地日志模式','仅读取现有的会话与诊断记录，不接管客户端连接。'],
    armed:['原图标已设置','本次 macOS 登录期间，下次完全退出再用原图标启动时会尝试接入。只关窗口不会重建连接。'],
    disabled:['原图标诊断已关闭','当前可查看本机请求。'],
    version:['诊断接口不兼容','诊断暂时跳过，等适配后再开启。'],
    unset:['原图标尚未设置','当前登录环境没有诊断入口。可让 Codex 重新启用原图标接入。'],
    other:['已保留其他启动设置','现有命令行路径由其他程序设置。'],
    unavailable:['启动设置暂不可读','可稍后重新查看。']
   };
   const [title,note]=hints[q.icon]||['普通模式','仍可查看本机请求记录。'];
   html('drawBody','<h3>'+esc(title)+'</h3><p>'+esc(note)+'</p><p>当前没有诊断心跳。未收到与请求配对的回报时，无法判断是否发生改派。</p>');return
  }
  let h='<h3>'+esc(channel({channel:q}))+'</h3><p>从 '+stamp(q.start,true)+' 到 '+stamp(q.at,true)+'，收到 '+q.rawComplete+' 个完成事件编号。未能配对有效声明的编号有 '+q.unresolved+' 个。</p>';
  for(const [k,title] of [['main','主对话'],['child','子代理'],['background','其他任务']]){
   const c=q.roles[k]||{};
   h+='<div class="diaghead"><b>'+title+'</b><strong>'+(c.total?(c.linked||0)+' / '+c.total+' 条已配对':'无可用样本')+'</strong></div>';
   if(c.total||c.attempts)h+='<p>未回报 '+(c.missing||0)+'　冲突 '+(c.conflicts||0)+'　归属不明 '+(c.ambiguous||0)+'<br>回报名不同 '+(c.different||0)+'　确认低档 '+(c.lower||0)+'<br>同名变化 '+(c.changes||0)+'　有引擎标识 '+(c.engines||0)+'<br>可对应最终回答 '+(c.answers||0)+'　配置标识变化 '+(c.configChanges||0)+'<br>采样及压缩尝试 '+(c.attempts||0)+'　其中重试 '+(c.retries||0)+'<br>可核实结束状态 '+(c.closedAttempts||0)+'　其中失败或取消 '+(c.failed||0)+'</p>';
  }
  const stopNames={max_output_tokens:'达到生成上限',max_messages:'达到消息上限',content_filter:'内容过滤',reasoning_deadline_exceeded:'推理时间已到',steered:'收到追加指令'};
  const stopped=Object.entries(stopNames).filter(([k])=>q.stopReasons?.[k]);
  if(stopped.length)h+='<h3>全部任务的未完成事件</h3><p>'+stopped.map(([k,label])=>label+' '+textNum(q.stopReasons[k])+' 条').join('，')+'。可能包含没有计量编号的响应，不能把汇总数归给当前对话。</p>';
  if(q.timeGap)h+='<h3>配对时间差</h3><p>'+q.timeGap.n+' 条记录的事件接收与计量时间之差取绝对值，中位数 '+q.timeGap.median+' 毫秒，95 分位 '+q.timeGap.p95+' 毫秒。它不能表示生成耗时或刷新耗时。</p>';
  h+='<h3>观察范围</h3><p>仅统计这次诊断启动后新开始且可读取的轮次，最多核对近 6 小时内的 300 轮。受读取限制或记录缺失影响，已知至少跳过 '+q.skipped+' 轮。采集器报告丢弃 '+q.drops+' 条。完全不可见的尝试数量未知。</p><p>配对分母为可唯一归属的响应计量记录，排除已知预热、压缩和失败。完成事件可能包含预热。未配对不能视为模型降级。</p>';
  if(q.dirty)h+='<div class="alarm">存在暂时不可读的记录，本次统计不完整。</div>';
  html('drawBody',h)
 }catch{if(stillHere())html('drawBody','<p>诊断汇总暂时不可用，对话继续正常运行。</p>')}
}
function treeView(d){
 const root=d.nodes[0],others=d.nodes.slice(1);
 const live=others.filter(v=>v.active),done=others.filter(v=>!v.active);
 const tree=$('tree');tree.classList.toggle('solo',!live.length);tree.classList.toggle('many',live.length>4);
 function node(r,i){
  const active=r.active?'<span class="live-dot">'+(i?'':'进行中')+'</span>':'';
  const m=(r.report?'回报 ':r.configured?'配置 ':'请求 ')+esc(r.report||r.model||'未记录');
  const label=i?'<span class="agent">'+icon('agent')+'<b>'+esc(r.name)+'</b>'+active+'</span>':'<span class="role">主对话'+active+'</span><strong>'+esc(r.name)+'</strong>';
  const nested=i&&r.parent!==d.root?d.nodes.find(n=>n.id===r.parent)?.name:'';
  const hover=r.name+' · '+r.turns+' 轮'+(r.why?' · '+r.why:'');
  return '<button class="node '+(d.active===r.id?'on':'')+'" aria-pressed="'+(d.active===r.id)+'" title="'+esc(hover)+'" data-thread="'+r.id+'">'+label+
    (nested?'<span class="nested">来自 '+esc(nested)+'</span>':'')+'<span class="fig">'+m+'</span>'+status(r.branchDifference&&!['down','warn'].includes(r.level)?{level:'warn',status:'分支设置不同'}:r)+'</button>'
 }
 const pos=tree.querySelector('.children')?.scrollTop||0;
 const archive=done.length?'<div class="history"><button class="plain" id="toggleHistory" aria-expanded="'+archiveOpen+'">历史分支 · '+done.length+icon(archiveOpen?'down':'right')+'</button>'+(archiveOpen?'<div class="branches">'+done.map(n=>node(n,1)).join('')+'</div>':'')+'</div>':'';
 html('tree',node(root,0)+(live.length?'<div class="children">'+live.map(n=>'<div class="branch">'+node(n,1)+'</div>').join('')+'</div>':'')+archive);
 if(pos&&tree.querySelector('.children'))tree.querySelector('.children').scrollTop=pos;
}
function resourceSummary(q){
 if(q.deadlines?.length)return '推理时间已到';
 if(q.messages?.length)return '达到消息上限';
 if(q.limits?.length)return '达到生成上限';
 if(q.filters?.length)return '内容过滤中止';
 if(q.lower?.length)return '回报推理档较低';
 if(q.settingsChanged||q.parentEffort||q.other?.length)return '设置有差异';
 if(q.conflicts?.length)return '回报字段冲突';
 if(q.changed?.length)return '同名响应有变化';
 if(q.previousWindow)return q.window<q.previousWindow?'窗口缩小':'窗口增大';
 if(q.compactions)return '压缩 '+q.compactions+' 次';
 if(q.unattributed?.samples)return '有待归属计量';
 if(q.usageSamples)return textNum(q.reasoning)+' 推理 token';
 return '等待计量';
}
function resourceDetails(d){
 const q=d.diagnostics||{};
 const line=(k,v)=>'<div class="diaghead"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>';
 const tips=[];
 for(const [k,n] of [['lower','回报推理档较低'],['other','回报档位不同'],['changed','同名响应有变化'],['removed','有推理项移除记录'],['limits','达到生成上限'],['filters','内容过滤中止'],['deadlines','推理时间已到'],['messages','达到消息上限'],['steered','收到追加指令'],['conflicts','参数回报冲突']]){
  if(q[k]?.length)tips.push('<p>'+n+' · 第 '+q[k].slice(0,10).map(esc).join('、')+' 条'+(q[k].length>10?' 等':'')+'</p>');
 }
 if(q.settingsChanged)tips.push('<p>本轮有多组设置，已暂停档位比较。</p>');
 let s='<h3>本轮推理</h3>';
 if(q.parentEffort)s+=line('所属主轮设置',q.parentEffort);
 s+=line('本分支设置',d.effort||'未记录')+tips.join('');
 if(q.samples){
 s+=line('有推理档回报',q.effortSamples+' / '+q.samples+' 条');
 s+='<p>点开请求记录可查看对应字段。档位是响应中声明的参数，内部实际计算预算仍未知。</p>';
 s+=line('已记录推理 token',textNum(q.reasoning))+line('有推理计量',q.usageSamples+' / '+q.samples+' 条');
 if(q.usageSamples)s+=line('其中计量为零',q.zeros+' 条');
 s+='<p>这里只合计本轮可归属的计量，缺失值不按零计算。分步调用工具时，单次推理量可能很少。</p>';
 }else s+='<p>暂无能单独归到对话采样的完整记录。</p>';
 const mixed=q.unattributed;
 if(mixed?.samples){
  s+='<h3>用途未核实的计量</h3>'+line('有推理计量',mixed.usageSamples+' / '+mixed.samples+' 条');
  if(mixed.usageSamples)s+=line('合计推理 token',textNum(mixed.reasoning))+line('其中计量为零',mixed.zeros+' 条');
  s+='<p>这部分属于本轮，可能含压缩操作。未计入上面的对话采样，也不用于判定降级。</p>';
 }
 s+='<h3>本轮上下文</h3>'+line('开始时的窗口',q.window?textNum(q.window)+' tokens':'未记录');
 if(q.previousWindow)s+=line('上一轮开始时',textNum(q.previousWindow)+' tokens');
 s+=line('已观察到的压缩',q.compactions+' 次');
 s+='<p>只对照本分支相邻的同型号、同档位记录。窗口大小来自客户端，压缩次数来自完成事件。两者均无法证明丢失了哪条指令。</p>';
 return s;
}
function render(d){
 treeView(d);
 const idx=d.turns.findIndex(t=>t.id===d.turn),t=d.turns[idx];
 const active=d.nodes.find(n=>n.id===d.active),latest=d.latest||{},b=d.behavior||{};
 const val=(s,missing='未记录')=>s?'<span class="value">'+esc(s)+'</span>':'<span class="muted">'+esc(missing)+'</span>';
 const row=(label,right)=>'<div class="row"><span class="role">'+esc(label)+'</span>'+right+'</div>';
 const branch=d.active!==d.root;
 const absent=!latest.report&&latest.kind==='unknown'&&latest.status==='未回报';
 const waiting=d.channel?.online&&!d.channel?.received;
 const why=absent&&!d.channel?.online?'本次连接未接入诊断。可先核对本地设置与发送记录。':
  absent&&waiting?'采集器已启动，正在等首个 WebSocket 或 SSE 事件。':
  absent&&d.pending?'这次请求还在进行，完成后再核对服务端声明。':
  absent?'通道已有事件，这条请求还没有可匹配的型号声明。':latest.why;
 const headline=absent?{...latest,status:!d.channel?.online?'诊断未连接':waiting?'等首个事件':d.pending?'等待回报':'未回报'}:latest;
 let det='<div class="row headline"><b>'+esc(branch?active?.name||'子代理':d.background?'后台任务':'主对话')+' · '+(round?'第 '+(t?.num??'—')+' 轮':'最新请求')+'</b>'+status(headline)+'</div>';
 const baselineEffort=branch?d.rootEffort:d.effort;
 det+=row(branch?'所属主轮配置':'本轮配置',val(d.expected,'未知')+(baselineEffort?'<span class="effort">'+esc(baselineEffort)+'</span>':''));
 if(branch&&d.effort&&d.effort!==baselineEffort)det+=row('本分支推理设置',val(d.effort));
 const unclear=latest.kind==='scope';
 const sent=d.checks?.attemptModels;
 det+=unclear&&sent?.length?row('本轮发送前记录',val(sent.join('、'))):row('客户端请求',val(latest.configured||unclear?'':latest.model));
 det+=row('服务端回报',val(latest.report,unclear?'未能归属':absent&&d.pending&&d.channel?.online?'等待回报':'未回报'));
 if(d.rootTurn)det+=row('所属主对话','<button id="jump" class="plain">第 '+d.rootTurn+' 轮 '+icon('right')+'</button>');
 det+='<div class="note">'+icon('info')+'<span>'+esc(why||'暂无可核实的响应。')+'</span></div>';
 det+=modelChecks.card(d);
 if(d.notes?.length)det+=d.notes.filter(n=>!(d.checks?.lower?.length&&n.startsWith('本轮较早的请求有降级记录'))&&
    !(d.checks?.state==='unknown'&&d.diagnostics?.unattributed?.samples&&n.includes('条记录无法排除压缩用途'))).map(n=>'<div class="alarm">'+esc(n)+'</div>').join('');
 const q=d.diagnostics;
 const audit=q?.samples!=null?'<button class="row fingerprint" id="resources"><span>推理与上下文</span><span>'+esc(resourceSummary(q))+icon('right')+'</span></button>':'';
 det+='<div class="diagnosis"><button class="row fingerprint" id="coverage" aria-label="查看诊断覆盖率"><span>'+esc(channel(d))+'</span><b>'+esc(coverage(d))+icon('right')+'</b></button>'+audit+'<button class="row fingerprint" id="behavior"><span>本地行为分析</span><span>'+esc(b.label||'样本不足')+icon('right')+'</span></button></div>';
 html('detail',det);
 if($('checkNow'))$('checkNow').onclick=()=>modelChecks.show(snap);
 modelChecks.update(d);
 if($('jump'))$('jump').onclick=()=>select(d.root,d.rootKey||'');
 $('coverage').onclick=review;
 if($('resources'))$('resources').onclick=()=>showDrawer('推理与上下文',resourceDetails(d));
 if($('drawer').open&&$('drawTitle').textContent==='推理与上下文')html('drawBody',audit?resourceDetails(d):'<p>暂无可归属的记录。</p>');
 $('behavior').onclick=()=>showDrawer('本地行为分析','<h3>'+esc(b.label||'样本不足')+'</h3><p>'+esc(b.why||'这轮没有可比较的完整回答。')+'</p>'+(b.score!=null?'<p>偏离分数 '+b.score+'，参照阈值 '+b.threshold+'。连续偏离 '+b.streak+' 份，候选窗口 '+b.needed+' 份。</p>':'')+
 '<h3>仅在生成后分析</h3><p>'+(d.finalRow?'最终消息编号与第 '+d.finalRow+' 条响应相符。':'没有将最终文字归入某一次响应。')+'每轮只用同一分支的最终回答。过滤短答、复述、引用和代码占比过高的内容，按任务与模型配置分组。未通过独立校准前，不据此报警。</p><h3>本轮可见范围</h3><p>'+esc(coverage(d))+'。'+esc(channel(d))+'。配对率只反映已见的响应计量记录，不能换算成降级率。</p>');
 $('roundbar').hidden=!t;
 if(t){
  $('roundlabel').textContent='第 '+t.num+' 轮 · '+(flag[t.state]||'已记录');
  $('roundlabel').title=stamp(t.start,true);$('older').disabled=idx>=d.turns.length-1;$('newer').disabled=idx<=0;$('latest').hidden=!round;
 }
 if($('drawer').open&&$('drawTitle').textContent==='发送日志')html('drawBody',sends(d));
 const rows=d.requests||[];$('stats').textContent=rows.length+' 条响应'+(d.loading?' · 读取中':'');
 let list=rows.map((q,i)=>{
  const id=String(i),isOpen=id===openRow;
  const more='输入 '+textNum(q.inp)+'　输出 '+textNum(q.out)+'　其中推理 '+textNum(q.reason);
  const dec=q.decision||{status:'未回报',level:'unknown'};
  let evidence=esc(dec.why||'暂无判定。');
  if(q.report)evidence+='<br>已按响应编号匹配'+(q.carrier==='header'?'事件头':'完成对象')+'，回报 '+esc(q.report)+'。';
  if(q.report&&q.traceSource)evidence+='<br>来源　客户端已保存的入站日志 · '+esc(q.traceSource);
  if(q.parameterConflict)evidence+='<br>同一次完成响应的参数回报冲突，已忽略这些参数。';
  if(q.reportedEffort)evidence+='<br>推理档位　分支设置 '+esc(d.effort||'未知')+' · 回报 '+esc(q.reportedEffort)+(q.effortDelta==='lower'?'（回报较低）':'');
  if(q.outputLimit)evidence+='<br>回报的输出上限　'+textNum(q.outputLimit)+' tokens（含推理）';
  if(q.serviceTier)evidence+='<br>服务层级　'+esc(q.serviceTier)+'，不代表能力档位。';
  if(q.stopReason)evidence+='<br>未完成原因　'+esc(q.stopReason);
  if(q.reasoningMode)evidence+='<br>推理执行模式　'+esc(q.reasoningMode);
  if(q.reasoningContext)evidence+='<br>可用推理项范围　'+(q.reasoningContext==='current_turn'?'仅本轮':'含可用的先前轮次')+'，不等同于对话记忆。';
  if(q.imageCompression)evidence+='<br>图像上下文压缩设置　'+esc(q.imageCompression);
  if(q.removedReasons?.length)evidence+='<br>推理项移除原因　'+q.removedReasons.map(esc).join('、')+'。移除可能来自常规轮次边界。';
  if(q.cacheReason){
   const names={reasoning_effort_changed:'推理档位变化',context_compacted:'上下文压缩',tools_changed:'工具集合变化',service_tier_changed:'服务层级变化',verbosity_changed:'详略设置变化',text_format_changed:'输出格式变化',input_changed:'输入变化',prompt_cache_key_changed:'缓存键变化'};
   evidence+='<br>缓存诊断原因　'+esc(names[q.cacheReason]||q.cacheReason)+(q.cacheComparedTo?'（与第 '+q.cacheComparedTo+' 条比较）':'（未核实比较对象）');
  }
  if(q.changedFrom){
   const labels={reasoningMode:'推理执行模式',reasoningContext:'推理项范围',reportedEffort:'推理档位',outputLimit:'输出上限'};
   for(const [k,v] of Object.entries(q.changedFrom))evidence+='<br>较上一条同名响应 · '+esc(labels[k])+'　'+esc(v)+' → '+esc(q[k]);
  }
  if(q.finalLinked)evidence+='<br>消息编号已核实，这条响应包含本轮最终回答。';
  if(q.toolLinked)evidence+='<br>完成响应中的工具条目编号与本轮采样记录唯一对应。';
  if(q.configurationPresent)evidence+='<br>有配置指纹。'+(q.configurationChanged?'本分支同名响应的配置指纹有变，不能据此断定模型更换。':'其数值不用于认定模型身份。');
  if(q.attempt)evidence+='<br>该请求第 '+q.attempt+' 次尝试。';
  if(q.engine)evidence+='<br>响应级引擎标识　'+esc(q.engine);
  if(q.cache)evidence+='<br>缓存诊断　'+esc(q.cache);
  if(q.changedRaw&&!q.change)evidence+='<br>模型变化信号缺少可核实的同名基线。';
  if(q.mismatch)evidence+='<br>服务端报告推理项不兼容。';
  if(dec.sourceUrl)evidence+='<br>依据　'+esc(dec.sourceUrl);
  const desc=q.report&&dec.kind!=='downgrade'&&dec.kind!=='route'?'<span class="fig reported">'+esc(q.report)+'</span>':'';
  return '<button class="grid item" data-row="'+id+'" aria-expanded="'+isOpen+'"><span class="num">'+(i+1)+'</span><time>'+stamp(q.at)+'</time><span class="fig">'+asText(q.client)+'</span><span>'+desc+status(dec)+'</span></button>'+
   (isOpen?'<div class="meta">'+stamp(q.at,true)+' · 响应计量记录<br>'+more+'<br>'+evidence+'</div>':'')
 });
 if(d.pending)list.push('<div class="grid item pending"><span class="num">···</span><time>'+stamp(d.pending)+'</time><span class="fig">'+asText(d.pendingModel)+'</span><span>等待回报</span></div>');
 if(newFirst)list.reverse();
 html('events','<div class="grid thead"><span>序号</span><span>时间</span><span>客户端请求</span><span>回报与判定</span></div>'+(list.join('')||'<div class="empty">'+(d.noRecord?'这轮没有可读取的记录':d.loading?'正在读取历史记录…':'等待本轮响应记录')+'</div>'));
 $('update').textContent=stamp(d.at)+' 更新';
}
async function refresh(force=false){
 if(!ready||needChoice||document.hidden&&!force||paused&&!force)return;
 if(working){if(force)next=true;return}
 working=true;const v=version;
 try{
  const q=new URLSearchParams({thread,round,follow:follow?'1':'0'});
  const res=await fetch('/api/live?'+q,{headers:{'X-Panel':key},cache:'no-store',signal:AbortSignal.timeout(5500)});
  if(!res.ok)throw new Error(res.status===403?'请从 Codex 中重新打开监控标签页。':'暂时无法读取本机记录，正在重连。');
  const d=await res.json();if(v!==version)return;if(d.problem&&shortcut){await chooseThread('unavailable');return}if(d.problem){snap=null;html('tree','');html('detail','');html('events','');$('stats').textContent='';$('roundbar').hidden=true;state('未连接',true);error(d.problem);return}
  if(snap?.root!==d.root)archiveOpen=false;
  if(snap?.turn!==d.turn)openRow=null;
  snap=d;if(!follow)thread=d.active;success=Date.now();
  error(d.unavailable?'部分本机记录暂时不可读，正在重试。':'');state(paused?'已暂停':'实时',paused);render(d);
 }catch(err){if(v!==version)return;state('未连接',true);snap=null;html('tree','');html('events','');html('detail','');$('stats').textContent='';$('roundbar').hidden=true;error(err.message?.startsWith('请从')?err.message:'本机数据暂不可用，正在重连。')}
 finally{working=false;if(next){next=false;refresh(true)}}
}
$('pause').onclick=()=>{paused=!paused;$('pause').innerHTML=icon(paused?'play':'pause');$('pause').title=paused?'继续刷新':'暂停刷新';$('pause').setAttribute('aria-label',$('pause').title);state(paused?'已暂停':'连接中',paused);if(!paused)refresh(true)};
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!paused)refresh(true)});
async function chooseThread(mode){
 needChoice=true;thread='';round='';state('请选择对话',true);
 const notes={windows:'选择要查看的本地对话。若列表为空，请先在 Codex 完成一次本地对话。',access:'当前窗口标识不可读，请选择对话。',ambiguous:'有多个同名对话，请核对时间后选择。',conflict:'窗口标识不一致，请选择对话。',nonlocal:'当前页面没有本机 Codex 记录，请选择对话。',unavailable:'当前对话暂不可读，请选择其他对话。'};
 const note=notes[mode]||'未能唯一识别当前对话。新对话有本机记录后即可识别。';
 html('detail','<div class="empty">'+esc(note)+'</div>');html('events','');html('tree','');$('stats').textContent='';$('roundbar').hidden=true;
 const r=await fetch('/api/choices',{headers:{'X-Panel':key},cache:'no-store',signal:AbortSignal.timeout(5000)});
 if(!r.ok)throw new Error();
 const content=await r.json();
 if(!needChoice)return;
 snap={roots:content.roots||[],root:'',active:'',turns:[],nodes:[]};
 $('pick').click();
 $('drawTitle').textContent='选择当前对话';
 const notice=document.createElement('p');notice.textContent=note;
 $('drawBody').prepend(notice);
 $('filter').placeholder='按对话名称搜索';
 $('filter').setAttribute('aria-label','按对话名称搜索');
}
async function launch(){
 if(shortcut){
  try{
   let match='unknown';
   if(key){
    if(!/^hk[.][A-Za-z0-9_-]{43}$/.test(key))throw new Error();
    const request=key.slice(3);key='';
    const res=await fetch('/api/shortcut',{headers:{'X-Panel-Launch':request},cache:'no-store',signal:AbortSignal.timeout(5000)});
    if(!res.ok)throw new Error();
    const grant=await res.json();
    key=grant.session;thread=grant.thread||'';match=grant.match;
    try{sessionStorage.setItem('monitor-tab',key);sessionStorage.setItem('monitor-selection',thread)}catch{}
   }else{
    key=sessionStorage.getItem('monitor-tab')||'';
    thread=sessionStorage.getItem('monitor-selection')||'';
   }
   if(!key||!key.startsWith('monitor-v1.'))throw new Error();
   ready=true;
   if(!/^[a-f0-9]{20}$/.test(thread))await chooseThread(match);
  }catch{
   ready=false;state('请重新打开',true);error(windowsPanel?'请从开始菜单重新打开监控面板。':'快捷入口已过期或暂不可用。在当前对话再按一次 ⌥M。');return
  }
 }
 refresh(true);setInterval(()=>refresh(),1250);
}
modelChecks.bind();
launch();
