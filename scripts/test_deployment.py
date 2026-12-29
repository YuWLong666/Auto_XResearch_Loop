import unittest
import deployment

class DeploymentTests(unittest.TestCase):
    def test_defaults_do_not_claim_connected(self):
        p=deployment.initial('x'); r=deployment.inspect(p,'x')
        self.assertFalse(r['errors']); self.assertEqual(r['ready'],[])
        self.assertIn('submit',r['missing'])
    def test_validation_requires_receipt_and_entrypoint(self):
        p=deployment.initial('x');p['adapters']['submit']['status']='validated'
        self.assertEqual(len(deployment.inspect(p,'x')['errors']),2)
        p['adapters']['submit'].update(entrypoint_ref='runner.py',validation_ref='ops/receipt.json')
        self.assertEqual(deployment.inspect(p,'x')['declared_validated'],['submit'])
        self.assertEqual(deployment.inspect(p,'x')['ready'],[])
    def test_merge_preserves_unknown_project_fields_and_does_not_mutate(self):
        p=deployment.initial('x'); p['extensions']={'custom':{'a':1,'b':2}}
        q=deployment.merge(p,{'extensions':{'custom':{'a':None}},'diagnostics':{'max_samples':20}})
        self.assertEqual(q['extensions']['custom'],{'a':None,'b':2});self.assertEqual(p['extensions']['custom']['a'],1)
    def test_explicit_non_applicability_and_project_identity(self):
        p=deployment.initial('x');p['adapters']['concept_activation']['status']='not_applicable'
        self.assertTrue(deployment.inspect(p,'y')['errors'])
        p['adapters']['concept_activation']['reason']='No concept branch'
        self.assertFalse(deployment.inspect(p,'x')['errors'])
    def test_existing_profile_and_override_preserved(self):
        import tempfile,json,contextlib,io
        from pathlib import Path
        import project_system as ps
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp);ps.init(root,'x',True,False)
            path=root/'configs/research_system.json';p=json.loads(path.read_text());p['adopted_skill_version']='3.0';p['local_overrides']={'deployment':{'diagnostics':{'max_samples':7},'extensions':{'custom_model':True}}};path.write_text(ps.dump(p))
            before=path.read_bytes();ps.init(root,'x',True,False)
            self.assertEqual(before,path.read_bytes())
            d=ps.deployment_config(root,'x');self.assertEqual(d['diagnostics']['max_samples'],7);self.assertTrue(d['extensions']['custom_model'])
    def test_old_project_without_deployment_still_loads(self):
        import tempfile,contextlib,io
        from pathlib import Path
        import project_system as ps
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp);ps.init(root,'x',True,False);(root/'configs/deployment.json').unlink()
            data=ps.load(root);self.assertEqual(ps.validate(data),[])
            self.assertEqual(data['deployment']['status'],'not_connected')
