import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import project_system as app
import xai_director
from xai_export import diagnosis


class ExportTests(unittest.TestCase):
    def setUp(self):
        fixture = app.SKILL/'examples/xai_v5'
        self.spec = json.loads((fixture/'study.json').read_text())
        self.packet = json.loads((fixture/'evidence.json').read_text())
        self.row = self.packet['results'][0]
        self.row['pairs'][0]['unit'] = 'sensitive_unit_name'

    def export(self):
        return diagnosis(self.spec,self.packet,'dia004','r002')

    def test_only_reviewed_aggregates_leave_execution_side(self):
        record = self.export()
        self.assertNotIn('sensitive_unit_name',json.dumps(record))
        self.assertEqual(record['status'],'partial')
        self.assertIn('localization',record['lab_review']['uncovered'])
        self.assertFalse(record['lab_review']['adopted'])
        self.assertEqual(self.export(),record)

    def test_wrong_run_and_bad_reference(self):
        for key, value in [('run','r001'), ('ref','../raw'), ('ref','/absolute'),
                           ('ref','artifact:'), ('ref','http://remote')]:
            save=self.row[key]
            self.row[key]=value
            with self.assertRaises(ValueError): self.export()
            self.row[key]=save

    def test_incomplete_packet(self):
        self.packet['results']=[]
        with self.assertRaises(ValueError): self.export()
        self.packet['results']=[dict(method='paired_effect',status='failed',reason='missing',ref='results/error')]
        diagnosis_row=self.export()
        self.assertEqual(diagnosis_row['status'],'partial')
        self.assertEqual(diagnosis_row['probes'][0]['action'],'reconcile')

    def test_cli_replay_and_triage(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with contextlib.redirect_stdout(io.StringIO()):
                app.init(root,'demo_research',True,True)
            self.row['harm']=True
            record=self.export()
            f=root/'aggregation.json'
            f.write_text(json.dumps(record))
            self.assertEqual(app.import_analysis(root,f,False)['status'],'preview')
            result=app.import_analysis(root,f,True)
            self.assertEqual(result['review']['next_check'],'investigate_harm')
            self.assertEqual(app.import_analysis(root,f,True)['status'],'already_recorded')
            self.assertEqual(xai_director.brief(root)['diagnostic_triage'][0]['analysis_id'],'dia004')
            app.render(root,quiet=True)
            report=(root/'results/summaries/research_system.json').read_text()
            self.assertIn('investigate_harm',report)
            self.assertNotIn('sensitive_unit_name',report)
            for key,value in [('run_id','r001'),('status','completed'),('is_example',False)]:
                f.write_text(json.dumps(dict(record,id='dia005',**{key:value})))
                with self.assertRaises(ValueError): app.import_analysis(root,f,True)
