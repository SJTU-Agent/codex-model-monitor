// All identities, messages, counts and events are invented for the offline demo.
const main='1'.repeat(20),child='2'.repeat(20),child2='3'.repeat(20),done='4'.repeat(20),other='5'.repeat(20);
const latest='a'.repeat(20),old='b'.repeat(20),now=1797877620;
const A='Model A',B='Model B';
const same={model:A,report:A,status:'名称一致 · 降级未知',level:'match',kind:'same',why:'请求名与回报名一致，底层引擎和降级状态仍未知。'};
const down={model:A,report:B,status:'降智到 '+B,level:'down',kind:'downgrade',why:'示例中的型号目录把 B 列为较低档位。'};
const empty={model:A,report:'',status:'未回报',level:'unknown',kind:'unknown',why:'缺少与本次响应唯一对应的服务端声明。'};
const m={id:main,name:'示例对话 · 修改登录流程',turns:2,active:true,...same};
const x={id:child,parent:main,name:'代码审查',turns:1,active:true,...down};
const y={id:child2,parent:main,name:'测试用例',turns:1,active:true,...empty};
const d={id:done,parent:main,name:'依赖分析',turns:1,active:false,...down};
const o={id:other,name:'示例对话 · 文档整理',turns:1,active:false,...empty};
const turns=[{id:latest,num:2,state:'inProgress',start:now-100},{id:old,num:1,state:'completed',start:now-500}];
const row=(v,i)=>({at:now-120+40*i,inp:421,out:121,reason:31,client:A,report:v.report,reportedEffort:v.report?'high':'',reasoningContext:v.report?'all_turns':'',serviceTier:v.report?'default':'',outputLimit:v.report?8192:null,decision:v,carrier:'body'});
function snapshot(t,r,finish=false,pending=false){
 const nodes=[m,{...x,active:!finish},y,d];
 const alt=t===other;const c=t===child||t===done||t===child2;
 const current=alt?o:c?nodes.find(n=>n.id===t):m;
 const state=alt||current.id===child2?empty:c||r===old?down:pending?empty:same;
 const rows=alt||c||r===old?[row(state,1)]:[row(same,0),row(down,1),row(same,2)];
 return {at:now,revision:'r2',channel:{online:true,received:true,transport:'WS',drops:0},turns:c||alt?[{...turns[1],state:current.active?'inProgress':'completed'}]:turns,rootEffort:c?'high':'',expected:A,effort:'high',client:A,requests:rows,
  root:alt?other:main,active:current.id,nodes:alt?[o]:nodes,turn:c||alt||r===old?old:latest,rootKey:c?latest:'',rootTurn:c?2:null,
  roots:[{...m,at:now,children:3},{...o,at:now-123}],latest:state,pending:pending?now:0,pendingModel:A,
  notes:rows.length>1?['本轮较早的请求有降级记录，详见对应行。']:[],coverage:{total:rows.length,linked:rows.filter(v=>v.report).length,conflicts:0},
  diagnostics:{window:128000,compactions:rows.length>1?1:0,reasoning:rows.length*31,usageSamples:rows.length,samples:rows.length,zeros:0,effortSamples:rows.filter(x=>x.report).length},
  checks:{state:rows.some(x=>x.report===B)?'lower':'unknown',level:rows.some(x=>x.report===B)?'down':'unknown',
   label:rows.some(x=>x.report===B)?'降智到 '+B:'降智未知',lower:rows.map((x,i)=>x.report===B?i+1:0).filter(Boolean),
   attemptModels:[A],steps:{high:4},usageModels:[A],linked:rows.filter(x=>x.report).length,total:rows.length},
  behavior:{label:current.active&&(c||r!==old)?'待最终回答':'样本不足',why:'使用模拟数据演示，不进行文字分析。'},
  attempts:[{at:now,kind:'sampling',n:1,client:A}],jobs:[{at:now-400,label:'记忆任务',model:B}],sends:[{at:now,client:A,transport:'WebSocket'}]}
}

function coverage(){
 return {online:true,received:true,transport:'WS',start:now-600,at:now,rawComplete:4,unresolved:0,roles:{main:{total:3,linked:3,lower:1,different:1},child:{total:1,linked:1,lower:1,different:1}},skipped:0,drops:0}
}
if(typeof module!=='undefined')module.exports={snapshot,coverage};
