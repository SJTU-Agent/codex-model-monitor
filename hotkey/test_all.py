"""Integration/regression tests. New local state, random loopback port, no account."""
from pathlib import Path
import http.client as http,os,sys,sqlite3,time,json,secrets,hashlib,subprocess as sp,threading,concurrent.futures as cf,shutil,socket
HERE=Path(__file__).resolve().parent
W=HERE.parent
sys.path[:0]=[str(HERE),str(W/'tests'),str(W/'tools')]
import route,manage
from fixtures import Lab,A,B,reader
os.umask(0o077)
uuid='10000000-0000-0000-0000-000000000001'
other='20000000-0000-0000-0000-000000000002'
def test():
    orig=os.environ.copy()
    g=Lab()
    os.environ['HOME']=str(g.home.parent)
    f=g.base/'inside';f.mkdir()
    k=g.base/'hotkey';k.mkdir()
    try:
        manage.copy_sources(g.base)
        listener=socket.socket();listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        key=secrets.token_urlsafe(32)
        (f/'private.json').write_text(json.dumps(dict(port=port,key=key,thread=other)))
        cases=[(uuid,'焦点对话'),(other,'较新后台工作'),('c1','同名对话'),('c2','同名对话')]
        for i,(tid,name) in enumerate(cases):
            g.thread(tid,name);g.turn(tid,'u'+str(i),[(tid,B if i==1 else A)],choice=B if i==1 else A,delta=i*10)
            g.frame(tid,B if i==1 else A)
        g.thread('child','本地分支',uuid)
        g.turn('child','cu',[('cu',A)],root='u0',state='inProgress',delta=45,effort='medium')
        g.frame('cu',A)
        g.pre(other,'u1',m=B)
        def M(t,docs=(),ax=True):return {'title':t,'docs':list(docs),'access':ax}
        sel=lambda m:route.choose(m,g.base)
        assert sel(M('焦点对话'))==(uuid,'title')
        assert sel(M('  焦点对话 \u200b'))==(uuid,'title')
        assert sel(M('同名对话'))==('','ambiguous')
        assert sel(M('ChatGPT'))==('','unknown')
        assert sel(M('本地分支'))==('child','title')
        assert sel(M('焦点对话',ax=False))==('','access')
        assert sel(M('ChatGPT',['app://-/local/'+uuid]))==(uuid,'document')
        assert sel(M('ChatGPT',['app://-/index.html#/local/'+uuid+'?source=x']))==(uuid,'document')
        assert sel(M('新对话',['codex://threads/'+uuid]))==(uuid,'document')
        assert sel(M('ChatGPT',['https://other.invalid/local/'+uuid]))==('','unknown')
        assert sel(M('焦点对话',['app://-/c/'+other]))==('','nonlocal')
        assert sel(M('焦点对话',['app://-/local/'+other]))==('','conflict')
        assert sel(M('焦点对话',['app://-/local/'+other,'app://-/local/'+uuid]))==('','conflict')
        g.s.execute("update threads set agent_nickname='工作分支',agent_path='/root/branch_1' where id='child'");g.s.commit()
        assert sel(M('工作分支'))==('child','title')
        assert sel(M('branch_1'))==('child','title')
        assert sel(M('/root/branch_1'))==('child','title')
        nick='client-new-thread:'+other
        hand=sqlite3.connect(g.home/'.codex-global-state.sqlite')
        hand.execute("create table settings(key text, value text)")
        hand.execute('insert into settings values (?,?)',('client-thread-bindings-v1',json.dumps({nick:uuid})))
        hand.commit()
        assert sel(M('Codex',['app://-/local/'+nick]))==(uuid,'document')
        assert sel(M('Codex',['app://-/local/'+nick.replace(':','%3A')]))==(uuid,'document')
        hand.execute('insert into settings values (?,?)',('client-thread-bindings-v1',json.dumps({nick:other})))
        hand.commit()
        assert sel(M('Codex',['app://-/local/'+nick]))==('','nonlocal')
        hand.close()
        print('19 resolution checks passed',flush=True)
        sys.path.insert(0,str(f))
        import service
        service.configure_mac()
        listener.close()
        server=service.Local(('127.0.0.1',port),service.Web)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def make(meta):
            info=json.loads(sp.check_output([sys.executable,'-ISB',k/'route.py','--pipe'],
                        input=json.dumps(meta).encode(),env=dict(PATH='/usr/bin:/bin:/opt/homebrew/bin',HOME=str(g.home.parent))))
            assert info['port']==port and info['ticket']!=key and len(info['ticket'])==43
            return info['ticket']
        def call(path,head):
            a=http.HTTPConnection('127.0.0.1',port,timeout=5)
            a.request('GET',path,headers=head)
            response=a.getresponse();code=response.status;body=response.read();a.close()
            return code,json.loads(body) if body else None
        def claim(token,**kw):return call('/api/shortcut',{'X-Panel-Launch':token,**kw})
        bad=make(M('焦点对话'))
        assert claim(bad,Origin='https://invalid.invalid')[0]==403
        assert claim(bad,Host='foreign-host.local')[0]==403
        assert claim(bad,**{'Sec-Fetch-Site':'cross-site'})[0]==403
        assert call('/api/shortcut?code='+bad,{})[0]==403
        with cf.ThreadPoolExecutor(4) as pool:
            for turn in range(5):
                token=make(M('焦点对话')) if turn else bad
                res=list(pool.map(claim,[token]*4))
                codes=sorted(c for c,_ in res)
                assert codes==[200,403,403,403],codes
        data=next(v for c,v in res if c==200)
        assert key not in json.dumps(data) and uuid not in json.dumps(data)
        sid=data['session'];ref=data['thread']
        assert service.authorized(sid) and not service.authorized(service.session_key(time.time()-44000))
        assert not service.authorized(sid[:-1]+'x')
        assert call('/api/choices',{})[0]==403
        assert call('/api/changes?thread='+ref,{})[0]==403
        review=call('/api/changes?thread='+ref,{'X-Panel':sid})[1]
        assert review['main']==review['paired']==1 and len(review['findings'])==1
        assert review['findings'][0]['changes']==[dict(kind='branch_effort',before='high',after='medium')]
        assert uuid not in json.dumps(review) and other not in json.dumps(review)
        counts=call('/api/choices',{'X-Panel':sid})[1]['roots']
        assert len(counts)==4 and all(set(q)=={'name','id','at','status'} for q in counts)
        snap=call('/api/live?thread='+ref,{'X-Panel':sid})[1]
        assert snap['active']==ref and snap['nodes'][0]['name']=='焦点对话'
        assert snap['latest']['report']==A
        assert call('/api/live?thread='+ref+'&follow=1',{'X-Panel':sid})[1]['active']!=ref
        assert call('/api/live?thread='+ref,{'X-Panel':key})[1]['active']==ref
        old=make(M('同名对话'));file=k/'claims'/hashlib.sha256(old.encode()).hexdigest()
        file.write_text(json.dumps({'thread':'','match':'ambiguous','at':time.time()-80}))
        assert claim(old)[0]==403
        assert call('/private.json',{'X-Panel':sid})[0]==404
        print('isolated origin, authorization, one-time expiry and concurrent replay PASS',flush=True)
        def skill_ticket():
            link=sp.check_output([sys.executable,'-ISB',W/'skills/model-monitor/scripts/target.py'],
                env=dict(HOME=str(g.home.parent),CODEX_THREAD_ID=uuid),text=True).strip()
            prefix=f'http://127.0.0.1:{port}/?view=shortcut#hk.'
            assert link.startswith(prefix) and len(link)==len(prefix)+43 and key not in link and uuid not in link
            return link[len(prefix):]
        test_token=skill_ticket()
        assert claim(test_token)[1]['thread']==ref and claim(test_token)[0]==403
        fixtures=dict(skill=skill_ticket(),offline=skill_ticket(),scoring=skill_ticket(),one=make(M('焦点对话')),two=make(M('较新后台工作')),child=make(M('本地分支')),
                      ambiguous=make(M('同名对话')),unknown=make(M('新对话')),noAX=make(M('',ax=False)),port=port,expected=ref,legacy=key)
        sp.run(['node',HERE/'test_panel.cjs'],env=orig,input=json.dumps(fixtures).encode(),timeout=35,check=True)
        server.shutdown();server.server_close()
    finally:
        os.environ['HOME']=orig['HOME']
        g.close()
if __name__=='__main__':test()
