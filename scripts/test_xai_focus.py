"""Evidence-sensitive method choice must not infer capabilities or authorize dispatch."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import project_system as project
import xai_export
import xai_focus as focus
import xai_lab


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.data = project.load(EXAMPLES/'demo_project')
        self.a = self.data['interpretability']['analyses'][0]

    def review(self, **opts):
        return focus.recommend(self.data, opts)

    def test_no_raw_access_inferred_from_aggregates(self):
        original = deepcopy(self.data)
        out = focus.recommend(self.data)
        self.assertEqual(self.data, original)
        self.assertEqual(out['signals'][0], 'investigate_harm')
        self.assertIn('extend_coverage', out['signals'])
        self.assertEqual(out['issue_ids'], ['iss001'])
        self.assertEqual(out['analysis_ids'], ['dia001'])
        self.assertEqual(out['status'], 'needs_inputs')
        self.assertFalse(out['selected'] or out['capabilities'] or out['execution_started'])
        self.assertEqual(out['pending_checks'][0]['missing'], ['paired', 'predictions'])
        self.assertIn('召回',out['first_step'])
        self.assertTrue(all(g['missing'] for g in out['gaps']))
        self.assertNotIn(self.a['population'], json.dumps(out, ensure_ascii=False))

    def test_priority_and_capabilities_budget(self):
        caps = ['predictions','paired','groups','activations','scores','gradients','masks']
        out = self.review(capabilities=caps)
        self.assertEqual(out, self.review(capabilities=list(reversed(caps))))
        self.assertEqual(out['selected'][0], 'slice_audit')
        self.assertEqual(out['status'], 'design_only')
        self.assertGreater(len(out['selected']), 1)
        cards = xai_lab.bank()
        for check in out['checks']:
            self.assertLessEqual(set(cards[check['id']]['requires']),set(caps))
            self.assertTrue(check['limit'] and check['control'])
        self.assertEqual(sum(c['cost'] for c in out['checks']) + out['remaining_effort'], 5)
        self.assertEqual(self.review(capabilities=caps, cost_limit=1)['selected'], ['slice_audit'])
        self.assertEqual(self.review(capabilities=['predictions','paired'])['selected'], ['paired_effect'])

    def test_cannot_replace_pair_review_with_semantic_card(self):
        out = self.review(goals=['semantic'], capabilities=['groups','concepts','attributes'])
        self.assertEqual(out['selected'], ['label_alignment'])
        self.assertFalse(out['uncovered'])
        self.assertEqual(out['pending_checks'][0]['method'], 'paired_effect')
        self.assertEqual(out['next_check'], 'investigate_harm')

    def test_profile_and_effort_gaps(self):
        self.data['interpretability']['analyses'] = []
        for profile, cost in [('light',2),('balanced',5),('deep',9)]:
            out = self.review(profile=profile)
            self.assertEqual(out['cost_limit'], cost)
        self.assertIn('stability', self.review(profile='deep')['goals'])
        light=self.review(profile='light',goals=['semantic'],capabilities=['inputs','annotators','concepts'])
        self.assertEqual(light['gaps'],[dict(goal='semantic', method='human_review',
                                             missing=[],additional_effort=3)])
        self.assertEqual(light['signals'],['open_issue'])

    def test_no_cross_scope_or_unverified_harm(self):
        for row, change in [
            (self.a,dict(split_role='test')), (self.a,dict(sealed=True)),
            (self.a['paired_evidence'][2], dict(split_role='external_test')),
            (self.data['summary']['runs'][0],dict(role='confirm')),
            (self.data['summary']['runs'][1],dict(endpoint_verified=False)),
            (self.data['summary']['runs'][0],dict(comparison_scope={'split':'sealed'})),
            (self.data['issues'][0],dict(status='resolved')),
        ]:
            with self.subTest(change=change):
                before=dict(row)
                row.update(change)
                self.assertNotIn('investigate_harm',self.review()['signals'])
                row.clear()
                row.update(before)

    def test_validated_records_and_options(self):
        for options in (False,{'goals':[]},{'goals':['stability']*2},{'profile':'very_deep'},
                        {'capabilities':['gpu']},{'cost_limit':0},{'cost_limit':True},{'run':True}):
            with self.assertRaises(ValueError):
                focus.recommend(self.data, options)
        self.a['project_id']='other'
        with self.assertRaises(ValueError): self.review()
        del self.a['project_id']
        self.a['counts']['fn'] = -9
        with self.assertRaises(ValueError): self.review()

    def test_real_activation_contrast_and_missing_access(self):
        self.a['activation_contrasts']=[dict(column='neuron_5', kind='neuron_activation',
            contrast='FN − TP',eligible=8,matched=6,coverage=.75,positive=4,negative=2,tied=0,
            mean_difference=.2)]
        limited=self.review(capabilities=['activations','paired'])
        self.assertIn('activation_contrast', limited['signals'])
        self.assertIn('channel_ablation', [r['method'] for r in limited['pending_checks']])
        out=self.review(capabilities=['predictions','paired','activations','scores','intervene'])
        self.assertEqual(out['selected'][:2],['paired_effect','channel_ablation'])

    def test_missing_control_retests_same_method_with_provenance(self):
        study=json.loads((EXAMPLES/'xai_v5/study.json').read_text())
        packet=json.loads((EXAMPLES/'xai_v5/evidence.json').read_text())
        packet['results'][0].update(run='r002',control_kind='none')
        a=xai_export.diagnosis(study,packet,'dia_lab','r002')
        self.data['interpretability']['analyses']=[a]
        out=self.review(capabilities=['predictions','paired','groups'])
        self.assertEqual(out['next_check'],'add_control')
        self.assertEqual(out['selected'][0],'paired_effect')
        a['probes'][0]['action']='replicate'
        with self.assertRaises(ValueError): self.review()

    def test_recall_declines_even_when_more_errors_repaired(self):
        p = self.a['paired_evidence'][1]
        self.a['paired_evidence'] = [p]
        p.update(paired_counts=dict(baseline=dict(tp=42, fn=18, fp=17, tn=23),candidate=self.a['counts']))
        self.assertEqual(project.validate(self.data),[])
        self.assertEqual(self.review()['next_check'], 'investigate_harm')

    def test_reopen_uncovered_goals_and_check_sensitivity(self):
        study=json.loads((EXAMPLES/'xai_v5/study.json').read_text())
        packet=json.loads((EXAMPLES/'xai_v5/evidence.json').read_text())
        self.data['interpretability']['analyses']=[xai_export.diagnosis(study,packet,'dia_lab','r002')]
        out=self.review(capabilities=['predictions','paired'])
        self.assertEqual(out['next_check'],'discriminate')
        self.assertIn('localization',out['uncovered'])
        self.assertIn('check_coverage',out['signals'])
        self.assertIn('paired_effect',out['selected'])

    def test_outstanding_is_a_receipt_check_not_an_observation(self):
        study=json.loads((EXAMPLES/'xai_v5/study.json').read_text())
        packet=json.loads((EXAMPLES/'xai_v5/evidence.json').read_text())
        study['capabilities'].append('attention')
        self.data['interpretability']['analyses']=[xai_export.diagnosis(study,packet,'dia_lab','r002')]
        out=self.review()
        self.assertEqual(out['check_receipts'],['rollout'])
        self.assertFalse(out['selected'] or out['execution_started'])
