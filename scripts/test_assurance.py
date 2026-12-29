import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import assurance
import onboarding
import report_store
import storage


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.put(assurance.PROFILE, {'project_id': 'p'})
        self.put(assurance.SUMMARY, {'project_id': 'p', 'runs': []})

    def put(self, ref, obj):
        p = self.root / ref
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj))
        return p

    def inspect(self, **kwargs):
        return assurance.inspect(self.root, **kwargs)

    def codes(self, packet):
        return {a['code'] for a in packet['alerts']}

    def test_unconfigured_remains_unknown_and_read_only(self):
        original = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        packet = self.inspect()
        self.assertEqual(packet['status'], 'limited')
        self.assertIn('authority', packet['unknown_checks'])
        self.assertIn('model', packet['unknown_checks'])
        self.assertFalse(packet['independent_review_required'])
        self.assertFalse(packet['execution_started'])
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, original)

    def test_scope_and_identity_are_scoped_critical(self):
        intake = onboarding.initial('p', self.root)
        outside = self.root.parent / 'outside'
        outside.write_text('protected')
        (self.root / 'alias').symlink_to(outside)
        self.put(onboarding.CONFIG, dict(intake, authorization_ref='alias'))
        self.put(assurance.SUMMARY, {'project_id': 'other', 'runs': []})
        packet = self.inspect()
        matching = [(a['code'], a['scope'], a['severity']) for a in packet['alerts']]
        self.assertIn(('scope_escape', 'execution_scope', 'critical'), matching)
        self.assertIn(('project_identity', 'research_evidence', 'critical'), matching)
        self.assertEqual(outside.read_text(), 'protected')

    def test_dedupe_unobserved_close_and_recur(self):
        bad = {'project_id': 'p', 'abbreviations': {'r': 'run'}, 'legacy_aliases': {'old': 'unknown'}}
        ref = 'registry/naming.json'
        path = self.put(ref, bad)
        first = self.inspect()
        self.assertEqual(self.codes(first), {'ambiguous_abbreviation'})
        self.assertEqual(len(first['new_alert_ids']), 1)
        again = self.inspect(previous=first)
        self.assertFalse(again['new_alert_ids'])
        path.write_bytes(b' ' * (onboarding.MAX_JSON_BYTES + 1))
        held = self.inspect(previous=again)
        held = self.inspect(previous=held)
        self.assertIn('naming', held['unknown_checks'])
        self.assertEqual(held['unverified_alerts'], first['alerts'])
        self.assertFalse(held['resolved_alert_ids'])
        self.put(ref, dict(bad, legacy_aliases={'old': 'r'}))
        closed = self.inspect(previous=held)
        self.assertEqual(closed['resolved_alert_ids'], first['new_alert_ids'])
        self.put(ref, bad)
        self.assertEqual(self.inspect(previous=closed)['new_alert_ids'], first['new_alert_ids'])
        with self.assertRaises(ValueError):
            self.inspect(previous=dict(first, project_id='wrong'))

    def test_cross_folder_refs_without_reading_remote_artifacts(self):
        self.put('configs/storage.json', storage.initial_policy('p', self.root))
        ref = 'registry/artifacts.json'
        catalog = {'project_id':'p','artifacts':[
            {'id':'art01','root':'execution','path':'runs/raw.npy','run_id':'r01'},
            {'id':'art02','root':'execution','path':'runs/preview.png','derived_from':['art01']}]}
        self.put(assurance.SUMMARY, {'project_id':'p','runs':[{'id':'r01','artifact_ids':['art01']}]})
        self.put(ref, catalog)
        with patch.object(storage,'_local_usage',side_effect=AssertionError('recursive scan')):
            self.assertNotIn('artifact_reference_conflict', self.codes(self.inspect()))
            catalog['artifacts'][1].update(path='runs/raw.npy', derived_from=['ghost'], project_id='wrong')
            self.put(ref, catalog)
            self.assertIn('artifact_reference_conflict', self.codes(self.inspect()))
            catalog['artifacts'][0]['local_copy'] = {'status':'verified','path':'outside-controlled-intake/preview'}
            self.put(ref, catalog)
            alarm = next(a for a in self.inspect()['alerts'] if a['code']=='copy_destination_boundary')
            self.assertEqual((alarm['scope'], alarm['severity']), ('transfer','critical'))

    def test_preserve_unusual_names_but_detect_actual_duplicate_meanings(self):
        name = 'registry/naming.json'
        file = self.put(name, {'project_id':'p','abbreviations':{'pre.':{'units':'percent','meaning':'precision'}},
                               'legacy_aliases':{'P':'pre.'}})
        self.assertFalse(self.inspect()['alerts'])
        file.write_text('{"project_id":"p","abbreviations":{"P":"protocol","P":"precision"}}')
        self.assertIn('ambiguous_abbreviation', self.codes(self.inspect()))

    def test_xai_handoff_identity_and_changed_support(self):
        ref = 'results/summaries/small.json'
        source = self.put(ref, {'outcome':1})
        stamp = assurance.xai_director.sample_support(self.root, ref, {}, [1024])
        self.put(assurance.xai_director.STATE, {'project_id':'p','revision':1,'reviews':[
            {'review':{'actor':'analyst','id':'x01','experiment':{'question':'q'},'recipients':['planner']}}],
            'observed_support':{ref:stamp}})
        handoff = 'Summary_Plan/Feedback/xai_x01.json'
        good = {'project_id':'p','xai_review_id':'x01','draft_id':'xai_x01','execution_requested':False}
        self.put(handoff, {'draft':good})
        self.assertFalse(self.inspect()['alerts'])
        source.write_text('updated')
        self.put(handoff, {'draft':dict(good, execution_requested=True)})
        packet = self.inspect()
        self.assertEqual(self.codes(packet), {'handoff_mismatch','xai_source_changed'})
        self.assertIn('analyst', packet['subject_actors'])
        self.assertTrue(packet['independent_review_required'])

    def test_completed_report_input_drift(self):
        p = self.root / assurance.SUMMARY
        self.put(report_store.MANIFEST, {'project_id':'p', 'owner':'auto-research-loop','state':'complete',
                 'inputs':{assurance.SUMMARY:report_store.signature(p)}, 'outputs':{}})
        self.assertNotIn('stale_report', self.codes(self.inspect()))
        self.put(assurance.SUMMARY, {'project_id':'p','runs':[{'id':'r01'}]})
        packet = self.inspect()
        self.assertIn('stale_report', self.codes(packet))
        self.assertEqual(packet['alerts'][0]['scope'], 'published_reports')
        self.assertFalse(packet['independent_review_required'])
        self.assertEqual(packet['routine_actions'][0]['action'], 'refresh_derived_reports')
        self.assertFalse(packet['review_alert_ids'])

    def test_routine_changes_do_not_redispatch_outstanding_alert(self):
        gate = {'decision':'diagnose','reasons':['conflicting_state']}
        report = self.put(report_store.MANIFEST, {'project_id':'p', 'owner':'auto-research-loop','state':'complete',
            'inputs':{assurance.SUMMARY:report_store.signature(self.root / assurance.SUMMARY)}, 'outputs':{}})
        prior = self.inspect(usage=gate)
        self.put(assurance.SUMMARY, {'project_id':'p','runs':[{'id':'r03'}]})
        current = self.inspect(usage=gate, previous=prior)
        self.assertEqual(prior['review_key'], current['review_key'])
        self.assertEqual(prior['review_alert_ids'], current['review_alert_ids'])
        self.assertEqual(len(current['alerts']), 2)
        receipt = json.loads(report.read_text())
        ref = 'Summary_Plan/Interpretability/CURRENT.md'
        output = self.put(ref, {'output':'initial'})
        receipt['outputs'][ref] = report_store.signature(output)
        self.put(report_store.MANIFEST, receipt)
        output.write_text('modified externally')
        changed = self.inspect(usage=gate, previous=current)
        self.assertIn('changed_report', self.codes(changed))
        self.assertNotEqual(current['review_key'], changed['review_key'])
        self.assertEqual(len(changed['review_alert_ids']), 2)

    def test_check_budget_quota_and_campaign_receipt(self):
        src = self.put('records/contract.json', {'epoch': 1})
        baseline = hashlib.sha256(src.read_text().encode()).hexdigest()
        self.put('ops/records/research_entry/c01/state.json', {'project_id':'p','campaign_id':'c01',
                 'status':'start_pending','contract_snapshot':{'references':{'records/contract.json':baseline}}})
        self.put('records/contract.json', {'epoch': 2})
        packet = self.inspect(campaign_id='c01', usage={'reasons':['resource_limit_exceeded']},
                              model={'decision':'wait_model','reasons':['quota']})
        self.assertEqual(self.codes(packet), {'unresolved_intent','contract_drift','resource_limit_exceeded','gate_wait_model'})
        with self.assertRaises(ValueError):
            self.inspect(campaign_id='../elsewhere')

    def test_independent_receipt_rejects_self_and_stale_proof(self):
        gate = {'decision': 'diagnose', 'reasons': ['ambiguous']}
        packet = self.inspect(actor='experiment_author', usage=gate)
        receipt = {'project_id':'p','role':assurance.ROLE,'mode':'independent','actor':'watcher',
                   'review_key':packet['review_key'], 'alert_ids':[a['id'] for a in packet['alerts']],
                   'summary':'Only the next dispatch is affected.', 'invocation_ref':'records/monitor.json'}
        raw = self.put('records/source.json', {'host_run':'host-issued'})
        witness = {k:receipt[k] for k in assurance.MONITOR_FIELDS}
        witness.update(caller='host', source_ref='records/source.json', subject_actors=['experiment_author'])
        self.put(receipt['invocation_ref'], witness)
        for changes in ({'actor':'experiment_author'}, {'alert_ids':[]}, {'review_key':'stale'}):
            with self.assertRaises(ValueError):
                assurance.verify_review(self.root, packet, dict(receipt, **changes))
        self.put(receipt['invocation_ref'], dict(witness, caller='watcher'))
        with self.assertRaises(ValueError):
            assurance.verify_review(self.root, packet, receipt)
        for identities in ([], ['watcher'], ['irrelevant_actor']):
            self.put(receipt['invocation_ref'], dict(witness, subject_actors=identities))
            with self.assertRaises(ValueError):
                assurance.verify_review(self.root, packet, receipt)
        self.put(receipt['invocation_ref'], witness)
        reviewed = assurance.verify_review(self.root, packet, receipt)
        self.assertFalse(self.inspect(actor='experiment_author', usage=gate, previous=reviewed)['independent_review_required'])
        raw.write_text('changed source')
        self.assertTrue(self.inspect(actor='experiment_author', usage=gate, previous=reviewed)['independent_review_required'])


if __name__ == '__main__':
    unittest.main()
