"""Bounded JSON bridge to an existing research controller; not a training scheduler."""
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from fractions import Fraction
import onboarding
import model_runtime

ACTIONS = ('probe', 'start', 'status', 'reconcile', 'stop_dispatch', 'resume')
CAPABILITIES = ('continuous_loop', 'stop_policy', 'budget', 'reconcile', 'small_results', 'adaptive_review', 'result_import')
CHECKS = ('connection', 'environment', 'smoke', 'stop_policy', 'budget', 'reconcile', 'small_results', 'adaptive_review', 'result_import')
MAX_OUTPUT = 256 * 1024
PROBE_TTL_SECONDS = 3600


def default_policy():
    return dict(schema_version=1, targets=[], stagnation_rounds=None)


def _finite(v):
    return type(v) is int or type(v) is float and math.isfinite(v)


def _number(v):
    return _finite(v) and v >= 0


def _date(value):
    if not isinstance(value, str):raise ValueError('timezone-aware deadline required')
    value=datetime.fromisoformat(value.replace('Z','+00:00'))
    if value.tzinfo is None:raise ValueError('timezone-aware deadline required')
    return value


def snapshot_conflict(usage, snapshot):
    """Compare shared identity fields and lower bounds from a possibly partial job list."""
    if not isinstance(usage,dict) or not isinstance(snapshot,dict):return None
    for key in ('project_id','campaign_id','identity','controller_state_ref','resume_checkpoint'):
        if key in usage and key in snapshot and usage[key]!=snapshot[key]:
            return 'model_snapshot_'+key.removesuffix('_id')+'_mismatch'
    jobs=snapshot.get('training_jobs',[])
    if isinstance(jobs,list):
        statuses=[job.get('status') for job in jobs if isinstance(job,dict)]
        if any(s in ('submitting','unknown') for s in statuses):
            return 'reconcile_unknown_before_dispatch'
        if type(usage.get('active_runs')) is int and sum(s in ('queued','running') for s in statuses)>usage['active_runs']:
            return 'active_runs_below_recorded_jobs'
    return None


def evaluate_stop(policy, state, now=None, *, resuming=False):
    """Evaluate declared evidence; never query/dispatch jobs or infer scientific confirmation."""
    def result(decision, reason, **extra):return dict(decision=decision,reasons=[reason],**extra)
    if not isinstance(policy,dict) or not isinstance(state,dict):return result('blocked','policy_and_state_must_be_objects')
    resources=policy.get('resources',{})
    if not isinstance(resources,dict):return result('blocked','invalid_resource_limits')
    if state.get('user_stop') is True:return result('stop','user_requested',outcome='user_stopped')
    if any(key in state and type(state[key]) is not bool for key in ('user_stop','candidate_exhausted')):
        return result('blocked','invalid_stop_flag')
    try:
        deadline=_date(resources.get('deadline'))
        now=now or datetime.now(timezone.utc)
        if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError('aware now required')
    except (ValueError,TypeError):return result('blocked','missing_or_invalid_deadline')
    if now>=deadline:return result('stop','deadline_reached',outcome='not_confirmed')
    caps=('gpu_hours','model_calls','max_runs','confirmation_gpu_hours')
    if any(not _number(resources.get(k)) for k in caps):return result('blocked','missing_or_invalid_resource_limits')
    if any(type(resources[k]) is not int for k in ('model_calls','max_runs')):return result('blocked','run_and_call_limits_must_be_integers')
    if resources['confirmation_gpu_hours']>resources['gpu_hours']:return result('blocked','confirmation_reserve_exceeds_budget')
    fields=('spent_gpu_hours','reserved_gpu_hours','unknown_gpu_hours','model_calls_used','reserved_model_calls',
            'unknown_model_calls','completed_runs','active_runs','unknown_runs')
    if any(not _number(state.get(k)) for k in fields):return result('blocked','missing_or_invalid_usage_snapshot')
    if any(type(state[k]) is not int for k in fields[3:]):return result('blocked','usage_counts_must_be_integers')
    # Compare the declared decimal hours without rounding a boundary up or granting an epsilon.
    gpu=sum(Fraction(str(state[k])) for k in fields[:3])
    gpu_cap=Fraction(str(resources['gpu_hours']))
    calls=sum(state[k] for k in fields[3:6]);runs=sum(state[k] for k in fields[6:])
    if gpu>gpu_cap or calls>resources['model_calls'] or runs>resources['max_runs']:
        return result('stop','resource_limit_exceeded',outcome='not_confirmed')
    if any(state[k]>0 for k in ('unknown_runs','unknown_gpu_hours','unknown_model_calls')):
        return result('diagnose','reconcile_unknown_before_dispatch')
    snapshot=state.get('model_runtime')
    conflict=snapshot_conflict(state,snapshot)
    if conflict:
        return result('blocked' if conflict.startswith('model_snapshot_') else 'diagnose',conflict)
    if state.get('measurement_valid') is not True:return result('diagnose','measurement_or_protocol_unverified')
    targets=policy.get('targets',[])
    if not isinstance(targets,list):return result('blocked','invalid_targets')
    metrics=state.get('metrics',{})
    if not isinstance(metrics,dict):return result('blocked','metrics_must_be_an_object')
    met=bool(targets) or state.get('acceptance_verified') is True
    for target in targets:
        if (not isinstance(target,dict) or target.get('op') not in ('>=','<=') or
                not isinstance(target.get('metric'),str) or not target['metric'].strip() or not _finite(target.get('value'))):
            return result('blocked','invalid_target_definition')
        value=metrics.get(target['metric'])
        if not _finite(value):met=False
        elif target['op']=='>=':met=met and value>=target['value']
        else:met=met and value<=target['value']
    confirmation=state.get('confirmation',{})
    if not isinstance(confirmation,dict):return result('blocked','confirmation_must_be_an_object')
    verified=(confirmation.get('status')=='passed' and isinstance(confirmation.get('evidence_refs'),list)
              and bool(confirmation['evidence_refs']) and all(isinstance(r,str) and r.strip() for r in confirmation['evidence_refs'])
              and state.get('scope_verified') is True)
    if verified and met:
        return result('stop','goal_independently_confirmed',outcome='success')
    if isinstance(snapshot,dict) and snapshot.get('dispatch_state') in ('finished','stopped'):
        return result('stop','project_dispatch_terminal',outcome='not_confirmed')
    if not resuming and isinstance(snapshot,dict) and snapshot.get('dispatch_state')=='paused_user':
        return result('stop','dispatch_paused_user',new_dispatch_allowed=False,
                      requires_explicit_resume=True,control_plane_allowed=['reconcile_existing','poll_existing','collect_existing'])
    if state.get('candidate_exhausted') is True:return result('stop','no_feasible_candidate',outcome='not_confirmed')
    patience=policy.get('stagnation_rounds')
    if patience is not None:
        if type(patience) is not int or patience<1:return result('blocked','invalid_stagnation_policy')
        count=state.get('no_improvement_rounds')
        if type(count) is not int or count<0:return result('blocked','missing_stagnation_observation')
        if count>=patience:return result('stop','predeclared_stagnation_limit',outcome='not_confirmed')
    proposed=state.get('next_cost',{})
    if not isinstance(proposed,dict) or any(not _number(proposed.get(k)) for k in ('gpu_hours','model_calls','runs')):
        return result('blocked','next_action_cost_missing')
    if any(type(proposed[k]) is not int for k in ('model_calls','runs')):return result('blocked','next_action_counts_must_be_integers')
    confirming=met or state.get('stage')=='confirm'
    reserve=resources['confirmation_gpu_hours'] if not confirming else 0
    if gpu+Fraction(str(proposed['gpu_hours']))+Fraction(str(reserve))>gpu_cap:
        return result('stop','preserve_confirmation_budget' if reserve else 'gpu_budget_insufficient',outcome='not_confirmed')
    if calls+proposed['model_calls']>resources['model_calls'] or runs+proposed['runs']>resources['max_runs']:
        return result('stop','call_or_run_budget_insufficient',outcome='not_confirmed')
    if 'model_runtime' in policy:
        gate=model_runtime.evaluate(policy['model_runtime'],snapshot,now=now)
        if gate['decision']!='ready':
            decision={'reconcile':'diagnose','wait_model':'wait_model'}.get(gate['decision'],'blocked')
            return dict(decision=decision,reasons=gate.get('reasons',[]),model_gate=gate,
                        control_plane_allowed=['reconcile_existing','poll_existing','collect_existing'],
                        new_dispatch_allowed=False)
    if not resuming and isinstance(snapshot,dict) and snapshot.get('dispatch_state')=='paused_model':
        return result('diagnose','dispatch_paused_model',new_dispatch_allowed=False,
                      requires_explicit_resume=True,control_plane_allowed=['reconcile_existing','poll_existing','collect_existing'])
    if met and state.get('stage')!='confirm':return result('confirm','candidate_target_met_confirmation_required')
    return result('continue','within_declared_scope_and_budget')


def _local(root, ref):
    if not isinstance(ref,str) or not ref.strip():raise ValueError('local reference required')
    p=Path(ref)
    if p.is_absolute() or '..' in p.parts:raise ValueError('reference must be project-relative')
    p=root/p
    if not p.resolve().is_relative_to(root.resolve()):raise ValueError('reference escapes project')
    return p


def _read_ref(root,ref):
    p=_local(root,ref)
    if not p.is_file() or p.stat().st_size==0 or p.stat().st_size>1024*1024:
        raise ValueError('reference must name a readable nonempty small file: '+str(ref))
    return p.read_text()


def _write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.bridge_',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def _invoke(argv,request,root,timeout):
    if not isinstance(argv,list) or not argv or any(not isinstance(x,str) or not x or '\x00' in x for x in argv):raise ValueError('registered adapter_argv must be a nonempty argument list')
    if type(timeout) not in (int,float) or not 0<timeout<=45:raise ValueError('adapter timeout must be >0 and <=45 seconds')
    payload=json.dumps(request,allow_nan=False).encode()
    if len(payload)>64*1024:raise ValueError('controller handoff exceeds 64 KiB; reference large evidence instead')
    with tempfile.TemporaryFile() as stdin:
        stdin.write(payload);stdin.seek(0)
        process=subprocess.Popen(argv,cwd=root,stdin=stdin,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False)
        selector=selectors.DefaultSelector();buffers={'stdout':bytearray(),'stderr':bytearray()}
        for stream,label in ((process.stdout,'stdout'),(process.stderr,'stderr')):
            os.set_blocking(stream.fileno(),False);selector.register(stream,selectors.EVENT_READ,label)
        deadline=time.monotonic()+timeout
        try:
            while selector.get_map():
                if time.monotonic()>=deadline:raise TimeoutError('adapter acknowledgement timed out; remote work may already exist')
                for key,_ in selector.select(min(.1,max(0,deadline-time.monotonic()))):
                    block=os.read(key.fileobj.fileno(),65536)
                    if not block:selector.unregister(key.fileobj)
                    else:
                        buffers[key.data].extend(block)
                        if sum(map(len,buffers.values()))>MAX_OUTPUT:raise ValueError('adapter output exceeded 256 KiB; return small receipts only')
            code=process.wait(timeout=max(.01,deadline-time.monotonic()))
            if code:raise ValueError('adapter exited without a successful acknowledgement (exit '+str(code)+')')
            response=onboarding.parse_json(buffers['stdout'].decode())
            if not isinstance(response,dict):raise ValueError('adapter response must be a JSON object')
            return response
        finally:
            selector.close()
            if process.poll() is None:process.kill();process.wait()
            process.stdout.close();process.stderr.close()


def _config_check(root,config,policy):
    check=onboarding.inspect(config,root)
    if not check['configured']:raise ValueError('incomplete or invalid onboarding: '+', '.join(check['errors']+check['missing']))
    if config.get('schema_version')!=1 or not isinstance(config.get('project_id'),str) or not config['project_id']:raise ValueError('invalid intake identity')
    if type(config.get('revision')) is not int or config['revision']<1:raise ValueError('invalid intake revision')
    if config.get('execution',{}).get('mode')!='controller':raise ValueError('host_agent mode is continued by the current Agent; unattended start requires a real controller adapter')
    for name in ('authorization_ref','scope_ref','protocol_ref'):_read_ref(root,config.get(name))
    goal=config.get('goal',{})
    if not isinstance(goal.get('text'),str) or not goal['text'].strip():raise ValueError('goal text required')
    _read_ref(root,goal.get('acceptance_ref'))
    if not config['execution'].get('controller_state_ref'):raise ValueError('canonical controller_state_ref required')
    resources=config.get('resources',{})
    if any(not _number(resources.get(k)) for k in ('gpu_hours','max_runs','model_calls','confirmation_gpu_hours')):raise ValueError('resource limits required')
    if resources['max_runs']<=0 or resources['model_calls']<=0 or resources['confirmation_gpu_hours']>resources['gpu_hours']:raise ValueError('invalid run/call limits or confirmation reserve')
    _date(resources.get('deadline'))
    effective=dict(policy or default_policy());effective['resources']=resources
    # Validate target definitions before external invocation.
    dummy=dict(spent_gpu_hours=0,reserved_gpu_hours=0,unknown_gpu_hours=0,model_calls_used=0,reserved_model_calls=0,unknown_model_calls=0,completed_runs=0,active_runs=0,unknown_runs=0,measurement_valid=True,metrics={},next_cost=dict(gpu_hours=0,model_calls=0,runs=0),no_improvement_rounds=0)
    syntax_policy={k:v for k,v in effective.items() if k!='model_runtime'}
    if 'model_runtime' in effective:
        errors=model_runtime.validate_policy(effective['model_runtime'])
        if errors:raise ValueError('invalid model runtime policy: '+', '.join(errors))
    result=evaluate_stop(syntax_policy,dummy)
    if result['decision']=='blocked':raise ValueError('invalid stop policy: '+','.join(result['reasons']))
    return effective


def _contract_snapshot(root,config):
    refs=[config[k] for k in ('authorization_ref','scope_ref','protocol_ref')]+[config['goal']['acceptance_ref']]
    contracts={ref:hashlib.sha256(_read_ref(root,ref).encode()).hexdigest() for ref in refs}
    return dict(references=contracts,adapter=_adapter_snapshot(root,config))


def _adapter_snapshot(root,config):
    argv=config['execution']['adapter_argv']
    executable=Path(argv[0])
    if not executable.is_absolute():
        executable=root/executable if '/' in argv[0] else Path(shutil.which(argv[0]) or '')
    if not executable.is_file():raise ValueError('registered adapter executable is not available')
    executable=executable.resolve()
    interpreted=re.fullmatch(r'(?:python(?:\d+(?:\.\d+)*)?|node|ruby|perl|bash|sh|zsh)',Path(argv[0]).name,re.I)
    entry=Path(argv[1]) if interpreted and len(argv)>1 else executable
    if interpreted and (len(argv)<2 or argv[1].startswith('-')):raise ValueError('register an explicit small adapter entry file; inline/module launch is not a frozen entry')
    if not entry.is_absolute():entry=root/entry
    entry=entry.resolve()
    if not entry.is_file() or not 0<entry.stat().st_size<=1024*1024:raise ValueError('adapter entry must be a readable nonempty file <=1 MiB')
    return dict(executable=str(executable),entry=str(entry),sha256=hashlib.sha256(entry.read_bytes()).hexdigest())


def _fresh_probe(receipt):
    age=(datetime.now(timezone.utc)-_date(receipt.get('checked_at'))).total_seconds()
    if not -60<=age<=PROBE_TTL_SECONDS:raise ValueError('probe verification expired or future-dated; repeat probe (valid for 1 hour)')


def _envelope(response,request):
    for key in ('project_id','campaign_id','action','request_id','config_revision','protocol_ref'):
        if type(response.get(key)) is not type(request[key]) or response.get(key)!=request[key]:
            raise ValueError('adapter acknowledgement mismatch: '+key)
    if request.get('intent_id') and response.get('intent_id',request['intent_id'])!=request['intent_id']:
        raise ValueError('adapter acknowledgement mismatch: intent_id')


def _probe_verification(root,response,request):
    # A verification envelope may remain unchanged while its referenced evidence drifts.
    fingerprints={}
    def evidence(ref):
        content=_read_ref(root,ref)
        digest=hashlib.sha256(content.encode()).hexdigest()
        if fingerprints.setdefault(ref,digest)!=digest:
            raise ValueError('probe evidence changed during verification')
        return content
    if not set(CAPABILITIES)<=set(response.get('capabilities',[])):raise ValueError('controller lacks required autonomous capabilities')
    receipt=onboarding.parse_json(evidence(response.get('verification_ref')))
    if not isinstance(receipt,dict):raise ValueError('probe receipt must be an object')
    for key in ('project_id','campaign_id','config_revision','protocol_ref','request_id'):
        if type(receipt.get(key)) is not type(request.get(key)) or receipt.get(key)!=request.get(key):
            raise ValueError('probe verification mismatch: '+key)
    if any(receipt.get('checks',{}).get(k) is not True for k in CHECKS):raise ValueError('probe needs actual connection/environment/smoke/recovery/budget checks')
    if receipt.get('stop_policy')!=request['stop_policy']:raise ValueError('controller has not acknowledged the exact stop policy')
    if receipt.get('contract_snapshot')!=request['contract_snapshot']:raise ValueError('controller has not acknowledged frozen contract and adapter fingerprints')
    _fresh_probe(receipt)
    if receipt.get('environment')!=request['config'].get('connection'):raise ValueError('probe environment differs from configured connection')
    if receipt.get('controller_state_ref')!=request['config']['execution']['controller_state_ref']:raise ValueError('probe must bind canonical controller ledger')
    refs=receipt.get('roundtrip_refs',[])
    if not isinstance(refs,list) or not 2<=len(refs)<=4 or any(not isinstance(r,str) for r in refs) or len(set(refs))!=len(refs):raise ValueError('probe requires 2 to 4 distinct adaptive roundtrip receipts')
    rounds=set()
    for ref in refs:
        roundtrip=onboarding.parse_json(evidence(ref))
        if not isinstance(roundtrip,dict):raise ValueError('roundtrip receipt must be an object')
        if roundtrip.get('project_id')!=request['project_id'] or roundtrip.get('campaign_id')!=request['campaign_id']:raise ValueError('adaptive roundtrip identity mismatch')
        fields=('input_result_ref','decision_ref','registered_run_ref','collected_result_ref')
        for key in fields:evidence(roundtrip.get(key))
        files=tuple(_local(root,roundtrip[k]).stat() for k in fields)
        ident=tuple((item.st_dev,item.st_ino) for item in files)
        if ident in rounds:raise ValueError('duplicate adaptive roundtrip evidence')
        rounds.add(ident)
    if request['stop_policy'].get('model_runtime',{}).get('enabled') is True:
        features=('model_quota_suspend','model_resume')
        if not set(features)<=set(response.get('capabilities',[])) or any(receipt.get('checks',{}).get(k) is not True for k in features):
            raise ValueError('controller needs verified model quota suspension and resume capabilities')
        recovery=onboarding.parse_json(evidence(receipt.get('model_recovery_ref')))
        if not isinstance(recovery,dict):raise ValueError('model recovery receipt must be an object')
        for key in ('project_id','campaign_id','config_revision','protocol_ref','request_id'):
            if type(recovery.get(key)) is not type(request.get(key)) or recovery.get(key)!=request.get(key):
                raise ValueError('model recovery identity mismatch: '+key)
        for key in ('checkpoint_before_call','existing_jobs_preserved','unknown_reconciled','resume_without_duplicate','shared_quota_respected'):
            if recovery.get('checks',{}).get(key) is not True:raise ValueError('model recovery verification missing: '+key)
        for key in ('interruption_ref','resume_ref'):evidence(recovery.get(key))
    return receipt,fingerprints


def _resume_gate(root,state,config,effective):
    if effective.get('model_runtime',{}).get('enabled') is not True:raise ValueError('resume requires an enabled and verified model runtime policy')
    if state.get('dispatch_stopped') or state.get('status') in ('finished','failed','dispatch_stopped'):raise ValueError('terminated or stopped campaign cannot resume')
    if not state.get('identity') or state.get('status')!='running':raise ValueError('fresh reconcile of the original running controller required before resume')
    check=state.get('resume_reconcile') or {}
    if not check:raise ValueError('fresh reconcile required before resume')
    if not -60<=(datetime.now(timezone.utc)-_date(check.get('observed_at'))).total_seconds()<=60:
        raise ValueError('fresh reconcile required before resume (60 seconds)')
    checkpoint=check.get('resume_checkpoint')
    if not isinstance(checkpoint,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,128}',checkpoint):raise ValueError('reconcile must identify a stable resume_checkpoint from the canonical ledger')
    usage=onboarding.parse_json(_read_ref(root,check.get('usage_snapshot_ref')))
    models=onboarding.parse_json(_read_ref(root,check.get('model_snapshot_ref')))
    if not isinstance(usage,dict) or not isinstance(models,dict):raise ValueError('resume snapshots must be objects')
    for key,value in [('project_id',config['project_id']),('campaign_id',state['campaign_id']),('identity',state['identity']),('resume_checkpoint',checkpoint)]:
        if usage.get(key)!=value:raise ValueError('resume usage identity mismatch: '+key)
    for key,value in [('project_id',config['project_id']),('campaign_id',state['campaign_id']),('identity',state['identity']),('resume_checkpoint',checkpoint)]:
        if models.get(key)!=value:raise ValueError('model snapshot identity mismatch: '+key)
    if models.get('controller_state_ref')!=config['execution']['controller_state_ref']:raise ValueError('model snapshot canonical ledger mismatch')
    if usage.get('controller_state_ref',models['controller_state_ref'])!=models['controller_state_ref']:
        raise ValueError('usage snapshot canonical ledger mismatch')
    if not -60<=(datetime.now(timezone.utc)-_date(usage.get('observed_at'))).total_seconds()<=60:
        raise ValueError('fresh canonical usage snapshot required before resume')
    if 'model_runtime' in usage and usage['model_runtime']!=models:
        return checkpoint,dict(decision='diagnose',reasons=['conflicting_resume_model_snapshots'],
                               new_dispatch_allowed=False)
    usage['model_runtime']=models
    # Only this explicit resume path has verified the original identity and fresh reconciliation.
    return checkpoint,evaluate_stop(effective,usage,resuming=True)


def run(root,action,campaign_id,config,policy=None,timeout=30):
    """Execute one explicit bridge action and preserve its actual acknowledgement."""
    root=Path(root).resolve()
    if action not in ACTIONS:raise ValueError('invalid campaign action')
    if not isinstance(campaign_id,str) or not re.fullmatch(r'[a-z0-9_]{1,64}',campaign_id):raise ValueError('campaign_id must be a stable short identifier')
    directory=_local(root,'ops/records/research_entry/'+campaign_id);directory.mkdir(parents=True,exist_ok=True)
    lock=directory/'lock';path=directory/'state.json'
    if lock.is_symlink() or path.is_symlink():raise ValueError('bridge state must not be a symlink')
    with lock.open('a+') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('another bridge action owns this campaign; reconcile instead of parallel start')
        state=onboarding.parse_json(path.read_text()) if path.exists() else dict(schema_version=1,project_id=config.get('project_id'),campaign_id=campaign_id,status='new',receipts=[])
        if not isinstance(state,dict) or state.get('campaign_id')!=campaign_id:raise ValueError('campaign identity mismatch')
        if state.get('project_id')!=config.get('project_id'):raise ValueError('campaign project mismatch')
        frozen=state.get('config_snapshot')
        started=state.get('intent_id') is not None
        if started and state['intent_id']!=campaign_id+'_start':raise ValueError('campaign start intent mismatch')
        if frozen and frozen.get('project_id')!=state['project_id']:raise ValueError('frozen project mismatch')
        if action in ('status','reconcile','resume') and not started:
            raise ValueError('a recorded campaign start intent is required before '+action)
        if action=='start' and state.get('dispatch_stopped'):raise ValueError('dispatch is stopped for this campaign; create a new campaign under explicit renewed scope to resume')
        retry=started and not state.get('identity') and (
            state['status']=='not_started' or
            (state.get('start_proven_absent') is True and state['status'] in ('probed','probe_failed')))
        if action=='start' and started and not retry:
            return dict(status=state['status'],already_dispatched=True,intent_id=state['intent_id'],identity=state.get('identity'),next_action='reconcile' if state['status'] in ('unknown','start_pending') else 'status',execution_repeated=False)
        if action=='probe' and started and (not retry or state.get('dispatch_stopped')):
            raise ValueError('campaign already dispatched; preserve frozen scope and reconcile/status')
        if action in ('status','reconcile','stop_dispatch','resume'):
            if not frozen:raise ValueError('campaign has no frozen controller configuration')
            if action=='resume' and (frozen!=config or
                    (policy is not None and dict(policy,resources=config['resources'])!=state['stop_policy'])):
                state.pop('resume_reconcile',None)
                _write(path,state)
                raise ValueError('frozen campaign configuration or policy changed; reconcile before resume')
            config=frozen;effective=state['stop_policy'];contract=state['contract_snapshot']
        else:
            effective=_config_check(root,config,policy)
            contract=_contract_snapshot(root,config)
        if action=='probe' and retry:
            if frozen!=config or state.get('stop_policy')!=effective or state.get('contract_snapshot')!=contract:
                raise ValueError('a proven absent start may only renew the probe for the same frozen contract')
            state['start_proven_absent']=True
        if action=='start':
            if state['status'] not in ('probed','not_started'):raise ValueError('successful current probe required before start')
            if not state.get('probe') or frozen!=config or state.get('stop_policy')!=effective:raise ValueError('probe the exact current configuration before start')
            if contract!=state.get('contract_snapshot'):raise ValueError('contract reference or adapter entry content changed; repeat probe before start')
            verification=onboarding.parse_json(_read_ref(root,state['probe']['verification_ref']))
            if verification!=state.get('probe_verification'):raise ValueError('probe receipt changed; repeat probe before start')
            for ref,expected in state.get('probe_evidence',{}).items():
                if hashlib.sha256(_read_ref(root,ref).encode()).hexdigest()!=expected:
                    raise ValueError('probe evidence changed; repeat probe before start')
            _fresh_probe(verification)
            if datetime.now(timezone.utc)>=_date(config['resources']['deadline']):raise ValueError('deadline reached; do not start')
            state.pop('start_proven_absent',None)
            state.update(status='start_pending',intent_id=campaign_id+'_start')
            _write(path,state)  # Durable before any external call; never infer failed launch from timeout.
        if action=='resume':
            if _contract_snapshot(root,config)!=contract:raise ValueError('frozen contract or adapter content changed; resume is blocked')
            checkpoint,gate=_resume_gate(root,state,config,effective)
            if gate['decision'] not in ('continue','confirm'):
                return dict(status=state['status'],resume_dispatched=False,stop_check=gate,execution_repeated=False)
            for pending in state.get('resume_intents',{}).values():
                if pending['status'] in ('pending','unknown'):
                    return dict(status=state['status'],resume_dispatched=False,resume_intent_id=pending['intent_id'],resume_status=pending['status'],next_action='reconcile',execution_repeated=False)
            resume=state.setdefault('resume_intents',{}).get(checkpoint)
            if resume and resume['status']!='not_applied':
                return dict(status=state['status'],resume_dispatched=False,resume_intent_id=resume['intent_id'],resume_status=resume['status'],
                            next_action='reconcile' if resume['status'] in ('pending','unknown') else 'status',execution_repeated=False)
            resume=resume or dict(intent_id=campaign_id+'_resume_'+str(time.time_ns()))
            resume['status']='pending';state['resume_intents'][checkpoint]=resume
            state['active_resume_checkpoint']=checkpoint
            _write(path,state)
        if action=='reconcile':
            state.pop('resume_reconcile',None)
            _write(path,state)  # A failed newer query must not reuse an older resume clearance.
        if action=='stop_dispatch':
            state['dispatch_stopped']=True
            _write(path,state)  # Local stop intent survives a lost remote acknowledgement.
        request=dict(schema_version=1,project_id=config['project_id'],campaign_id=campaign_id,action=action,
                     request_id=action+'_'+str(time.time_ns()),config_revision=config['revision'],protocol_ref=config['protocol_ref'],
                     intent_id=state.get('intent_id'),identity=state.get('identity'),config=config,stop_policy=effective,contract_snapshot=contract)
        if state.get('active_resume_checkpoint'):
            checkpoint=state['active_resume_checkpoint'];pending=state['resume_intents'][checkpoint]
            request.update(resume_checkpoint=checkpoint,resume_intent_id=pending['intent_id'])
        try:
            if action in ('status','reconcile','stop_dispatch') and _adapter_snapshot(root,config)!=contract['adapter']:
                raise ValueError('frozen adapter changed; restore the verified entry before contacting this controller')
            response=_invoke(config['execution']['adapter_argv'],request,root,timeout);_envelope(response,request)
            if action=='probe':
                verification,proof=_probe_verification(root,response,request)
                state.update(status='probed',config_snapshot=config,stop_policy=effective,probe=response,
                             probe_verification=verification,probe_evidence=proof,contract_snapshot=contract)
            else:
                status=response.get('status')
                allowed={'start':('running','finished'),'status':('running','finished','failed','unknown','dispatch_stopped'),
                         'reconcile':('running','finished','failed','unknown','not_started','dispatch_stopped'),
                         'stop_dispatch':('dispatch_stopped',),'resume':('running','finished')}[action]
                if status not in allowed:raise ValueError('invalid controller status acknowledgement')
                if (status in ('running','finished','failed') or response.get('identity') is not None) and (not isinstance(response.get('identity'),str) or not response['identity'].strip()):raise ValueError('actual controller identity required')
                if state.get('identity') and response.get('identity',state['identity'])!=state['identity']:raise ValueError('controller identity changed; reconcile the original controller')
                if state['status'] in ('finished','failed') and status not in (state['status'],'dispatch_stopped'):
                    raise ValueError('terminal campaign cannot return to a different controller status')
                if status=='not_started' and (response.get('definitively_not_started') is not True or response.get('identity') or state.get('identity') or state['status'] not in ('unknown','start_pending')):raise ValueError('only an unresolved unacknowledged submission can be proven not started')
                if action=='resume':
                    if response.get('resume_intent_id')!=request['resume_intent_id'] or response.get('resume_checkpoint')!=request['resume_checkpoint']:
                        raise ValueError('resume acknowledgement intent/checkpoint mismatch')
                    state['resume_intents'][request['resume_checkpoint']]['status']='acknowledged'
                if status!='running':state.pop('resume_reconcile',None)
                if action=='reconcile' and status=='running':
                    state['resume_reconcile']=dict(observed_at=datetime.now(timezone.utc).isoformat(),
                        **{k:response.get(k) for k in ('resume_checkpoint','usage_snapshot_ref','model_snapshot_ref')})
                    cp=state.get('active_resume_checkpoint')
                    pending=state.get('resume_intents',{}).get(cp)
                    if pending and pending['status'] in ('pending','unknown'):
                        resolution=response.get('resume_resolution')
                        if response.get('resume_intent_id')==pending['intent_id'] and response.get('resume_checkpoint')==cp:
                            if resolution=='applied':pending['status']='acknowledged'
                            elif resolution=='not_applied' and response.get('definitively_not_applied') is True:pending['status']='not_applied'
                state.update(status=status)
                if status=='dispatch_stopped':state['dispatch_stopped']=True
                if response.get('identity') is not None:state['identity']=response['identity']
            outcome=dict(request=request,response=response)
            public=dict(status=state['status'],response=response,execution_repeated=False)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,TimeoutError,subprocess.TimeoutExpired) as exc:
            if action=='start':state['status']='unknown'
            elif action=='probe':state['status']='probe_failed'
            elif action in ('status','reconcile'):
                state.pop('resume_reconcile',None)
                if state['status']=='running':state['status']='unknown'
            elif action=='resume':
                state['resume_intents'][request['resume_checkpoint']]['status']='unknown'
                state.pop('resume_reconcile',None)
            outcome=dict(request=request,error=str(exc))
            public=dict(status=state['status'],error=str(exc),next_action='probe' if action=='probe' else 'reconcile',execution_repeated=False)
        if action=='resume':
            public.update(resume_dispatched=True,resume_intent_id=request['resume_intent_id'],
                          resume_status=state['resume_intents'][request['resume_checkpoint']]['status'])
        receipt_rel='ops/records/research_entry/'+campaign_id+'/receipts/'+request['request_id']+'.json'
        _write(_local(root,receipt_rel),outcome);state['receipts'].append(receipt_rel);_write(path,state)
        public['state_ref']=str(path.relative_to(root));return public
