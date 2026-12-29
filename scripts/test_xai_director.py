import contextlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import project_system
import xai_director as xai


class XaiDirectorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            project_system.init(self.root, 'demo', True, True)
        self.save('ops/observed.json', {'score': 1})
        self.save('ops/invocation.txt', 'actual call fixture')

    def save(self, ref, obj):
        path = self.root/ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))
        return ref

    def review(self, ident='review1', mode='independent', **extra):
        ctx = xai.brief(self.root,extra.get('question'))
        actor = 'test-agent-call'
        receipt = dict(role='xai_director', project_id='demo', actor=actor, review_id=ident,
                       snapshot_id=ctx['snapshot_id'], mode=mode, invocation_ref='ops/invocation.txt')
        return dict(schema_version=1, project_id='demo', actor=actor, id=ident,
                    previous_revision=ctx['current_revision'], snapshot_id=ctx['snapshot_id'],
                    receipt_ref=self.save('ops/'+ident+'.json', receipt),
                    evidence_refs=['ops/observed.json'], recipients=['director','planner'],
                    recommendation='Re-evaluate the control on the held-out cohort.', **extra)

    def trial(self, **overrides):
        trial = dict(action='trial', id='robust', rule='Match intervention magnitude', scope='toy cohort',
                     metric='fidelity', direction='higher')
        trial.update(overrides)
        xai.record(self.root, self.review(strategy_change=trial), True)
        self.assertIsNone(xai.brief(self.root)['active_strategy'])

    def confirmation(self, **overrides):
        self.save('ops/heldout.json', {'fidelity':0.86})
        self.save('ops/validator_call.txt', 'independent test call fixture')
        witness = dict(actor='separate-reviewer', project_id='demo', strategy_id='robust',
                       mode='independent', evaluation_ref='ops/heldout.json', invocation_ref='ops/validator_call.txt')
        self.save('ops/witness.json', witness)
        ok = dict(project_id='demo', strategy_id='robust', baseline_strategy_id=None,
                  development_ref='ops/observed.json', evaluation_ref='ops/heldout.json',
                  split_role='held_out', metric='fidelity', direction='higher', estimate=.86,
                  baseline_estimate=.77, guardrails_passed=True, reviewer='separate-reviewer',
                  reviewer_receipt_ref='ops/witness.json')
        return self.save('ops/confirm.json', dict(ok, **overrides))

    def test_cli_record_and_middle_and_upstream_handoffs(self):
        exp = dict(action='Mask matched regions', hypothesis='background reliance', prediction='gain',
                   control='shuffled mask', acceptance='held-out gain', falsification='no group difference')
        record = self.review(experiment=exp)
        self.save('review.json', record)
        entry = [sys.executable,str(Path(project_system.__file__).resolve())]
        def cli(cmd,*args):
            return subprocess.check_output([*entry,cmd,'--project-root',str(self.root),*args],text=True)
        self.assertEqual('preview',json.loads(cli('xai-record','--review',str(self.root/'review.json')))['status'])
        self.assertFalse((self.root/xai.STATE).exists())
        cli('xai-record','--review',str(self.root/'review.json'),'--apply')
        self.assertEqual('already_recorded',xai.record(self.root,record,True)['status'])
        wrong_question=dict(self.review('other'),question='Another objective')
        with self.assertRaisesRegex(ValueError,'Stale'):
            xai.record(self.root,wrong_question,True)
        fresh=json.loads(cli('xai-brief'))
        self.assertEqual('no_new_evidence',fresh['status'])
        self.assertEqual('review1',fresh['completed_review_id'])
        self.assertEqual('review_due',json.loads(cli('xai-brief','--question','What changed?'))['status'])
        handoff=json.loads(cli('xai-handoff','--review-id','review1'))
        self.assertFalse(handoff['execution_requested'])
        self.save('draft.json',handoff)
        cli('receive','--draft',str(self.root/'draft.json'))
        item=json.loads((self.root/'Summary_Plan/Feedback/xai_review1.json').read_text())
        self.assertEqual(exp['control'],item['draft']['items'][0]['control'])
        envelope=json.loads(cli('xai-handoff','--review-id','review1','--recipient','director'))
        self.assertEqual(record,envelope['review'])
        with self.assertRaises(ValueError):xai.handoff(self.root,'review1','engineer')
        cli('render')
        report=(self.root/'Summary_Plan/Interpretability/CURRENT.md').read_text()
        self.assertIn(record['recommendation'],report)
        self.assertIn('独立 Agent 审阅',report)
        self.assertEqual('no_new_evidence',xai.brief(self.root)['status'])

    def test_stale_conflict_and_new_underlying_evidence(self):
        data=json.loads((self.root/'Summary_Plan/summary.json').read_text())
        data['source_refs']=['ops/observed.json']
        self.save('Summary_Plan/summary.json',data)
        initial=self.review()
        xai.record(self.root,initial,True)
        stale=self.review('stale')
        self.save('ops/observed.json',{'score':2})
        ctx=xai.brief(self.root)
        self.assertIn('referenced_evidence',ctx['changed_inputs'])
        with self.assertRaisesRegex(ValueError,'Stale'):xai.record(self.root,stale,True)
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            xai.record(self.root,dict(initial,recommendation='different'),True)
        a=self.review('a')
        b=self.review('b')
        xai.record(self.root,a,True)
        with self.assertRaisesRegex(ValueError,'Stale'):xai.record(self.root,b,True)

    def test_brief_preserves_demo_counterexample_and_marks_simulated_evidence(self):
        demo = Path(__file__).resolve().parents[1]/'examples/demo_project'
        ctx = xai.brief(demo)
        self.assertTrue(ctx['is_example'])
        self.assertIn('example', [r['status'] for r in ctx['evidence_limits']])
        self.assertEqual('r004',ctx['diagnostic_coverage']['excluded_runs'][0]['run_id'])
        analysis = ctx['analyses'][0]
        self.assertNotIn('samples',analysis)
        self.assertEqual((analysis['metrics']['precision'],analysis['metrics']['recall']),(.8,2/3))
        attr, population, group = [r['statistics'] for r in analysis['paired_evidence']]
        self.assertEqual((attr['paired'],attr['unpaired']),(18,2))
        self.assertNotIn('accuracy_delta',attr)
        self.assertEqual((population['accuracy_delta'],group['accuracy_delta']),(.05,-.15))
        self.assertEqual(group['new_error_rate'],3/17)
        self.assertEqual(analysis['failure_patterns'][0]['denominator'],20)

    def test_long_older_diagnostic_preserves_critical_small_group_and_reports_omissions(self):
        demo = Path(__file__).resolve().parents[1]/'examples/demo_project'
        manifest = json.loads((demo/xai.DIAGNOSTICS).read_text())
        first = manifest['analyses'][0]
        pairs = first['paired_evidence']
        pairs[-1]['critical'] = True
        pairs.extend(dict(pairs[-1], id=f'extra{n}', critical=False) for n in range(30))
        first['probes'][0]['summary'] = 'large '*900
        first['threshold']['rule'] = 'large '*900
        pairs[-1]['effect']['estimand'] = 'large '*900
        manifest['analyses'].extend(dict(id=f'pending{i}',status='requested',level='image',run_id='r002')
                                    for i in range(18))
        self.save(xai.DIAGNOSTICS, manifest)
        ctx = xai.brief(self.root)
        self.assertEqual(19,ctx['omitted']['analyses']['total'])
        self.assertLessEqual(sum(len(json.dumps(a,ensure_ascii=False)) for a in ctx['analyses']),4800)
        first = ctx['analyses'][0]
        self.assertEqual(33,first['totals']['paired_evidence'])
        self.assertEqual(xai.DIAGNOSTICS,first['details_ref'])
        self.assertTrue({'pair001','pair002','pair003'} <= {r['id'] for r in first['paired_evidence']})
        self.assertEqual(6,first['failure_patterns'][0]['numerator'])
        self.assertIn('missing',[r['status'] for r in ctx['evidence_limits']])
        pairs[2]['eligible'] = 2
        self.save(xai.DIAGNOSTICS, manifest)
        with self.assertRaisesRegex(ValueError,'more pairs'):
            xai.brief(self.root)

    def test_bookkeeping_is_quiet_even_when_summary_is_also_referenced_and_frozen(self):
        summary, issues = 'Summary_Plan/summary.json','Summary_Plan/Problems/issues.json'
        doc = json.loads((self.root/summary).read_text())
        problem = json.loads((self.root/issues).read_text())
        doc['source_refs'] = [summary, 'ops/observed.json']
        self.save(summary,doc)
        review = self.review()
        review['evidence_refs'].extend([summary, issues])
        xai.record(self.root,review,True)
        doc.update(source_time='new snapshot',generated_at='now')
        doc['runs'][-1].update(status='queued',source_time='now')
        problem[0].update(status='open',owner='planner')
        self.save(summary,doc)
        self.save(issues,problem)
        self.save('ops/observed.json',dict(score=1,source_time='later'))
        ctx=xai.brief(self.root)
        self.assertEqual(('no_new_evidence',[],[]),(ctx['status'],ctx['changed_inputs'],ctx['changed_support_refs']))
        self.assertEqual(review['snapshot_id'],ctx['snapshot_id'])
        self.assertEqual('new snapshot',ctx['source_time'])
        doc['runs'][-1]['status']='failed'
        self.save(summary,doc)
        self.assertEqual('review_due',xai.brief(self.root)['status'])
        doc['runs'][-1]['status']='running'
        doc['runs'][0]['metrics']['score']=.77
        self.save(summary,doc)
        ctx=xai.brief(self.root)
        self.assertTrue({'summary','referenced_evidence','review_support'} <= set(ctx['changed_inputs']))
        self.assertEqual([summary],ctx['changed_support_refs'])

    def test_invocation_and_receipt_cannot_substitute_for_scientific_observations(self):
        review = self.review()
        (self.root/'ops/alias.txt').symlink_to('invocation.txt')
        for ref in ('ops/alias.txt',review['receipt_ref']):
            with self.subTest(ref=ref), self.assertRaisesRegex(ValueError,'separate'):
                xai.record(self.root,dict(review,evidence_refs=[ref]),True)
        self.assertFalse((self.root/xai.STATE).exists())

    def test_reject_copied_self_confirmed_and_contradictory_heldout_results(self):
        self.trial()
        change=dict(action='promote',id='robust',confirmation_ref=self.confirmation())
        for report in ({'fidelity':.01},{'metrics':{'fidelity':.01}}, {'score':1.0,'source_time':'later'},
                       {'fidelity':.86,'baseline_estimate':.9},{'metric':'other','estimate':.86},
                       {'split_role':'development'}, {'guardrails_passed':False}, {}):
            self.save('ops/heldout.json',report)
            with self.subTest(report=report), self.assertRaises(ValueError):
                xai.record(self.root,self.review('bad',strategy_change=change),True)
        self.confirmation()
        witness = json.loads((self.root/'ops/witness.json').read_text())
        self.save('ops/witness.json',dict(witness,invocation_ref='ops/heldout.json'))
        with self.assertRaisesRegex(ValueError,'separate'):
            xai.record(self.root,self.review('bad',strategy_change=change),True)
        self.confirmation()
        self_review = self.review('self',strategy_change=change)
        self_review['actor'] = witness['actor']
        receipt = json.loads((self.root/self_review['receipt_ref']).read_text())
        self.save(self_review['receipt_ref'],dict(receipt,actor=witness['actor']))
        with self.assertRaisesRegex(ValueError,'Independent confirmation'):
            xai.record(self.root,self_review,True)
        self.save('ops/heldout.json',{'study':'see supplement'})
        result = xai.record(self.root,self.review('ok',strategy_change=change),True)
        check = result['active_strategy']['evaluation_check']
        self.assertEqual(['baseline_estimate','estimate'],check['requires_independent_verification'])
        self.assertIn('未能自动核对',xai.describe(xai.view(xai.read_state(self.root,'demo'))))

    def test_example_heldout_evidence_cannot_promote_a_non_example_project(self):
        summary='Summary_Plan/summary.json'
        doc=json.loads((self.root/summary).read_text())
        self.save(summary,dict(doc,is_example=False))
        self.trial()
        change=dict(action='promote',id='robust',confirmation_ref=self.confirmation())
        self.save('ops/heldout.json',dict(is_example=True,fidelity=.86,baseline_estimate=.77))
        with self.assertRaisesRegex(ValueError,'Example data'):
            xai.record(self.root,self.review('p',strategy_change=change),True)
        self.assertIsNone(xai.brief(self.root)['active_strategy'])

    def test_search_progress_is_quiet_but_new_findings_trigger_review(self):
        path='Summary_Plan/Literature/literature.json'
        doc=json.loads((self.root/path).read_text())
        request=xai.literature.request('q','What evidence is relevant?','original')
        request['search']['status']='planned'
        doc['requests']=[request]
        self.save(path,doc)
        xai.record(self.root,self.review(),True)
        request['source_time']='later'
        request['search']['status']='running'
        self.save(path,doc)
        self.assertEqual('no_new_evidence',xai.brief(self.root)['status'])
        request['search']['query_log'].append(dict(returned_count=0))
        self.save(path,doc)
        self.assertIn('literature',xai.brief(self.root)['changed_inputs'])

    def test_registered_minimum_gain_is_directional_and_inclusive(self):
        self.trial(minimum_gain=.09, direction='lower')
        change=dict(action='promote',id='robust',confirmation_ref='ops/confirm.json')
        for value in (.88,.78,.77):
            self.confirmation(estimate=value,baseline_estimate=.86,direction='lower')
            self.save('ops/heldout.json',dict(metric='fidelity',estimate=value,baseline_estimate=.86))
            review=self.review('p',strategy_change=change)
            if value>.77:
                with self.assertRaisesRegex(ValueError,'gain'):
                    xai.record(self.root,review,True)
            else:
                result=xai.record(self.root,review,True)
                check=result['active_strategy']['evaluation_check']
                self.assertEqual([],check['requires_independent_verification'])

    def test_promotion_and_rollback(self):
        self.trial()
        change=dict(action='promote',id='robust',confirmation_ref=self.confirmation())
        status=xai.record(self.root,self.review('promote',strategy_change=change),True)
        self.assertEqual('robust',status['active_strategy']['id'])
        rb=dict(action='rollback',id='robust')
        self.assertIsNone(xai.record(self.root,self.review('rb',strategy_change=rb),True)['active_strategy'])
        with self.assertRaisesRegex(ValueError,'already been promoted'):
            xai.record(self.root,self.review('replay',strategy_change=change),True)

    def test_uncertain_or_self_evaluated_strategy_cannot_replace_the_baseline(self):
        self.trial()
        change=dict(action='promote',id='robust',confirmation_ref='ops/confirm.json')
        for overrides in ({'estimate':0.1},{'metric':'accuracy'},{'baseline_strategy_id':'other'},
                          {'evaluation_ref':'ops/observed.json'},{'guardrails_passed':False},
                          {'reviewer':'test-agent-call'},{'split_role':'development'}):
            with self.subTest(overrides=overrides):
                self.confirmation(**overrides)
                with self.assertRaises(ValueError):
                    xai.record(self.root,self.review('bad',strategy_change=change),True)
        self.confirmation()
        with self.assertRaisesRegex(ValueError,'independent'):
            xai.record(self.root,self.review('badself',mode='host_self_review',strategy_change=change),True)
        self.assertIsNone(xai.brief(self.root)['active_strategy'])

    def test_role_receipt_and_escaping_evidence(self):
        record=self.review()
        self.save(record['receipt_ref'],dict(actor=record['actor'],role='director'))
        with self.assertRaises(ValueError):xai.record(self.root,record,True)
        for ref in ('../foreign.json','/etc/hosts'):
            with self.assertRaises(ValueError):xai.record(self.root,dict(self.review(),evidence_refs=[ref]),True)
        (self.root/'outside').symlink_to(self.root.parent,target_is_directory=True)
        with self.assertRaises(ValueError):xai.record(self.root,dict(self.review(),evidence_refs=['outside/e.json']),True)
        with self.assertRaises(ValueError):xai.record(self.root,dict(self.review(),run_ids=['foreign']),True)
        self.assertFalse((self.root/xai.STATE).exists())

    def test_review_only_evidence_overwrite_triggers_once_and_prevents_promotion(self):
        self.trial()
        self.assertEqual('no_new_evidence',xai.brief(self.root)['status'])
        self.save('ops/observed.json',{'score':99})
        changed=xai.brief(self.root)
        self.assertEqual('review_due',changed['status'])
        self.assertIn('ops/observed.json',changed['changed_support_refs'])
        xai.record(self.root,self.review('recheck'),True)
        self.assertEqual('no_new_evidence',xai.brief(self.root)['status'])
        self.confirmation()
        change=dict(action='promote',id='robust',confirmation_ref='ops/confirm.json')
        with self.assertRaisesRegex(ValueError,'development evidence changed'):
            xai.record(self.root,self.review('promote',strategy_change=change),True)
        self.assertIsNone(xai.brief(self.root)['active_strategy'])

    def test_confirmation_sources_remain_observable_and_go_stale_if_removed(self):
        self.trial()
        change=dict(action='promote',id='robust',confirmation_ref=self.confirmation())
        xai.record(self.root,self.review('promote',strategy_change=change),True)
        self.assertEqual([],xai.brief(self.root)['changed_support_refs'])
        (self.root/'ops/heldout.json').unlink()
        self.save('ops/confirm.json',{'revised':True})
        ctx=xai.brief(self.root)
        self.assertEqual('review_due',ctx['status'])
        self.assertEqual(['ops/confirm.json','ops/heldout.json'],ctx['changed_support_refs'])

    def test_same_explicit_question_is_reused_until_evidence_changes_or_revisit_is_due(self):
        q='Can we drop the concept probe?'
        when=datetime.now(timezone.utc)+timedelta(days=3)
        rec=self.review(question=q,revisit_at=when.isoformat(),revisit_reason='look for newer studies')
        xai.record(self.root,rec,True)
        same=xai.brief(self.root,q)
        self.assertEqual(('no_new_evidence','review1'),(same['status'],same['completed_review_id']))
        self.assertEqual('review_due',xai.brief(self.root,'a different question')['status'])
        self.assertEqual('review_due',xai.brief(self.root,q,now=when)['status'])
        xai.record(self.root,self.review('another',question='a different question'),True)
        self.assertEqual('review1',xai.brief(self.root,q)['completed_review_id'])
        self.save('ops/observed.json',{'score':.4})
        self.assertEqual('review_due',xai.brief(self.root,q)['status'])
        self.assertIsNone(xai.brief(self.root,q)['completed_review_id'])

    def test_unsigned_legacy_trial_is_visible_and_requires_fresh_independent_evidence(self):
        self.trial()
        state=xai.read_state(self.root,'demo')
        state['reviews'][0].pop('support_signatures')
        state.pop('observed_support')
        state.pop('support_epoch')
        self.save(xai.STATE,state)
        self.assertEqual(['review1'],xai.brief(self.root)['unfrozen_reviews'])
        self.assertEqual('review_due',xai.brief(self.root)['status'])
        change=dict(action='promote',id='robust',confirmation_ref=self.confirmation())
        with self.assertRaisesRegex(ValueError,'no frozen'):
            xai.record(self.root,self.review('promote',strategy_change=change),True)

    def test_due_revisit_is_stable_and_latest_review_supersedes_it(self):
        when = datetime.now(timezone.utc) + timedelta(days=30)
        old = self.review(revisit_at=when.isoformat(), revisit_reason='repeat the literature search')
        xai.record(self.root,old,True)
        early = xai.brief(self.root,now=when - timedelta(seconds=1))
        self.assertEqual('no_new_evidence',early['status'])
        self.assertFalse(early['revisit']['due'])
        due = xai.brief(self.root,now=when)
        self.assertEqual('review_due',due['status'])
        self.assertEqual([],due['changed_inputs'])
        self.assertEqual('review1',due['revisit']['source_review_id'])
        self.assertEqual(old['revisit_reason'],due['revisit']['reason'])
        self.assertTrue(due['revisit']['due'])
        self.assertEqual(due['revisit'],xai.brief(self.root,now=when+timedelta(days=1))['revisit'])
        xai.record(self.root,self.review('review2',mode='host_self_review'),True)
        self.assertEqual('already_recorded',xai.record(self.root,old,True)['status'])
        after = xai.brief(self.root,now=when+timedelta(days=1))
        self.assertEqual('no_new_evidence',after['status'])
        self.assertIsNone(after['revisit'])
        state = xai.view(xai.read_state(self.root,'demo'))
        self.assertIn('宿主自检',xai.describe(state))

    def test_invalid_revisit_schedule_cannot_be_saved(self):
        for fields in ({'revisit_at':'2000-01-01T00:00:00+00:00','revisit_reason':'old'},
                       {'revisit_at':'2100-01-01T00:00:00','revisit_reason':'timezone missing'},
                       {'revisit_at':'not a date','revisit_reason':'typo'},
                       {'revisit_at':'2100-01-01T00:00:00Z'}, {'revisit_reason':'time missing'}):
            with self.subTest(fields=fields):
                with self.assertRaises(ValueError):xai.record(self.root,self.review(**fields),True)
        self.assertFalse((self.root/xai.STATE).exists())

    def test_disabled_projects_return_history_without_new_calls(self):
        when = datetime.now(timezone.utc) + timedelta(days=1)
        review=self.review(revisit_at=when.isoformat(),revisit_reason='check after an upcoming release')
        xai.record(self.root,review,True)
        cfg=json.loads((self.root/'configs/literature.json').read_text())
        next(r for r in cfg['roles'] if r['id']=='xai_director')['enabled']=False
        self.save('configs/literature.json',cfg)
        disabled=xai.brief(self.root,'manual prompt',now=when)
        self.assertEqual('disabled',disabled['status'])
        self.assertFalse(disabled['revisit']['due'])
        with self.assertRaisesRegex(ValueError,'disabled'):xai.record(self.root,self.review('fresh'),True)
        self.assertEqual(review,xai.handoff(self.root,'review1','director')['review'])


if __name__ == '__main__':
    unittest.main()
