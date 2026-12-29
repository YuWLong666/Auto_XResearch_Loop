import copy
from datetime import datetime,timedelta,timezone
import unittest
import model_runtime as m

NOW=datetime(2026,12,1,0,0,tzinfo=timezone.utc)

def role(ident='role001',**values):
    item=dict(id=ident,status='pending',provider_id='primary',input_revision='rev1',current_input_revision='rev1',dependencies=[],job_ids=[])
    item.update(values);return item

def snapshot():
    return dict(schema_version=1,project_id='demo',observed_at=NOW.isoformat(),
                checkpoint_ref='ops/records/model_runtime/checkpoint.json',controller_state_ref='ops/ledger.json',
                providers=[dict(id='primary',quota_scope='shared_account',state='available',observed_at=NOW.isoformat(),retry_attempts=0)],
                required_provider_ids=['primary'],role_tasks=[],training_jobs=[])

class ModelRuntimeTests(unittest.TestCase):
    def setUp(self):self.policy=m.initial_policy();self.snapshot=snapshot()
    def gate(self):return m.evaluate(self.policy,self.snapshot,NOW)
    def plan(self):return m.plan_resume(self.policy,self.snapshot,NOW)
    def test_ready_requires_a_fresh_positive_observation_not_remaining_tokens(self):
        self.assertEqual(self.gate()['decision'],'ready')
        self.snapshot['providers'][0]['state']='unknown'
        self.assertEqual(self.gate()['decision'],'reconcile')
    def test_quota_and_auth_do_not_retry_or_choose_fallback(self):
        for state in ('quota_exhausted','auth_error'):
            self.snapshot['providers'][0]['state']=state
            out=self.gate();self.assertEqual(out['decision'],'wait_model')
            self.assertIsNone(out['retry_at']);self.assertFalse(out['automatic_retry']);self.assertFalse(out['automatic_fallback'])
    def test_rate_limit_backoff_is_advice_and_needs_fresh_observation(self):
        p=self.snapshot['providers'][0];p.update(state='rate_limited',retry_attempts=1,retry_after=(NOW+timedelta(seconds=90)).isoformat())
        out=self.gate();self.assertEqual(out['retry_at'],(NOW+timedelta(seconds=90)).isoformat())
        self.assertFalse(out['execution_started'])
        self.assertEqual(m.evaluate(self.policy,self.snapshot,NOW+timedelta(seconds=91))['decision'],'wait_model')
    def test_no_unbounded_retry_sleep(self):
        p=self.snapshot['providers'][0];p.update(state='transient_error',retry_attempts=3)
        self.assertIsNone(self.gate()['retry_at'])
        p.update(retry_attempts=0,retry_after=(NOW+timedelta(days=1)).isoformat())
        self.assertIsNone(self.gate()['retry_at'])
    def test_polling_same_observation_cannot_postpone_recheck_or_retry_automatically(self):
        self.snapshot['providers'][0].update(state='rate_limited',retry_attempts=1)
        for seconds in (0,30,60,80):
            out=m.evaluate(self.policy,self.snapshot,NOW+timedelta(seconds=seconds))
            self.assertEqual(out['retry_at'],(NOW+timedelta(seconds=60)).isoformat())
            self.assertEqual(out['recheck_due'],seconds>=60)
            self.assertFalse(out['automatic_retry'])
            self.assertEqual(out['decision'],'wait_model')
    def test_stale_and_future_state_require_refresh(self):
        for age in (-61,301):
            self.snapshot['observed_at']=(NOW-timedelta(seconds=age)).isoformat()
            self.assertEqual(self.gate()['decision'],'reconcile')
            self.assertEqual(self.plan()['actions'][0]['action'],'refresh_checkpoint')
    def test_provider_cannot_hide_staleness_with_new_checkpoint(self):
        self.snapshot['providers'][0]['observed_at']=(NOW-timedelta(minutes=6)).isoformat()
        self.assertEqual(self.gate()['decision'],'reconcile')
    def test_shared_scope_is_blocked_but_independent_pool_can_resume(self):
        self.snapshot['providers'] += [dict(self.snapshot['providers'][0],id='same_account_model'),dict(self.snapshot['providers'][0],id='other',quota_scope='other_account')]
        self.snapshot['providers'][0]['state']='quota_exhausted'
        self.snapshot['role_tasks']=[role('same',provider_id='same_account_model'),role('independent',provider_id='other')]
        actions={a['id']:a['action'] for a in self.plan()['actions']}
        self.assertEqual(actions,dict(same='wait_for_model',independent='resume_role'))
        self.snapshot['required_provider_ids'].append('other')
        self.assertEqual(self.gate()['affected_provider_ids'],['primary','same_account_model'])
        self.assertEqual(self.gate()['quota_scopes'],['shared_account'])
    def test_running_unknown_and_partial_roles_reconcile_before_new_call(self):
        for state in ('running','unknown','partial'):
            self.snapshot['role_tasks']=[role(status=state,request_id='request001')]
            self.assertEqual(self.gate()['decision'],'reconcile')
            self.assertEqual(self.plan()['actions'][0]['action'],'reconcile_role_request')
            self.snapshot['role_tasks'][0].pop('request_id')
            self.assertEqual(self.gate()['decision'],'blocked')
    def test_resume_does_not_repeat_completed_same_input_roles(self):
        self.snapshot['role_tasks']=[role(status='completed',output_ref='roles/result001.json',committed=True)]
        action=self.plan()['actions'][0]
        self.assertEqual(action['action'],'reuse_completed_role')
    def test_changed_input_or_uncommitted_result_requires_new_review(self):
        for change in (dict(current_input_revision='rev2'),dict(committed=False),dict(output_ref=None)):
            self.snapshot['role_tasks']=[role(status='completed',output_ref='roles/result001.json',committed=True,**{})]
            self.snapshot['role_tasks'][0].update(change)
            action=self.plan()['actions'][0];self.assertEqual(action['action'],'resume_role')
            self.assertFalse(action['reuse_partial_output']);self.assertTrue(action['revalidate_output'])
    def test_quota_pause_does_not_stop_poll_collect_or_reconcile(self):
        self.snapshot['providers'][0]['state']='quota_exhausted'
        self.snapshot['training_jobs']=[dict(id='r1',status='running',identity='job1'),dict(id='r2',status='unknown'),dict(id='r3',status='finished')]
        self.assertEqual([a['action'] for a in self.plan()['actions']],['poll_existing_job','reconcile_job','collect_result','queue_result_review'])
    def test_all_recorded_roles_are_in_resume_plan(self):
        self.snapshot['role_tasks']=[role('r1'),role('r2',status='paused_model'),role('r3',status='paused_user'),role('r4',status='cancelled'),role('r5',status='stopped')]
        actions=self.plan()['actions'];self.assertEqual(len(actions),5)
        self.assertEqual([a['action'] for a in actions],['resume_role']*2+['hold_role']+['preserve_terminal_role']*2)
        self.assertEqual(actions[2]['reason'],'preserve_explicit_role_stop')
    def test_dependency_waits_until_committed_same_input_and_job_collected(self):
        self.snapshot['role_tasks']=[role('r1',status='completed',committed=True,output_ref='done.json'),role('r2',dependencies=['r1'],job_ids=['j1'])]
        self.snapshot['training_jobs']=[dict(id='j1',status='finished',collected=False)]
        self.assertEqual(self.plan()['actions'][-1]['action'],'wait_dependencies')
        self.snapshot['training_jobs'][0].update(collected=True,result_ref='job.json')
        self.assertEqual(self.plan()['actions'][-1]['action'],'resume_role')
        self.snapshot['role_tasks'][0]['current_input_revision']='rev2'
        self.assertEqual(self.plan()['actions'][-1]['action'],'wait_dependencies')
    def test_dependency_cycles_and_missing_refs_are_blocked(self):
        self.snapshot['role_tasks']=[role('a',dependencies=['b']),role('b',dependencies=['a'])]
        self.assertEqual(self.gate()['decision'],'blocked')
        self.snapshot['role_tasks'][1]['dependencies']=['absent']
        self.assertEqual(self.gate()['decision'],'blocked')
    def test_later_receipts_do_not_hide_stale_ancestors_or_missing_results(self):
        source=role('source',status='completed',committed=True,output_ref='a.json',job_ids=['job'])
        middle=role('middle',status='completed',committed=True,output_ref='b.json',dependencies=['source'])
        self.snapshot['role_tasks']=[role('last',dependencies=['middle']),middle,source]
        self.snapshot['training_jobs']=[dict(id='job',status='finished')]
        def actions():
            return [a['action'] for a in self.plan()['actions'] if a['kind']=='role']
        self.assertEqual(actions(),['wait_dependencies']*3)
        self.snapshot['training_jobs'][0].update(collected=True,result_ref='job.json')
        source['current_input_revision']='rev2'
        self.assertEqual(actions(),['wait_dependencies','wait_dependencies','resume_role'])
        source['input_revision']='rev2'
        self.assertEqual(actions(),['resume_role','reuse_completed_role','reuse_completed_role'])
    def test_long_dependency_chain_stays_bounded_by_records_not_recursion_depth(self):
        self.snapshot['role_tasks']=[role(str(i),dependencies=[str(i-1)] if i else [])
                                     for i in reversed(range(1100))]
        actions=self.plan()['actions']
        self.assertEqual([a['id'] for a in actions if a['action']=='resume_role'],['0'])
        self.snapshot['role_tasks'][-1]['dependencies']=['1099']
        self.assertEqual(self.gate()['decision'],'blocked')
    def test_terminal_project_cannot_resume_but_can_collect(self):
        self.snapshot.update(dispatch_state='stopped',role_tasks=[role()],training_jobs=[dict(id='j1',status='finished')])
        plan=self.plan();self.assertEqual(plan['decision'],'blocked')
        self.assertIn('collect_result',[a['action'] for a in plan['actions']]);self.assertEqual(plan['actions'][-1]['action'],'hold_role')
    def test_queued_job_is_polled_never_submitted(self):
        self.snapshot['training_jobs']=[dict(id='j1',status='queued',identity='queue123')]
        self.assertEqual(self.plan()['actions'][0]['action'],'poll_existing_job')
    def test_invalid_types_time_and_policy_fail_closed(self):
        self.snapshot['providers'][0]['state']={}
        self.assertEqual(self.gate()['decision'],'blocked')
        self.snapshot=snapshot();self.assertEqual(m.plan_resume(self.policy,self.snapshot,'bad')['decision'],'blocked')
        self.policy['retry']['max_attempts']=True;self.assertEqual(self.gate()['decision'],'blocked')
        self.policy=m.initial_policy();self.policy['enabled']=False
        self.assertEqual(m.plan_resume(self.policy,None,NOW)['decision'],'blocked')
    def test_snapshot_and_policy_not_mutated_no_budget_resets_or_execution(self):
        self.snapshot['role_tasks']=[role()];before=copy.deepcopy((self.policy,self.snapshot))
        plan=self.plan();self.assertEqual((self.policy,self.snapshot),before)
        for key in ('budget_reset','deadline_reset','execution_started'):self.assertFalse(plan[key])
        self.assertTrue(plan['requires_global_stop_check'])
    def test_fallback_refs_are_validated_but_not_an_automatic_switch(self):
        self.policy['fallbacks']=[dict(provider_id='backup',authorization_ref='scope.md',capability_ref='check.json',data_scope_ref='data_scope.md',cost_ref='budget.json')]
        self.snapshot['providers'][0]['state']='quota_exhausted'
        self.assertFalse(self.gate()['automatic_fallback'])
        del self.policy['fallbacks'][0]['data_scope_ref'];self.assertEqual(self.gate()['decision'],'blocked')
    def test_checkpoint_rejects_nested_credentials_without_echoing_values(self):
        self.snapshot['providers'][0]['credentials']={'API_KEY':'DO_NOT_ECHO_THIS'}
        out=self.gate();self.assertEqual(out['decision'],'blocked')
        self.assertNotIn('DO_NOT_ECHO_THIS',str(out))
        self.policy['fallbacks']=[{'provider_id':'b','password':'DO_NOT_ECHO_THIS'}]
        self.assertTrue(m.validate_policy(self.policy))
        self.assertNotIn('DO_NOT_ECHO_THIS',str(m.validate_policy(self.policy)))
    def test_credential_references_and_token_usage_fields_are_allowed(self):
        self.snapshot['providers'][0].update(api_key_ref='credential:primary',input_tokens=120,output_tokens=40,total_tokens=160)
        self.assertEqual(self.gate()['decision'],'ready')
        for group in ('providers','role_tasks','training_jobs'):
            candidate=snapshot()
            if group=='providers':candidate[group][0]['state']=[]
            elif group=='role_tasks':candidate[group]=[role(status={})]
            else:candidate[group]=[dict(id='j1',status=[])]
            self.assertEqual(m.evaluate(self.policy,candidate,NOW)['decision'],'blocked')
    def test_reuse_collected_review_requires_its_evidence_reference(self):
        self.snapshot['training_jobs']=[dict(id='j1',status='finished',collected=True,reviewed=True,result_ref='result.json',review_ref='review.json')]
        self.assertEqual(self.plan()['actions'][0]['action'],'reuse_result_review')
        del self.snapshot['training_jobs'][0]['review_ref'];self.assertEqual(self.gate()['decision'],'blocked')

if __name__=='__main__':unittest.main()
