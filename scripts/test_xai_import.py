"""Exercise diagnostic imports with the bundled synthetic CSVs and a real project manifest."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import project_system as project
import report_store
import xai_demo
import xai_director


class DiagnosticImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        paired, probe = xai_demo.generate(self.root)
        self.paired = dict(paired, id='dia004')
        self.probe = dict(probe, id='dia005')
        self.source = self.root / 'incoming.json'
        self.manifest = self.root / xai_director.DIAGNOSTICS
        self.report = self.root / 'results/summaries/research_system.json'

    def submit(self, row, apply=True, project_id=None):
        self.source.write_text(json.dumps(row, sort_keys=True), encoding='utf-8')
        return project.import_analysis(self.root, self.source, apply, project_id)

    def reject(self, row, **kwargs):
        before = self.manifest.read_bytes()
        with self.assertRaises(ValueError):
            self.submit(row, **kwargs)
        self.assertEqual(self.manifest.read_bytes(), before)

    def test_preview_append_replay_and_conflict(self):
        initial = self.manifest.read_bytes()
        report = self.report.read_bytes()
        row = dict(self.paired, issue_ids=['iss001'], source_time='2026-12-12T12:00:00Z')
        preview = self.submit(row, apply=False, project_id='demo_research')
        self.assertEqual(preview['status'], 'preview')
        self.assertEqual(preview['evidence_check'], 'matched_local_csv')
        self.assertFalse(preview['execution_started'])
        self.assertEqual(self.manifest.read_bytes(), initial)
        result = self.submit(row)
        self.assertEqual(result['status'], 'imported')
        self.assertEqual(result['review'], preview['review'])
        self.assertFalse(result['execution_started'])
        saved = self.manifest.read_bytes()
        data = json.loads(saved)
        self.assertEqual(data['analyses'], json.loads(initial)['analyses'] + [row])
        self.assertEqual(data['status'], 'partial')
        self.assertIsNone(data['source_time'])
        self.assertEqual(self.submit(row)['status'], 'already_recorded')
        self.assertEqual(self.manifest.read_bytes(), saved)
        self.reject(dict(row, issue_ids=[]))
        self.assertEqual(self.report.read_bytes(), report)
        project.render(self.root, quiet=True)
        self.assertFalse(report_store.inspect(self.root, 'demo_research')['errors'])
        self.assertIn(result['review'], json.loads(self.report.read_bytes())['xai_triage'])

    def test_identity_provenance_and_comparison_scope(self):
        self.reject(self.paired, project_id='other_project')
        for key in ('project_id', 'is_example', 'evidence_refs'):
            row = self.paired.copy()
            del row[key]
            self.reject(row)
        for invalid in (dict(project_id='other_project'), dict(is_example=False), dict(is_example=1),
                        dict(run_id='unregistered'), dict(issue_ids=['missing']),
                        dict(baseline_run_id='r003'), dict(split_role='test'),
                        dict(input_sha256='abc'), dict(evidence_refs=['../pairs.csv']),
                        dict(evidence_refs=['artifact:'])):
            with self.subTest(fields=invalid):
                self.reject(dict(self.paired, **invalid))
        for analysis, key in ((self.paired, 'paired_evidence'), (self.probe, 'probes')):
            row = deepcopy(analysis)
            row[key][0]['source_refs'] = ['../outside.csv']
            self.reject(row)

    def test_csv_changed_since_preview_even_for_a_known_id(self):
        self.assertEqual(self.submit(self.paired, apply=False)['evidence_check'], 'matched_local_csv')
        path = self.root / self.paired['evidence_refs'][0]
        path.write_bytes(path.read_bytes() + b'\n')
        self.reject(self.paired)
        self.reject(dict(self.paired, id='dia002'))

    def test_offsite_reference_is_not_locally_verified(self):
        row = deepcopy(self.paired)
        row['evidence_refs'] = ['artifact:art001']
        for pair in row['paired_evidence']:
            pair['source_refs'] = row['evidence_refs']
        self.assertEqual(self.submit(row, apply=False)['evidence_check'], 'reference_only')

    def test_invalid_format_or_inconsistent_paired_effect(self):
        for row in (None, [], [self.paired], dict(self.paired, id=' '),
                    dict(self.paired, paired_evidence=[None]), dict(self.paired, counts={'tp': True})):
            self.reject(row)
        for key, value in [('n_independent', 13), ('improved', True), ('eligible', 11)]:
            row = deepcopy(self.paired)
            row['paired_evidence'][0][key] = value
            self.reject(row)
        for unit, value in [('fraction', float('nan')), ('fraction', 0), ('pp', -15)]:
            row = deepcopy(self.paired)
            row['paired_evidence'][0]['effect'].update(unit=unit, estimate=value)
            self.reject(row)

    def test_bad_activation_contrasts(self):
        rows = self.probe['activation_contrasts']
        self.reject(dict(self.probe, activation_contrasts=rows + [rows[0]]))
        for invalid in (dict(matched=10), dict(coverage=1), dict(p_value=.5, p_adjusted=.2),
                        dict(positive=-1), dict(direction='lower'), dict(mean_difference=-1)):
            with self.subTest(fields=invalid):
                row = deepcopy(self.probe)
                row['activation_contrasts'][0].update(invalid)
                self.reject(row)

    def test_malformed_existing_manifest_is_not_overwritten(self):
        self.manifest.write_text('{"analyses":null}', encoding='utf-8')
        self.reject(self.paired)

    def test_import_report_and_brief_preserve_regression_and_association(self):
        reviews = []
        for name in ('dia002', 'dia003'):
            replay = project.import_analysis(self.root, self.root / (name + '.json'), True)
            self.assertEqual(replay['status'], 'already_recorded')
            self.assertFalse(replay['review']['execution_requested'])
            reviews.append(replay['review'])
        comparison, activation = reviews
        self.assertEqual(comparison['review_pair_ids'], ['pair003'])
        self.assertEqual(comparison['next_check'], 'matched_intervention')
        self.assertTrue({'accuracy_regression', 'incomplete_pairs', 'effect_crosses_zero'}
                        <= set(comparison['signals']))
        self.assertEqual(activation['next_check'], 'activation_control')
        self.assertIn('association_only', activation['signals'])
        self.assertEqual(reviews, json.loads(self.report.read_bytes())['xai_triage'])
        self.assertEqual(reviews, xai_director.brief(self.root)['diagnostic_triage'])


if __name__ == '__main__':
    unittest.main()
