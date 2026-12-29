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
