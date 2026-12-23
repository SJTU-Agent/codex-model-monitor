"""Exercise the installed panel against synthetic records. Never open a real browser."""
from pathlib import Path
import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone

sys.path.insert(0, sys.argv[1])
import panel
from panel import service, compat


def fixtures(home):
    now = time.time()-60
    for table, version in [('state', 5), ('thread_history', 1), ('logs', 2)]:
        db = sqlite3.connect(home/f'{table}_{version}.sqlite')
        for name, fields in compat.SCHEMA.get(table, {}).items():
            db.execute('create table '+name+'('+fields+')')
        if table == 'state':
            db.execute("insert into thread_spawn_edges values ('child','main','open')")
        if table == 'logs':
            db.execute('create table logs(id integer primary key,thread_id,ts,ts_nanos,target,feedback_log_body)')
        for t in ('main','child'):
            f = home/'sessions'/('rollout-'+t+'.jsonl')
            if table == 'state':
                f.parent.mkdir(exist_ok=True)
                events = [('event_msg',dict(type='task_started',turn_id=t,root_turn_id='main')),
                          ('turn_context',dict(turn_id=t,model='model-a',effort='high')),
                          ('token_usage_record',dict(thread_id=t,turn_id=t,model='model-a',response_id='resp-'+t,
                                                     usage=dict(input_tokens=40,output_tokens=20,reasoning_output_tokens=5)))]
                f.write_bytes(b''.join(json.dumps(dict(type=k,payload=v,ordinal=i,timestamp=datetime.fromtimestamp(
                    now+i,timezone.utc).isoformat())).encode()+b'\n' for i,(k,v) in enumerate(events)))
                db.execute('insert into threads values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (t,'测试 '+t,t,None if t=='main' else 'Agent',None,'/root' if t=='main' else '/root/child',
                            'user' if t=='main' else 'subagent',str(f),now,now+4,'model-a','high','v1',0))
            elif table == 'thread_history':
                db.execute('insert into thread_turns values(?,?,?,?,?,?,?,?,?,?,?)',
                           (t,t,0,'main','inProgress',now,None,0,None,None,None))
            elif t == 'main':
                msg = 'Received message '+json.dumps(dict(type='response.completed',response=dict(
                    id='resp-main',model='model-b',status='completed')))
                db.execute('insert into logs values(1,?,?,0,?,?)',(t,now+2,'tungstenite::protocol',msg))
        db.commit()
        db.close()


with tempfile.TemporaryDirectory() as folder:
    home = Path(folder)/'测试 home'
    home.mkdir()
    try:
        panel.listen(home)
        raise AssertionError('empty database accepted')
    except sqlite3.Error:
        pass
    fixtures(home)
    server, url = panel.listen(home)
    assert url.startswith('http://127.0.0.1:')
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    def get(path, headers, code=200):
        conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=8)
        conn.request('GET',path,headers=headers)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        assert res.status == code,(path,res.status)
        if code == 200 and path.startswith('/api/'):
            return json.loads(data)
        return data
    try:
        assert b'ui.js' in get('/',{})
        get('/api/live',{},403)
        token = {'X-Panel-Launch':url.split('#hk.')[1]}
        grant = get('/api/shortcut', token)
        get('/api/shortcut',token,403)
        auth = {'X-Panel':grant['session']}
        get('/api/live',{**auth,'Origin':'https://example.org'},403)
        root = get('/api/choices',auth)['roots'][0]
        assert root['name']=='测试 main'
        data = get('/api/live?thread='+root['id'],auth)
        assert data['latest']['report']=='model-b',data
        assert len(data['nodes'])==2
        child = get('/api/live?thread='+service.engine.ref('child'),auth)
        assert not child['latest'].get('report')
        assert get('/api/coverage',auth)['icon']=='windows'
        assert not (home/'model-guard').exists()
        print('Panel, scoped access, WS receipt, missing receipt and child branch passed')
    finally:
        server.shutdown()
        server.server_close()
        if service.engine:
            for db in (service.engine.s,service.engine.h,service.engine.l):
                if db:db.close()
