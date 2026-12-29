"""Derive bounded research proposals from a validated project snapshot. No I/O or dispatch."""
import hashlib
import json
import math

from interpretability import paired_statistics


def scopes(summary):
    valid = {'train', 'source_validation', 'development'}
    if summary.get('is_example') is True:
        valid.update(('demo_development', 'simulation'))
    return valid


def development(row, summary):
    allowed = scopes(summary)
    split = (row.get('comparison_scope') or {}).get('split', row.get('split_role'))
    if split is None and summary.get('is_example') is True:
        split = 'development'
    return (split in allowed and row.get('split_role', split) in allowed
            and row.get('stage', 'explore') in ('explore', 'exploration', 'development')
            and row.get('role') not in ('confirmation', 'confirm', 'holdout', 'test')
            and not any(row.get(k) for k in ('confirmation', 'holdout', 'sealed', 'frozen_confirmation')))


def _key(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode('utf-8')).hexdigest()[:20]


def _label(value):
    # Preserve evidence labels as single-line quotations, never as instructions.
    return '「' + ' '.join(str(value).split())[:96].translate(str.maketrans('<>「」', '＜＞『』')) + '」'


def _grounded(literature):
    """Only specific, traceable readings can inform a design. Never adopt a recommendation here."""
    read = {p['id'] for p in literature.get('papers', [])
            if p.get('read_level') in ('sections', 'full_text') and p.get('read_refs')
            and p.get('source_url') and p.get('publication_status') != 'withdrawn'}
    decisions = {}
    for use in literature.get('uses', []):
        for rec in use.get('recommendation_ids', []):
            decisions.setdefault((use['request_id'], rec), set()).add(use['choice'])
    for q in literature.get('requests', []):
        syn = q.get('synthesis', {})
        if (syn.get('status') not in ('partial', 'completed') or not syn.get('receipt_ref')
                or q.get('router', {}).get('action') not in ('search', 'reuse')):
            continue
        for rel in syn.get('relations', []):
            pid = rel.get('paper_id')
            if (pid not in read or pid not in q.get('paper_ids', []) or rel.get('support') != 'grounded'
                    or rel.get('relation') == 'unclear' or not all(isinstance(rel.get(k), str) and rel[k].strip()
                    for k in ('source_ref', 'our_claim', 'difference', 'applicability', 'test_needed'))):
                continue
            related = [r for r in syn.get('recommendations', []) if pid in r.get('paper_ids', [])]
            choices = {c for r in related for c in decisions.get((q['id'], r['id']), ())}
            if choices.intersection(('defer', 'reject')):
                continue
            yield q, rel, related, choices


def _papers(literature, run_id, issues):
    """Require both a linked question and a grounded reading with an actual source."""
    refs = set()
    for q, rel, _, _ in _grounded(literature):
        if q.get('run_ids') and run_id not in q['run_ids']:
            continue
        if q.get('issue_ids') and not set(q['issue_ids']).intersection(issues):
            continue
        if not (q.get('run_ids') or q.get('issue_ids')):
            continue
        refs.add(rel['paper_id'])
    return sorted(refs)[:4]


def _literature(literature, runs, issues, covered):
    """A cited finding prompts a local test, even without model internals or diagnostics."""
    for q, rel, recs, choices in _grounded(literature):
        if (q['synthesis']['status'] != 'completed' or choices
                or any(r.get('action') in ('keep', 'retire') for r in recs)):
            continue
        requested = set(q.get('run_ids', []))
        pid = rel['paper_id']
        conflict = rel['relation'] == 'contradiction'
        for issue in sorted(set(q.get('issue_ids', []))):
            problem = issues.get(issue, {})
            linked = set(problem.get('run_ids', []))
            evidence = sorted((requested or linked) & linked & runs.keys())
            if (problem.get('status') not in ('open', 'investigating') or not 1 <= len(evidence) <= 40
                    or not conflict and (issue, pid) in covered):
                continue
            test, difference = _label(rel['test_needed']), _label(rel['difference'])
            focus = _label(problem.get('title') or issue)
            yield dict(
                topic=('literature', issue, conflict, ' '.join(rel['test_needed'].split()).casefold()),
                signal=(pid, evidence, rel['source_ref'], rel['applicability'], rel['difference']),
                priority=4 if conflict else 3, issue_ids=[issue],
                evidence=dict(runs=evidence, analyses=[], papers=[pid]), literature_refs=[q['id']],
                knowledge_rationale=f"待检验主张 {_label(rel['our_claim'])}。适用条件 {_label(rel['applicability'])}。",
                evidence_summary=f"{q['id']} / {pid} {_label(rel['source_ref'])}，{rel['relation']}。差异 {difference}。",
                action=f"{focus} 在新开发单位上{'判别文献与本地证据的分歧' if conflict else '检验文献结论的迁移条件'}，对照 {test}。",
                hypothesis=f"所报效应受条件 {difference} 调节，或来自共同的测量偏差。" if conflict
                           else f"在 {_label(rel['applicability'])} 下，所报效应可迁移到本项目，或仅来自共同的偏差。",
                prediction='若条件解释分歧，切换条件后局部效应应按预设方向改变。若为测量偏差，匹配负对照也会同步变化。'
                           if conflict else '若能迁移，在适用条件下应重现预设方向的效应，匹配负对照应接近零。',
                control=f"固定预算、评价单位与读出，在两种条件下分别重复 {test} 和匹配负对照，按单位配对。",
                falsification='条件间效应差的区间排除预设差异或负对照复现变化，会削弱条件解释。'
                              if conflict else '本地效应区间排除预设最低收益或负对照重现收益，会削弱迁移假设。',
                acceptance='事先冻结可比条件、效应方向与最低差异。报告组间差、区间、覆盖与关键组风险，不可比时暂缓判断。',
                claim_limit='文献综合只提供待验假设，不能计入本地实测或确认结果。须复核适用范围、对照可行性和授权。')


def _paired(a, runs, scopes):
    for row in a.get('paired_evidence', []):
        baseline = row.get('baseline_run_id')
        if (baseline not in runs or baseline == a['run_id'] or row.get('outcome') != 'performance'
                or row.get('split_role', a.get('split_role')) not in scopes
                or 'correctness_transition' not in row):
            continue
        stats = paired_statistics(row)
        changes = {'accuracy': stats['accuracy_delta'], **stats.get('metric_deltas', {})}
        losses = {name: val for name, val in changes.items()
                  if name in ('accuracy', 'precision', 'recall') and val is not None and val < 0}
        if not losses:
            continue
        metric = min(losses, key=losses.get)
        group = _label(row['population'])
        yield dict(
            topic=('paired', baseline, row['population'], metric), baseline=baseline,
            signal=(row['improved'], row['tied'], row['worsened'], row['eligible'], losses),
            priority=5,loss=-losses[metric],
            evidence_summary=(f"{group} {metric} 变化 {losses[metric]*100:+.3g} 个百分点，"
                              f"配对 {stats['paired']}/{row['eligible']}，新增错误 {row['worsened']}。"),
            action=f"在新开发单位上复测 {group} 的 {metric}，仅切换 {baseline} 和 {a['run_id']}。",
            hypothesis='退化来自候选模型对该群体的系统性偏差，也可能只集中在少数单位。',
            prediction='系统偏差会在新单位中重现。若原差距由个别单位主导，逐一留出后差值会明显缩小。',
            control='固定样本、阈值和预处理，匹配同来源非目标组，逐单位比较两版并留一复算。',
            falsification='新单位未重现退化且区间已排除预设的有害幅度，则削弱系统性偏差解释。',
            acceptance='预设损失容限，按单位报告差值区间、修复和新增错误。覆盖不足时保留未知。',
            claim_limit='只评价预定范围的退化风险，不能据此确定原因或确认推广收益。')


def _activations(a):
    for row in a.get('activation_contrasts', []):
        n, eligible = row.get('matched', 0), row.get('eligible', 0)
        delta = row.get('mean_difference')
        if not (2 <= n <= eligible and delta and math.isfinite(delta)):
            continue
        column, contrast = row['column'], row['contrast']
        label = _label(column)
        yield dict(
            topic=('activation', column, contrast), signal=(n, eligible, delta, row.get('p_adjusted')),
            priority=3,
            evidence_summary=f'{label} {_label(contrast)} 单位内均差 {delta:+.4g}，匹配 {n}/{eligible}。',
            action=f"在 {a['run_id']} 的新开发单位上比较 {label} 的定向替换与等幅随机替换。",
            hypothesis='该信号参与预测，或只是随采集条件改变的伴随信号。',
            prediction='若该信号影响预测，定向替换对固定读出的影响应超过假干预。伴随信号只重现相关性。',
            control='同一输入保留原值、目标替换和等幅随机替换。按真实类别与来源匹配，含正确样本。',
            falsification='同等扰动下目标与随机替换无可区分的差异，或只有激活变化，削弱特异性解释。',
            acceptance='先冻结方向与最小效应，再报告单位内差、覆盖、关键组任务损失与多列校正范围。',
            claim_limit='激活差异只支持探索性关联。没有可用干预接口时先补独立匹配复验。')


def _errors(a):
    """If the only available evidence is error counts, request a matched comparison."""
    c = a.get('counts')
    if not c or a.get('paired_evidence') or a.get('activation_contrasts') or a.get('lab_review'):
        return
    for error, correct in [('fn', 'tp'), ('fp', 'tn')]:
        if not c[error]:
            continue
        pair = f'{error.upper()} 与 {correct.upper()}'
        yield dict(
            topic=('errors', error), priority=2, signal=(c[error], c[correct]),
            evidence_summary=f"{error.upper()} {c[error]}/{c[error]+c[correct]}，仅为当前统计范围内的计数。",
            action=f"{a['run_id']} 固定阈值，在同来源、同真实类别内配对 {pair}，盲核原标签。",
            hypothesis='标签偏差或模型读出差异均可导致当前错误。',
            prediction='若为标签偏差，盲核分歧集中于错误侧。若读出有偏，复核标签一致时差异仍存在。',
            control='隐藏预测结果，按独立单位配对错误与成功样本，缺少正确对照时先补同源样本。',
            falsification='错误侧与成功侧的独立复核分歧率相近且区间排除预设差异，削弱标签偏差解释。',
            acceptance='记录盲核覆盖、缺测原因与分歧差的区间，保留原始评估结果。',
            claim_limit='条件抽样仅用于查错，无法估计全体人群的错误率。')


def _lab(a):
    if not a.get('lab_review'):
        return
    for row in a.get('probes', []):
        action = row.get('action')
        if row.get('kind') != 'lab_review' or row.get('status') != 'completed':
            continue
        if action not in ('add_control', 'discriminate', 'investigate_harm', 'extend_coverage'):
            continue
        method, target = row['method'], row['target']
        focus = _label(method) + ' 对 ' + _label(target)
        options = {
            'investigate_harm': (5, '在受损组与同来源参照组中分别重算任务损失'),
            'extend_coverage': (4, '按缺失原因分层，补测原有未覆盖单位的小样本'),
            'add_control': (4, '增加一项匹配负对照，复测原读出'),
            'discriminate': (3, '复测原读出并逐一留出独立单位'),
        }
        priority, test = options[action]
        coverage = action == 'extend_coverage'
        yield dict(
            topic=('lab', method, target, action), priority=priority,
            signal=(row['summary'], row['control'], a['lab_review'].get('packet_sha256')),
            evidence_summary=f"{focus} 的审阅建议 {action}。{_label(row['summary'])}",
            action=f"{a['run_id']} 的 {focus}，{test}。",
            hypothesis=('缺测与效果强弱有关，完整病例估计可能偏高。' if coverage else
                        '观测效应可能来自目标因素，也可能由同等扰动或样本构成引起。'),
            prediction=('若有选择偏差，补测单位的效果弱于原配对单位。随机缺失时两者接近。' if coverage else
                        '目标因素有效时，真干预与匹配对照的差异会在同来源新单位重现。共同扰动则两者相近。'),
            control='冻结模型、阈值、主读出与配对单位。核验方法卡对照 ' + _label(row['control']) + '。',
            falsification=('覆盖扩大后效应稳定且排除预设偏差，则削弱选择偏差解释。' if coverage else
                           '对照复现相同变化，或留一单位后效应消失，则削弱目标特异性解释。'),
            acceptance='预设最小差异和损害上限，分别记录任务与解释指标、覆盖与区间。无法区分时维持待核。',
            claim_limit='审阅只指导开发阶段的对照设计。' + _label(row['limitation']))


def suggest(data, limit=12):
    """Propose at most twelve new checks. The caller verifies the ledger and permissions."""
    summary = data['summary']
    example = summary.get('is_example') is True
    allowed = scopes(summary)
    runs = {r['id']: r for r in summary.get('runs', [])
            if r.get('status') == 'finished' and r.get('endpoint_verified') is True
            and r.get('evidence_refs') and development(r, summary)}
    literature = data.get('literature', {})
    if literature.get('project_id') != summary['project_id']:
        literature = {}
    # Do not silently drop a sealed or unverified comparator or attach a stale paper to an XAI check.
    literature = dict(literature, requests=[q for q in literature.get('requests', [])
                      if q.get('source_time') == summary.get('source_time') and set(q.get('run_ids', [])) <= runs.keys()])
    issues = {i['id']: i for i in data.get('issues', [])}
    plan = data.get('plan', [])
    old_ids = {p['id'] for p in plan}
    old_topics = {p.get('topic_key') for p in plan if p.get('status') != 'done'}
    old_actions = {' '.join(p.get('action', '').split()) for p in plan if p.get('status') != 'done'}
    candidates = {}

    def propose(item, run):
        topic = _key([summary['project_id'], run, item.pop('topic')])
        ident = 'pln_auto_' + _key([topic, item.pop('signal')])
        if (ident in old_ids or topic in old_topics or topic in candidates
                or ' '.join(item['action'].split()) in old_actions):
            return
        candidates[topic] = dict(item, id=ident, topic_key=topic, dependencies=[],
                                 status='proposed', decision_ref=None, split_role='development')

    for a in sorted(data.get('interpretability', {}).get('analyses', []), key=lambda item: item['id']):
        run = a.get('run_id')
        if (run not in runs or a.get('status') not in ('completed', 'partial')
                or a.get('project_id', summary['project_id']) != summary['project_id']
                or a.get('is_example', example) is not example or a.get('split_role') not in allowed
                or not development(a, summary)):
            continue
        linked = a.get('issue_ids') or [k for k, i in issues.items() if run in i.get('run_ids', [])]
        active = sorted(k for k in set(linked) if issues.get(k, {}).get('status') in ('open', 'investigating'))
        if linked and not active:
            continue
        # A shared run alone cannot connect an issue-specific paper to an unrelated probe.
        papers = _papers(literature, run, active if a.get('issue_ids') else [])
        for source in (_paired(a, runs, allowed), _activations(a), _lab(a), _errors(a)):
            for item in source:
                item.pop('loss', None)
                base = item.pop('baseline', None)
                evidence = dict(runs=[run, base] if base else [run], analyses=[a['id']], papers=list(papers))
                propose(dict(item, issue_ids=list(active), evidence=evidence), run)
    covered = {(issue, pid) for p in [*plan, *candidates.values()]
               if (p.get('evidence') or {}).get('analyses') and p.get('status') != 'done'
               for issue in p.get('issue_ids', []) for pid in p['evidence'].get('papers', [])}
    for item in _literature(literature, runs, issues, covered):
        propose(item, None)
    return sorted(candidates.values(), key=lambda p: (-p['priority'], p['id']))[:limit]
