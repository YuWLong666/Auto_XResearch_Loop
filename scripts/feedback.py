"""Planning proposals and review receipts, without execution or authorization."""
import math
import re
from report_store import contained, read_record

TEXT_FIELDS=('action','hypothesis','prediction','control','acceptance','falsification')

def valid_id(value):
    return isinstance(value,str) and re.fullmatch(r'[a-z0-9_]{1,80}',value) is not None

def valid_number(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0

def validate_evidence_context(c):
    """Discussion references, not verified evidence or permission to execute."""
    if not isinstance(c,dict):raise ValueError('Invalid diagnostic evidence context')
    for key in ('analysis_id','source_time','paired_evidence_id','lab_probe_id','activation_column'):
        if c.get(key) is not None and (not isinstance(c[key],str) or not c[key].strip()):raise ValueError('Invalid context '+key)
    for key in ('run_ids','sample_ids','pattern_ids','evidence_refs'):
        values=c.get(key,[])
        if not isinstance(values,list) or any(not isinstance(x,str) or not x.strip() for x in values):raise ValueError('Invalid context '+key)
        if len(values)!=len(set(values)):raise ValueError('Duplicate context '+key)
    for key in ('observation','question'):
        if not isinstance(c.get(key,''),str):raise ValueError('Invalid context '+key)
    return c

def validate_draft(d,project):
    if not isinstance(d,dict) or d.get('schema_version')!=1 or d.get('project_id')!=project or d.get('status')!='draft' or d.get('execution_requested') is not False:
        raise ValueError('Only matching project draft proposals are received; this does not execute')
    if not valid_id(d.get('draft_id')) or type(d.get('revision')) is not int or d['revision']<1:
        raise ValueError('Invalid draft identity/revision')
    prefs=d.get('preferences')
    if not isinstance(prefs,dict) or not isinstance(prefs.get('focus'),str) or not isinstance(d.get('items'),list):
        raise ValueError('Invalid draft preferences/items')
    budget=prefs.get('what_if_gpu_hours')
    if budget is not None and not valid_number(budget):raise ValueError('Invalid what-if budget')
    seen=set()
    for p in d['items']:
        if not isinstance(p,dict) or not valid_id(p.get('id')) or p['id'] in seen:raise ValueError('Invalid/duplicate candidate id')
        seen.add(p['id'])
        if 'evidence_context' in p:validate_evidence_context(p['evidence_context'])
        if type(p.get('selected')) is not bool or any(not isinstance(p.get(k),list) or any(not valid_id(x) for x in p[k]) for k in ('issue_ids','dependencies')):
            raise ValueError('Invalid candidate associations/selection')
        if any(not isinstance(p.get(k),str) for k in TEXT_FIELDS):raise ValueError('Missing candidate design text')
        if p.get('gpu_hours') is not None and not valid_number(p['gpu_hours']):raise ValueError('Invalid candidate cost')
    return d

def cycle_path(items):
    graph={p['id']:p.get('dependencies',[]) for p in items};active=[];done=set()
    def visit(node):
        if node in active:return active[active.index(node):]+[node]
        if node in done or node not in graph:return []
        active.append(node)
        for dep in graph[node]:
            cycle=visit(dep)
            if cycle:return cycle
        active.pop();done.add(node);return []
    for node in graph:
        found=visit(node)
        if found:return found
    return []

def collect(root,project_id=None):
    records=[]
    for path in sorted(contained(root,'Summary_Plan/Feedback').glob('*.json')):
        r=read_record(contained(root,path.relative_to(root)))
        if not isinstance(r,dict) or 'draft' not in r:continue
        if project_id is None:project_id=read_record(contained(root,'Summary_Plan/summary.json'))['project_id']
        draft=validate_draft(r['draft'],project_id)
        if draft['draft_id']!=path.stem:raise ValueError('Feedback draft ID differs from filename: '+str(path))
        if r.get('response') is not None:
            # Historical run references can disappear from later summaries.
            _check_response(r['response'],draft,project_id)
        records.append(r)
    return records

def validate_response(r,receipt,summary):
    draft=validate_draft(receipt['draft'],summary['project_id'])
    _check_response(r,draft,summary['project_id'])
    if r['reviewed_source_time']!=summary.get('source_time'):
        raise ValueError('Review must address the current source snapshot')
    runs={p['id'] for p in summary.get('runs',[])}
    for p in r['items']:
        if not set(p['run_ids'])<=runs:raise ValueError('Response references unknown run')
    return r

def _has_preferences(draft):
    prefs=draft['preferences']
    return (any(isinstance(prefs.get(key),str) and prefs[key].strip() for key in ('focus','concern'))
            or valid_number(prefs.get('what_if_gpu_hours')))

def _check_response(r,draft,project_id):
    if (not isinstance(r,dict) or r.get('schema_version')!=1 or r.get('project_id')!=project_id
            or r.get('draft_id')!=draft['draft_id'] or type(r.get('draft_revision')) is not int
            or r.get('draft_revision')!=draft['revision']):
        raise ValueError('Response project/draft revision mismatch')
    if type(r.get('revision')) is not int or r['revision']<1 or r.get('execution_requested') is not False:
        raise ValueError('Response revision/intent invalid')
    if not isinstance(r.get('reviewer'),str) or not r['reviewer'].strip():raise ValueError('Actual reviewer label required')
    if 'reviewed_source_time' not in r:
        raise ValueError('Review must address the current source snapshot')
    if not isinstance(r.get('reassessment'),str) or not r['reassessment'].strip():raise ValueError('Evidence reassessment required')
    rows=r.get('items');ids={p['id'] for p in draft['items']};seen=set()
    if not isinstance(rows,list) or (not rows and (ids or not _has_preferences(draft))):
        raise ValueError('Response needs per-candidate dispositions or a preference-only draft')
    for p in rows:
        if not isinstance(p,dict) or not valid_id(p.get('id')) or p['id'] not in ids or p['id'] in seen:raise ValueError('Unknown/duplicate response candidate')
        seen.add(p['id'])
        if p.get('recommendation') not in ('adopt','revise','reject','defer'):raise ValueError('Invalid recommendation')
        if any(not isinstance(p.get(k),str) or not p[k].strip() for k in ('reason','next_action')):raise ValueError('Reason and next action required')
        for k in ('evidence_refs','run_ids'):
            if not isinstance(p.get(k),list) or any(not isinstance(x,str) or not x.strip() for x in p[k]):raise ValueError('Invalid response references')
        if p['recommendation']=='adopt' and not p['evidence_refs']:raise ValueError('Adoption recommendation requires evidence')

def pending_ids(record,source_time):
    """A response revision covers only its explicit items at the reviewed snapshot."""
    response=record.get('response') or {}
    covered={p['id'] for p in response.get('items',[])} if response.get('reviewed_source_time')==source_time else set()
    return [item['id'] for item in record['draft']['items'] if item['id'] not in covered]

def pending_review(record,source_time):
    draft=record['draft']
    if draft['items']:return bool(pending_ids(record,source_time))
    response=record.get('response')
    return _has_preferences(draft) and (not response or response.get('reviewed_source_time')!=source_time)

def describe(records,source_time):
    lines=['# 用户规划与审阅回执','','建议采纳不等于已经登记或执行。真实运行状态以原始账本为准。','']
    for record in records:
        d=record['draft'];r=record.get('response')
        pending=pending_ids(record,source_time)
        needs_review=bool(pending) if d['items'] else pending_review(record,source_time)
        status='待审阅' if needs_review else record['status']
        prefs=d['preferences']
        lines += [f"## {d['draft_id']} · 草稿修订 {d['revision']}",'',f"状态：{status}；收件：{record['received_at']}；偏好：{prefs['focus']}；原意见：{prefs.get('concern','')}。",'']
        if prefs.get('what_if_gpu_hours') is not None:
            lines += [f"预演预算 {prefs['what_if_gpu_hours']} GPU 小时，不改变实际授权。",'']
        if pending:lines += ['待审候选：'+', '.join(pending)+'。','']
        elif needs_review:lines += ['待整体回应用户偏好。','']
        for item in d['items']:
            c=item.get('evidence_context')
            if c is not None:
                lines += [f"- {item['id']} 讨论来源（待核验）：分析 {c.get('analysis_id') or '未指定'}；run {', '.join(c.get('run_ids',[])) or '无'}；样本 {', '.join(c.get('sample_ids',[])) or '无'}；模式 {', '.join(c.get('pattern_ids',[])) or '无'}；配对证据 {c.get('paired_evidence_id') or '无'}；实验探针 {c.get('lab_probe_id') or '无'}；激活列 {c.get('activation_column') or '无'}；诊断采样 {c.get('source_time') or '未知'}。",f"  用户观察：{c.get('observation','')}；疑问/异议：{c.get('question','')}。"]
        if not r:lines+=['等待实际审阅；没有执行回执。',''];continue
        stale=r.get('reviewed_source_time')!=source_time
        assessment='来源已变化，需重评' if stale else ('采样标识匹配，仍需核对证据完整性' if source_time else '来源采样未知，需核对时效')
        lines += [f"审阅者：{r['reviewer']}；意见修订 {r['revision']}；证据复核：{r['reassessment']}。",'',f"相对当前摘要：{assessment}。",'']
        for p in r['items']:
            lines += [f"- {p['id']}：{p['recommendation']}；理由：{p['reason']}；下一步：{p['next_action']}；已知run：{', '.join(p['run_ids']) or '无'}。"]
    if not records:lines+=['尚未收到规划草稿。']
    return '\n'.join(lines)+'\n'
