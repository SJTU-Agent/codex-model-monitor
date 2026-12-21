// Only an isolated copy of the local panel with a disposable test HOME.
// No access to the real desktop application, user profile or chats.
const { chromium }=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const t=JSON.parse(fs.readFileSync(0,'utf8')), origin='http://127.0.0.1:'+t.port;
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args:['--disable-background-networking','--disable-default-apps','--disable-sync','--disable-extensions','--no-first-run']});
 let external=0,fail=0;
 try{
 const c=await browser.newContext({viewport:{width:403,height:735},locale:'zh-CN'});
 await c.route('**/*',r=>{if(new URL(r.request().url()).origin!==origin){external++;return r.abort()}return r.continue()});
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
 assert.equal(external,0);assert.equal(fail,0);
 const basic=await c.newPage();
 await basic.goto(origin+'/?t='+t.expected+'#'+t.legacy);
 await has(basic,'#tree>.node','焦点对话');
 assert(!basic.url().includes(t.legacy));
 const d=await c.newPage();
 await d.route('**/api/live?*',async route=>{
    const res=await route.fetch();const obj=await res.json();
    obj.latest={kind:'unknown',level:'unknown',status:'未回报',model:'model-test-flagship',report:''};
    obj.pending=0;obj.channel={online:false};await route.fulfill({json:obj});
 });
 await d.goto(origin+'/?t='+t.expected);await has(d,'.headline','诊断未连接');await has(d,'#detail','本次连接未接入诊断');
 assert(await d.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.equal(external,0);assert.equal(fail,0);
 console.log('panel PASS: direct focus, branches, different actual thread, duplicate/unknown/no permission picker, reload, replay rejected, regular skill, offline reason, zero external page requests');
 }finally{await browser.close()}
})().catch(e=>{console.error('panel assertion failed',e.name, String(e.message).split('Call log:')[0].replace(/http[^ ]*/g,'[fixture]').slice(0,170));process.exit(1)});
