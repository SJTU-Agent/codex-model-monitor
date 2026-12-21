"""Use fabricated events and temporary databases only."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtures import A, B, C, Lab, scan, ev
import diagnosis


class Signals(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.addCleanup(self.lab.close)

    def turn(self, **kw):
        self.lab.turn('main', 'turn', [('z', A)], **kw)
        return self.lab.reader()

    def test_lower_declaration_is_not_an_engine_verdict(self):
        r = self.turn()
        self.lab.frame('z', reasoning={'effort':'low'}, max_output_tokens=1024, service_tier='priority')
        view = r.snapshot()
        self.assertEqual(view['latest']['kind'], 'effort')
        self.assertEqual(view['latest']['level'], 'warn')
        self.assertEqual(view['diagnostics']['lower'], [1])
        self.assertEqual(view['requests'][0]['outputLimit'], 1024)
        self.assertEqual(view['requests'][0]['serviceTier'], 'priority')

    def test_special_mode_cannot_be_ranked(self):
        r = self.turn(effort='persistent')
        self.lab.frame('z', reasoning={'effort':'low'})
        view = r.snapshot()
        self.assertEqual(view['diagnostics']['other'], [1])
        self.assertFalse(view['diagnostics']['lower'])
        self.assertEqual(view['latest']['kind'], 'same')

    def test_changed_within_turn(self):
        r = self.turn(updated_effort='medium')
        self.lab.frame('z', reasoning={'effort':'low'})
        view = r.snapshot()
        self.assertTrue(view['diagnostics']['settingsChanged'])
        self.assertNotIn('effortDelta', view['requests'][0])

    def test_mode_changes_between_turns(self):
        self.lab.turn('main','before', [('e1', A)], window=200000, effort='xhigh')
        r = self.turn(window=120000, delta=15, effort='medium')
        self.lab.frame('z', reasoning={'effort':'medium'}, transport='SSE')
        view = r.snapshot()
        self.assertNotIn('previousWindow', view['diagnostics'])
        self.assertFalse(view['diagnostics']['lower'])
        self.assertEqual(view['latest']['kind'],'same')

    def test_compactions_and_window(self):
        self.lab.turn('main','before', [('e1', A)], window=200000)
        r = self.turn(window=120000, delta=15, compressions=[('turn','a'),('turn','a'),('turn','b'),('other','c')])
        q = r.snapshot()['diagnostics']
        self.assertEqual((q['window'],q['previousWindow'],q['compactions']), (120000,200000,2))
        self.assertEqual(r.snapshot()['diagnostics'],q)

    def test_window_changes_not_propagated_across_models(self):
        self.lab.turn('main','before', [('e1', C)], window=200000, choice=C)
        r = self.turn(window=120000, delta=15)
        self.assertNotIn('previousWindow',r.snapshot()['diagnostics'])

    def test_zero_missing_and_positive(self):
        self.lab.turn('main','u',[('one', A), ('two', A), ('three', A)], usage=[0,None,18])
        view = self.lab.reader().snapshot()
        q = view['diagnostics']
        self.assertEqual((q['samples'],q['usageSamples'],q['zeros'],q['reasoning']), (3,2,1,18))
        self.assertEqual(view['latest']['kind'],'unknown')
        self.assertEqual(q['effortSamples'],0)

    def test_no_measurement_is_not_zero(self):
        q = self.turn(usage=[None]).snapshot()['diagnostics']
        self.assertIsNone(q['reasoning'])
        self.assertEqual(q['zeros'],0)

    def test_unattributed_usage_preserved_only_in_own_total(self):
        self.lab.turn('main','turn',[('first',A),('second',A),('third',A)],usage=[0,None,12])
        self.lab.pre(u='turn',kind='foreground_compaction')
        v=self.lab.reader().snapshot()
        self.assertEqual(v['coverage']['total'],0)
        q=v['diagnostics']
        self.assertEqual(q['unattributed'],dict(samples=3,usageSamples=2,reasoning=12,zeros=1))
        self.assertIsNone(q['reasoning'])
        self.assertFalse(q['lower'])

    def test_tool_links_disambiguate_only_the_matched_response(self):
        raw='fictional-item-1041'
        item=dict(type='custom_tool_call',status='completed',id=raw,input='PRIVATE-SAMPLE-TOOL')
        self.lab.turn('main','turn',[('first',A),('second',A)],usage=[1,14],
                      tool_items=[(item,dict(sampled_through_sequence=4,client_authored=False))])
        self.lab.pre(u='turn',kind='foreground_compaction')
        r=self.lab.reader()
        self.lab.frame('second',A,output=[item],reasoning={'effort':'low'},transport='SSE')
        self.lab.frame('first',B)
        v=r.snapshot()
        self.assertEqual(v['coverage'],dict(linked=1,total=1,conflicts=0))
        self.assertEqual(v['requests'][0]['decision']['kind'],'scope')
        self.assertTrue(v['requests'][1]['toolLinked'])
        self.assertEqual(v['diagnostics']['lower'],[2])
        self.assertEqual(v['diagnostics']['reasoning'],14)
        self.assertEqual(v['diagnostics']['unattributed']['reasoning'],1)
        for needle in (raw,'PRIVATE-SAMPLE-TOOL',ev.tool_ref(self.lab.key,item)):
            self.assertNotIn(needle,json.dumps(v))
        for needle in (raw,'PRIVATE-SAMPLE-TOOL'):
            self.assertFalse(scan(self.lab.base,needle.encode()))

    def test_untrusted_reused_and_foreign_tool_items_are_not_proof(self):
        def call(name,**fields):return dict(type='function_call',status='completed',id=name,**fields)
        trusted=dict(sampled_through_sequence=9,client_authored=False)
        items=[(call('local'),trusted),(call('local'),trusted),(call('repeated'),trusted),
               (call('client'),dict(trusted,client_authored=True)),(call('other',thread_id='child'),trusted),
               (call('copied'),dict(trusted,retained_source={'complete':True})),(call('unknown'),{}),
               (call('type'),trusted)]
        calls=['local','repeated','repeated','client','other','copied','unknown','type']
        self.lab.turn('main','turn',[(str(i),A) for i in range(len(calls))],tool_items=items)
        self.lab.pre(u='turn',kind='background_compaction')
        for i,name in enumerate(calls):
            payload=call(name)
            if name=='type':payload['type']='custom_tool_call'
            self.lab.frame(str(i),B,output=[payload])
        v=self.lab.reader().snapshot()
        self.assertEqual(v['coverage']['total'],0)
        self.assertTrue(all(not x.get('toolLinked') for x in v['requests']))
        self.assertTrue(all(x['decision']['kind']=='scope' for x in v['requests']))

    def test_tool_cannot_override_an_explicit_compaction(self):
        item=dict(type='function_call',status='completed',id='test-item')
        self.lab.turn('main','turn',[('first',A)],tool_items=[
            (item,dict(sampled_through_sequence=4,client_authored=False))])
        self.lab.pre(u='turn',kind='foreground_compaction',evname='PostModelRequest',
                     status='completed',response_id='first')
        self.lab.frame('first',B,output=[item])
        v=self.lab.reader().snapshot()
        self.assertNotIn('toolLinked',v['requests'][0])
        self.assertEqual(v['coverage']['total'],0)
        self.assertNotIn('unattributed',v['diagnostics'])

    def test_conflicting_parameters_keep_name_only(self):
        r = self.turn()
        for level in ('low','high'):
            self.lab.frame('z', reasoning={'effort':level})
        view = r.snapshot()
        self.assertEqual(view['latest']['kind'],'same')
        self.assertNotIn('reportedEffort',view['requests'][0])
        self.assertEqual(view['diagnostics']['conflicts'],[1])

    def test_incomplete_never_reports_an_executed_model(self):
        r = self.turn()
        self.lab.frame('z', B, phase='response.incomplete', status='incomplete',
                       incomplete_details={'reason':'max_output_tokens'},reasoning={'effort':'low'})
        view=r.snapshot()
        self.assertEqual(view['latest']['kind'],'limit')
        self.assertFalse(view['latest']['report'])
        self.assertEqual(view['diagnostics']['limits'],[1])
        self.assertEqual(view['coverage']['total'],0)

    def test_unpaired_termination_stays_in_run_scope(self):
        r = self.turn()
        self.lab.frame('unpaired', B, phase='response.incomplete',status='incomplete',
                       incomplete_details={'reason':'content_filter'})
        self.assertEqual(r.snapshot()['diagnostics']['filters'],[])
        self.assertEqual(diagnosis.summary(self.lab.home)['stopReasons'],{'content_filter':1})

    def test_unknown_fields_not_persisted(self):
        r=self.turn()
        marker='PRIVATE_TEST_QUALIFIER'
        self.lab.frame('z', reasoning={'effort':marker,'summary':marker},max_output_tokens=True,
                       service_tier=marker, instructions=marker)
        view=r.snapshot()
        self.assertFalse(scan(self.lab.base,marker.encode()))
        self.assertNotIn(marker,json.dumps(view))
        self.assertNotIn('outputLimit',view['requests'][0])

    def test_alternate_model_has_no_effort_comparison(self):
        r = self.turn()
        self.lab.frame('z', B, reasoning={'effort':'low'})
        view=r.snapshot()
        self.assertEqual(view['latest']['kind'],'downgrade')
        self.assertFalse(view['diagnostics']['lower'])

    def test_child_is_compared_with_its_own_configuration(self):
        r=self.turn(effort='xhigh')
        self.lab.thread('child','reviewer','main')
        self.lab.turn('child','ch',[('sub',A)],root='turn',effort='medium')
        self.lab.frame('sub', A, reasoning={'effort':'medium'})
        view = r.snapshot(r.ref('child'))
        self.assertEqual(view['rootEffort'],'xhigh')
        self.assertEqual(view['diagnostics']['parentEffort'],'xhigh')
        self.assertFalse(view['diagnostics']['lower'])
        self.assertEqual(view['latest']['kind'],'same')

    def test_uncertain_compaction_never_alerts(self):
        r = self.turn()
        self.lab.pre(u='turn',kind='foreground_compaction')
        self.lab.frame('z', reasoning={'effort':'low'})
        q = r.snapshot()
        self.assertFalse(q['diagnostics']['lower'])
        self.assertEqual(q['diagnostics']['samples'],0)
        self.assertNotIn('reportedEffort',q['requests'][0])

    def test_out_of_order_then_pending(self):
        self.lab.turn('main','u',[('x',A),('y',A)],state='inProgress')
        self.lab.frame('y', reasoning={'effort':'high'})
        self.lab.frame('x', reasoning={'effort':'low'})
        r=self.lab.reader()
        view=r.snapshot()
        self.assertEqual(view['diagnostics']['lower'],[1])
        self.assertEqual(view['latest']['kind'],'same')
        self.lab.pre(u='u')
        self.assertFalse(r.snapshot()['latest']['report'])

    def test_same_name_parameter_changes(self):
        self.lab.turn('main','u',[('x',A),('y',A)])
        self.lab.frame('x',reasoning=dict(mode='pro',context='all_turns',effort='high'),max_output_tokens=4096)
        self.lab.frame('y',reasoning=dict(mode='standard',context='current_turn',effort='medium'),
                       max_output_tokens=2048, image=dict(context_compression='enabled'))
        v=self.lab.reader().snapshot()
        self.assertEqual(v['diagnostics']['changed'],[2])
        self.assertEqual(v['requests'][1]['changedFrom'],dict(reasoningMode='pro',reasoningContext='all_turns',
                                                               reportedEffort='high',outputLimit=4096))
        self.assertEqual(v['requests'][1]['imageCompression'],'enabled')
        self.assertNotIn('_observer',json.dumps(v))
        self.assertNotEqual(v['latest']['level'],'down')

    def test_gap_breaks_parameter_comparison(self):
        self.lab.turn('main','u',[('x',A),('gap',A),('y',A)])
        self.lab.frame('x',reasoning=dict(mode='pro'))
        self.lab.frame('y',reasoning=dict(mode='standard'))
        self.assertFalse(self.lab.reader().snapshot()['diagnostics']['changed'])

    def test_explicit_cache_baseline_only(self):
        self.lab.turn('main','u',[('x',A),('y',A),('z',A)])
        self.lab.frame('x')
        miss=dict(type='cache_miss',reason='reasoning_effort_changed')
        self.lab.frame('y',prompt_cache_diagnostics=miss,previous_response_id='x')
        self.lab.frame('z',prompt_cache_diagnostics=miss,prompt_cache_options=dict(comparison_response_id='x'))
        v=self.lab.reader().snapshot()
        self.assertNotIn('cacheComparedTo',v['requests'][1])
        self.assertEqual(v['requests'][2]['cacheComparedTo'],1)
        self.assertFalse(v['diagnostics']['lower'])
        self.assertEqual(v['diagnostics']['changed'],[3])
        self.assertEqual(v['latest']['kind'],'same')

    def test_deadline_and_steering_are_separate(self):
        self.lab.turn('main','u',[('first',A),('second',A),('third',A)])
        for rid,why in [('first','reasoning_deadline_exceeded'),('second','steered'),('third','max_messages')]:
            self.lab.frame(rid,phase='response.incomplete', status='incomplete',
                           incomplete_details=dict(reason=why))
        v=self.lab.reader().snapshot()
        self.assertEqual([x['decision']['kind'] for x in v['requests']], ['deadline','steered','limit'])
        self.assertEqual(v['diagnostics']['deadlines'],[1])
        self.assertEqual(v['diagnostics']['steered'],[2])
        self.assertEqual(v['diagnostics']['messages'],[3])
        self.assertFalse(v['latest']['report'])

    def test_removal_keeps_no_item_id(self):
        r=self.turn()
        marker='TEST_NO_STORAGE'
        self.lab.frame('z',input_transformations=[dict(type='reasoning',id=marker,action='removed',reason=x)
                                                  for x in ('turn_boundary',marker)])
        v=r.snapshot()
        self.assertEqual(list(v['requests'][0]['removedReasons']),['turn_boundary'])
        self.assertFalse(scan(self.lab.base,marker.encode()))
        self.assertEqual(v['latest']['kind'],'same')

    def test_ambiguous_turn_configuration_cannot_trigger_effort(self):
        self.lab.turn('main','u',[('one',A),('two',A)],updated_effort='medium')
        self.lab.frame('one',reasoning=dict(effort='high'))
        self.lab.frame('two',reasoning=dict(effort='low'))
        view=self.lab.reader().snapshot()
        self.assertEqual(view['diagnostics']['changed'],[2])
        self.assertEqual(view['diagnostics']['lower'],[])


if __name__=='__main__':
    unittest.main()
