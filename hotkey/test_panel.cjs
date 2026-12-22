// Only an isolated copy of the local panel with a disposable test HOME.
// No access to the real desktop application, user profile or chats.
const { chromium }=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const t=JSON.parse(fs.readFileSync(0,'utf8')), origin='http://127.0.0.1:'+t.port;
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args:['--disable-background-networking','--disable-default-apps','--disable-sync','--disable-extensions','--no-first-run']});
 let external=0,fail=0,bodies=0,seenAssets=0;
 try{
 const c=await browser.newContext({viewport:{width:403,height:735},locale:'zh-CN'});
 await c.route('**/*',r=>{
   const req=r.request(),u=new URL(req.url());
   if(u.origin!==origin){external++;return r.abort()}
   if(req.postData()||req.method()!=='GET'||u.search.length>120)bodies++;
   if(u.pathname.startsWith('/modeltrace-'))seenAssets++;
   return r.continue()
 });
 async function use(ticket){
    const p=await c.newPage();
    p.on('pageerror',()=>fail++);
    p.setDefaultTimeout(15000);
    await p.goto(origin+'/?view=shortcut#hk.'+ticket,{waitUntil:'domcontentloaded'});
    return p
 }
 const has=async(p,q,text)=>p.locator(q).filter({hasText:text}).first().waitFor({state:'visible'});
 const main=await use(t.one);
 await has(main,'#tree>.node','焦点对话');
 await has(main,'#detail','model-test-flagship');
 assert(!main.url().includes(t.one));
 assert(!await main.evaluate(()=>localStorage.getItem('codex-panel-key')));
 await main.reload();await has(main,'#tree>.node','焦点对话');
 await has(main,'.branch','本地分支');
 await main.locator('#coverage').click(); await has(main,'#drawBody','WebSocket 已收到事件');
 await main.locator('#close').click();
 await main.locator('#checkNow').click();
 await has(main,'#drawBody','实际分配上限');
 await main.locator('[data-check=history]').click();
 await has(main,'#drawBody','主轮与分支档位不同');
 await main.locator('.check-history').click();
 await has(main,'.headline','本地分支');
 await has(main,'#checkNow','分支设置不同');
 await main.locator('#jump').click();
 await has(main,'.headline','主对话');
 assert.equal(seenAssets,0);
 await main.locator('#checkNow').click();
 await main.locator('[data-check=fingerprint]').click();
 const samples=main.locator('.sample');
 await samples.first().fill('invalid');
 await main.locator('#runScore').click();
 await has(main,'#score','请检查');
 const array=i=>JSON.stringify(Array.from({length:320},(_,n)=>(n*57+i*41)%355+1));
 for(const k of [0,1,2])await samples.nth(k).fill(array(0));
 await main.locator('#runScore').click();
 await has(main,'#score','样本重复');
 assert.equal(seenAssets,0);
 for(const k of [1,2])await samples.nth(k).fill(array(k));
 await main.locator('#runScore').click();
 await has(main,'#score','参考库未收录');
 assert.equal(seenAssets,2);
 await main.locator('#close').click();
 await main.waitForFunction(()=>!document.querySelector('.sample'));
 const other=await use(t.two);
 await has(other,'#tree>.node','较新后台工作');
 await has(other,'#detail','model-test-small');
 assert.equal(await other.locator('body').getByText('焦点对话',{exact:true}).count(),0);
 for(const k of ['ambiguous','unknown','noAX']){
    const p=await use(t[k]);await has(p,'#drawTitle','选择当前对话');
    assert.equal(await p.locator('#tree .node').count(),0);
    assert.equal(await p.locator('.headline').count(),0);
    await p.locator('#filter').fill('焦点对话');
    await p.locator('#picklist button').click();
    await has(p,'#tree>.node','焦点对话');
    await p.close();
 }
 const copy=await use(t.one);await has(copy,'#error','快捷入口已过期');
 assert.equal(await copy.locator('#tree .node').count(),0);
 const child=await use(t.child);
 await has(child,'.headline','本地分支');
 await has(child,'#tree>.node','焦点对话');
 await has(main,'#tree>.node','焦点对话');
 assert.equal(external,0);assert.equal(fail,0);assert.equal(bodies,0);
 const basic=await c.newPage();
 await basic.goto(origin+'/?t='+t.expected+'#'+t.legacy);
 await has(basic,'#tree>.node','焦点对话');
 assert(!basic.url().includes(t.legacy));
 assert(!await basic.evaluate(()=>localStorage.getItem('codex-panel-key')));
 const skill=await use(t.skill);
 await has(skill,'#tree>.node','焦点对话');
 await skill.reload();await has(skill,'#tree>.node','焦点对话');
 assert(!await skill.evaluate(()=>localStorage.getItem('codex-panel-key')));
 const d=await c.newPage();
 await d.route('**/api/live?*',async route=>{
    const res=await route.fetch();const obj=await res.json();
    obj.latest={kind:'unknown',level:'unknown',status:'未回报',model:'model-test-flagship',report:''};
    obj.pending=0;obj.channel={online:false};await route.fulfill({json:obj});
 });
 await d.goto(origin+'/?view=shortcut#hk.'+t.offline);await has(d,'.headline','诊断未连接');await has(d,'#detail','本次连接未接入诊断');
 assert(await d.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 const supported=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../runtime/inside/modeltrace-bank.json'),'utf8')).models[0].id;
 const e=await c.newPage();
 await e.route('**/api/live?*',async route=>{
    const service=await route.fetch(), obj=await service.json();
    obj.client=supported;obj.expected=supported;
    await route.fulfill({json:obj});
 });
 await e.goto(origin+'/?view=shortcut#hk.'+t.scoring);
 await e.locator('#checkNow').click();await e.locator('[data-check=fingerprint]').click();
 for(const k of [0,1,2])await e.locator('.sample').nth(k).fill(array(k));
 await e.locator('#runScore').click();
 await e.locator('#score').filter({hasText:/参考库未能可靠归类|样本更接近/}).waitFor();
 await e.locator('[data-check=back]').click();
 await has(e,'#drawTitle','本轮检测');assert.equal(await e.locator('.sample').count(),0);
 assert.equal(bodies,0);
 assert.equal(external,0);assert.equal(fail,0);
 console.log('panel PASS: direct focus, branches, different actual thread, duplicate/unknown/no permission picker, reload, replay rejected, regular skill, offline reason, zero external page requests');
 }finally{await browser.close()}
})().catch(e=>{console.error('panel assertion failed',e.name, String(e.message).split('Call log:')[0].replace(/http[^ ]*/g,'[fixture]').slice(0,170));process.exit(1)});
