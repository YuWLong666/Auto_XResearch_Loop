"""Literature-to-decision records. No model calls, web searches, or experiment dispatch."""
import re
from datetime import date
from feedback import valid_id, cycle_path
from onboarding import read_json
from report_store import contained, read_record
from storage import _within

ACTIONS=('search','reuse','defer','not_needed')

def _default_xai_role():
    return dict(id='xai_director', layer='L1', enabled=True,
                purpose='按实验结果检索和适配解释方法，设计区分实验，复盘并修订项目内诊断策略',
                model=None, effort=None)


def xai_role(root):
    """Resolve the role from the project's registry, including pre-role 4.0 projects."""
    profile_path = _within(root, 'configs/research_system.json')
    profile = read_json(profile_path) if profile_path.is_file() else {}
    if not isinstance(profile, dict) or not isinstance(profile.get('agents', {}), dict):
        raise ValueError('Project agent settings must be an object')
    agents = profile.get('agents', {})
    config_ref = agents.get('literature_config') or 'configs/literature.json'
    config_path = _within(root, config_ref)
    if config_path.is_file():
        config = read_json(config_path)
    elif config_ref != 'configs/literature.json':
        raise ValueError('Project role configuration file is missing')
    else:
        config = {}
    if not isinstance(config, dict) or not isinstance(config.get('roles', []), list):
        raise ValueError('Literature role registry must contain a list of roles')
    role = _default_xai_role()
    # A dedicated binding wins over the host's per-role model preference.
    models = agents.get('models', {})
    if isinstance(models, dict) and isinstance(models.get(role['id']), str):
        role['model'] = models[role['id']]
    matches = [r for r in config.get('roles', [])
               if isinstance(r, dict) and r.get('id') == role['id']]
    if len(matches) > 1:
        raise ValueError('Duplicate xai_director configuration')
    if matches:
        for key in ('model', 'effort', 'purpose', 'enabled'):
            if key in matches[0] and (key != 'model' or matches[0][key] is not None):
                role[key] = matches[0][key]
    if not isinstance(role['enabled'], bool) or not isinstance(config.get('enabled', True), bool):
        raise ValueError('Role and literature enabled settings must be booleans')
    if any(role[key] is not None and not isinstance(role[key], str) for key in ('model', 'effort')):
        raise ValueError('xai_director model and effort must be names or null')
    role['literature_enabled'] = config.get('enabled', True)
    return role

def empty(project_id):
    return dict(schema_version=1,project_id=project_id,papers=[],requests=[],uses=[])

def policy():
    return dict(schema_version=1,enabled=True,scheduling='event_driven',background_service=False,
        config_status='not_connected',max_search_calls=None,max_full_reads=None,max_model_calls=None,
        venue_allowlist=[],recent_window_months=None,budget_ref=None,
        roles=[dict(id='search_router',layer='cross_layer',purpose='决定是否检索、问题、范围、方法、预算和停止条件',model=None,effort=None),
               dict(id='knowledge_director',layer='L1',purpose='综合已有实验与文献，凝练贡献并向director提交取舍',model=None,effort=None),
               _default_xai_role(),
               dict(id='literature_searcher',layer='L2',purpose='多源检索、版本去重、元数据和公开代码核验',model=None,effort=None),
               dict(id='evidence_synthesizer',layer='L2',purpose='按需精读、分析适用条件与重叠差异、提出区分实验',model=None,effort=None)])

def request(ident,question,source_time,issue_ids=None,plan_ids=None,run_ids=None):
    return dict(id=ident,question=question,trigger='user_or_project_event',source_time=source_time,
        issue_ids=issue_ids or [],plan_ids=plan_ids or [],run_ids=run_ids or [],
        router=dict(action=None,actor=None,receipt_ref=None,reason='',revisit_when='',cutoff_date=None,start_date=None,
                    questions=[],query_plan=[],venue_policy='',stop_rule='',budget_ref=None,cache_paper_ids=[],cache_request_ids=[]),
        search=dict(status='not_requested',query_log=[],limitations=[],stop_reason=''),paper_ids=[],
        synthesis=dict(status='pending',actor=None,receipt_ref=None,summary='',relations=[],recommendations=[]))

def load(root,project_id):
    path=contained(root,'Summary_Plan/Literature/literature.json')
    record=read_record(path) if path.exists() else empty(project_id)
    if not isinstance(record,dict) or record.get('project_id')!=project_id:
        raise ValueError('Literature project mismatch')
    return record

def _text(value):
    return isinstance(value,str) and bool(value.strip())

def _strings(values):
    return isinstance(values,list) and all(_text(v) for v in values)

def doi_key(value):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',str(value or '').strip(),flags=re.I).lower()

def arxiv_key(value):
    return re.sub(r'v\d+$','',re.sub(r'^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)','',str(value or '').strip(),flags=re.I).removesuffix('.pdf'))

def valid_date(value):
    try:date.fromisoformat(value);return True
    except (ValueError,TypeError):return False

def validate(doc,summary,issues,plans):
    errors=[];warnings=[]
    if not isinstance(doc,dict):return dict(errors=['literature must be an object'],warnings=warnings)
    if doc.get('schema_version')!=1 or doc.get('project_id')!=summary['project_id']:errors.append('literature project/schema mismatch')
    arrays={k:doc.get(k) for k in ('papers','requests','uses')}
    if any(not isinstance(v,list) or any(not isinstance(x,dict) for x in v) for v in arrays.values()):return dict(errors=errors+['literature collections must be object lists'],warnings=warnings)
    indexes={}
    for name,rows in arrays.items():
        ids=[p.get('id') for p in rows]
        if any(not valid_id(x) for x in ids) or len(set(ids))!=len(ids):errors.append('invalid/duplicate '+name+' id')
        indexes[name]={p['id']:p for p in rows if valid_id(p.get('id'))}
    papers=indexes['papers'];requests=indexes['requests']
    known=dict(issue_ids={x['id'] for x in issues},plan_ids={x['id'] for x in plans},run_ids={x['id'] for x in summary.get('runs',[])})
    def refs(row,key,allowed,label):
        values=row.get(key,[])
        if not _strings(values):errors.append(label+' invalid '+key);return set()
        if not set(values)<=set(allowed):errors.append(label+' unknown '+key)
        return set(values)
    seen_doi={};seen_arxiv={}
    for p in doc['papers']:
        label=str(p.get('id'))
        if not _text(p.get('title')) or not _text(p.get('source_url')):errors.append(label+' missing title/source')
        if p.get('read_level') not in ('metadata','abstract','sections','full_text'):errors.append(label+' invalid read level')
        if p.get('publication_status') not in ('unknown','preprint','accepted','published','withdrawn'):errors.append(label+' invalid publication status')
        if p.get('publication_status') in ('accepted','published') and (not _text(p.get('venue')) or not _text(p.get('publication_ref'))):errors.append(label+' accepted/published requires venue evidence')
        if not _strings(p.get('read_refs',[])) or (p.get('read_level') in ('sections','full_text') and not p.get('read_refs')):
            errors.append(label+' detailed reading requires source locations')
        for field in ('first_published','updated_at','checked_at'):
            if p.get(field) is not None and not valid_date(p[field]):errors.append(label+' invalid date '+field)
        for field,normalizer,seen in [('doi',doi_key,seen_doi),('arxiv_id',arxiv_key,seen_arxiv)]:
            key=normalizer(p.get(field))
            if key:
                if key in seen:errors.append(label+' duplicate '+field+' with '+seen[key]+'; reconcile versions')
                seen[key]=label
    dependencies=[]
    for q in doc['requests']:
        label=str(q.get('id'));route=q.get('router',{});search=q.get('search',{});syn=q.get('synthesis',{})
        if not all(isinstance(x,dict) for x in (route,search,syn)):errors.append(label+' router/search/synthesis must be objects');continue
        if not _text(q.get('question')):errors.append(label+' missing research question')
        if any(not isinstance(obj.get(key,[]),list) for obj,key in (
                (route,'query_plan'),(search,'query_log'),(syn,'relations'),(syn,'recommendations'))):
            errors.append(label+' query and synthesis records must be lists');continue
        for k,v in known.items():refs(q,k,v,label)
        linked=refs(q,'paper_ids',papers,label)
        supported=refs(route,'cache_paper_ids',papers,label)
        cached=refs(route,'cache_request_ids',requests,label)
        dependencies.append(dict(id=label,dependencies=sorted(cached)))
        for ident in sorted(cached.intersection(requests)):
            previous=requests[ident]
            sources=[previous.get('search'),previous.get('synthesis')]
            if not any(isinstance(item,dict) and item.get('status') in ('completed','partial') for item in sources):
                errors.append(label+' cached request has no query or synthesis evidence: '+ident)
            elif _strings(previous.get('paper_ids')):
                supported.update(previous['paper_ids'])
        action=route.get('action')
        if action is not None and action not in ACTIONS:errors.append(label+' invalid router decision')
        if action is None:warnings.append(label+' awaiting actual search_router decision')
        else:
            if any(not _text(route.get(k)) for k in ('actor','receipt_ref','reason','revisit_when')):errors.append(label+' router decision needs actor/receipt/reason/revisit')
        if action=='search':
            if not route.get('questions') or not route.get('query_plan') or not route.get('stop_rule') or not route.get('budget_ref') or not route.get('venue_policy'):errors.append(label+' search decision missing question/plan/stop/budget/venue policy')
            if not valid_date(route.get('cutoff_date')):errors.append(label+' search cutoff missing/invalid')
            if route.get('start_date') is not None and (not valid_date(route['start_date']) or valid_date(route.get('cutoff_date')) and route['start_date']>route['cutoff_date']):errors.append(label+' invalid search date range')
            for row in route.get('query_plan',[]):
                if not isinstance(row,dict) or not row.get('source') or not row.get('query') or not row.get('intent'):errors.append(label+' invalid planned query')
        if action=='reuse':
            if not supported and not cached:errors.append(label+' reuse requires traceable cache')
            if label in cached:errors.append(label+' cannot reuse itself')
        status=search.get('status')
        if status not in ('not_requested','planned','running','completed','partial','failed'):errors.append(label+' invalid search status')
        if status in ('running','completed','partial','failed') and action!='search':errors.append(label+' executed search lacks search decision')
        for log in search.get('query_log',[]):
            if not isinstance(log,dict) or not all(_text(log.get(k)) for k in ('source','query','searched_at','receipt_ref')) or type(log.get('returned_count')) is not int or log['returned_count']<0:errors.append(label+' invalid query receipt');continue
            hits=refs(log,'paper_ids',papers,label)
            if len(hits)>log['returned_count']:errors.append(label+' linked papers exceed returned_count')
            if action=='search':supported.update(hits)
        if status in ('completed','partial'):
            if not search.get('query_log') or not search.get('stop_reason'):errors.append(label+' search completion needs query receipts/stop reason')
            if status=='partial' and not search.get('limitations'):errors.append(label+' partial search needs limitation')
        if syn.get('status') not in ('pending','partial','completed'):errors.append(label+' invalid synthesis status')
        if syn.get('status') in ('partial','completed'):
            if action not in ('search','reuse'):errors.append(label+' synthesis lacks retrieval/reuse decision')
            if any(not _text(syn.get(k)) for k in ('actor','receipt_ref','summary')):errors.append(label+' synthesis needs actual receipt and summary')
            if action=='search' and status not in ('completed','partial'):errors.append(label+' synthesis precedes query evidence')
            if linked-supported:errors.append(label+' synthesis papers missing from query receipts or cache: '+', '.join(sorted(linked-supported)))
        for rel in syn.get('relations',[]):
            if not isinstance(rel,dict):errors.append(label+' relation must be an object');continue
            paper=papers.get(rel.get('paper_id')) if valid_id(rel.get('paper_id')) else None
            if not paper:errors.append(label+' relation unknown paper');continue
            if rel.get('paper_id') not in linked:errors.append(label+' relation paper not linked to request')
            if rel.get('relation') not in ('overlap','complementary','extension','contradiction','unclear'):errors.append(label+' invalid relation')
            if any(not _text(rel.get(k)) for k in ('our_claim','shared','difference','applicability','test_needed','source_ref')):errors.append(label+' relation lacks claim/evidence/difference/test')
            if rel.get('support') not in ('tentative','grounded'):errors.append(label+' invalid relation support')
            if rel.get('support')=='grounded' and paper.get('read_level') not in ('sections','full_text'):errors.append(label+' grounded relation cannot rest on abstract/metadata alone')
        rec_ids=[]
        for rec in syn.get('recommendations',[]):
            if not isinstance(rec,dict):errors.append(label+' recommendation must be an object');continue
            if valid_id(rec.get('id')):rec_ids.append(rec['id'])
            if not valid_id(rec.get('id')) or rec.get('action') not in ('borrow','adapt','test','differentiate','keep','retire'):errors.append(label+' invalid recommendation')
            if any(not rec.get(k) for k in ('rationale','experiment','scope_impact')):errors.append(label+' recommendation needs rationale/experiment/scope')
            mentioned=refs(rec,'paper_ids',papers,label)
            if mentioned-linked:errors.append(label+' recommendation paper not linked to request')
            if not _strings(rec.get('evidence_refs',[])) or (not mentioned and not rec.get('evidence_refs')):errors.append(label+' recommendation lacks evidence')
        if len(rec_ids)!=len(set(rec_ids)):errors.append(label+' duplicate recommendation id')
        if q.get('source_time')!=summary.get('source_time'):warnings.append(label+' experiment snapshot changed; reassess decision relevance')
    cycle=cycle_path(dependencies)
    if cycle:errors.append('literature cache dependency cycle: '+' -> '.join(cycle))
    for use in doc['uses']:
        label=str(use.get('id'));q=requests.get(use.get('request_id')) if valid_id(use.get('request_id')) else None
        if not q:errors.append(label+' decision references unknown request');continue
        if not isinstance(q.get('synthesis'),dict) or not isinstance(q['synthesis'].get('recommendations',[]),list):
            errors.append(label+' decision uses malformed synthesis');continue
        if q.get('synthesis',{}).get('status') not in ('completed','partial'):errors.append(label+' decision lacks a synthesis')
        if use.get('choice') not in ('adopt','adapt','defer','reject'):errors.append(label+' invalid decision choice')
        if any(not use.get(k) for k in ('actor','receipt_ref','reason','decision_ref','scope_review')):errors.append(label+' decision needs receipt/rationale/scope review')
        recs={r['id'] for r in q.get('synthesis',{}).get('recommendations',[]) if isinstance(r,dict) and valid_id(r.get('id'))}
        refs(use,'recommendation_ids',recs,label)
        if not use.get('recommendation_ids'):errors.append(label+' decision needs linked recommendation')
        for k in ('plan_ids','run_ids'):refs(use,k,known[k],label)
        if use.get('choice') in ('adopt','adapt') and not use.get('plan_ids'):errors.append(label+' adoption needs an existing plan link')
    return dict(errors=errors,warnings=warnings)

def describe(doc,report,is_example=False):
    lines=['# 文献证据与研究决策','']
    if is_example:lines+=['**虚构演示，不是实际检索或独立Agent审阅。**','']
    lines+=['检索不到不等于不存在；已有相关工作不等于本方向无价值。实测、本次核读和研究假设分别记录。','']
    lines+=['- '+x for x in report['warnings']]
    if not doc['requests']:lines+=['尚未提出检索任务；专门router按事件决定检索、复用、暂缓或无需检索。','']
    for q in doc['requests']:
        r=q['router'];s=q['synthesis'];lines += [f"## {q['id']} · {q['question']}",'',f"检索决策：{r.get('action') or '待专门Agent决定'}；理由：{r.get('reason') or '未提供'}。",'',f"重访条件：{r.get('revisit_when') or '待定'}；搜索状态：{q['search']['status']}。",'',s.get('summary') or '尚无文献综合。','']
        for rel in s.get('relations',[]):lines += [f"- {rel['paper_id']}：{rel['relation']}（{rel['support']}，{rel['source_ref']}）；共享部分：{rel['shared']}；可区分点：{rel['difference']}；适用性：{rel['applicability']}；待验证：{rel['test_needed']}。"]
        for rec in s.get('recommendations',[]):lines += [f"- 建议 {rec['id']}：{rec['action']}；{rec['rationale']}；实验：{rec['experiment']}；范围影响：{rec['scope_impact']}。"]
        lines+=['']
    lines+=['## 规划采用记录','']
    for u in doc['uses']:lines += [f"- {u['id']}：{u['choice']}，来源 {u['request_id']}；理由：{u['reason']}；计划：{', '.join(u.get('plan_ids',[])) or '无'}；决策记录：{u['decision_ref']}。"]
    if not doc['uses']:lines+=['尚无实际采用记录，不能将建议当作已修改矩阵或已执行。']
    return '\n'.join(lines)+'\n'
