function feedbackState(record,currentSource){
  const response=record.response,stale=!!response&&response.reviewed_source_time!==currentSource;
  const covered=new Set(stale?[]:(response?.items||[]).map(item=>item.id));
  const pending=(record.draft?.items||[]).map(item=>item.id).filter(id=>!covered.has(id));
  return {reviewed:!!response&&!stale&&!pending.length,stale,pending,source_unknown:currentSource==null,execution_started:false};
}
function replyDraft(record,comment,plan){
  const draft=JSON.parse(JSON.stringify(record.draft));
  draft.items=globalThis.planningFunctions.activeItems(draft.items,plan);
  draft.revision++;
  draft.status='draft';
  draft.execution_requested=false;
  draft.reply_to={draft_revision:record.draft.revision,response_revision:record.response?.revision??null};
  draft.preferences.concern=(draft.preferences.concern||'')+'\n补充意见：'+comment;
  return draft;
}
globalThis.feedbackFunctions={feedbackState,replyDraft};
if(typeof document!=='undefined'&&document.body.dataset.view==='overview'){
const D=JSON.parse(document.getElementById('snapshot-data').textContent),S=D.summary,records=D.feedback||[],esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),label={adopt:'建议采纳',revise:'建议修订',reject:'建议拒绝',defer:'建议暂缓'};
const cancelled=new Set((D.plan||[]).filter(p=>p.status==='cancelled').map(p=>p.id));
const section=document.createElement('section');section.id='review-feedback';
section.innerHTML='<h2>规划审阅与人机往返</h2><p>查看原始意见、Agent回应和下一步。建议采纳不代表已启动；运行状态只读取登记的实验记录。</p>'+records.map((record,n)=>{const d=record.draft,r=record.response,state=feedbackState(record,S.source_time);
const retired=new Set(d.items.filter(p=>cancelled.has(p.id)||p.status==='cancelled').map(p=>p.id));
const pending=state.pending.filter(id=>!retired.has(id));
return `<article class="card"><h3>${esc(d.draft_id)} · 草稿修订 ${esc(d.revision)}</h3><p>状态：${state.reviewed?'已收到审阅意见':state.stale?'快照变化，待重评':r?'部分已审':'已收件，待审阅'}${pending.length?' · 待审候选 '+pending.map(esc).join('、'):''} · 收件时间 ${esc(record.received_at)}</p>${retired.size?`<p class="muted">已取消 ${[...retired].map(esc).join('、')}，保留原始讨论，不再带入修订草稿。</p>`:''}<details><summary>查看原始意见与候选设计</summary><p>${esc(d.preferences.concern||'未填写关注点')}</p>${d.items.map(p=>`<p><b>${esc(p.id)}${retired.has(p.id)?'（已取消）':''}</b> ${esc(p.action)}<br>假设：${esc(p.hypothesis)}；对照：${esc(p.control)}；否定条件：${esc(p.falsification)}</p>${p.evidence_context?`<pre style="white-space:pre-wrap">${esc(globalThis.planningFunctions.evidenceText(p.evidence_context))}</pre>`:''}`).join('')}</details>${r?`<p>审阅者 ${esc(r.reviewer)} · 意见修订 ${esc(r.revision)} · 复核 ${esc(r.reassessment)}</p>${state.stale?'<p class="warn">当前源快照已改变，以下意见需重评。</p>':''}${state.source_unknown?'<p class="warn">来源采样未知，不能据此认定为最新意见。</p>':''}${r.items.map(p=>`<div class="plan-item"><b>${esc(p.id)} · ${esc(label[p.recommendation]||p.recommendation)}</b><p>理由：${esc(p.reason)}</p><p>${retired.has(p.id)?'原建议（已取消）：':'下一步：'}${esc(p.next_action)}</p><p>证据：${p.evidence_refs.map(esc).join('；')||'未引用'}</p><p>关联运行：${p.run_ids.map(id=>{const run=S.runs.find(x=>x.id===id);return `<a href="experiments.html?run=${encodeURIComponent(id)}#details">${esc(id)}</a>（${esc(run?.status||'当前摘要未收录')}）`}).join('；')||'尚未关联'}</p></div>`).join('')}`:'<p>没有审阅回执；不能把等待审阅解释为已获同意。</p>'}<label>继续讨论／补充要求<textarea data-reply="${n}" placeholder="例如：接受先做尺度诊断，但希望同时检查小目标漏报；请重估成本。"></textarea></label><button data-export-reply="${n}">导出修订草稿</button><p data-reply-status="${n}" role="status"></p></article>`}).join('')+(records.length?'':'<p>暂无收件记录。先在“共同规划下一步”中导出，再由receive实际收件。</p>');
document.getElementById('planning')?.after(section);
const link=document.createElement('a');link.href='#review-feedback';link.textContent='规划审阅回执';document.querySelector('nav').append(link);
section.querySelectorAll('[data-export-reply]').forEach(button=>button.onclick=()=>{const n=Number(button.dataset.exportReply),record=records[n],comment=section.querySelector(`[data-reply="${n}"]`).value.trim(),status=section.querySelector(`[data-reply-status="${n}"]`);if(!comment){status.textContent='请先写下补充意见。';return}const draft=replyDraft(record,comment,D.plan),skipped=record.draft.items.length-draft.items.length;const blob=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=blob;a.download=draft.draft_id+'_r'+draft.revision+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(blob),1000);status.textContent=(skipped?'已排除 '+skipped+' 条已取消计划。':'')+'已导出修订草稿，保留原来源。可先导入规划工作区编辑，再交Agent收件；尚未执行。'});
}
