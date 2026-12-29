"""Project-bound evidence packets, reviewed XAI proposals and local strategy history."""
import fcntl
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import campaign
import feedback
import interpretability
import xai_review
import literature
import onboarding
from report_store import MAX_INPUT_BYTES, contained, read_record, signature

STATE = 'Summary_Plan/Interpretability/director.json'
ROLE_SPEC = 'references/xai_director.md'
DIAGNOSTICS = 'results/summaries/interpretability.json'
INPUT_PATHS = {'Summary_Plan/summary.json': 'summary', DIAGNOSTICS: 'interpretability',
               'Summary_Plan/Problems/issues.json': 'issues', 'Summary_Plan/Next/plan.json': 'plan',
               'Summary_Plan/Literature/literature.json': 'literature'}
RECIPIENTS = ('director', 'knowledge_director', 'planner', 'analyst', 'engineer', 'auditor',
              'search_router', 'literature_searcher', 'evidence_synthesizer')


def digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(encoded.encode()).hexdigest()


def required_text(row, *keys):
    if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip() for k in keys):
        raise ValueError('Required text fields: ' + ', '.join(keys))


def read_state(root, project_id):
    path = contained(root, STATE)
    if not path.exists():
        return dict(schema_version=1, project_id=project_id, revision=0, active_strategy=None, reviews=[])
    state = read_record(path)
    if (state.get('schema_version') != 1 or state.get('project_id') != project_id
            or not isinstance(state.get('reviews'), list) or state.get('revision') != len(state['reviews'])):
        raise ValueError('XAI director history identity/revision mismatch')
    return state


def view(state):
    reviews = state['reviews']
    return dict(revision=state['revision'], active_strategy=state['active_strategy'],
                latest_source_time=reviews[-1].get('source_time') if reviews else None,
                latest_mode=reviews[-1]['mode'] if reviews else None,
                latest_review=reviews[-1]['review'] if reviews else None)


def evidence_inputs(root):
    def read(ref, fallback=None):
        path = contained(root, ref)
        if fallback is not None and not path.exists():
            return fallback
        return read_record(path)

    summary = read('Summary_Plan/summary.json')
    project = summary['project_id']
    diagnostics = read(DIAGNOSTICS, interpretability.empty())
    intake = read('configs/onboarding.json', {})
    if intake and intake.get('project_id') != project:
        raise ValueError('Mismatched project in XAI intake')
    contract = {k: intake.get(k) for k in ('goal', 'resources', 'scope_ref', 'protocol_ref')}
    sources = dict(contract=contract, summary=summary, issues=read('Summary_Plan/Problems/issues.json'),
                   plan=read('Summary_Plan/Next/plan.json'), interpretability=diagnostics,
                   literature=read('Summary_Plan/Literature/literature.json', literature.empty(project)))
    if sources['literature'].get('project_id') != project:
        raise ValueError('Mismatched project in XAI literature input')
    identity_errors=xai_review.check_identity(diagnostics,summary)
    if identity_errors:
        raise ValueError(identity_errors[0])
    errors = interpretability.validate(diagnostics, {r['id'] for r in summary['runs']},
                                       {i['id'] for i in sources['issues']})
    if not errors:
        for analysis in diagnostics.get('analyses',[]):
            errors.extend(xai_review.check_extra(analysis))
    if errors:
        raise ValueError('Invalid XAI diagnostic evidence: ' + ', '.join(errors[:4]))
    concerns = []
    for path in sorted(contained(root, 'Summary_Plan/Feedback').glob('*.json')):
        record = read(str(path.relative_to(root)))
        if not isinstance(record, dict) or 'draft' not in record:
            continue
        draft = record['draft']
        if draft.get('project_id') != project:
            raise ValueError('Mismatched XAI planning feedback project')
        relevant = [i for i in draft.get('items', []) if i.get('diagnostic_request') or i.get('evidence_context')]
        response = record.get('response')
        # Ignore delivery of this role's own proposals. A reviewer's response is new input.
        if draft.get('xai_review_id'):
            relevant = []
        if relevant or (response and draft.get('xai_review_id')):
            concerns.append(dict(id=draft['draft_id'], revision=draft['revision'], issues=relevant,
                                 concern=draft.get('preferences', {}).get('concern'), response=response))
    sources['feedback'] = concerns
    sources['role'] = literature.xai_role(root)
    sources['referenced_evidence'] = evidence_signatures(root, sources)
    return sources


def evidence_value(key, value):
    """Ignore bookkeeping only at known record boundaries. Preserve scientific status changes."""
    def record(row, *ignore, equivalent=()):
        data = {k:v for k,v in row.items() if k not in ('source_time', 'generated_at', *ignore)}
        if data.get('status') in equivalent:
            data['status'] = equivalent[0]
        return data

    if key == 'issues':
        return [record(r, 'owner', equivalent=('open','investigating')) for r in value]
    if key == 'plan':
        return [record(r, 'owner', equivalent=('accepted','running')) for r in value]
    if key == 'feedback':
        return [dict(entry, response=record(entry['response'], 'reviewed_source_time'))
                if entry.get('response') else entry for entry in value]
    if key == 'summary':
        return dict(record(value), runs=[record(r, equivalent=('running','submitted','pending','queued'))
                                         for r in value['runs']])
    if key == 'interpretability':
        return dict(record(value), analyses=[record(a) for a in value.get('analyses', [])])
    if key == 'literature':
        # A routing-only question generated from this very diagnosis is not a new result.
        # Keep manual questions, readings, hits, partial evidence and every actual synthesis.
        requests = [record(r) for r in value['requests']
                    if not (r.get('trigger')=='evidence_review' and not r.get('paper_ids')
                            and not r.get('search',{}).get('query_log')
                            and r.get('search',{}).get('status') in ('not_requested','planned','running')
                            and r.get('synthesis',{}).get('status')=='pending')]
        for request in requests:
            if request.get('search'):
                request['search'] = record(request['search'], equivalent=('planned','running'))
        return dict(record(value), requests=requests)
    if key is None and isinstance(value, dict):
        return record(value)
    return value


def evidence_signature(root, path):
    """Retain the exact file hash for frozen trials and a separate digest for wake-ups."""
    if path.suffix.lower() != '.json':
        return signature(path)
    with path.open('rb') as stream:
        raw = stream.read(1024*1024+1)
    if len(raw) > 1024*1024:
        raise ValueError('XAI source exceeds small evidence limit')
    result = dict(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    key = INPUT_PATHS.get(path.resolve().relative_to(root.resolve()).as_posix())
    try:
        data = json.loads(raw)
        result['evidence_sha256'] = digest(evidence_value(key, data))
        if isinstance(data, dict) and data.get('is_example') is True:
            result['is_example'] = True
    except (ValueError, RecursionError):
        result['invalid_json'] = True
    return result


def evidence_signatures(root, sources):
    refs = set()
    def visit(item):
        if isinstance(item, list):
            for child in item:
                visit(child)
        elif isinstance(item, dict):
            for key, child in item.items():
                if key in ('scope_ref','protocol_ref','acceptance_ref','source_refs','evidence_refs',
                           'source_ref','result_ref','read_refs'):
                    for ref in child if isinstance(child, list) else [child]:
                        if isinstance(ref, str):
                            refs.add(ref.split('#')[0])
                elif key not in ('samples', 'assets'):
                    visit(child)
    visit(sources)
    sizes = 0
    signatures = {}
    inspected = 0
    for ref in sorted(refs):
        relative = Path(ref)
        if (relative.is_absolute() or '..' in relative.parts or '://' in ref or ref == STATE
                or relative.suffix.lower() not in ('.json','.md','.csv','.txt','.tsv','.yaml','.yml')
                or relative.name in ('report_manifest.json','research_system.json','CURRENT.md','CATALOG.md')
                or relative.parts[:2] == ('Summary_Plan','Feedback')):
            continue
        path = contained(root, ref)
        if not path.is_file():
            signatures[ref] = 'missing'
            continue
        size = path.stat().st_size
        if size == 0:
            signatures[ref] = 'empty'
            continue
        if inspected >= 128 or size > 1024*1024 or sizes + size > 8*1024*1024:
            signatures[ref] = dict(uninspected=True, size=size, mtime_ns=path.stat().st_mtime_ns)
            continue
        observed = evidence_signature(root, path)
        if observed.get('is_example') or observed.get('invalid_json'):
            signatures[ref] = dict(status='example' if observed.get('is_example') else 'invalid_json',
                                   digest=observed.get('evidence_sha256', observed['sha256']))
        else:
            signatures[ref] = observed.get('evidence_sha256', observed)
        sizes += size
        inspected += 1
    return signatures


def support_stamp(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def sample_support(root, ref, previous, remaining):
    """Rehash changed small sources. Record a visible gap if the read budget is spent."""
    try:
        path = contained(root, ref)
        if not path.is_file():
            return {'status':'missing'}
        stamp = support_stamp(path)
        if previous.get('stamp') == stamp and 'sha256' in previous:
            return previous
        size = stamp[2]
        if not 0 < size <= 1024*1024 or size > remaining[0]:
            return {'status':'uninspected','stamp':stamp}
        remaining[0] -= size
        content = evidence_signature(root, path)
        if support_stamp(path) != stamp:
            return {'status':'changed_while_reading','stamp':stamp}
        return dict(stamp=stamp, **content)
    except (OSError,ValueError):
        return {'status':'inaccessible'}


def support_checkpoint(root, state):
    baseline = state.get('observed_support', {})
    seen = {}
    changes = {}
    remaining = [8*1024*1024]
    for ref, previous in baseline.items():
        current = sample_support(root,ref,previous,remaining)
        seen[ref] = current
        old_id = previous.get('evidence_sha256') or previous.get('sha256') or previous
        new_id = current.get('evidence_sha256') or current.get('sha256') or current
        if previous.get('sha256') and current.get('sha256') == previous['sha256']:
            continue
        if old_id != new_id:
            changes[ref] = new_id
    # Enrolling newly used sources when a review commits does not itself change the input epoch.
    epoch = state.get('support_epoch')
    if changes:
        epoch = digest([epoch, changes])
    return seen, epoch, changes


def freeze_support(root, review):
    refs = set(review['evidence_refs'])
    change = review.get('strategy_change') or {}
    if not isinstance(change, dict):
        raise ValueError('XAI strategy change must be an object')
    if change.get('action') == 'promote':
        required_text(change, 'confirmation_ref')
        ref = change['confirmation_ref']
        confirmation = onboarding.read_json(small_file(root,ref))
        required_text(confirmation, 'development_ref', 'evaluation_ref', 'reviewer_receipt_ref')
        refs.update([ref,confirmation['development_ref'],confirmation['evaluation_ref'],
                     confirmation['reviewer_receipt_ref']])
        witness = onboarding.read_json(small_file(root,confirmation['reviewer_receipt_ref']))
        required_text(witness, 'invocation_ref')
        refs.add(witness['invocation_ref'])
    frozen = {}
    remaining = [8*1024*1024]
    derived = {STATE, 'Summary_Plan/Interpretability/CURRENT.md',
               'results/summaries/report_manifest.json', 'results/summaries/research_system.json'}
    for ref in sorted(refs):
        canonical = contained(root,ref).resolve().relative_to(root.resolve()).as_posix()
        if canonical in derived or canonical.startswith('htmls/research_system/'):
            raise ValueError('Reference the underlying evaluation evidence in place of a derived XAI report')
        observation = sample_support(root,ref,{},remaining)
        if 'sha256' not in observation:
            raise ValueError('XAI review needs stable small evidence within its 8 MiB registration budget: '+ref)
        frozen[ref] = observation
    return frozen


def snapshot(sources, question=None, support_epoch=None):
    signatures = {key:digest(evidence_value(key, value)) for key, value in sources.items()}
    if support_epoch is not None:
        signatures['review_support'] = support_epoch
    if question is not None and (not isinstance(question, str) or not question.strip()):
        raise ValueError('A supplied XAI review question must contain text')
    identity = dict(signatures=signatures, question=question) if question is not None else signatures
    return digest(identity), signatures


def compact(rows, path, omissions, name):
    # Keep a bounded recent window. Full records can be requested selectively by ID.
    selected = []
    used = 0
    shortened = 0
    for row in reversed(rows[-12:]):
        size = len(json.dumps(row, ensure_ascii=False))
        if size > 2400:
            fields = ('id','status','run_id','method','question','title','action','recommendation','text')
            row = {k: row[k][:160] for k in fields if isinstance(row.get(k),str)}
            row['details_ref'] = path
            shortened += 1
            size = len(json.dumps(row, ensure_ascii=False))
        if selected and used + size > 4800:
            break
        selected.append(row)
        used += size
    if len(selected) < len(rows) or shortened:
        omissions[name] = dict(total=len(rows), included=len(selected), summarized=shortened, details_ref=path)
    return list(reversed(selected))


def compact_analyses(rows, omissions):
    """Keep measured counterexamples and coverage visible even outside the recent window."""
    def size(obj):
        return len(json.dumps(obj, ensure_ascii=False))

    def priority(row):
        return row.get('critical') is True or row.get('priority') in ('critical', 'high')

    def rank(item):
        index, a = item
        pairs = a.get('paired_evidence', [])
        patterns = a.get('failure_patterns', [])
        return (priority(a) or any(map(priority, pairs)) or any(map(priority, patterns)),
                any(p['worsened'] > p['improved'] for p in pairs),
                bool(patterns) or any(p['worsened'] for p in pairs),
                bool(pairs or a.get('counts')), index)

    def shorten(row, budget):
        # Preserve IDs and references verbatim. Truncated text is marked and traceable.
        def fields(obj, keys):
            nested = {'threshold':('value','selected_on','rule'), 'effect':('estimate','estimand','unit'),
                      'interval':('target','method','lower','upper','level'),
                      'correctness_transition':('baseline_wrong',)}
            data = {}
            for k in keys:
                if k not in obj:
                    continue
                value = obj[k]
                if k in nested and isinstance(value, dict):
                    value = fields(value, nested[k])
                elif k in ('issue_ids','source_refs','evidence_refs'):
                    value = value[:1]
                elif isinstance(value, str) and len(value)>96 and k not in ('id','run_id','baseline_run_id'):
                    value = value[:96]+'…'
                data[k] = value
            return data

        result = fields(row, ('id','run_id','level','status','population','split_role','counts','positive_label',
                              'metrics','threshold','issue_ids','evidence_refs','critical','priority'))
        groups = ('paired_evidence','failure_patterns','probes')
        result['details_ref'] = DIAGNOSTICS
        result['totals'] = {k:len(row[k]) for k in groups if row.get(k)}
        pairs = row.get('paired_evidence', [])
        # Keep a counterexample alongside the widest comparison on each axis.
        def attention(p):
            return (priority(p), p['worsened'] > p['improved'], p['statistics']['worsening_rate'] or 0)
        leaders = [max(pairs, key=attention, default=None)]
        for axis in ('performance','interpretability'):
            leaders.append(max((p for p in pairs if p['outcome']==axis), key=lambda p:p['eligible'], default=None))
        ordered = sorted(pairs, key=lambda p:(p in leaders, attention(p)), reverse=True)
        patterns = sorted(row.get('failure_patterns', []), key=priority, reverse=True)
        pattern_keys = ('id','label','rule','numerator','denominator','unit','split_role','source_refs','critical','priority')
        for k, candidates, keys in (
                ('failure_patterns', patterns[:1], pattern_keys),
                ('paired_evidence', ordered, ('id','outcome','metric','direction','population','unit','independent_unit',
                    'scope_kind','n_independent','pairing_rule','sampling','split_role','baseline_run_id','improved','tied','worsened','eligible',
                    'statistics','effect','interval','correctness_transition','source_refs','priority','critical')),
                ('failure_patterns', patterns[1:], pattern_keys),
                ('probes', row.get('probes', []), ('id','kind','status','method','target','summary','source_refs'))):
            for item in candidates:
                records = result.setdefault(k, [])
                records.append(fields(item, keys))
                if size(result) > budget:
                    records.pop()
                    break
        return result

    selected = {}
    remaining = 4800
    shortened = 0
    for index, original in sorted(enumerate(rows), key=rank, reverse=True):
        if len(selected) == 12 or remaining < 120:
            break
        row = {k:v for k,v in original.items() if k != 'samples'}
        if row.get('counts') is not None:
            row['metrics'] = interpretability.metrics(row['counts'])
        if row.get('paired_evidence'):
            row['paired_evidence'] = [dict(p, statistics=interpretability.paired_statistics(p))
                                      for p in row['paired_evidence']]
        if size(row) > remaining:
            row = shorten(row, remaining)
            if size(row) > remaining:
                continue
            shortened += 1
        selected[index] = row
        remaining -= size(row)
    if len(selected) < len(rows) or shortened:
        omissions['analyses'] = dict(total=len(rows), included=len(selected), summarized=shortened,
                                     details_ref=DIAGNOSTICS)
    return [selected[i] for i in sorted(selected)]


def revisit_time(review):
    when = review.get('revisit_at')
    if when is None and review.get('revisit_reason') is None:
        return None
    required_text(review, 'revisit_at', 'revisit_reason')
    try:
        date = datetime.fromisoformat(when.removesuffix('Z') + ('+00:00' if when.endswith('Z') else ''))
    except ValueError as e:
        raise ValueError('revisit_at needs an ISO datetime with timezone') from e
    if date.tzinfo is None or date.utcoffset() is None:
        raise ValueError('revisit_at must include a timezone')
    return date


def brief(root, question=None, *, now=None):
    sources = evidence_inputs(root)
    summary = sources['summary']
    state = read_state(root, summary['project_id'])
    role = sources['role']
    support, epoch, dirty = support_checkpoint(root,state)
    snapshot_id, signatures = snapshot(sources, question, epoch)
    latest = state['reviews'][-1] if state['reviews'] else None
    previous = latest['input_hashes'] if latest else {}
    revisit = None
    if latest:
        review = latest['review']
        when = revisit_time(review)
        if when is not None:
            due = role.get('enabled') is not False and (now or datetime.now(timezone.utc)) >= when
            revisit = dict(event_id=f"{summary['project_id']}:{review['id']}:{latest['revision']}",
                           source_review_id=review['id'], revisit_at=review['revisit_at'],
                           reason=review['revisit_reason'], due=due)
    changes = [key for key, value in signatures.items() if previous.get(key) != value]
    completed = None
    if question:
        completed = next((entry['review']['id'] for entry in reversed(state['reviews'])
                          if 'support_signatures' in entry and entry['review'].get('question') == question
                          and entry['review']['snapshot_id'] == snapshot_id), None)
    if role.get('enabled') is False:
        status = 'disabled'
    elif revisit and revisit['due']:
        status = 'review_due'
    elif (question and not completed) or (not question and (changes or (latest and 'support_signatures' not in latest))):
        status = 'review_due'
    else:
        status = 'no_new_evidence'
        if latest and not question:
            completed = latest['review']['id']
    omissions = {}
    def take(rows, path, name):
        return compact(rows, path, omissions, name)
    summary_path = 'Summary_Plan/summary.json'
    diagnostics = sources['interpretability']
    coverage = diagnostics.get('coverage', {})
    coverage_view = dict(included_run_ids=coverage.get('included_run_ids', [])[:12],
                         excluded_runs=take(coverage.get('excluded_runs', []), DIAGNOSTICS, 'excluded_runs'))
    if len(coverage.get('included_run_ids', [])) > 12:
        omissions['included_run_ids'] = dict(total=len(coverage['included_run_ids']), included=12,
                                             details_ref=DIAGNOSTICS)
    limits = []
    for ref, observed in {**sources['referenced_evidence'], **support}.items():
        if isinstance(observed, dict):
            reason = 'uninspected' if observed.get('uninspected') else observed.get('status')
            if observed.get('is_example') or observed.get('invalid_json'):
                reason = 'example' if observed.get('is_example') else 'invalid_json'
        else:
            reason = observed if observed in ('missing','empty') else None
        if reason:
            limits.append(dict(id=ref, status=reason))
    literature_doc = {key: take(sources['literature'][key], 'Summary_Plan/Literature/literature.json', key)
                      for key in ('requests','papers','uses')}
    past = [dict(id=x['review']['id'], recommendation=x['review']['recommendation'],
                 strategy_change=x['review'].get('strategy_change')) for x in state['reviews'][-12:]]
    if len(past) < len(state['reviews']):
        omissions['review_history'] = dict(total=len(state['reviews']), included=len(past), details_ref=STATE)
    return dict(project_id=summary['project_id'], role=role, role_spec=ROLE_SPEC,
                is_example=summary.get('is_example'), diagnostic_coverage=coverage_view if coverage else None,
                diagnostic_status=diagnostics['status'], diagnostic_source_time=diagnostics.get('source_time'),
                evidence_limits=take(limits, summary_path, 'evidence_limits'),
                status=status, question=question, snapshot_id=snapshot_id, changed_inputs=changes, revisit=revisit,
                completed_review_id=completed, changed_support_refs=sorted(dirty),
                unfrozen_reviews=[e['review']['id'] for e in state['reviews'] if 'support_signatures' not in e],
                current_revision=state['revision'], active_strategy=state['active_strategy'],
                scope=summary.get('scope'), contract=sources['contract'], source_time=summary.get('source_time'),
                metrics=take(summary.get('metric_definitions', []), summary_path, 'metrics'),
                runs=take(summary.get('runs', []), summary_path, 'runs'),
                conclusions=take(summary.get('conclusions', []), summary_path, 'conclusions'),
                issues=take(sources['issues'], 'Summary_Plan/Problems/issues.json', 'issues'),
                plan=take(sources['plan'], 'Summary_Plan/Next/plan.json', 'plan'),
                diagnostic_triage=xai_review.shortlist(diagnostics.get('analyses',[])),
                analyses=compact_analyses(diagnostics.get('analyses', []), omissions),
                feedback=take(sources['feedback'], 'Summary_Plan/Feedback/INBOX.md', 'feedback'),
                literature=literature_doc, previous_reviews=take(past, STATE, 'previous_reviews'),
                omitted=omissions)


def small_file(root, ref):
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError('A project-relative evidence reference is required')
    path = contained(root, ref)
    if not path.is_file() or not 0 < path.stat().st_size <= 1024 * 1024:
        raise ValueError('Expected nonempty, small local evidence or artifact receipt: ' + ref)
    return path


def links(row, field, allowed=None, nonempty=False):
    values = row.get(field, [])
    if (not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values)
            or len(values) != len(set(values)) or (nonempty and not values)
            or (allowed is not None and not set(values) <= set(allowed))):
        raise ValueError('Invalid or unknown ' + field)
    return values


def draft(review, source_time):
    exp = review.get('experiment')
    if not isinstance(exp, dict):
        raise ValueError('This XAI decision has no experiment proposal')
    required_text(exp, *feedback.TEXT_FIELDS)
    item = dict(exp, id='pln_'+review['id'], selected=True, issue_ids=exp.get('issue_ids', []),
                dependencies=exp.get('dependencies', []),
                evidence_context=dict(evidence_refs=review['evidence_refs'],
                                      run_ids=review.get('run_ids', []),
                                      observation=review['recommendation']))
    result = dict(schema_version=1, project_id=review['project_id'], draft_id='xai_'+review['id'], revision=1,
                  source_time=source_time, status='draft', execution_requested=False,
                  preferences=dict(focus='机制证据', concern=review['recommendation']),
                  xai_review_id=review['id'], literature_request_ids=review.get('literature_request_ids', []),
                  items=[item])
    return feedback.validate_draft(result, review['project_id'])


def handoff(root, ident, recipient=None):
    state = read_state(root, evidence_inputs(root)['summary']['project_id'])
    item = next((x for x in state['reviews'] if x['review']['id'] == ident), None)
    if not item:
        raise ValueError('Unknown XAI review')
    review = item['review']
    if recipient:
        if recipient not in review['recipients']:
            raise ValueError('Recipient is not addressed by this review')
        return dict(role='xai_director', recipient=recipient, review=review, revision=item['revision'],
                    source_time=item['source_time'], execution_requested=False)
    if not set(review['recipients']).intersection(('planner','engineer','analyst')):
        raise ValueError('No middle-layer experiment recipient in this review')
    return draft(review, item['source_time'])


def check_review(root, sources, review):
    project = sources['summary']['project_id']
    when = revisit_time(review)
    if when is not None and when <= datetime.now(timezone.utc):
        raise ValueError('A new revisit_at must be in the future')
    if review.get('project_id') != project or review.get('schema_version') != 1:
        raise ValueError('XAI review project/schema mismatch')
    required_text(review, 'actor', 'recommendation', 'id', 'snapshot_id', 'receipt_ref')
    if not feedback.valid_id('xai_'+review['id']):
        raise ValueError('Invalid XAI review id')
    observations = [small_file(root, ref) for ref in links(review, 'evidence_refs', nonempty=True)]
    links(review, 'recipients', RECIPIENTS, nonempty=True)
    for field, rows in [('literature_request_ids', sources['literature']['requests']),
                        ('run_ids', sources['summary']['runs']), ('plan_ids', sources['plan']),
                        ('analysis_ids', sources['interpretability']['analyses'])]:
        links(review, field, [r['id'] for r in rows])
    if review.get('experiment') is not None:
        draft(review, sources['summary'].get('source_time'))
        links(review['experiment'], 'issue_ids', [i['id'] for i in sources['issues']])
        links(review['experiment'], 'dependencies', [i['id'] for i in sources['plan']])
    receipt_path = small_file(root, review['receipt_ref'])
    receipt = onboarding.read_json(receipt_path)
    expected = dict(project_id=project, role='xai_director', review_id=review['id'],
                    actor=review['actor'], snapshot_id=review['snapshot_id'])
    if (not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in expected.items())
            or receipt.get('mode') not in ('independent','host_self_review')):
        raise ValueError('XAI role receipt identity/mode mismatch')
    invocation = small_file(root, receipt.get('invocation_ref'))
    if invocation.samefile(receipt_path):
        raise ValueError('Role invocation may not reference itself')
    if any(path.samefile(receipt_path) or path.samefile(invocation) for path in observations):
        raise ValueError('XAI evidence must be separate from the role receipt and invocation')
    return receipt


def check_evaluation(path, development, confirmation):
    """Cross-check explicit measurements. Unstructured study reports still need a human check."""
    checked = set()
    metric = confirmation['metric']

    def compare(name, value):
        if type(value) not in (int,float) or value != confirmation[name]:
            raise ValueError('Held-out evidence contradicts confirmation ' + name)
        checked.add(name)

    if path.suffix.lower() == '.json':
        report = onboarding.read_json(path)
        if report is None or report == {} or report == [] or report == '':
            raise ValueError('Missing held-out evidence')
        if development.suffix.lower() == '.json':
            prior = onboarding.read_json(development)
            if evidence_value(None, report) == evidence_value(None, prior):
                raise ValueError('Development and held-out observations are identical')
        if isinstance(report, dict):
            for name in ('project_id','strategy_id','baseline_strategy_id','metric','direction',
                         'guardrails_passed','split_role'):
                if name in report and report[name] != confirmation[name]:
                    raise ValueError('Held-out evidence contradicts confirmation ' + name)
            for name in ('estimate','baseline_estimate'):
                if name in report:
                    compare(name, report[name])
            for key, name in ((None,'estimate'), ('metrics','estimate'), ('baseline_metrics','baseline_estimate')):
                values = report if key is None else report.get(key)
                if isinstance(values, dict) and metric in values:
                    measurement = values[metric]
                    if not isinstance(measurement, dict):
                        compare(name, measurement)
                    elif 'estimate' in measurement:
                        compare(name, measurement['estimate'])
    return dict(matched_fields=sorted(checked),
                requires_independent_verification=sorted({'estimate','baseline_estimate'} - checked))


def strategy_after(root, state, review, receipt, frozen, example):
    current = state['active_strategy']
    change = review.get('strategy_change')
    if change is None:
        return current
    required_text(change, 'action', 'id')
    action, ident = change['action'], change['id']
    if not feedback.valid_id(ident):
        raise ValueError('Invalid XAI strategy id')
    previous = state['reviews']
    if action == 'rollback':
        if not current or current['id'] != ident:
            raise ValueError('Rollback must name the active strategy')
        for entry in reversed(previous):
            prior = entry['review'].get('strategy_change') or {}
            if prior.get('action') == 'promote' and prior['id'] == ident:
                return entry['strategy_before']
        raise ValueError('Active strategy has no recorded promotion')
    trials = [e for e in previous if (e['review'].get('strategy_change') or {}).get('action') == 'trial'
              and e['review']['strategy_change']['id'] == ident]
    if action == 'trial':
        required_text(change, 'rule', 'scope', 'metric', 'direction')
        if trials or change['direction'] not in ('higher','lower'):
            raise ValueError('Duplicate strategy trial or invalid direction')
        minimum = change.get('minimum_gain', 0)
        if not interpretability.finite_number(minimum) or minimum < 0:
            raise ValueError('Trial minimum_gain must be a finite nonnegative difference')
        return current
    if action != 'promote' or not trials:
        raise ValueError('Promotion needs a previously recorded trial')
    trial = trials[0]
    if any((e['review'].get('strategy_change') or {}).get('id') == ident
           and (e['review'].get('strategy_change') or {}).get('action') == 'promote' for e in previous):
        raise ValueError('This trial has already been promoted; open a new trial')
    changed_since_trial = any((e['review'].get('strategy_change') or {}).get('action') in ('promote','rollback')
                              for e in previous[trial['revision']:])
    if changed_since_trial or trial['strategy_before'] != current or receipt['mode'] != 'independent':
        raise ValueError('Strategy baseline changed or independent role review missing')
    proposal = trial['review']['strategy_change']
    confirm_path = small_file(root, change.get('confirmation_ref'))
    confirmation = onboarding.read_json(confirm_path)
    required_text(confirmation, 'reviewer', 'reviewer_receipt_ref', 'development_ref', 'evaluation_ref')
    baseline_id = current['id'] if current else None
    expected = dict(project_id=state['project_id'], strategy_id=ident, baseline_strategy_id=baseline_id,
                    metric=proposal['metric'], direction=proposal['direction'])
    if any(k not in confirmation or confirmation[k] != v for k,v in expected.items()):
        raise ValueError('Confirmation project/strategy/baseline/metric/direction mismatch')
    if (confirmation.get('split_role') not in ('held_out','independent')
            or confirmation.get('guardrails_passed') is not True
            or confirmation['reviewer'].strip() in (trial['review']['actor'].strip(), review['actor'].strip())):
        raise ValueError('Independent confirmation with satisfied guardrails required')
    dev = small_file(root, confirmation['development_ref'])
    evaluation = small_file(root, confirmation['evaluation_ref'])
    reviewer_receipt = small_file(root, confirmation['reviewer_receipt_ref'])
    trial_paths = {ref: small_file(root, ref) for ref in trial['review']['evidence_refs']}
    dev_refs = [ref for ref, path in trial_paths.items() if dev.samefile(path)]
    dev_hash = frozen[confirmation['development_ref']]['sha256']
    if not any(trial.get('support_signatures', {}).get(ref,{}).get('sha256') == dev_hash for ref in dev_refs):
        raise ValueError('Trial development evidence changed or has no frozen signature; start a fresh trial')
    held_out = frozen[confirmation['evaluation_ref']]
    if not example and any(obj.get('is_example') is True for obj in frozen.values()):
        raise ValueError('Example data cannot confirm a real strategy')
    if any(evaluation.samefile(path) for path in trial_paths.values()) or any(
            held_out['sha256'] == source.get('sha256') or
            (held_out.get('evidence_sha256') and held_out['evidence_sha256'] == source.get('evidence_sha256'))
            for source in trial.get('support_signatures', {}).values()):
        raise ValueError('Development evidence must match the trial and evaluation must be separate')
    verifier = onboarding.read_json(reviewer_receipt)
    verifier_keys = dict(project_id=state['project_id'], strategy_id=ident, mode='independent',
                         actor=confirmation['reviewer'], evaluation_ref=confirmation['evaluation_ref'])
    if not isinstance(verifier, dict) or any(verifier.get(k) != v for k,v in verifier_keys.items()):
        raise ValueError('Independent reviewer receipt identity/evaluation mismatch')
    invocation = small_file(root, verifier.get('invocation_ref'))
    sources = [confirm_path, dev, evaluation, reviewer_receipt, invocation,
               small_file(root, review['receipt_ref']), small_file(root, receipt['invocation_ref'])]
    if any(path.samefile(other) for i, path in enumerate(sources) for other in sources[:i]):
        raise ValueError('Confirmation must reference separate evaluation and reviewer evidence')
    measures = [confirmation.get(k) for k in ('estimate', 'baseline_estimate')]
    if not all(interpretability.finite_number(n) for n in measures):
        raise ValueError('Finite strategy comparison required')
    # Compare the registered decimal values so e.g. 0.86 - 0.77 meets a 0.09 minimum.
    candidate, baseline = (Decimal(str(n)) for n in measures)
    gain = candidate - baseline if proposal['direction'] == 'higher' else baseline - candidate
    if gain <= 0 or gain < Decimal(str(proposal.get('minimum_gain', 0))):
        raise ValueError('Insufficient measured gain in the registered direction')
    check = check_evaluation(evaluation, dev, confirmation)
    return dict(id=ident, baseline_strategy_id=baseline_id, evaluation_check=check,
                **({'minimum_gain':proposal['minimum_gain']} if 'minimum_gain' in proposal else {}),
                **{k: proposal[k] for k in ('rule','scope','metric','direction')})


def record(root, review, apply=False):
    if not isinstance(review, dict):
        raise ValueError('XAI review must be an object')

    def prepare():
        sources = evidence_inputs(root)
        state = read_state(root, sources['summary']['project_id'])
        old = next((x for x in state['reviews'] if x['review']['id'] == review.get('id')), None)
        if old:
            if old['review'] != review:
                raise ValueError('Conflicting content for an existing review id')
            return state, dict(status='already_recorded', revision=old['revision'])
        if literature.xai_role(root).get('enabled') is False:
            raise ValueError('XAI director is disabled for this project')
        observed, epoch, _ = support_checkpoint(root,state)
        snapshot_id, signatures = snapshot(sources, review.get('question'), epoch)
        if (type(review.get('previous_revision')) is not int or review['previous_revision'] != state['revision']
                or review.get('snapshot_id') != snapshot_id):
            raise ValueError('Stale XAI brief; refresh evidence and review revision')
        receipt = check_review(root, sources, review)
        frozen = freeze_support(root,review)
        active = strategy_after(root, state, review, receipt, frozen, sources['summary'].get('is_example') is True)
        if frozen != freeze_support(root,review):
            raise ValueError('XAI review support changed during validation')
        observed.update(frozen)
        state['observed_support'] = observed
        state['support_epoch'] = epoch
        state['revision'] += 1
        state['reviews'].append(dict(revision=state['revision'], source_time=sources['summary'].get('source_time'),
                                     review=review, input_hashes=signatures, mode=receipt['mode'], support_signatures=frozen,
                                     strategy_before=state['active_strategy']))
        state['active_strategy'] = active
        if len(json.dumps(state,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8'))+1 > MAX_INPUT_BYTES:
            raise ValueError('XAI history would exceed the report input limit. Preserve history and compact the new review with references.')
        return state, dict(status='recorded' if apply else 'preview', revision=state['revision'],
                           active_strategy=active, execution_requested=False)

    if not apply:
        return prepare()[1]
    path = contained(root, STATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with contained(root, STATE+'.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state, result = prepare()
        if result['status'] == 'recorded':
            campaign._write(path, state)
        return result


def describe(status):
    review = status['latest_review']
    if review is None:
        return ''
    mode = '独立 Agent 审阅' if status['latest_mode'] == 'independent' else '宿主自检'
    lines = ['', '## 可解释性分析与规划 Agent', '', mode + '（' + review['actor'] + '）', '', review['recommendation'],
             '', '提交给 ' + '、'.join(review['recipients']) + '。']
    if review.get('experiment'):
        lines.append('建议实验为 ' + review['experiment']['action'] + '。')
    strategy = status['active_strategy']
    if strategy:
        lines.append('当前项目策略 ' + strategy['id'] + '，' + strategy['rule'] + '。')
        unchecked = strategy.get('evaluation_check', {}).get('requires_independent_verification')
        if unchecked:
            lines.append('留出材料中未能自动核对 ' + '、'.join(unchecked) + '，请查阅独立复核依据。')
    lines.extend(['', '[审阅依据与修订历史](director.json)', ''])
    return '\n'.join(lines)
