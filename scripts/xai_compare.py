"""Summarize paired, normalized binary scores in one JSON analysis. Standard library only."""
import argparse
from collections import defaultdict
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import random
import re


MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
MAX_GROUPS = 16
MAX_DRAWS = 10_000_000
REQUIRED = {'sample_id', 'independent_id', 'label', 'baseline_score', 'score'}
FIDELITY = {'baseline_fidelity', 'fidelity'}


def normalized(value):
    try:
        score = float(value)
    except ValueError:
        raise ValueError('expected a numeric score') from None
    if not 0 <= score <= 1:
        raise ValueError('scores and threshold must be finite and in [0,1]')
    return score


def relative_ref(value):
    if (len(value) > 256 or not re.fullmatch(r'[\w./-]+', value)
            or any(part in ('', '.', '..') for part in value.split('/'))):
        raise argparse.ArgumentTypeError('expected a project-relative reference')
    return value


def parse_args(parser, argv):
    parser.add_argument('--input', required=True, type=Path, help='local UTF-8 CSV file')
    for key in ('project-id', 'run-id', 'baseline-run-id', 'analysis-id', 'split-role',
                'unit', 'independent-unit'):
        parser.add_argument('--' + key, required=True)
    parser.add_argument('--example', action='store_true', help='mark synthetic input')
    parser.add_argument('--source-ref', required=True, type=relative_ref)
    parser.add_argument('--threshold', required=True, type=normalized, help='positive if score >= threshold')
    parser.add_argument('--threshold-selected-on', help='where the threshold was chosen')
    parser.add_argument('--unit-definition-ref', type=relative_ref, help='required for custom units')
    parser.add_argument('--issue-id', action='append', default=[])
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--resamples', type=int, default=1000, help='paired cluster draws, 200..5000 replicates')
    args = parser.parse_args(argv)
    for value in (args.project_id, args.run_id, args.baseline_run_id, args.analysis_id,
                  args.split_role, args.unit, args.independent_unit, *args.issue_id):
        if not re.fullmatch(r'\w[\w.-]{0,63}', value):
            parser.error('use a short identifier for project, runs, analysis, split, units and issues')
    if len(args.issue_id) > 16 or len(set(args.issue_id)) != len(args.issue_id):
        parser.error('supply at most 16 distinct issues')
    if args.run_id == args.baseline_run_id:
        parser.error('candidate and baseline must be distinct runs')
    if args.unit not in ('image', 'instance', 'pixel') and not args.unit_definition_ref:
        parser.error('custom units require --unit-definition-ref')
    if args.threshold_selected_on is not None and not re.fullmatch(
            r'\w[\w .-]{0,95}', args.threshold_selected_on):
        parser.error('supply a short threshold selection label')
    if not (0 <= args.seed < 2**32 and 200 <= args.resamples <= 5000):
        parser.error('use a 32-bit unsigned seed and 200..5000 resamples')
    return args


def csv_lines(raw):
    for line in io.StringIO(raw.decode('utf-8-sig'), newline=''):
        if len(line) > 4096:
            raise ValueError('CSV line exceeds 4096 characters')
        yield line


def read_pairs(args):
    if not args.input.is_file():
        raise ValueError('expected a local CSV file')
    with args.input.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('input exceeds 2 MiB')
    reader = csv.reader(csv_lines(raw), strict=True)
    columns = next(reader, [])
    fields = set(columns)
    if (len(fields) != len(columns) or not REQUIRED <= fields
            or fields - REQUIRED - FIDELITY - {'is_example', 'group'}
            or len(fields & FIDELITY) == 1):
        raise ValueError('invalid CSV header, check required, optional and duplicate columns')
    score_keys = ('baseline_score', 'score', *sorted(FIDELITY & fields))
    rows, seen, groups = [], set(), defaultdict(list)
    for values in reader:
        if len(rows) >= MAX_ROWS:
            raise ValueError(f'input exceeds {MAX_ROWS} rows')
        if len(values) != len(columns):
            raise ValueError(f'wrong number of fields at line {reader.line_num}')
        row = dict(zip(columns, (v.strip() for v in values)))
        if 'is_example' in row and row['is_example'] != str(args.example).lower():
            raise ValueError('is_example must match --example on every row')
        if any(not row[k] or not row[k].isprintable() or len(row[k]) > 128
               for k in ('sample_id', 'independent_id')):
            raise ValueError('invalid or missing sample or independent ID')
        if row['sample_id'] in seen:
            raise ValueError('duplicate sample_id')
        seen.add(row.pop('sample_id'))
        if row['label'] not in ('0', '1'):
            raise ValueError('label must be 0 or 1')
        for key in score_keys:
            row[key] = normalized(row[key]) if row[key] else None
        rows.append(row)
        if 'group' in row:
            if not re.fullmatch(r'\w[\w .-]{0,63}', row['group']):
                raise ValueError('expected a short, nonempty group label')
            groups[row['group']].append(row)
            if len(groups) > MAX_GROUPS:
                raise ValueError(f'input exceeds {MAX_GROUPS} groups')
    if not any(r['score'] is not None and r['baseline_score'] is not None for r in rows):
        raise ValueError('expected at least one complete pair of classification scores')
    return rows, groups, hashlib.sha256(raw).hexdigest()


def confusion_cell(label, score, threshold):
    predicted = score >= threshold
    return ('t' if predicted == (label == '1') else 'f') + ('p' if predicted else 'n')


def summarize(args, rows, group, metric, pair_id):
    accuracy = metric == 'accuracy'
    key = 'score' if accuracy else 'fidelity'
    counts = {side: dict(tp=0, fp=0, fn=0, tn=0) for side in ('baseline', 'candidate')}
    deltas = defaultdict(list)
    improved = worsened = tied = 0
    for row in rows:
        before, after = row['baseline_' + key], row[key]
        if before is None or after is None:
            continue
        if accuracy:
            old = confusion_cell(row['label'], before, args.threshold)
            new = confusion_cell(row['label'], after, args.threshold)
            counts['baseline'][old] += 1
            counts['candidate'][new] += 1
            before, after = old.startswith('t'), new.startswith('t')
        delta = after - before
        improved += delta > 0
        worsened += delta < 0
        tied += delta == 0
        deltas[row['independent_id']].append(delta)

    clusters = [(math.fsum(deltas[k]), len(deltas[k])) for k in sorted(deltas)]
    paired = improved + tied + worsened
    effect = None
    if paired:
        effect = dict(estimate=math.fsum(total for total, _ in clusters) / paired,
                      estimand=f'已配对样本的 {metric} 均值差（候选减基线）',
                      unit='fraction' if accuracy else 'score')
    limitations = []
    if paired < len(rows):
        limitations.append('缺少一侧或两侧观测，效应仅覆盖该指标已配对样本，缺失原因需核对。')
    if len(clusters) < 2:
        limitations.append('不足两个已配对独立单位，无法估计重采样区间。')
    elif len(clusters) < 10:
        limitations.append('独立单位较少，区间可能不稳定，仅作描述。')
    evidence = dict(
        id=pair_id, scope_kind='overall' if group is None else 'group',
        population='全部样本' if group is None else f'组别 {group}', metric=metric,
        outcome='performance' if accuracy else 'interpretability', direction='higher',
        baseline_run_id=args.baseline_run_id, split_role=args.split_role,
        sampling='输入表中该范围的所有样本', unit=args.unit, independent_unit=args.independent_unit,
        pairing_rule='同一 sample_id 两侧均有观测，' + ('比较分类正误' if accuracy else '分数相等为持平'),
        source_refs=[args.source_ref], eligible=len(rows), n_independent=len(clusters),
        improved=improved, tied=tied, worsened=worsened, effect=effect, interval=None,
        limitations=limitations)
    if accuracy:
        base = counts['baseline']
        evidence.update(paired_counts=counts, correctness_transition=dict(baseline_wrong=base['fp'] + base['fn']))
        if not args.threshold_selected_on:
            limitations.append('阈值选择来源未提供。')
    return evidence, clusters


def bootstrap(clusters, seed, resamples):
    """Resample whole clusters. Every paired evaluation unit retains equal weight."""
    rng = random.Random(seed)
    estimates = []
    for _ in range(resamples):
        draw = rng.choices(clusters, k=len(clusters))
        estimates.append(math.fsum(total for total, _ in draw) / sum(n for _, n in draw))
    estimates.sort()

    def percentile(p):
        index = (resamples - 1) * p
        lo = int(index)
        return estimates[lo] + (index - lo) * (estimates[lo + 1] - estimates[lo])

    return dict(target='effect', level=0.95, lower=percentile(0.025), upper=percentile(0.975),
                method=f'独立单位配对 bootstrap 百分位法，{resamples} 次，种子 {seed}')


def compare(args):
    rows, groups, digest = read_pairs(args)
    metrics = ('accuracy', 'fidelity') if 'fidelity' in rows[0] else ('accuracy',)
    evidence = []
    draws = 0
    status = 'completed'
    for group, scope in [(None, rows), *sorted(groups.items())]:
        for metric in metrics:
            row, clusters = summarize(args, scope, group, metric, f'pair{len(evidence)+1:03d}')
            if row['improved'] + row['worsened'] + row['tied'] < row['eligible']:
                status = 'partial'
            if len(clusters) >= 2:
                draws += len(clusters) * args.resamples
                if draws > MAX_DRAWS:
                    raise ValueError(f'exceeds {MAX_DRAWS} cluster draws, reduce --resamples')
                row['interval'] = bootstrap(clusters, args.seed, args.resamples)
                if row['interval']['lower'] == row['interval']['upper']:
                    row['limitations'].append('区间端点重合，仍可能存在未观测的变异。')
            evidence.append(row)
    analysis = dict(
        project_id=args.project_id, is_example=args.example, id=args.analysis_id, run_id=args.run_id,
        baseline_run_id=args.baseline_run_id, level=args.unit, status=status, issue_ids=args.issue_id,
        threshold=dict(value=args.threshold, selected_on=args.threshold_selected_on or '未知',
                       rule='两版均用固定阈值，score >= threshold 为正类'),
        positive_label=1, population=evidence[0]['population'], split_role=args.split_role,
        counts=evidence[0]['paired_counts']['candidate'], selection_rule='仅统计双侧均有预测的样本',
        evidence_refs=[args.source_ref], input_sha256=digest, paired_evidence=evidence,
        bootstrap=dict(seed=args.seed, resamples=args.resamples, level=0.95))
    if args.unit_definition_ref:
        analysis['unit_definition_ref'] = args.unit_definition_ref
    return analysis


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    args = parse_args(parser, argv)
    try:
        result = compare(args)
    except (OSError, UnicodeError, csv.Error):
        parser.error('cannot read input as UTF-8 CSV')
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
