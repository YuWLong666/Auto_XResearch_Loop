"""Convert a reviewed study to ONE bounded run diagnosis. No project or ledger writes."""
import hashlib
import json
import re

import xai_lab as lab


def fingerprint(data):
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf8')).hexdigest()


def reference(value):
    if not (isinstance(value, str) and 0 < len(value) <= 256 and
            (re.fullmatch(r'artifact:[\w-][\w.-]*', value)
             or (re.fullmatch(r'[\w./-]+', value) and
                 not any(p in ('', '.', '..') for p in value.split('/'))))):
        raise ValueError('Expected project-relative evidence path or artifact ID')
    return value


def diagnosis(spec, packet, analysis_id, run_id):
    """Recompute from the study and original packet. Never trust supplied review decisions."""
    for token in (analysis_id, run_id):
        lab.check(isinstance(token, str) and re.fullmatch(r'[\w-][\w.-]{0,79}', token),
                  'Expected --analysis-id and --run-id')
    result = lab.review(spec, packet)
    lab.check(result['priorities'], 'Nothing to export. Keep the study as a design.')
    ident = result['identity']
    for name, value in ident.items():
        if name != 'seed':
            lab.check(len(value) <= 256 and not any(ord(c) < 32 for c in value),
                      'Use short single-line study labels')
    rows = []
    refs = []
    partial = bool(result['uncovered'] or result['outstanding'])
    for advice in result['priorities']:
        method = advice['method']
        r = result['evidence'][method]
        lab.check(r.get('run', run_id) == run_id, 'Split studies by run before exporting')
        ref = reference(r['ref'])
        if ref not in refs:
            refs.append(ref)
        measured = r['status'] == 'measured'
        if measured:
            coverage = f"{r['n']}/{r['eligible']}"
            interval = r['ci']
            bounds = f"[{interval[0]:+.5g}, {interval[1]:+.5g}]" if interval else '未提供'
            summary = (f"{r['metric']} · 有利方向均差 {r['effect']:+.5g} ({r['scale']}) · "
                       f"区间 {bounds} · 覆盖 {coverage} · 对照 {r['control']}")
            if 'better' in r:
                summary += f" · 改善 {r['better']} / 持平 {r['tie']} / 退化 {r['worse']}"
            partial |= r['n'] < r['eligible']
        else:
            partial = True
            summary = r['status'] + ' · ' + r['reason']
        status = 'completed' if measured else 'failed' if r['status'] == 'failed' else 'partial'
        rows.append(dict(id='lab_'+method, kind='lab_review', status=status, method=method,
                         target=ident['target'], source_refs=[ref], summary=summary,
                         action=advice['action'], reason=advice['why'], control=advice['control'],
                         next_experiment=advice['next_experiment'], limitation=advice['limit']))
    result_info = dict(identity=ident, study_sha256=fingerprint(spec), packet_sha256=fingerprint(packet),
                       uncovered=result['uncovered'], outstanding=result['outstanding'],
                       execution_requested=False, adopted=False)
    record = dict(id=analysis_id, project_id=ident['project'], run_id=run_id,
                  is_example=result['simulation'], level='instance', independent_unit=ident['unit'],
                  population=ident['study'], split_role=ident['scope'], lab_review=result_info,
                  evidence_refs=refs, probes=rows, status='partial' if partial else 'completed',
                  critical=any(p['action']=='investigate_harm' for p in rows))
    # Report accidental edits to the aggregate, not an authenticity guarantee.
    result_info['record_sha256'] = fingerprint(record)
    validate(record)
    return record


def validate(record):
    meta = record.get('lab_review')
    lab.check(isinstance(meta, dict) and meta.get('execution_requested') is False
              and meta.get('adopted') is False, 'Invalid lab review metadata')
    ident = meta.get('identity')
    lab.check(isinstance(ident, dict) and set(ident)==set(lab.FIELDS)
              and ident['project']==record.get('project_id')
              and ident['scope']==record.get('split_role') and ident['scope'] in lab.SCOPE
              and (ident['scope']=='simulation') is record.get('is_example')
              and ident['unit']==record.get('independent_unit')
              and ident['study']==record.get('population'), 'Lab review identity mismatch')
    lab.check(lab.names(meta.get('uncovered')) and lab.names(meta.get('outstanding')),
              'Invalid lab review gaps')
    rows = record.get('probes')
    lab.check(isinstance(rows, list) and rows and all(
        isinstance(r, dict) and r.get('kind')=='lab_review' and
        all(lab.string(r.get(k)) and len(r[k])<=1024 for k in
            ('method','target','action','summary','control','reason','next_experiment','limitation'))
        for r in rows), 'Missing or oversized lab review fields')
    content = dict(record, lab_review={k:v for k,v in meta.items() if k!='record_sha256'})
    lab.check(meta.get('record_sha256')==fingerprint(content), 'Lab review changed. Re-export the study.')
