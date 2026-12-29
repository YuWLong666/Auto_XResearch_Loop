import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import onboarding
import project_system
import role_flow as flow
import xai_director
from test_model_runtime import NOW, role, snapshot


class FlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            project_system.init(self.root,'demo',True,False)

    def write(self,ref,value):
        path = self.root/ref
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value))
        return ref

    def read(self,ref):
        return json.loads((self.root/ref).read_text())

    def plan(self,event='results',**kwargs):
        return flow.plan(self.root,event=event,now=NOW,**kwargs)

    def config(self,**values):
        config = onboarding.load(self.root)
        for key, fields in values.items():
            config[key].update(fields)
        self.write(onboarding.CONFIG,config)

    def goal(self):
        self.config(goal={'text':'Diagnose recall by held-out subject.'})

    def calls(self, packet):
        return [a for a in packet['actions'] if a['kind']=='delegate']

    def budget(self,calls=2):
        self.config(resources=dict(gpu_hours=5,max_runs=3,confirmation_gpu_hours=1,
                                   model_calls=calls,deadline='2030-01-01T00:00:00Z'))
        return dict(project_id='demo',spent_gpu_hours=0,reserved_gpu_hours=0,unknown_gpu_hours=0,
                    model_calls_used=0,reserved_model_calls=0,unknown_model_calls=0,completed_runs=0,
                    active_runs=0,unknown_runs=0,measurement_valid=True,metrics={})

    def alert(self):
        project_system.render(self.root,quiet=True)
        # Tampering with a published derived page is observable without traversing raw outputs.
        path = self.root/'Summary_Plan/Interpretability/CURRENT.md'
        path.write_text('changed')

    def test_last_credit_can_still_recover_and_deliver_without_a_new_call(self):
        self.goal()
        usage=self.budget(1)
        key=self.calls(self.plan(usage=usage))[0]['action_id']
        spent=dict(usage,model_calls_used=1)
        self.assertEqual(self.plan(usage=spent)['decision'],'stop')
        ref=self.write('ops/result.json',self.review())
        task=role(status='completed',committed=True,input_revision=key,current_input_revision=key,output_ref=ref)
        self.write(flow.CHECKPOINT,dict(snapshot(),role_tasks=[task]))
        packet=self.plan(usage=spent)
        self.assertEqual(packet['decision'],'recover_review')
        self.assertFalse(self.calls(packet))
        exhausted=self.read(flow.CHECKPOINT)
        exhausted['providers'][0]['state']='quota_exhausted'
        self.write(flow.CHECKPOINT,exhausted)
        packet=self.plan('resume',usage=spent)
        self.assertEqual(packet['gates']['model']['decision'],'wait_model')
        self.assertEqual(packet['decision'],'recover_review')
        self.assertFalse(self.calls(packet))
        self.write(flow.CHECKPOINT,dict(snapshot(),role_tasks=[task]))
        xai_director.record(self.root,self.read(ref),True)
        self.assertEqual(self.plan(usage=spent)['actions'][-1]['reason'],'deliver_review_experiment')
        for event in ('heartbeat','checkpoint'):
            self.assertEqual(self.plan(event,usage=spent,skip_xai=True)['decision'],'observe')

    def test_stop_wins_over_unknown_submission_without_erasing_it(self):
        usage=self.budget()
        self.write('ops/records/research_entry/c1/state.json',dict(project_id='demo',campaign_id='c1',status='unknown'))
        p=self.plan(usage=dict(usage,campaign_id='c1',user_stop=True))
        self.assertEqual(p['decision'],'stop')
        self.assertEqual([a['reason'] for a in p['actions']],['user_requested','unresolved_campaign_intent'])
        self.assertTrue(p['actions'][1]['read_only'])

    def test_confirmation_requires_real_increment_and_can_never_go_over_cap(self):
        usage=dict(self.budget(1),stage='confirm',model_calls_used=1)
        self.assertFalse(self.plan(usage=usage)['actions'][-1]['confirmation_cost_verified'])
        cost=dict(gpu_hours=1,runs=1,model_calls=0)
        self.assertTrue(self.plan(usage=dict(usage,next_cost=cost))['actions'][-1]['confirmation_cost_verified'])
        for change in (dict(gpu_hours=6),dict(runs=4),dict(model_calls=1)):
            p=self.plan(usage=dict(usage,next_cost={**cost,**change}))
            self.assertEqual(p['decision'],'stop')
            self.assertFalse(self.calls(p))

    def test_resume_exposes_collection_and_quota_wait_without_restarting(self):
        self.goal()
        m=snapshot()
        m['training_jobs']=[dict(id='j1',status='finished',result_ref='results/test.json',collected=False)]
        for state in ('available','quota_exhausted'):
            m['providers'][0]['state']=state
            self.write(flow.CHECKPOINT,m)
            packet=self.plan('resume')
            self.assertIn(packet['decision'],('wait_model','reconcile'))
            self.assertEqual([a['action'] for a in packet['existing_work']],['collect_result'])
            self.assertFalse(self.calls(packet))
        m['project_id']='other'
        self.write(flow.CHECKPOINT,m)
        self.assertNotIn('existing_work',self.plan('resume'))

    def test_policy_and_contract_drift_never_increase_dispatch(self):
        self.goal()
        config=onboarding.load(self.root)
        state=dict(project_id='demo',campaign_id='c1',status='running',config_snapshot=config,
                   stop_policy=dict(self.read('configs/stop_policy.json'),resources=config['resources']))
        ref='ops/records/research_entry/c1/state.json'
        for changed in (dict(state,config_snapshot=dict(config,revision=10)),
                        dict(state,stop_policy=dict(state['stop_policy'],targets=['different']))):
            self.write(ref,changed)
            p=self.plan()
            self.assertEqual(p['decision'],'reconcile')
            self.assertFalse(self.calls(p))
            self.assertIn('policy_drift',[a['code'] for a in p['assurance']['alerts']])
        self.write(ref,dict(state,contract_snapshot=dict(references={'ops/gone.json':'hash'})))
        packet=self.plan()
        self.assertIn('contract_unavailable',[a['code'] for a in packet['assurance']['alerts']])
        self.assertFalse(any(a['role']=='xai_director' for a in self.calls(packet)))

    def test_standalone_literature_and_paper_are_work_not_a_missing_goal(self):
        with contextlib.redirect_stdout(io.StringIO()):
            project_system.literature_request(self.root,'demo','lit001','What improved recall?',[],[],[],True)
        p=self.plan('plan')
        self.assertEqual(p['decision'],'review_pending')
        self.assertEqual(p['actions'][0]['request_id'],'lit001')
        self.assertFalse(self.calls(p))
        cfg=self.read('configs/literature.json')
        self.write('configs/literature.json',dict(cfg,enabled=False))
        with contextlib.redirect_stdout(io.StringIO()):
            project_system.paper_init(self.root,'demo','pap101','Example paper','train_reproduction',True)
        p=self.plan('intake')
        self.assertEqual([a.get('paper_id') for a in p['actions']],['pap101'])
        self.assertFalse(p['execution_started'])

    def test_empty_skeleton_then_goal_only_default_and_pure_cli(self):
        self.assertFalse(self.calls(self.plan('intake')))
        self.goal()
        profile=self.read('configs/research_system.json')
        self.assertEqual([profile['agents'][k] for k in ('top','middle','bottom')],[1,1,1])
        profile['agents']['models']={'light':'project-light'}
        self.write('configs/research_system.json',profile)
        before={p.relative_to(self.root):p.stat().st_mtime_ns for p in self.root.rglob('*') if p.is_file()}
        args=[sys.executable,project_system.__file__,'flow-next','--project-root',str(self.root),'--event','intake']
        packet=json.loads(subprocess.check_output(args))
        call=self.calls(packet)[0]
        self.assertEqual((call['role'],call['tier']),('xai_director','light'))
        self.assertEqual(call['delegation']['model'],'project-light')
        self.assertIn(call['action_id'],call['delegation']['message'])
        self.assertEqual(call['delegation']['fork_turns'],'none')
        self.assertFalse(packet['execution_started'] or call['execution_started'])
        self.assertEqual(call['action_id'],self.calls(self.plan('intake'))[0]['action_id'])
        self.assertEqual(before,{p.relative_to(self.root):p.stat().st_mtime_ns for p in self.root.rglob('*') if p.is_file()})

    def test_feedback_stales_only_the_derived_report_and_is_not_lost_at_heartbeat(self):
        project_system.render(self.root,quiet=True)
        ref='Summary_Plan/Feedback/draft01.json'
        self.write(ref,dict(draft=dict(schema_version=1,project_id='demo',draft_id='draft01',revision=1,
                                  status='draft',items=[],preferences=dict(focus='recall'),execution_requested=False)))
        packet=self.plan('feedback')
        refresh=packet['routine_actions'][0]
        self.assertIn(ref,refresh['evidence_refs'])
        self.assertFalse(self.calls(packet))
        heartbeat=self.plan('heartbeat',previous=packet['assurance'])
        self.assertFalse(heartbeat['assurance']['resolved_alert_ids'])
        self.assertFalse(self.calls(heartbeat))

    def test_heartbeat_empty_and_non_due_does_not_read_all_sources(self):
        self.goal()
        with patch.object(xai_director,'brief',side_effect=AssertionError('expensive read')):
            self.assertEqual(self.plan('heartbeat')['decision'],'observe')
            self.assertFalse(self.calls(self.plan('checkpoint')))
        self.assertEqual(self.calls(self.plan('heartbeat',question='new issue'))[0]['role'],'xai_director')

    def test_project_opt_out_and_turn_opt_out_keep_auditor_independent(self):
        self.goal()
        self.assertFalse(self.calls(self.plan(skip_xai=True)))
        self.assertTrue(self.calls(self.plan()))
        reg=self.read('configs/literature.json')
        next(r for r in reg['roles'] if r['id']=='xai_director')['enabled']=False
        self.write('configs/literature.json',reg)
        self.assertEqual(self.plan()['actions'][-1]['reason'],'advance_existing_plan')
        audit=self.calls(self.plan('final_claim',skip_xai=True))[0]
        self.assertEqual((audit['role'],audit['delegation']['fork_turns']),('auditor','none'))

    def test_campaign_unknown_or_terminal_or_stopped_blocks_new_work_with_alerts(self):
        self.goal()
        ref='ops/records/research_entry/c1/state.json'
        for status in ('unknown','start_pending','finished','dispatch_stopped'):
            self.write(ref,dict(project_id='demo',campaign_id='c1',status=status))
            packet=self.plan(campaign_id='c1')
            self.assertFalse(self.calls(packet))
            self.assertIn(packet['decision'],('reconcile','stop'))
            if status=='unknown':
                self.assertTrue(packet['assurance']['alerts'])
        self.write(ref,dict(project_id='other',campaign_id='c1',status='running'))
        self.assertEqual(self.plan()['decision'],'blocked')

    def test_budget_unknown_quota_and_confirm_have_no_exploration_calls(self):
        self.goal()
        usage=self.budget(1)
        self.assertFalse(self.calls(self.plan()))
        self.assertEqual(len(self.calls(self.plan(usage=usage))),1)
        self.assertFalse(self.calls(self.plan(usage=dict(usage,reserved_model_calls=1))))
        self.assertEqual(self.plan(usage=dict(usage,unknown_runs=1))['decision'],'diagnose')
        model=snapshot()
        model['providers'][0]['state']='quota_exhausted'
        p=self.plan(usage=dict(usage,model_runtime=model))
        self.assertEqual(p['decision'],'wait_model')
        self.assertFalse(self.calls(p))
        self.write('configs/stop_policy.json',dict(targets=[dict(metric='recall',op='>=',value=.9)]))
        for state in (dict(usage,stage='confirm'),dict(usage,metrics={'recall':.95})):
            p=self.plan('major_direction',usage=state)
            self.assertEqual(p['decision'],'confirm')
            self.assertFalse(self.calls(p))
        self.assertEqual(self.plan(usage=dict(usage,user_stop=True))['decision'],'stop')

    def test_permitted_intake_with_partial_call_budget(self):
        self.goal()
        self.config(resources=dict(model_calls=2))
        self.assertFalse(self.calls(self.plan('intake')))
        usage=dict(project_id='demo',model_calls_used=0,reserved_model_calls=1,unknown_model_calls=0)
        self.assertTrue(self.calls(self.plan('intake',usage=usage)))
        self.assertFalse(self.calls(self.plan('intake',usage=dict(usage,unknown_model_calls=1))))
        for key in ('user_stop','candidate_exhausted'):
            bad=self.plan('intake',usage={**usage,key:'false'})
            self.assertEqual(bad['decision'],'blocked')
            self.assertFalse(self.calls(bad))

    def test_embedded_campaign_cannot_bypass_missing_bridge(self):
        self.goal()
        usage=self.budget()
        usage['model_runtime']=dict(snapshot(),campaign_id='external')
        self.assertFalse(self.calls(self.plan(usage=usage)))

    def test_interrupted_review_still_depends_on_current_parent_and_collected_job(self):
        self.goal()
        key=self.calls(self.plan())[0]['action_id']
        ref=self.write('ops/output.json',self.review())
        parent=role('source',status='completed',committed=True,output_ref='source.json',job_ids=['j1'])
        child=role('xai',status='completed',committed=True,dependencies=['source'],
                   input_revision=key,current_input_revision=key,output_ref=ref)
        job=dict(id='j1',status='finished')
        state=dict(snapshot(),role_tasks=[child,parent],training_jobs=[job])
        def check():
            self.write(flow.CHECKPOINT,state)
            packet=self.plan()
            self.assertFalse(self.calls(packet))
            return packet
        self.assertEqual(check()['actions'][-1]['reason'],'reconcile_role_dependencies')
        job.update(collected=True,result_ref='result.json')
        parent['current_input_revision']='changed'
        self.assertEqual(check()['decision'],'reconcile')
        state['providers'][0]['state']='quota_exhausted'
        self.assertEqual(check()['decision'],'wait_model')
        parent['input_revision']='changed'
        self.assertEqual(check()['decision'],'recover_review')

    def test_disabled_availability_check_does_not_bypass_malformed_task_graph(self):
        self.goal()
        policy=self.read('configs/model_runtime.json')
        self.write('configs/model_runtime.json',dict(policy,enabled=False))
        self.write(flow.CHECKPOINT,dict(snapshot(),role_tasks=[role('a',dependencies=['a'])]))
        packet=self.plan()
        self.assertEqual(packet['decision'],'blocked')
        self.assertFalse(self.calls(packet))

    def test_scoped_alerts_do_not_suppress_separate_science_but_respect_single_credit(self):
        self.goal()
        self.alert()
        p=self.plan('major_direction')
        self.assertEqual([a['role'] for a in self.calls(p)],['integrity_monitor','auditor'])
        self.assertNotEqual(*[a['action_id'] for a in self.calls(p)])
        u=self.budget(1)
        p=self.plan('major_direction',usage=u)
        self.assertEqual([a['role'] for a in self.calls(p)],['integrity_monitor'])
        self.assertEqual(p['actions'][-1]['reason'],'recheck_budget_for_queued_review')

    def test_corrupt_identity_returns_readonly_alert_and_controller_mismatch_blocks(self):
        self.goal()
        doc=self.read('Summary_Plan/summary.json')
        doc['project_id']='elsewhere'
        self.write('Summary_Plan/summary.json',doc)
        p=self.plan()
        self.assertEqual(p['decision'],'blocked')
        self.assertTrue(p['assurance']['alerts'])
        self.assertFalse(self.calls(p))

    def test_controller_scope_and_model_identity_bind_to_same_current_campaign(self):
        self.goal()
        u=self.budget(2)
        self.config(execution=dict(mode='controller',controller_state_ref='ops/ledger.json'))
        self.write('ops/records/research_entry/c1/state.json',
                   dict(project_id='demo',campaign_id='c1',identity='original',status='running'))
        m=dict(snapshot(),campaign_id='c1',identity='original')
        u.update(campaign_id='c1',identity='original',controller_state_ref='ops/ledger.json',model_runtime=m)
        self.assertTrue(self.calls(self.plan(usage=u)))
        self.assertFalse(self.calls(self.plan(usage=dict(u,identity='replacement'))))
        self.assertFalse(self.calls(self.plan(usage=dict(u,controller_state_ref='elsewhere'))))
        self.assertFalse(self.calls(self.plan(usage=dict(u,model_runtime=dict(m,campaign_id='other')))))

    def test_same_audit_reuses_a_real_committed_receipt(self):
        self.goal()
        call=self.calls(self.plan('final_claim'))[0]
        key=call['action_id']
        identity=dict(project_id='demo',role='auditor',actor='independent-role',mode='independent',action_id=key)
        self.write('ops/raw.json',{'host':'separate call fixture'})
        self.write('ops/measure.json',{'recall':.87})
        self.write('ops/invocation.json',dict(identity,caller='director',subject_actors=['candidate-proposer'],
                                             source_ref='ops/raw.json'))
        self.write('ops/audit.json',dict(identity,decision='Estimate pending held-out replication.',
                                         evidence_refs=['ops/measure.json'],invocation_ref='ops/invocation.json'))
        record=role(status='completed',committed=True,input_revision=key,current_input_revision=key,
                    output_ref='ops/audit.json')
        self.write(flow.CHECKPOINT,dict(snapshot(),role_tasks=[record]))
        p=self.plan('final_claim',actor='candidate-proposer')
        self.assertFalse(self.calls(p))
        self.assertEqual(p['actions'][-1]['reason'],'committed_role_receipt')
        self.assertEqual(self.plan('final_claim',actor='independent-role')['actions'][-1]['kind'],'check')
        valid=self.read('ops/audit.json')
        for broken in (dict(valid,invocation_ref='ops/audit.json'),dict(valid,decision=''),
                       dict(valid,evidence_refs=['ops/invocation.json']),dict(valid,project_id='another')):
            self.write('ops/audit.json',broken)
            p=self.plan('final_claim',actor='candidate-proposer')
            self.assertEqual(p['decision'],'reconcile')
            self.assertFalse(self.calls(p))
        self.write('ops/audit.json',valid)
        w=self.read('ops/invocation.json')
        for bad in (dict(w,source_ref='ops/audit.json'),dict(w,subject_actors=['independent-role']),
                    dict(w,caller='independent-role'),dict(w,action_id='older')):
            self.write('ops/invocation.json',bad)
            self.assertEqual(self.plan('final_claim',actor='candidate-proposer')['decision'],'reconcile')

    def review(self):
        brief=xai_director.brief(self.root)
        self.write('ops/inv.json',{'host':'call fixture'})
        self.write('ops/evidence.json',{'n':5})
        self.write('ops/receipt.json',dict(role='xai_director',project_id='demo',actor='separate',
                   review_id='x1',snapshot_id=brief['snapshot_id'],mode='independent',invocation_ref='ops/inv.json'))
        review=dict(schema_version=1,project_id='demo',actor='separate',id='x1',previous_revision=0,
                    snapshot_id=brief['snapshot_id'],receipt_ref='ops/receipt.json',evidence_refs=['ops/evidence.json'],
                    recipients=['director','planner'],recommendation='Test masked features.',
                    experiment=dict(action='Mask',hypothesis='feature',prediction='less',control='shuffle',
                                    acceptance='benefit',falsification='no change'))
        return review

    def test_review_reuse_and_delivery_to_registered_draft_with_no_new_role(self):
        self.goal()
        xai_director.record(self.root,self.review(),True)
        p=self.plan()
        self.assertFalse(self.calls(p))
        self.assertEqual(p['actions'][-1]['reason'],'deliver_review_experiment')
        pending=p['actions'][-1]
        path=self.root/self.write('incoming.json',pending['draft'])
        with contextlib.redirect_stdout(io.StringIO()):
            project_system.receive(self.root,path)
        p=self.plan()
        self.assertFalse(self.calls(p))
        self.assertEqual(p['actions'][-1]['reason'],'consume_received_experiment')

    def test_outstanding_action_is_reconciled_across_providers_and_conflicting_snapshots(self):
        self.goal()
        usage=self.budget()
        key=self.calls(self.plan(usage=usage))[0]['action_id']
        m=snapshot()
        m['providers'].append(dict(m['providers'][0],id='external',quota_scope='independent'))
        for status in ('running','unknown','partial','pending','paused_model','completed'):
            t=role(status=status,provider_id='external',request_id='call-existing',
                   committed=False,input_revision=key,current_input_revision=key)
            m['role_tasks']=[t]
            self.write(flow.CHECKPOINT,m)
            p=self.plan(usage=usage)
            self.assertFalse(self.calls(p),status)
            self.assertEqual(p['actions'][-1]['reason'],'reconcile_existing_role_intent')
        t=dict(m['role_tasks'][0],status='cancelled')
        p=self.plan(usage=dict(usage,model_runtime=dict(m,role_tasks=[t])))
        self.assertFalse(self.calls(p))
        self.assertEqual(p['actions'][-1]['reason'],'reconcile_conflicting_role_intent')

    def test_revised_unfinished_task_cannot_trigger_duplicate_call_in_another_pool(self):
        self.goal()
        key=self.calls(self.plan())[0]['action_id']
        state=snapshot()
        state['providers'].append(dict(state['providers'][0],id='other',quota_scope='separate'))
        task=role(provider_id='other',input_revision='prior',current_input_revision=key,request_id='prior-call')
        state['role_tasks']=[task]
        for status in ('running','partial','unknown','paused_model','pending','paused_user','cancelled','stopped'):
            task['status']=status
            self.write(flow.CHECKPOINT,state)
            packet=self.plan()
            self.assertFalse(self.calls(packet),status)
            expected='preserve_explicit_role_stop' if status in ('paused_user','cancelled','stopped') else 'reconcile_existing_role_intent'
            self.assertEqual(packet['actions'][-1]['reason'],expected)
        task.update(status='completed',committed=True,output_ref='old.json')
        self.write(flow.CHECKPOINT,state)
        self.assertEqual([a['action_id'] for a in self.calls(self.plan())],[key])

    def test_valid_interrupted_xai_output_is_registered_once_and_invalid_one_reconciled(self):
        self.goal()
        key=self.calls(self.plan())[0]['action_id']
        ref=self.write('ops/output.json',{'project_id':'unrelated'})
        t=role(status='completed',committed=True,input_revision=key,current_input_revision=key,output_ref=ref)
        self.write(flow.CHECKPOINT,dict(snapshot(),role_tasks=[t]))
        p=self.plan()
        self.assertEqual(p['decision'],'reconcile')
        self.assertFalse(self.calls(p))
        valid=self.review()
        self.write(ref,valid)
        p=self.plan()
        self.assertEqual(p['decision'],'recover_review')
        self.assertEqual(p['actions'][-1]['command'],'xai-record')
        self.assertTrue(p['actions'][-1]['apply'])
        self.assertFalse((self.root/xai_director.STATE).exists())
        xai_director.record(self.root,self.read(p['actions'][-1]['review_ref']),True)
        self.assertEqual(self.plan()['actions'][-1]['reason'],'deliver_review_experiment')


if __name__=='__main__':
    unittest.main()
