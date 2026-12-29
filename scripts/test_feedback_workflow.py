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

class FeedbackWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'project'
        with contextlib.redirect_stdout(io.StringIO()):m.init(self.root,'demo',True,True)
        self.summary=m.load(self.root)['summary']
        self.d=dict(schema_version=1,project_id='demo',draft_id='draft_001',revision=1,status='draft',execution_requested=False,source_time=self.summary['source_time'],preferences=dict(focus='机制',concern='先诊断',what_if_gpu_hours=8),items=[dict(id='pln001',selected=True,issue_ids=['iss001'],dependencies=[],gpu_hours=2,action='probe',hypothesis='scale',prediction='gap shrinks',control='matched',acceptance='receipt',falsification='gap persists')])
    def receive(self,d=None):
        f=self.root/'incoming.json';f.write_text(m.dump(d or self.d))
        with contextlib.redirect_stdout(io.StringIO()):m.receive(self.root,f)
    def response(self):
        return dict(schema_version=1,project_id='demo',draft_id='draft_001',draft_revision=1,revision=1,execution_requested=False,reviewer='single agent test fixture',reviewed_source_time=self.summary['source_time'],reassessment='fictional evidence revisited',items=[dict(id='pln001',recommendation='adopt',reason='distinguishes alternatives',next_action='register within actual authorization',evidence_refs=['results/summaries/demo_source.json'],run_ids=['r002'])])
    def respond(self,r):
        f=self.root/'response.json';f.write_text(m.dump(r))
        with contextlib.redirect_stdout(io.StringIO()):m.respond(self.root,f)
    def record(self):return json.loads((self.root/'Summary_Plan/Feedback/draft_001.json').read_text())
    def test_malformed_imports_do_not_enter_inbox(self):
        for mutate in [lambda d:d['preferences'].update(what_if_gpu_hours=-1),lambda d:d['items'][0].update(gpu_hours=True),lambda d:d['items'].append(copy.deepcopy(d['items'][0])),lambda d:d['items'][0].update(dependencies='pln002'),lambda d:d['items'][0].pop('control')]:
            d=copy.deepcopy(self.d);mutate(d)
            with self.assertRaises(ValueError):self.receive(d)
        self.assertFalse((self.root/'Summary_Plan/Feedback/draft_001.json').exists())
    def test_dependency_cycles_are_detected_but_shared_dependencies_are_valid(self):
        nodes=[dict(id='a',dependencies=['b']),dict(id='b',dependencies=['c']),dict(id='c',dependencies=['a'])]
        self.assertEqual(feedback.cycle_path(nodes),['a','b','c','a'])
        nodes[-1]['dependencies']=[];nodes.append(dict(id='d',dependencies=['b']))
        self.assertEqual(feedback.cycle_path(nodes),[])
        data=m.load(self.root);data['plan'][0]['dependencies']=['pln001']
        self.assertTrue(any('cycle' in s for s in m.validate(data)))
    def test_review_round_trip_preserves_original_and_never_executes(self):
        self.receive();r=self.response();self.respond(r);before=self.record()
        self.respond(r);self.assertEqual(before,self.record())
        self.assertEqual(before['draft'],self.d);self.assertEqual(before['status'],'reviewed')
        self.assertFalse(before['execution_started'])
        with contextlib.redirect_stdout(io.StringIO()):m.render(self.root)
        d=json.loads((self.root/'results/summaries/research_system.json').read_text())
        self.assertEqual(d['feedback'][0]['response']['items'][0]['run_ids'],['r002'])
        self.assertEqual(d['summary']['runs'],self.summary['runs'])
    def test_stale_source_revision_and_unknown_runs_are_rejected(self):
        self.receive();before=self.record()
        for key,value in [('reviewed_source_time','old'),('draft_revision',2),('execution_requested',True)]:
            r=self.response();r[key]=value
            with self.assertRaises(ValueError):self.respond(r)
        r=self.response();r['items'][0]['run_ids']=['ghost']
        with self.assertRaises(ValueError):self.respond(r)
        r=self.response();r['items'][0]['evidence_refs']=[]
        with self.assertRaises(ValueError):self.respond(r)
        self.assertEqual(before,self.record())
    def test_partial_dispositions_and_source_changes_leave_candidates_pending(self):
        self.d['items'].append(dict(self.d['items'][0],id='pln002',selected=False))
        self.receive();r=self.response();self.respond(r)
        record=self.record();source=self.summary['source_time']
        self.assertEqual(feedback.pending_ids(record,source),['pln002'])
        self.assertEqual(record['status'],'received')
        packet=m.role_flow.plan(self.root,event='feedback',skip_xai=True)
        self.assertEqual(packet['decision'],'review_pending')
        self.assertEqual(packet['actions'][0]['candidate_ids'],['pln002'])
        self.assertTrue(feedback.pending_review(record,source))
        self.assertIn('待审候选：pln002',feedback.describe([record],source))
        r['revision']=2;r['items'].append(dict(r['items'][0],id='pln002',recommendation='defer'))
        self.respond(r)
        self.assertEqual(feedback.pending_ids(self.record(),source),[])
        self.assertFalse(feedback.pending_review(self.record(),source))
        self.assertEqual(feedback.pending_ids(self.record(),'new'),['pln001','pln002'])
        self.assertFalse(self.record()['execution_started'])
    def test_preference_only_drafts_can_receive_an_overall_review(self):
        source=self.summary['source_time']
        r=dict(self.response(),items=[])
        with self.assertRaises(ValueError):feedback.validate_response(r,dict(draft=self.d),self.summary)
        self.d['items']=[]
        self.receive()
        self.assertTrue(feedback.pending_review(self.record(),source))
        self.assertIn('待整体回应用户偏好',feedback.describe([self.record()],source))
        self.respond(r)
        self.assertFalse(feedback.pending_review(self.record(),source))
        self.assertTrue(feedback.pending_review(self.record(),'new'))
        self.assertFalse(self.record()['execution_started'])
        blank=dict(draft=dict(self.d,preferences=dict(focus='   ',concern='')))
        self.assertFalse(feedback.pending_review(blank,source))
        with self.assertRaises(ValueError):feedback.validate_response(r,blank,self.summary)
        blank['draft']['preferences']['what_if_gpu_hours']=0
        self.assertTrue(feedback.pending_review(blank,source))
    def test_misfiled_draft_or_foreign_receipt_cannot_reach_dashboard(self):
        self.receive();self.respond(self.response())
        path=self.root/'Summary_Plan/Feedback/draft_001.json'
        old=self.record()
        for key,change in [('draft',dict(project_id='elsewhere')),('draft',dict(draft_id='other')),
                           ('response',dict(project_id='elsewhere')),('response',dict(draft_revision=True))]:
            record=copy.deepcopy(old);record[key].update(change);path.write_text(m.dump(record))
            with self.subTest(change=change),self.assertRaises(ValueError):
                feedback.collect(self.root,'demo')
        old['draft']['project_id']='elsewhere'
        with self.assertRaises(ValueError):feedback.validate_response(self.response(),old,self.summary)
    def test_revision_history_survives_new_user_draft(self):
        self.receive();self.respond(self.response());d=copy.deepcopy(self.d);d['revision']=2;d['preferences']['concern']='also inspect FN';self.receive(d)
        self.assertEqual(self.record()['status'],'received');self.assertNotIn('response',self.record())
        old=json.loads((self.root/'Summary_Plan/Feedback/History/draft_001_d001_r001.json').read_text())
        self.assertEqual(old['draft'],self.d);self.assertEqual(old['response']['revision'],1)
    def test_reviewer_revisions_conflict_and_supersede_explicitly(self):
        self.receive();r=self.response();self.respond(r);r['items'][0]['reason']='changed'
        with self.assertRaises(ValueError):self.respond(r)
        r['revision']=2;self.respond(r)
        self.assertEqual(self.record()['response']['revision'],2)
    def test_lab_probe_references_require_text_and_survive_review(self):
        item=self.d['items'][0]
        for bad in (False,[],42,' ',''):
            item['evidence_context']={'lab_probe_id':bad}
            with self.subTest(value=bad),self.assertRaisesRegex(ValueError,'lab_probe_id'):
                self.receive()
        item['evidence_context']=dict(analysis_id='a1',lab_probe_id='lab_7',paired_evidence_id='pair_12')
        self.receive()
        record=self.record()
        self.assertEqual(record['draft'],self.d)
        report=feedback.describe([record],self.summary['source_time'])
        self.assertIn('实验探针 lab_7',report)
        self.assertIn('配对证据 pair_12',report)
        self.assertFalse(record['execution_started'])

    def test_overview_cancellations_are_read_only_even_with_stale_draft(self):
        assets=m.SKILL/'assets'
        dashboard=(assets/'dashboard.html').read_text()
        self.assertNotIn('版本4.0',dashboard)
        self.assertIn('沿用原协议',(assets/'onboarding.html').read_text())
        scripts=[dashboard.rsplit('<script>',1)[1].split('</script>',1)[0],
                 (assets/'planning.js').read_text(),(assets/'feedback.js').read_text()]
        checks=r'''const assert=require('node:assert/strict'),vm=require('node:vm');
const d=DRAFT, original=d.items[0], record={draft:d}, scripts=SCRIPTS;
const review={revision:3,stage:'diagnose',reason:'<unsafe> evidence',evidence:{runs:['r_1'],analyses:['a_1'],papers:['paper_1']},action:'cancel'};
const plan=[{...original,status:'cancelled',priority:1,adaptive_review:review},
            {...original,id:'pln002',status:'proposed',priority:5,action:'new candidate',adaptive_review:{...review,reason:'new signal',action:'add'}}];
const data={summary:{project_id:'demo',conclusions:[],runs:[]},issues:[{id:'iss001'}],plan,feedback:[record]};
const elements={},el=id=>elements[id]??={value:'',append(){},after(){},querySelectorAll(){return []}};
el('snapshot-data').textContent=JSON.stringify(data);el('issue-filter').value='all';
const c={document:{body:{dataset:{view:'overview'}},head:el('head'),createElement:el,getElementById:el,querySelector:el},
         localStorage:{getItem:()=>JSON.stringify(d)}};
vm.createContext(c);for(const script of scripts)vm.runInContext(script,c);
const p=c.planningFunctions, [next,history]=el('home').innerHTML.split('<section id="cancelled-plans">');
assert(!next.includes('pln001'));assert(next.includes('pln002'));assert(!el('issue-cards').innerHTML.includes('pln001'));
for(const s of ['pln001','&lt;unsafe&gt; evidence','r_1','a_1','paper_1','修订 3','diagnose'])assert(history.includes(s),s);
assert(!history.includes('<unsafe>'));assert(!history.includes('pln002'));
const list=el('planning-list').innerHTML;assert(list.includes('优先级 5/5'));assert(list.includes('new signal'));
assert(!list.includes('pln001'));assert(!list.includes('checked'));assert(el('planning-editor').innerHTML.includes('new candidate'));
el('planning-restore').onclick();assert(el('planning-status').textContent.includes('跳过 1'));
assert(!el('planning-list').innerHTML.includes('pln001'));assert(el('planning-checks').innerHTML.includes('选中 0'));
assert.equal(p.draftChecks(d,[],9,plan).known_gpu_hours,0);assert(!p.draftPrompt(d,plan).includes('pln001'));
assert.equal(p.currentDraft(d,plan).revision,2);assert.equal(p.activeItems(plan).length,1);
const revised=c.feedbackFunctions.replyDraft(record,'note',plan);
assert.equal(revised.items.length,0);assert.equal(revised.revision,2);assert.equal(revised.execution_requested,false);
assert.equal(d.items.length,1);assert.equal(d.revision,1);
assert.equal(p.activeItems(d.items,[{...plan[0],status:'proposed'}]).length,1);
const context={analysis_id:'a1',source_time:'snapshot',lab_probe_id:'lab_7'};
for(const id of [false,[],42,' ',''])assert.throws(()=>p.validateEvidenceContext({lab_probe_id:id}));
assert(p.evidenceText(context).includes('lab_7'));
const analysis={id:'a1',probes:[{kind:'lab_review',id:'lab_7'}]};
const snapshot={interpretability:{analyses:[analysis],source_time:'snapshot'}};
assert.equal(p.evidenceChecks(context,snapshot).length,0);
analysis.probes[0].kind='other';assert(p.evidenceChecks(context,snapshot).some(s=>s.includes('lab_7')));
analysis.probes=[];assert(p.evidenceChecks(context,snapshot).some(s=>s.includes('lab_7')));
'''.replace('DRAFT',json.dumps(self.d)).replace('SCRIPTS',json.dumps(scripts))
        proc=subprocess.run(['node'],input=checks,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_javascript_scope_cycles_and_feedback_freshness(self):
        dashboard=(m.SKILL/'assets/dashboard.html').read_text().rsplit('<script>',1)[1].split('</script>',1)[0]
        js=dashboard+'\n'+(m.SKILL/'assets/planning.js').read_text()+'\n'+(m.SKILL/'assets/feedback.js').read_text()
        checks=r'''const assert=require('node:assert/strict'),vm=require('node:vm'),c={};vm.createContext(c);vm.runInContext(INPUT,c);
const a={id:'a',status:'finished',endpoint_verified:true,protocol_id:'p',seed:7,endpoint:'last',metrics:{x:.8},comparison_scope:{split:'dev',hardware:'v100'}},b={...a,id:'b',comparison_scope:{split:'test',hardware:'v100'}};
const metric={key:'x',direction:'maximize',unit:'fraction',comparison_keys:['split']};assert.equal(c.researchFunctions.compare(a,b,metric).compatible,false);assert.equal(c.researchFunctions.compare(a,{...b,comparison_scope:{}},metric).compatible,false);assert.equal(c.researchFunctions.compare(a,{...b,comparison_scope:{split:'dev',hardware:'3090'}},metric).compatible,true);
metric.comparison_keys=['split','hardware'];assert.equal(c.researchFunctions.compare(a,{...b,comparison_scope:{split:'dev',hardware:'3090'}},metric).compatible,false);
metric.comparison_keys=[];assert.equal(c.researchFunctions.compare(a,b,metric).compatible,false);
const partial=c.feedbackFunctions.feedbackState({draft:{items:[{id:'a'},{id:'b'}]},response:{reviewed_source_time:'s',items:[{id:'a'}]}},'s');
assert.equal(partial.reviewed,false);assert.equal(partial.pending.join(','),'b');
const nodes=[{id:'a',dependencies:['b']},{id:'b',dependencies:['a']}];assert.equal(c.planningFunctions.dependencyCycle(nodes).join(','),'a,b,a');nodes[1].dependencies=[];assert.equal(c.planningFunctions.dependencyCycle(nodes).length,0);
assert.equal(c.feedbackFunctions.feedbackState({response:{reviewed_source_time:'old'}},'new').stale,true);assert.equal(c.feedbackFunctions.feedbackState({},null).execution_started,false);
const d=DRAFT;assert.throws(()=>c.planningFunctions.validateDraft({...d,preferences:{focus:'x',what_if_gpu_hours:-1}},'demo'));c.planningFunctions.validateDraft(d,'demo');'''.replace('INPUT',json.dumps(js)).replace('DRAFT',json.dumps(self.d))
        proc=subprocess.run(['node','-e',checks],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)

if __name__=='__main__':unittest.main()
