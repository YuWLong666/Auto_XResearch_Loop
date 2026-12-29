"""Stage cadence, evidence boundaries and interruption recovery."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import project_system as app
import replan


class StageTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            app.init(self.root,'demo',True,True)
        data=app.load(self.root)
        self.summary=data['summary']
        self.plans=data['plan']
        spec=dict(experiment_key='a'*64,protocol_id='demo_dev',seed=7)
        self.plans[0].update(spec)
        self.summary['runs'][0].update(spec)
        self.cfg=dict(stage_complete=True,stage_id='s01',unsubmitted_ids=['pln001'])
        self.state=dict(scope_verified=True,measurement_valid=True,project_id='demo',evidence_review=dict(literature_mode='manual'),planning=self.cfg)
        self.save()

    def save(self):
        for key,value in [('Summary_Plan/summary.json',self.summary),(replan.PLAN,self.plans),('usage.json',self.state)]:
            (self.root/key).write_text(json.dumps(value))

    def preview(self, **kw):
        return app.replan_project(self.root,self.root/'usage.json',skip_xai=True,**kw)

    def literature_after_baseline(self):
        self.cfg['unsubmitted_ids']=[]
        self.save()
        self.preview(snapshot_id=self.preview()['snapshot_id'],apply=True)
        self.cfg['stage_complete']=False
        self.save()
        lit=app.load(app.SKILL/'examples/demo_project')['literature']
        lit.update(project_id='demo',uses=[])
        lit['requests'][0]['source_time']=self.summary['source_time']
        return lit

    def save_literature(self,lit):
        (self.root/'Summary_Plan/Literature/literature.json').write_text(json.dumps(lit))

    def test_literature_updates_batch_once_then_withdrawal(self):
        lit=self.literature_after_baseline()
        self.save_literature(lit)
        preview=self.preview()
        self.assertEqual(preview['trigger'],'literature_update')
        self.assertEqual((preview['new_verified'],preview['new_analyses']),(0,0))
        self.assertEqual(preview['changes'][0]['candidate']['literature_refs'],['lit001'])
        self.preview(snapshot_id=preview['snapshot_id'],apply=True)
        q=lit['requests'][0]
        lit['papers'][0].update(checked_at='2026-11-30',updated_at='2026-11-30')
        q['search']['query_log'][0]['searched_at']='2026-11-30'
        q['run_ids'].reverse()
        lit['requests'].append(dict(q,id='lit_repeat'))
        self.save_literature(lit)
        self.assertFalse(self.preview()['due'])
        q['synthesis']['relations'][0]['relation']='contradiction'
        self.save_literature(lit)
        revised=self.preview()
        self.assertEqual(revised['trigger'],'literature_update')
        self.assertEqual(revised['changes'][0]['candidate']['priority'],4)
        lit['papers'][0]['publication_status']='withdrawn'
        self.save_literature(lit)
        withdrawn=self.preview()
        self.assertEqual(withdrawn['trigger'],'literature_update')
        self.assertEqual(withdrawn['withdrawn_paper_ids'],['paper001'])
        self.assertFalse(withdrawn['changes'])
        self.preview(snapshot_id=withdrawn['snapshot_id'],apply=True)
        self.assertFalse(self.preview()['due'])
        self.assertEqual(len(app.load(self.root)['plan']),2)

    def test_literature_respects_stage_boundary_and_config(self):
        lit=self.literature_after_baseline()
        self.save_literature(lit)
        self.cfg.update(mode='stage')
        self.save()
        self.assertFalse(self.preview()['due'])
        self.cfg.update(stage_complete=True)
        self.save()
        self.assertEqual(self.preview()['trigger'],'stage_complete')
        self.cfg.update(mode='live',stage_complete=False)
        self.save()
        self.assertEqual(self.preview()['trigger'],'live')
        path=self.root/'configs/literature.json'
        config=json.loads(path.read_text())
        path.write_text(json.dumps(dict(config, enabled=False)))
        self.assertFalse(self.preview()['due'])
        self.cfg.update(stage_id='s02',stage_complete=True)
        self.save()
        with_disabled=self.preview()
        self.assertFalse(with_disabled['changes'])
        self.preview(snapshot_id=with_disabled['snapshot_id'],apply=True)
        path.write_text(json.dumps(config))
        self.assertTrue(self.preview()['literature_changed'])

    def test_multiple_readings_do_not_bypass_first_batch_or_reopen_on_aging(self):
        lit=app.load(app.SKILL/'examples/demo_project')['literature']
        lit.update(project_id='demo',uses=[])
        q=lit['requests'][0]
        q.update(source_time=self.summary['source_time'])
        lit['requests'].append(dict(q,id='lit_independent',run_ids=['r002']))
        self.save_literature(lit)
        self.cfg.update(stage_complete=False)
        self.save()
        self.assertEqual(self.preview()['trigger'],'accumulate')
        self.cfg.update(stage_complete=True)
        self.save()
        self.preview(snapshot_id=self.preview()['snapshot_id'],apply=True)
        q.update(source_time='2025-01-01T00:00:00Z')
        self.save_literature(lit)
        self.assertFalse(self.preview()['due'])

    def test_no_literature_signal_or_amendments_from_irrelevant_evidence(self):
        lit=self.literature_after_baseline()
        q=lit['requests'][0]
        data=dict(app.load(self.root),literature=lit)
        changes={'add':[dict(id='pln_test',priority=2,action='Follow up.',hypothesis='Hypothesis',
            prediction='Prediction',control='Control',acceptance='Criteria',falsification='Falsifier',
            rationale='Rationale',issue_ids=['iss001'],dependencies=[],
            evidence=dict(runs=['r002'],papers=['paper001'],analyses=[]))]}

        def check():
            status,_,runs,_,_,_=replan.signal(self.root,self.summary,{},self.state,lit)
            self.assertFalse(status['due'])
            self.assertFalse(replan.amendment(data,{},runs,self.state,{})[0])
            with self.assertRaises(ValueError):
                replan.amendment(data,{},runs,self.state,changes)

        for obj,field,val in [(lit,'project_id','other'),(q,'issue_ids',['iss002']),
                (q,'source_time','old'),(q,'run_ids',['r001']),(q,'run_ids',['r002','r004']),
                (q['synthesis'],'status','partial'),
                (q['synthesis']['relations'][0],'support','tentative'),
                (lit['papers'][0],'publication_status','withdrawn')]:
            with self.subTest(field=field,val=val):
                before=obj[field]
                obj[field]=val
                check()
                obj[field]=before
        runs=replan.signal(self.root,self.summary,{},self.state,lit)[2]
        self.assertTrue(replan.amendment(data,{},runs,self.state,changes)[0])
        with self.assertRaises(ValueError):
            replan.amendment(data,{},runs,self.state,changes,literature_enabled=False)

    def test_default_waits_and_batch_completion(self):
        self.cfg.clear()
        self.save()
        p=self.preview()
        self.assertEqual((p['trigger'],p['batch_size'],p['new_verified']),('accumulate',5,3))
        self.cfg.update(batch_run_ids=['r001','r004'])
        self.save()
        self.assertFalse(self.preview()['due'])
        self.cfg['batch_run_ids']=['r001','r003']
        self.save()
        self.assertEqual(self.preview()['trigger'],'batch_complete')
        self.assertFalse((self.root/replan.MARK).exists())

    def test_modes_and_changed_result(self):
        self.cfg.update(mode='stage',stage_complete=False,batch_size=1)
        self.save()
        self.assertFalse(self.preview()['due'])
        for mode,trigger in [('live','live'),('batch','batch_size')]:
            self.cfg.update(mode=mode)
            self.save()
            self.assertEqual(self.preview()['trigger'],trigger)
        self.preview(snapshot_id=self.preview()['snapshot_id'],apply=True)
        self.assertFalse(self.preview()['due'])
        self.summary['runs'][0]['metrics']['score']=0.833
        (self.root/'Summary_Plan/summary.json').write_text(json.dumps(self.summary))
        self.assertEqual(self.preview()['new_run_ids'],['r001'])

    def test_duplicate_is_audited_not_deleted(self):
        preview=self.preview()
        self.assertEqual([op['action'] for op in preview['changes']],['cancel'])
        with self.assertRaises(ValueError):self.preview(apply=True)
        done=self.preview(apply=True,snapshot_id=preview['snapshot_id'])
        self.assertTrue(done['applied'])
        self.assertFalse(done['jobs_cancelled'] or done['execution_started'])
        saved=app.load(self.root)['plan'][0]
        self.assertEqual(saved['status'],'cancelled')
        self.assertEqual(saved['adaptive_review']['evidence']['runs'],['r001'])
        self.assertFalse(self.preview()['due'])

    def test_conflicting_specs_not_duplicates(self):
        base=dict(self.plans[0])
        for change in [dict(seed=9),dict(endpoint='ep42'),dict(protocol_id='p2'),dict(config={}),
                       dict(experiment_key='label'),dict(code_revision='different')]:
            with self.subTest(change=change):
                self.plans[0]=dict(base,**change)
                self.save()
                self.assertFalse(self.preview()['changes'])

    def test_unknown_locked_submitted_dependent_and_approved(self):
        base=dict(self.plans[0])
        for change in [dict(submitted=True),dict(human_pinned=True),dict(job_id='j1'),dict(required=True),
                       dict(status='accepted',decision_ref='ok'),dict(intent_id='intent'),dict(split_role='test'),
                       dict(status='running',decision_ref='ok')]:
            with self.subTest(change=change):
                self.plans[0]=dict(base,**change)
                self.save()
                self.assertFalse(self.preview()['changes'])
        self.plans[0]=base
        self.cfg.update(unsubmitted_ids=[])
        self.save()
        self.assertFalse(self.preview()['changes'])
        self.cfg.update(unsubmitted_ids=['pln001'])
        self.plans.append(dict(base,id='pln_child',dependencies=['pln001']))
        self.save()
        self.assertFalse(self.preview()['changes'])

    def test_unverified_scope_stop_and_xai(self):
        self.assertEqual(app.replan_project(self.root,self.root/'usage.json')['hold'],'resolve_flow_first')
        self.state.update(scope_verified=False)
        self.save()
        self.assertEqual(self.preview()['hold'],'need_verified_ledger')
        self.state.update(scope_verified=True,user_stop=True)
        self.save()
        self.assertEqual(self.preview()['hold'],'resolve_flow_first')
        self.assertFalse((self.root/replan.MARK).exists())

    def test_stale_token_cannot_write(self):
        old=self.preview()['snapshot_id']
        self.cfg['unsubmitted_ids']=[]
        self.save()
        with self.assertRaisesRegex(ValueError,'Stale'):
            self.preview(apply=True,snapshot_id=old)
        self.assertFalse((self.root/replan.MARK).exists())

    def test_recovery_either_side_of_atomic_plan_replace(self):
        original=app.write
        for after in [False,True]:
            token=self.preview()['snapshot_id']
            def interrupted(path,text):
                if path==self.root/replan.PLAN:
                    if after:original(path,text)
                    raise OSError('power loss')
                original(path,text)
            with patch.object(app,'write',interrupted), self.assertRaises(OSError):
                self.preview(snapshot_id=token,apply=True)
            view=self.preview()
            self.assertEqual(view['due'],not after)
            self.assertEqual(view['revision'],int(after))
        self.assertEqual(app.load(self.root)['plan'][0]['status'],'cancelled')

    def test_no_confirmation_leak_or_skipped_late_analysis(self):
        self.summary['runs'][0]['split_role']='confirmation'
        self.save()
        p=self.preview()
        self.assertEqual(p['new_verified'],2)
        self.assertFalse(p['changes'])
        self.preview(snapshot_id=p['snapshot_id'],apply=True)
        demo=app.load(app.SKILL/'examples/demo_project')['interpretability']
        late=replan.signal(self.root,self.summary,demo,self.state)[0]
        self.assertTrue(late['due'])
        self.assertGreater(late['new_analyses'],0)
        self.assertFalse(late['risk_analysis_ids'])
        self.assertFalse(replan.signal(self.root,self.summary,demo,self.state,disabled=True)[0]['due'])
        self.summary['runs'][0]['split_role']='development'
        self.cfg['stage_complete']=False
        self.assertEqual(replan.signal(self.root,self.summary,demo,self.state)[0]['trigger'],'harm')
        self.cfg['harm_delta']=1
        self.assertEqual(replan.signal(self.root,self.summary,demo,self.state)[0]['trigger'],'accumulate')

    def test_invalid_config_and_corrupt_checkpoint(self):
        for key,value in [('enabled',0),('mode','unexpected'),('batch_size',True),('batch_size',0)]:
            self.cfg[key]=value
            self.save()
            with self.assertRaises(ValueError):self.preview()
            self.cfg.pop(key)
        self.save()
        (self.root/replan.MARK).write_text('{"pending":true}')
        with self.assertRaises(ValueError):self.preview()
