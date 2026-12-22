const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url'), path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
     args:['--disable-background-networking','--disable-default-apps','--disable-sync','--disable-extensions','--no-first-run']});
 try{
  const p=await browser.newPage({viewport:{width:410,height:860}});
  const errors=[],external=[];
  p.setDefaultTimeout(15000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{if(!r.url().startsWith('file:'))external.push(r.url())});
  const demo=path.join(__dirname,'../demo.html');
  const fs=require('node:fs');
  assert(fs.readFileSync(demo).equals(fs.readFileSync(path.join(__dirname,'../build/demo.html'))),
    'Refresh the bundled demo with make demo && cp build/demo.html demo.html');
  await p.goto(pathToFileURL(demo).href);
  await p.locator('#status').filter({hasText:'离线'}).waitFor();
  await p.locator('#checkNow').click();
  assert.match(await p.locator('#drawBody').innerText(),/第 2 条/);
  assert.equal(await p.locator('[data-check=fingerprint]').count(),0);
  await p.locator('#close').click();
  await p.locator('#resources').click();
  assert.match(await p.locator('#drawBody').innerText(),/本轮上下文/);
  await p.locator('#close').click();
  await p.locator('.branch .node').first().click();
  await p.locator('.headline').filter({hasText:'代码审查'}).waitFor();
  await p.locator('#jump').click();
  await p.locator('.headline').filter({hasText:'主对话'}).waitFor();
  await p.locator('#pick').click();
  await p.locator('#picklist button').last().click();
  await p.locator('#tree').filter({hasText:'文档整理'}).waitFor();
  assert.deepStrictEqual(errors,[]);
  assert.deepStrictEqual(external,[]);
  console.log('PASS: file-only interactive demo, no remote requests');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
