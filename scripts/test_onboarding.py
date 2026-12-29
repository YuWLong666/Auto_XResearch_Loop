import copy
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import onboarding as o

class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'project'
    def complete(self):
        d=o.initial('p',self.root)
        d['connection']=dict(transport='ssh',host='gpu-lab',remote_root='/srv/research/project',python='python3')
        d['goal']=dict(text='Improve recall with controlled false positives',acceptance_ref='docs/objective.md')
        d.update(protocol_ref='docs/protocol.md',scope_ref='docs/scope.md',authorization_ref='session:user-request')
        d['resources']=dict(gpu_hours=40,max_runs=20,model_calls=100,deadline='2026-12-03T18:00:00+08:00',confirmation_gpu_hours=8)
        return d
    def test_initial_does_not_create_or_claim_ready(self):
        d=o.initial('p',self.root);r=o.inspect(d,self.root)
        self.assertFalse(self.root.exists());self.assertFalse(r['configured']);self.assertFalse(r['ready'])
        self.assertIn('goal.text',r['missing'])
        d['connection']={}
        self.assertIn('connection.transport',o.inspect(d,self.root)['missing'])
    def test_initial_reuses_known_profile_without_overwriting(self):
        p=self.root/'configs/research_system.json';p.parent.mkdir(parents=True)
        profile=dict(project_id='p',remote_root='/srv/existing',resources={'gpu_hours':9,'deadline':'2026-12-03T18:00:00+08:00'},controller_state='ops/state.json',authorization_refs=['docs/permission.md'])
        p.write_text(json.dumps(profile));before=p.read_bytes();d=o.initial('p',self.root)
        self.assertEqual(d['resources']['gpu_hours'],9);self.assertEqual(d['connection']['remote_root'],'/srv/existing')
        self.assertEqual(d['execution']['controller_state_ref'],'ops/state.json');self.assertEqual(p.read_bytes(),before)
        self.assertIsNone(d['connection']['transport'])
    def test_explicit_local_transport_is_not_guessed_from_path(self):
        p=self.root/'configs/research_system.json';p.parent.mkdir(parents=True)
        for field in ('runtime','transport'):
            p.write_text(json.dumps(dict(project_id='p',remote_root='/本地/runs',**{field:'local'})))
            d=o.initial('p',self.root)
            self.assertEqual(d['connection']['transport'],'local')
            self.assertEqual(d['connection']['remote_root'],'/本地/runs')
        p.write_text(json.dumps(dict(project_id='p',transport='local',runtime='ssh')))
        with self.assertRaises(ValueError):o.initial('p',self.root)
    def test_existing_intake_cannot_self_certify_foreign_identity(self):
        foreign=self.complete();foreign['project_id']='foreign_project'
        path=self.root/o.CONFIG;path.parent.mkdir(parents=True);path.write_text(json.dumps(foreign))
        for relative in ('configs/research_system.json','Summary_Plan/summary.json'):
            record=self.root/relative;record.parent.mkdir(parents=True,exist_ok=True)
            record.write_text(json.dumps(dict(project_id='real_project')))
            with self.assertRaises(ValueError):o.load(self.root)
            with self.assertRaises(ValueError):o.load(self.root,'foreign_project')
            with self.assertRaises(ValueError):o.receive(self.root,foreign,True)
            self.assertEqual(json.loads(path.read_text()),foreign)
            record.unlink()
    def test_profile_and_summary_must_agree_even_without_intake(self):
        profile=self.root/'configs/research_system.json';profile.parent.mkdir(parents=True)
        summary=self.root/'Summary_Plan/summary.json';summary.parent.mkdir(parents=True)
        profile.write_text(json.dumps(dict(project_id='p')))
        summary.write_text(json.dumps(dict(project_id='other')))
        with self.assertRaises(ValueError):o.load(self.root)
        with self.assertRaises(ValueError):o.initial('p',self.root)
        profile.unlink()
        self.assertEqual(o.load(self.root)['project_id'],'other')
    def test_preview_partial_receive_idempotency_and_stale_conflict(self):
        answers=dict(schema_version=1,project_id='p',revision=1,goal={'text':'Find failure modes'})
        r=o.receive(self.root,answers);self.assertEqual(r['status'],'preview');self.assertFalse(self.root.exists())
        r=o.receive(self.root,answers,True);self.assertFalse(r['execution_started']);self.assertFalse(r['check']['configured'])
        self.assertEqual(o.receive(self.root,answers,True)['status'],'already_received')
        with self.assertRaises(ValueError):o.receive(self.root,dict(answers,goal={'text':'Change direction'}),True)
    def test_explicit_revision_merge_preserves_and_can_clear(self):
        d=self.complete();o.receive(self.root,d,True)
        patch=dict(schema_version=1,project_id='p',revision=2,connection={'host':None})
        updated=o.receive(self.root,patch,True)['config']
        self.assertIsNone(updated['connection']['host']);self.assertEqual(updated['connection']['python'],'python3')
        self.assertEqual(updated['goal'],d['goal'])
    def test_cross_project_and_unknown_permission_flag_rejected(self):
        o.receive(self.root,self.complete(),True)
        with self.assertRaises(ValueError):o.receive(self.root,dict(schema_version=1,project_id='other',revision=2),True)
        d=self.complete();d['authorized']=True
        self.assertTrue(o.validate(d))
    def test_merge_size_is_checked_before_preview_and_write(self):
        initial=self.complete()
        initial['extensions']={'a':'大'*180000}
        o.receive(self.root,initial,True)
        patch=dict(schema_version=1,project_id='p',revision=2,extensions={'b':'大'*180000})
        for apply in (False,True):
            with self.assertRaisesRegex(ValueError,'exceeds 1 MiB'):
                o.receive(self.root,patch,apply)
            self.assertEqual(o.load(self.root),initial)
        self.assertFalse(list((self.root/'configs').glob('.onboarding_*')))

    def test_ambiguous_and_nonfinite_json_metadata_is_rejected(self):
        self.root.mkdir()
        path=self.root/'answers.json'
        for text in ('{"resources":{"model_calls":1,"model_calls":20}}',
                     '{"user_stop":true,"user_stop":false}','{"score":1e400}','{"cost":NaN}'):
            path.write_text(text)
            with self.assertRaises(ValueError):o.read_json(path)

    def test_credential_aliases_are_blocked_but_references_are_allowed(self):
        d=self.complete()
        for key in ('client-secret','refreshToken','PRIVATE_KEY','authorization_header'):
            with self.subTest(key=key):
                d['extensions']={'custom':[{key:'SENSITIVE'}]}
                self.assertTrue(o.validate(d))
                self.assertNotIn('SENSITIVE',str(o.validate(d)))
                d['extensions']={key+'_ref':'credentials:project'}
                self.assertFalse(o.validate(d))
        d['execution']['adapter_argv']=['adapter','--access-token=SENSITIVE']
        self.assertTrue(o.validate(d))
        d['execution']['adapter_argv']=['adapter','--access-token-ref','credentials:project']
        self.assertFalse(o.validate(d))

    def test_controller_wizard_collects_only_missing_execution_fields(self):
        d=self.complete();d['execution']['mode']='controller'
        answers=iter(['["python3","ops/bridge.py"]','ops/ledger.json'])
        complete=o.wizard(d,lambda _:next(answers))
        self.assertTrue(o.inspect(complete)['configured'])
        self.assertEqual(complete['execution']['adapter_argv'],['python3','ops/bridge.py'])
        self.assertEqual(complete['execution']['controller_state_ref'],'ops/ledger.json')
        self.assertEqual(o.wizard(complete,lambda _:self.fail('no missing fields')),complete)
        self.assertEqual(d['execution']['adapter_argv'],[])
        self.assertFalse(self.root.exists())
    def test_controller_and_receipt_do_not_fake_validation(self):
        d=self.complete();d['execution'].update(mode='controller')
        r=o.inspect(d,self.root);self.assertIn('execution.adapter_argv',r['missing'])
        d['execution'].update(adapter_argv=['python3','ops/adapter.py'],controller_state_ref='ops/state.json',validation_ref='ops/probe.json')
        p=self.root/'ops/probe.json';p.parent.mkdir(parents=True);p.write_text('{"validated":true}')
        r=o.inspect(d,self.root);self.assertTrue(r['configured']);self.assertFalse(r['ready'])
        self.assertEqual(r['receipt_state'],'local_receipt_exists_unverified')
    def test_resource_connection_and_secret_validation(self):
        invalid=[('resources','gpu_hours',True),('resources','gpu_hours',float('nan')),('resources','model_calls',0),('resources','deadline','2026-12-03T18:00:00'),('resources','confirmation_gpu_hours',41),('connection','host','gpu; touch /tmp/bad'),('connection','remote_root','relative/path'),('connection','remote_root',23),('execution','adapter_argv','python ops/adapter.py'),('execution','adapter_argv',['tool','--token','abc'])]
        for group,key,value in invalid:
            with self.subTest(group=group,key=key):
                d=self.complete();d[group][key]=value;self.assertTrue(o.validate(d))
        d=self.complete();d['extensions']={'password':'secret'};self.assertTrue(o.validate(d))
    def test_bounded_read_and_safe_page_payload(self):
        self.root.mkdir();p=self.root/'large.json';p.write_bytes(b' '* (o.MAX_JSON_BYTES+1))
        with self.assertRaises(ValueError):o.read_json(p)
        d=self.complete();d['goal']['text']='</script><script>alert(1)</script>'
        html=o.render_page(d);self.assertNotIn(d['goal']['text'],html);self.assertIn('\\u003c/script>',html)
    def test_wizard_only_missing_values_and_no_write(self):
        d=self.complete();d['connection']['host']=None
        calls=[]
        updated=o.wizard(d,lambda prompt:(calls.append(prompt) or 'another-alias'))
        self.assertEqual(len(calls),1);self.assertEqual(updated['revision'],2);self.assertFalse(self.root.exists())
        self.assertEqual(d['connection']['host'],None)
    def test_javascript_validation_and_prompt(self):
        html=o.render_page(self.complete());script=re.findall(r'<script>(.*?)</script>',html,re.S)[0]
        js="const vm=require('node:vm'),assert=require('node:assert/strict'),c={};vm.createContext(c);vm.runInContext(SCRIPT,c);const f=c.onboardingFunctions,d=DOC;assert.equal(f.intakeErrors(d).length,0);assert.equal(f.intakeMissing(d).length,0);assert(f.intakePrompt(d).includes('尚未')||f.intakePrompt(d).includes('不要把'));d.resources.confirmation_gpu_hours=50;assert(f.intakeErrors(d).length);d.resources.confirmation_gpu_hours=8;d.authorized=true;assert(f.intakeErrors(d).length);".replace('SCRIPT',json.dumps(script)).replace('DOC',json.dumps(self.complete()))
        result=subprocess.run(['node','-e',js],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=='__main__':unittest.main()
