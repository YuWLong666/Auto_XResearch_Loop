import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import project_system as m
import reproduction as rp

class ReproductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'my_project'
    def start(self,apply=True,paper='https://example.org/paper',paper_id='pap001'):
        with contextlib.redirect_stdout(io.StringIO()):m.paper_init(self.root,None,paper_id,paper,'train_reproduction',apply)
    def fixture(self):
        summary,_,_=m.initial('demo',True)
        p=rp.initial('demo','pap001','fictional paper','train_reproduction')
        p['paper'].update(material='full_text',source_refs=['fictional_fulltext'])
        p['code'].update(origin='official',source_ref='fictional_official_link')
        for k in rp.FIELDS:p['protocol'][k]=dict(value='fixture',status='verified',source_ref='fictional appendix',note='')
        p['claims']=[dict(id='clm001',label='Fictional Table 1',source_ref='fictional paper table 1',metric_key='score',paper_value=.8,unit='fraction',direction='maximize',expected_scope=dict(eval_data='demo',split='dev'),tolerance=.02,tolerance_ref='fictional preregistration')]
        summary['runs'][1]['comparison_scope']=dict(eval_data='demo',split='dev')
        p['comparisons']=[dict(claim_id='clm001',run_id='r002',assessment='matched',assessment_ref='fictional protocol audit',deviations=[])]
        return p,summary
    def test_preview_is_read_only(self):
        self.start(False);self.assertFalse(self.root.exists())
    def test_single_command_initializes_project_and_preserves_edits(self):
        self.start();path=self.root/'Summary_Plan/Reproduction/pap001/reproduction.json'
        p=json.loads(path.read_text());p['next_action']='manual work';path.write_text(m.dump(p))
        entry=self.root/'htmls/index.html';entry.write_text('existing main')
        self.start();self.assertEqual(json.loads(path.read_text())['next_action'],'manual work')
        self.assertEqual(entry.read_text(),'existing main');self.assertTrue((self.root/'RESEARCH_ENTRY.md').exists())
        self.assertEqual(m.load(self.root)['summary']['project_id'],'my_project')
        self.assertTrue((self.root/'htmls/research_system/reproduction.html').exists())
    def test_paper_collision_and_traversal_rejected(self):
        self.start()
        with self.assertRaises(ValueError):self.start(paper='another')
        with self.assertRaises(ValueError):self.start(paper_id='../outside')
        self.assertEqual(len(m.load(self.root)['reproductions']),1)
    def test_empty_task_does_not_claim_readiness_or_results(self):
        self.start();d=m.load(self.root);report=rp.inspect(d['reproductions'][0],d['summary'])
        self.assertFalse(report['protocol_ready']);self.assertFalse(report['rows']);self.assertTrue(report['gaps'])
        cli=subprocess.run(['python3',str(m.SKILL/'scripts/project_system.py'),'paper-check','--project-root',str(self.root)],capture_output=True,text=True)
        self.assertEqual(cli.returncode,1);self.assertFalse(json.loads(cli.stdout)['protocol_ready'])
    def test_matched_values_give_percentage_points_and_relative_change(self):
        p,s=self.fixture();report=rp.inspect(p,s);self.assertEqual(report['errors'],[]);self.assertTrue(report['protocol_ready'])
        r=report['rows'][0];self.assertAlmostEqual(r['delta_points'],1);self.assertAlmostEqual(r['relative_improvement'],1.25)
        self.assertEqual(r['verdict'],'within_declared_tolerance')
    def test_tolerance_boundaries_use_declared_decimal_values(self):
        p,s=self.fixture();p['claims'][0]['tolerance']=.01
        self.assertEqual(rp.inspect(p,s)['rows'][0]['verdict'],'within_declared_tolerance')
        p['claims'][0]['tolerance']=0
        s['runs'][1]['metrics']['score']=.8000000000001
        self.assertEqual(rp.inspect(p,s)['rows'][0]['verdict'],'outside_declared_tolerance')
    def test_reproduction_collection_rejects_foreign_projects(self):
        self.start();path=self.root/'Summary_Plan/Reproduction/pap001/reproduction.json'
        p=json.loads(path.read_text());p['project_id']='other';path.write_text(m.dump(p))
        with self.assertRaises(ValueError):rp.collect(self.root,'my_project')
    def test_incomplete_or_approximate_runs_do_not_gain_reproduction_credit(self):
        for modify in [lambda p,s:s['runs'][1].update(status='running'),lambda p,s:s['runs'][1]['comparison_scope'].update(split='test'),lambda p,s:p['comparisons'][0].update(assessment='approximate'),lambda p,s:p['protocol']['train_budget'].update(status='assumed'),lambda p,s:p['deviations'].append('changed model')]:
            p,s=self.fixture();modify(p,s);row=rp.inspect(p,s)['rows'][0]
            self.assertEqual(row['verdict'],'not_comparable');self.assertIsNone(row['raw_difference'])
    def test_bad_units_missing_source_and_unknown_run_rejected(self):
        p,s=self.fixture();p['claims'][0]['paper_value']=80
        self.assertTrue(rp.inspect(p,s)['errors'])
        p,s=self.fixture();p['claims'][0]['source_ref']=None
        self.assertTrue(rp.inspect(p,s)['errors'])
        p,s=self.fixture();p['comparisons'][0]['run_id']='ghost'
        self.assertTrue(rp.inspect(p,s)['errors'])
    def test_missing_metric_conditions_invalid_scope_and_bad_measurements_are_incomparable(self):
        for mutate in [lambda p,s:s['metric_definitions'][0].update(comparison_keys=['site']),
                       lambda p,s:s['runs'][1].update(comparison_scope=None),
                       lambda p,s:s['runs'][1].update(evidence_refs=['  ']),
                       lambda p,s:s['runs'][1]['metrics'].update(score=81),
                       lambda p,s:p['comparisons'][0].update(assessment_ref='  '),
                       lambda p,s:p['claims'][0].update(expected_scope={'split':'  '})]:
            p,s=self.fixture();mutate(p,s);row=rp.inspect(p,s)['rows'][0]
            self.assertEqual(row['verdict'],'not_comparable');self.assertIsNone(row['raw_difference'])
        p,s=self.fixture();p['claims'][0]['expected_scope']['flag']=True
        s['runs'][1]['comparison_scope']['flag']=1
        self.assertEqual(rp.inspect(p,s)['rows'][0]['verdict'],'not_comparable')
    def test_one_pending_target_does_not_hide_another_targets_result(self):
        p,s=self.fixture()
        p['claims'].append(dict(p['claims'][0],id='clm002',expected_scope={}))
        p['comparisons'].append(dict(p['comparisons'][0],claim_id='clm002'))
        report=rp.inspect(p,s)
        self.assertFalse(report['protocol_ready'])
        self.assertEqual([row['verdict'] for row in report['rows']],['within_declared_tolerance','not_comparable'])
    def test_lower_is_better_zero_reference_and_weights_mode(self):
        p,s=self.fixture();p['mode']='weights_eval'
        for k in ('train_budget','optimizer','learning_rate','batch_size'):p['protocol'][k]=dict(value=None,status='unknown',source_ref=None,note='')
        c=p['claims'][0];c.update(metric_key='latency',unit='seconds',direction='minimize',paper_value=.03,tolerance=None)
        report=rp.inspect(p,s);self.assertTrue(report['protocol_ready']);self.assertGreater(report['rows'][0]['relative_improvement'],0)
        c['paper_value']=0;self.assertIsNone(rp.inspect(p,s)['rows'][0]['relative_improvement'])
        self.assertIn('weights_eval',rp.describe(p,rp.inspect(p,s)))

if __name__=='__main__':unittest.main()
