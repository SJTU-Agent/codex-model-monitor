'use strict';
const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('assert');
const dir=path.resolve(__dirname,'..'),assets=path.join(dir,'runtime/inside');
const {snapshot,coverage}=require('./example.cjs');
let finish=false,failed=false,pending=false,mixed=false;
fs.mkdirSync(path.join(dir,'build'),{recursive:true});
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args:['--disable-background-networking','--disable-default-apps','--disable-sync','--disable-extensions','--no-first-run']});
 let failures=[],external=0;
 try{
 const p=await browser.newPage({viewport:{width:398,height:828},deviceScaleFactor:2,timezoneId:'Asia/Shanghai',colorScheme:'light',locale:'zh-CN'});
 p.setDefaultTimeout(15000);
 p.on('pageerror',e=>failures.push(e.message.slice(0,150)));
 const base='http://127.0.0.1:11001';
 await p.route('**/*',r=>{
   let url=new URL(r.request().url());if(url.origin!==base){external++;return r.abort()}
   if(url.pathname==='/api/coverage')return r.fulfill({json:coverage()});
   if(url.pathname==='/api/live'){
    assert.strictEqual(r.request().headers()['x-panel'],'dummy');
    if(failed)return r.fulfill({status:503,body:'{}'});
    const data=snapshot(url.searchParams.get('thread'),url.searchParams.get('round'),finish,pending);
    if(mixed){
     data.diagnostics={window:128000,compactions:1,reasoning:null,usageSamples:0,samples:0,
       zeros:0,effortSamples:0,unattributed:{samples:5,usageSamples:4,reasoning:39,zeros:1}};
     data.coverage={total:0,linked:0};data.checks.total=0;data.checks.usageModels=[];
     data.latest={...data.latest,kind:'scope',status:'用途未核实',report:''};
     data.requests=Array.from({length:5},(_,i)=>({...data.requests[0],report:i===0?'Model B':'',
       unclearPurpose:true,decision:data.latest}));
    }
    return r.fulfill({json:data});
   }
   const a=url.pathname==='/'?'index.html':url.pathname.slice(1);
   assert(['index.html','mark.svg','screen.css','ui.js','checks.js'].includes(a));
   return r.fulfill({path:path.join(assets,a)});
 });
 await p.goto(base+'/#dummy');
 const l=q=>p.locator(q);
 const has=async(q,v)=>{await l(q).filter({hasText:v}).first().waitFor({state:'visible'})};
 const snap=async(n,w,h,mode)=>{
   await p.emulateMedia({colorScheme:mode});await p.setViewportSize({width:w,height:h});
   await p.evaluate(async()=>{await document.fonts.ready;await new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)))});
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow');
   await p.screenshot({path:path.join(dir,'build/'+n+'.png'),animations:'disabled'});
 };
 await has('.headline','名称一致');
 assert.strictEqual(await l('.branch').count(),2);
 assert.strictEqual(await l('.history .node').count(),0);
 await has('#events [data-row="1"]','降智到 Model B');
 await has('#checkNow','第 2 条响应回报较低档型号');
 await l('#checkNow').click();await has('#drawBody','回报较低档型号');
 await has('#drawBody','第 2 条');await has('#drawBody','3 / 3');
 await l('#close').click();await has('.headline','名称一致');
 await has('#resources','压缩 1 次');
 await snap('inside',412,952,'light');
 await l('#resources').click();await has('#drawBody','128,000');await has('#drawBody','93');
 await snap('resources',412,952,'light');await l('#close').click();
 await l('#events [data-row="0"]').click();await has('.meta','8,192');await has('.meta','先前轮次');await l('#events [data-row="0"]').click();
 await snap('inside-wide',710,740,'light');
 await l('.branch .node').first().click();await has('.headline','代码审查');
 await has('.headline','降智到 Model B');await snap('inside-child',412,952,'dark');await snap('narrow',325,810,'dark');
 await l('#jump').click();await has('.headline','主对话 · 第 2 轮');
 await l('#latest').click();await has('.headline','最新请求');
 await l('#events [data-row="1"]').click();await has('.meta','响应编号');
 await l('#order').click();assert.strictEqual(await l('#events .item').first().getAttribute('data-row'),'0');
 await l('#older').click();await has('.headline','第 1 轮');await has('.headline','降智到');
 await l('#newer').click();await has('.headline','第 2 轮');
 await l('#latest').click();await has('.headline','最新请求');
 finish=true;await p.waitForFunction(()=>document.querySelectorAll('.branch').length===1);
 await l('#toggleHistory').click();await has('.branches','代码审查');await l('.branches .node').first().click();
 await has('.headline','代码审查');await has('.headline','降智到 Model B');
 await l('#tree>.node').click();await has('.headline','主对话');
 pending=true;await has('.headline','等待回报');await has('.pending','等待回报');
 await l('#sendLog').click();await has('#drawBody','记忆任务');await has('#drawBody','WebSocket');await l('#close').click();
 await l('#coverage').click();await has('#drawBody','3 / 3 条已配对');await has('#drawBody','1 / 1 条已配对');await l('#close').click();
 await l('#behavior').click();await has('#drawBody','最终回答');await l('#close').click();
 pending=false;await l('#pick').click();await l('#filter').fill('文档整理');await l('#picklist button').click();
 await has('#tree','文档整理');await has('#detail','未回报');assert.strictEqual(await l('.branch').count(),0);
 mixed=true;await has('#resources','压缩 1 次');
 await has('#coverage','5 条待归属');await has('#checkNow','降智未知');
 await has('#detail','本轮发送前记录');
 await l('#checkNow').click();await has('#drawBody','另有 5 条用途未核实');
 await has('#drawBody','1 / 5');await has('#drawBody','39 tokens');await has('#drawBody','Model B');
 assert.doesNotMatch(await l('#drawBody').innerText(),/降智到|0 \/ 0/);
 await l('#close').click();
 await l('#resources').click();await has('#drawBody','用途未核实的计量');await has('#drawBody','4 / 5 条');
 assert.doesNotMatch(await l('#drawBody').innerText(),/0 \/ 0/);
 await l('#close').click();mixed=false;
 await l('#pause').click();await has('#status','已暂停');await l('#pause').click();await has('#status','实时');
 failed=true;await has('#status','未连接');assert.strictEqual(await l('.headline').count(),0);
 failed=false;await has('#status','实时');await has('#tree','文档整理');
 assert.deepStrictEqual(failures,[]);assert.strictEqual(external,0);
 console.log('PASS: desktop pane layout, branches, exact root, delayed updates, pending reset, history, conversations, pause, failure/recovery, no external page requests')
 }catch(e){console.log('page errors',failures);throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,480));process.exitCode=1})
