import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock
import campaign as c
import model_runtime as mr

ADAPTER = r'''
import json,sys,time
from datetime import datetime, timezone
from pathlib import Path
r=json.load(sys.stdin);root=Path.cwd();mode=(root/'mode').read_text() if (root/'mode').exists() else ''
with (root/'calls.txt').open('a') as f:f.write(r['action']+'\n')
def save(name,value):
 p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value));return name
out={k:r[k] for k in ['project_id','campaign_id','action','request_id','config_revision','protocol_ref']}
if r['action']=='probe':
 refs=[];previous=save('fixture/input0.json',{'value':1,'synthetic_protocol_harness':True})
 for n in range(2):
  val=json.loads((root/previous).read_text())['value']
  choice=save(f'fixture/decision{n}.json',{'next_value':val+1,'input':previous,'synthetic_protocol_harness':True})
  registered=save(f'fixture/registered{n}.json',{'intent':f'run{n}','decision_ref':choice})
  result=save(f'fixture/result{n}.json',{'value':json.loads((root/choice).read_text())['next_value'],'registered_ref':registered})
  refs.append(save(f'fixture/round{n}.json',{'project_id':r['project_id'],'campaign_id':r['campaign_id'],'input_result_ref':previous,'decision_ref':choice,'registered_run_ref':registered,'collected_result_ref':result}));previous=result
 capabilities=['continuous_loop','stop_policy','budget','reconcile','small_results','adaptive_review','result_import']
 receipt={k:r[k] for k in ['project_id','campaign_id','config_revision','protocol_ref','request_id']}
 receipt.update(checked_at=datetime.now(timezone.utc).isoformat(),checks={k:True for k in ['connection','environment','smoke']+capabilities[1:]},stop_policy=r['stop_policy'],environment=r['config']['connection'],controller_state_ref=r['config']['execution']['controller_state_ref'],roundtrip_refs=refs,contract_snapshot=r['contract_snapshot'])
 if r['stop_policy'].get('model_runtime',{}).get('enabled'):
  capabilities+=['model_quota_suspend','model_resume']
  receipt['checks'].update(model_quota_suspend=True,model_resume=True)
  recovery={k:r[k] for k in ['project_id','campaign_id','config_revision','protocol_ref','request_id']}
  recovery.update(checks={k:True for k in ['checkpoint_before_call','existing_jobs_preserved','unknown_reconciled','resume_without_duplicate','shared_quota_respected']},interruption_ref=save('fixture/interruption.json',{'test':'simulated quota stop; no provider queried'}),resume_ref=save('fixture/recovery.json',{'test':'synthetic controller recovery protocol'}))
  receipt['model_recovery_ref']=save('fixture/model_recovery.json',recovery)
  if mode=='missing_model':capabilities.remove('model_resume')
 if mode=='missing_adaptive':capabilities.remove('adaptive_review')
 if mode=='wrong_environment':receipt['environment']={'host':'wrong'}
 save('fixture/probe.json',receipt);out.update(capabilities=capabilities,verification_ref='fixture/probe.json')
elif r['action']=='start':
 transport=json.loads((root/'ops/records/research_entry'/r['campaign_id']/'state.json').read_text())
 assert transport['intent_id']==r['intent_id'] and transport['status']=='start_pending'
 save('fixture/controller_state.json',{'identity':'job001','status':'running','intent_id':r['intent_id']})
 if mode=='timeout':time.sleep(3)
 if mode=='overflow':print('X'*(300*1024));sys.exit()
 out.update(status='running',identity='job001')
elif r['action']=='reconcile':
 if mode=='not_started':out.update(status='not_started',definitively_not_started=True)
 else:
  out.update(json.loads((root/'fixture/controller_state.json').read_text()))
  if r['stop_policy'].get('model_runtime',{}).get('enabled'):
   now=datetime.now(timezone.utc).isoformat();cp='cp002' if mode in ('new_checkpoint','wrong_resolution') else 'cp001'
   usage=dict(project_id=r['project_id'],campaign_id=r['campaign_id'],identity='job001',resume_checkpoint=cp,observed_at=now,
    spent_gpu_hours=0,reserved_gpu_hours=0,unknown_gpu_hours=0,model_calls_used=0,reserved_model_calls=0,unknown_model_calls=0,
    completed_runs=0,active_runs=1,unknown_runs=0,measurement_valid=True,metrics={},next_cost=dict(gpu_hours=0,model_calls=1,runs=0))
   if mode=='budget_exhausted':usage['model_calls_used']=r['config']['resources']['model_calls']
   model=dict(schema_version=1,project_id=r['project_id'],campaign_id=r['campaign_id'],identity='job001',resume_checkpoint=cp,observed_at=now,checkpoint_ref='fixture/checkpoint.json',controller_state_ref=r['config']['execution']['controller_state_ref'],
    providers=[dict(id='primary',quota_scope='account_a',state='quota_exhausted' if mode=='quota' else 'available',observed_at=now,retry_attempts=0)],required_provider_ids=['primary'],role_tasks=[],training_jobs=[])
   if mode=='stale_model':model['observed_at']='2000-01-01T00:00:00Z'
   out.update(resume_checkpoint=cp,usage_snapshot_ref=save('fixture/usage.json',usage),model_snapshot_ref=save('fixture/model.json',model))
   if r.get('resume_intent_id'):
    applied=json.loads((root/'fixture/applied.json').read_text()) if (root/'fixture/applied.json').exists() else []
    resolution='applied' if r['resume_intent_id'] in applied else 'unknown'
    if mode in ('not_applied','wrong_resolution'):resolution='not_applied';out['definitively_not_applied']=True
    if mode=='new_checkpoint':resolution='unknown'
    out.update(resume_intent_id=r['resume_intent_id'],resume_resolution=resolution)
elif r['action']=='resume':
 state=json.loads((root/'ops/records/research_entry'/r['campaign_id']/'state.json').read_text())
 assert state['resume_intents'][r['resume_checkpoint']]['status']=='pending'
 if mode=='resume_no_effect':sys.exit(2)
 applied=json.loads((root/'fixture/applied.json').read_text()) if (root/'fixture/applied.json').exists() else []
 if r['resume_intent_id'] not in applied:applied.append(r['resume_intent_id']);save('fixture/applied.json',applied)
 if mode=='resume_timeout':time.sleep(3)
 out.update(status='running',identity='job001',resume_intent_id=r['resume_intent_id'],resume_checkpoint=r['resume_checkpoint'])
elif r['action']=='status':out.update(json.loads((root/'fixture/controller_state.json').read_text()))
elif r['action']=='stop_dispatch':out.update(status='dispatch_stopped',identity='job001')
if mode=='wrong_envelope' and r['action']=='start':out['project_id']='wrong'
print(json.dumps(out))
'''

class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.script=self.root/'adapter.py';self.script.write_text(ADAPTER)
        for name in ['authorization','scope','protocol','acceptance']:(self.root/(name+'.md')).write_text('Synthetic isolated harness: '+name)
        self.config=dict(schema_version=1,project_id='demo',revision=1,local_root='.',connection=dict(transport='local',host=None,remote_root=str(self.root),python=sys.executable),
            goal=dict(text='Tiny controller protocol harness; no scientific training',acceptance_ref='acceptance.md'),
            resources=dict(gpu_hours=10,max_runs=8,deadline='2039-01-01T00:00:00+08:00',confirmation_gpu_hours=2,model_calls=20),
            authorization_ref='authorization.md',scope_ref='scope.md',protocol_ref='protocol.md',
            execution=dict(mode='controller',adapter_argv=[sys.executable,str(self.script)],controller_state_ref='fixture/controller_state.json',validation_ref=None))
    def call(self,action,**kw):return c.run(self.root,action,'camp001',self.config,**kw)
    def test_real_probe_two_round_handoff_start_idempotency_stop(self):
        self.assertEqual(self.call('probe')['status'],'probed')
        self.assertEqual(json.loads((self.root/'fixture/result1.json').read_text())['value'],3)
        self.assertEqual(self.call('start')['status'],'running')
        self.assertTrue(self.call('start')['already_dispatched'])
        self.assertEqual((self.root/'calls.txt').read_text().splitlines().count('start'),1)
        self.assertEqual(self.call('stop_dispatch')['status'],'dispatch_stopped')
        self.assertEqual(json.loads((self.root/'fixture/controller_state.json').read_text())['status'],'running')
    def test_timeout_unknown_cannot_repeat_before_reconcile(self):
        self.call('probe');(self.root/'mode').write_text('timeout')
        result=self.call('start',timeout=.15);self.assertEqual(result['status'],'unknown')
        self.assertEqual(self.call('start')['next_action'],'reconcile')
        (self.root/'mode').write_text('');self.assertEqual(self.call('reconcile')['status'],'running')
        self.assertTrue(self.call('start')['already_dispatched'])
    def test_reconcile_proven_not_started_permits_same_intent_retry(self):
        self.call('probe');(self.root/'mode').write_text('wrong_envelope');self.call('start')
        (self.root/'mode').write_text('not_started');self.assertEqual(self.call('reconcile')['status'],'not_started')
        (self.root/'mode').write_text('');self.assertEqual(self.call('start')['status'],'running')
        state=json.loads((self.root/'ops/records/research_entry/camp001/state.json').read_text());self.assertEqual(state['intent_id'],'camp001_start')
        self.assertEqual(len(state['receipts']),4)
    def test_expired_probe_can_renew_only_after_proven_absence_with_original_scope(self):
        self.call('probe');mode=self.root/'mode';mode.write_text('wrong_envelope');self.call('start')
        with self.assertRaisesRegex(ValueError,'already dispatched'):self.call('probe')
        mode.write_text('not_started')
        self.assertEqual(self.call('reconcile')['status'],'not_started')
        with mock.patch.object(c,'PROBE_TTL_SECONDS',-1):
            with self.assertRaisesRegex(ValueError,'expired'):self.call('start')
        self.config['revision']=2
        with self.assertRaisesRegex(ValueError,'same frozen contract'):self.call('probe')
        self.config['revision']=1;mode.write_text('missing_adaptive')
        self.assertEqual(self.call('probe')['status'],'probe_failed')
        with self.assertRaisesRegex(ValueError,'successful current probe'):self.call('start')
        mode.write_text('');self.assertEqual(self.call('probe')['status'],'probed')
        self.assertEqual(self.call('start')['status'],'running')
        self.assertEqual(json.loads((self.root/'fixture/controller_state.json').read_text())['intent_id'],'camp001_start')
        self.assertEqual((self.root/'calls.txt').read_text().splitlines().count('start'),2)
    def test_invalid_probe_environment_or_adaptive_capability(self):
        for mode in ['missing_adaptive','wrong_environment']:
            (self.root/'mode').write_text(mode);self.assertEqual(self.call('probe')['status'],'probe_failed')
            with self.assertRaises(ValueError):self.call('start')
    def test_failed_reprobe_invalidates_previous_success(self):
        self.call('probe');(self.root/'mode').write_text('missing_adaptive')
        self.assertEqual(self.call('probe')['status'],'probe_failed')
        (self.root/'mode').write_text('')
        with self.assertRaisesRegex(ValueError,'successful current probe'):self.call('start')
    def test_changed_contract_requires_reprobe_and_frozen_status(self):
        self.call('probe');self.config['revision']=2
        with self.assertRaises(ValueError):self.call('start')
        self.call('probe');self.call('start');self.config['execution']['adapter_argv']=['DO_NOT_RUN']
        self.assertEqual(self.call('status')['status'],'running')
    def test_probe_receipt_cannot_change_before_start(self):
        self.call('probe');p=self.root/'fixture/probe.json';p.write_text('{}')
        with self.assertRaises(ValueError):self.call('start')
    def test_referenced_evidence_cannot_change_behind_unchanged_probe(self):
        for name in ('round1','decision0','registered0','result1','input0'):
            self.assertEqual(self.call('probe')['status'],'probed')
            (self.root/f'fixture/{name}.json').write_text('{"changed": true}')
            with self.assertRaisesRegex(ValueError,'probe evidence changed'):
                self.call('start')
        self.assertNotIn('start',(self.root/'calls.txt').read_text().splitlines())
    def test_two_receipt_names_do_not_prove_two_different_rounds(self):
        self.script.write_text(ADAPTER.replace(' capabilities=[',""" save('fixture/round1.json',json.loads((root/'fixture/round0.json').read_text()))
 capabilities=["""))
        result=self.call('probe')
        self.assertEqual(result['status'],'probe_failed')
        self.assertIn('duplicate adaptive',result['error'])
    def test_duplicate_status_in_acknowledgement_preserves_unknown_intent(self):
        self.script.write_text(ADAPTER.replace('print(json.dumps(out))',
            """print((json.dumps(out)[:-1]+',"status":"finished"}') if r['action']=='start' else json.dumps(out))"""))
        self.assertEqual(self.call('probe')['status'],'probed')
        result=self.call('start')
        self.assertEqual(result['status'],'unknown')
        self.assertIn('Duplicate JSON',result['error'])
        self.assertTrue(self.call('start')['already_dispatched'])
        self.assertEqual((self.root/'calls.txt').read_text().splitlines(),['probe','start'])
    def test_reference_and_entry_content_changes_require_reprobe(self):
        self.call('probe');(self.root/'scope.md').write_text('changed scope')
        with self.assertRaisesRegex(ValueError,'content changed'):self.call('start')
        self.call('probe');self.script.write_text(ADAPTER+'\n# changed implementation\n')
        with self.assertRaisesRegex(ValueError,'content changed'):self.call('start')
    def test_probe_expiry_and_future_timestamp(self):
        self.call('probe')
        with mock.patch.object(c,'PROBE_TTL_SECONDS',-1):
            with self.assertRaisesRegex(ValueError,'expired'):self.call('start')
        with self.assertRaisesRegex(ValueError,'future-dated'):c._fresh_probe({'checked_at':'2099-01-01T00:00:00Z'})
    def test_intake_runtime_validation_and_stop_latch(self):
        self.config['connection'].update(transport='ssh',host=None)
        with self.assertRaisesRegex(ValueError,'connection.host'):self.call('probe')
        self.config['connection'].update(transport='local');self.config['resources']['max_runs']=1.5
        with self.assertRaisesRegex(ValueError,'positive integer'):self.call('probe')
        self.config['resources']['max_runs']=8;self.call('probe');self.call('stop_dispatch')
        with self.assertRaisesRegex(ValueError,'dispatch is stopped'):self.call('start')
        self.assertNotIn('start',(self.root/'calls.txt').read_text().splitlines())
    def test_acknowledged_identity_cannot_switch(self):
        self.call('probe');self.call('start')
        (self.root/'fixture/controller_state.json').write_text(json.dumps({'identity':'another','status':'running'}))
        self.assertIn('identity changed',self.call('status')['error'])
        self.assertIn('identity changed',self.call('reconcile')['error'])
        state=json.loads((self.root/'ops/records/research_entry/camp001/state.json').read_text())
        self.assertEqual(state['identity'],'job001')
    def test_bridge_directory_and_start_intent_must_match_record(self):
        self.call('probe');self.call('start')
        path=self.root/'ops/records/research_entry/camp001/state.json'
        state=json.loads(path.read_text())
        for mismatch in (dict(campaign_id='another'),dict(intent_id='another_start')):
            path.write_text(json.dumps(dict(state,**mismatch)))
            with self.assertRaisesRegex(ValueError,'mismatch'):self.call('status')
        self.assertEqual((self.root/'calls.txt').read_text().splitlines(),['probe','start'])
    def test_changed_adapter_cannot_answer_status_or_erase_local_stop(self):
        self.call('probe');self.call('start');self.script.write_text(ADAPTER+'\n# unverified version\n')
        for action in ('status','reconcile','stop_dispatch'):
            self.assertIn('frozen adapter changed',self.call(action)['error'])
        self.assertEqual((self.root/'calls.txt').read_text().splitlines(),['probe','start'])
        self.script.write_text(ADAPTER)
        with self.assertRaisesRegex(ValueError,'dispatch is stopped'):self.call('start')
        self.assertEqual(self.call('status')['status'],'running')
    def test_reconcile_cannot_bind_a_different_intent_after_lost_start(self):
        self.call('probe');(self.root/'mode').write_text('wrong_envelope')
        self.assertEqual(self.call('start')['status'],'unknown')
        path=self.root/'fixture/controller_state.json'
        path.write_text(json.dumps(dict(status='running',identity='job002',intent_id='another_start')))
        self.assertIn('intent_id',self.call('reconcile')['error'])
        self.assertEqual(self.call('start')['next_action'],'reconcile')
    def test_missing_authorization_reference_and_host_mode(self):
        self.config['authorization_ref']='missing.md'
        with self.assertRaises(ValueError):self.call('probe')
        self.config['authorization_ref']='authorization.md';self.config['execution']['mode']='host_agent'
        with self.assertRaises(ValueError):self.call('probe')
        self.assertFalse((self.root/'calls.txt').exists())
    def test_output_limit_and_invalid_reply_are_unknown_not_resubmitted(self):
        self.call('probe');(self.root/'mode').write_text('overflow');self.assertEqual(self.call('start')['status'],'unknown')
        self.assertTrue(self.call('start')['already_dispatched'])
    def test_expired_deadline_blocks_start(self):
        self.config['resources']['deadline']='2000-01-01T00:00:00Z';self.call('probe')
        with self.assertRaises(ValueError):self.call('start')
    def test_paths_and_timeout_limits(self):
        with self.assertRaises(ValueError):c.run(self.root,'probe','../bad',self.config)
        self.config['scope_ref']='../scope.md'
        with self.assertRaises(ValueError):self.call('probe')
        with self.assertRaises(ValueError):c._invoke([sys.executable],{},self.root,46)

class StopPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy=dict(schema_version=1,resources=dict(gpu_hours=10,max_runs=10,model_calls=100,confirmation_gpu_hours=2,deadline='2030-01-01T00:00:00Z'),targets=[dict(metric='recall',op='>=',value=.9),dict(metric='precision',op='>=',value=.95)],stagnation_rounds=None)
        self.state=dict(spent_gpu_hours=3,reserved_gpu_hours=1,unknown_gpu_hours=0,model_calls_used=5,reserved_model_calls=2,unknown_model_calls=0,completed_runs=2,active_runs=1,unknown_runs=0,measurement_valid=True,scope_verified=True,metrics=dict(recall=.85,precision=.96),next_cost=dict(gpu_hours=1,model_calls=2,runs=1))
    def evaluate(self):return c.evaluate_stop(self.policy,self.state,datetime(2026,12,1,tzinfo=timezone.utc))
    def test_continue_reserves_all_costs_and_confirmation(self):
        self.assertEqual(self.evaluate()['decision'],'continue');self.state['reserved_gpu_hours']=5
        self.assertEqual(self.evaluate()['reasons'],['preserve_confirmation_budget'])
    def test_unknown_is_diagnosis_not_zero_or_failure(self):
        self.state['unknown_runs']=1;self.assertEqual(self.evaluate()['decision'],'diagnose')
        self.state['unknown_runs']=0;self.state['unknown_gpu_hours']=1
        self.assertEqual(self.evaluate()['decision'],'diagnose')
    def test_target_is_not_success_without_independent_confirmation(self):
        self.state['metrics']['recall']=.91;self.assertEqual(self.evaluate()['decision'],'confirm')
        self.state['confirmation']=dict(status='passed',evidence_refs=['confirmation.json'])
        self.assertEqual(self.evaluate()['outcome'],'success')
        self.state['metrics']['precision']=.5;self.assertNotEqual(self.evaluate().get('outcome'),'success')
    def test_confirmation_checks_costs_and_remaining_budget(self):
        self.state['metrics']['recall']=.91;self.state['next_cost']['gpu_hours']=7
        self.assertEqual(self.evaluate()['decision'],'stop')
        self.state.pop('next_cost');self.assertEqual(self.evaluate()['decision'],'blocked')
    def test_deadline_max_runs_and_calls(self):
        self.policy['resources']['deadline']='2020-01-01T00:00:00Z';self.assertEqual(self.evaluate()['reasons'],['deadline_reached'])
        self.policy['resources']['deadline']='2030-01-01T00:00:00Z';self.state['completed_runs']=10
        self.assertEqual(self.evaluate()['decision'],'stop')
        self.state['completed_runs']=2;self.state['next_cost']['model_calls']=100
        self.assertEqual(self.evaluate()['decision'],'stop')
    def test_missing_limits_costs_measurement_and_stagnation(self):
        self.state.pop('next_cost');self.assertEqual(self.evaluate()['decision'],'blocked')
        self.state['measurement_valid']=False;self.assertEqual(self.evaluate()['decision'],'diagnose')
        self.state['measurement_valid']=True;self.policy['stagnation_rounds']=3;self.state['no_improvement_rounds']=3
        self.assertEqual(self.evaluate()['reasons'],['predeclared_stagnation_limit'])
    def test_no_targets_does_not_invent_success_and_cpu_zero_gpu_allowed(self):
        self.policy['targets']=[];self.policy['resources']['gpu_hours']=0;self.policy['resources']['confirmation_gpu_hours']=0
        self.state.update(spent_gpu_hours=0,reserved_gpu_hours=0);self.state['next_cost']['gpu_hours']=0
        self.assertEqual(self.evaluate()['decision'],'continue')
        self.state['confirmation']=dict(status='passed',evidence_refs=['review.json']);self.state['acceptance_verified']=True
        self.assertEqual(self.evaluate()['outcome'],'success')
    def test_user_stop_and_bad_numbers(self):
        self.state['user_stop']=True;self.assertEqual(self.evaluate()['outcome'],'user_stopped')
        self.state['user_stop']=False;self.state['unknown_gpu_hours']=float('nan')
        self.assertEqual(self.evaluate()['decision'],'blocked')
    def test_exact_fractional_cost_and_zero_increment_at_limit(self):
        self.policy['resources'].update(gpu_hours=.3,confirmation_gpu_hours=.1,model_calls=7,max_runs=3)
        self.state.update(spent_gpu_hours=.1,reserved_gpu_hours=.1,next_cost=dict(gpu_hours=0,model_calls=0,runs=0))
        self.assertEqual(self.evaluate()['decision'],'continue')
        self.state['next_cost']['gpu_hours']=1e-20
        self.assertEqual(self.evaluate()['decision'],'stop')
        self.state.update(model_calls_used=0,reserved_model_calls=0,spent_gpu_hours=0,reserved_gpu_hours=0)
        self.policy['resources'].update(model_calls=0)
        self.state['next_cost']['gpu_hours']=0
        self.assertEqual(self.evaluate()['decision'],'continue')
        self.state['next_cost']['model_calls']=1
        self.assertEqual(self.evaluate()['decision'],'stop')
    def test_non_numeric_acceptance_starts_confirmation_without_claiming_success(self):
        self.policy['targets']=[]
        self.state.update(acceptance_verified=True,next_cost=dict(gpu_hours=6,model_calls=0,runs=1))
        self.assertEqual(self.evaluate()['decision'],'confirm')
        self.state['next_cost']['gpu_hours']=7
        self.assertEqual(self.evaluate()['decision'],'stop')
    def test_malformed_stop_flags_and_blank_target_cannot_authorize_dispatch(self):
        for key in ('user_stop','candidate_exhausted'):
            self.state[key]='true'
            self.assertEqual(self.evaluate()['decision'],'blocked')
            del self.state[key]
        self.policy['targets'][0]['metric']=' '
        self.assertEqual(self.evaluate()['decision'],'blocked')
    def test_snapshot_identity_and_job_lower_bounds(self):
        ids=dict(project_id='demo',campaign_id='camp001',controller_state_ref='ledger.json',identity='job001',resume_checkpoint='cp001')
        self.state.update(ids)
        for key in ids:
            self.state['model_runtime']=dict(ids,**{key:'another'})
            self.assertEqual(self.evaluate()['decision'],'blocked')
        jobs=[dict(id='a',status='running',identity='id_a')]
        self.state['model_runtime']=dict(ids,training_jobs=jobs)
        self.assertEqual(self.evaluate()['decision'],'continue')
        for status in ('queued','running','submitting','unknown'):
            jobs.append(dict(id='b',status=status,identity='id_b'))
            self.assertEqual(self.evaluate()['decision'],'diagnose')
            jobs.pop()


class ModelResumeTests(unittest.TestCase):
    setUp=CampaignTests.setUp
    def call(self,action,**kw):return c.run(self.root,action,'camp001',self.config,policy=dict(model_runtime=mr.initial_policy()),**kw)
    def start(self):
        self.assertEqual(self.call('probe')['status'],'probed');self.assertEqual(self.call('start')['status'],'running')
    def calls(self):return (self.root/'calls.txt').read_text().splitlines()
    def test_probe_requires_actual_model_recovery_receipt(self):
        (self.root/'mode').write_text('missing_model');self.assertEqual(self.call('probe')['status'],'probe_failed')
    def cli(self,action,code=0,*extra):
        cli=Path(__file__).with_name('project_system.py')
        result=subprocess.run([sys.executable,'-B',str(cli),'campaign','--project-root',str(self.root),
                               '--campaign-action',action,'--campaign-id','camp001',*extra],
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,code,result.stderr+result.stdout)
        return json.loads(result.stdout) if code==0 else result.stderr
    def test_management_cli_uses_frozen_controller_when_dispatch_files_are_invalid(self):
        self.start()
        settings=self.root/'configs';settings.mkdir()
        intake=settings/'onboarding.json'
        intake.write_text(json.dumps(self.config))
        for name in ('stop_policy','model_runtime'):
            path=settings/(name+'.json')
            path.write_text('{"enabled":true,"enabled":false}')
            self.assertEqual(self.cli('status')['status'],'running')
            self.assertEqual(self.cli('reconcile')['status'],'running')
            self.cli('resume',2)
            path.unlink()
        intake.write_text('{"project_id":"demo","extensions":{"clientSecret":"redacted"},"execution":{},"execution":{}}')
        self.assertEqual(self.cli('status')['status'],'running')
        self.assertEqual(self.cli('reconcile')['status'],'running')
        self.cli('resume',2)
        self.assertEqual(self.cli('stop_dispatch')['status'],'dispatch_stopped')
        self.assertNotIn('resume',self.calls())
        self.assertEqual(self.calls().count('start'),1)
    def test_management_cli_never_chooses_foreign_or_ambiguous_project_identity(self):
        self.start()
        settings=self.root/'configs';settings.mkdir()
        intake=settings/'onboarding.json'
        for content in ('{"project_id":"outside"}','{"project_id":"outside","project_id":"demo"}','{}'):
            intake.write_text(content)
            self.cli('stop_dispatch',2)
        intake.write_text(json.dumps(self.config))
        self.cli('status',2,'--project-id','outside')
        (settings/'research_system.json').write_text('{"project_id":"outside"}')
        self.cli('reconcile',2)
        self.assertEqual(self.calls(),['probe','start'])
    def test_probe_preserves_model_recovery_evidence_before_start(self):
        self.assertEqual(self.call('probe')['status'],'probed')
        (self.root/'fixture/recovery.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'probe evidence changed'):self.call('start')
        self.assertEqual(self.calls(),['probe'])
    def test_conflicting_embedded_snapshot_cannot_bypass_quota_pause(self):
        self.start();self.call('reconcile')
        path=self.root/'fixture/usage.json';usage=json.loads(path.read_text())
        embedded=json.loads((self.root/'fixture/model.json').read_text())
        embedded['providers'][0]['state']='quota_exhausted'
        path.write_text(json.dumps(dict(usage,model_runtime=embedded)))
        result=self.call('resume')
        self.assertFalse(result['resume_dispatched'])
        self.assertEqual(result['stop_check']['reasons'],['conflicting_resume_model_snapshots'])
        self.assertNotIn('resume',self.calls())
        self.call('reconcile')
        embedded=json.loads((self.root/'fixture/model.json').read_text())
        path.write_text(json.dumps(dict(json.loads(path.read_text()),model_runtime=embedded)))
        self.assertTrue(self.call('resume')['resume_dispatched'])
    def test_resume_requires_reconcile_and_is_idempotent(self):
        self.start()
        with self.assertRaisesRegex(ValueError,'fresh reconcile'):self.call('resume')
        self.call('reconcile');first=self.call('resume');self.assertEqual(first['status'],'running');self.assertTrue(first['resume_dispatched'])
        self.assertEqual(self.call('resume')['resume_status'],'acknowledged')
        self.assertEqual(self.calls().count('start'),1);self.assertEqual(self.calls().count('resume'),1)
        self.assertEqual(len(json.loads((self.root/'fixture/applied.json').read_text())),1)
    def test_explicit_resume_with_fresh_reconciliation_can_resume_paused_project(self):
        self.start()
        self.call('reconcile')
        path=self.root/'fixture/model.json'
        path.write_text(json.dumps(dict(json.loads(path.read_text()),dispatch_state='paused_user')))
        self.assertTrue(self.call('resume')['resume_dispatched'])
        self.assertEqual(self.calls().count('resume'),1)

    def test_probe_only_cannot_adopt_an_external_controller(self):
        self.call('probe')
        (self.root/'fixture/controller_state.json').write_text(json.dumps(dict(status='running',identity='job001')))
        for action in ('reconcile','status','resume'):
            with self.assertRaisesRegex(ValueError,'start intent'):self.call(action)
        self.assertEqual(self.calls(),['probe'])
    def test_terminal_cannot_be_reopened_by_later_running_observation(self):
        self.start();path=self.root/'fixture/controller_state.json';original=path.read_text()
        path.write_text(json.dumps(dict(status='finished',identity='job001')))
        self.assertEqual(self.call('status')['status'],'finished')
        path.write_text(original)
        self.assertIn('terminal campaign',self.call('reconcile')['error'])
        with self.assertRaisesRegex(ValueError,'terminated'):self.call('resume')
        self.assertNotIn('resume',self.calls())
    def test_terminal_or_uncertain_job_in_model_snapshot_prevents_resume(self):
        self.start()
        for patch,decision in [(dict(dispatch_state='finished'),'stop'),(dict(dispatch_state='stopped'),'stop'),
                               (dict(training_jobs=[dict(id='r1',status='unknown')]),'diagnose')]:
            self.call('reconcile')
            path=self.root/'fixture/model.json'
            path.write_text(json.dumps(dict(json.loads(path.read_text()),**patch)))
            self.assertEqual(self.call('resume')['stop_check']['decision'],decision)
        self.assertNotIn('resume',self.calls())
    def test_failed_status_invalidates_recent_reconcile(self):
        self.start();self.call('reconcile')
        path=self.root/'fixture/controller_state.json'
        path.write_text(json.dumps(dict(status='running',identity='other')))
        self.assertIn('identity changed',self.call('status')['error'])
        with self.assertRaisesRegex(ValueError,'fresh reconcile'):self.call('resume')
        self.assertNotIn('resume',self.calls())
    def test_quota_wait_keeps_existing_controller_and_collection_possible(self):
        self.start();(self.root/'mode').write_text('quota');self.call('reconcile')
        result=self.call('resume');self.assertFalse(result['resume_dispatched']);self.assertEqual(result['stop_check']['decision'],'wait_model')
        self.assertIn('collect_existing',result['stop_check']['control_plane_allowed'])
        self.assertEqual(self.call('status')['status'],'running');self.assertNotIn('resume',self.calls())
    def test_stale_model_and_budget_exhaustion_block_resume(self):
        self.start()
        for mode,decision in [('stale_model','diagnose'),('budget_exhausted','stop')]:
            (self.root/'mode').write_text(mode);self.call('reconcile');self.assertEqual(self.call('resume')['stop_check']['decision'],decision)
        self.assertNotIn('resume',self.calls())
    def test_timeout_unknown_resolves_without_repeating_resume(self):
        self.start();self.call('reconcile');(self.root/'mode').write_text('resume_timeout')
        self.assertIn('timed out',self.call('resume',timeout=.1)['error'])
        (self.root/'mode').write_text('');self.call('reconcile')
        self.assertEqual(self.call('resume')['resume_status'],'acknowledged');self.assertEqual(self.calls().count('resume'),1)
    def test_unknown_intent_cannot_be_bypassed_by_new_checkpoint(self):
        self.start();self.call('reconcile');(self.root/'mode').write_text('resume_timeout');self.call('resume',timeout=.1)
        (self.root/'mode').write_text('new_checkpoint');self.call('reconcile')
        result=self.call('resume');self.assertEqual(result['next_action'],'reconcile');self.assertEqual(result['resume_status'],'unknown')
        self.assertEqual(self.calls().count('resume'),1)
    def test_new_checkpoint_cannot_resolve_unknown_resume_for_old_checkpoint(self):
        self.start();self.call('reconcile');(self.root/'mode').write_text('resume_no_effect')
        first=self.call('resume')
        (self.root/'mode').write_text('wrong_resolution');self.call('reconcile')
        result=self.call('resume')
        self.assertEqual(result['resume_intent_id'],first['resume_intent_id'])
        self.assertEqual(result['next_action'],'reconcile')
        self.assertEqual(self.calls().count('resume'),1)
    def test_proven_not_applied_retries_same_resume_intent(self):
        self.start();self.call('reconcile');(self.root/'mode').write_text('resume_no_effect');self.call('resume')
        state=json.loads((self.root/'ops/records/research_entry/camp001/state.json').read_text());intent=state['resume_intents']['cp001']['intent_id']
        (self.root/'mode').write_text('not_applied');self.call('reconcile');(self.root/'mode').write_text('')
        response=self.call('resume')['response'];self.assertEqual(response['resume_intent_id'],intent)
        self.assertEqual(json.loads((self.root/'fixture/applied.json').read_text()),[intent])
    def test_resume_cannot_reopen_stopped_or_finished_controller(self):
        self.start();self.call('reconcile');self.call('stop_dispatch')
        with self.assertRaisesRegex(ValueError,'stopped'):self.call('resume')
        self.assertNotIn('resume',self.calls())
    def test_changed_contract_and_stale_reconciliation_block_resume(self):
        self.start();self.call('reconcile');(self.root/'scope.md').write_text('changed')
        with self.assertRaisesRegex(ValueError,'contract'):self.call('resume')
        (self.root/'scope.md').write_text('Synthetic isolated harness: scope')
        p=self.root/'ops/records/research_entry/camp001/state.json';state=json.loads(p.read_text());state['resume_reconcile']['observed_at']='2000-01-01T00:00:00Z';p.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError,'fresh reconcile'):self.call('resume')
    def test_current_policy_or_configuration_drift_prevents_resume_but_preserves_query_and_stop(self):
        self.start();self.call('reconcile')
        self.config['resources']['model_calls']=1
        with self.assertRaisesRegex(ValueError,'configuration or policy changed'):self.call('resume')
        self.assertEqual(self.call('status')['status'],'running')
        self.config['resources']['model_calls']=20
        with self.assertRaisesRegex(ValueError,'fresh reconcile'):self.call('resume')
        self.call('reconcile')
        with self.assertRaisesRegex(ValueError,'configuration or policy changed'):
            c.run(self.root,'resume','camp001',self.config,policy=dict(model_runtime=mr.initial_policy(),stagnation_rounds=1))
        self.assertEqual(self.call('stop_dispatch')['status'],'dispatch_stopped')
        self.assertNotIn('resume',self.calls())
    def test_failed_reconcile_invalidates_previous_resume_clearance(self):
        self.start();self.call('reconcile')
        p=self.root/'fixture/controller_state.json';d=json.loads(p.read_text());d['identity']='unrelated_job';p.write_text(json.dumps(d))
        self.assertIn('identity changed',self.call('reconcile')['error'])
        with self.assertRaisesRegex(ValueError,'fresh reconcile'):self.call('resume')
        self.assertNotIn('resume',self.calls())
    def test_model_snapshot_checkpoint_cannot_be_reused_for_new_resume(self):
        self.start();self.call('reconcile')
        p=self.root/'fixture/model.json';d=json.loads(p.read_text());d['resume_checkpoint']='old_checkpoint';p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'model snapshot identity mismatch: resume_checkpoint'):self.call('resume')
        self.assertNotIn('resume',self.calls())
    def test_bad_usage_identity_and_model_ledger_cannot_resume(self):
        self.start();self.call('reconcile');p=self.root/'fixture/usage.json';d=json.loads(p.read_text());d['identity']='other';p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'identity mismatch'):self.call('resume')
        self.call('reconcile');p=self.root/'fixture/model.json';d=json.loads(p.read_text());d['controller_state_ref']='another/ledger.json';p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'ledger mismatch'):self.call('resume')
        self.call('reconcile');p=self.root/'fixture/usage.json';d=json.loads(p.read_text());d['controller_state_ref']='another/ledger.json';p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'ledger mismatch'):self.call('resume')
        self.assertNotIn('resume',self.calls())

if __name__=='__main__':unittest.main()
