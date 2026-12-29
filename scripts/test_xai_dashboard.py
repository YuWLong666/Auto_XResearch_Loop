import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PairedDashboardTests(unittest.TestCase):
    def test_lab_review_select_switch_export_and_undo(self):
        from xai_export import diagnosis
        study = json.loads((ROOT / 'examples/xai_v5/study.json').read_text())
        packet = json.loads((ROOT / 'examples/xai_v5/evidence.json').read_text())
        record = diagnosis(study, packet, 'dia005', 'r002')
        checks = r"""
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
// Exercise the handlers registered by the real page, without a browser dependency.
class Field {
  constructor() {
    this.children=[];this.dataset={};this.style={};this.classList={add(){}};
    this.value='';this.textContent='';this.parentElement={before(){}};
  }
  append(...nodes) {this.children.push(...nodes)}
  replaceChildren(...nodes) {this.children=nodes}
  closest(){return this.section??={}}
  focus(){}
  setAttribute(name,value){this[name]=value}
  get nested(){return [this,...this.children.flatMap(node=>node.nested)]}
  querySelectorAll(sel){return this.nested.filter(n=>n.type==='checkbox'&&
      (sel==='input'||n.checked))}
}
const fields=new Map(), get=id=>{if(!fields.has(id))fields.set(id,new Field());return fields.get(id)};
const document={body:{dataset:{view:'interpretability'}},head:new Field(),getElementById:get,
                createElement:()=>new Field(),createTextNode:t=>Object.assign(new Field(),{textContent:t})};
const a=JSON.parse(fs.readFileSync(0,'utf8'));
const p=a.probes[0];
a.lab_review.outstanding=['pending-check'];
a.probes.push({...p,id:'lab_rollout',method:'rollout',source_refs:['artifact:another'],
               summary:'<img src=x>\nsigned observations',action:'investigate_harm',
               reason:'critical failure',next_experiment:'independent test',control:'matched sham'});
a.evidence_refs.push('artifact:another');
get('snapshot-data').textContent=JSON.stringify({summary:{project_id:a.project_id,
  runs:[{id:'r002'},{id:'r003'}]},issues:[],interpretability:{analyses:[a,
    {id:'dia006',run_id:'r003',level:'image'}]}});
const $=key=>get('xai-'+key);
$('analysis').value=a.id;
$('objective').value='interpretability';
$('want-errors').checked=true;
let saved=[];
const ctx=vm.createContext({document,location:{},sessionStorage:{setItem:(k,v)=>saved.push(JSON.parse(v))}});
vm.runInContext(fs.readFileSync('assets/interpretability.js','utf8'),ctx);
const nodes=$('probes').nested;
const text=nodes.map(n=>n.textContent).join('');
for(const val of [p.method,p.action,p.reason,p.next_experiment,p.control,p.limitation,
                  'pending-check','localization','关键组损害','模拟示例'])assert.ok(text.includes(val),val);
assert.equal(nodes.some(n=>n.innerHTML?.includes('<img src=x>')),false);
assert.equal($('stats').hidden,true);
const [first,second]=nodes.filter(n=>n.dataset.labProbe);
assert.equal(first.dataset.labProbe,p.id);
$('question').value='personal note';
first.onclick();
assert.equal(first['aria-pressed'],'true');
assert.ok($('question').value.includes(p.control));
assert.equal($('target').value,p.target);
assert.equal(saved.length,0);
$('question').value+='\nmanual edit';
$('objective').value='performance';
$('objective').onchange();
second.onclick();
assert.equal(first['aria-pressed'],'false');
assert.equal(second['aria-pressed'],'true');
assert.ok($('question').value.startsWith('personal note\nmanual edit\n'));
assert.equal($('question').value.includes(p.next_experiment),false);
assert.equal($('objective').value,'performance');
assert.equal(saved.length,0);
$('run').value='r003';$('discuss').onclick();
assert.equal(saved.length,0);
$('run').value='r002';$('discuss').onclick();
assert.equal(saved.length,1);
assert.equal(saved[0].execution_requested,false);
const item=saved[0].items[0],ev=item.evidence_context;
assert.equal(item.control,'matched sham');
assert.equal(ev.lab_probe_id,'lab_rollout');
assert.equal(ev.paired_evidence_id,undefined);
assert.deepEqual(ev.evidence_refs,['artifact:another']);
assert.equal(ev.analysis_id,'dia005');
assert.equal(item.status,'proposed');
assert.deepEqual(item.diagnostic_request.methods,['visualization']);
second.onclick();
assert.equal(second['aria-pressed'],'false');
assert.equal($('question').value,'personal note\nmanual edit');
assert.equal($('observation').value,'');
assert.equal($('extra-methods').querySelectorAll('input:checked').length,0);
first.onclick();
$('analysis').value='dia006';$('analysis').onchange();
assert.equal($('stats').hidden,false);
assert.equal($('question').value,'personal note\nmanual edit');
assert.equal($('target').value,'');
first.onclick(); // stale detached control cannot select an earlier review
$('discuss').onclick();
assert.equal(saved[1].items[0].evidence_context.lab_probe_id,undefined);
assert.equal(saved[1].items[0].evidence_context.analysis_id,'dia006');
"""
        subprocess.run(['node', '-e', checks], cwd=ROOT, check=True,
                       input=json.dumps(record), text=True)

    def test_draft_and_paired_evidence_labels(self):
        checks = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync('assets/interpretability.js', 'utf8'), ctx);
const {diagnosticDraft, pairedEvidenceLines} = ctx.interpretabilityFunctions;
const draft = methods => diagnosticDraft({project_id:'demo'}, {run_id:'r002', methods}, {}, null, null);
for (const methods of [['neuron'], ['rule', 'causal', 'weights']]) {
    const d = draft(methods);
    assert.equal(d.execution_requested, false);
    assert.deepEqual(d.items[0].diagnostic_request.methods, methods);
}
assert.throws(() => draft([]));
const createItem = task => diagnosticDraft({project_id:'demo'}, {run_id:'r002', ...task}, {}, null, null).items[0];
const oldItem = createItem({concept_activation: true});
assert.equal(oldItem.diagnostic_request.objective, undefined);
assert.deepEqual(Array.from(oldItem.diagnostic_request.methods), ['concept']);
for (const params of [{methods: ['concept', 'rule']}, {methods: ['rule', 'concept'], concept_activation:true}]) {
    const req = createItem(params).diagnostic_request;
    assert.deepEqual(Array.from(req.methods), ['concept', 'rule']);
    assert.equal(req.concept_activation, true);
}
for (const [objective, label] of [['interpretability','解释质量'], ['performance','任务性能'], ['both','分别评价解释质量和任务性能']]) {
    const item = createItem({objective, error_analysis:true});
    assert.equal(item.diagnostic_request.objective, objective);
    assert.ok(item.action.includes(label));
    assert.ok(item.acceptance.includes(label));
}
assert.throws(() => createItem({error_analysis:true, objective:'unsupported'}));
const example = JSON.parse(fs.readFileSync('examples/demo_project/results/summaries/interpretability.json'));
const row = example.analyses[0].paired_evidence[0];
const lines = item => pairedEvidenceLines(item).join('\n');
assert.match(lines(row), /18\/20（覆盖 90%），未配对 2/);
assert.match(lines(row), /在已配对单位中，改善 8（44.44%） · 持平 8（44.44%） · 退化 2（11.11%）/);
assert.match(lines({...row, improved:0, tied:0, worsened:0}), /改善 0（未定义） · 持平 0（未定义） · 退化 0（未定义）/);
assert.match(lines(example.analyses[0].paired_evidence[2]), /改善 0（0%） · 持平 17（85%） · 退化 3（15%）/);
const transitions = {...row, eligible:215, improved:15, tied:179, worsened:6, correctness_transition:{baseline_wrong:50}};
assert.match(lines(transitions), /原错误中的修复率 15\/50（30%） · 原正确中的新增错误率 6\/150（4%）/);
assert.doesNotMatch(lines({...transitions, correctness_transition:undefined}), /修复率|新增错误率/);
assert.match(lines({...transitions, improved:0, tied:194, correctness_transition:{baseline_wrong:0}}), /修复率 0\/0（未定义，分母为零） · 原正确中的新增错误率 6\/200（3%）/);
assert.match(lines({...transitions, worsened:0, tied:185, correctness_transition:{baseline_wrong:200}}), /修复率 15\/200（7.5%） · 原正确中的新增错误率 0\/0（未定义，分母为零）/);
const interval = {target:'improvement_rate', level:0.95, lower:0.2, upper:0.7, method:'示范区间'};
assert.match(lines({...row, interval}), /改善比例的 95% 区间 20% 至 70%/);
assert.match(lines(example.analyses[0].paired_evidence[2]), /-15 个百分点/);
"""
        subprocess.run(['node', '-e', checks], cwd=ROOT, check=True)
