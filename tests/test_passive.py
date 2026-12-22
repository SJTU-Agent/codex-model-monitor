"""Adapter tests from local, fictitious, isolated rollouts and diagnostic records."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixtures import A, B, C, Lab, ev, mini, raw_event, fmt
import passive
import trace_codec as codec


class Integration(unittest.TestCase):
    def setUp(self):
        self.g=Lab()
        self.addCleanup(self.g.close)

    def trace(self, rid='r', model=A, target=codec.WS, phase='response.completed',
              status='completed', owner='main', offset=2, **other):
        body=json.loads(raw_event(rid, model, phase=phase, status=status,
                                  transport='WS' if target==codec.WS else 'SSE', **other))
        self.log(target, body['fields']['message'], owner, offset)

    def log(self, target, body, t='main', offset=1):
        with self.g.l:
            self.g.l.execute('insert into logs(thread_id,ts,ts_nanos,target,feedback_log_body) values(?,?,0,?,?)',
                             (t,self.g.at+offset,target,body))

    def gap(self, t, model, effort, owner=None):
        with self.g.paths[t].open('ab') as f:
            f.write(json.dumps(dict(type='event_msg',payload=dict(
                type='thread_settings_applied', thread_id=owner or t,
                thread_settings=dict(model=model,reasoning_effort=effort)))).encode()+b'\n')

    def no_observer(self):
        self.g.c.close()
        (self.g.base/'reports-v2.sqlite').unlink()

    def test_missing_is_unknown_even_with_pre_hook_and_reasoning(self):
        self.g.turn('main','u',[('r',A)])
        self.g.pre(u='u')
        self.no_observer()
        d=self.g.reader().snapshot()
        self.assertEqual(d['checks']['attemptModels'],[A])
        self.assertEqual(d['checks']['usageModels'],[A])
        self.assertEqual((d['checks']['label'],d['checks']['linked']),('降智未知',0))

    def test_settings_metadata_not_next_turn_and_history_does_not_leak(self):
        self.g.turn('main','u1',[('r',A)])
        self.gap('main',B,'medium')
        self.g.turn('main','u2',[('s',B)],choice=B,effort='medium',delta=10)
        self.gap('main',A,'high',owner='wrong')
        self.g.turn('main','u3',[('t',A)],effort='high',delta=20)
        r=self.g.reader()
        old=r.snapshot(r.ref('main'),r.ref('u2'))
        self.assertEqual([x['kind'] for x in old['checks']['changes']],
                         ['applied_model_change','applied_effort_change'])
        self.assertEqual(old['checks']['state'],'unknown')
        d=r.snapshot()
        self.assertEqual(d['checks']['state'],'settings')
        self.assertEqual(d['latest']['kind'],'unknown')
        audit=r.recent_changes(r.ref('main'))
        self.assertEqual(len(audit['findings']),2)
        self.assertEqual(audit['findings'][0]['changes'][0]['kind'],'undocumented_model_change')
        self.assertEqual(audit['findings'][1]['turn'],old['turn'])
        self.assertIn('problem',r.recent_changes('bad'))

    def test_branch_change_not_assigned_to_parent_or_later_selection(self):
        self.g.turn('main','root1',[('a',A)],effort='xhigh')
        self.g.thread('child','reviewer','main')
        self.g.turn('child','kid',[('b',A)],root='root1',state='inProgress',effort='high')
        self.g.frame('b',A,reasoning={'effort':'high'})
        self.g.turn('main','root2',[('c',C)],choice=C,delta=10)
        r=self.g.reader()
        c=r.snapshot(r.ref('child'))
        self.assertEqual(c['latest']['kind'],'same')
        self.assertEqual(c['checks']['state'],'branch')
        self.assertEqual(c['checks']['changes'],[dict(kind='branch_effort',before='xhigh',after='high')])
        self.assertEqual(mini.compact(c)['branches'][0]['status'],'分支设置不同')
        self.assertFalse(r.snapshot()['checks']['lower'])
        self.assertEqual(r.recent_changes(r.ref('child'))['paired'],1)
        self.g.finish('child','kid',True)
        self.assertEqual(mini.compact(r.snapshot())['branches'],[])

    def test_step_logs_aggregate_not_requests(self):
        self.g.turn('main','t',[('r',A)])
        marker='thread_id=main thread.id="main" turn.id="t" turn_id=t codex.turn.reasoning_effort=high codex.request.reasoning_effort='
        for suffix in ('high','high','medium','low turn_id=other','low thread.id=other','secret'):
            self.log('codex_core::stream_events_utils',marker+suffix)
        self.log('feedback_tags',marker+'low')
        self.log('codex_core::stream_events_utils',marker+'xhigh',t='second')
        self.log('codex_core::stream_events_utils',marker+'low',offset=100)
        d=self.g.reader().snapshot()
        self.assertEqual(d['checks']['steps'],{'high':2,'medium':1})
        self.assertEqual(d['checks']['state'],'step')
        self.assertEqual(d['checks']['total'],1)
        self.assertFalse(d['checks']['linked'])
        self.assertFalse(d['checks']['lower'])
        self.assertEqual(d['latest']['report'],'')

    def test_only_complete_exact_inbound_receipts(self):
        self.g.turn('main','tt',[('ao',A),('b',A),('c',A)])
        self.no_observer()
        self.trace('ao',A)
        self.trace('b',B,target=codec.SSE)
        self.trace('c',B,phase='response.created',status='in_progress')
        self.trace('no-link',B)
        self.trace('c',B,owner='other')
        self.trace('c',B,turn_id='not-tt')
        self.trace('c',B,thread_id='not-main')
        self.trace('c',B,target='feedback_tags')
        self.trace('c',B,offset=1000)
        self.trace('c',B,top={'response_id':'other'})
        self.log(codec.WS,'Received message {"type":"response.completed"')
        self.log(codec.WS,'noise: tungstenite::protocol: Received message {"type":"response.completed"}')
        z=self.g.reader().snapshot()
        self.assertEqual([v.get('report','') for v in z['requests']],[A,B,''])
        self.assertEqual(z['requests'][1]['traceSource'],'SSE')
        self.assertEqual(z['checks']['lower'],[2])
        self.assertEqual(z['checks']['traceMatches'],2)
        self.assertEqual(z['checks']['state'],'lower')
        self.assertFalse(z['channel']['online'])
        self.assertFalse(z['latest']['report'])

    def test_main_logged_receipt_cannot_rescue_conflict(self):
        self.g.turn('main','u',[('r',A)])
        self.g.frame('r',A)
        self.trace('r',B)
        d=self.g.reader().snapshot()
        self.assertEqual(d['checks']['state'],'conflict')
        self.assertFalse(d['latest']['report'])
        self.assertFalse(d['checks']['lower'])

    def test_logs_exclude_warmup_aborted_and_unresolved_compaction(self):
        self.g.turn('main','u',[('a',A),('b',A),('c',A)])
        self.g.pre(u='u',kind='background_compaction')
        self.trace('a',B,generate=False)
        self.trace('b',B,status='failed',phase='response.failed')
        self.trace('c',B)
        z=self.g.reader().snapshot()
        self.assertEqual(z['checks']['linked'],0)
        self.assertEqual(z['checks']['lower'],[])
        self.assertTrue(z['requests'][-1]['unclearPurpose'])

    def test_foreign_output_never_leaves_filter(self):
        self.g.turn('main','u',[('r',A)])
        self.trace('r',A,output=[dict(type='message',role='assistant',id='msgu',content='PRIVATE_BODY_123')],
                   reasoning={'effort':'low'},metadata={'sample':'PRIVATE_BODY_123'})
        r=self.g.reader()
        z=r.snapshot()
        self.assertEqual(z['checks']['state'],'effort')
        self.assertEqual(z['checks']['reportedLowerEffort'],[1])
        self.assertEqual(z['finalRow'],1)
        self.assertNotIn('PRIVATE_BODY_123',repr(r.timing)+json.dumps(z))

    def test_previous_downgrade_cannot_relabel_latest(self):
        self.g.turn('main','u',[('a',A),('b',A)])
        self.g.frame('a',B)
        self.g.frame('b',A)
        d=self.g.reader().snapshot()
        self.assertEqual(d['latest']['kind'],'same')
        self.assertEqual(d['checks']['lower'],[1])
        self.assertEqual(d['checks']['label'],'降智到 '+B)
        self.assertEqual(mini.compact(d)['name'],A)

    def test_mid_turn_recovery_and_late_conflict(self):
        self.g.turn('main','t',[('a',A),('b',A),('c',A)],state='inProgress')
        self.trace('a',A)
        self.trace('b',B,target=codec.SSE)
        self.trace('c',A)
        reader=self.g.reader()
        before=reader.snapshot()
        self.assertEqual(before['latest']['report'],A)
        self.assertEqual(before['checks']['lower'],[2])
        self.assertEqual(before['checks']['linked'],3)
        self.assertEqual(before['checks']['alreadyChanged'],[])
        self.g.frame('b',A)
        after=reader.snapshot()
        self.assertEqual(after['checks']['state'],'conflict')
        self.assertEqual(after['checks']['lower'],[])
        self.assertEqual(after['checks']['conflicts'],[2])
        self.assertEqual(after['coverage'],dict(linked=2,total=3,conflicts=1))
        self.assertEqual(after['checks']['total'],after['coverage']['total'])
        self.assertEqual(after['checks']['linked'],after['coverage']['linked'])

    def test_client_selected_lower_before_response_is_attributed_separately(self):
        self.g.turn('main','u',[('a',A),('b',B),('c',A)])
        self.trace('a',A)
        self.trace('b',B)
        self.trace('c',B)
        view=self.g.reader().snapshot()
        self.assertEqual(view['checks']['lower'],[2,3])
        self.assertEqual(view['checks']['alreadyChanged'],[2])
        self.assertEqual(view['checks']['different'],[3])
        self.assertIn('客户端请求已经变化',view['requests'][1]['decision']['why'])
        self.assertNotIn('客户端请求已经变化',view['requests'][2]['decision']['why'])

    def test_reroute_notification_has_no_response_scope(self):
        self.g.turn('main','u',[('a',A)],note=B)
        d=self.g.reader().snapshot()
        self.assertEqual(d['checks']['state'],'reroute')
        self.assertEqual(d['checks']['routes'][0]['target'],B)
        self.assertEqual(d['latest']['report'],'')
        self.assertFalse(d['checks']['lower'])

    def test_hidden_catalog_and_window(self):
        self.g.turn('main','a',[('a',A)],window=20000)
        self.g.turn('main','b',[('b',A)],window=10000,delta=10)
        (self.g.home/'models_cache.json').write_text(json.dumps({'models':[dict(slug=A,visibility='hide')]}))
        changes=self.g.reader().snapshot()['checks']['changes']
        self.assertEqual([x['kind'] for x in changes],['hidden_model','context_window_change'])

    def test_no_zero_fill_and_no_conflicting_usage(self):
        n=passive.normalize_usage({'input_tokens_details':{'cached_tokens':30},
                                   'output_tokens_details':{'reasoning_tokens':0}})
        self.assertEqual((n['cached'],n['reason'],n['inp']),(30,0,None))
        self.assertIsNone(passive.normalize_usage({'reasoning_output_tokens':False})['reason'])
        events={}
        for m in [0,0,3,0]:
            passive.put_event(events,'same',dict(at=1,client=A,reason=m))
        self.assertEqual(len(events),1)
        self.assertTrue(events['same']['conflict'])

    def test_trace_format_and_dated_snapshot(self):
        envelope={'type':'response.completed','response':{'id':'r','model':A,'status':'completed'}}
        data='Received message '+json.dumps(envelope)
        self.assertEqual(codec.decode('2026-12-21T04:05:06.987Z TRACE tungstenite::protocol: '+data),('WS',envelope))
        self.assertIsNone(codec.decode('wrong: tungstenite::protocol: '+data))
        self.assertIsNone(codec.decode(data))
        self.assertIsNone(codec.decode(data,codec.SSE))
        self.assertIsNone(codec.decode(json.dumps(dict(target='wrong',fields={'message':data})),codec.WS))
        self.assertIsNone(codec.decode(data+'\n'+data,codec.WS))
        self.assertIsNone(codec.decode(data+'{}',codec.WS))
        self.assertIsNone(codec.decode(data.replace('"model":','"model":"other","model":'),codec.WS))
        self.assertEqual(ev.verdict(A,dict(client=A,report=A+'-2026-12-22'))['kind'],'snapshot')

    def test_empty_turn_missing_data_and_background(self):
        self.g.turn('main','first',[],choice='')
        r=self.g.reader()
        self.assertEqual(r.snapshot()['checks']['state'],'partial')
        self.g.turn('main','bg',[('b',A)],trigger='memory',delta=20)
        self.g.frame('b',B)
        d=r.snapshot(r.ref('main'),r.ref('bg'))
        self.assertEqual(d['checks']['state'],'excluded')
        self.assertNotIn('lower',d['checks'])


if __name__ == '__main__':unittest.main()
