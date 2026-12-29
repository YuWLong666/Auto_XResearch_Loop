"""Cross-command integration: intake is not execution and generated reports stay coherent."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI=Path(__file__).with_name('project_system.py')

class EntryCLITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'actual_project'
    def call(self,command,*args,code=0):
        result=subprocess.run([sys.executable,str(CLI),command,'--project-root',str(self.root),*args],capture_output=True,text=True)
        self.assertEqual(result.returncode,code,result.stderr+result.stdout)
        return result.stdout
    def test_intake_preview_then_apply_without_scaffolding_or_execution(self):
        answers=Path(self.temp.name)/'answers.json'
        answers.write_text(json.dumps(dict(schema_version=1,project_id='actual',revision=1,goal={'text':'reduce false positives'})))
        preview=json.loads(self.call('onboard','--answers',str(answers)))
        self.assertFalse(preview['execution_started']);self.assertFalse(self.root.exists())
        received=json.loads(self.call('onboard','--answers',str(answers),'--apply'))
        self.assertFalse(received['check']['ready']);self.assertFalse((self.root/'ops').exists())
        self.assertFalse((self.root/'Summary_Plan').exists())
        check=json.loads(self.call('onboarding-check',code=1));self.assertIn('resources.deadline',check['missing'])
        flow=json.loads(self.call('flow-next','--project-id','actual','--event','intake'))
        self.assertEqual((flow['project_id'],flow['decision']),('actual','intake'))
        self.call('init','--apply')
        self.assertEqual(json.loads((self.root/'Summary_Plan/summary.json').read_text())['project_id'],'actual')
    def test_render_tracks_intake_and_preserves_existing_project(self):
        self.call('init','--project-id','actual','--apply')
        marker=self.root/'PROJECT_MAP.md';marker.write_text('Read README and train.py; genuine manual mapping')
        answers=Path(self.temp.name)/'answers.json';answers.write_text(json.dumps(dict(schema_version=1,project_id='actual',revision=2,goal={'text':'my actual objective'})))
        self.call('onboard','--answers',str(answers),'--apply')
        self.call('init','--project-id','actual','--apply')
        self.assertTrue(marker.read_text().startswith('Read README'))
        self.call('render')
        form=self.root/'htmls/research_system/onboarding.html'
        self.assertIn('my actual objective',form.read_text())
        manifest=json.loads((self.root/'results/summaries/report_manifest.json').read_text())
        self.assertIn('configs/onboarding.json',manifest['inputs'])
        self.assertIn('htmls/research_system/onboarding.html',manifest['outputs'])
        page_receipt=json.loads(self.call('onboarding-page','--apply'))
        self.assertEqual(page_receipt['status'],'written')
        self.assertTrue(json.loads(self.call('doctor'))['ok'])
    def test_unconfigured_controller_cannot_launch(self):
        self.call('init','--project-id','actual','--apply')
        error=self.call('campaign','--campaign-action','start','--campaign-id','exp001',code=2)
        self.assertFalse((self.root/'ops/records/research_entry/exp001/state.json').exists())
    def test_stop_snapshot_must_belong_to_current_project(self):
        self.call('init','--project-id','actual','--apply')
        state=Path(self.temp.name)/'usage.json';state.write_text('{"project_id":"another_project"}')
        self.call('stop-check','--state',str(state),code=2)

if __name__=='__main__':unittest.main()
