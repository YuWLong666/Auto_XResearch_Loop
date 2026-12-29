import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import feedback
import project_system as m

class DiagnosticFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.context=dict(analysis_id='a1',run_ids=['r002'],sample_ids=['sample/path:1'],pattern_ids=['fp_small'],source_time='diagnostic-v1',evidence_refs=['results/evidence.json'],observation='小目标漏检',question='是否是尺度，而非语义？')
        self.d=dict(schema_version=1,project_id='demo',draft_id='draft_diag_1',revision=1,status='draft',execution_requested=False,source_time='results-v1',preferences=dict(focus='机制证据',concern='检查尺度',what_if_gpu_hours=None),items=[dict(id='pln_diagnostic',selected=True,issue_ids=['iss001'],dependencies=[],gpu_hours=None,action='probe',hypothesis='scale',prediction='gap shrinks',control='matched',acceptance='receipt',falsification='gap persists',evidence_context=self.context)])
    def test_optional_context_remains_backwards_compatible(self):
        self.assertEqual(feedback.validate_draft(self.d,'demo'),self.d)
        old=copy.deepcopy(self.d);old['items'][0].pop('evidence_context')
        self.assertEqual(feedback.validate_draft(old,'demo'),old)
    def test_malformed_context_rejected_without_converting_annotations_to_evidence(self):
        for value in [None,[],{'run_ids':'r002'},{'sample_ids':['s','s']},{'question':{}},{'source_time':False},{'evidence_refs':[5]}]:
            draft=copy.deepcopy(self.d);draft['items'][0]['evidence_context']=value
            with self.subTest(context=value),self.assertRaises(ValueError):feedback.validate_draft(draft,'demo')
    def test_receive_preserves_original_context_and_does_not_execute(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with contextlib.redirect_stdout(io.StringIO()):m.init(root,'demo',True,True)
            self.d['source_time']=m.load(root)['summary']['source_time']
            incoming=root/'incoming.json';incoming.write_text(m.dump(self.d))
            with contextlib.redirect_stdout(io.StringIO()):m.receive(root,incoming);m.render(root)
            record=json.loads((root/'Summary_Plan/Feedback/draft_diag_1.json').read_text())
            self.assertEqual(record['draft']['items'][0]['evidence_context'],self.context)
            self.assertFalse(record['execution_started'])
            output=(root/'Summary_Plan/Feedback/CURRENT.md').read_text()
            self.assertIn(self.context['question'],output)
            self.assertIn('sample/path:1',output)
    def test_javascript_builder_roundtrip_freshness_and_validation(self):
        js=(m.SKILL/'assets/planning.js').read_text()+'\n'+(m.SKILL/'assets/interpretability.js').read_text()
        script=r'''const assert=require('node:assert/strict'),vm=require('node:vm'),c={};vm.createContext(c);vm.runInContext(INPUT,c);
const p=c.planningFunctions,x=c.interpretabilityFunctions,context=CONTEXT;
const task={run_id:'r002',gradcam:false,error_analysis:false,feature_activation:true,concept_activation:true,max_preview_samples:10};
const draft=x.diagnosticDraft({project_id:'demo',source_time:'results-v1'},task,context,'iss001',null,new Date('2026-11-30T00:00:00Z'));
p.validateDraft(draft,'demo');assert.equal(draft.execution_requested,false);assert.equal(draft.items[0].evidence_context.question,context.question);assert.equal(draft.items[0].diagnostic_request.concept_activation,true);
assert(p.draftPrompt(draft).includes(context.question));assert(p.draftPrompt(draft).includes('sample/path:1'));
assert.throws(()=>p.validateEvidenceContext({run_ids:'r002'}));assert.throws(()=>p.validateEvidenceContext({pattern_ids:['p','p']}));
assert.throws(()=>x.diagnosticDraft({project_id:'demo'}, {...task,feature_activation:false,concept_activation:false},context,'',null));
assert.throws(()=>x.diagnosticDraft({project_id:'demo'},task,context,'',-1));
const data={summary:{runs:[{id:'r002'}]},interpretability:{source_time:'diagnostic-v1',analyses:[{id:'a1',samples:[{id:'sample/path:1'}],failure_patterns:[{id:'fp_small'}]}]}};
assert.equal(p.evidenceChecks(context,data).length,0);data.interpretability.source_time='v2';assert(p.evidenceChecks(context,data).some(x=>x.includes('已变化')));
data.interpretability.analyses=[];assert(p.evidenceChecks(context,data).some(x=>x.includes('未包含原分析')));
'''.replace('INPUT',json.dumps(js)).replace('CONTEXT',json.dumps(self.context))
        result=subprocess.run(['node','-e',script],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=='__main__':unittest.main()
