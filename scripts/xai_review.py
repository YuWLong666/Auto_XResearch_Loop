"""Deterministic triage for the host, dashboard and XAI role. Never authorizes an experiment."""
import hashlib
import math
import re
import interpretability as xai
from report_store import contained, MAX_INPUT_BYTES


def check_identity(manifest, summary):
    if not isinstance(manifest,dict):
        return ['Invalid diagnostic manifest']
    errors=[]
    for row in [manifest]+(manifest.get('analyses') if isinstance(manifest.get('analyses'),list) else []):
        if not isinstance(row,dict):
            continue
        if row.get('project_id',summary['project_id'])!=summary['project_id']:
            errors.append('Mismatched project in XAI diagnostic input')
        if 'is_example' in row and row['is_example'] is not bool(summary.get('is_example')):
            errors.append('Example and real diagnostics cannot be mixed')
    return errors


def check_extra(a):
    errors=[]
    if 'lab_review' in a or any(p.get('kind')=='lab_review' for p in a.get('probes',[])):
        import xai_export
        try:
            xai_export.validate(a)
        except ValueError as exc:
            errors.append(str(exc))
    for row in a.get('paired_evidence',[]):
        if 'correctness_transition' not in row:
            continue
        delta=xai.paired_statistics(row)['accuracy_delta']
        effect=row.get('effect') or {}
        scale={'fraction':1,'percentage_points':100,'个百分点':100,'pp':100}.get(effect.get('unit'))
        # Compare only explicitly identified binary accuracy deltas, not other estimands.
        if delta is not None and scale and (row.get('metric')=='accuracy' or
                effect.get('estimand')=='候选正确率减基线正确率'):
            if not math.isclose(effect['estimate'],scale*delta,abs_tol=1e-7):
                errors.append('Accuracy effect differs from paired counts for '+row['id'])
    seen=set()
    contrasts=a.get('activation_contrasts',[])
    if not isinstance(contrasts,list):
        return errors+['Expected a list of activation contrasts']
    for row in contrasts:
        if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k].strip()
                                           for k in ('column','kind','contrast')):
            return errors+['Invalid activation contrast']
        key=(row['column'],row['contrast'])
        if key in seen:
            errors.append('Duplicate activation contrast')
        seen.add(key)
        n,total=row.get('matched'),row.get('eligible')
        if (not all(type(v) is int and v>=0 for v in (n,total,row.get('positive'),row.get('negative'),row.get('tied')))
                or total<1 or n>total or n!=row['positive']+row['negative']+row['tied']
                or not xai.finite_number(row.get('coverage')) or not math.isclose(n/total,row['coverage'])
                or (n and not xai.finite_number(row.get('mean_difference')))
                or (not n and row.get('mean_difference') is not None)):
            errors.append('Invalid activation counts, coverage or effect')
            continue
        mean=row.get('mean_difference')
        if n:
            direction='higher' if mean>0 else 'lower' if mean<0 else 'equal'
            if (row.get('direction',direction)!=direction
                    or (mean>0 and not row['positive']) or (mean<0 and not row['negative'])
                    or (mean==0 and bool(row['positive'])!=bool(row['negative']))):
                errors.append('Inconsistent activation direction or mean')
        p,adj=row.get('p_value'),row.get('p_adjusted')
        if (p is not None or adj is not None) and not (xai.finite_number(p) and xai.finite_number(adj)
                and 0<=p<=adj<=1 and type(n) is int and n>=2):
            errors.append('Invalid or inconsistent activation p-values')
    return errors


def check_import(root,a,summary):
    if not isinstance(a,dict) or not {'id','project_id','is_example','run_id'}<=a.keys():
        raise ValueError('An analysis needs id, project_id, is_example and run_id')
    errors=check_identity(a,summary)
    if errors:
        raise ValueError(errors[0])
    pairs=a.get('paired_evidence',[])
    if any(a.get('baseline_run_id',p['baseline_run_id'])!=p['baseline_run_id'] or
           a.get('split_role',p['split_role'])!=p['split_role'] for p in pairs):
        raise ValueError('Inconsistent baseline or split within the imported analysis')
    if not a.get('evidence_refs') or not isinstance(a['evidence_refs'],list):
        raise ValueError('An imported analysis needs evidence_refs')
    result='reference_only'
    digest=a.get('input_sha256')
    if digest is not None and (not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest)):
        raise ValueError('Invalid input_sha256')
    refs=list(a['evidence_refs'])
    for section in ('paired_evidence','probes','failure_patterns'):
        for row in a.get(section,[]):
            refs.extend(row.get('source_refs',[]))
    for i,ref in enumerate(refs):
        if not isinstance(ref,str) or not ref.strip() or '\\' in ref or '://' in ref:
            raise ValueError('Use a project-relative evidence reference or an artifact ID')
        if ref.startswith('artifact:'):
            if not ref[9:].strip() or '/' in ref or ref[9:] in ('.','..'):
                raise ValueError('Expected a nonempty artifact ID')
            continue
        if ':' in ref or ref.strip() in ('.','..') or any(ord(c)<32 for c in ref):
            raise ValueError('Expected a project-relative evidence reference')
        path=contained(root,ref)
        # A reference to remote evidence or its manifest is not proof of local verification.
        if i==0 and digest and path.suffix.lower()=='.csv' and path.is_file() and path.stat().st_size<=MAX_INPUT_BYTES:
            with path.open('rb') as stream:
                raw=stream.read(MAX_INPUT_BYTES+1)
            if len(raw)>MAX_INPUT_BYTES or hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError('Local CSV differs from input_sha256')
            result='matched_local_csv'
    return result


def triage(a):
    """Locate follow-up evidence without equating a regression with a causal finding."""
    if 'lab_review' in a:
        lab=a['lab_review']
        top=a['probes'][0]
        signals=list(dict.fromkeys(p['action'] for p in a['probes']))
        if lab['uncovered']:signals.append('uncovered_goals')
        if lab['outstanding']:signals.append('outstanding_methods')
        action=top['action']
        if action=='replicate' and (lab['uncovered'] or lab['outstanding']):
            action='check_coverage'
        return dict(analysis_id=a['id'],run_id=a['run_id'],signals=signals,
                    review_pair_ids=[],next_check=action,method=top['method'],
                    control=top['control'],uncovered=lab['uncovered'],outstanding=lab['outstanding'],
                    execution_requested=False)
    rows=a.get('paired_evidence',[])
    signals=[]
    priorities=[]
    for row in rows:
        stats=xai.paired_statistics(row)
        delta=stats.get('accuracy_delta')
        if delta is not None and delta<0:
            priorities.append((delta,row['id']))
        if stats['unpaired'] or not stats['paired']:
            signals.append('incomplete_pairs')
        interval=row.get('interval')
        if not interval or interval['target']!='effect':
            signals.append('effect_interval_missing')
        elif interval['lower']<=0<=interval['upper']:
            signals.append('effect_crosses_zero')
        if row.get('limitations'):
            signals.append('reported_limits')
    counts=a.get('counts') or {}
    if counts and (counts['tp']+counts['fp']==0 or counts['tp']+counts['fn']==0):
        signals.append('undefined_rate')
    if priorities:
        signals.insert(0,'accuracy_regression')
        plan='matched_intervention'
    elif a.get('activation_contrasts'):
        plan='activation_control'
        signals.append('association_only')
    elif counts.get('fp') or counts.get('fn'):
        plan='matched_errors'
    elif not rows:
        plan='check_coverage'
    else:
        plan='replicate'
    if not any(row['outcome']=='interpretability' for row in rows):
        signals.append('no_paired_explanation_metric')
    if not any(row['outcome']=='performance' for row in rows):
        signals.append('no_paired_task_metric')
    return dict(analysis_id=a['id'],run_id=a['run_id'],signals=list(dict.fromkeys(signals)),
                review_pair_ids=[k for _,k in sorted(priorities)[:4]],next_check=plan,
                execution_requested=False)


def shortlist(rows):
    plans=[triage(a) for a in rows]
    return sorted(plans,key=lambda p:(not (p['review_pair_ids'] or 'investigate_harm' in p['signals']),not p['signals']))[:6]

