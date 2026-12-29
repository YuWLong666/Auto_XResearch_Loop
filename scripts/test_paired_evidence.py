import unittest

import interpretability


class PairedDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            id='pair001', outcome='interpretability', metric='faithfulness score',
            direction='higher', baseline_run_id='baseline', population='eligible images',
            split_role='confirmation', sampling='all held-out devices', unit='image',
            independent_unit='device', pairing_rule='same image, absolute tolerance 0.01',
            eligible=100, improved=11, tied=60, worsened=9, source_refs=['paired.json'])
        self.analysis = dict(id='diag', run_id='candidate', level='image',
                             status='completed', paired_evidence=[self.row])
        self.manifest = dict(interpretability.empty(), status='completed', analyses=[self.analysis])

    def errors(self):
        return interpretability.validate(self.manifest, {'baseline', 'candidate'}, set())

    def test_improvement_and_regression_can_coexist_with_missing_pairs(self):
        self.assertFalse(self.errors())
        summary = interpretability.describe(self.manifest)
        for message in ('改善 11/80（13.8%）', '持平 60/80（75.0%）', '变差 9/80（11.2%）',
                        '未配对 20', '独立统计单位 device',
                        '效应大小尚未登记', '区间未知', 'paired.json'):
            self.assertIn(message, summary)

    def test_project_supplied_effect_can_disagree_with_improvement_frequency(self):
        # A small number of large regressions can outweigh frequent small gains.
        self.row.update(improved=55, tied=19, worsened=6,
                        effect=dict(estimate=-0.06, estimand='mean candidate minus baseline', unit='score'),
                        interval=dict(target='effect', lower=-0.2, upper=0.03,
                                      level=0.95, method='paired bootstrap over devices'))
        self.assertFalse(self.errors())
        summary = interpretability.describe(self.manifest)
        for message in ('55/80', '-0.06 score', '[-0.2, 0.03]', 'paired bootstrap over devices'):
            self.assertIn(message, summary)

    def test_frequency_interval_is_distinct_from_effect_interval(self):
        interval = dict(target='improvement_rate', lower=0.08, upper=0.21,
                        level=0.95, method='cluster bootstrap')
        self.row['interval'] = interval
        self.assertFalse(self.errors())
        self.assertIn('改善比例 [8.0%, 21.0%]', interpretability.describe(self.manifest))
        for key, bad in [('lower', -0.01), ('upper', 0.02), ('upper', float('inf')),
                         ('level', 1), ('method', ''), ('target', 'effect')]:
            with self.subTest(key=key, bad=bad):
                self.row['interval'] = dict(interval, **{key: bad})
                self.assertTrue(self.errors())

    def test_invalid_counts_and_missing_source_rejected(self):
        initial = self.row.copy()
        for key, bad in [('eligible', 79), ('improved', True), ('tied', -1),
                         ('source_refs', 'not-a-list'), ('source_refs', ['source', 'source']),
                         ('baseline_run_id', 'unregistered'), ('baseline_run_id', 'candidate'),
                         ('n_independent', 81), ('n_independent', True), ('n_independent', 0),
                         ('scope_kind', ' '), ('limitations', [' '])]:
            with self.subTest(key=key):
                self.analysis['paired_evidence'] = [dict(initial, **{key: bad})]
                self.assertTrue(self.errors())

    def test_declared_coverage_must_include_both_sides(self):
        self.manifest['coverage'] = dict(included_run_ids=['candidate', 'baseline'])
        self.assertFalse(self.errors())
        for missing in ('baseline', 'candidate'):
            self.manifest['coverage'] = dict(
                included_run_ids=list({'candidate', 'baseline'} - {missing}),
                excluded_runs=[dict(run_id=missing, reason='no measurements')])
            self.assertTrue(self.errors())

    def test_group_metrics_come_from_matched_counts_only(self):
        self.row.update(outcome='performance', metric='accuracy', scope_kind='group',
                        improved=1, tied=2, worsened=1, eligible=6, n_independent=3,
                        limitations=['two unmatched units'], correctness_transition={'baseline_wrong': 2},
                        paired_counts=dict(baseline=dict(tp=0, fp=0, fn=2, tn=2),
                                           candidate=dict(tp=1, fp=1, fn=1, tn=1)))
        self.assertFalse(self.errors())
        stats = interpretability.paired_statistics(self.row)
        self.assertIsNone(stats['baseline_metrics']['precision'])
        self.assertIsNone(stats['metric_deltas']['precision'])
        self.assertEqual(stats['candidate_metrics']['precision'], .5)
        self.assertEqual(stats['metric_deltas']['recall'], .5)
        self.assertEqual(stats['metric_deltas']['accuracy'], 0)
        summary = interpretability.describe(self.manifest)
        for text in ('子组', '独立单位数 3', 'two unmatched units', '精确率 未定义', '召回率 0.00%'):
            self.assertIn(text, summary)

    def test_paired_counts_require_feasible_transitions_and_matching_label_support(self):
        # With the same labels, swapping two false negatives for two false
        # positives needs two repairs and two new errors, despite equal accuracy.
        counts = dict(baseline=dict(tp=0, fp=0, fn=2, tn=2),
                      candidate=dict(tp=2, fp=2, fn=0, tn=0))
        self.row.update(outcome='performance', metric='accuracy', scope_kind='overall',
                        improved=2, tied=0, worsened=2, eligible=6, n_independent=4,
                        correctness_transition={'baseline_wrong': 2}, paired_counts=counts)
        self.assertFalse(self.errors())
        for bad in (dict(paired_counts=[]), dict(paired_counts={'baseline': counts['baseline']}),
                    dict(paired_counts=dict(counts, candidate=dict(tp=1, fp=2, fn=0, tn=1))),
                    dict(paired_counts=dict(counts, candidate=dict(tp=2, fp=2, fn=False, tn=0))),
                    dict(paired_counts=dict(counts, candidate=dict(tp=2, fp=2, fn=0, tn=1))),
                    dict(improved=1, tied=2, worsened=1),
                    dict(effect=dict(estimate=.5, estimand='accuracy delta', unit='fraction'))):
            with self.subTest(bad=bad):
                self.analysis['paired_evidence'] = [dict(self.row, **bad)]
                self.assertTrue(self.errors())
        self.analysis['paired_evidence'] = [self.row]
        self.analysis.update(counts=counts['candidate'], positive_label=0, population='four images',
                             split_role='dev', threshold=dict(value=0, selected_on='dev', rule='fixed'),
                             evidence_refs=['counts.json'])
        self.assertFalse(self.errors())
        self.analysis['counts'] = counts['baseline']
        self.assertTrue(self.errors())

    def test_conditional_repair_and_new_error_rates_use_distinct_denominators(self):
        self.row.update(outcome='performance', metric='accuracy', eligible=23,
                        improved=3, tied=15, worsened=2, correctness_transition={'baseline_wrong': 8})
        self.assertFalse(self.errors())
        summary = interpretability.describe(self.manifest)
        self.assertIn('修复率 3/8（37.5%）', summary)
        self.assertIn('新增错误率 2/12（16.7%）', summary)
        self.row.update(improved=0, tied=18, correctness_transition={'baseline_wrong': 0})
        self.assertFalse(self.errors())
        self.assertIn('修复率 未定义（分母为0）', interpretability.describe(self.manifest))
        self.row.update(improved=2, tied=18, worsened=0, correctness_transition={'baseline_wrong': 20})
        self.assertFalse(self.errors())
        self.assertIn('新增错误率 未定义（分母为0）', interpretability.describe(self.manifest))

    def test_transition_requires_feasible_correctness_counts_and_explicit_scope(self):
        self.row.update(outcome='performance', correctness_transition={'baseline_wrong': 15})
        self.assertFalse(self.errors())
        for name, invalid in [('correctness_transition', {'baseline_wrong': 10}),
                              ('correctness_transition', {'baseline_wrong': 72}),
                              ('correctness_transition', {'baseline_wrong': True}),
                              ('outcome', 'interpretability'), ('direction', 'lower')]:
            with self.subTest(name=name, invalid=invalid):
                self.analysis['paired_evidence'] = [dict(self.row, **{name: invalid})]
                self.assertTrue(self.errors())

    def test_no_pairs_can_be_reported_without_fabricating_zero_effect(self):
        self.row.update(improved=0, tied=0, worsened=0)
        self.analysis['status'] = 'partial'
        self.assertFalse(self.errors())
        self.assertIn('未定义（没有可配对观测）', interpretability.describe(self.manifest))
        self.analysis['status'] = 'completed'
        self.assertTrue(self.errors())
        self.analysis['status'] = 'partial'
        self.row['effect'] = dict(estimate=0, estimand='paired mean difference', unit='score')
        self.assertTrue(self.errors())

    def test_paired_summary_uses_the_actual_denominator_and_respects_unknowns(self):
        stats = interpretability.paired_statistics(self.row)
        self.assertEqual((stats['coverage'],stats['unpaired'],stats['improvement_rate']),(.8,20,11/80))
        self.assertNotIn('accuracy_delta',stats)
        self.row.update(outcome='performance',metric='correct',correctness_transition={'baseline_wrong':11})
        stats = interpretability.paired_statistics(self.row)
        self.assertEqual((stats['repair_rate'],stats['new_error_rate'],stats['accuracy_delta']),(1,9/69,2/80))
        self.assertIn('+2.50 个百分点', interpretability.describe(self.manifest))
        self.row.update(improved=0,tied=0,worsened=0,eligible=0,correctness_transition={'baseline_wrong':0})
        stats = interpretability.paired_statistics(self.row)
        for key in ('accuracy_delta','repair_rate','new_error_rate','coverage','improvement_rate'):
            self.assertIsNone(stats[key])
