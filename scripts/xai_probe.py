"""Explore exported scalar activations in matched errors and successes. Standard library only."""
import argparse
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import random
import re


MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 16
MAX_DRAWS = 10_000_000
EXACT_LIMIT = 12
FIELDS = {'sample_id', 'independent_id', 'outcome', 'is_example'}
CONTROLS = {'FP': 'TN', 'FN': 'TP'}


def parse_args(parser, argv):
    parser.add_argument('--input', type=Path, required=True, help='local UTF-8 CSV of exported activations')
    parser.add_argument('--source-ref', required=True, help='project-relative evidence reference')
    parser.add_argument('--example', action='store_true', help='mark synthetic data')
    for name in ('project-id', 'analysis-id', 'run-id'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--contrast', choices=CONTROLS, default='FP', help='FP vs TN (default) or FN vs TP')
    parser.add_argument('--issue-id', action='append', default=[])
    parser.add_argument('--split-role', default='unspecified')
    parser.add_argument('--independent-unit', default='independent_id')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--resamples', type=int, default=1999, help='Monte Carlo flips per column, 199..9999')
    args = parser.parse_args(argv)
    for value in (args.project_id, args.analysis_id, args.run_id, args.split_role,
                  args.independent_unit, *args.issue_id):
        if not re.fullmatch(r'\w[\w.-]{0,63}', value):
            parser.error('use short identifiers for project, run, analysis, split, unit and issues')
    if len(args.issue_id) > 16 or len(set(args.issue_id)) != len(args.issue_id):
        parser.error('supply at most 16 distinct issues')
    if (not re.fullmatch(r'[\w./-]{1,256}', args.source_ref)
            or any(x in ('', '.', '..') for x in args.source_ref.split('/'))):
        parser.error('expected a project-relative source reference')
    if not (0 <= args.seed < 2**32 and 199 <= args.resamples <= 9999):
        parser.error('use an unsigned 32-bit seed and 199..9999 resamples')
    return args


def records(raw):
    for line in io.StringIO(raw.decode('utf-8-sig'), newline=''):
        if len(line) > 4096:
            raise ValueError('CSV line exceeds 4096 characters')
        yield [v.strip() for v in next(csv.reader([line], strict=True))]


def read_activations(args):
    if not args.input.is_file():
        raise ValueError('expected a local CSV file')
    with args.input.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('input exceeds 2 MiB')
    records_in = records(raw)
    header = next(records_in, [])
    columns = [c for c in header if c not in FIELDS]
    if (len(set(header)) != len(header) or not FIELDS <= set(header)
            or not 1 <= len(columns) <= MAX_COLUMNS or any(
                not re.fullmatch(r'(?:feature|neuron|concept)_\w[\w.-]{0,47}', c) for c in columns)):
        raise ValueError('invalid or duplicate fields, supply 1..16 named activation columns')
    groups, seen = {}, set()
    error, control = args.contrast, CONTROLS[args.contrast]
    for i, values in enumerate(records_in, 1):
        if i > MAX_ROWS:
            raise ValueError(f'input exceeds {MAX_ROWS} rows')
        if len(values) != len(header):
            raise ValueError(f'wrong number of fields at line {i+1}')
        row = dict(zip(header, values))
        if row['is_example'] != str(args.example).lower():
            raise ValueError('is_example must match --example on every row')
        sample, unit, outcome = row['sample_id'], row['independent_id'], row['outcome']
        if any(not value or len(value) > 128 or not value.isprintable() for value in (sample, unit)):
            raise ValueError('invalid or missing sample_id or independent_id')
        if sample in seen:
            raise ValueError('duplicate sample_id')
        seen.add(sample)
        if outcome not in ('TP', 'TN', 'FP', 'FN'):
            raise ValueError('expected TP, TN, FP or FN')
        try:
            vector = [float(row[c]) for c in columns]
        except ValueError:
            raise ValueError(f'missing or nonnumeric activation at line {i+1}') from None
        if any(not math.isfinite(x) or abs(x) > 1e12 for x in vector):
            raise ValueError('expected finite activations with magnitude at most 1e12')
        if outcome in (error, control):
            groups.setdefault(unit, ([], []))[int(outcome == control)].append(vector)
    matched = [groups[key] for key in sorted(groups) if all(groups[key])]
    if not matched:
        raise ValueError('no independent unit contains both selected outcomes')
    return columns, matched, len(groups), sha256(raw).hexdigest()


def flip_test(deltas, args, budget):
    """Two-sided paired sign flips under symmetry, eliminating redundant zero signs."""
    if len(deltas) < 2:
        return None, 'insufficient', 0
    values = [v for v in deltas if v != 0]
    n = len(values)
    exact = n <= EXACT_LIMIT
    draws = 2**n if exact else args.resamples
    if n * draws > budget:
        raise ValueError(f'exceeds {MAX_DRAWS} sign draws, reduce columns or --resamples')
    observed = abs(math.fsum(values))
    rng = random.Random(args.seed)
    extreme = 0
    for j in range(draws):
        signs = j if exact else rng.getrandbits(n)
        simulated = abs(math.fsum(-x if signs & (1 << i) else x for i, x in enumerate(values)))
        extreme += simulated >= observed
    if exact:
        return extreme / draws, 'exact', draws
    return (extreme + 1) / (draws + 1), 'monte_carlo', draws


def holm(rows):
    """Control family-wise error across all activation columns of this contrast."""
    running = 0.0
    for index, row in enumerate(sorted(rows, key=lambda r: r['p_value'])):
        running = max(running, (len(rows) - index) * row['p_value'])
        row['p_adjusted'] = min(1.0, running)


def analyze(args):
    columns, matched, eligible, digest = read_activations(args)
    contrast = f'{args.contrast} − {CONTROLS[args.contrast]}'
    rows, probes = [], []
    n, budget = len(matched), MAX_DRAWS
    for k, column in enumerate(columns):
        def unit_mean(observations):
            return math.fsum(v[k] for v in observations) / len(observations)
        deltas = [unit_mean(errors) - unit_mean(successes) for errors, successes in matched]
        delta = math.fsum(deltas) / n
        p, method, draws = flip_test(deltas, args, budget)
        budget -= draws * sum(x != 0 for x in deltas)
        rows.append(dict(column=column, kind=column.split('_', 1)[0] + '_activation',
                         contrast=contrast, eligible=eligible, matched=n, coverage=n/eligible,
                         mean_difference=delta, direction='higher' if delta > 0 else 'lower' if delta < 0 else 'equal',
                         positive=sum(x > 0 for x in deltas), negative=sum(x < 0 for x in deltas),
                         tied=deltas.count(0), p_value=p, p_adjusted=None, test=method, draws=draws))
    if n >= 2:
        holm(rows)
    for i, row in enumerate(rows, 1):
        method = {'exact':'穷举符号翻转', 'monte_carlo':'随机符号翻转', 'insufficient':'仅描述'}[row['test']]
        p_label = '独立单位不足，未检验' if n < 2 else f"Holm 校正 p = {row['p_adjusted']:.5g}"
        probes.append(dict(id=f'probe{i:03d}', kind=row['kind'], target=row['column'],
                           status='completed', method=f'单位内均值配对，{method}', source_refs=[args.source_ref],
                           summary=f"{contrast}，匹配 {n}/{eligible} 个独立单位，等权均差 {row['mean_difference']:+.6g}。"
                                   f"{p_label}。只描述所选样本中的关联，不能据此推断因果。"))
    limitations = ['仅比较同一真实类别内的错误与正确样本。单位间独立和零假设下差值符号可交换需另行核实。',
                   'Holm 校正仅覆盖本次对比的全部输入列。探索性关联无法证明模型依赖该激活。']
    if n < eligible:
        limitations.append('仅纳入同时观测到两类结果的单位。未匹配的单位可能存在系统差异。')
    if n < 10:
        limitations.append('已匹配的独立单位少于 10 个，估计可能不稳定。')
    return dict(project_id=args.project_id, is_example=args.example, id=args.analysis_id,
                run_id=args.run_id, level='instance', issue_ids=args.issue_id,
                status='completed' if n == eligible and n >= 2 else 'partial',
                split_role=args.split_role, independent_unit=args.independent_unit,
                population=f'输入表中出现 {args.contrast} 或 {CONTROLS[args.contrast]} 的独立单位',
                selection_rule='同一单位内分别取错误、正确样本均值，再对配对差值等权平均。',
                evidence_refs=[args.source_ref], input_sha256=digest, probes=probes,
                activation_contrasts=rows, limitations=limitations,
                permutation=dict(alternative='two-sided', correction='Holm', seed=args.seed,
                                 exact_max_nonzero=EXACT_LIMIT, resamples=args.resamples))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    args = parse_args(parser, argv)
    try:
        result = analyze(args)
    except (OSError, UnicodeError, csv.Error):
        parser.error('cannot read input as UTF-8 CSV')
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
