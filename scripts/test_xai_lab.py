import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xai_lab as x
from xai_conflict import reconcile

def study(**kw):
    d=dict(project='demo',study='pilot',model='demo',protocol='a',seed=111,scope='simulation',
        source_only=True,unit='site',target='class score',goals=['localization','performance'],
        capabilities=['predictions','paired'],cost_limit=12,methods=['paired_effect','rollout'])
    return d|kw
def row(**kw):
    return dict(method='paired_effect',status='measured',ref='sim/report',run='demo',
        metric='AUC',scale='fraction',n=3,eligible=3,control='base',control_kind='matched',
        harm=False,comparable=True,direction='higher',effect=.05,ci=[.02,.09])|kw
def run(*rows,**kw):
    s=study(**kw)
    return x.review(s,dict(identity=x.design(s)['identity'],kind='simulation',results=list(rows)))
class Laboratory(unittest.TestCase):
    def test_inventory(self):
        self.assertGreaterEqual(len(x.bank()),30)
        self.assertEqual(x.design(study())['excluded'][0]['missing'],['attention','masks'])
        self.assertFalse(x.design(study())['execution_started'])
        self.assertEqual(x.design(study(cost_limit=1,methods=['tcav'],capabilities=list(x.CAPS)))['selected'],[])
    def test_scopes(self):
        for fields in [dict(scope='test'),dict(scope='confirm'),dict(scope='target'),dict(source_only=False),
                       dict(methods=['unregistered']),dict(seed=True),dict(cost_limit=0),dict(methods=['rollout','rollout'])]:
            with self.assertRaises(ValueError):x.design(study(**fields))
    def test_pairing(self):
        p=[dict(unit=str(i),candidate=i,control=i+1) for i in range(4)]
        v=x.paired(p,111,'lower')
        self.assertEqual((v['better'],v['effect'],v['ci']),(4,1,[1,1]))
        self.assertIsNone(x.paired(p[:1])['ci'])
        with self.assertRaises(ValueError):x.paired(p+p)
    def test_fails_closed(self):
        for groups in [[row(),row()],[row(effect=float('nan'))],[row(n=4)],[row(method='rollout')],
                       [row(ci=[1,0])],[row(control='')],[row(status='blocked')],[row(method='human_review')]]:
            with self.assertRaises(ValueError):run(*groups)
        with self.assertRaises(ValueError):x.review(study(),dict(identity={},kind='simulation',results=[]))
        with self.assertRaises(ValueError):x.review(study(),dict(identity=x.design(study())['identity'],kind='observed',results=[]))
    def test_actions(self):
        for args,action in [({},'replicate'),({'harm':True},'investigate_harm'),({'control_kind':'none'},'add_control'),
                            ({'n':2},'extend_coverage'),({'ci':None},'extend_coverage'),({'ci':[-.01,.06]},'discriminate'),
                            ({'effect':-.05,'ci':[-.07,-.01]},'revise')]:
            y=run(row(**args))
            self.assertFalse(y['adopted'] or y['execution_started'])
            self.assertEqual(y['priorities'][0]['action'],action)
    def test_mixed_rows(self):
        for extra in [dict(kind='simulation'),dict(simulation=True),dict(scope='target'),dict(seed=7)]:
            with self.assertRaises(ValueError):run(row(**extra))
        self.assertIn('localization',run()['uncovered'])
        with self.assertRaises(ValueError):x.paired([dict(unit='a',candidate=1,control=0,simulation=True)])
    def test_types(self):
        s=study(seed=1)
        with self.assertRaises(ValueError):x.review(s,dict(identity=x.design(s)['identity']|{'seed':True},kind='simulation',results=[]))
        with self.assertRaises(ValueError):
            run(row(method='human_review',blind=True,independent_raters=2.5),methods=['human_review'],capabilities=list(x.CAPS))
    def test_order(self):
        a=[dict(unit=f'site-{i}',candidate=.475 if i<2 else .545,control=.5) for i in range(7)]
        self.assertEqual(x.paired(a,8),x.paired(a[1:]+a[:1],8))
    def test_conflict(self):
        from xai_conflict import reconcile
        spec=study();a=[dict(unit=str(i),candidate=1,control=0) for i in range(3)]
        b=[dict(unit=str(i),candidate=0,control=1) for i in range(3)]
        c=dict(change='cut',condition='first',ref='dummy',primary=a,proxy=b)
        packet=dict(identity=x.design(spec)['identity'],kind='simulation',conditions=['first','second'],primary='AP',proxy='AUC',harm_limit=.01,contrasts=[c,c|dict(condition='second',primary=b)])
        y=reconcile(spec,packet)['results']['cut']
        self.assertTrue({'condition_reversal','group_harm','proxy_reversal'}<=set(y['flags']))
        with self.assertRaises(ValueError):reconcile(spec,packet|dict(contrasts=[c|dict(primary=b[:-1])]))
        self.assertIn('missing_primary',reconcile(spec,packet|dict(contrasts=[c]))['results']['cut']['flags'])
    def test_missing(self):
        self.assertEqual(run()['outstanding'],['paired_effect'])
        self.assertEqual(run(dict(method='paired_effect',ref='log',status='failed',reason='oom'))['priorities'][0]['action'],'reconcile')
    def test_blind(self):
        with self.assertRaises(ValueError):
            run(row(method='human_review',blind=False,independent_raters=2),methods=['human_review'],capabilities=list(x.CAPS))
    def test_groups(self):
        r=row();del r['effect'],r['ci']
        r['pairs']=[dict(unit=k,candidate=.8,control=.7) for k in 'abc']
        result=run(r)['evidence']['paired_effect']
        self.assertEqual(result['better'],3)
        self.assertNotIn('pairs',result)

class LabSafetyTests(unittest.TestCase):
    def test_automatic_plan_finds_feasible_cover_missed_by_greedy(self):
        goals=['localization','mechanism','optimization','semantic']
        spec=study(goals=goals,capabilities=sorted(x.CAPS),methods=[],cost_limit=4)
        plan=x.design(spec)
        self.assertEqual(plan['uncovered'],[])
        self.assertEqual(sum(m['cost'] for m in plan['selected']),4)
        self.assertEqual(len(plan['selected']),2)
        self.assertEqual(plan, x.design(spec|dict(goals=list(reversed(goals)))))

    def test_automatic_plan_leaves_unused_effort(self):
        spec=study(goals=['performance'],capabilities=sorted(x.CAPS),methods=[],cost_limit=100)
        plan=x.design(spec)
        self.assertEqual(plan['remaining_effort'],99)
        self.assertEqual(len(plan['selected']),1)
        self.assertTrue(any(e['reason']=='redundant_coverage' for e in plan['excluded']))
        explicit=['paired_effect','calibration']
        plan=x.design(spec|dict(methods=explicit))
        self.assertEqual([c['id'] for c in plan['selected']],explicit)

    def test_study_and_packet_cannot_disagree_on_identity(self):
        for flag in [dict(kind='observed'),dict(simulation=False),dict(is_example=1)]:
            with self.assertRaises(ValueError):
                x.design(study(**flag))
        s=study()
        packet=dict(identity=x.design(s)['identity'],kind='simulation',results=[])
        for override in [dict(source_only=False),dict(scope='confirm'),dict(seed=111.0)]:
            with self.assertRaises(ValueError):
                x.review(s,packet|override)

    def test_percentile_interpolation_and_reversal(self):
        obs=[dict(unit=str(i),candidate=i,control=0) for i in range(4)]
        higher=x.paired(obs,draws=100)
        lower=x.paired(obs,direction='lower',draws=100)
        self.assertAlmostEqual(higher['ci'][0],.61875)
        self.assertAlmostEqual(lower['ci'][1],-higher['ci'][0])
        self.assertAlmostEqual(lower['ci'][0],-higher['ci'][1])
        self.assertAlmostEqual(lower['remove_best'],-2)

    def test_numeric_overflow_rejected(self):
        for huge in (1e308,10**350):
            with self.assertRaises(ValueError):
                x.paired([dict(unit=i,candidate=huge,control=0) for i in 'ab'])

    def test_json_guard_at_ingress(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'study.json'
            for text in ['{"scope":"test","scope":"development"}',
                         '{"identity":{"seed":1,"seed":2}}','{"n":NaN}','{"n":1e309}',
                         '[]','{}'+' '*x.MAX_INPUT_BYTES]:
                path.write_text(text,encoding='utf8')
                with self.assertRaises(ValueError):
                    x.read_json(path)
            path.write_text('{"control":0.5}',encoding='utf8')
            self.assertEqual(x.read_json(path),{'control':.5})

    def test_missing_effect_and_malformed_method(self):
        r=row()
        del r['effect']
        for value in [r,row(method=['paired_effect']),{},None]:
            with self.assertRaises(ValueError):
                run(value)

    def conflict(self,**extra):
        s=study()
        pairs=[dict(unit=i,candidate=1e-180,control=0) for i in 'ab']
        proxy=[dict(r,candidate=-r['candidate']) for r in pairs]
        contrast=dict(change='edit',condition='first',ref='demo',primary=pairs,proxy=proxy)
        packet=dict(identity=x.design(s)['identity'],kind='simulation',primary='AP',proxy='overlap',
                    conditions=['first'],harm_limit=.1,contrasts=[contrast])|extra
        return reconcile(s,packet)['results']['edit']

    def test_missing_condition_marks_both_readouts(self):
        result=self.conflict(conditions=['first','second'])
        self.assertEqual(result['missing'],['second'])
        self.assertEqual(result['missing_proxy'],['second'])
        self.assertTrue({'missing_primary','missing_proxy'}<=set(result['flags']))

    def test_sign_comparison_preserves_small_reversal(self):
        result=self.conflict()
        self.assertIn('proxy_reversal',result['flags'])
        self.assertEqual(result['opposed'],['first'])
        self.assertEqual(result['action'],'diagnose')
        with self.assertRaises(ValueError):
            self.conflict(is_example=False)

    def test_draw_limit_shared_between_endpoints(self):
        with patch.object(x,'MAX_UNIT_DRAWS',2*x.DEFAULT_DRAWS):
            with self.assertRaisesRegex(ValueError,'draw limit'):
                self.conflict()
        self.assertEqual(self.conflict()['missing_proxy'],[])

if __name__=='__main__':unittest.main()
