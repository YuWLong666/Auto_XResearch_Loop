"""Aggregate two independent binary multilabel reviews; keep the CSVs at source.

python3 -B xai_blind.py A.csv B.csv [--model predictions.csv] [--fields crack,scratch]

Each sheet has one row per case. Labels take 0, 1 or blank (unobserved).
uncertain=1 abstains on the whole row, including any entered labels.
Blank uncertain means no explicit abstention, never a negative label.
Exclude notes and free-form other by default. A model sheet can omit those
columns. Freeze the fields and model thresholds before opening the reviews.
Independent reviewers and the blindness of the task require external checks.
Optional is_example (true/false) must be uniform across all sheets when used.
Omitting it leaves provenance unknown. Completion bounds vary all missing
model predictions over both labels within the consensus subset. Precision
bounds condition on at least one predicted positive. These are sensitivity
limits, not sampling intervals. No reviewer disagreements are imputed.

Output contains aggregate statistics only. Exit 3 for no paired observations,
2 for invalid input, 0 for computable statistics. No exit code confers approval.
"""
import argparse
import csv
import json
from pathlib import Path

META = {"case", "uncertain", "notes", "other", "is_example"}


def _ratio(a, b):
    return a / b if b else None


def _sheet(path, fields, ignore):
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, strict=True)
        columns = [c.strip() for c in next(rows, [])]
        if ("case" not in columns or not all(columns)
                or len(columns) != len(set(columns))):
            raise ValueError("Each CSV needs case and unique nonempty column names")
        if fields is None:
            fields = [c for c in columns if c not in META and c not in ignore]
        if not fields or not set(fields).issubset(columns):
            raise ValueError("Missing label fields")
        entries = {}
        marker = None
        for row in rows:
            if len(row) != len(columns):
                raise ValueError("Ragged CSV row")
            data = dict(zip(columns, (value.strip() for value in row)))
            key = data["case"]
            if not key or key in entries or row[columns.index("case")] != key:
                raise ValueError("Duplicate, blank or whitespace-padded case")
            if "is_example" in data:
                value = data["is_example"].lower()
                if value not in ("true", "false") or (marker is not None and value != marker):
                    raise ValueError("Use a single true/false is_example marker across all rows")
                marker = value
            if any(data.get(c, "") not in ("0", "1", "") for c in [*fields, "uncertain"]):
                raise ValueError("All labels and uncertain must be 0, 1 or blank")
            entries[key] = (data.get("uncertain") == "1",
                            {c: int(data[c]) if data[c] else None for c in fields})
        if not entries:
            raise ValueError("Empty case list")
        return fields, entries, marker


def _completion_bounds(tp, fp, missing_pos, missing_neg, positives):
    """Sharp marginal limits over all binary completions of unscored model cells."""
    predicted = tp + fp
    if predicted:
        precision = [tp / (predicted + missing_neg),
                     (tp + missing_pos) / (predicted + missing_pos)]
    elif missing_pos or missing_neg:
        precision = [0.0 if missing_neg else 1.0, 1.0 if missing_pos else 0.0]
    else:
        precision = None
    recall = [tp / positives, (tp + missing_pos) / positives] if positives else None
    return dict(precision_if_defined=precision, precision_may_be_undefined=not predicted,
                recall=recall)


def _summarize(counts, with_model):
    # Cells ordered by reviewer A then B. Compute kappa with integer counts
    # until the final division. If both raters are constant and equal, it
    # is undefined even when the observed agreement is 100%.
    a, b, c, d = counts["table"]
    n = a+b+c+d
    expected_num = (a+b)*(a+c) + (c+d)*(b+d)
    result = dict(eligible=counts["eligible"], paired=n,
                  paired_coverage=_ratio(n, counts["eligible"]),
                  abstained_either=counts["abstained"], blank_without_abstention=counts["blank"],
                  a0b0=a, a0b1=b, a1b0=c, a1b1=d, agreed=a+d,
                  agreement=_ratio(a+d, n), expected_agreement=_ratio(expected_num, n*n),
                  kappa=_ratio((a+d)*n-expected_num, n*n-expected_num))
    if with_model:
        tn, fp, fn, tp = counts["model"]
        valid = tn+fp+fn+tp
        result["model_vs_consensus"] = dict(
            eligible=a+d, scored=valid, coverage=_ratio(valid, a+d),
            abstained=counts["model_abstained"], blank=counts["model_blank"],
            tn=tn, fp=fp, fn=fn, tp=tp,
            precision=_ratio(tp, tp+fp), precision_denominator=tp+fp,
            recall=_ratio(tp, tp+fn), recall_denominator=tp+fn,
            consensus_positives=d, unscored_positives=d-tp-fn, unscored_negatives=a-tn-fp,
            scored_fraction_of_all_cells=_ratio(valid, counts["eligible"]),
            completion_bounds=_completion_bounds(tp, fp, d-tp-fn, a-tn-fp, d))
    return result


def analyze(a, b, model=None, *, fields=None, ignore=()):
    """Return aggregate complete-pair estimates; an empty cell remains unknown."""
    if isinstance(ignore, str):
        ignore = (ignore,)
    ignore = tuple(ignore)
    if isinstance(fields, str):
        fields = [fields]
    if fields is not None and (not fields or len(set(fields)) != len(fields)
            or set(fields) & (set(ignore) | (META - {"other"}))):
        raise ValueError("Invalid, repeated or reserved field")
    if set(ignore) & {"case", "uncertain"}:
        raise ValueError("case and uncertain have fixed roles")
    paths = [Path(a), Path(b)]
    if model is not None:
        paths.append(Path(model))
    if any(p.samefile(q) for i, p in enumerate(paths) for q in paths[:i]):
        raise ValueError("Use distinct files for each reviewer and model")
    sheets = [_sheet(p, fields, ignore) for p in paths]
    labels, first, marker = sheets[0]
    if any(flag != marker for _, _, flag in sheets[1:]):
        raise ValueError("is_example must agree across reviewers and model")
    if any(set(names) != set(labels) or rows.keys() != first.keys()
           for names, rows, _ in sheets[1:]):
        raise ValueError("Label or case sets differ")
    entries = [rows for _, rows, _ in sheets]
    with_model = model is not None
    coverage = {}
    for role, sheet in zip(("reviewer_a", "reviewer_b", "model"), entries):
        abstain = sum(refused for refused, _ in sheet.values())
        observed = [sum(value is not None for value in values.values())
                    for refused, values in sheet.values() if not refused]
        total = len(sheet)*len(labels)
        coverage[role] = dict(abstained_cases=abstain, blank_cases=observed.count(0),
                              complete_cases=observed.count(len(labels)),
                              observed_cells=sum(observed), cell_coverage=sum(observed)/total)

    def count(names):
        acc = dict(eligible=len(first)*len(names), table=[0]*4, abstained=0,
                   blank=0, model=[0]*4, model_abstained=0, model_blank=0)
        for key, (ra, va) in first.items():
            rb, vb = entries[1][key]
            for label in names:
                x, y = va[label], vb[label]
                if ra or rb:
                    acc["abstained"] += 1
                elif x is None or y is None:
                    acc["blank"] += 1
                else:
                    acc["table"][2*x+y] += 1
                    if x == y and with_model:
                        refused, pred = entries[2][key]
                        if refused:
                            acc["model_abstained"] += 1
                        elif pred[label] is None:
                            acc["model_blank"] += 1
                        else:
                            acc["model"][2*x+pred[label]] += 1
        return _summarize(acc, with_model)

    pooled = count(labels)
    by_label = {name: count([name]) for name in labels}
    status = ("awaiting_pairs" if not pooled["paired"] else
              "partial" if pooled["paired"] < pooled["eligible"] else "measured")
    report = dict(status=status, cases=len(first), labels=len(labels), coverage=coverage,
                  is_example=None if marker is None else marker == "true",
                  pooled_cells=pooled, by_label=by_label, kappa_undefined_labels=sum(
                      row["kappa"] is None for row in by_label.values()),
                  unit="case x label; pooled cells are dependent within case",
                  interpretation="Agreement is descriptive. Reviewer independence requires separate verification.")
    if with_model:
        report["completion_scope"] = (
            "Binary completions of missing predictions on consensus cells only. "
            "Precision requires a predicted positive. These are sensitivity limits, not confidence intervals.")
        m = pooled["model_vs_consensus"]
        report["model_status"] = ("no_consensus" if not m["eligible"] else
                                  "no_predictions" if not m["scored"] else
                                  "partial" if m["scored"] < m["eligible"] else "measured")
    return report


def _columns(value):
    fields = [label.strip() for label in value.split(",")]
    if not all(fields):
        raise argparse.ArgumentTypeError("Empty column name")
    return fields


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("a")
    cli.add_argument("b")
    cli.add_argument("--model")
    cli.add_argument("--fields", type=_columns, help="Explicit comma-separated labels")
    cli.add_argument("--ignore", type=_columns, default=(), help="Additional metadata columns")
    args = cli.parse_args(argv)
    try:
        result = analyze(**vars(args))
    except (OSError, UnicodeError, csv.Error):
        cli.error("Cannot read UTF-8 CSV input")
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 3 if result["status"] == "awaiting_pairs" else 0


if __name__ == "__main__":
    raise SystemExit(main())
