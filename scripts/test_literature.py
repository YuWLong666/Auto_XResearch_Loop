import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
import project_system as m
import literature as lit

class LiteratureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'demo'
        self.s,self.issues,self.plans=m.initial('demo',True)
    def fixture(self):
        d=lit.empty('demo')
        d['papers']=[dict(id='paper001',title='Fictional nearest work',source_url='https://example.invalid/paper',doi='10.1234/example',arxiv_id=None,publication_status='preprint',venue=None,read_level='sections',read_refs=['fixture method section'],first_published='2026-11-01',updated_at='2026-11-02',checked_at='2026-11-29')]
        q=lit.request('lit001','Why does semantics trail random?',self.s['source_time'],['iss001'],['pln001'],['r002'])
        q['router'].update(action='search',actor='fixture_router',receipt_ref='fixture/router.json',reason='new failure evidence',revisit_when='new contrary evidence',cutoff_date='2026-11-29',questions=['scale or meaning?'],query_plan=[dict(source='fictional index',query='concept scale random control',intent='distinguish mechanisms')],venue_policy='field venues + preprints',stop_rule='fixture budget',budget_ref='fixture budget')
        q['search'].update(status='completed',query_log=[dict(source='fixture index',query='concept scale',searched_at='2026-11-29',receipt_ref='fixture/search.json',returned_count=1,paper_ids=['paper001'])],stop_reason='evidence sufficient for fixture')
        q['paper_ids']=['paper001'];q['synthesis'].update(status='completed',actor='fixture_synthesizer',receipt_ref='fixture/synthesis.json',summary='Overlap suggests a controlled extension, not automatic abandonment.',relations=[dict(paper_id='paper001',relation='overlap',our_claim='semantic mechanism',shared='concept branch',difference='new controlled condition',applicability='same scale regime only',test_needed='matched random baseline',source_ref='fixture method',support='grounded')],recommendations=[dict(id='rec001',action='differentiate',rationale='separate meaning from scale',experiment='matched scale intervention',scope_impact='within current matrix',paper_ids=['paper001'])])
        d['requests']=[q]
        return d
    def check(self,d):return lit.validate(d,self.s,self.issues,self.plans)
    def test_empty_and_old_projects_remain_usable(self):
        with contextlib.redirect_stdout(io.StringIO()):m.init(self.root,'demo',True,False);m.render(self.root)
        policy=json.loads((self.root/'configs/literature.json').read_text())
        self.assertIn('xai_director', {r['id'] for r in policy['roles']});self.assertFalse(policy['background_service'])
        (self.root/'Summary_Plan/Literature/literature.json').unlink()
        with contextlib.redirect_stdout(io.StringIO()):m.render(self.root)
        self.assertEqual(m.load(self.root)['literature']['requests'],[])
    def test_xai_role_resolves_legacy_and_custom_registry_without_rewriting(self):
        configs = self.root/'configs'
        configs.mkdir(parents=True)
        profile = {'agents': {'literature_config': 'configs/team.json',
                              'models': {'xai_director': 'host-preference'}}}
        (configs/'research_system.json').write_text(json.dumps(profile))
        registry = configs/'team.json'
        registry.write_text('{"roles": [], "enabled": false}')
        role = lit.xai_role(self.root)
        self.assertTrue(role['enabled'])
        self.assertEqual(role['model'], 'host-preference')
        self.assertFalse(role['literature_enabled'])
        self.assertEqual(registry.read_text(), '{"roles": [], "enabled": false}')
        override = {'id':'xai_director', 'model':'project-model', 'enabled':False}
        registry.write_text(json.dumps({'roles': [override]}))
        role = lit.xai_role(self.root)
        self.assertFalse(role['enabled'])
        self.assertEqual(role['model'], 'project-model')
    def test_xai_role_rejects_ambiguous_or_escaping_configuration(self):
        configs = self.root/'configs'
        configs.mkdir(parents=True)
        registry = configs/'literature.json'
        registry.write_text(json.dumps({'roles': [{'id':'xai_director'}]*2}))
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            lit.xai_role(self.root)
        (configs/'research_system.json').write_text(json.dumps({'agents':{'literature_config':'../foreign.json'}}))
        with self.assertRaises(ValueError):
            lit.xai_role(self.root)
    def test_request_preview_idempotence_and_collision(self):
        args=(self.root,None,'lit001','question',[],[],[])
        with contextlib.redirect_stdout(io.StringIO()):m.literature_request(*args,False)
        self.assertFalse(self.root.exists())
        with contextlib.redirect_stdout(io.StringIO()):m.literature_request(*args,True);m.literature_request(*args,True)
        d=m.load(self.root)['literature'];self.assertEqual(len(d['requests']),1);self.assertIsNone(d['requests'][0]['router']['action'])
        with self.assertRaises(ValueError):m.literature_request(self.root,None,'lit001','changed',[],[],[],True)
    def test_search_needs_actual_router_receipt(self):
        d=self.fixture();self.assertEqual(self.check(d)['errors'],[])
        d['requests'][0]['router']['receipt_ref']=None
        self.assertTrue(any('router decision' in e for e in self.check(d)['errors']))
    def test_not_search_decision_cannot_claim_executed_search(self):
        d=self.fixture();d['requests'][0]['router']['action']='defer'
        self.assertTrue(any('lacks search decision' in e for e in self.check(d)['errors']))
    def test_reuse_requires_cache_and_has_no_cycle(self):
        d=self.fixture();q=d['requests'][0];q['router']['action']='reuse';q['search']['status']='not_requested'
        self.assertTrue(any('traceable cache' in e for e in self.check(d)['errors']))
        q['router']['cache_paper_ids']=['paper001'];self.assertEqual(self.check(d)['errors'],[])
        q['router']['cache_request_ids']=['lit001'];self.assertTrue(any('cycle' in e for e in self.check(d)['errors']))
    def test_zero_results_are_recorded_without_inventing_novelty(self):
        d=self.fixture();q=d['requests'][0];d['papers']=[];q['paper_ids']=[];q['search']['query_log'][0].update(returned_count=0,paper_ids=[]);q['synthesis'].update(summary='No hits within this query scope; absence is not established.',relations=[],recommendations=[])
        self.assertEqual(self.check(d)['errors'],[])
        q['search']['query_log']=[];self.assertTrue(any('completion needs' in e for e in self.check(d)['errors']))
    def test_doi_and_arxiv_versions_deduplicate(self):
        d=self.fixture();p=copy.deepcopy(d['papers'][0]);p['id']='paper002';p['doi']='HTTPS://DOI.ORG/10.1234/EXAMPLE';d['papers'].append(p)
        self.assertTrue(any('duplicate doi' in e for e in self.check(d)['errors']))
        for i,p in enumerate(d['papers']):p['doi']=None;p['arxiv_id']='2611.00001v'+str(i+1)
        self.assertTrue(any('duplicate arxiv_id' in e for e in self.check(d)['errors']))
    def test_query_and_recommendation_cannot_invent_or_borrow_papers(self):
        d=self.fixture();q=d['requests'][0];q['search']['query_log'][0]['returned_count']=0
        self.assertTrue(self.check(d)['errors'])
        d=self.fixture();d['papers'].append(dict(d['papers'][0],id='paper002',doi=None))
        d['requests'][0]['synthesis']['recommendations'][0]['paper_ids']=['paper002']
        self.assertTrue(self.check(d)['errors'])
    def test_blank_location_never_grounds_a_relation(self):
        for value in [['  '], 'not a list', [None]]:
            d=self.fixture();d['papers'][0]['read_refs']=value
            with self.subTest(value=value):self.assertTrue(self.check(d)['errors'])
    def test_partial_or_missing_cache_does_not_substitute_for_a_search_receipt(self):
        d=self.fixture();q=d['requests'][0];router=q['router']
        d['requests'].append(lit.request('other','Pending question',q['source_time']))
        router.update(action='reuse',cache_request_ids=['other'])
        q['search'].update(status='not_requested',query_log=[])
        self.assertTrue(self.check(d)['errors'])
        router.update(cache_request_ids=[],cache_paper_ids=['paper001'])
        self.assertFalse(self.check(d)['errors'])
    def test_abstract_cannot_ground_detailed_difference(self):
        d=self.fixture();d['papers'][0]['read_level']='abstract'
        self.assertTrue(any('abstract/metadata' in e for e in self.check(d)['errors']))
        d['requests'][0]['synthesis']['relations'][0]['support']='tentative'
        self.assertEqual(self.check(d)['errors'],[])
    def test_publication_requires_evidence_and_partial_search_limit(self):
        d=self.fixture();d['papers'][0]['publication_status']='accepted'
        self.assertTrue(any('venue evidence' in e for e in self.check(d)['errors']))
        d['papers'][0].update(venue='Fictional venue',publication_ref='fixture accepted listing')
        d['requests'][0]['search']['status']='partial'
        self.assertTrue(any('partial search needs' in e for e in self.check(d)['errors']))
        d['requests'][0]['search']['limitations']=['one source inaccessible'];self.assertEqual(self.check(d)['errors'],[])
    def test_decision_must_link_evidence_and_existing_plan(self):
        d=self.fixture();d['uses']=[dict(id='use001',request_id='lit001',actor='fixture_director',receipt_ref='fixture/decision.json',decision_ref='fixture/decisions.md',choice='adapt',reason='test extension while attributing shared component',scope_review='inside matrix',recommendation_ids=['rec001'],plan_ids=['pln001'],run_ids=[])]
        self.assertEqual(self.check(d)['errors'],[])
        d['uses'][0]['plan_ids']=[];self.assertTrue(any('adoption needs' in e for e in self.check(d)['errors']))
        d['uses'][0]['plan_ids']=['ghost'];self.assertTrue(any('unknown plan_ids' in e for e in self.check(d)['errors']))
    def test_changed_experiment_snapshot_requires_relevance_review(self):
        d=self.fixture();d['requests'][0]['source_time']='old'
        self.assertTrue(any('snapshot changed' in w for w in self.check(d)['warnings']))
    def test_foreign_project_and_external_registry_link_are_not_inputs(self):
        path=self.root/'Summary_Plan/Literature/literature.json'
        path.parent.mkdir(parents=True)
        path.write_text(m.dump(lit.empty('other')))
        with self.assertRaises(ValueError):lit.load(self.root,'demo')
        outside=Path(self.tmp.name)/'outside.json';outside.write_text(m.dump(lit.empty('demo')))
        path.unlink();path.symlink_to(outside)
        with self.assertRaises(ValueError):lit.load(self.root,'demo')
    def test_render_integrates_literature_and_plan_references(self):
        with contextlib.redirect_stdout(io.StringIO()):m.init(self.root,'demo',True,True)
        d=self.fixture();(self.root/'Summary_Plan/Literature/literature.json').write_text(m.dump(d))
        plans=json.loads((self.root/'Summary_Plan/Next/plan.json').read_text());plans[0].update(literature_refs=['lit001'],knowledge_rationale='attribute known branch and test new causal distinction');(self.root/'Summary_Plan/Next/plan.json').write_text(m.dump(plans))
        with contextlib.redirect_stdout(io.StringIO()):m.render(self.root)
        snapshot=json.loads((self.root/'results/summaries/research_system.json').read_text())
        self.assertEqual(snapshot['literature']['requests'][0]['synthesis']['recommendations'][0]['action'],'differentiate')
        self.assertTrue((self.root/'htmls/research_system/literature.html').exists())
        plans[0]['literature_refs']=['ghost'];(self.root/'Summary_Plan/Next/plan.json').write_text(m.dump(plans))
        self.assertTrue(any('unknown literature' in e for e in m.validate(m.load(self.root))))

if __name__=='__main__':unittest.main()
