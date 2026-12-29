"""Exercise plan review against the actual synthetic project, evidence and XAI receipt."""
import json
from pathlib import Path
import tempfile
import unittest

import onboarding
import project_system as project
import replan
import xai_demo
import xai_director


class ReplanIntegrationTests(unittest.TestCase):
    def save(self, ref, obj):
        path = self.root / ref
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf8')
        return path

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        xai_demo.generate(self.root)
        self.plan_path = self.root / replan.PLAN
        self.marker_path = self.root / replan.MARK
        self.project = 'demo_research'
        config = onboarding.load(self.root)
        config['resources'].update(gpu_hours=5, max_runs=10, model_calls=5,
                                   confirmation_gpu_hours=1, deadline='2099-01-01T00:00:00Z')
        self.save(onboarding.CONFIG, config)
        self.state = self.save('ops/usage.json', dict(
            project_id=self.project, scope_verified=True, measurement_valid=True,
            spent_gpu_hours=1, reserved_gpu_hours=0, unknown_gpu_hours=0,
            model_calls_used=1, reserved_model_calls=0, unknown_model_calls=0,
            completed_runs=3, active_runs=1, unknown_runs=0, metrics={},
            evidence_review=dict(literature_mode='manual'),
            planning=dict(enabled=True, stage_complete=True, unsubmitted_ids=['pln001'])))
        project.render(self.root, quiet=True)

    def sign_review(self):
        ctx = xai_director.brief(self.root)
        receipt = dict(role='xai_director', project_id=self.project, actor='example_reviewer',
                       review_id='review1', snapshot_id=ctx['snapshot_id'], mode='independent',
                       invocation_ref='ops/invocation.json')
        self.save(receipt['invocation_ref'], dict(fixture=True))
        self.save('ops/receipt.json', receipt)
        xai_director.record(self.root, dict(
            schema_version=1, project_id=self.project, actor=receipt['actor'], id=receipt['review_id'],
            previous_revision=ctx['current_revision'], snapshot_id=ctx['snapshot_id'],
            receipt_ref='ops/receipt.json', evidence_refs=['results/summaries/pairs.csv'],
            recipients=['director'], recommendation='Replicate the loss on fresh subjects.'), True)
        project.render(self.root, quiet=True)

    def review(self, **kwargs):
        return project.replan_project(self.root, state_path=self.state, project_id=self.project, **kwargs)

    def test_receipt_preview_apply_reopen_replay(self):
        initial = self.plan_path.read_bytes()
        held = self.review()
        self.assertEqual(held.get('hold'), 'resolve_flow_first', held)
        self.assertEqual(held['flow_decision'], 'review_due')
        self.assertFalse(held['changes'] or self.marker_path.exists())
        self.sign_review()
        before = self.state.read_bytes()
        preview = self.review()
        self.assertEqual(preview.get('flow_decision'), 'continue_current_plan', preview)
        self.assertFalse(preview['applied'] or self.marker_path.exists())
        self.assertEqual(self.plan_path.read_bytes(), initial)
        self.assertEqual(preview['snapshot_id'], self.review()['snapshot_id'])
        additions = [op for op in preview['changes'] if op['action']=='add']
        self.assertTrue(any('dia002' in op['evidence']['analyses'] for op in additions))
        self.assertTrue(any('dia003' in op['evidence']['analyses'] for op in additions))
        changes = self.review(snapshot_id=preview['snapshot_id'], apply=True)
        self.assertTrue(changes['applied'] and changes['refresh_reports'])
        self.assertFalse(changes['execution_started'] or changes['jobs_cancelled'])
        data = project.load(self.root)
        self.assertEqual(project.validate(data), [])
        saved = replan.group(data['plan'])
        self.assertEqual(saved['pln001'], json.loads(initial)[0])
        for op in additions:
            candidate = saved[op['id']]
            self.assertEqual(candidate['status'], 'proposed')
            self.assertIsNone(candidate['decision_ref'])
            self.assertEqual(candidate['adaptive_review']['evidence'], op['evidence'])
        marker = self.marker_path.read_bytes()
        plan = self.plan_path.read_bytes()
        project.render(self.root, quiet=True)
        repeated = self.review(snapshot_id=preview['snapshot_id'], apply=True)
        self.assertFalse(repeated['changes'] or repeated['applied'])
        self.assertEqual((self.plan_path.read_bytes(), self.marker_path.read_bytes()), (plan, marker))
        self.assertEqual(self.state.read_bytes(), before)

    def replacement(self, replacement_issue='iss001', pinned=False):
        plans = json.loads(self.plan_path.read_bytes())
        original = plans[0]
        if pinned:
            original['human_pinned'] = True
        plans.append(dict(original, id='pln_replace', issue_ids=[replacement_issue],
                          action='Replicate on independent units with a matched control.'))
        self.save(replan.PLAN, plans)
        project.render(self.root, quiet=True)
        self.sign_review()
        preview = self.review()
        self.assertIn('snapshot_id', preview)
        change = dict(id='pln001', replacement='pln_replace', reason='Prioritize subgroup replication.',
                      evidence=dict(runs=['r002','r001'], analyses=['dia002'], papers=[]))
        path = self.save('ops/changes.json', dict(project_id=self.project, basis=preview['basis'],
                                                  retire=[change]))
        return path, original

    def test_pinned_plan_survives_explicit_replacement(self):
        path, original = self.replacement(pinned=True)
        preview = self.review(changes_path=path)
        self.assertIn('pln001', [r['id'] for r in preview['protected']])
        self.assertFalse(any(op['action']=='cancel' for op in preview['changes']))
        self.review(changes_path=path, snapshot_id=preview['snapshot_id'], apply=True)
        self.assertEqual(replan.group(project.load(self.root)['plan'])['pln001'], original)

    def test_replacement_must_address_the_same_issue(self):
        path, _ = self.replacement(replacement_issue='iss002')
        before = self.plan_path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'Unrelated replacement'):
            self.review(changes_path=path)
        self.assertEqual(before, self.plan_path.read_bytes())
        self.assertFalse(self.marker_path.exists())

    def test_matching_replacement_retains_original_and_reason(self):
        path, original = self.replacement()
        preview = self.review(changes_path=path)
        self.assertEqual([op['id'] for op in preview['changes'] if op['action']=='cancel'], ['pln001'])
        self.review(changes_path=path, snapshot_id=preview['snapshot_id'], apply=True)
        saved = replan.group(project.load(self.root)['plan'])
        self.assertEqual(saved['pln001']['status'], 'cancelled')
        self.assertEqual(saved['pln001']['action'], original['action'])
        record = saved['pln001']['adaptive_review']
        self.assertEqual(record['reason'], 'Prioritize subgroup replication.')
        self.assertEqual(record['replacement'], 'pln_replace')
        self.assertEqual(saved['pln_replace']['status'], 'proposed')
        self.assertIsNone(saved['pln_replace']['decision_ref'])


if __name__ == '__main__':
    unittest.main()
