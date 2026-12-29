"""Optional diagnostic manifests. No model execution or image generation."""
import math
from urllib.parse import unquote, urlsplit

def empty():
    return dict(schema_version=1,mode='on_demand',status='not_requested',source_time=None,analyses=[])

def metrics(counts):
    if counts is None:return dict(precision=None,recall=None,f1=None,accuracy=None,fpr=None,fnr=None)
    tp,fp,fn,tn=(counts[k] for k in ['tp','fp','fn','tn'])
    def div(a,b):return a/b if b else None
    return dict(precision=div(tp,tp+fp),recall=div(tp,tp+fn),f1=div(2*tp,2*tp+fp+fn),accuracy=div(tp+tn,tp+fp+fn+tn),fpr=div(fp,fp+tn),fnr=div(fn,tp+fn))

def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _refs(value, *, allow_empty=False):
    return (isinstance(value, list) and (allow_empty or bool(value)) and all(_text(ref) for ref in value)
            and len({ref.strip() for ref in value}) == len(value))


def _records(rows, name, errors, identity='id'):
    if not isinstance(rows, list):
        errors.append(f'{name} must be a list')
        return []
    seen = set()
    records = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f'{name}[{index}] must be an object')
            continue
        ident = row.get(identity)
        if not _text(ident) or ident.strip() in seen:
            errors.append(f'{name}[{index}] requires a unique {identity}')
            continue
        seen.add(ident.strip())
        records.append(row)
    return records


def _valid_counts(counts):
    return (isinstance(counts, dict) and set(counts) == {'tp', 'fp', 'fn', 'tn'}
            and all(type(n) is int and n >= 0 for n in counts.values()))


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _validate_paired_counts(row, analysis, key):
    """Check that the two confusion tables can describe the same labelled pairs."""
    tables = row['paired_counts']
    if (not isinstance(tables, dict) or not all(_valid_counts(tables.get(side))
                                                for side in ('baseline', 'candidate'))):
        return [f'{key} paired_counts needs baseline and candidate confusion counts']
    if 'correctness_transition' not in row:
        return [f'{key} paired_counts needs correctness_transition']
    before, after = tables['baseline'], tables['candidate']
    repaired, new = row['improved'], row['worsened']
    paired = repaired + row['tied'] + new
    wrong = row['correctness_transition']['baseline_wrong']
    if (sum(before.values()) != paired or sum(after.values()) != paired
            or before['tp'] + before['fn'] != after['tp'] + after['fn']
            or before['fp'] + before['fn'] != wrong
            or after['fp'] + after['fn'] != wrong - repaired + new):
        return [f'{key} paired_counts conflicts with paired support or errors']
    # Within each true class, repairs lie between the net reduction in
    # errors (if positive) and the overlap of old errors with new successes.
    minimum = sum(max(0, before[k] - after[k]) for k in ('fp', 'fn'))
    maximum = min(before['fp'], after['tn']) + min(before['fn'], after['tp'])
    if not minimum <= repaired <= maximum:
        return [f'{key} paired_counts impossible for the reported repairs and new errors']
    if (row.get('scope_kind') == 'overall' and analysis.get('counts') is not None
            and analysis['counts'] != after):
        return [f'{key} overall candidate counts differ from analysis counts']
    effect = row.get('effect')
    if (effect and row['metric'] == 'accuracy' and effect['unit'] == 'fraction'
            and not math.isclose(effect['estimate'], (repaired - new)/paired, abs_tol=1e-15)):
        return [f'{key} accuracy effect conflicts with paired outcomes']
    return []


def _baseline_errors(baseline, candidate, run_ids, included, key):
    if not _text(baseline) or baseline not in run_ids:
        return [f'{key} needs a known baseline_run_id']
    if baseline == candidate:
        return [f'{key} baseline_run_id must differ from the candidate run_id']
    if included is not None and baseline not in included:
        return [f'{key} coverage does not include baseline {baseline}']
    return []


def _validate_paired(rows, run_ids, analysis, included):
    """Validate observed counts and project-supplied effect/interval metadata."""
    errors = []
    for row in _records(rows, 'paired_evidence', errors):
        start = len(errors)
        key = f"paired_evidence {row['id']}"
        errors.extend(_baseline_errors(row.get('baseline_run_id'), analysis.get('run_id'), run_ids, included, key))
        if 'scope_kind' in row and row['scope_kind'] not in ('overall', 'group'):
            errors.append(f'{key} scope_kind must be overall or group')
        if 'limitations' in row and not _refs(row['limitations'], allow_empty=True):
            errors.append(f'{key} limitations must be a list of distinct, nonempty statements')
        if row.get('outcome') not in ('interpretability', 'performance'):
            errors.append(f'{key} needs an interpretability or performance outcome')
        if row.get('direction') not in ('higher', 'lower'):
            errors.append(f'{key} needs metric direction higher or lower')
        for name in ('metric', 'population', 'split_role', 'sampling', 'unit',
                     'independent_unit', 'pairing_rule'):
            if not _text(row.get(name)):
                errors.append(f'{key} needs {name}')
        if not _refs(row.get('source_refs')):
            errors.append(f'{key} needs source_refs')
        counts = [row.get(name) for name in ('improved', 'tied', 'worsened')]
        eligible = row.get('eligible')
        if any(type(n) is not int or n < 0 for n in [eligible, *counts]):
            errors.append(f'{key} needs nonnegative integer counts including eligible')
        elif sum(counts) > eligible:
            errors.append(f'{key} has more pairs than eligible units')
        elif sum(counts) == 0 and any(row.get(name) is not None for name in ('effect', 'interval')):
            errors.append(f'{key} has no observed pairs for the effect or interval')
        elif 'n_independent' in row:
            n, paired = row['n_independent'], sum(counts)
            if type(n) is not int or not 0 <= n <= paired or (paired and n == 0):
                errors.append(f'{key} n_independent must count independent units among observed pairs')
        if 'correctness_transition' in row:
            transition = row['correctness_transition']
            wrong = transition.get('baseline_wrong') if isinstance(transition, dict) else None
            if row.get('outcome') != 'performance' or row.get('direction') != 'higher':
                errors.append(f'{key} correctness_transition requires higher-is-better binary correctness')
            if type(wrong) is not int or wrong < 0:
                errors.append(f'{key} correctness_transition needs nonnegative integer baseline_wrong')
            elif all(type(n) is int and n >= 0 for n in counts):
                if not counts[0] <= wrong <= sum(counts) - counts[2]:
                    errors.append(f'{key} correctness_transition conflicts with paired outcomes')
        effect = row.get('effect')
        if effect is not None and (not isinstance(effect, dict)
                or not finite_number(effect.get('estimate'))
                or not _text(effect.get('estimand')) or not _text(effect.get('unit'))):
            errors.append(f'{key} effect needs a finite estimate, estimand and unit')
        if 'paired_counts' in row and len(errors) == start:
            errors.extend(_validate_paired_counts(row, analysis, key))
        interval = row.get('interval')
        if interval is None:
            continue
        if not isinstance(interval, dict):
            errors.append(f'{key} interval must be an object')
            continue
        target = interval.get('target')
        if target not in ('improvement_rate', 'effect') or (target == 'effect' and effect is None):
            errors.append(f'{key} interval needs a measured target')
        lower, upper, level = (interval.get(k) for k in ('lower', 'upper', 'level'))
        if not all(finite_number(x) for x in (lower, upper, level)) or lower > upper or not 0 < level < 1:
            errors.append(f'{key} interval needs ordered finite bounds and level in (0,1)')
        elif target == 'improvement_rate' and not 0 <= lower <= upper <= 1:
            errors.append(f'{key} improvement-rate interval lies outside [0,1]')
        if not _text(interval.get('method')):
            errors.append(f'{key} interval needs its estimation method')
    return errors


def paired_statistics(row):
    """Describe a validated paired row. Only binary transitions identify an accuracy delta."""
    paired = sum(row[key] for key in ('improved', 'tied', 'worsened'))
    eligible = row['eligible']
    result = dict(paired=paired, unpaired=eligible-paired, coverage=paired/eligible if eligible else None,
                  improvement_rate=row['improved']/paired if paired else None,
                  tie_rate=row['tied']/paired if paired else None,
                  worsening_rate=row['worsened']/paired if paired else None)
    if 'correctness_transition' in row:
        wrong = row['correctness_transition']['baseline_wrong']
        correct = paired - wrong
        result.update(baseline_correct=correct, repair_rate=row['improved']/wrong if wrong else None,
                      new_error_rate=row['worsened']/correct if correct else None,
                      accuracy_delta=(row['improved']-row['worsened'])/paired if paired else None)
    if 'paired_counts' in row:
        before, after = (metrics(row['paired_counts'][side]) for side in ('baseline', 'candidate'))
        delta = {k:after[k] - before[k] if None not in (before[k], after[k]) else None for k in before}
        delta['accuracy'] = result['accuracy_delta']
        result.update(baseline_metrics=before, candidate_metrics=after, metric_deltas=delta)
    return result


def _describe_paired(row):
    stats = paired_statistics(row)
    paired, eligible = stats['paired'], row['eligible']
    axis = '解释性' if row['outcome'] == 'interpretability' else '性能'
    direction = '越高越好' if row['direction'] == 'higher' else '越低越好'
    summary = [
        f"### {row['id']} · {axis}指标 · {row['metric']}（{direction}）",
        f"比较基线 {row['baseline_run_id']}。目标范围 {row['population']}，数据角色 {row['split_role']}。",
        f"选样方式 {row['sampling']}。评价单位 {row['unit']}，独立统计单位 {row['independent_unit']}。",
        f"配对规则 {row['pairing_rule']}。已配对 {paired}/{eligible}，未配对 {eligible-paired}。",
    ]
    if 'scope_kind' in row:
        summary.append('统计范围为' + ('总体。' if row['scope_kind'] == 'overall' else '子组。'))
    if 'n_independent' in row:
        summary.append(f"已配对观测的独立单位数 {row['n_independent']}。")
    if paired:
        categories = (('改善', 'improved'), ('持平', 'tied'), ('变差', 'worsened'))
        proportions = [f"{label} {row[key]}/{paired}（{row[key]/paired:.1%}）"
                       for label, key in categories]
        summary.append('以已配对单位为分母，' + '，'.join(proportions) + '。')
    else:
        summary.append('改善 0，持平 0，变差 0。三项比例均未定义（没有可配对观测）。')
    if 'correctness_transition' in row:
        baseline_wrong = row['correctness_transition']['baseline_wrong']
        baseline_correct = stats['baseline_correct']
        for label, numerator, denominator in (
                ('基线错误中的修复率', row['improved'], baseline_wrong),
                ('基线正确中的新增错误率', row['worsened'], baseline_correct)):
            frequency = (f'{numerator}/{denominator}（{numerator/denominator:.1%}）'
                         if denominator else '未定义（分母为0）')
            summary.append(f'{label} {frequency}。')
        if paired:
            summary.append(f"已配对单位的准确率净变化（候选减基线）{100*stats['accuracy_delta']:+.2f} 个百分点。")
    if 'paired_counts' in row:
        for side, label in [('baseline', '基线'), ('candidate', '候选')]:
            c = row['paired_counts'][side]
            summary.append(f"配对内{label} TP {c['tp']}，FP {c['fp']}，FN {c['fn']}，TN {c['tn']}。")
        for metric, label in [('precision', '精确率'), ('recall', '召回率')]:
            before, after = (stats[key][metric] for key in ('baseline_metrics', 'candidate_metrics'))
            delta = stats['metric_deltas'][metric]
            change = '未定义' if delta is None else f'{100*delta:+.2f} 个百分点'
            left, right = ('未定义' if n is None else f'{n:.2%}' for n in (before, after))
            summary.append(f'配对内{label} {left} → {right}，变化{change}。')
    effect = row.get('effect')
    if effect is not None:
        summary.append(f"效应估计 {effect['estimand']} = {effect['estimate']} {effect['unit']}。")
    else:
        summary.append('效应大小尚未登记。')
    interval = row.get('interval')
    if interval is None:
        summary.append('区间未知。')
    else:
        if interval['target'] == 'improvement_rate':
            bounds = f"改善比例 [{interval['lower']:.1%}, {interval['upper']:.1%}]"
        else:
            bounds = f"效应 [{interval['lower']}, {interval['upper']}] {effect['unit']}"
        summary.append(f"{100 * interval['level']:g}% 区间（{interval['method']}）用于{bounds}。")
    for limitation in row.get('limitations', []):
        summary.append('限制条件 ' + limitation)
    summary.append('依据 ' + '、'.join(row['source_refs']))
    return [*summary, '']


def _preview_path(value):
    if not _text(value) or value.strip() != value or not value.isprintable() or '\\' in value:
        return False
    try:
        parts = urlsplit(value)
        decoded = unquote(parts.path, errors='strict')
        if '..' in decoded.split('/'):
            return False
        if value.startswith(('https://', 'http://')):
            return bool(parts.hostname) and not any(c.isspace() for c in parts.netloc)
        return (bool(decoded) and decoded.isprintable() and not value.startswith('/') and ':' not in value
                and '%2f' not in parts.path.lower() and not any(c in decoded for c in '\\:%'))
    except ValueError:
        return False


def _coverage(coverage, run_ids, errors):
    if not isinstance(coverage, dict):
        errors.append('coverage must be an object')
        return None
    ids = coverage.get('included_run_ids', [])
    if not _refs(ids, allow_empty=True) or not set(ids) <= run_ids:
        errors.append('coverage needs distinct known included_run_ids')
        return None
    included = set(ids)
    for row in _records(coverage.get('excluded_runs', []), 'excluded_runs', errors, 'run_id'):
        if row['run_id'] not in run_ids or not _text(row.get('reason')):
            errors.append('excluded run needs known identity and reason')
        if row['run_id'] in included:
            errors.append('coverage includes and excludes same run')
    return included


def validate(manifest,run_ids,issue_ids):
    if not isinstance(manifest, dict):
        return ['interpretability manifest must be an object']
    errors=[]
    if type(manifest.get('schema_version')) is not int or manifest['schema_version']!=1 or manifest.get('mode')!='on_demand':
        errors.append('unsupported interpretability schema/mode')
    if manifest.get('status') not in ['not_requested','requested','partial','completed','failed']:errors.append('invalid diagnostic status')
    included = _coverage(manifest['coverage'], run_ids, errors) if 'coverage' in manifest else None
    analyses = _records(manifest.get('analyses', []), 'analyses', errors)
    if manifest.get('status') == 'completed' and not analyses:
        errors.append('completed diagnostic manifest needs an analysis')
    for a in analyses:
        if not _text(a.get('run_id')) or a['run_id'] not in run_ids:
            errors.append('analysis missing run')
        elif included is not None and a['run_id'] not in included:
            errors.append(f"coverage does not include analysis run {a['run_id']}")
        if a.get('baseline_run_id') is not None:
            errors.extend(_baseline_errors(a['baseline_run_id'], a.get('run_id'), run_ids, included, a['id']))
        if not _text(a.get('level')):errors.append('invalid analysis level')
        elif a['level'] not in ['image','pixel','instance'] and not _text(a.get('unit_definition_ref')):errors.append('custom analysis level needs unit_definition_ref')
        if a.get('status') not in ['requested','partial','completed','failed']:errors.append('invalid analysis status')
        issues = a.get('issue_ids', [])
        if not _refs(issues, allow_empty=True) or not set(issues) <= issue_ids:
            errors.append('analysis needs distinct known issue_ids')
        counts=a.get('counts')
        observed_counts = False
        if counts is not None:
            if not _valid_counts(counts):
                errors.append('invalid confusion counts')
            else:
                observed_counts = any(counts.values())
            threshold=a.get('threshold')
            if (not isinstance(threshold,dict) or not finite_number(threshold.get('value'))
                    or not _text(threshold.get('selected_on')) or not _text(threshold.get('rule'))):
                errors.append('counts require finite threshold and selection rule')
            label=a.get('positive_label')
            if not (_text(label) or finite_number(label) or type(label) is bool) or not _text(a.get('population')) or not _text(a.get('split_role')):
                errors.append('counts require positive label and population/split')
        if not _refs(a.get('evidence_refs', []), allow_empty=counts is None):
            errors.append('analysis needs distinct evidence references, required for counts')
        cam=a.get('cam',{'status':'not_requested'})
        if not isinstance(cam,dict):
            errors.append('CAM must be an object')
            cam = {'status':'not_requested'}
        if cam.get('status') not in ['not_requested','requested','completed','not_applicable','failed']:errors.append('invalid CAM status')
        if cam.get('status')=='completed' and any(not _text(cam.get(k)) for k in ('method','target','layer')):errors.append('CAM needs method/target/layer')
        probes = _records(a.get('probes', []), 'probes', errors)
        for probe in probes:
            if not _text(probe.get('kind')) or probe.get('status') not in ['requested','partial','completed','failed','not_applicable']:errors.append('invalid diagnostic probe')
            if probe.get('status')=='completed' and (not _refs(probe.get('source_refs')) or
                    any(not _text(probe.get(k)) for k in ['method','target','summary'])):
                errors.append('completed probe needs method/target/source/summary')
            elif not _refs(probe.get('source_refs', []), allow_empty=True):
                errors.append('probe needs distinct, nonempty source references')
            if probe.get('status')=='not_applicable' and not _text(probe.get('reason')):errors.append('inapplicable probe needs reason')
        pairs = a.get('paired_evidence', [])
        pair_errors = _validate_paired(pairs, run_ids, a, included)
        errors.extend(pair_errors)
        has_pairs = not pair_errors and any(
            row['improved'] + row['tied'] + row['worsened'] > 0 for row in pairs)
        if (a.get('status') == 'completed' and not observed_counts and cam.get('status') != 'completed'
                and not any(p.get('status') == 'completed' for p in probes) and not has_pairs):
            errors.append('completed analysis missing counts, observed pairs or completed probe/CAM')
        for pattern in _records(a.get('failure_patterns', []), 'failure_patterns', errors):
            if not _refs(pattern.get('source_refs')) or any(not _text(pattern.get(k)) for k in ['label','rule','unit','split_role']):
                errors.append('failure pattern needs rule/unit/split/source')
            n,d=pattern.get('numerator'),pattern.get('denominator')
            if (n is None)!=(d is None) or (n is not None and (type(n) is not int or type(d) is not int or n<0 or d<=0 or n>d)):errors.append('invalid failure pattern prevalence')

        for sample in _records(a.get('samples', []), 'samples', errors):
            if sample.get('outcome') not in ['TP','FP','FN','TN','unknown']:errors.append('invalid sample outcome')
            if sample.get('score') is not None and not finite_number(sample['score']):
                errors.append('sample score must be finite or null')
            if sample.get('class_name') is not None and not _text(sample['class_name']):
                errors.append('sample class_name must be nonempty text')
            assets = sample.get('assets', {})
            if not isinstance(assets, dict) or any(p is not None and not _preview_path(p) for p in assets.values()):
                errors.append('unsupported preview asset reference')
    return errors

def describe(manifest):
    lines=['# 可解释性与误报／漏报分析','',f"按需诊断状态：{manifest['status']}；源采样：{manifest.get('source_time') or '未知'}。",'',
           '统计样本范围与精选可视化图集分开；热图不是机制或忠实度证明。','']
    if not manifest.get('analyses'):lines+=['尚未开展；不要求每个实验都生成Grad-CAM。','']
    for a in manifest.get('analyses',[]):
        ms=metrics(a.get('counts'));fmt=lambda v:'未定义/缺失' if v is None else f'{100*v:.2f}%'
        lines += [f"## {a['id']} · {a['run_id']}",'',f"状态：{a['status']}；口径：{a['level']}；集合：{a.get('population','待定')}。",'',
                  f"Precision {fmt(ms['precision'])}；Recall {fmt(ms['recall'])}；FPR {fmt(ms['fpr'])}；FNR {fmt(ms['fnr'])}。",'',
                  f"阈值：{a.get('threshold')}；选样：{a.get('selection_rule','待定')}。",'',
                  f"CAM：{a.get('cam')}；展示样本 {len(a.get('samples',[]))} 个（不是统计分母）。",'',
                  '关联问题：'+', '.join(a.get('issue_ids',[])), '']
        if a.get('counts') is not None:
            c = a['counts']
            lines += [f"正类 {a['positive_label']}，数据角色 {a['split_role']}。"
                      f"TP {c['tp']}，FP {c['fp']}，FN {c['fn']}，TN {c['tn']}。"
                      f"精确率分母 {c['tp']+c['fp']}，召回率分母 {c['tp']+c['fn']}。"
                      f"依据 {'、'.join(a['evidence_refs'])}。", '']
        for probe in a.get('probes',[]):
            lines += [f"诊断 {probe['id']} · {probe.get('kind')} · {probe.get('status')}：{probe.get('summary') or '尚无结论'}", '']
            if probe['status'] == 'completed':
                lines += [f"方法 {probe['method']}，目标 {probe['target']}。依据 {'、'.join(probe['source_refs'])}。", '']
        for row in a.get('paired_evidence', []):
            lines.extend(_describe_paired(row))
        for pattern in a.get('failure_patterns',[]):
            n, d = pattern.get('numerator'), pattern.get('denominator')
            frequency = f"{n}/{d}（{n/d:.1%}）" if d else '频率未知'
            lines += [f"失败模式 {pattern['id']} · {pattern['label']}，{frequency}。"
                      f"单位 {pattern['unit']}，数据角色 {pattern['split_role']}，规则 {pattern['rule']}。"
                      f"依据 {'、'.join(pattern['source_refs'])}。此频率不自动证明原因。", '']
    coverage=manifest.get('coverage',{})
    if coverage:lines += ['## 跨实验覆盖', '', str(coverage), '']
    return '\n'.join(lines)
