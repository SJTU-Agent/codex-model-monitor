// Test only the locally installed presentation logic with synthetic data.
const fs=require('node:fs'), path=require('node:path'), os=require('node:os'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=process.argv.includes('--source')?path.resolve(__dirname,'../runtime/inside'):path.join(os.homedir(),'.codex','model-guard','inside');
const js=fs.readFileSync(path.join(root,'ui.js'),'utf8');
assert(js===fs.readFileSync(path.resolve(__dirname,'../runtime/inside/ui.js'),'utf8'));
assert(!js.includes('从原版图标启动为普通模式'));
const block=(from,to)=>{const i=js.indexOf(from),j=js.indexOf(to,i);assert(i>=0&&j>i);return js.slice(i,j)};
const source=block('const esc=','let key=')+block('function channel(',"$('info').onclick")+block('async function review()','function treeView(');
let result,raw,opened,title;
const ctx=vm.createContext({key:'fixture',AbortSignal,
    fetch:async (u,opt)=>{assert.equal(u,'/api/coverage');return {ok:true,json:async()=>raw}},
    $:id=>id==='drawer'?{open:opened}:{textContent:title},
    html:(k,s)=>{assert.equal(k,'drawBody');result=s},
    showDrawer:(k,s)=>{title=k;opened=true;result=s}});
vm.runInContext(source,ctx);
async function test(object,exp,denied){
    raw=object;
    await ctx.review();
    assert(result.includes(exp),JSON.stringify([exp,result]));
    assert(!result.includes(denied));
}
(async()=>{
    for(const [state,expected] of [['armed','原图标已设置'],['version','客户端版本已变化'],['unset','原图标尚未设置'],['other','其他启动设置'],['disabled','原图标诊断已关闭'],['unavailable','启动设置暂不可读'],[undefined,'普通模式']]){
        await test({online:false,icon:state},expected,'已收到事件');
        assert(result.includes('当前没有诊断心跳'))
    }
    const data={online:true,received:false,at:10,start:5,roles:{},skipped:0,drops:0,unresolved:0,rawComplete:0};
    await test(data,'等待首个事件','原图标已设置');
    for(const type of ['SSE','WS']){
        await test({...data,transport:type,received:true,roles:{main:{total:5,linked:3},child:{total:2,linked:1}}},(type==='WS'?'WebSocket':type)+' 已收到事件','原图标已设置');
        assert(result.includes('3 / 5 条已配对')&&result.includes('1 / 2 条已配对'));
    }
    console.log('10 installed diagnostic display states passed')
})().catch(e=>{console.error(e);process.exit(1)});
