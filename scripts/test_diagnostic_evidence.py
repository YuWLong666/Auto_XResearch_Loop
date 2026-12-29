import copy
import unittest
import interpretability as x

class DiagnosticEvidenceTests(unittest.TestCase):
    def manifest(self):
        m=x.empty();m['status']='completed'
        m['analyses']=[dict(id='a',run_id='r',level='image',status='completed',issue_ids=[],counts=None,cam={'status':'not_requested'},samples=[],probes=[dict(id='p',kind='concept_activation',status='completed',method='distribution',target='branch output',source_refs=['stats.json'],summary='No separation observed')])]
        return m
    def test_feature_only_completion(self):
        m=self.manifest();self.assertEqual(x.validate(m,{'r'},set()),[])
        self.assertIn('stats.json', x.describe(m))
        m['analyses'][0]['probes'][0]['source_refs']=[]
        self.assertTrue(x.validate(m,{'r'},set()))
    def test_prevalence_cannot_exceed_population(self):
        m=self.manifest();p=dict(id='f',label='small target',rule='area < project threshold',numerator=4,denominator=3,unit='image',split_role='development',source_refs=['errors.json'])
        m['analyses'][0]['failure_patterns']=[p]
        self.assertTrue(x.validate(m,{'r'},set()));p['denominator']=10
        self.assertEqual(x.validate(m,{'r'},set()),[])
        p['numerator']=None;self.assertTrue(x.validate(m,{'r'},set()))
        p['denominator']=None;self.assertEqual(x.validate(m,{'r'},set()),[])
    def test_coverage_unknown_or_conflicting_runs(self):
        m=self.manifest();m['coverage']={'included_run_ids':['r'],'excluded_runs':[{'run_id':'r','reason':'unknown'}]}
        self.assertTrue(x.validate(m,{'r'},set()))
        m['coverage']['excluded_runs']=[{'run_id':'r2','reason':'failed before evaluation'}]
        self.assertEqual(x.validate(m,{'r','r2'},set()),[])
        self.assertTrue(x.validate(m,{'r'},set()))
    def test_legacy_and_summary(self):
        self.assertEqual(x.validate(x.empty(),set(),set()),[])
        self.assertIn('No separation observed',x.describe(self.manifest()))

    def test_inconsistent_coverage_and_duplicate_references(self):
        m = self.manifest()
        runs = {'r', 'r2', 'r3'}
        self.assertFalse(x.validate(dict(m, coverage=dict(included_run_ids=['r'])), runs, set()))
        excluded = dict(run_id='r2', reason='not evaluated')
        for coverage in (dict(included_run_ids=['r2']), dict(included_run_ids=['r','r']),
                         dict(included_run_ids='r'), dict(included_run_ids=[[]]),
                         dict(included_run_ids=['r'], excluded_runs=[excluded,excluded]),
                         dict(included_run_ids=['r'], excluded_runs=[dict(excluded, reason=' ')])):
            with self.subTest(coverage=coverage):
                self.assertTrue(x.validate(dict(m, coverage=coverage), runs, set()))
        m['analyses'][0]['probes'][0]['source_refs'] = ['ref', 'ref']
        self.assertTrue(x.validate(m, runs, set()))

    def test_invalid_shapes_return_diagnostics_without_crashing(self):
        self.assertTrue(x.validate(None, set(), set()))
        for analyses in ([], None, {}, [None]):
            self.assertTrue(x.validate(dict(self.manifest(), analyses=analyses), {'r'}, set()))
        for field, value in [('id', []), ('id', ' '), ('run_id', {}), ('baseline_run_id', 'r'), ('issue_ids', 'i'),
                             ('issue_ids', [[]]), ('samples', None), ('samples', [False]),
                             ('cam', []), ('cam', dict(status='completed', method=' ', target='y', layer='x')),
                             ('probes', [None]), ('failure_patterns', 'bad'), ('paired_evidence', [{}])]:
            with self.subTest(field=field, value=value):
                m = self.manifest()
                m['analyses'][0][field] = value
                self.assertTrue(x.validate(m, {'r'}, {'i'}))

    def test_preview_uses_project_paths_or_http_urls_and_finite_scores(self):
        m = self.manifest()
        sample = dict(id='case/path:1', outcome='unknown', score=0, class_name='positive')
        m['analyses'][0]['samples'] = [sample]
        for path in (None, 'results/case image.png', 'https://example.org/image?id=1'):
            sample['assets'] = {'original':path}
            self.assertFalse(x.validate(m, {'r'}, set()))
        for path in ('', '/raw.png', ' //example.org/raw.png', '..\\raw.png', '../raw.png',
                     'results/%2e%2e/raw.png', '%252e%252e/raw.png', 'bad%3Apath.png', '%ff.png',
                     '%2fraw.png', '%5craw.png', 'https://', 'x\n.png'):
            with self.subTest(path=path):
                sample['assets'] = {'original':path}
                self.assertTrue(x.validate(m, {'r'}, set()))
        sample['assets'] = {}
        for bad in (dict(assets=[]), dict(score=True), dict(score=float('nan')), dict(class_name=' ')):
            m['analyses'][0]['samples'] = [dict(sample, **bad)]
            self.assertTrue(x.validate(m, {'r'}, set()))

    def test_counts_need_observations_and_traceable_sources_even_when_zero_is_positive(self):
        m = self.manifest()
        a = m['analyses'][0]
        a.update(probes=[], counts=dict(tp=3,fp=1,fn=2,tn=4), positive_label=0,
                 threshold=dict(value=0,selected_on='dev',rule='fixed'), population='ten images',
                 split_role='held_out', evidence_refs=['counts.json'])
        self.assertEqual(x.validate(m,{'r'},set()),[])
        text = x.describe(m)
        self.assertIn('精确率分母 4，召回率分母 5', text)
        self.assertIn('正类 0', text)
        self.assertIn('counts.json', text)
        for bad in (dict(counts=dict.fromkeys(a['counts'],0)), dict(counts=[]), dict(threshold=None),
                    dict(evidence_refs=[' ']), dict(evidence_refs='single string')):
            with self.subTest(bad=bad):
                altered = dict(m,analyses=[dict(a,**bad)])
                self.assertTrue(x.validate(altered,{'r'},set()))

    def test_qualitative_pattern_never_becomes_zero_or_none_over_none(self):
        m = self.manifest()
        pattern = dict(id='rare',label='small target',rule='small',unit='image',
                       split_role='dev',source_refs=['slice.json'])
        m['analyses'][0]['failure_patterns'] = [pattern]
        self.assertEqual(x.validate(m,{'r'},set()),[])
        self.assertIn('频率未知', x.describe(m))
        self.assertNotIn('None/None', x.describe(m))
        pattern['source_refs'] = [' ']
        self.assertTrue(x.validate(m,{'r'},set()))

    def test_hypothesis_reference_and_evidence(self):
        import project_system as ps
        s,i,p=ps.initial('x',False)
        s['hypotheses']=[dict(id='h',statement='Scale explains errors',scope='dev only',status='supported',evidence_refs=[])]
        d=dict(summary=s,issues=i,plan=p)
        self.assertIn('hypothesis needs evidence',ps.validate(d))
        s['hypotheses'][0]['status']='proposed'
        p.append(dict(id='p',issue_ids=[],hypothesis_ids=['missing'],dependencies=[],status='proposed'))
        self.assertIn('unknown hypothesis reference',ps.validate(d))
        p[0]['hypothesis_ids']=['h'];self.assertEqual(ps.validate(d),[])

    def test_custom_unit_requires_definition(self):
        m=self.manifest();a=m['analyses'][0];a['level']='sequence'
        self.assertTrue(x.validate(m,{'r'},set()))
        a['unit_definition_ref']='protocol/units.md'
        self.assertEqual(x.validate(m,{'r'},set()),[])
