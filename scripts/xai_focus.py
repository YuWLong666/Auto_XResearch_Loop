"""Route an XAI review on a validated project snapshot. No model call, writes or dispatch."""
import interpretability
import xai_lab as lab
import xai_review
from replan_candidates import scopes, development


EFFORT = {'light': 2, 'balanced': 5, 'deep': 9}
# Review order is distinct from the cost of a method and from research stop thresholds.
FOCUS = {
    'investigate_harm': ('performance', 'shortcut'),
    'extend_coverage': ('stability',),
    'add_control': ('mechanism',),
    'discriminate': ('stability',),
    'check_coverage': (),
    'matched_errors': ('performance', 'shortcut'),
    'activation_contrast': ('mechanism',),
    'concept_probe': ('semantic',),
    'localization_check': ('localization',),
    'open_issue': ('mechanism',),
}


FIRST_STEP = {
    'investigate_harm': '按开发集独立单位匹配两版预测、阈值、标签和关键组。复核修复与新增错误、精确率和召回率的区间。',
    'extend_coverage': '先核对合格单位、实际配对单位和未覆盖原因，再按缺失原因抽查。',
    'add_control': '沿用原研究的主读出，补齐方法卡要求的同条件负对照。',
    'discriminate': '逐一留出独立单位复算原效应，检查是否依赖少量样本，再用独立开发单位区分竞争解释。',
    'check_coverage': '核对前次研究未覆盖的目标和未收到结果的方法。先查原任务状态，避免重复派发。',
    'matched_errors': '固定阈值和来源，在同一真实类别内匹配 FP/TN 或 FN/TP 并盲核标签。',
    'activation_contrast': '检查原执行端是否能在冻结模型上比较定向替换与等幅随机替换。',
    'concept_probe': '核实独立概念标签和同类随机对照，将概念一致性与任务收益分开。',
    'localization_check': '确认目标层、固定读出和区域标注，检查相同尺度的随机图对照。',
    'open_issue': '将待解问题写成可区分的预测，先核实所需开发输入和控制变量。',
    'verify_inputs': '核对开发划分、预测来源和可访问输入，冻结比较对象与评价单位。'
}


def _signals(a, cards):
    flags, retest = set(), set()
    counts = a.get('counts') or {}
    if counts and (counts['tp'] + counts['fp'] == 0 or counts['tp'] + counts['fn'] == 0):
        flags.add('extend_coverage')
    if counts.get('fp') or counts.get('fn'):
        flags.add('matched_errors')
    if a.get('cam', {}).get('status') in ('requested', 'completed'):
        flags.add('localization_check')
    for row in a.get('paired_evidence', []):
        stats = interpretability.paired_statistics(row)
        if not stats['paired'] or stats['unpaired'] or row.get('n_independent', 2) < 2:
            flags.add('extend_coverage')
        if row['outcome'] == 'performance':
            changes = {'accuracy': stats.get('accuracy_delta'), **stats.get('metric_deltas', {})}
            if any(changes.get(k) is not None and changes[k] < 0 for k in ('accuracy','precision','recall')):
                flags.add('investigate_harm')
    for r in a.get('activation_contrasts', []):
        if r['matched'] < r['eligible'] or r['matched'] < 2:
            flags.add('extend_coverage')
        if r['matched'] >= 2 and r['mean_difference']:
            flags.add('activation_contrast')
            if r['kind'] == 'concept_activation':
                flags.add('concept_probe')
    for probe in a.get('probes', []):
        if probe.get('status') != 'completed':
            continue
        if probe['kind'] == 'concept_activation':
            flags.add('concept_probe')
        if probe['kind'] == 'lab_review' and probe['action'] in (
            'investigate_harm','add_control','extend_coverage','discriminate'):
            flags.add(probe['action'])
            if probe['method'] in cards:
                retest.add(probe['method'])
    if any(r.get('numerator') for r in a.get('failure_patterns', [])):
        flags.add('matched_errors')
    prior = a.get('lab_review', {})
    uncovered = set(prior.get('uncovered', []))
    outstanding = set(prior.get('outstanding', []))
    lab.check(uncovered <= lab.GOALS and outstanding <= cards.keys(), 'Unknown XAI lab gaps')
    if uncovered or outstanding:
        flags.add('check_coverage')
    return flags, retest, uncovered, outstanding


def _evidence(data, cards):
    summary = data['summary']
    manifest = data.get('interpretability', interpretability.empty())
    lab.check(not xai_review.check_identity(manifest, summary), 'Mismatched XAI identity')
    errors = interpretability.validate(manifest, {r['id'] for r in summary['runs']},
                                      {i['id'] for i in data.get('issues', [])})
    lab.check(not errors, 'Invalid XAI manifest')
    runs = {r['id']: r for r in summary['runs']
            if r.get('status') == 'finished' and r.get('endpoint_verified') is True
            and r.get('evidence_refs') and development(r, summary)}
    issues = {i['id'] for i in data.get('issues', []) if i.get('status') in ('open','investigating')
              and (not i.get('run_ids') or runs.keys() & set(i['run_ids']))}
    flags = {'open_issue'} if issues else set()
    retest, ranked, prior_goals, outstanding = set(), [], set(), set()
    for a in manifest.get('analyses', []):
        if (a.get('status') not in ('completed','partial') or a.get('run_id') not in runs
                or not a.get('evidence_refs') or not development(a, summary)
                or a.get('split_role') not in scopes(summary)
                or (a.get('issue_ids') and not issues.intersection(a['issue_ids']))
                or (a.get('baseline_run_id') is not None and a['baseline_run_id'] not in runs)):
            continue
        lab.check(not xai_review.check_extra(a), 'Invalid XAI diagnostics')
        # Mixed-split aggregates can include unlabelled counts. Exclude the whole diagnosis.
        def eligible(row):
            return (row.get('split_role', a['split_role']) == a['split_role']
                    and development(dict({'split_role': a['split_role']}, **row), summary))
        if (any(not eligible(r) for k in ('probes','failure_patterns','activation_contrasts','paired_evidence')
                for r in a.get(k, []))
                or any(p['baseline_run_id'] not in runs for p in a.get('paired_evidence', []))):
            continue
        found, repeat, missing, prior = _signals(a, cards)
        flags.update(found)
        retest.update(repeat)
        prior_goals.update(missing)
        outstanding.update(prior)
        if found:
            ranked.append((next(n for n, k in enumerate(FOCUS) if k in found), a['id']))
    return ([k for k in FOCUS if k in flags], sorted(issues)[:6],
            [k for _, k in sorted(ranked)[:6]], retest, prior_goals, outstanding)


def _gap(goal, cards, caps, budget):
    """Give one feasible next acquisition, separating missing inputs from effort."""
    def rank(card):
        missing = set(card['requires']) - caps
        return (bool(missing), card['cost'] > budget, len(missing), card['cost'], card['id'])
    card = min((c for c in cards.values() if goal in c['goals']), key=rank)
    return dict(goal=goal, method=card['id'], missing=sorted(set(card['requires']) - caps),
                additional_effort=max(0, card['cost'] - budget))


def recommend(data, options=None):
    """Return method IDs, controls, unresolved goals and their input gaps for the host.

    profile chooses default effort. Explicit goals, capabilities and cost_limit use
    xai_lab vocabulary. Aggregates never grant access to raw data or model internals.
    signals, issue_ids and analysis_ids explain the first_step. selected and checks
    propose designs. gaps identify requirements for uncovered goals. pending_checks
    retain specific reassessments even when other cards cover the same goal.
    Verify check_receipts before scheduling. The host freezes identity, scope and
    actual budgets separately. Relative effort never authorizes a dispatch.
    """
    opts = {} if options is None else options
    lab.check(isinstance(opts, dict) and set(opts) <= {'profile','capabilities','goals','cost_limit'},
              'Unexpected XAI options')
    profile = opts.get('profile', 'balanced')
    lab.check(lab.string(profile) and profile in EFFORT, 'Invalid XAI profile')
    cost = opts.get('cost_limit', EFFORT[profile])
    lab.check(lab.integer(cost), 'Positive integer XAI effort required')
    caps = opts.get('capabilities', [])
    lab.check(lab.names(caps) and set(caps) <= lab.CAPS, 'Invalid XAI capabilities')
    caps = set(caps)
    cards = lab.bank()
    signals, issues, analyses, retest, prior_goals, outstanding = _evidence(data, cards)
    default = ['performance']
    for k in signals:
        default.extend(FOCUS[k])
    default.extend(sorted(prior_goals))
    for mid in sorted(retest):
        default.extend(cards[mid]['goals'])
    if profile == 'deep':
        default.extend(['stability','shortcut','mechanism'])
    default = list(dict.fromkeys(default))
    goals = opts.get('goals', default[:2] if profile == 'light' else default)
    lab.check(lab.names(goals) and goals and set(goals) <= lab.GOALS, 'Invalid XAI goals')
    possible = [cards[k] for k in sorted(cards) if set(cards[k]['requires']) <= caps
                and set(cards[k]['goals']).intersection(goals)]
    remaining, uncovered, selected = cost, set(goals), []
    # A semantic probe that happens to report performance cannot replace paired harm review.
    priority = []
    if 'investigate_harm' in signals and 'performance' in goals:
        priority.append(('slice_audit','paired_effect'))
    priority.extend((k,) for k in sorted(retest)[:2])
    if 'activation_contrast' in signals and 'mechanism' in goals:
        priority.append(('channel_ablation','activation_patch'))
    for alternatives in priority:
        for mid in alternatives:
            card = cards[mid]
            if card in possible and mid not in selected and card['cost'] <= remaining:
                selected.append(mid)
                remaining -= card['cost']
                uncovered.difference_update(card['goals'])
                break
    extra = lab.automatic_selection(possible, uncovered, remaining)
    for mid in sorted(extra):
        selected.append(mid)
        remaining -= cards[mid]['cost']
        uncovered.difference_update(cards[mid]['goals'])
    checks = [{k: cards[mid][k] for k in ('id','question','control','limit','cost')} for mid in selected]
    gaps = [_gap(g, cards, caps, remaining) for g in sorted(uncovered)]
    # Goal tags only describe breadth of a proposed design. Preserve unresolved duties.
    pending = sorted(retest - set(selected))
    if 'investigate_harm' in signals and not {'slice_audit','paired_effect'}.intersection(selected):
        pending.insert(0, 'paired_effect')
    if 'activation_contrast' in signals and not {'channel_ablation','activation_patch'}.intersection(selected):
        pending.append('channel_ablation')
    pending = [dict(method=k, missing=sorted(set(cards[k]['requires']) - caps),
                    additional_effort=max(0, cards[k]['cost'] - remaining))
               for k in dict.fromkeys(pending)][:6]
    first = signals[0] if signals else 'verify_inputs'
    return dict(profile=profile, signals=signals, issue_ids=issues, analysis_ids=analyses,
                goals=goals, capabilities=sorted(caps), cost_limit=cost, remaining_effort=remaining,
                selected=selected, checks=checks, uncovered=sorted(uncovered), gaps=gaps,
                pending_checks=pending, check_receipts=sorted(outstanding)[:6],
                next_check=first, first_step=FIRST_STEP[first],
                status='design_only' if selected else 'needs_inputs', execution_started=False)
