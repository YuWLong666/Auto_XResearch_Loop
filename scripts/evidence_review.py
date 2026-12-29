"""Join method selection and literature routing on one read-only decision snapshot."""
from hashlib import sha256
import json
import re

import xai_focus
from replan_candidates import _grounded


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def basis(data, contract, bindings):
    return digest([contract.get('goal'), bindings, *(data[k] for k in
                  ('summary', 'issues', 'plan', 'interpretability', 'literature'))])


QUESTIONS = {
    'harm': '关键组损害是否由阈值、分布偏移或捷径造成？哪些原始研究报告了反例，怎样匹配样本并设置负对照？',
    'withdrawn': '哪些独立复核或替代来源仍能支持受撤稿影响的判断，哪些结论需要降级？',
    'conflict': '冲突证据的协议、人群、基线和干预有何差异？哪个最小对照能区分两种解释？',
    'explicit': '围绕当前指定问题，哪些可核验的支持与反例能改变下一步决策？',
    'stagnation': '同预算的研究如何突破类似瓶颈？有哪些失败报告、不可迁移条件或更廉价的区分试验？',
    'failure': '相同失败模式有哪些竞争机制？比较近期诊断方法的适用条件、负对照和独立验证。',
    'stage': '本阶段的设计与最新可比基线、失败报告和消融证据相比还缺少什么？',
    'baseline': '在约定任务和评价协议下，哪些原始研究提供可复现基线、强对照和相反结果？',
}
ANGLES = {
    'harm': 'subgroup regression threshold shift matched errors',
    'withdrawn': 'replication correction independent validation',
    'conflict': 'replication protocol sensitivity contradictory results',
    'explicit': 'comparative study limitations independent replication',
    'stagnation': 'ablation negative results compute matched baseline',
    'failure': 'failure analysis spurious correlations counterexamples',
    'stage': 'benchmark ablation replication generalization',
    'baseline': 'benchmark baseline evaluation protocol official implementation',
}


def _options(opts):
    if not isinstance(opts, dict):
        raise ValueError('Expected evidence_review object')
    opts = opts.copy()
    mode = opts.pop('literature_mode', 'adaptive')
    first = opts.pop('priority', 'auto')
    fresh = opts.pop('refresh', '')
    if (mode not in ('adaptive','stage','manual') or first not in ('auto','literature','xai')
            or not isinstance(fresh, str) or not re.fullmatch(r'[\w.-]{0,64}', fresh)
            or not set(opts) <= {'profile','goals','capabilities','cost_limit'}):
        raise ValueError('Invalid evidence_review settings')
    return mode, first, fresh, opts


def agenda(data, contract, bindings, stage, runs, usage, question, skip_xai, options):
    """Questions are internal prompts. Only public topic terms may fill search templates."""
    mode, priority, refresh, opts = _options(options)
    xai = bindings['enabled'] and not skip_xai
    lit = bindings['literature_enabled']
    diagnostic = xai_focus.recommend(data, opts) if xai else dict(status='disabled', signals=[])
    flags = diagnostic['signals']
    harm = 'investigate_harm' in flags or (xai and stage['trigger']=='harm')
    first = ('xai' if harm else priority if priority!='auto' else
             'literature' if not runs or 'discriminate' in flags else 'xai')
    order = [k for k in (first, 'xai' if first=='literature' else 'literature')
             if {'xai':xai,'literature':lit}[k]]
    plan = dict(mode=mode, search_started=False, status='disabled')
    result = dict(priority_order=order, xai=diagnostic, literature=plan, execution_started=False,
                  decision_test='比较同预算下的反例、机制预测与任务收益。若结果不能改变取舍，复用证据或暂缓。')
    if not lit:
        return result
    doc = data['literature']
    open_issues = {i['id']: i for i in data['issues'] if i.get('status') in ('open','investigating')
                   and (not i.get('run_ids') or set(i['run_ids']).intersection(runs))}
    active = set(open_issues)
    flagged = set()
    if harm:
        lead = next((a for a in data['interpretability']['analyses']
                     if a['id'] in diagnostic.get('analysis_ids', [])[:1]), None)
        if lead:
            flagged = set(lead.get('issue_ids', [])) & active
            linked = {k for k,i in open_issues.items() if lead['run_id'] in i.get('run_ids', [])}
            if not flagged and len(linked)==1:
                flagged = linked
    summary = data['summary']
    goal = (contract.get('goal') or {}).get('text')
    requests = {q['id']:q for q in doc['requests']}
    pending = [q for q in requests.values() if q['router']['action'] not in ('defer','not_needed')
               and q['synthesis']['status']!='completed']
    if pending:
        plan.update(status='resolve_existing', request_ids=sorted(q['id'] for q in pending)[:10])
        plan['routes'] = []
        for q in pending[:10]:
            topic = next((k for k,v in QUESTIONS.items() if q['question'].startswith(v)), 'explicit')
            plan['routes'].append(dict(request_id=q['id'],reason=topic,**_search(topic,diagnostic,xai)))
        return result
    if mode=='manual':
        plan.update(status='manual')
        return result
    current = {q['id']:q for q in requests.values() if
               q.get('source_time')==summary.get('source_time')
               and q['router']['action'] in ('search','reuse')
               and q['synthesis']['status']=='completed'
               and set(q.get('run_ids', [])) <= runs.keys()
               and (not q.get('issue_ids') or active.intersection(q['issue_ids']))}
    withdrawn = {p['id'] for p in doc['papers'] if p.get('publication_status')=='withdrawn'}
    conflicts = [(q,rel['paper_id']) for q,rel,_,_ in _grounded(doc)
                 if q['id'] in current and rel['relation']=='contradiction']
    boundary = stage['due'] and stage['trigger'] not in ('backlog','literature_update')
    project = summary['project_id']
    topics = sorted(active)
    if question is not None and (not isinstance(question,str) or not question.strip() or len(question)>4096):
        raise ValueError('Expected a local question of 1 to 4096 characters')
    if conflicts and not harm and priority=='auto' and xai:
        result['priority_order'] = ['literature','xai']

    # An old decision settles its topic only. Never let a persistent risk mask a
    # different open issue, a new counterexample or a withdrawn source.
    candidates = []
    for q in current.values():
        affected = sorted(withdrawn.intersection(q.get('paper_ids', [])))
        if affected:
            candidates.append(('withdrawn',sorted(active.intersection(q['issue_ids']))[:1],affected))
    if harm:
        candidates.append(('harm',sorted(flagged)[:1],[]))
    if question or (refresh and not candidates):
        candidates.insert(0,('explicit',topics[:1],[]))
    if mode!='stage' or boundary:
        for q,pid in conflicts:
            candidates.append(('conflict',sorted(active.intersection(q['issue_ids']))[:1],[pid]))
        if runs and (usage.get('no_improvement_rounds') or 0)>0:
            candidates.append(('stagnation',topics[:1],[]))
        covered = {i for q in current.values() for i in q['issue_ids']}
        candidates.extend(('failure',[i],[]) for i in topics if i not in flagged|covered)
        if not topics and not harm and 'matched_errors' in flags:
            candidates.append(('failure',[],[]))
        if not candidates and boundary and runs and not topics:
            candidates.append(('stage',[],[]))
        if not candidates and not topics and (goal or runs):
            candidates.append(('baseline',[],[]))
    elif not candidates:
        plan.update(status='await_stage')
        return result
    settled = []
    for cause,selected,sources in candidates:
        token = [project,stage['stage'],cause,selected,refresh,goal,
                 question if cause=='explicit' else None,sources]
        rid = 'lit_'+digest(token)[:18]
        prior = requests.get(rid)
        if not prior:
            break
        status = ('respect_decision' if prior['router']['action'] in ('defer','not_needed') else
                  'reuse' if rid in current else 'recheck_scope')
        settled.append(dict(status=status,reason=cause,request_id=rid))
    else:
        if settled:
            plan.update(next((q for q in settled if q['status']=='recheck_scope'),settled[0]))
            if plan['status']=='recheck_scope':
                plan['next_action']='verify_scope_or_refresh'
        else:
            plan.update(status='reuse' if current and topics else 'await_goal_or_development_evidence')
        return result
    if settled:
        plan['prior_decisions']=settled[:6]
    if sources:
        plan['paper_ids']=sources
    if cause=='explicit' and question:
        plan['local_question_digest']=digest(question)
    eligible = open_issues[selected[0]].get('run_ids') if selected else None
    run_ids = sorted(set(eligible or runs).intersection(runs))[:6]
    local = QUESTIONS[cause]
    if xai:
        local += ' 核对解释忠实度、稳定性与任务指标能否独立复现。'
    plan.update(status='propose', request_id=rid, reason=cause, question=local,
                issue_ids=selected, run_ids=run_ids, snapshot_id=basis(data,contract,bindings),
                **_search(cause,diagnostic,xai))
    return result


def _search(cause,diagnostic,xai):
    terms = ' '.join(diagnostic.get('selected',[])[:2]).replace('_',' ') or 'faithfulness sanity checks'
    queries = ['<public task> '+ANGLES[cause], '<public task> failure modes negative results limitations']
    if xai:
        queries.append('<public task> '+terms+' intervention controls')
    return dict(query_templates=queries,
                source_policy='核读原论文、修订和独立复核。登记日期、原文位置、协议差异和负面结果。',
                stop_rule='到达授权上限即停。基线与关键反例足以区分方案时停止，未解决项保留为缺口。')
