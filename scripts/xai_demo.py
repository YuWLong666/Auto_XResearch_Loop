"""Rebuild the self-contained, bilingual, synthetic-only comparison demo from bundled CSVs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import project_system as project

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/'docs'/'index.html'


def generate(root):
    def cli(tool,*args):
        result=subprocess.run([sys.executable,'-B',str(ROOT/'scripts'/tool),*args],check=True,capture_output=True,text=True)
        return result.stdout
    if any(root.iterdir()):
        raise ValueError('The demo requires an empty temporary directory')
    cli('project_system.py','init','--project-root',str(root),'--project-id','demo_research','--example','--apply')
    for folder,filename,ident,args in (
        ('compare','pairs.csv','dia002',['--baseline-run-id','r001','--threshold','0.5',
         '--threshold-selected-on','demo_protocol','--unit','image','--independent-unit','subject']),
        ('probe','activations.csv','dia003',['--contrast','FP'])):
        ref='results/summaries/'+filename
        dst=root/ref
        dst.write_bytes((ROOT/'examples'/('xai_'+folder)/filename).read_bytes())
        text=cli('xai_'+folder+'.py','--input',str(dst),'--source-ref',ref,'--project-id','demo_research',
                 '--run-id','r002','--analysis-id',ident,'--example','--split-role','development',*args)
        analysis=root/(ident+'.json')
        analysis.write_text(text,encoding='utf-8')
        result=project.import_analysis(root,analysis,True)
        if result['evidence_check']!='matched_local_csv':
            raise ValueError('Sample source does not match')
    project.render(root,quiet=True)
    cli('project_system.py','doctor','--project-root',str(root))
    return project.load(root)['interpretability']['analyses']


def build():
    with tempfile.TemporaryDirectory() as work:
        analyses=generate(Path(work))
    # Only the two bundled, independent synthetic exercises are embedded here.
    if len(analyses)!=2 or not all(x['is_example'] for x in analyses):
        raise ValueError('Expected two synthetic analyses')
    export=[dict(analysis=a,triage=project.xai_review.triage(a)) for a in analyses]
    data=json.dumps(export,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
    panel=(ROOT/'assets/xai_panel.js').read_text(encoding='utf-8')
    return ((ROOT/'assets/xai_demo.html').read_text(encoding='utf-8')
            .replace('__PANEL__',panel).replace('__DATA__',data))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true',help='regenerate docs/index.html from the bundled synthetic fixtures')
    args=parser.parse_args()
    text=build()
    if args.write:
        DEMO.parent.mkdir(exist_ok=True)
        DEMO.write_text(text,encoding='utf-8')
    elif DEMO.read_text(encoding='utf-8')!=text:
        sys.exit('Demo out of date. Regenerate with --write and inspect the changes.')
    print('Verified two synthetic inputs, import, rendering and doctor. Open docs/index.html locally.')

