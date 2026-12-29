"""Exercise the same flow-next and guarded registration a host consumes."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import evidence_review
import literature
import onboarding
import project_system as app
import test_replan_integration as fixtures
import test_role_flow as basic
import xai_director


class EvidenceReview(unittest.TestCase):
    def setUp(self):
        self.fx=basic.FlowTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root=self.fx.root
        self.fx.goal()

    def cmd(self,*args,ok=True,stdin=''):
        p=subprocess.run([sys.executable,'-B',app.__file__,*args],text=True,capture_output=True,input=stdin)
        self.assertEqual(p.returncode,0 if ok else 2,p.stderr or p.stdout)
        return p.stdout if ok else p.stderr

    def flow(self,*args):
        return json.loads(self.cmd('flow-next','--project-root',str(self.root),*args))

    def demo(self):
        fx=fixtures.ReplanIntegrationTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.root=fx.root
        return fx

    def test_route_preview_register_replay_and_reuse(self):
        before=app.load(self.root)
        packet=self.flow('--event','intake')
        self.assertEqual(packet['actions'][0]['reason'],'register_evidence_question')
        plan=packet['evidence_review']
        self.assertEqual(plan['priority_order'],['literature','xai'])
        proposal=plan['literature']
        self.assertEqual(proposal['reason'],'baseline')
        self.assertFalse(proposal['search_started'])
        args=proposal['preview_argv']
        self.assertNotIn('--apply',args)
        self.assertIn('WOULD_RECORD',self.cmd(*args))
        self.assertEqual(app.load(self.root),before)
        for _ in range(2):
            self.assertIn('RECORDED_NOT_SEARCHED',self.cmd(*args,'--apply'))
        self.assertEqual(len(app.load(self.root)['literature']['requests']),1)
        routed=self.flow('--event','intake')
        self.assertEqual(routed['xai']['snapshot_id'],packet['xai']['snapshot_id'])
        current=routed['evidence_review']['literature']
        self.assertNotIn('preview_argv',current)
        self.assertEqual(current['status'],'resolve_existing')
        self.assertEqual(current['routes'][0]['query_templates'],proposal['query_templates'])
        self.assertIn('decide_literature_request',[a['reason'] for a in routed['actions']])

    def test_closed_xai_never_skips_existing_question(self):
        args=self.flow()['evidence_review']['literature']['preview_argv']
        self.cmd(*args,'--apply')
        xai_director.record(self.root,self.fx.review(),True)
        packet=self.flow()
        self.assertEqual(packet['decision'],'review_pending')
        self.assertIn('no_new_evidence',[a['reason'] for a in packet['actions']])
        self.assertFalse(any('advance_' in a['reason'] for a in packet['actions']))

    def test_no_op_when_blocked_and_no_proposals_on_poll_or_frozen_audit(self):
        for evt in ('resume','checkpoint','heartbeat','major_direction','final_claim'):
            self.assertNotIn('evidence_review',self.flow('--event',evt))
        self.fx.write('ops/usage.json',dict(self.fx.budget(1),model_calls_used=1))
        closed=self.flow('--state',str(self.root/'ops/usage.json'))
        self.assertEqual(closed['decision'],'stop')
        self.assertNotIn('evidence_review',closed)

    def test_stale_registration_and_disabled_source(self):
        args=self.flow()['evidence_review']['literature']['preview_argv']
        self.fx.config(goal={'text':'New objective'})
        self.assertIn('Stale',self.cmd(*args,'--apply',ok=False))
        self.assertEqual(app.load(self.root)['literature']['requests'],[])
        args=self.flow()['evidence_review']['literature']['preview_argv']
        cfg=self.fx.read('configs/literature.json')
        self.fx.write('configs/literature.json',dict(cfg,enabled=False))
        self.assertIn('disabled',self.cmd(*args,'--apply',ok=False))
        review=self.flow('--skip-xai')['evidence_review']
        self.assertEqual(review['priority_order'],[])
        self.assertEqual(review['literature']['status'],'disabled')

    def test_flexible_options_and_no_private_query_terms(self):
        self.fx.config(goal=dict(text='Private subject experiment ID Z8821'))
        target='configs/research_system.json'
        profile=self.fx.read(target)
        profile['local_overrides']['evidence_review']=dict(
            profile='light',capabilities=['predictions','paired'],literature_mode='stage')
        self.fx.write(target,profile)
        packet=self.flow()['evidence_review']
        self.assertEqual(packet['literature']['status'],'await_stage')
        self.assertEqual(packet['xai']['cost_limit'],2)
        args=['--question','local-only-Z8821','--skip-xai']
        packet=self.flow(*args)['evidence_review']
        self.assertEqual(packet['priority_order'],['literature'])
        self.assertNotIn('Z8821',json.dumps(packet))
        self.assertEqual(len(packet['literature']['query_templates']),2)
        self.assertEqual(packet['literature']['reason'],'explicit')
        reg=packet['literature']['preview_argv']
        self.assertIn('changed local question',self.cmd(*reg,'--apply',ok=False,stdin='wrong'))
        self.cmd(*reg,'--apply',stdin='local-only-Z8821')
        saved=app.load(self.root)['literature']['requests'][0]
        self.assertEqual(saved['local_question'],'local-only-Z8821')
        self.assertNotIn('Z8821',json.dumps(self.flow('--skip-xai')['evidence_review']))

    def test_direct_replan_waits_for_same_review(self):
        fx=self.demo()
        usage=json.loads(fx.state.read_text())
        usage.pop('evidence_review')
        fx.save('ops/usage.json',usage)
        fx.sign_review()
        p=fx.review()
        self.assertEqual(p['flow_decision'],'review_pending')
        self.assertNotIn('snapshot_id',p)
        self.assertEqual(p['evidence_review'],self.flow('--state',str(fx.state))['evidence_review'])
        self.assertFalse(fx.marker_path.exists())
        args=p['evidence_review']['literature']['preview_argv']
        self.cmd(*args,'--apply')
        self.assertNotIn('snapshot_id',fx.review())
        doc=app.load(self.root)['literature']
        doc['requests'][0]['router'].update(action='defer',actor='fixture',reason='No external scope.',
            receipt_ref='ops/router.json',revisit_when='scope granted')
        fx.save('Summary_Plan/Literature/literature.json',doc)
        app.render(self.root,quiet=True)
        self.assertIn('snapshot_id',fx.review())

    def test_harm_prioritizes_control_and_focus_over_preferences(self):
        fx=self.demo()
        usage=json.loads(fx.state.read_text())
        usage['evidence_review']=dict(priority='literature',profile='deep',
            capabilities=['predictions','paired','groups','activations','scores','gradients','masks'])
        fx.save('ops/usage.json',usage)
        packet=self.flow('--state',str(fx.state))
        plan=packet['evidence_review']
        self.assertEqual(plan['priority_order'][0],'xai')
        self.assertEqual(plan['xai']['selected'][0],'slice_audit')
        self.assertEqual(plan['literature']['issue_ids'],['iss001'])
        self.assertEqual(plan['literature']['reason'],'harm')
        call=next(a for a in packet['actions'] if a['role']=='xai_director')
        self.assertIn('slice_audit',call['delegation']['message'])
        self.assertFalse(plan['execution_started'])
        fx.sign_review()
        self.assertEqual(self.flow('--state',str(fx.state))['decision'],'review_pending')

    def test_respect_defer_against_repeated_harm_until_refresh(self):
        fx=self.demo()
        data=app.load(self.root)
        def get(**opts):
            return evidence_review.agenda(data,onboarding.load(self.root),literature.xai_role(self.root),
                dict(stage='s',trigger='harm',due=True),{'r001':1,'r002':2},{},None,False,opts)['literature']
        first=get()
        q=literature.request(first['request_id'],first['question'],data['summary']['source_time'],
                             first['issue_ids'],[],first['run_ids'])
        q['router']['action']='defer'
        data['literature']['requests']=[q]
        self.assertEqual(get()['status'],'respect_decision')
        self.assertNotEqual(get(refresh='protocol2')['request_id'],first['request_id'])
        self.assertEqual(get(literature_mode='manual')['status'],'manual')
        data['issues'].append(dict(id='new',status='open',run_ids=['r001']))
        self.assertEqual(get()['issue_ids'],['new'])
        self.assertEqual(get()['reason'],'failure')
        for opts in (dict(refresh='../../abc'),dict(priority='override'),dict(allow_search=True)):
            with self.assertRaises(ValueError):
                get(**opts)

    def test_a_sealed_issue_cannot_seed_a_question(self):
        data=app.load(self.root)
        data['issues']=[dict(id='private',status='open',run_ids=['sealed'])]
        data['summary']['runs']=[dict(id='sealed',status='finished',endpoint_verified=True,
                                    evidence_refs=['frozen'],split_role='test')]
        ctx=evidence_review.agenda(data,{},literature.xai_role(self.root),
                dict(stage='s',trigger='accumulate',due=False),{},{},None,False,{})
        self.assertFalse(ctx['xai']['issue_ids'])
        self.assertNotIn('private',json.dumps(ctx))
        self.assertNotIn('request_id',ctx['literature'])
