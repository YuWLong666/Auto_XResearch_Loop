"""Evidence-batched amendments to unsubmitted proposals. Never a job queue."""
import hashlib
import json
import re

import feedback
import literature as literature_registry
import replan_candidates
from replan_candidates import development, scopes
import report_store
import role_flow
import xai_review

PLAN = 'Summary_Plan/Next/plan.json'
MARK = 'Summary_Plan/Next/replan.json'
DEFAULT_BATCH = 5
MAX_CHANGES = 12


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False,
                                      ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def group(records):
    return {r['id']:r for r in records}


def marker(root, project):
    path = report_store.contained(root, MARK)
    if not path.exists():
        return dict(project_id=project, revision=0, runs={}, risks={})
    old = report_store.read_record(path)
    require(isinstance(old,dict),'Invalid batch checkpoint')
    if old.get('pending') is True:
        require({'previous','proposed','before','after'}<=old.keys(),'Incomplete transition')
        current=digest(report_store.read_record(report_store.contained(root, PLAN)))
        require(current in (old['previous'],old['proposed']), 'Interrupted batch. Reconcile the current plan.')
        old=old['after'] if current==old['proposed'] else old['before']
        if old is None:return dict(project_id=project,revision=0,runs={},risks={})
    require(isinstance(old,dict) and old.get('project_id')==project and type(old.get('revision')) is int
            and old['revision']>0 and all(isinstance(old.get(key),dict) for key in ('runs','risks','analyses')), 'Invalid batch checkpoint')
    return old


def current_literature(doc, summary, runs, issues):
    """Never treat a stale request or an unavailable comparator as development evidence."""
    if doc.get('project_id') != summary['project_id'] or not summary.get('source_time'):
        return {}
    active = {i['id']:set(i.get('run_ids', [])) & runs.keys() for i in issues
              if i.get('status') in ('open','investigating')}
    requests = []
    for q in doc.get('requests', []):
        requested = set(q.get('run_ids', []))
        if q.get('source_time') != summary['source_time'] or not requested <= runs.keys():
            continue
        topics = [i for i in q.get('issue_ids', []) if active.get(i) and
                  (not requested or requested & active[i])]
        if topics or (not q.get('issue_ids') and any(requested & ids for ids in active.values())):
            requests.append(dict(q, issue_ids=topics))
    return dict(doc, requests=requests)


def source_state(doc, previous):
    """Fingerprint scientific content only. Preserve history across stale snapshots and pauses."""
    papers = group(doc.get('papers', []))
    findings = {}
    for q, rel, recs, _ in replan_candidates._grounded(doc):
        if q['synthesis']['status'] != 'completed':
            continue
        pid = rel['paper_id']
        source = [papers[pid].get(k) for k in ('version','publication_status','doi','arxiv_id','source_url')]
        relation = [rel.get(k) for k in ('relation','our_claim','shared','difference','applicability',
                                         'test_needed','source_ref')]
        designs = sorted({digest([r.get(k) for k in ('action','experiment','rationale','scope_impact')])
                          for r in recs})
        links = [sorted(set(q.get(k, []))) for k in ('issue_ids','run_ids')]
        findings.setdefault(pid, set()).add(digest([source, relation, designs, links]))
    # Losing one of several links to a paper (for example as a snapshot ages)
    # is not a new scientific finding. Record each distinct finding only once.
    state = dict(previous)
    state.update({pid:sorted(values.union(previous.get(pid, []))) for pid, values in findings.items()})
    withdrawn = sorted(pid for pid in previous if papers.get(pid, {}).get('publication_status') == 'withdrawn')
    for pid in withdrawn:
        del state[pid]
    return state, withdrawn


def signal(root, summary, diagnostics, usage=None, literature=None, disabled=False, issues=None):
    """Only verified development results count. Deduplicate late analyses and safeguards."""
    cfg=(usage or {}).get('planning', {})
    require(isinstance(cfg,dict),'Expected planning object')
    stage=cfg.get('stage_id','default')
    require(isinstance(stage,str) and re.fullmatch(r'[\w.-]{1,80}',stage),'Invalid stage_id')
    batch=cfg.get('batch_size',DEFAULT_BATCH)
    require(type(batch) is int and 1<=batch<=10000,'Invalid batch_size')
    for k in ('stage_complete','enabled'):
        require(type(cfg.get(k,False)) is bool,'Invalid '+k)
    harm=cfg.get('harm_delta',0.05)
    require(type(harm) in (int,float) and 0<=harm<=1,'Invalid harm_delta')
    old=marker(root, summary['project_id'])
    runs={r['id']:digest({k:v for k,v in r.items() if k not in ('generated_at','source_time','updated_at')})
          for r in summary['runs'] if r.get('status')=='finished' and r.get('endpoint_verified') is True
          and r.get('evidence_refs') and development(r,summary)}
    risks={}
    analyses={}
    for a in ([] if disabled else diagnostics.get('analyses',[])):
        if (a['run_id'] not in runs or a.get('status') not in ('completed','partial')
                or a.get('split_role') not in scopes(summary) or not development(a,summary)):
            continue
        fingerprint=digest({k:v for k,v in a.items() if k not in ('generated_at','source_time','updated_at')})
        analyses[a['id']]=fingerprint
        t=xai_review.triage(a)
        if ('investigate_harm' in t['signals']
                or any(d['loss']+1e-12>=harm for d in replan_candidates._paired(a,runs,scopes(summary)))):
            risks[a['id']]=fingerprint
    if disabled:
        risks,analyses=old['risks'],old.get('analyses',{})
    previous=old.get('source_evidence',{})
    require(isinstance(previous,dict) and all(isinstance(values,list) and all(
            isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in values)
            for values in previous.values()),'Invalid literature checkpoint')
    evidence,withdrawn=previous,[]
    if literature and literature_registry.xai_role(root)['literature_enabled']:
        if issues is None:
            path=report_store.contained(root,'Summary_Plan/Problems/issues.json')
            issues=report_store.read_record(path) if path.is_file() else []
        evidence,withdrawn=source_state(current_literature(literature,summary,runs,issues),previous)
    sources=digest(sorted(evidence.items()))
    literature_changed=evidence!=previous
    new_analysis=sorted(k for k,v in analyses.items() if old.get('analyses',{}).get(k)!=v)
    delta=sorted(k for k,v in runs.items() if old['runs'].get(k)!=v)
    urgent=sorted(k for k,v in risks.items() if old['risks'].get(k)!=v)
    ids=cfg.get('batch_run_ids',[])
    require(isinstance(ids,list) and all(isinstance(k,str) and k for k in ids) and len(ids)==len(set(ids)),
            'Expected distinct batch_run_ids')
    full=bool(ids) and set(ids)<=runs.keys() and bool(set(ids)&set(delta))
    changed=bool(delta or new_analysis or literature_changed)
    closing=cfg.get('stage_complete') and (changed or old.get('stage')!=stage)
    mode=cfg.get('mode','batch')
    require(mode in ('batch','stage','live'),'Invalid planning mode')
    trigger=('disabled' if cfg.get('enabled') is False else 'harm' if urgent else
             'stage_complete' if closing else 'batch_complete' if full else
             'live' if mode=='live' and changed else
             'batch_size' if mode=='batch' and (len(delta)>=batch or len(new_analysis)>=batch) else
             'literature_update' if mode=='batch' and old['revision'] and literature_changed else
             'backlog' if old.get('backlog') else 'accumulate')
    return dict(stage=stage,mode=mode,harm_delta=harm,trigger=trigger,due=trigger not in ('disabled','accumulate'),
                batch_size=batch,new_verified=len(delta),new_run_ids=delta[:20],
                new_analyses=len(new_analysis),risk_analysis_ids=urgent[:12],revision=old['revision'],
                literature_changed=literature_changed,withdrawn_paper_ids=withdrawn), old, runs, risks, analyses, sources


def admissible(p, pending, protected):
    """A controller must explicitly identify mutable, never-submitted proposals."""
    return (p.get('status')=='proposed' and p['id'] in pending and p['id'] not in protected
            and not p.get('decision_ref') and p.get('stage','explore') in ('explore','exploration')
            and p.get('kind','exploration') in ('exploration','diagnostic')
            and p.get('split_role','development') in ('development','train','source_validation','simulation')
            and not any(p.get(k) for k in ('confirmation_required','submitted_at','attempts','run_ids','job_ids',
                'pinned','approval','holdout','protected_reason','locked','protected','human_pinned','confirmation',
                'required','replicate','reserved','run_id','job_id','attempt_id','submitted','frozen',
                'intent_id','execution_requested','approval_ref')))


def checked_evidence(obj, eligible):
    require(isinstance(obj,dict) and set(obj)==set(eligible),'Evidence needs runs, analyses and papers')
    for k,ids in obj.items():
        require(isinstance(ids,list) and len(ids)<=40 and all(isinstance(i,str) for i in ids)
                and len(ids)==len(set(ids)) and set(ids)<=eligible[k], 'Invalid evidence: '+k)
    require(obj['runs'] and (obj['papers'] or obj['analyses']),'Need run and diagnostic or literature evidence')
    return obj


def text(s):
    return isinstance(s,str) and 0<len(s.strip())<=1200 and not any(ord(c)<32 for c in s)


def amendment(data, analyses, runs, usage, changes, literature_enabled=True):
    """Do not infer duplicate intent from similar names, costs or a single bad score."""
    summary=data['summary']
    old=group(data['plan'])
    cfg=(usage or {}).get('planning',{})
    mutable=cfg.get('unsubmitted_ids',[])
    require(isinstance(mutable,list) and all(isinstance(k,str) for k in mutable)
            and set(mutable)<=old.keys(),'Check ledger unsubmitted_ids')
    protected={k for p in old.values() if p.get('status')!='cancelled' for k in p.get('dependencies',[])}
    for r in summary['runs']+((usage or {}).get('model_runtime') or {}).get('training_jobs',[]):
        protected.update(r.get('plan_ids',[]))
        protected.add(r.get('plan_id'))
    for p in old.values():
        protected.add((p.get('adaptive_review') or {}).get('replacement'))
    for q in data['literature'].get('requests',[])+data['literature'].get('uses',[]):
        protected.update(q.get('plan_ids',[]))
    for entry in data.get('feedback',[]):
        protected.update(p['id'] for p in entry['draft']['items'])
    diag=group(data['interpretability']['analyses'])
    issues=group(data['issues'])
    readings=current_literature(data['literature'],summary,runs,data['issues']) if literature_enabled else {}
    # The automatic suggestion display caps paper count. Explicit amendments can cite
    # any verified source, provided its topic and development run match together.
    paper_links={}
    for q,rel,_,_ in replan_candidates._grounded(readings):
        if q['synthesis']['status']=='completed':
            paper_links.setdefault(rel['paper_id'],[]).append((set(q.get('run_ids',[])),set(q['issue_ids'])))
    eligible=dict(runs=set(runs),analyses=set(analyses)&diag.keys(),
                  papers=set(paper_links))

    def verify(links, topics):
        checked_evidence(links,eligible)
        require(topics and all(issues[k]['status'] in ('open','investigating') for k in topics),
                'Evidence needs an active issue')
        linked=set()
        for k in links['analyses']:
            a=diag[k]
            require(a['run_id'] in links['runs'],'Diagnostic does not match cited runs')
            linked.update(set(a.get('issue_ids',[]))&topics)
            if a.get('issue_ids'):
                require(set(a['issue_ids'])&topics,'Unrelated diagnostic')
        grounded=set()
        for k in links['runs']:
            matching={i for i in topics if k in issues[i].get('run_ids',[])}
            linked.update(matching)
            if matching:
                grounded.update(pid for pid in links['papers'] if any(
                    (not cited or k in cited) and (not related or matching & related)
                    for cited,related in paper_links[pid]))
        require(linked==topics and set(links['papers'])<=grounded,'Unrelated issue, runs or literature')

    safe=dict(data,literature=readings,summary=dict(summary,runs=[r for r in summary['runs'] if r['id'] in runs]),
              interpretability={'analyses':[diag[k] for k in eligible['analyses']]})
    suggestions=replan_candidates.suggest(safe,limit=MAX_CHANGES+1)
    ops=[]
    blocked=[]
    addition_ids=set(old)
    used_actions={' '.join(p['action'].split()) for p in old.values() if p.get('status')!='done'}
    for candidate in changes.get('add',[]):
        require(isinstance(candidate,dict) and set(candidate)<=set(feedback.TEXT_FIELDS)|
                {'id','issue_ids','dependencies','priority','evidence','rationale'},'Unsupported candidate fields')
        require(feedback.valid_id(candidate.get('id')) and candidate['id'].startswith('pln_')
                and all(text(candidate.get(k)) for k in (*feedback.TEXT_FIELDS,'rationale')),
                'New candidate needs id, design and rationale')
        for k,valid in [('issue_ids',group(data['issues'])),('dependencies',old)]:
            values=candidate.get(k)
            require(isinstance(values,list) and all(isinstance(i,str) and i in valid for i in values)
                    and len(values)==len(set(values)),'Unknown or duplicate '+k)
        require(type(candidate.get('priority')) is int and 1<=candidate['priority']<=5,'Invalid priority')
        verify(candidate['evidence'],set(candidate['issue_ids']))
        suggestions.append(dict(candidate,status='proposed',decision_ref=None))
    for p in sorted(suggestions,key=lambda p:-p['priority']):
        key=' '.join(p['action'].split())
        if p['id'] in addition_ids or key in used_actions:
            blocked.append(dict(id=p['id'],reason='duplicate_or_retired'))
            continue
        if any(old[k]['status'] in ('cancelled','rejected') for k in p['dependencies']):
            blocked.append(dict(id=p['id'],reason='cancelled_dependency'))
            continue
        protected.update(p['dependencies'])
        addition_ids.add(p['id'])
        used_actions.add(key)
        ops.append(dict(action='add',id=p['id'],reason=p.get('rationale') or p.get('evidence_summary') or p['prediction'],
                        evidence=p['evidence'],candidate=p))
    # Identical frozen specifications can be retired once an equivalent verified endpoint exists.
    def match(row):
        keys=('experiment_key','protocol_id','seed')
        if (text(row.get('protocol_id')) and isinstance(row.get('experiment_key'),str)
                and re.fullmatch(r'[a-f0-9]{64}',row['experiment_key']) and type(row.get('seed')) is int):
            return tuple(row[k] for k in keys)
    completed={match(r):r for r in summary['runs'] if r['id'] in runs and match(r)}
    requests={}
    available={**old,**{op['id']:op['candidate'] for op in ops}}
    for item in changes.get('retire',[]):
        require(isinstance(item,dict) and set(item)=={'id','reason','replacement','evidence'}
                and item['id'] in old and item['id'] not in requests and text(item['reason']),
                'Retirement requires one reason and replacement per known proposal')
        require(item['replacement'] in addition_ids and item['replacement']!=item['id'],
                'A distinct replacement must exist')
        require(item['replacement'] not in old or old[item['replacement']]['status'] in ('proposed','accepted'),
                'Replacement is inactive')
        topics=set(old[item['id']].get('issue_ids',[]))
        require(topics<=set(available[item['replacement']].get('issue_ids',[])), 'Unrelated replacement')
        verify(item['evidence'],topics)
        protected.add(item['replacement'])
        requests[item['id']]=item
    for k,p in old.items():
        same=completed.get(match(p))
        if same and any(field in p and p[field]!=same.get(field) for field in
                        ('endpoint','config','code_revision','comparison_scope','split_role','dataset_id')):
            same=None
        if not same and k not in requests:
            continue
        if not development(p,summary) or not admissible(p,mutable,protected):
            blocked.append(dict(id=k,reason='protected_or_submission_uncertain'))
            continue
        if same:
            same=same['id']
            ops.append(dict(action='cancel',id=k,reason='已有同规格、同协议和同种子的核验结果 '+same,
                            evidence=dict(runs=[same],analyses=[],papers=[])))
        else:
            item=requests[k]
            ops.append(dict(item,action='cancel'))
    require(len(ops)<=MAX_CHANGES or not changes.get('retire'),
            'Too many linked amendments. Reduce the batch before replacing a proposal.')
    return ops[:MAX_CHANGES], blocked, max(0,len(ops)-MAX_CHANGES)


def evaluate(root,data,usage,changes,skip_xai=False,campaign_id=None):
    summary=data['summary']
    bindings=literature_registry.xai_role(root)
    disabled=skip_xai or not bindings['enabled']
    literature_enabled=bindings['literature_enabled']
    status,old,runs,risks,analyses,sources=signal(root,summary,data['interpretability'],usage,
                                                 data['literature'],disabled,data['issues'])
    project=summary['project_id']
    require(isinstance(changes,dict) and set(changes)<={'project_id','add','retire','basis'}
            and all(isinstance(changes.get(k,[]),list) for k in ('add','retire')),'Invalid changes')
    view={key:data[key] for key in ('summary','plan','issues','interpretability','literature','feedback','xai_director')}
    basis=digest([view,old,status['stage']])
    if changes:
        require(changes.get('project_id')==project and changes.get('basis')==basis,'Stale or foreign amendment')
    result=dict(project_id=project,basis=basis,**status,changes=[],protected=[],execution_started=False,
                jobs_cancelled=False,applied=False)
    if not status['due']:
        return result,None
    routing=role_flow.plan(root,event='plan',usage=usage,skip_xai=skip_xai,campaign_id=campaign_id)
    result['flow_decision']=routing['decision']
    result['gates']=routing['gates']
    if (routing['decision']!='continue_current_plan' or routing['assurance']['independent_review_required']
            or any(a['kind'] in ('delegate','wait') or a['reason'] not in
                    ('advance_existing_plan','advance_reviewed_plan','no_new_evidence') for a in routing['actions'])):
        result['hold']='resolve_flow_first'
        return result,None
    if not usage or usage.get('project_id')!=project or usage.get('scope_verified') is not True or usage.get('measurement_valid') is not True:
        result['hold']='need_verified_ledger'
        return result,None
    require(all(isinstance(item,dict) and isinstance(item.get('evidence'),dict) for k in ('add','retire')
                for item in changes.get(k,[])), 'Missing amendment evidence')
    if disabled:
        data=dict(data,interpretability={'analyses':[]})
        if any(item.get('evidence',{}).get('analyses') for k in ('add','retire') for item in changes.get(k,[])):
            raise ValueError('XAI disabled for this event')
    ops,protected,deferred=amendment(data,analyses,runs,usage,changes,literature_enabled)
    token=digest([basis,status,usage,changes,ops,skip_xai,campaign_id,routing['gates']])
    result.update(changes=ops,protected=protected,deferred=deferred,snapshot_id=token)
    new=group(data['plan'])
    revision=old['revision']+1
    for op in ops:
        info=dict(revision=revision,stage=status['stage'],**{k:v for k,v in op.items() if k!='candidate'})
        if op['action']=='cancel':
            new[op['id']]=dict(new[op['id']],status='cancelled',adaptive_review=info)
        else:
            new[op['id']]=dict(op['candidate'],adaptive_review=info)
    # Keep old order stable. New proposals never acquire adopted or running state.
    readings=current_literature(data['literature'],summary,runs,data['issues']) if literature_enabled else {}
    evidence,_=source_state(readings,old.get('source_evidence',{}))
    checkpoint=dict(project_id=project,revision=revision,stage=status['stage'],runs=runs,risks=risks,
                    analyses=analyses,sources=sources,source_evidence=evidence,backlog=bool(deferred),
                    trigger=status['trigger'],snapshot_id=token,changed_ids=[op['id'] for op in ops])
    return result,(list(new.values()),checkpoint)
