import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI=Path(__file__).with_name('project_system.py')

class ModelEntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'p'
        self.call('init','--project-id','p','--apply')
        self.state=dict(schema_version=1,revision=1,project_id='p',observed_at=datetime.now(timezone.utc).isoformat(),
          checkpoint_ref='ops/records/model_runtime/checkpoint.json',controller_state_ref='ops/ledger.json',
          providers=[dict(id='planner',quota_scope='account_a',state='quota_exhausted',observed_at=datetime.now(timezone.utc).isoformat(),retry_attempts=0)],
          required_provider_ids=['planner'],role_tasks=[],training_jobs=[dict(id='r1',status='running',identity='job123')])
        self.input=Path(self.tmp.name)/'state.json';self.save_input()
    def save_input(self):self.input.write_text(json.dumps(self.state))
    def call(self,command,*args,code=0):
        r=subprocess.run([sys.executable,str(CLI),command,'--project-root',str(self.root),*args],text=True,capture_output=True)
        self.assertEqual(r.returncode,code,r.stdout+r.stderr);return r.stdout
    def test_ordinary_dispatch_cannot_bypass_pause_or_ledger_binding(self):
        config=self.root/'configs/onboarding.json'
        doc=json.loads(config.read_text())
        doc['execution']['controller_state_ref']='ops/ledger.json'
        doc['resources'].update(model_calls=2,max_runs=2,gpu_hours=0,confirmation_gpu_hours=0,deadline='2039-01-01T00:00:00Z')
        config.write_text(json.dumps(doc))
        u=dict(project_id='p',spent_gpu_hours=0,reserved_gpu_hours=0,unknown_gpu_hours=0,
               model_calls_used=0,reserved_model_calls=0,unknown_model_calls=0,completed_runs=0,active_runs=1,
               unknown_runs=0,measurement_valid=True,metrics={},next_cost=dict(gpu_hours=0,model_calls=0,runs=1))
        def stop(state,code=0):
            self.input.write_text(json.dumps(state))
            return json.loads(self.call('stop-check','--state',str(self.input),code=code))
        self.assertIn('state.model_runtime',stop(u,1)['missing'])
        self.state['providers'][0]['state']='available'
        self.assertEqual(stop(dict(u,model_runtime=self.state))['decision'],'continue')
        for state in ('paused_user','paused_model'):
            checkpoint=dict(self.state,dispatch_state=state)
            report=stop(dict(u,model_runtime=checkpoint))
            self.assertTrue(report['requires_explicit_resume'])
            self.assertFalse(report['new_dispatch_allowed'])
            self.input.write_text(json.dumps(checkpoint))
            resume=json.loads(self.call('resume-check','--state',str(self.input)))
            self.assertEqual(resume['decision'],'reconcile')
            self.assertTrue(resume['requires_explicit_resume'])
        forged=dict(self.state,controller_state_ref='ops/other.json')
        self.assertEqual(stop(dict(u,model_runtime=forged,controller_state_ref='ops/other.json'),1)['decision'],'blocked')

    def test_checkpoint_preview_commit_idempotence_and_conflict(self):
        path=self.root/'ops/records/model_runtime/checkpoint.json'
        preview=json.loads(self.call('checkpoint-save','--state',str(self.input)))
        self.assertEqual(preview['status'],'preview');self.assertFalse(path.exists())
        self.assertEqual(json.loads(self.call('checkpoint-save','--state',str(self.input),'--apply'))['status'],'saved')
        self.assertEqual(json.loads(self.call('checkpoint-save','--state',str(self.input),'--apply'))['status'],'already_saved')
        self.state['providers'][0]['state']='available';self.save_input()
        self.call('checkpoint-save','--state',str(self.input),'--apply',code=2)
        self.assertEqual(json.loads(path.read_text())['providers'][0]['state'],'quota_exhausted')
        self.state['revision']=2;self.save_input();self.call('checkpoint-save','--state',str(self.input),'--apply')
    def test_quota_wait_preserves_real_job_and_resume_is_plan_only(self):
        self.call('checkpoint-save','--state',str(self.input),'--apply')
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        gate=json.loads(self.call('model-check'));self.assertEqual(gate['decision'],'wait_model')
        plan=json.loads(self.call('resume-check'));self.assertFalse(plan['execution_started'])
        self.assertTrue(plan['requires_authoritative_budget_check']);self.assertIn('job123',json.dumps(plan))
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
    def test_cross_project_cannot_save_or_resume(self):
        self.state['project_id']='other';self.save_input()
        for command in ('checkpoint-save','resume-check','model-check'):
            self.call(command,'--state',str(self.input),code=2)
    def test_missing_snapshot_keeps_existing_project(self):
        result=json.loads(self.call('resume-check',code=1))
        self.assertEqual(result['decision'],'blocked');self.assertFalse((self.root/'ops/records/model_runtime').exists())

if __name__=='__main__':unittest.main()
