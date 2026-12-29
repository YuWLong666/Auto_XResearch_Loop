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
import xai_probe


FIXTURE = Path(__file__).resolve().parents[1] / 'examples/xai_probe/activations.csv'
OPTIONS = ['--project-id', 'demo_research', '--run-id', 'r002', '--analysis-id', 'dia003',
           '--source-ref', 'results/summaries/activations.csv']
HEADER = 'sample_id,independent_id,outcome,is_example,feature_signal\n'
PAIR = 'privateA,private1,TN,false,0\nprivateB,private1,FP,false,1\n'


class ActivationProbeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.csv = Path(directory.name) / 'private-source.csv'

    def validate(self, result):
        manifest = dict(interpretability.empty(), status=result['status'], analyses=[result])
        self.assertEqual([], interpretability.validate(manifest, {'r002'}, {'iss001'}))

    def invoke(self, data, *options, invalid=False):
        self.csv.write_bytes(data if isinstance(data, bytes) else data.encode())
        output, errors = io.StringIO(), io.StringIO()
        args = [*OPTIONS, '--input', str(self.csv), *options]
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            if invalid:
                with self.assertRaises(SystemExit) as exc:
                    xai_probe.main(args)
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(output.getvalue(), '')
                self.assertNotIn('private', errors.getvalue())
                return
            xai_probe.main(args)
        self.assertNotIn('private', output.getvalue())
        result = json.loads(output.getvalue())
        self.validate(result)
        return result

    def test_standalone_example_no_raw_ids_and_exact_holm(self):
        command = [sys.executable, '-I', '-B', xai_probe.__file__, *OPTIONS, '--example', '--input', str(FIXTURE)]
        output = subprocess.check_output(command, cwd=self.csv.parent)
        self.assertEqual(output, subprocess.check_output(command, cwd=self.csv.parent))
        self.assertFalse(list(self.csv.parent.iterdir()))
        self.assertNotIn(b'toy01', output)
        self.assertNotIn(b'cluster01', output)
        result = json.loads(output)
        self.validate(result)
        self.assertEqual(result['input_sha256'], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(result['status'], 'partial')
        self.assertTrue(result['is_example'])
        rows = result['activation_contrasts']
        self.assertEqual([r['mean_difference'] for r in rows], [.5, -.25, 0])
        self.assertEqual([r['direction'] for r in rows], ['higher', 'lower', 'equal'])
        self.assertEqual([r['p_value'] for r in rows], [2/256, 2/256, 1])
        self.assertEqual([r['p_adjusted'] for r in rows], [6/256, 6/256, 1])
        self.assertTrue(all(r['coverage'] == 8/9 and r['draws'] == 256 for r in rows))
        self.assertEqual([r['target'] for r in result['probes']], [r['column'] for r in rows])

    def test_fn_uses_only_positive_class_and_zero_deltas(self):
        result = self.invoke(FIXTURE.read_bytes(), '--example', '--contrast', 'FN', '--issue-id', 'iss001')
        self.assertEqual(result['issue_ids'], ['iss001'])
        self.assertEqual(result['status'], 'completed')
        signal, _, control = result['activation_contrasts']
        self.assertEqual(signal['matched'], 2)
        self.assertEqual(signal['negative'], 2)
        self.assertEqual(signal['mean_difference'], -.25)
        self.assertEqual(control['tied'], 2)
        self.assertEqual(control['p_value'], 1)

    def test_replicates_do_not_give_a_unit_extra_weight(self):
        data = HEADER + PAIR + 'c,private1,FP,false,5\nd,G2,FP,false,-1\ne,G2,TN,false,1\n'
        row = self.invoke(data)['activation_contrasts'][0]
        self.assertEqual(row['matched'], 2)
        self.assertEqual(row['mean_difference'], .5)
        self.assertEqual(row['p_adjusted'], 1)

    def test_single_pair_is_descriptive_only(self):
        result = self.invoke(HEADER + PAIR)
        self.assertEqual(result['status'], 'partial')
        row = result['activation_contrasts'][0]
        self.assertEqual(row['mean_difference'], 1)
        self.assertIsNone(row['p_value'])
        self.assertIsNone(row['p_adjusted'])

    def test_monte_carlo_is_repeatable_and_budgeted(self):
        data = HEADER + ''.join(f'a{i},u{i},FP,false,1\nb{i},u{i},TN,false,0\n' for i in range(18))
        args = ('--resamples', '199', '--seed', '99')
        rows = self.invoke(data, *args)['activation_contrasts']
        reordered = HEADER + '\n'.join(reversed(data.splitlines()[1:]))
        self.assertEqual(rows, self.invoke(reordered, *args)['activation_contrasts'])
        self.assertEqual(rows[0]['test'], 'monte_carlo')
        self.assertGreaterEqual(rows[0]['p_value'], 1/200)
        with patch.object(xai_probe, 'MAX_DRAWS', 199 * 18 - 1):
            self.invoke(data, *args, invalid=True)

    def test_holm_monotone_and_restores_order(self):
        rows = [dict(p_value=p) for p in (.04, .01, .012, .8)]
        xai_probe.holm(rows)
        self.assertEqual([r['p_adjusted'] for r in rows], [.08, .04, .04, .8])

    def test_rejects_bad_rows_or_missing_matches_without_disclosing_values(self):
        for data in [b'\xff', HEADER, HEADER + PAIR * 2,
                     HEADER.replace('feature_signal', 'unrecognized') + PAIR,
                     HEADER.replace('feature_signal', 'feature_signal,feature_signal') + PAIR,
                     HEADER + PAIR.replace('FP', 'TP'), HEADER + PAIR.replace('FP', 'OTHER'),
                     HEADER + PAIR.replace('false', 'true'), HEADER + PAIR.replace('private1', ''),
                     HEADER + PAIR.replace('privateB', ''), HEADER + PAIR.replace('FP,', 'FP,,'),
                     *[HEADER + PAIR.replace(',1\n', ',' + x + '\n')
                       for x in ('NaN', 'inf', '', '1e20', 'private', '"x')]]:
            with self.subTest(data=data):
                self.invoke(data, invalid=True)

    def test_source_example_flags_and_input_limits(self):
        data = HEADER + PAIR
        for args in [('--example',), ('--contrast', 'TN'), ('--seed', '-1'),
                     ('--source-ref', '../secret.csv'), ('--source-ref', '/tmp/file'),
                     ('--source-ref', 'https://example.invalid/data'), ('--run-id', 'a/b')]:
            with self.subTest(args=args):
                self.invoke(data, *args, invalid=True)
        for name, value in [('MAX_ROWS', 1), ('MAX_BYTES', 16), ('MAX_COLUMNS', 0)]:
            with patch.object(xai_probe, name, value):
                self.invoke(data, invalid=True)
        self.invoke(HEADER + 'x' * 4097, invalid=True)


if __name__ == '__main__':
    unittest.main()
