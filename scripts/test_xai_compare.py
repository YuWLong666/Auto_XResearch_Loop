import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import interpretability
import xai_compare


FIXTURE = Path(__file__).resolve().parents[1] / 'examples/xai_compare/pairs.csv'
HEADER = 'sample_id,independent_id,label,baseline_score,score'
OPTIONS = ['--project-id', 'demo_research', '--run-id', 'r002', '--baseline-run-id', 'r001',
           '--analysis-id', 'dia002', '--source-ref', 'results/summaries/pairs.csv',
           '--split-role', 'development', '--threshold', '0.5',
           '--unit', 'image', '--independent-unit', 'subject']


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.csv = Path(directory.name) / 'private-source.csv'

    def invoke(self, data, *options, invalid=False):
        self.csv.write_bytes(data if isinstance(data, bytes) else data.encode())
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            argv = [*OPTIONS, '--input', str(self.csv), *options]
            if invalid:
                with self.assertRaises(SystemExit) as exc:
                    xai_compare.main(argv)
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(output.getvalue(), '')
                self.assertNotIn('private', errors.getvalue())
                return
            xai_compare.main(argv)
        self.assertNotIn('private', output.getvalue())
        analysis = json.loads(output.getvalue())
        self.validate(analysis)
        return analysis

    def validate(self, analysis):
        manifest = dict(interpretability.empty(), status=analysis['status'], analyses=[analysis])
        self.assertEqual([], interpretability.validate(manifest, {'r001', 'r002'}, {'iss001'}))

    def test_standalone_reproducible_example_and_subgroup_tradeoff(self):
        args = [sys.executable, '-I', '-B', xai_compare.__file__, *OPTIONS,
                '--input', str(FIXTURE), '--example']
        first = subprocess.check_output(args, cwd=self.csv.parent)
        self.assertEqual(first, subprocess.check_output(args, cwd=self.csv.parent))
        self.assertEqual([], list(self.csv.parent.iterdir()))
        self.assertNotIn(b'img01', first)
        self.assertNotIn(b'sub01', first)
        result = json.loads(first)
        self.validate(result)
        self.assertTrue(result['is_example'])
        self.assertEqual(result['project_id'], 'demo_research')
        self.assertEqual(result['input_sha256'], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['counts'], dict(tp=5, fp=1, fn=1, tn=5))
        overall, fidelity, critical, critical_fidelity, *other = result['paired_evidence']
        self.assertEqual(len(other), 2)
        self.assertEqual(overall['paired_counts']['baseline'], dict(tp=4, fp=2, fn=2, tn=4))
        self.assertEqual(overall['paired_counts']['candidate'], result['counts'])
        self.assertEqual(overall['scope_kind'], 'overall')
        self.assertEqual(overall['n_independent'], 6)
        self.assertEqual([overall[k] for k in ('improved', 'tied', 'worsened')], [4, 6, 2])
        self.assertAlmostEqual(overall['effect']['estimate'], 2 / 12)
        self.assertAlmostEqual(overall['interval']['lower'], -2 / 6)
        self.assertAlmostEqual(overall['interval']['upper'], 4 / 6)
        self.assertEqual(critical['scope_kind'], 'group')
        self.assertIn('critical', critical['population'])
        self.assertEqual(critical['effect']['estimate'], -0.5)
        self.assertIsNone(interpretability.paired_statistics(critical)['repair_rate'])
        self.assertEqual(interpretability.paired_statistics(fidelity)['unpaired'], 1)
        self.assertAlmostEqual(fidelity['effect']['estimate'], 0.8 / 11)
        self.assertAlmostEqual(critical_fidelity['effect']['estimate'], 0.15)
        self.assertNotIn('correctness_transition', fidelity)

    def test_no_optional_columns_and_zero_denominators(self):
        result = self.invoke(HEADER + '\nprivate1,privateA,0,0.50,0.49\nprivate2,privateA,0,0.8,0.2',
                             '--unit', 'frame', '--unit-definition-ref', 'protocol/frame.md',
                             '--issue-id', 'iss001', '--threshold-selected-on', 'validation')
        self.assertFalse(result['is_example'])
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['threshold']['selected_on'], 'validation')
        self.assertEqual(result['issue_ids'], ['iss001'])
        row, = result['paired_evidence']
        self.assertEqual(row['n_independent'], 1)
        self.assertIsNone(row['interval'])
        self.assertTrue(row['limitations'])
        self.assertEqual(row['improved'], 2)
        self.assertIsNone(interpretability.paired_statistics(row)['new_error_rate'])
        metrics = interpretability.metrics(result['counts'])
        self.assertIsNone(metrics['precision'])
        self.assertIsNone(metrics['recall'])

    def test_endpoint_specific_missing_pairs_and_empty_subgroup(self):
        result = self.invoke(HEADER + ',group,baseline_fidelity,fidelity\n'
                             'a,s,1,0.1,0.6,A,,\nb,t,1,0.1,,B,0.5,0.6\nc,u,0,,0.4,B,0.3,')
        overall, fidelity, _, empty_fidelity, empty_accuracy, _ = result['paired_evidence']
        self.assertEqual(overall['eligible'], 3)
        self.assertEqual(interpretability.paired_statistics(overall)['paired'], 1)
        self.assertEqual(sum(overall['paired_counts']['baseline'].values()), 1)
        self.assertEqual(sum(result['counts'].values()), 1)
        self.assertAlmostEqual(fidelity['effect']['estimate'], 0.1)
        for row in (empty_accuracy, empty_fidelity):
            self.assertIsNone(row['effect'])
            self.assertIsNone(row['interval'])
            self.assertEqual(row['n_independent'], 0)
            self.assertIsNone(interpretability.paired_statistics(row)['improvement_rate'])

    def test_whole_cluster_draws_preserve_unequal_sample_counts(self):
        lines = ['a,x,1,0,1', 'b,x,0,1,0', 'c,x,1,1,1', 'd,y,1,1,0']
        options = ('--seed', '9', '--resamples', '500')
        result = self.invoke('\n'.join([HEADER, *lines]), *options)
        row, = result['paired_evidence']
        self.assertEqual(row['effect']['estimate'], 1 / 4)
        self.assertEqual(row['interval']['lower'], -1)
        self.assertAlmostEqual(row['interval']['upper'], 2 / 3)
        reversed_rows = self.invoke('\n'.join([HEADER, *reversed(lines)]), *options)
        self.assertEqual(result['paired_evidence'], reversed_rows['paired_evidence'])

    def test_invalid_csv_and_mismatched_example_do_not_emit_data(self):
        single = 'private,private,0,0.2,0.7'
        for payload in (b'\xff', HEADER, HEADER + ',label\n' + single + ',1',
                        HEADER + ',fidelity\n' + single + ',0.3', FIXTURE.read_bytes(),
                        HEADER + ',group\n' + single + ',<private>',
                        HEADER + ',baseline_fidelity,fidelity\n' + single + ',NaN,',
                        HEADER + '\n' + single + '\n' + single,
                        HEADER + '\nprivate,x,1,0.1,', HEADER + '\nprivate,x,1,0.1',
                        HEADER + '\nprivate,x,1,1.1,0.9', HEADER + '\nprivate,x,2,0.1,0.9',
                        HEADER + '\nprivate,x,1,Inf,0.2', HEADER + '\nprivate,,1,0.1,0.9',
                        HEADER + '\nprivate,x,1,private,0.9'):
            with self.subTest(case=str(payload)[:100]):
                self.invoke(payload, invalid=True)

    def test_arguments_and_resource_bounds(self):
        for option in (('--source-ref', '../private.csv'), ('--threshold', 'nan'),
                       ('--baseline-run-id', 'r002'), ('--unit', 'frame'), ('--resamples', '100000')):
            self.invoke(FIXTURE.read_bytes(), '--example', *option, invalid=True)
        for limit in ('MAX_BYTES', 'MAX_ROWS', 'MAX_GROUPS', 'MAX_DRAWS'):
            with self.subTest(limit=limit), patch.object(xai_compare, limit, 1):
                self.invoke(FIXTURE.read_bytes(), '--example', invalid=True)


if __name__ == '__main__':
    unittest.main()
