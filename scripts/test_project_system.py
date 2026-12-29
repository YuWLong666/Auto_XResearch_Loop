import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location('project_system',HERE/'project_system.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class ProjectSystemTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'project'
    def init(self,example=False):
        with contextlib.redirect_stdout(io.StringIO()):m.init(self.root,'demo',True,example)
    def render(self):
        with contextlib.redirect_stdout(io.StringIO()):m.render(self.root)
    def test_cyclic_baselines_and_blank_references_cannot_support_a_result(self):
        self.init(True)
        data=m.load(self.root)
        a,b=data['summary']['runs'][:2]
        a['baseline_id']=b['id']
        b['baseline_id']=a['id']
        b['evidence_refs']=['  ']
        errors=m.validate(data)
        self.assertTrue(any('baseline cycle' in e for e in errors))
        self.assertTrue(any('invalid evidence' in e for e in errors))

    def test_source_mutation_during_load_does_not_publish_mixed_revision(self):
        self.init()
        self.render()
        prior=(self.root/m.report_store.MANIFEST).read_bytes()
        load=m.load
        def changed(root):
            data=load(root)
            (root/'Summary_Plan/summary.json').write_text(m.dump(dict(data['summary'],scope='changed')))
            return data
        with patch.object(m,'load',changed):
            with self.assertRaisesRegex(ValueError,'changed while loading'):
                self.render()
        self.assertEqual(prior,(self.root/m.report_store.MANIFEST).read_bytes())

    def test_scoped_intake_and_feedback_paths(self):
        self.root.mkdir()
        external=self.root.parent/'outside'
        external.mkdir()
        (self.root/'configs').symlink_to(external,target_is_directory=True)
        with self.assertRaises(ValueError):
            self.init()
        self.assertEqual(list(external.iterdir()),[])

    def test_dry_run_does_not_create_project(self):
        with contextlib.redirect_stdout(io.StringIO()):m.init(self.root,'demo',False,False)
        self.assertFalse(self.root.exists())
    def test_empty_project_has_unknown_not_fake_results(self):
        self.init();self.render();d=m.load(self.root)
        self.assertFalse(d['summary']['runs']);self.assertIsNone(d['summary']['source_time'])
        self.assertIn('尚无可核验结论',(self.root/'Summary_Plan/PROJECT_CONCLUSIONS.md').read_text())
    def test_existing_main_and_manual_records_survive(self):
        self.init();(self.root/'htmls').mkdir();(self.root/'htmls/index.html').write_text('existing main')
        manual=self.root/'Summary_Plan/CURRENT.md';manual.write_text('existing continuation')
        self.init();self.render()
        self.assertEqual((self.root/'htmls/index.html').read_text(),'existing main')
        self.assertEqual(manual.read_text(),'existing continuation')
    def test_example_cannot_mix_into_real_project(self):
        self.init()
        with self.assertRaises(ValueError):self.init(example=True)
        self.assertFalse(m.load(self.root)['summary']['is_example'])
    def test_example_links_and_negative_conclusion_exist(self):
        self.init(True);self.render();d=m.load(self.root)
        self.assertEqual(m.validate(d),[])
        self.assertIn('负结果/反证',(self.root/'Summary_Plan/PROJECT_CONCLUSIONS.md').read_text())
        self.assertTrue((self.root/'Summary_Plan/Problems/CURRENT.md').exists())
        html=self.root/'htmls/research_system/index.html'
        for ref in re.findall(r'href="([^"?]+)"',html.read_text().split('<script id=')[0]):
            target=ref.split('#')[0]
            if target:self.assertTrue((html.parent/target).exists(),ref)
    def test_missing_evidence_and_dangling_reference_rejected(self):
        self.init(True);d=m.load(self.root);d['summary']['conclusions'][0]['evidence_refs']=[]
        d['issues'][0]['run_ids'].append('ghost');d['plan'][0]['status']='accepted'
        errors=m.validate(d)
        self.assertTrue(any('claim evidence' in x for x in errors))
        self.assertTrue(any('missing run' in x for x in errors))
        self.assertTrue(any('decision reference' in x for x in errors))
    def test_injection_is_data_not_script(self):
        self.init(True);p=self.root/'Summary_Plan/summary.json';d=json.loads(p.read_text());d['methods']=['</script><script>BAD()</script>'];p.write_text(m.dump(d));self.render()
        text=(self.root/'htmls/research_system/index.html').read_text()
        self.assertNotIn('</script><script>BAD()',text)
    def draft(self):
        return dict(schema_version=1,project_id='demo',draft_id='draft_001',revision=1,status='draft',execution_requested=False,source_time=None,preferences=dict(focus='机制',what_if_gpu_hours=10),items=[])
    def test_receive_draft_is_idempotent_and_does_not_execute(self):
        self.init();p=Path(self.tmp.name)/'draft.json';d=self.draft();p.write_text(m.dump(d))
        with contextlib.redirect_stdout(io.StringIO()):m.receive(self.root,p)
        inbox=self.root/'Summary_Plan/Feedback/INBOX.md';before=inbox.read_text()
        with contextlib.redirect_stdout(io.StringIO()):m.receive(self.root,p)
        self.assertEqual(inbox.read_text(),before)
        receipt=json.loads((self.root/'Summary_Plan/Feedback/draft_001.json').read_text())
        self.assertFalse(receipt['execution_started']);self.assertEqual(receipt['status'],'received')
        d['revision']=2;d['preferences']['focus']='效率';p.write_text(m.dump(d))
        with contextlib.redirect_stdout(io.StringIO()):m.receive(self.root,p)
        d['revision']=1;p.write_text(m.dump(d))
        with self.assertRaises(ValueError):m.receive(self.root,p)
    def test_receive_refuses_cross_project_and_execution_flag(self):
        self.init();p=Path(self.tmp.name)/'draft.json';d=self.draft();d['project_id']='other';p.write_text(m.dump(d))
        with self.assertRaises(ValueError):m.receive(self.root,p)
        d['project_id']='demo';d['execution_requested']=True;p.write_text(m.dump(d))
        with self.assertRaises(ValueError):m.receive(self.root,p)
    def test_planning_costs_and_missing_design(self):
        js=(m.SKILL/'assets/planning.js').read_text()
        checks=r'''const assert=require('node:assert/strict'),vm=require('node:vm'),ctx={};vm.createContext(ctx);vm.runInContext(INPUT,ctx);
const f=ctx.planningFunctions,p={id:'p1',selected:true,issue_ids:['i1'],dependencies:[],gpu_hours:8,action:'probe',hypothesis:'h',prediction:'p',control:'',acceptance:'',falsification:''};
const d={schema_version:1,project_id:'demo',draft_id:'draft_001',revision:1,status:'draft',execution_requested:false,preferences:{focus:'mechanism',what_if_gpu_hours:10},items:[p,{...p,id:'p2'}]};
f.validateDraft(d,'demo');const c=f.draftChecks(d,['i1'],null);assert.equal(c.known_gpu_hours,16);assert(c.messages.some(x=>x.includes('超过预演预算')));assert(c.messages.some(x=>x.includes('缺少 control')));assert(c.messages.some(x=>x.includes('真实授权剩余额度未接入')));
assert.throws(()=>f.validateDraft(d,'other'));assert.throws(()=>f.validateDraft({...d,execution_requested:true},'demo'));assert(f.draftPrompt(d).includes('尚未执行'));assert.equal(d.execution_requested,false);'''.replace('INPUT',json.dumps(js))
        proc=subprocess.run(['node','-e',checks],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
    def test_optional_diagnostics_do_not_start_or_require_cam(self):
        self.init();self.render();d=m.load(self.root)
        self.assertEqual(d['interpretability']['status'],'not_requested')
        self.assertEqual(d['interpretability']['analyses'],[])
        self.assertTrue((self.root/'htmls/research_system/interpretability.html').exists())
        (self.root/'results/summaries/interpretability.json').unlink()
        self.render()  # Old projects without the optional manifest still render.
    def test_precision_recall_are_not_accuracy_or_false_positive_rate(self):
        from interpretability import metrics
        a=metrics(dict(tp=40,fp=10,fn=20,tn=30))
        self.assertAlmostEqual(a['precision'],.8);self.assertAlmostEqual(a['recall'],2/3)
        self.assertAlmostEqual(a['fpr'],.25);self.assertNotEqual(a['fpr'],1-a['precision'])
        self.assertAlmostEqual(a['accuracy'],.7)
        b=metrics(dict(tp=0,fp=0,fn=0,tn=5))
        self.assertIsNone(b['precision']);self.assertIsNone(b['recall']);self.assertIsNone(b['f1'])
    def test_diagnostics_require_threshold_scope_and_real_cam_metadata(self):
        from interpretability import validate
        a=dict(id='dia001',run_id='r001',level='image',status='completed',counts=dict(tp=4,fp=1,fn=2,tn=3),cam=dict(status='completed'),samples=[])
        x=dict(schema_version=1,mode='on_demand',status='completed',analyses=[a])
        errors=validate(x,{'r001'},set())
        self.assertTrue(any('threshold' in e for e in errors))
        self.assertTrue(any('population' in e for e in errors))
        self.assertTrue(any('CAM needs' in e for e in errors))
        a.update(threshold=dict(value=.5,selected_on='dev',rule='fixed'),positive_label='anomaly',population='10 images',split_role='development',evidence_refs=['receipt.json'],cam=dict(method='Grad-CAM',target='anomaly logit',layer='layer4',status='requested'))
        self.assertEqual(validate(x,{'r001'},set()),[])
        a['samples']=[dict(id='s1',outcome='FP',assets=dict(cam='javascript:BAD()'))]
        self.assertTrue(any('asset' in e for e in validate(x,{'r001'},set())))
    def test_cam_only_diagnostic_can_complete_without_error_counts(self):
        from interpretability import validate
        a=dict(id='dia001',run_id='r001',level='image',status='completed',counts=None,
               cam=dict(method='Grad-CAM',target='class logit',layer='layer4',status='completed'))
        x=dict(schema_version=1,mode='on_demand',status='completed',analyses=[a])
        self.assertEqual(validate(x,{'r001'},set()),[])
        a['cam']['status']='requested'
        self.assertTrue(any('missing counts' in e for e in validate(x,{'r001'},set())))
    def test_js_diagnostic_counts_and_image_reference_rules(self):
        js=(m.SKILL/'assets/interpretability.js').read_text()
        checks=r'''const assert=require('node:assert/strict'),vm=require('node:vm'),ctx={};vm.createContext(ctx);vm.runInContext(INPUT,ctx);
const f=ctx.interpretabilityFunctions,a=f.confusionMetrics({tp:40,fp:10,fn:20,tn:30});assert.equal(a.precision,.8);assert.equal(a.recall,2/3);assert.equal(a.fpr,.25);assert.equal(f.confusionMetrics({tp:0,fp:0,fn:0,tn:3}).recall,null);assert.equal(f.confusionMetrics(null).precision,null);assert.equal(f.previewPath('javascript:BAD()'),null);assert.equal(f.previewPath('../raw.png'),null);assert.equal(f.previewPath('results/figures/cam.png'),'../../results/figures/cam.png');'''.replace('INPUT',json.dumps(js))
        proc=subprocess.run(['node','-e',checks],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
    def test_browser_math_and_comparability(self):
        js=(m.SKILL/'assets/dashboard.html').read_text().rsplit('<script>',1)[1].split('</script>',1)[0]
        checks=r'''
const assert=require('node:assert/strict'),vm=require('node:vm');
const ctx={};vm.createContext(ctx);vm.runInContext(INPUT,ctx);
const {compare,eligible,fmt,flatten}=ctx.researchFunctions;
const a={status:'finished',endpoint_verified:true,protocol_id:'p',seed:7,endpoint:'last',metrics:{x:.8}},b={...a,metrics:{x:1}};
const m={key:'x',direction:'minimize',unit:'number'};
assert(Math.abs(compare(a,b,m).relative_improvement-20)<1e-9);
assert.equal(compare(a,{...b,seed:8},m).compatible,false);
assert.equal(compare(a,{...b,protocol_id:'other'},m).compatible,false);
assert.equal(compare(a,{...b,metrics:{x:0}},m).relative_improvement,null);
assert.equal(eligible({...a,status:'running'},'x'),false);
assert.equal(eligible({...a,endpoint_verified:false},'x'),false);
assert.equal(fmt(null,{unit:'fraction'}),'缺失');
assert.equal(fmt(.8123,{unit:'fraction'}),'81.23%');
assert.equal(flatten({head:{width:3}})['head.width'],'3');
console.log('JS behavior checks passed');
'''.replace('INPUT',json.dumps(js))
        p=subprocess.run(['node','-e',checks],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)

if __name__=='__main__':unittest.main()
