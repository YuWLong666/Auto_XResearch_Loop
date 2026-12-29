from copy import deepcopy
import json
from pathlib import Path
import unittest

import feedback
import project_system as project
import replan_candidates as rc
import xai_export


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.data = project.load(EXAMPLES/'demo_project')
        self.diagnostic = self.data['interpretability']['analyses'][0]

    def test_project_is_not_mutated_and_proposal_is_valid(self):
        saved = deepcopy(self.data)
        rows = rc.suggest(self.data)
        self.assertEqual(saved, self.data)
        self.assertEqual(rows, rc.suggest(saved))
        row, = rows
        self.assertEqual(row['priority'], 5)
        self.assertIn('-15', row['evidence_summary'])
        self.assertRegex(row['id'], r'^pln_auto_[a-z0-9_]+$')
        self.assertEqual(row['issue_ids'], ['iss001'])
        self.assertEqual(row['evidence'], dict(runs=['r002','r001'], analyses=['dia001'], papers=['paper001']))
        self.assertEqual(row['status'], 'proposed')
        self.assertIsNone(row['decision_ref'])
        self.assertTrue(all(row[k].strip() for k in feedback.TEXT_FIELDS))
        self.assertEqual(project.validate(dict(saved, plan=saved['plan']+rows)), [])

    def test_ignore_sealed_unverified_and_resolved_inputs(self):
        for override in [dict(split_role='confirmation'), dict(project_id='other'),
                         dict(is_example=False), dict(status='failed'),dict(run_id='r004')]:
            with self.subTest(override=override):
                changed = dict(self.diagnostic, **override)
                self.assertFalse(rc.suggest(dict(self.data, interpretability={'analyses':[changed]})))
        self.data['issues'][0]['status'] = 'resolved'
        self.assertFalse(rc.suggest(self.data))
        self.data['issues'][0]['status'] = 'open'
        self.data['summary']['runs'][0]['comparison_scope']['split'] = 'test'
        self.assertFalse(rc.suggest(self.data))

    def test_literature_requires_relevance_and_grounding(self):
        lit = self.data['literature']
        request = lit['requests'][0]
        for target, key, value in [(lit['papers'][0],'read_level','abstract'),
                                   (request,'issue_ids',['iss002']), (request,'run_ids',['r001']),
                                   (request['synthesis']['relations'][0],'support','tentative')]:
            old = target[key]
            target[key] = value
            self.assertEqual(rc.suggest(self.data)[0]['evidence']['papers'], [])
            target[key] = old

    def test_no_revival_or_duplicates(self):
        row, = rc.suggest(self.data)
        self.data['interpretability']['analyses'].append(dict(self.diagnostic,id='dia_clone'))
        self.diagnostic['source_time'] = '2090-01-01'
        self.assertEqual(rc.suggest(self.data), [row])
        self.data['plan'].append(dict(row, status='cancelled'))
        self.assertEqual(rc.suggest(self.data), [])
        self.diagnostic['paired_evidence'][-1].update(worsened=4,tied=16)
        self.assertEqual(rc.suggest(self.data), [])
        self.data['plan'][-1]['status']='done'
        new, = rc.suggest(self.data)
        self.assertNotEqual(new['id'],row['id'])
        self.assertEqual(new['topic_key'],row['topic_key'])

    def test_unmatched_error_counts_only(self):
        del self.diagnostic['paired_evidence']
        self.diagnostic['counts'] = dict(tp=2,fn=3,fp=0,tn=0)
        row, = rc.suggest(self.data)
        self.assertIn('FN 与 TP',row['action'])
        self.assertIn('3/5',row['evidence_summary'])

    def test_activation_and_cap(self):
        contrast = dict(contrast='FP − TN',column='neuron_07',matched=8,eligible=9,mean_difference=-.25)
        self.diagnostic['activation_contrasts'] = [contrast,dict(contrast,matched=1),dict(contrast,mean_difference=0)]
        harm,activation = rc.suggest(self.data)
        self.assertGreater(harm['priority'],activation['priority'])
        self.assertIn('neuron_07',activation['action'])
        self.assertEqual(activation['evidence']['runs'],['r002'])
        self.assertIn('8/9',activation['evidence_summary'])
        self.diagnostic['activation_contrasts'] = [dict(contrast,column=f'neuron_{k}') for k in range(16)]
        rows = rc.suggest(self.data)
        self.assertEqual(rows[0],harm)
        self.assertEqual(len(rows),12)
        self.assertEqual(len({p['id'] for p in rows}),12)

    def test_exported_lab_review_recommends_negative_control(self):
        study = json.loads((EXAMPLES/'xai_v5/study.json').read_text(encoding='utf8'))
        packet = json.loads((EXAMPLES/'xai_v5/evidence.json').read_text(encoding='utf8'))
        study['project'] = packet['identity']['project'] = 'demo_research'
        packet['results'][0].update(run='r002',control_kind='none')
        analysis = xai_export.diagnosis(study,packet,'dia_lab','r002')
        self.data['interpretability']['analyses'] = [analysis]
        row, = rc.suggest(self.data)
        self.assertIn('负对照',row['action'])
        self.assertIn('paired_effect',row['action'])
        self.assertEqual(row['evidence'], dict(runs=['r002'],analyses=['dia_lab'],papers=[]))
        self.assertEqual(row['issue_ids'],['iss001'])
        self.assertEqual(row['dependencies'],[])


class LiteratureCandidateTests(unittest.TestCase):
    def setUp(self):
        self.data = project.load(EXAMPLES/'demo_project')
        self.lit = self.data['literature']
        self.q = self.lit['requests'][0]
        self.rel = self.q['synthesis']['relations'][0]
        self.decision = self.lit['uses'].pop()
        self.diagnostics = self.data.pop('interpretability')

    def test_anchored_independent_check_without_diagnostics(self):
        saved = deepcopy(self.data)
        p, = rc.suggest(self.data)
        self.assertEqual(saved, self.data)
        self.assertEqual(p['priority'], 3)
        self.assertEqual(p['issue_ids'], ['iss001'])
        self.assertEqual(p['literature_refs'], ['lit001'])
        self.assertIn(self.rel['source_ref'], p['evidence_summary'])
        self.assertIn(self.rel['test_needed'], p['control'])
        self.assertIn(self.rel['applicability'], p['knowledge_rationale'])
        self.assertIn('待验假设', p['claim_limit'])
        self.assertEqual(p['evidence'], dict(runs=['r002','r003'], analyses=[], papers=['paper001']))
        self.assertEqual(p['status'], 'proposed')
        self.assertIsNone(p['decision_ref'])
        self.assertTrue(all(p[k].strip() for k in feedback.TEXT_FIELDS))
        self.assertEqual(project.validate(dict(saved, plan=saved['plan']+[p])), [])

    def test_conflict_requires_specific_contrast_even_when_xai_is_available(self):
        self.data['interpretability'] = self.diagnostics
        harm, = rc.suggest(self.data)
        self.assertEqual(harm['priority'], 5)
        self.assertEqual(harm['evidence']['papers'], ['paper001'])
        self.rel['relation'] = 'contradiction'
        first, discriminator = rc.suggest(self.data)
        self.assertEqual(first, harm)
        self.assertEqual(discriminator['priority'], 4)
        self.assertIn('判别', discriminator['action'])
        self.assertIn('负对照', discriminator['control'])
        self.assertIn('条件间效应差', discriminator['falsification'])
        self.assertEqual(discriminator['evidence']['analyses'], [])
        self.assertEqual(rc.suggest(self.data, limit=1), [harm])

    def test_only_grounded_and_current_evidence(self):
        for target, field, val in [
                (self.lit, 'project_id', 'other'),
                (self.lit['papers'][0], 'publication_status', 'withdrawn'),
                (self.lit['papers'][0], 'read_level', 'abstract'),
                (self.lit['papers'][0], 'read_refs', []),
                (self.rel, 'source_ref', '  '), (self.rel, 'support', 'tentative'),
                (self.rel, 'relation', 'unclear'), (self.rel, 'applicability', ''),
                (self.q, 'source_time', 'old'), (self.q, 'issue_ids', ['iss002']),
                (self.q, 'run_ids', ['r001']), (self.q, 'run_ids', ['r002','r004']),
                (self.q['synthesis'], 'status', 'partial'),
                (self.q['synthesis']['recommendations'][0], 'action', 'retire'),
                (self.data['issues'][0], 'status', 'resolved')]:
            with self.subTest(field=field, value=val):
                original = target[field]
                target[field] = val
                self.assertEqual(rc.suggest(self.data), [])
                target[field] = original

    def test_no_test_or_unverified_comparator_leak(self):
        run = self.data['summary']['runs'][2]
        for change in [dict(role='test'), dict(split_role='confirmation'), dict(holdout=True),
                       dict(endpoint_verified=False), dict(evidence_refs=[]), dict(sealed=True)]:
            with self.subTest(change=change):
                self.data['summary']['runs'][2] = dict(run, **change)
                self.assertFalse(rc.suggest(self.data))

    def test_rejections_and_withdrawals_also_block_attaching_papers(self):
        for choice in ('reject','defer','adopt','adapt'):
            self.lit['uses'] = [dict(self.decision, choice=choice)]
            self.assertFalse(rc.suggest(self.data))
            if choice in ('reject','defer'):
                self.assertEqual(rc._papers(self.lit,'r002',{'iss001'}), [])
        self.lit['uses'] = []
        self.lit['papers'][0]['publication_status'] = 'withdrawn'
        self.assertEqual(rc._papers(self.lit,'r002',{'iss001'}), [])
        self.lit['papers'][0]['publication_status'] = 'preprint'
        self.q['source_time'] = 'old'
        self.data['interpretability'] = self.diagnostics
        harm, = rc.suggest(self.data)
        self.assertFalse(harm['evidence']['papers'])

    def test_cache_reuse_and_duplicate_decisions(self):
        self.q['router'].update(action='reuse', cache_paper_ids=['paper001'])
        self.q['search'] = dict(status='not_requested', query_log=[])
        self.q['run_ids'] = []
        self.lit['requests'].append(dict(self.q, id='lit_repeat'))
        p, = rc.suggest(self.data)
        self.assertEqual(project.validate(dict(self.data, plan=self.data['plan']+[p])), [])
        self.data['plan'].append(dict(p, status='cancelled'))
        self.rel['source_ref'] = 'Updated citation on page 2'
        self.assertFalse(rc.suggest(self.data))


if __name__=='__main__':
    unittest.main()
