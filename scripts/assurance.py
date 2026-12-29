"""Read-only checks and evidence-bound handoff to an independent integrity monitor."""
import hashlib
import json
import os
from pathlib import Path
import re

import campaign
import feedback
import model_runtime
import onboarding
import report_store
import storage
import xai_director

ROLE = 'integrity_monitor'
SUMMARY = 'Summary_Plan/summary.json'
PROFILE = 'configs/research_system.json'
PLAN = 'Summary_Plan/Next/plan.json'
ROUTINE = {'stale_report': 'refresh_derived_reports', 'gate_wait_model': 'follow_model_gate'}
MONITOR_FIELDS = ('project_id', 'role', 'actor', 'mode', 'review_key')


def fingerprint(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class Unobserved(Exception):
    """The local observation is missing, unreadable or above the existing intake limit."""


def small_path(root, ref):
    path = report_store.contained(root, ref)
    if not path.is_file() or not 0 < path.stat().st_size <= onboarding.MAX_JSON_BYTES:
        raise Unobserved(ref)
    return path


def bounded_bytes(root, ref):
    path = small_path(root, ref)
    before = xai_director.support_stamp(path)
    with path.open('rb') as stream:
        data = stream.read(onboarding.MAX_JSON_BYTES + 1)
    if not 0 < len(data) <= onboarding.MAX_JSON_BYTES or xai_director.support_stamp(path) != before:
        raise Unobserved(ref)
    return data


def short_signature(root, ref):
    data = bounded_bytes(root, ref)
    return dict(size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def read(root, ref, kind=dict):
    obj = onboarding.read_json(small_path(root, ref))
    if not isinstance(obj, kind):
        raise ValueError('unexpected metadata type')
    return obj


def frozen_drift(root, state, config):
    """Check only published snapshots. Older ledger entries can lack them."""
    if 'config_snapshot' in state and state['config_snapshot'] != config:
        return onboarding.CONFIG
    if 'stop_policy' in state:
        frozen = state['stop_policy']
        ref = 'configs/stop_policy.json'
        policy = read(root,ref) if report_store.contained(root,ref).is_file() else campaign.default_policy()
        effective = dict(policy, resources=config['resources'])
        if 'model_runtime' in frozen:
            runtime = 'configs/model_runtime.json'
            current = read(root,runtime) if report_store.contained(root,runtime).is_file() else model_runtime.initial_policy()
            if frozen['model_runtime'] != current:
                return runtime
            effective['model_runtime'] = current
        if effective != frozen:
            return ref
    return None


def inspect(root, *, previous=None, campaign_id=None, usage=None, model=None, actor=None, routine=False):
    root = Path(root).resolve()
    observations = {}
    alerts = []
    if actor is not None and (not isinstance(actor, str) or not actor.strip()):
        raise ValueError('The subject actor must be a nonempty host identity')
    subjects = {actor} if actor else set()
    project = None

    def alert(check, code, severity, scope, ref, detail, owner, action, evidence=None):
        ident = fingerprint([project, campaign_id, check, code, scope, ref])[:24]
        alerts.append(dict(id=ident, check=check, code=code, severity=severity, scope=scope,
                           evidence_ref=ref, detail=detail, owner=owner, action=action,
                           fingerprint=fingerprint([code, severity, detail, evidence])))

    def check(name, ref, scope, operation):
        observations[name] = 'observed'
        try:
            operation()
        except (OSError, Unobserved):
            observations[name] = 'unknown'
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError):
            observations[name] = 'unknown'
            alert(name, 'invalid_metadata', 'warning', scope, ref, '记录不可解析或引用超出项目。',
                  'engineer', '核对该记录和作用域后再使用。')

    try:
        profile = read(root, PROFILE)
        project = profile.get('project_id')
    except (OSError, Unobserved, ValueError, RuntimeError):
        pass
    if not isinstance(project, str) or not project:
        try:
            project = read(root, SUMMARY).get('project_id')
        except (OSError, Unobserved, ValueError, RuntimeError):
            project = None
    if not isinstance(project, str) or not project:
        try:
            intake = read(root, onboarding.CONFIG)
            project = intake['project_id'] if not onboarding.validate(intake) else None
        except (OSError, Unobserved, ValueError, KeyError, TypeError, RuntimeError):
            project = None

    def record(checkname, ref, scope):
        obj = read(root, ref)
        if not project or not obj.get('project_id'):
            raise Unobserved(ref)
        if obj['project_id'] != project:
            observations[checkname] = 'unknown'
            alert(checkname, 'project_identity', 'critical', scope, ref, '项目身份与当前工作区不一致。',
                  'director', '隔离该交接，核对原始项目身份后再用。')
            return {}
        return obj

    check('profile', PROFILE, 'project_binding', lambda: record('profile', PROFILE, 'project_binding'))
    check('summary', SUMMARY, 'research_evidence', lambda: record('summary', SUMMARY, 'research_evidence'))

    def authority():
        doc = record('authority', onboarding.CONFIG, 'execution_scope')
        if not doc:
            return
        if onboarding.validate(doc):
            alert('authority', 'intake_invalid', 'critical', 'execution_scope', onboarding.CONFIG,
                  '接入记录违反当前接入契约。', 'director', '核查本地接入校验，先处理受影响的执行请求。')
            return
        refs = [doc.get(k) for k in ('authorization_ref','scope_ref','protocol_ref')]
        refs.append(doc['goal'].get('acceptance_ref'))
        for ref in filter(None, refs):
            try:
                path = report_store.contained(root, ref)
            except ValueError:
                alert('authority', 'scope_escape', 'critical', 'execution_scope', onboarding.CONFIG,
                      '授权、范围、协议或验收的小型文件引用越出项目。', 'director',
                      '核对原约定及引用，由有权限的角色处理。', fingerprint(ref))
                return
            if not path.is_file():
                observations['authority'] = 'unknown'
        if not all(refs):
            observations['authority'] = 'unknown'

    check('authority', onboarding.CONFIG, 'execution_scope', authority)

    def storage_scope():
        ref = 'configs/storage.json'
        doc = record('storage', ref, 'transfer')
        if not doc:
            return
        transfer = doc['transfer']
        try:
            storage._within(root, transfer.get('destination'))
            if any(k not in storage.SMALL_KINDS for k in transfer['allowed_kinds']):
                raise ValueError('unsupported transfer kind')
            base = doc['roots']['local_project']
            if base.get('kind') != 'local' or (root / base['location']).resolve() != root:
                raise ValueError('local root mismatch')
        except (KeyError, ValueError, TypeError):
            alert('storage', 'transfer_boundary', 'critical', 'transfer', ref,
                  '本地根、收件位置或产物类型与现有传输边界不符。', 'engineer',
                  '复核 storage-check 与精确传输计划，保留远端原件。', fingerprint(transfer))
    check('storage', 'configs/storage.json', 'transfer', storage_scope)
    def names():
        ref = 'registry/naming.json'
        conflicts = []

        def keep_keys(pairs):
            result = {}
            for key, value in pairs:
                if key in result and result[key] != value:
                    conflicts.append(key)
                result[key] = value
            return result

        # Preserve the specific alert before the strict metadata reader rejects a duplicate.
        json.loads(bounded_bytes(root, ref), object_pairs_hook=keep_keys)
        if conflicts:
            alert('naming','ambiguous_abbreviation','warning','naming_registry',ref,
                  '命名表含重名且取值不同的字段。','engineer',
                  '核对原项目词表并保留现有路径。',sorted(conflicts))
        doc = record('naming', ref, 'naming_registry')
        if not doc:
            return
        terms = doc.get('abbreviations')
        aliases = doc.get('legacy_aliases', {})
        if terms is None or not isinstance(aliases, dict):
            raise Unobserved(ref)
        if not isinstance(terms, dict):
            raise ValueError('invalid abbreviation registry')
        for key, meaning in terms.items():
            if not key.strip() or not meaning or isinstance(meaning, str) and not meaning.strip():
                conflicts.append(key)
        resolved_aliases = {}
        for alias, target in aliases.items():
            if not isinstance(target, str):  # project-specific structured alias
                observations['naming'] = 'unknown'
                continue
            if alias == target and alias in terms:
                continue
            visited = set()
            destination = target
            while isinstance(destination, str) and destination in aliases and destination not in visited:
                if destination in resolved_aliases:
                    destination = resolved_aliases[destination]
                    break
                if destination in terms and aliases[destination] == destination:
                    break
                visited.add(destination)
                destination = aliases[destination]
            if not isinstance(destination, str):
                observations['naming'] = 'unknown'
                continue
            if destination in visited:
                destination = ''
            for key in visited:
                resolved_aliases[key] = destination
            if destination not in terms or (alias in terms and terms[destination] != terms[alias]):
                conflicts.append(alias)
        if conflicts:
            alert('naming','ambiguous_abbreviation','warning','naming_registry',ref,
                  '缩写或旧名称映射含空语义、悬空、循环或相互冲突的定义。','engineer',
                  '依据原项目词表核对登记项，保留现有路径。',sorted(conflicts))
    check('naming', 'registry/naming.json', 'naming_registry', names)

    def artifacts():
        ref = 'registry/artifacts.json'
        catalog = record('artifacts', ref, 'artifact_registry')
        if not catalog:
            return
        summary = record('artifacts', SUMMARY, 'artifact_registry')
        policy = record('artifacts', 'configs/storage.json', 'artifact_registry')
        if not summary or not policy:
            return
        runs = summary['runs']
        roots = policy['roots']
        ids = set()
        locations = set()
        run_ids = {r['id'] for r in runs}
        owners = {}
        rows = catalog['artifacts']
        errors = []
        escaped_copies = []
        copies = set()
        for row in rows:
            ident, alias, path = row['id'], row['root'], row['path']
            if (row.get('project_id', project) != project or ident in ids or alias not in roots or not storage._relative(path)
                    or row.get('run_id') is not None and row.get('run_id') not in run_ids):
                errors.append(ident)
            ids.add(ident)
            owners[ident] = row.get('run_id')
            entry = roots.get(alias,{})
            location = entry.get('location')
            loc = (entry.get('kind'), location.rstrip('/') if isinstance(location,str) else alias, path)
            if entry.get('kind') == 'local' and isinstance(location,str) and storage._relative(path):
                # Normalize declared aliases without accessing any source artifact.
                base = str(root) if alias == 'local_project' and location == '.' else location
                loc = ('local', os.path.normpath(os.path.join(base, path)))
            if loc in locations:
                errors.append(ident)
            locations.add(loc)
            copy = row.get('local_copy')
            if copy is not None:
                try:
                    destination = storage._within(root, policy['transfer']['destination'])
                    target = storage._within(root, copy['path'])
                    if target == destination or not target.is_relative_to(destination):
                        raise ValueError('copy outside configured intake')
                    if target in copies:
                        errors.append(ident)
                    copies.add(target)
                except (TypeError, KeyError, ValueError):
                    escaped_copies.append(ident)
        if escaped_copies:
            alert('artifacts','copy_destination_boundary','critical','transfer',ref,
                  '产物记录中的本地副本无法对应到项目允许的收件目录。','engineer',
                  '核对受影响的副本与传输回执，继续使用原下载边界。',sorted(set(escaped_copies)))
        for row in rows:
            if not set(row.get('derived_from',[])) <= ids:
                errors.append(row['id'])
        for row in runs:
            declared = row.get('artifact_ids', [])
            if any(a not in ids or owners.get(a) not in (None, row['id']) for a in declared):
                errors.append(row['id'])
        if errors:
            alert('artifacts','artifact_reference_conflict','warning','artifact_registry',ref,
                  '产物编号、来源位置、派生或所属实验的登记相互冲突。','engineer',
                  '核对 registry 和来源实验的身份，复用 storage-check 深查相关项。',sorted(set(errors)))
    check('artifacts', 'registry/artifacts.json', 'artifact_registry', artifacts)

    def plans():
        items = read(root, PLAN, list)
        for item in items:
            if item.get('status') in ('accepted','running','done') and not item.get('decision_ref'):
                alert('plans', 'missing_decision', 'warning', 'plan:'+str(item.get('id')), PLAN,
                      '已采纳或已运行的计划缺少决策引用。', 'planner', '核对原始决定再推动该计划。')
        if feedback.cycle_path(items):
            alert('plans', 'dependency_cycle', 'warning', 'planning_dependencies', PLAN,
                  '计划依赖形成闭环。', 'planner', '重新核对有环计划的前置依赖。')
    check('plans', PLAN, 'planning_dependencies', plans)

    def diagnostic():
        state = record('diagnostic', xai_director.STATE, 'xai_evidence')
        if not state:
            return
        if len(state['reviews']) != state['revision']:
            raise ValueError('inconsistent XAI history')
        if not state['reviews']:
            return
        latest = state['reviews'][-1]['review']
        if not isinstance(latest.get('actor'), str) or not latest['actor'].strip():
            raise ValueError('invalid XAI actor')
        subjects.add(latest['actor'])
        _, _, drift = xai_director.support_checkpoint(root, state)
        for ref, observation in state.get('observed_support', {}).items():
            if 'sha256' not in observation:
                observations['diagnostic'] = 'unknown'
        for ref, current in drift.items():
            if isinstance(current, dict) and current.get('status') in ('uninspected', 'inaccessible', 'changed_while_reading'):
                observations['diagnostic'] = 'unknown'
                continue
            alert('diagnostic', 'xai_source_changed', 'warning', 'xai_evidence', ref,
                  '与已审阅时相比，直接依据已变更或无法定位。', 'xai_director',
                  '重读依据并重新判断受影响的结论。', current)
        ident = latest['id']
        if not feedback.valid_id('xai_'+ident):
            raise ValueError('invalid XAI handoff id')
        if latest.get('experiment') and set(latest['recipients']).intersection(('planner','engineer','analyst')):
            ref = 'Summary_Plan/Feedback/xai_'+ident+'.json'
            def handoff():
                hand = read(root, ref)
                draft = hand['draft']
                if (draft.get('project_id') != project or draft.get('xai_review_id') != ident
                        or draft.get('draft_id') != 'xai_'+ident or draft.get('execution_requested') is not False):
                    alert('handoff','handoff_mismatch','critical','planning_handoff',ref,
                          '实际收件与审阅身份、项目或派发边界不符。','planner',
                          '对账原审阅和收件，禁止借用其他项目或修订。')
            check('handoff', ref, 'planning_handoff', handoff)
    observations['handoff'] = 'unknown'
    check('diagnostic', xai_director.STATE, 'xai_evidence', diagnostic)

    def publication():
        m = record('publication', report_store.MANIFEST, 'published_reports')
        if m and (m.get('owner') != 'auto-research-loop' or m.get('state') != 'complete'):
            alert('publication','incomplete_report','warning','published_reports',report_store.MANIFEST,
                  '发布清单尚未完成或归属不匹配。','engineer','核对发布结果后更新看板。',m.get('revision'))
            return
        if not m:
            return
        if not isinstance(m.get('inputs'),dict) or not isinstance(m.get('outputs'),dict):
            raise Unobserved(report_store.MANIFEST)
        # Stay on named summaries. Leave indirect evidence, raw artifacts and all outputs to doctor.
        refs = {SUMMARY, PLAN, xai_director.STATE, 'Summary_Plan/Problems/issues.json',
                'Summary_Plan/Literature/literature.json','results/summaries/interpretability.json'}
        if not routine:
            for folder,pattern in (('Feedback','*.json'),('Reproduction','*/reproduction.json')):
                base = report_store.contained(root,'Summary_Plan/'+folder)
                refs.update(str(p.relative_to(root)) for p in base.glob(pattern))
            refs.update(r for r in m['inputs'] if re.fullmatch(
                r'Summary_Plan/(?:Feedback/[a-z0-9_]+\.json|Reproduction/[a-z0-9_]+/reproduction\.json)',r))
        elif previous:
            # Never resolve a known alert merely because a heartbeat skipped that file.
            for key in ('alerts','unverified_alerts'):
                for row in previous.get(key,[]):
                    ref = row.get('evidence_ref','')
                    if row.get('check')=='publication' and re.fullmatch(
                            r'Summary_Plan/(?:Feedback/[a-z0-9_]+\.json|Reproduction/[a-z0-9_]+/reproduction\.json)',ref):
                        refs.add(ref)
        targets = [(ref,m['inputs'], 'stale_report') for ref in sorted(refs)]
        targets.append(('Summary_Plan/Interpretability/CURRENT.md', m.get('outputs',{}), 'changed_report'))
        remaining = 8*1024*1024
        for ref, registry, code in reversed(targets):
            expected = registry.get(ref)
            path = report_store.contained(root,ref)
            if expected is None:
                if not path.is_file() or registry is m['outputs']:
                    continue
                # New role history after publication is new evidence for its report.
                current = 'added'
            elif not path.exists():
                current = 'missing'
            else:
                if path.stat().st_size>remaining:
                    observations['publication']='unknown'
                    continue
                try:
                    current = short_signature(root,ref)
                except (Unobserved,OSError):
                    observations['publication']='unknown'
                    continue
                remaining -= current['size_bytes']
                if current == expected:
                    continue
            alert('publication',code,'warning','published_reports',ref,
                  '当前小型依据或已发布摘要与本次报告清单不一致。','engineer',
                  '从稳定来源刷新派生报告，保留科研账本和历史。',current)
    check('publication', report_store.MANIFEST, 'published_reports', publication)

    if campaign_id is not None:
        if not isinstance(campaign_id,str) or not re.fullmatch('[a-z0-9_]{1,64}',campaign_id):
            raise ValueError('Invalid campaign_id')
        ref = 'ops/records/research_entry/'+campaign_id+'/state.json'
        def bridge():
            state = record('campaign', ref, 'controller_dispatch')
            if not state:
                return
            if state.get('campaign_id') != campaign_id:
                alert('campaign','campaign_mismatch','critical','controller_dispatch',ref,
                      '回执属于另一活动。','director','核对原控制器身份。')
                return
            unknown = state.get('status') in ('unknown','start_pending') or any(
                item.get('status') in ('unknown','pending') for item in state.get('resume_intents',{}).values())
            if unknown:
                alert('campaign','unresolved_intent','warning','controller_dispatch',ref,
                      '提交或恢复回执仍待对账。','director','只读查询原运行，再决定受影响的派发。')
            if state.get('status') not in ('stopped','finished','dispatch_stopped','failed'):
                drift = frozen_drift(root, state, onboarding.load(root))
                if drift:
                    alert('campaign','policy_drift','critical','controller_dispatch',drift,
                          '运行时配置与冻结版本不同。','director','对账原活动，保留冻结配置与原授权。',short_signature(root,ref))
            contracts = state.get('contract_snapshot',{}).get('references',{})
            if not contracts:
                observations['campaign'] = 'unknown'
                return
            if len(contracts) > 4:
                raise ValueError('unexpected number of frozen intake references')
            for source, frozen in contracts.items():
                # The controller freezes UTF-8 text using universal newlines.
                try:
                    data = bounded_bytes(root, source)
                except (OSError, Unobserved, ValueError, RuntimeError):
                    observations['campaign'] = 'unknown'
                    alert('campaign','contract_unavailable','critical','controller_dispatch',source,
                          '无法核对冻结的合同依据。','director','对账原合同与引用，保持受影响派发暂停。')
                    continue
                value = data.decode().replace('\r\n', '\n').replace('\r', '\n')
                actual = hashlib.sha256(value.encode()).hexdigest()
                if actual != frozen:
                    alert('campaign','contract_drift','critical','controller_dispatch',source,
                          '当前合同文件与控制器冻结的内容不同。','director','核对原授权、受影响运行与控制器冻结版本。',actual)
        check('campaign', ref, 'controller_dispatch', bridge)
    else:
        observations['campaign'] = 'unknown'

    for name, gate in (('usage',usage),('model',model)):
        observations[name] = 'observed' if gate is not None else 'unknown'
        if gate is None:
            continue
        reasons = gate.get('reasons',[])
        if name=='usage' and 'resource_limit_exceeded' in reasons:
            alert(name,'resource_limit_exceeded','critical','new_dispatch','stop-check',
                  '已用与预留资源超过原约定上限。','director','核对用量并保持原停止规则。')
        elif gate.get('decision') in ('diagnose','reconcile','blocked','wait_model'):
            target = 'model_calls' if name=='model' else 'new_dispatch'
            alert(name,'gate_'+str(gate['decision']),'warning',target,name+'-check',
                  '现有检查返回 '+str(gate['decision'])+'。','director','按原回执核查，仅处置依赖该状态的动作。',reasons)

    unknown = sorted(k for k,v in observations.items() if v=='unknown')
    if previous is not None and (not project or not isinstance(previous,dict) or previous.get('schema_version') != 1
            or previous.get('monitor_role') != ROLE or previous.get('project_id') != project
            or previous.get('campaign_id') != campaign_id):
        raise ValueError('Previous inspection belongs to another project, campaign or schema')
    previous = previous or {}
    old = {}
    for field in ('alerts', 'unverified_alerts'):
        rows = previous.get(field, [])
        if not isinstance(rows, list):
            raise ValueError('Malformed previous alert list')
        for row in rows:
            if not isinstance(row, dict) or not all(isinstance(row.get(k),str) for k in ('id','check','fingerprint')):
                raise ValueError('Malformed previous alert identity')
            old[row['id']] = row
    current = {a['id']:a for a in alerts}
    fresh = sorted(k for k,v in current.items() if k not in old or v['fingerprint']!=old[k]['fingerprint'])
    missing = set(old)-set(current)
    held = [old[k] for k in sorted(missing) if observations.get(old[k]['check']) != 'observed']
    closed = sorted(k for k in missing if observations.get(old[k]['check'])=='observed')
    review_ids = sorted(k for k,v in current.items() if v['code'] not in ROUTINE)
    review_key = fingerprint([project,campaign_id,[(k,current[k]['fingerprint']) for k in review_ids]])
    routine = {}
    for item in current.values():
        if item['code'] in ROUTINE:
            action = ROUTINE[item['code']]
            task = routine.setdefault(action, dict(action=action, owner=item['owner'], scope=item['scope'], evidence_refs=[]))
            task['evidence_refs'].append(item['evidence_ref'])
    result = dict(schema_version=1, project_id=project, campaign_id=campaign_id, monitor_role=ROLE,
                  status='alert' if alerts else ('limited' if unknown else 'observed'),
                  alerts=list(current.values()), new_alert_ids=fresh, resolved_alert_ids=closed,
                  unverified_alerts=held, unknown_checks=unknown, subject_actors=sorted(subjects),
                  review_key=review_key, review_alert_ids=review_ids, routine_actions=list(routine.values()),
                  independent_review_required=bool(review_ids), execution_started=False)
    prior_review = previous.get('independent_review')
    if prior_review and previous.get('review_key')==review_key and review_ids:
        try:
            result = verify_review(root,result,prior_review)
        except (ValueError, OSError, Unobserved):
            pass
    return result


def verify_review(root, packet, receipt):
    """Check host role-store linkage. Trust of the actual host invocation is checked by its owner."""
    if not packet.get('review_alert_ids') or not isinstance(receipt,dict):
        raise ValueError('A monitor receipt must identify a nonempty alert packet')
    actor = receipt.get('actor')
    if (not isinstance(actor,str) or not actor.strip() or actor in packet['subject_actors']
            or receipt.get('project_id') != packet['project_id'] or receipt.get('role') != ROLE
            or receipt.get('mode') != 'independent' or receipt.get('review_key') != packet['review_key']
            or not isinstance(receipt.get('summary'),str) or not receipt['summary'].strip()):
        raise ValueError('Monitor receipt role, identity, mode, scope or summary mismatch')
    ids = receipt.get('alert_ids')
    if not isinstance(ids,list) or not all(isinstance(k,str) for k in ids) or sorted(ids) != sorted(packet['review_alert_ids']):
        raise ValueError('Independent review does not cover these alerts')
    try:
        path = small_path(root, receipt['invocation_ref'])
        witness = read(root, receipt['invocation_ref'])
        if any(witness.get(k) != receipt[k] for k in MONITOR_FIELDS):
            raise ValueError('Invocation receipt does not match the monitor')
        if not isinstance(witness.get('caller'),str) or not witness['caller'].strip() or witness['caller']==actor:
            raise ValueError('An independent monitor needs a distinct caller')
        subjects = witness.get('subject_actors')
        if (not isinstance(subjects, list) or not subjects
                or not all(isinstance(value,str) and value.strip() for value in subjects)
                or actor in subjects or not set(packet['subject_actors']) <= set(subjects)):
            raise ValueError('Host invocation must identify the distinct subjects of this review')
        raw = small_path(root,witness['source_ref'])
        if raw.samefile(path):
            raise ValueError('Invocation source cannot reference itself')
        signature = [short_signature(root, receipt['invocation_ref']), short_signature(root, witness['source_ref'])]
        if 'source_signatures' in receipt and receipt['source_signatures']!=signature:
            raise ValueError('Independent invocation evidence has changed')
    except (KeyError, TypeError, Unobserved) as exc:
        raise ValueError('Monitor invocation evidence is incomplete') from exc
    return dict(packet, independent_review_required=False,
                independent_review=dict(receipt,source_signatures=signature))
