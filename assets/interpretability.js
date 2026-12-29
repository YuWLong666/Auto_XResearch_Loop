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
const labActions=new Map([
  ['investigate_harm','优先排查关键组损害'],['reconcile','核对回执'],
  ['add_control','补充对照'],['extend_coverage','补齐覆盖'],
  ['revise','修改方案'],['discriminate','区分竞争解释'],
  ['replicate','独立复验'],['resolve_input','补齐输入']
]);
const labMethods=new Map([
  ['gradcam','visualization'],['hirescam','visualization'],['rollout','visualization'],
  ['integrated_gradients','visualization'],['saliency_sanity','visualization'],
  ['permutation','feature'],['deletion','feature'],['channel_ablation','neuron'],
  ['activation_atlas','activation'],['activation_patch','activation'],['linear_probe','activation'],
  ['cka','matrix'],['low_rank','matrix'],['loss_conflict','optimization'],
  ['checkpoint_drift','weights'],['rule_slice','rule']
]);
function renderLabReview(a){
  const panel=$('probes'),meta=a?.lab_review;
  // Lab records describe a study and have no classification table or sample previews.
  $('stats').hidden=!!meta;
  $('sample').closest('section').hidden=!!meta;
  $('pattern').parentElement.hidden=!!meta;
  if(!meta)return;
  const ident=meta.identity;
  panel.replaceChildren();
  const add=(parent,tag,text)=>{
    const node=document.createElement(tag);
    node.textContent=text;
    parent.append(node);
    return node;
  };
  const heading=document.createElement('div');
  heading.className='xai-pair-card';
  panel.append(heading);
  add(heading,'h3','解释实验审阅 · '+ident.study+(a.is_example?' · 模拟示例':''));
  add(heading,'p','运行 '+a.run_id+' · 协议 '+ident.protocol+' · 模型 '+ident.model+
      ' · 目标 '+ident.target+' · '+ident.scope+' · 独立单位 '+ident.unit+' · 种子 '+ident.seed);
  add(heading,'p','未覆盖目标　'+(meta.uncovered.join('、')||'无')+
      '　　未回收方法　'+(meta.outstanding.join('、')||'无'));
  add(heading,'p','选择一项带入草稿。再次点击可撤回建议。所有结果仍需审阅，不会自动采纳或派发。').className='muted';
  const entries=a.probes.filter(p=>p.kind==='lab_review');
  for(const p of entries){
    const card=document.createElement('article');
    card.className='card xai-pair-card';
    panel.append(card);
    if(p.action==='investigate_harm')card.style.borderLeft='4px solid #af4026';
    const action=labActions.get(p.action)||'待复核';
    add(card,'h4',p.method+' · '+action+' ('+p.action+')');
    add(card,'p','状态 '+p.status+'　'+p.summary);
    for(const [label,detail] of [['判断依据',p.reason],['下一项实验',p.next_experiment],
          ['对照',p.control],['限制',p.limitation],['来源',p.source_refs.join('、')]]){
      add(card,'p',label+'　'+detail);
    }
    const button=add(card,'button','带入审阅草稿');
    button.type='button';
    button.dataset.labProbe=p.id;
    button.setAttribute('aria-pressed','false');
    button.setAttribute('aria-label',p.method+' · 带入审阅草稿');
    button.onclick=()=>{
      if(analysis()!==a)return;
      const undo=labSelection?.probe===p;
      clearSuggestion();
      if(undo)return;
      labSelection={analysis:a,probe:p,button};
      button.setAttribute('aria-pressed','true');
      button.textContent='已带入 · 点击撤回';
      button.setAttribute('aria-label',p.method+' · 撤回建议');
      $('run').value=a.run_id;
      suggestBoth();
      appendSuggestion('observation',a.id+' · '+p.method+' · '+p.summary+' · '+action+' · '+p.reason);
      appendSuggestion('question',p.next_experiment+' 对照　'+p.control+' 限制　'+p.limitation);
      appendSuggestion('scope',ident.study+' · '+ident.scope+' · '+ident.unit);
      appendSuggestion('target',p.target);
      suggestMethods([labMethods.get(p.method)]);
      $('question').focus();
    };
  }
}
let pairedSelection=null,labSelection=null;
const autoFields=new Map(),autoChecks=new Set();
let objectiveBefore=null,objectiveEdited=false;
$('objective').onchange=()=>{objectiveEdited=true;objectiveBefore=null};
function suggestBoth(){
  if(objectiveEdited)return;
  objectiveBefore=$('objective').value;
  $('objective').value='both';
}
function appendSuggestion(id,value){
  const dest=$(id),before=dest.value;
  const added=String(value??'').replace(/[\r\n]+/g,' ').trim();
  if(!added||before.split('\n').includes(added))return;
  dest.value=[before,added].filter(Boolean).join('\n');
  autoFields.set(id,{before,output:dest.value,added});
}
function suggestMethods(methods){
  for(const cb of $('extra-methods').querySelectorAll('input')){
    if(!methods.includes(cb.value)||cb.disabled||cb.checked)continue;
    autoChecks.add(cb);
    cb.checked=true;
    cb.onchange=()=>autoChecks.delete(cb);
  }
}
function clearSuggestion(){
  for(const [id,v] of autoFields){
    const field=$(id);
    if(field.value===v.output)field.value=v.before;
    else if(field.value.startsWith(v.output)){
      const extra=field.value.slice(v.output.length);
      field.value=v.before+(v.before?extra:extra.replace(/^\n/,''));
    }else{
      const lines=field.value.split('\n'),idx=lines.indexOf(v.added);
      if(idx>=0){lines.splice(idx,1);field.value=lines.join('\n')}
    }
  }
  autoFields.clear();
  for(const cb of autoChecks)cb.checked=false;
  autoChecks.clear();
  pairedSelection=null;
  if(objectiveBefore!=null)$('objective').value=objectiveBefore;
  objectiveBefore=null;
  if(labSelection){
    const {button,probe}=labSelection;
    button.setAttribute('aria-pressed','false');
    button.setAttribute('aria-label',probe.method+' · 带入审阅草稿');
    button.textContent='带入审阅草稿';
    labSelection=null;
  }
  $('message').textContent='';
}
function inspectEvidence(a){
  clearSuggestion();
  globalThis.renderXaiPanel?.($('inspector'),a,D.xai_triage?.find(x=>x.analysis_id===a?.id),'zh',choice=>{
    if(analysis()!==a)return;
    clearSuggestion();
    pairedSelection=choice;
    const row=choice.row;
    $('run').value=a.run_id;
    suggestBoth();
    appendSuggestion('observation',a.id+' · '+(row.id||row.column)+' · '+choice.observation);
    appendSuggestion('question',choice.question);
    appendSuggestion('scope',row.population||a.population||a.split_role);
    if(choice.axis==='activation')appendSuggestion('target',row.column);
    const methods=choice.axis==='activation'?['activation','feature']:['rule','causal'];
    suggestMethods(methods);
    $('question').focus();
  });
}
function selectAnalysis(){const a=analysis();inspectEvidence(a);showProbes(a);renderLabReview(a);showPaired(a);if(a&&S.runs.some(r=>r.id===a.run_id))$('run').value=a.run_id;if(!a){$('stats').innerHTML='<p class="xai-missing">尚未开展按需分析。不会为每次实验自动生成热图。</p>';$('class').innerHTML='<option value="all">全部</option>';filter();return}const m=confusionMetrics(a.counts),c=a.counts;$('stats').innerHTML=`<p>状态 ${e(a.status)} · 口径 ${e(a.level)} · 正类 ${e(a.positive_label)} · 集合 ${e(a.population)} · ${e(a.split_role)}</p><div class="cards">${[['Precision','precision'],['Recall','recall'],['FPR','fpr'],['FNR','fnr'],['F1','f1'],['Accuracy','accuracy']].map(([label,key])=>`<div class="card">${label}<br><b>${pct(m[key])}</b></div>`).join('')}</div><p>TP ${c?.tp??'缺失'} · FP ${c?.fp??'缺失'} · FN ${c?.fn??'缺失'} · TN ${c?.tn??'缺失'}</p><p>阈值 ${e(a.threshold?.value??'未定')}，选择集合 ${e(a.threshold?.selected_on||'未定')}，规则 ${e(a.threshold?.rule||'未定')}</p><p>图集选样：${e(a.selection_rule||'未注明')}。图集 ${(a.samples||[]).length} 项，不是统计分母。</p><p>CAM状态 ${e(a.cam?.status)}：${e(a.cam?.reason||'')}</p>`;$('class').innerHTML='<option value="all">全部</option>'+[...new Set((a.samples||[]).map(s=>s.class_name))].map(c=>`<option value="${e(c)}">${e(c)}</option>`).join('');filter()}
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
if(labSelection){
  const p=labSelection.probe;
  if(a!==labSelection.analysis||task.run_id!==a.run_id||!a.probes.includes(p))
    throw Error('运行或证据已变化，请重新选择审阅探针。');
  context.lab_probe_id=p.id;
  context.sample_ids=[];context.pattern_ids=[];
  context.evidence_refs=[...new Set(p.source_refs)];
}
const draft=diagnosticDraft(S,task,context,$('issue').value,$('cost').value===''?null:Number($('cost').value));
if(labSelection){
  const p=labSelection.probe;
  draft.items[0].control=p.control;
  draft.items[0].action+=' 待审建议（'+p.method+'）　'+p.next_experiment;
}
return draft;
}
$('export').onclick=()=>{try{const draft=makeDraft(),url=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download=draft.draft_id+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);$('message').textContent='已导出含诊断来源与用户异议的草稿；尚未收件、生成激活图或执行实验。'}catch(err){$('message').textContent=err.message}};
$('discuss').onclick=()=>{try{const draft=makeDraft();sessionStorage.setItem('research_diagnostic:'+S.project_id,JSON.stringify(draft));location.href='index.html#planning'}catch(err){$('message').textContent='浏览器暂存失败：'+err.message+'。请导出 JSON 后在规划页导入。'}};

selectAnalysis();
}
}
