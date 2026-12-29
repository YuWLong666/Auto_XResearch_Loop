import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import project_system as ps
import report_store as rs

class ReportStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'project'
        with contextlib.redirect_stdout(io.StringIO()):ps.init(self.root,'p',True,True)
    def render(self):
        with contextlib.redirect_stdout(io.StringIO()):ps.render(self.root)
    def test_indexes_link_real_results_problems_plans_and_preserve_manual(self):
        current=self.root/'Summary_Plan/CURRENT.md';current.write_text('manual continuation')
        self.render();self.assertEqual(rs.inspect(self.root,'p')['errors'],[])
        self.assertIn('r001',(self.root/'Summary_Plan/Results/CATALOG.md').read_text())
        self.assertIn('iss001',(self.root/'Summary_Plan/Problems/CATALOG.md').read_text())
        self.assertIn('pln001',(self.root/'Summary_Plan/Next/CATALOG.md').read_text())
        self.assertEqual(current.read_text(),'manual continuation')
    def test_sources_changed_flag_stale_and_output_mutation_flag_inconsistent(self):
        self.render();path=self.root/'Summary_Plan/summary.json';s=json.loads(path.read_text());s['methods'].append('new reasoning');path.write_text(ps.dump(s))
        r=rs.inspect(self.root,'p');self.assertFalse(r['errors']);self.assertTrue(r['warnings'])
        (self.root/'Summary_Plan/Results/CURRENT.md').write_text('wrong revision')
        self.assertTrue(rs.inspect(self.root,'p')['errors'])
    def test_failed_publish_stays_incomplete_then_can_recover(self):
        original=ps.write
        def fail(path,text):
            if str(path).endswith('Next/PLAN.md'):raise OSError('simulated disk failure')
            original(path,text)
        with patch.object(ps,'write',side_effect=fail),self.assertRaises(OSError):self.render()
        self.assertEqual(rs.inspect(self.root,'p')['state'],'writing')
        self.render();self.assertEqual(rs.inspect(self.root,'p')['state'],'complete')
    def test_foreign_or_unowned_manifest_is_preserved(self):
        self.render();path=self.root/rs.MANIFEST
        prior=json.loads(path.read_text())
        for value in [{},dict(prior,project_id='different')]:
            path.write_text(ps.dump(value))
            with self.assertRaises(ValueError):self.render()
            self.assertEqual(json.loads(path.read_text()),value)
    def test_oversized_manifests_inputs_and_substituted_outputs_not_hashed(self):
        self.render()
        output=self.root/'htmls/research_system/index.html'
        original=Path.open
        def guard(path,*args,**kwargs):
            if path==oversized:raise AssertionError('must reject before opening oversize file')
            return original(path,*args,**kwargs)
        for oversized in [output,self.root/'registry/artifacts.json',self.root/rs.MANIFEST]:
            with oversized.open('wb') as f:f.truncate(64*1024*1024)
            with patch.object(Path,'open',guard):
                if oversized==output:self.assertTrue(rs.inspect(self.root,'p')['errors'])
                elif oversized.name=='artifacts.json':
                    with self.assertRaises(ValueError):rs.inputs(self.root)
                else:
                    with self.assertRaises(ValueError):rs.begin(self.root,'p','now')
    def test_manual_catalog_refused_before_report_mutation(self):
        p=self.root/'Summary_Plan/CATALOG.md';p.write_text('my own notes')
        with self.assertRaises(ValueError):self.render()
        self.assertEqual(p.read_text(),'my own notes');self.assertFalse((self.root/rs.MANIFEST).exists())
    def test_source_changed_during_publication_not_complete(self):
        original=ps.write
        def change(path,text):
            original(path,text)
            if str(path).endswith('Next/PLAN.md'):
                p=self.root/'Summary_Plan/summary.json';s=json.loads(p.read_text());s['scope']='changed';p.write_text(ps.dump(s))
        with patch.object(ps,'write',side_effect=change),self.assertRaises(ValueError):self.render()
        self.assertEqual(rs.inspect(self.root,'p')['state'],'writing')
    def test_modified_output_cannot_be_adopted_as_generated_content(self):
        self.render()
        name='Summary_Plan/Next/PLAN.md';path=self.root/name
        expected=rs.body_signature(path.read_text())
        previous=rs.begin(self.root,'p','now')
        path.write_text('x'*expected['size_bytes'])
        with self.assertRaises(ValueError):rs.finish(self.root,previous,{name:expected})
        self.assertEqual(previous['state'],'writing')
    def test_derived_reference_warns_without_preventing_republication(self):
        path=self.root/'Summary_Plan/summary.json';data=json.loads(path.read_text())
        data['source_refs']=['Summary_Plan/Results/CURRENT.md',rs.MANIFEST]
        path.write_text(ps.dump(data))
        self.render();self.render()
        report=rs.inspect(self.root,'p')
        self.assertFalse(report['errors'])
        self.assertTrue(any('primary evidence' in w for w in report['warnings']))
    def test_archive_cannot_import_newer_or_foreign_summary_after_initial_check(self):
        self.render()
        check=rs.inspect(self.root,'p')
        path=self.root/'Summary_Plan/summary.json';data=json.loads(path.read_text())
        data['project_id']='other';path.write_text(ps.dump(data))
        with patch.object(rs,'inspect',return_value=check),self.assertRaises(ValueError):
            rs.archive_summary(self.root,'p','rev001',True)
        self.assertFalse((self.root/'Summary_Plan/History/rev001').exists())
    def test_generated_output_symlink_escape_rejected(self):
        outside=Path(self.tmp.name)/'outside';outside.mkdir()
        (self.root/'Summary_Plan/Results').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(ValueError):self.render()
        self.assertFalse((outside/'CURRENT.md').exists())

    def test_summary_archive_is_bounded_explicit_and_idempotent(self):
        self.render();before=set(self.root.rglob('*'))
        plan=rs.archive_summary(self.root,'p','rev001')
        self.assertEqual(plan['status'],'preview');self.assertEqual(before,set(self.root.rglob('*')))
        self.assertEqual(rs.archive_summary(self.root,'p','rev001',True)['status'],'archived')
        self.assertEqual(rs.archive_summary(self.root,'p','rev001',True)['status'],'already_archived')
        self.assertFalse((self.root/'Summary_Plan/History/rev001/ckpt').exists())
        self.assertIn('rev001',rs.history_index(self.root))
    def test_summary_archive_rejects_limits_stale_and_collisions(self):
        self.render()
        with self.assertRaises(ValueError):rs.archive_summary(self.root,'p','rev001',True,{'max_file_bytes':1})
        rs.archive_summary(self.root,'p','rev001',True)
        (self.root/'Summary_Plan/History/rev001/summary.json').write_text('{}')
        with self.assertRaises(ValueError):rs.archive_summary(self.root,'p','rev001',True)
        (self.root/'Summary_Plan/summary.json').write_text('{}')
        with self.assertRaises(ValueError):rs.archive_summary(self.root,'p','rev002',True)

    def test_referenced_local_sources_missing_or_same_size_change_detected(self):
        evidence=self.root/'reports';evidence.mkdir();(evidence/'metrics.json').write_text('{"score":0.72}')
        (evidence/'cfg004.json').write_text('{}')
        path=self.root/'Summary_Plan/summary.json';s=json.loads(path.read_text());s['source_refs']=['reports/metrics.json','reports/cfg004.json'];path.write_text(ps.dump(s))
        self.render();self.assertFalse(rs.inspect(self.root,'p')['warnings'])
        (evidence/'metrics.json').write_text('{"score":0.62}')
        self.assertTrue(rs.inspect(self.root,'p')['warnings'])
        self.render();(evidence/'cfg004.json').unlink()
        self.assertTrue(any('missing_local_reference' in w for w in rs.inspect(self.root,'p')['warnings']))
    def test_local_source_index_is_not_marked_remote_undownloaded(self):
        d=ps.load(self.root);a={'artifacts':[dict(id='art1',root='local_project',path='reports/metrics.json',kind='metrics',run_id='r001',size_bytes=12,availability='available',access_status='accessible')]}
        policy={'roots':{'local_project':{'kind':'local'}}}
        text=rs.catalogs(d,a,1,policy)['results/CATALOG.md']
        self.assertIn('本地权威源',text);self.assertIn('accessible',text)
