/* Shared offline view. Data comes from the validated diagnostic manifest. */
(function(){
'use strict';
const html=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n=(v,k=2)=>Number.isFinite(v)?Number(v.toFixed(k)).toString():'—';
const signed=(v,k)=>Number.isFinite(v)?(v>0?'+':'')+n(v,k):'—';
const rate=(v,total)=>total?n(100*v/total,1)+'%':'—';
const paired=r=>r.improved+r.tied+r.worsened;
const delta=r=>r.correctness_transition&&paired(r)?(r.improved-r.worsened)/paired(r):null;
const css=`
.xr{--slate:#163445;--teal:#07745e;--rust:#af4026;--rule:#d9e3e6;color:var(--slate);font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;text-align:left}
.xr *{box-sizing:border-box}.xr button{font:inherit;cursor:pointer;border:0;margin:0;background:transparent;color:inherit;text-align:left;padding:0;white-space:normal}
.xr .xr-line,.xr .xr-tabs,.xr .xr-legend,.xr .xr-meta{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px}
.xr .xr-line{justify-content:space-between;margin:0 0 18px}.xr .xr-meta{font-size:13px;color:#506575}
.xr .xr-tabs{padding:4px;gap:2px;background:#edf2f4;border-radius:10px}
.xr .xr-tabs button{padding:7px 14px;font-weight:650;font-size:14px;border-radius:7px}
.xr .xr-tabs button[aria-pressed=true]{background:white;color:#144c50;box-shadow:0 1px 4px #203a4a22}
.xr button:focus-visible{outline:3px solid #4174d1;outline-offset:2px}
.xr .xr-cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border:1px solid var(--rule);border-radius:12px;padding:16px 0;margin:0 0 19px}
.xr .xr-cards>div{padding:0 19px;border-left:1px solid var(--rule)}.xr .xr-cards>div:first-child{border:0}
.xr strong{display:block;font-size:29px;font-weight:660;letter-spacing:-.025em;line-height:1.25;margin:4px 0}
.xr small,.xr .xr-legend{font-size:13px;color:#516778}.xr small{display:block}
.xr .xr-legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
.xr .xr-bar{display:flex;height:14px;border-radius:4px;overflow:hidden;background:#edf2f4}
.xr .xr-bar i{height:100%}.xr .xr-row{display:grid;grid-template-columns:1.3fr .58fr 2.05fr .85fr 1.1fr;align-items:center;gap:16px;border-bottom:1px solid var(--rule);width:100%;padding:15px 12px;font-weight:500;border-radius:0}
.xr .xr-row[aria-pressed=true]{background:#eff8f5;box-shadow:inset 3px 0 var(--teal)}
.xr .xr-row:hover{background:#f3f6fa}.xr .xr-head,.xr .xr-head:hover{font-size:12px;font-weight:600;background:#f5f7f8;color:#526673;padding-block:9px;margin-top:10px}
.xr .xr-neg{color:var(--rust)}.xr .xr-pos{color:var(--teal)}
.xr .xr-detail{margin-top:14px;border-left:3px solid #90a8ae;padding:4px 14px;line-height:1.6}
.xr .xr-detail p{margin:3px 0}.xr .xr-next{background:#163b43;color:white;padding:17px 21px;display:flex;gap:12px;align-items:center;justify-content:space-between;border-radius:11px;margin:19px 0 6px}
.xr .xr-next b{display:block;color:#9debd1;margin-bottom:3px;font-size:13px}
.xr .xr-next button{background:#e7fbf2;color:#124d44;padding:9px 14px;border-radius:8px;flex:none;font-weight:650}
.xr .xr-foot{margin-top:9px}.xr .xr-mini{display:none}
@media(max-width:780px){
.xr .xr-cards{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:16px}
.xr .xr-cards>div{padding:0 11px}.xr .xr-cards>div:nth-child(3){border:0}
.xr strong{font-size:22px}.xr .xr-head{display:none}.xr .xr-row{grid-template-columns:1fr 1fr;gap:6px 12px;padding:13px 9px;font-size:14px}
.xr .xr-bar{grid-column:1/-1}.xr .xr-mini{display:block}.xr .xr-next{display:block}.xr .xr-next button{margin-top:12px}
.xr .xr-tabs button{padding:6px 9px}.xr .xr-detail{font-size:14px}.xr .xr-meta{font-size:12px}
}`;

function render(el,a,plan,lang='zh',draft=null){
  el.replaceChildren();
  if(!a)return;
  const pairs=a.paired_evidence||[], probes=a.activation_contrasts||[];
  if(!pairs.length&&!probes.length)return;
  const zh=lang==='zh', t=(en,cn)=>zh?cn:en;
  const titles={performance:t('Task accuracy','任务表现'),interpretability:t('Explanation quality','解释质量'),activation:t('Activations','激活差异')};
  const axes=Object.keys(titles).filter(k=>k==='activation'?probes.length:pairs.some(r=>r.outcome===k));
  if(pairs.some(r=>r.outcome==='performance'&&!r.correctness_transition))titles.performance=t('Task performance','任务表现');
  let axis=axes[0],selected=0;
  const paints=['#0d896e','#c4d0d6','#dc704c'];
  function draw(){
    const act=axis==='activation', rows=act?probes:pairs.filter(r=>r.outcome===axis);
    const r=rows[selected], counts=r?.paired_counts?.candidate, base=r?.paired_counts?.baseline;
    const number=(v,k=3)=>signed(v,k);
    const pop=x=>act?x.column:x.scope_kind==='overall'?t('All observations','全部样本'):
      (zh?x.population:x.population.replace(/^组别 /,''));
    const diff=x=>act?x.mean_difference:x.correctness_transition?delta(x):x.effect?.estimate;
    const display=x=>x.correctness_transition&&delta(x)!=null?number(100*delta(x),2)+t(' pp',' 个百分点'):
      (diff(x)==null?'—':number(diff(x),4)+(act||!x.effect?.unit?'':' '+html(x.effect.unit)));
    const bounds=x=>{
      if(act)return x.p_adjusted==null?'—':Number(x.p_adjusted.toPrecision(4)).toString();
      const v=x.interval;
      if(!v||v.target!=='effect')return '—';
      const multiplier=x.correctness_transition&&x.effect?.unit==='fraction'?100:1;
      return `${n(v.level*100,1)}% [${n(v.lower*multiplier,3)}, ${n(v.upper*multiplier,3)}]`;
    };
    const card=(label,value,detail)=>`<div><small>${label}</small><strong>${value}</strong><small>${detail}</small></div>`;
    const denom=(p,q)=>p+'/'+q;
    let cards='';
    if(counts&&base){
      const {tp,fp,fn,tn}=counts, total=tp+fp+fn+tn;
      cards=card(t('Accuracy','准确率'),rate(tp+tn,total),t('Baseline ','基线 ')+rate(base.tp+base.tn,total))+
        card(t('Precision','精确率'),rate(tp,tp+fp),denom(tp,tp+fp)+' · TP / (TP + FP)')+
        card(t('Recall','召回率'),rate(tp,tp+fn),denom(tp,tp+fn)+' · TP / (TP + FN)')+
        card(t('Errors','错误数'),(fp+fn)+' / '+total,'FP '+fp+' · FN '+fn);
    }else if(act){
      cards=card(t('Matched units','匹配单位'),denom(r.matched,r.eligible),html(r.contrast))+
        card(t('Mean difference','激活均差'),number(diff(r)),t('Equal unit weights','独立单位等权'))+
        card(t('Positive / negative','正差 / 负差'),r.positive+' / '+r.negative,t('Ties ','零差 ')+r.tied)+
        card('Holm p',bounds(r),t('Two-sided','双侧检验'));
    }else{
      cards=card(t('Matched','已配对'),denom(paired(r),r.eligible),t('Coverage ','覆盖率 ')+rate(paired(r),r.eligible))+
        ['improved','tied','worsened'].map((k,i)=>card([t('Improved','改善'),t('Tied','持平'),t('Worsened','退化')][i],rate(r[k],paired(r)),denom(r[k],paired(r)))).join('');
    }
    const labels=act?[t('Positive','正差'),t('Zero','零差'),t('Negative','负差')]:[t('Improved','改善'),t('Tied','持平'),t('Worsened','退化')];
    const headers=[act?t('Signal','激活列'):t('Population','范围'),t('Matched','配对数'),t('Distribution','分布'),act?t('Mean Δ','均差'):t('Effect','效应'),act?'Holm p':t('Effect interval','效应区间')];
    const regression=!act&&delta(r)!=null&&delta(r)<0;
    const warning=plan?.signals?.includes('accuracy_regression');
    const next=act?t('Repeat with a matched control and a fixed intervention. A difference in activation does not establish causality.','与匹配对照重复比较，再做固定干预。单凭激活差异不能证明因果。'):
      warning?t('Audit the declining slice on fresh units. Freeze the threshold and compare a targeted intervention with a matched sham.','用新独立单位复核下降的组别。冻结阈值，比较定向干预与匹配的假干预。'):
      t('Check missing pairs and repeat the comparison on independent held-out units before adopting a change.','先核对缺失配对，再在独立留出单位上复验，最后决定是否采纳。');
    const more=act?t('Matched errors minus correct controls. Compare magnitudes only on a common scale.','同单位错误减正确对照。仅在同尺度下比较量级。'):
      (r.correctness_transition? t('Accuracy change equals repairs minus new errors divided by all matched pairs.','准确率变化等于修复数减新增错误数，再除以配对总数。'):t('Win rate and mean effect answer different questions.','改善比例与平均效应分别解读。'));
    const extra=act?html(r.contrast)+' · '+html(r.test)+' · '+html(r.draws)+t(' draws',' 次'):
      [html(r.metric),t('Baseline ','基线 ')+html(r.baseline_run_id),t('Unmatched ','未配对 ')+(r.eligible-paired(r)),
       r.n_independent!=null?html(r.n_independent)+' '+html(r.independent_unit)+(r.independent_unit==='subject'&&r.n_independent!==1?'s':''):html(r.independent_unit),
       r.interval?.target==='effect'?(a.bootstrap?t('Cluster bootstrap','独立单位重采样')+' × '+html(a.bootstrap.resamples):html(r.interval.method)):t('No effect interval','效应区间缺失')].join(' · ');
    const caution=act||r.n_independent!=null&&r.n_independent<10 ?
      t('Exploratory comparison. Check independent-unit coverage before drawing conclusions.','探索性比较。解读前先检查独立单位覆盖情况。'):'';
    el.innerHTML=`<style>${css}</style><div class="xr"><div class="xr-line">
      <div class="xr-tabs">${axes.map(k=>`<button type="button" data-axis="${k}" aria-pressed="${k===axis}">${titles[k]}</button>`).join('')}</div>
      <div class="xr-meta">${html(a.id)} · ${html(a.split_role)} ${a.threshold&&!act?' · '+t('Threshold','阈值')+' '+html(a.threshold.value):''}</div></div>
      <div class="xr-cards">${cards}</div>
      <div class="xr-line"><b>${t('Select a row to inspect its evidence','点击一行查看证据')}</b>
      <div class="xr-legend">${labels.map((label,i)=>`<span><i style="background:${paints[i]}"></i>${label}</span>`).join('')}</div></div>
      <div class="xr-row xr-head">${headers.map(x=>`<span>${x}</span>`).join('')}</div>
      ${rows.map((x,i)=>{
        const ns=act?[x.positive,x.tied,x.negative]:[x.improved,x.tied,x.worsened], total=ns.reduce((s,k)=>s+k,0);
        const desc=ns.map((v,j)=>labels[j]+' '+v).join(' · ');
        const sign=act||!x.correctness_transition||!delta(x)?'':delta(x)<0?'xr-neg':'xr-pos';
        return `<button type="button" class="xr-row" data-row="${i}" aria-pressed="${selected===i}">
          <b>${html(pop(x))}</b><span>${denom(total,x.eligible)}</span>
          <span class="xr-bar" role="img" title="${desc}" aria-label="${desc}">${ns.map((v,j)=>`<i style="width:${total?100*v/total:0}%;background:${paints[j]}"></i>`).join('')}</span>
          <b class="${sign}"><small class="xr-mini">${headers[3]}</small>${display(x)}</b><span><small class="xr-mini">${headers[4]}</small>${bounds(x)}</span></button>`;
      }).join('')}
      <div class="xr-detail" aria-live="polite"><b>${html(pop(r))}</b> · ${extra}<p>${more}</p>
      <small>${caution} ${act?'':t('Overlapping rows must not be added together.','重叠范围不可相加。')}</small></div>
      <div class="xr-next"><div><b>${regression?t('Regression to verify','待复核的退化'):t('Next controlled test','下一项对照实验')}</b>${next}</div>
      ${draft?`<button type="button" data-next>${t('Draft a test','带入诊断草稿')} →</button>`:''}</div></div>`;
    el.querySelectorAll('[data-axis]').forEach(btn=>btn.onclick=()=>{axis=btn.dataset.axis;selected=0;draw();el.querySelector('[data-axis][aria-pressed=true]').focus({preventScroll:true})});
    el.querySelectorAll('[data-row]').forEach(btn=>btn.onclick=()=>{selected=Number(btn.dataset.row);draw();el.querySelector('[data-row][aria-pressed=true]').focus({preventScroll:true})});
    const btn=el.querySelector('[data-next]');
    if(btn)btn.onclick=()=>draft({axis,row:r,question:next,observation:pop(r)+' · '+display(r)+' · '+extra});
  }
  draw();
}
globalThis.renderXaiPanel=render;
})();

function confusionMetrics(c){const div=(a,b)=>b?a/b:null;if(c==null)return {precision:null,recall:null,f1:null,accuracy:null,fpr:null,fnr:null};const {tp,fp,fn,tn}=c;return {precision:div(tp,tp+fp),recall:div(tp,tp+fn),f1:div(2*tp,2*tp+fp+fn),accuracy:div(tp+tn,tp+fp+fn+tn),fpr:div(fp,fp+tn),fnr:div(fn,tp+fn)}}
function previewPath(p){
  // Previews are local. Do not request external URLs merely by opening a report.
  if(typeof p!=='string'||!p||p.trim()!==p||/[\\:\x00-\x1f\x7f]/.test(p)||p.startsWith('/'))return null;
  try{
    const path=p.split(/[?#]/)[0];
    const decoded=decodeURIComponent(path);
    if(!decoded||decoded.split('/').includes('..')||/[\\:\x00-\x1f\x7f]/.test(decoded)||/%2f|%5c|%25/i.test(path))return null;
    return '../../'+p;
  }catch{return null}
}
// Planning choices name the requested analysis. Project adapters determine availability.
const diagnosticMethods = [
  {id: 'feature', label: '特征置换与消融'},
  {id: 'neuron', label: '神经元选择性与消融'},
  {id: 'activation', label: '激活分布与替换'},
  {id: 'concept', label: '概念激活与贡献/干预', control: 'want-concepts'},
  {id: 'visualization', label: '可视化对照'},
  {id: 'rule', label: '规则提取与覆盖'},
  {id: 'causal', label: '因果假设与干预'},
  {id: 'principal_features', label: '主成分与预测重要性'},
  {id: 'matrix', label: '表征矩阵与谱分析'},
  {id: 'weights', label: '权重与更新量'},
  {id: 'optimization', label: '梯度与训练动态'}
];

const diagnosticObjectives = new Map([
  ['interpretability', '解释质量'],
  ['performance', '任务性能'],
  ['both', '同时评价两者']
]);

function pairedEvidenceLines(row) {
  const paired = row.improved + row.tied + row.worsened;
  const pct = value => (value * 100).toLocaleString('zh-CN', {maximumFractionDigits: 2}) + '%';
  const coverage = row.eligible ? pct(paired / row.eligible) : '未定义';
  const pairedShare = count => count + '（' + (paired ? pct(count / paired) : '未定义') + '）';
  const lines = [
    '范围 ' + row.population + ' · ' + row.split_role,
    '抽样 ' + row.sampling + '。评价单位 ' + row.unit + '，独立统计单位 ' + row.independent_unit + '。',
    '基线 ' + row.baseline_run_id + '，' + (row.direction === 'higher' ? '指标越高越好' : '指标越低越好') + '。' + row.pairing_rule,
    '已配对 ' + paired + '/' + row.eligible + '（覆盖 ' + coverage + '），未配对 ' + (row.eligible - paired) + '。',
    '在已配对单位中，改善 ' + pairedShare(row.improved) + ' · 持平 ' + pairedShare(row.tied) + ' · 退化 ' + pairedShare(row.worsened) + '。'
  ];
  if (row.correctness_transition != null) {
    const baselineWrong = row.correctness_transition.baseline_wrong;
    if(paired)lines.push('按配对计数复算准确率变化 ' + (100*(row.improved-row.worsened)/paired).toLocaleString('zh-CN',{maximumFractionDigits:3}) + ' 个百分点。');
    const rate = (count, total) => count + '/' + total + '（' + (total ? pct(count / total) : '未定义，分母为零') + '）';
    lines.push('原错误中的修复率 ' + rate(row.improved, baselineWrong) +
      ' · 原正确中的新增错误率 ' + rate(row.worsened, paired - baselineWrong) + '。');
  }
  if(row.n_independent!=null)lines.push('已配对独立单位数 '+row.n_independent+'。');
  for(const limit of row.limitations||[])lines.push('限制条件 '+limit);
  if (row.effect) lines.push('登记效应 '+row.effect.estimand + ' = ' + row.effect.estimate + ' ' + row.effect.unit);
  if (row.interval) {
    const v = row.interval;
    const bounds = v.target === 'effect'
      ? v.lower + ' 至 ' + v.upper + ' ' + row.effect.unit
      : pct(v.lower) + ' 至 ' + pct(v.upper);
    lines.push((v.target === 'effect' ? '效应量' : '改善比例') + '的 ' + pct(v.level) + ' 区间 ' + bounds + '（' + v.method + '）。');
  } else {
    lines.push('未提供区间估计。');
  }
  lines.push('证据来源 ' + row.source_refs.join('、'));
  return lines;
}
function diagnosticDraft(summary,task,context,issue,cost,now=new Date()){
const methods = task.methods ?? [];
if (!Array.isArray(methods) || methods.some(id => !diagnosticMethods.some(m => m.id === id))) throw Error('诊断方法无法识别');
if (task.concept_activation || methods.includes('concept')) {
  task = {...task, concept_activation: true, methods: ['concept', ...methods.filter(id => id !== 'concept')]};
}
const objectiveLabel = diagnosticObjectives.get(task.objective);
if (task.objective != null && !objectiveLabel) throw Error('诊断目标无法识别');
const decisionText = task.objective === 'both' ? '分别评价解释质量和任务性能' : objectiveLabel;
if (!task.run_id || !(methods.length || task.gradcam || task.error_analysis || task.feature_activation || task.concept_activation)) throw Error('请选择运行和至少一种诊断');
if(task.max_preview_samples!=null&&(!Number.isInteger(task.max_preview_samples)||task.max_preview_samples<1))throw Error('样本上限须为正整数或未知');
if(cost!=null&&(typeof cost!=='number'||!Number.isFinite(cost)||cost<0))throw Error('成本须为非负数或未知');
return {schema_version:1,project_id:summary.project_id,draft_id:'draft_diag_'+now.toISOString().replace(/\D/g,''),revision:1,source_time:summary.source_time,status:'draft',execution_requested:false,preferences:{focus:'机制证据',concern:context.question||'从失败证据区分原因并设计优化',what_if_gpu_hours:null},items:[{id:'pln_diagnostic',selected:true,issue_ids:issue?[issue]:[],action:'对 '+task.run_id+' 开展诊断'+(decisionText ? '，本轮目标为'+decisionText : '')+'。'+JSON.stringify(task),hypothesis:'待结合本轮及历史实验提出竞争解释',prediction:'待登记各解释在统计/激活/干预下的不同预测',control:'匹配样本与预处理；加入成功样本、基线及适用的随机/消融对照',acceptance:(decisionText ? '本轮衡量目标为'+decisionText+'。' : '')+'按预定总体比较效果，登记配对覆盖、改善与受损比例、关键组和不确定性，再决定下一步',falsification:'统计、激活或干预不能区分解释时保持未证实',dependencies:[],gpu_hours:cost,status:'proposed',decision_ref:null,diagnostic_request:task,evidence_context:context}]};
}
globalThis.interpretabilityFunctions={confusionMetrics,previewPath,diagnosticDraft,pairedEvidenceLines};
if(typeof document!=='undefined'){
const D=JSON.parse(document.getElementById('snapshot-data').textContent),S=D.summary,X=D.interpretability||{status:'not_requested',analyses:[]},e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
if(document.body.dataset.view==='overview'&&X.analyses.length){const box=document.createElement('section');box.innerHTML=`<h2>按需诊断</h2><p>${X.analyses.length} 项可解释性／误报漏报分析 · 状态 ${e(X.status)}。精选图集与完整统计分开。</p><a href="interpretability.html">查看错误模式、特征/概念激活与归因对照 →</a>`;document.getElementById('home').append(box)}
if(document.body.dataset.view==='interpretability'){
document.getElementById('home').classList.add('hidden');const css=document.createElement('style');css.textContent='#experiment select,#experiment .toolbar label{min-width:0;max-width:100%}.xai-director-review{overflow-wrap:anywhere}.xai-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}.xai-image{width:100%;max-height:420px;object-fit:contain;display:block}.xai-overlay{position:relative;min-height:160px;background:#eef3f5}.xai-overlay .cam{position:absolute;inset:0;height:100%;object-fit:contain}.xai-missing{padding:35px 16px;border:1px dashed #a6b9c3;border-radius:8px;color:#526d7c}.xai-methods{border:1px solid #d7e3e7;border-radius:8px;padding:10px;margin:14px 0}.xai-methods label{display:inline-block;margin-right:12px}.xai-pair-card{overflow-wrap:anywhere}.xai-img-card{margin:0;padding:10px;border:1px solid #d7e3e7;border-radius:8px}';document.head.append(css);
const root=document.getElementById('experiment');root.innerHTML=`<section><h2>可解释性与失败分析 · 证据驱动优化</h2><p>低精确率先查误报，低召回率先查漏报。比较方法时，在约定样本范围内同时查看改善、持平和变差，再判断解释指标与任务性能各自的变化。</p><p>诊断状态：${e(X.status)} · 源采样：${e(X.source_time||'未知')}</p><div class="toolbar"><label>诊断 <select id="xai-analysis">${X.analyses.map(a=>`<option value="${e(a.id)}">${e(a.id)} · ${e(a.run_id)} · ${e(a.level)}</option>`).join('')||'<option value="">尚未开展</option>'}</select></label></div><div id="xai-inspector"></div><div id="xai-stats"></div><div id="xai-paired"></div><div id="xai-probes"></div><label>选中失败模式 <select id="xai-pattern"><option value="">未选模式</option></select></label><div id="xai-pattern-info"></div></section><section><h2>样本对照</h2><div class="toolbar"><label>错误类型 <select id="xai-outcome"><option value="all">全部</option><option>FP</option><option>FN</option><option>TP</option><option>TN</option></select></label><label>类别 <select id="xai-class"><option value="all">全部</option></select></label><label>样本 <select id="xai-sample"></select></label><label>热图透明度 <input id="xai-alpha" type="range" min="0" max="1" step="0.05" value="0.5"></label></div><p class="muted">筛选只改变展示样本，不重算完整集合统计，也不改变分类阈值。没有诊断预览时保留缺失状态。</p><div id="xai-sample-info"></div><div id="xai-images" class="xai-grid"></div></section><section><h2>把证据与异议带入下一步</h2><p>当前分析、样本和失败模式会随草稿保留。观察与异议是用户意见，尚未构成已验证结论。</p><label>我在当前证据中观察到什么<textarea id="xai-observation" placeholder="例如：这些FN集中在小目标；请核验完整集合是否也成立。"></textarea></label><label>疑问、不同解释或希望检查的对照<textarea id="xai-question" placeholder="例如：可能是响应尺度，而非概念本身；希望比较匹配尺度随机分支。"></textarea></label><p>指定运行、样本范围、目标输出和层；导出给项目Agent审阅，登记成本后由实际模型适配器执行。</p><label>运行 <select id="xai-run">${S.runs.map(r=>`<option value="${e(r.id)}">${e(r.id)} · ${e(r.method)}</option>`).join('')}</select></label><label>本轮诊断目标 <select id="xai-objective">${[...diagnosticObjectives].map(([value,label])=>`<option value="${value}">${label}</option>`).join('')}</select></label><fieldset class="xai-methods"><legend>本轮诊断方法（可多选）</legend><label><input id="xai-want-cam" type="checkbox"> Grad-CAM样本对照</label> <label><input id="xai-want-errors" type="checkbox" checked> Precision/Recall与FP/FN分析</label> <label><input id="xai-want-features" type="checkbox"> 特征/通道激活</label> <label><input id="xai-want-concepts" type="checkbox"> 概念激活与贡献/干预</label><div id="xai-extra-methods"></div></fieldset><label>数据与选样范围<textarea id="xai-scope" placeholder="例如：源验证集，按类别选FP/FN，同时保留TP/TN对照；原始数据留远端。"></textarea></label><label>要解释的输出<textarea id="xai-target" placeholder="例如：异常分数、指定区域像素分数或新增分支残差。"></textarea></label><label>层或空间token映射<textarea id="xai-layer" placeholder="由项目适配器选择可产生有效梯度的层；不确定可留待确认。"></textarea></label><label>最多预览样本数 <input id="xai-limit" type="number" min="1" step="1" placeholder="按需填写"></label><label>预计GPU·小时 <input id="xai-cost" type="number" min="0" step="0.1" placeholder="未知可留空"></label><label>关联问题 <select id="xai-issue"><option value="">待关联</option>${D.issues.map(i=>`<option value="${e(i.id)}">${e(i.id)} · ${e(i.title)}</option>`).join('')}</select></label><p><button id="xai-export">导出诊断规划草稿</button> <button id="xai-discuss">暂存并前往共同规划</button> <a href="index.html#planning">回到共同规划工作区</a></p><p id="xai-message" role="status"></p></section>`;
const $=id=>document.getElementById('xai-'+id),pct=v=>v==null?'未定义/缺失':(100*v).toFixed(2)+'%';
const director = D.xai_director;
if (director?.latest_review) {
  const review = director.latest_review;
  const panel = document.createElement('section');
  panel.className = 'xai-director-review';
  const title = document.createElement('h2');
  title.textContent = '可解释性 Agent 的最新建议';
  panel.append(title);
  function addDetail(label, value) {
    if (!value) return;
    const p = document.createElement('p');
    const strong = document.createElement('strong');
    strong.textContent = label + '　';
    p.append(strong, document.createTextNode(value));
    panel.append(p);
  }
  addDetail('审阅', review.id);
  addDetail('调用方式', director.latest_mode === 'independent' ? '独立角色调用' : '宿主自检');
  addDetail('建议', review.recommendation);
  addDetail('建议接收角色', review.recipients?.join('、'));
  addDetail('下一项实验', review.experiment?.action);
  addDetail('对照', review.experiment?.control);
  addDetail('什么结果会推翻假设', review.experiment?.falsification);
  const change = review.strategy_change;
  if (change) {
    const actions = {trial: '登记试行', promote: '确认采用', rollback: '回退'};
    addDetail('本次策略决定', (actions[change.action] || change.action) + ' · ' + change.id);
  }
  addDetail('当前生效的选法', director.active_strategy?.rule || '项目基线选法');
  addDetail('策略适用范围', director.active_strategy?.scope);
  addDetail('审阅依据采样',director.latest_source_time||'未知');
  if(director.active_strategy?.evaluation_check?.requires_independent_verification)
    addDetail('待核实','留出证据需要独立复核。');
  if (review.revisit_at) addDetail('下次复核', review.revisit_at + '　' + (review.revisit_reason || ''));
  addDetail('证据来源', review.evidence_refs?.join('、'));
  root.firstElementChild.after(panel);
}
for (const method of diagnosticMethods) {
  if (method.control) continue;
  const label = document.createElement('label');
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.value = method.id;
  label.append(input, document.createTextNode(' ' + method.label));
  $('extra-methods').append(label);
}
function showPaired(a) {
  const panel = $('paired');
  panel.replaceChildren();
  const rows = a?.paired_evidence || [];
  if (!rows.length) return;
  const heading = document.createElement('h3');
  heading.textContent = '配对证据与统计口径';
  panel.append(heading);
  for (const row of rows) {
    const article = document.createElement('details');
    article.className = 'card xai-pair-card';
    const title = document.createElement('summary');
    title.style.cursor='pointer';
    title.textContent = (row.outcome === 'performance' ? '任务性能' : '可解释性') + ' · ' + row.metric+' · '+row.population;
    article.append(title);
    for (const line of pairedEvidenceLines(row)) {
      const paragraph = document.createElement('p');
      paragraph.textContent = line;
      article.append(paragraph);
    }
    panel.append(article);
  }
}
const capabilityNotes=document.createElement('p');capabilityNotes.className='muted';const notes=[];for(const [name,control] of [['attribution','want-cam'],['error_analysis','want-errors'],['feature_activation','want-features'],['concept_activation','want-concepts']]){const cap=D.deployment?.adapters?.[name]||{status:'not_configured'};notes.push(name+'：'+cap.status+(cap.reason?'（'+cap.reason+'）':''));if(['unavailable','not_applicable'].includes(cap.status)){$(control).checked=false;$(control).disabled=true}}capabilityNotes.textContent='项目声明能力（不代表本页会执行）：'+notes.join('；')+'。未接通项可先提出适配需求。';$('run').parentElement.before(capabilityNotes);
function analysis(){return X.analyses.find(a=>a.id===$('analysis').value)}
function rows(){const a=analysis();return (a?.samples||[]).filter(s=>($('outcome').value==='all'||s.outcome===$('outcome').value)&&($('class').value==='all'||s.class_name===$('class').value))}
function show(){const a=analysis(),sample=rows().find(s=>s.id===$('sample').value);if(!sample){$('sample-info').textContent='暂无符合筛选条件的样本；可在下方按需提出诊断。';$('images').replaceChildren();return}const assets=sample.assets||{};function panel(title,key){const p=previewPath(assets[key]);return `<figure class="xai-img-card"><figcaption>${title}</figcaption>${p?`<img class="xai-image" src="${e(p)}" alt="${e(sample.id)} ${title}" loading="lazy">`:'<div class="xai-missing">未提供本地预览，外部资源不自动加载</div>'}</figure>`}$('sample-info').innerHTML=`<p><b>${e(sample.id)}</b> · ${e(sample.class_name)} · ${e(sample.outcome)} · 标签 ${e(sample.label)} · 分数 ${e(sample.score)} · 阈值 ${e(a.threshold?.value??'未定')}</p><p>${e(sample.notes||'')}</p><p>CAM ${e(a.cam?.method||'待定')} · 目标 ${e(a.cam?.target||'待定')} · 层 ${e(a.cam?.layer||'待定')} · 状态 ${e(a.cam?.status||'not_requested')}</p><p>问题：${(a.issue_ids||[]).map(id=>`<a href="index.html#${e(id)}">${e(id)}</a>`).join(' · ')||'待关联'}</p>`;const original=previewPath(assets.original),cam=previewPath(assets.cam);let overlay='<div class="xai-missing">原图或CAM未提供，无法叠加。</div>';if(original&&cam)overlay=`<div class="xai-overlay"><img class="xai-image" src="${e(original)}" alt="${e(sample.id)} 原图"><img class="xai-image cam" id="xai-overlay-cam" src="${e(cam)}" alt="${e(sample.id)} CAM叠加" style="opacity:${Number($('alpha').value)}"></div>`;$('images').innerHTML=panel('原图','original')+panel('真实标注 GT','ground_truth')+panel('预测区域','prediction')+panel('Grad-CAM / 已声明归因图','cam')+panel('匹配基线归因图','baseline_cam')+panel('特征/通道激活（非因果证明）','feature_activation')+panel('概念激活（非因果证明）','concept_activation')+`<figure class="xai-img-card"><figcaption>原图与热图叠加</figcaption>${overlay}</figure>`}
function filter(){const list=rows();$('sample').innerHTML=list.map(s=>`<option value="${e(s.id)}">${e(s.id)} · ${e(s.outcome)}</option>`).join('')||'<option value="">没有样本</option>';show()}
function showPattern(){const a=analysis(),p=(a?.failure_patterns||[]).find(p=>p.id===$('pattern').value);$('pattern-info').innerHTML=p?`<p><b>${e(p.label||p.id)}</b> · ${e(p.numerator??'未知')}/${e(p.denominator??'未知')} ${e(p.unit||'未说明单位')} · ${e(p.split_role||'未知集合')}</p><p>规则：${e(p.rule||'待明确')}；证据：${(p.source_refs||[]).map(e).join('；')||'缺失'}</p>`:''}
function showProbes(a){$('probes').innerHTML=(a?.probes||[]).map(p=>`<article class="card"><b>${e(p.id)} · ${e(p.kind)}</b><p>状态 ${e(p.status)} · 方法 ${e(p.method||'待定')} · 层 ${e(p.layer||'未指定')} · 目标 ${e(p.target||'未指定')}</p><p>${e(p.summary||'尚无摘要')}</p><p>来源：${(p.source_refs||[]).map(e).join('；')||'缺失'}</p></article>`).join('');$('pattern').innerHTML='<option value="">未选模式</option>'+(a?.failure_patterns||[]).map(p=>`<option value="${e(p.id)}">${e(p.label||p.id)}</option>`).join('');showPattern()}
let pairedSelection=null;
const autoFields=new Map(),autoChecks=new Set();
function clearSuggestion(){
  for(const [id,v] of autoFields){
    const field=$(id);
    if(field.value===v.output)field.value=v.before;
    else if(field.value.split('\n').includes(v.added))field.value=field.value.split('\n').filter(line=>line!==v.added).join('\n');
  }
  autoFields.clear();
  for(const cb of autoChecks)cb.checked=false;
  autoChecks.clear();
  pairedSelection=null;
}
function inspectEvidence(a){
  clearSuggestion();
  globalThis.renderXaiPanel?.($('inspector'),a,D.xai_triage?.find(x=>x.analysis_id===a?.id),'zh',choice=>{
    clearSuggestion();
    pairedSelection=choice;
    const row=choice.row;
    $('run').value=a.run_id;
    $('objective').value='both';
    const append=(id,value)=>{
      const dest=$(id),before=dest.value;
      if(!value||before.includes(value))return;
      dest.value=[before,value].filter(Boolean).join('\n');
      autoFields.set(id,{before,output:dest.value,added:value});
    };
    append('observation',a.id+' · '+(row.id||row.column)+' · '+choice.observation);
    append('question',choice.question);
    append('scope',row.population||a.population||a.split_role);
    if(choice.axis==='activation')append('target',row.column);
    const methods=choice.axis==='activation'?['activation','feature']:['rule','causal'];
    for(const cb of $('extra-methods').querySelectorAll('input'))if(methods.includes(cb.value)&&!cb.disabled&&!cb.checked){autoChecks.add(cb);cb.checked=true}
    $('question').focus();
  });
}
function selectAnalysis(){const a=analysis();inspectEvidence(a);showProbes(a);showPaired(a);if(a&&S.runs.some(r=>r.id===a.run_id))$('run').value=a.run_id;if(!a){$('stats').innerHTML='<p class="xai-missing">尚未开展按需分析。不会为每次实验自动生成热图。</p>';$('class').innerHTML='<option value="all">全部</option>';filter();return}const m=confusionMetrics(a.counts),c=a.counts;$('stats').innerHTML=`<p>状态 ${e(a.status)} · 口径 ${e(a.level)} · 正类 ${e(a.positive_label)} · 集合 ${e(a.population)} · ${e(a.split_role)}</p><div class="cards">${[['Precision','precision'],['Recall','recall'],['FPR','fpr'],['FNR','fnr'],['F1','f1'],['Accuracy','accuracy']].map(([label,key])=>`<div class="card">${label}<br><b>${pct(m[key])}</b></div>`).join('')}</div><p>TP ${c?.tp??'缺失'} · FP ${c?.fp??'缺失'} · FN ${c?.fn??'缺失'} · TN ${c?.tn??'缺失'}</p><p>阈值 ${e(a.threshold?.value??'未定')}，选择集合 ${e(a.threshold?.selected_on||'未定')}，规则 ${e(a.threshold?.rule||'未定')}</p><p>图集选样：${e(a.selection_rule||'未注明')}。图集 ${(a.samples||[]).length} 项，不是统计分母。</p><p>CAM状态 ${e(a.cam?.status)}：${e(a.cam?.reason||'')}</p>`;$('class').innerHTML='<option value="all">全部</option>'+[...new Set((a.samples||[]).map(s=>s.class_name))].map(c=>`<option value="${e(c)}">${e(c)}</option>`).join('');filter()}
$('pattern').onchange=showPattern;$('analysis').onchange=selectAnalysis;$('outcome').onchange=filter;$('class').onchange=filter;$('sample').onchange=show;$('alpha').oninput=()=>{const image=document.getElementById('xai-overlay-cam');if(image)image.style.opacity=$('alpha').value};
function makeDraft(){const a=analysis(),sample=rows().find(s=>s.id===$('sample').value),pattern=(a?.failure_patterns||[]).find(p=>p.id===$('pattern').value);const task={run_id:$('run').value,objective:$('objective').value,gradcam:$('want-cam').checked,error_analysis:$('want-errors').checked,feature_activation:$('want-features').checked,concept_activation:$('want-concepts').checked,methods:[...$('extra-methods').querySelectorAll('input:checked')].map(input=>input.value),scope:$('scope').value,target:$('target').value,layer:$('layer').value,max_preview_samples:$('limit').value===''?null:Number($('limit').value)};const context={analysis_id:a?.id||null,run_ids:a?[a.run_id]:[],sample_ids:sample?[sample.id]:[],pattern_ids:pattern?[pattern.id]:[],source_time:X.source_time??null,evidence_refs:[...new Set([...(a?.evidence_refs||[]),...(pattern?.source_refs||[]),...(a?.paired_evidence||[]).flatMap(row=>row.source_refs||[])])],observation:$('observation').value,question:$('question').value};if(pairedSelection){
  if(task.run_id!==a.run_id)throw Error('目标运行已改变。请重新选择对应分析后导出。');
  const r=pairedSelection.row;
  if(r.baseline_run_id)context.run_ids=[...new Set([a.run_id,r.baseline_run_id])];
  context.sample_ids=[];context.pattern_ids=[];
  context.evidence_refs=[...new Set([...(a.evidence_refs||[]),...(r.source_refs||[])])];
  if(r.id)context.paired_evidence_id=r.id;
  if(r.column)context.activation_column=r.column;
}
return diagnosticDraft(S,task,context,$('issue').value,$('cost').value===''?null:Number($('cost').value))}
$('export').onclick=()=>{try{const draft=makeDraft(),url=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download=draft.draft_id+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);$('message').textContent='已导出含诊断来源与用户异议的草稿；尚未收件、生成激活图或执行实验。'}catch(err){$('message').textContent=err.message}};
$('discuss').onclick=()=>{try{const draft=makeDraft();sessionStorage.setItem('research_diagnostic:'+S.project_id,JSON.stringify(draft));location.href='index.html#planning'}catch(err){$('message').textContent='浏览器暂存失败：'+err.message+'。请导出 JSON 后在规划页导入。'}};

selectAnalysis();
}
}
