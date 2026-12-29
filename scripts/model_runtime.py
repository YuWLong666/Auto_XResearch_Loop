"""Pure model-availability gates and a resume plan over the existing project ledger.

No network, retries, quota purchases, fallback selection or experiment submission.
Returned actions must be consumed under the original controller's stop/budget checks.
"""
from datetime import datetime, timedelta, timezone
from graphlib import CycleError, TopologicalSorter

STATES = {'available','quota_exhausted','rate_limited','auth_error','transient_error','unknown'}
ROLE_STATES = {'pending','paused_model','paused_user','running','unknown','partial','completed','cancelled','stopped'}
JOB_STATES = {'registered','submitting','unknown','queued','running','finished','failed','cancelled','stopped'}


def initial_policy():
    return dict(schema_version=1,enabled=True,snapshot_max_age_seconds=300,
                retry=dict(max_attempts=3,base_delay_seconds=30,max_delay_seconds=300),fallbacks=[])


def _text(value):return isinstance(value,str) and bool(value.strip())


def _date(value):
    if not isinstance(value,str):raise ValueError('timestamp required')
    value=datetime.fromisoformat(value.replace('Z','+00:00'))
    if value.tzinfo is None:raise ValueError('timezone required')
    return value


def _time(now):
    value=now or datetime.now(timezone.utc)
    if not isinstance(value,datetime) or value.tzinfo is None:raise ValueError('timezone-aware now required')
    return value


CREDENTIAL_KEYS = {'api_key','apikey','password','passwd','access_token','refresh_token',
                   'auth_token','token','secret','secret_key','private_key','authorization_header','bearer_token',
                   'client_secret'}
_CREDENTIAL_NAMES = {key.replace('_','') for key in CREDENTIAL_KEYS}


def is_credential_key(key):
    return isinstance(key,str) and key.lower().replace('-','').replace('_','') in _CREDENTIAL_NAMES


def _credential_errors(value):
    errors=[]
    def visit(item):
        if isinstance(item,dict):
            for key,child in item.items():
                if is_credential_key(key):
                    errors.append('credential field forbidden: '+key+'; use a credential reference')
                visit(child)
        elif isinstance(item,list):
            for child in item:visit(child)
    visit(value)
    return errors


def validate_policy(policy):
    if not isinstance(policy,dict):return ['model policy must be an object']
    errors=_credential_errors(policy)
    if type(policy.get('schema_version')) is not int or policy['schema_version']!=1:errors.append('unsupported model policy schema')
    if type(policy.get('enabled')) is not bool:errors.append('enabled must be boolean')
    age=policy.get('snapshot_max_age_seconds')
    if type(age) is not int or not 1<=age<=86400:errors.append('snapshot_max_age_seconds must be 1..86400')
    retry=policy.get('retry')
    if not isinstance(retry,dict):errors.append('retry must be an object')
    else:
        for key,low,high in [('max_attempts',0,20),('base_delay_seconds',1,3600),('max_delay_seconds',1,86400)]:
            value=retry.get(key)
            if type(value) is not int or not low<=value<=high:errors.append('invalid retry.'+key)
        if not any(e.startswith('invalid retry.') for e in errors) and retry['base_delay_seconds']>retry['max_delay_seconds']:
            errors.append('retry base delay exceeds maximum')
    fallbacks=policy.get('fallbacks',[])
    if not isinstance(fallbacks,list):errors.append('fallbacks must be a list')
    else:
        ids=[]
        for item in fallbacks:
            if not isinstance(item,dict) or any(not _text(item.get(k)) for k in ('provider_id','authorization_ref','capability_ref','data_scope_ref','cost_ref')):
                errors.append('fallback needs provider_id and authorization/capability/data_scope/cost refs')
            else:ids.append(item['provider_id'])
        if len(set(ids))!=len(ids):errors.append('duplicate fallback provider_id')
    return errors


def validate_snapshot(snapshot):
    if not isinstance(snapshot,dict):return ['model snapshot must be an object']
    errors=_credential_errors(snapshot)
    if type(snapshot.get('schema_version')) is not int or snapshot['schema_version']!=1:errors.append('unsupported model snapshot schema')
    for key in ('project_id','checkpoint_ref','controller_state_ref'):
        if not _text(snapshot.get(key)):errors.append(key+' required')
    try:_date(snapshot.get('observed_at'))
    except (ValueError,TypeError):errors.append('observed_at must include timezone')
    if snapshot.get('dispatch_state','active') not in ('active','paused_model','paused_user','stopped','finished'):
        errors.append('invalid dispatch_state')
    providers=snapshot.get('providers')
    if not isinstance(providers,list) or not providers:return errors+['providers must be a nonempty list']
    provider_ids=[]
    for provider in providers:
        if not isinstance(provider,dict):errors.append('provider must be an object');continue
        for key in ('id','quota_scope'):
            if not _text(provider.get(key)):errors.append('provider '+key+' required')
        if _text(provider.get('id')):provider_ids.append(provider['id'])
        if not isinstance(provider.get('state'),str) or provider['state'] not in STATES:errors.append('invalid provider state')
        try:_date(provider.get('observed_at'))
        except (ValueError,TypeError):errors.append('provider observed_at must include timezone')
        if type(provider.get('retry_attempts')) is not int or provider['retry_attempts']<0:errors.append('invalid provider retry_attempts')
        if provider.get('retry_after') is not None:
            try:_date(provider['retry_after'])
            except (ValueError,TypeError):errors.append('retry_after must be a timestamp with timezone')
    if len(set(provider_ids))!=len(provider_ids):errors.append('duplicate provider id')
    required=snapshot.get('required_provider_ids')
    if not isinstance(required,list) or not required or any(not _text(x) for x in required) or len(set(required))!=len(required):
        errors.append('required_provider_ids must be unique nonempty identifiers')
    elif not set(required)<=set(provider_ids):errors.append('required provider is not registered in snapshot')
    roles=snapshot.get('role_tasks',[]);jobs=snapshot.get('training_jobs',[])
    if not isinstance(roles,list) or not isinstance(jobs,list):return errors+['role_tasks and training_jobs must be lists']
    role_ids=[];job_ids=[]
    for job in jobs:
        if not isinstance(job,dict):errors.append('training job must be an object');continue
        if not _text(job.get('id')):errors.append('training job id required')
        else:job_ids.append(job['id'])
        if not isinstance(job.get('status'),str) or job['status'] not in JOB_STATES:errors.append('invalid training job status')
        for key in ('collected','reviewed'):
            if key in job and type(job[key]) is not bool:errors.append('job '+key+' must be boolean')
        if job.get('status') in ('queued','running') and not _text(job.get('identity')):errors.append('running job identity required')
        if job.get('collected') is True and not _text(job.get('result_ref')):errors.append('collected job result_ref required')
        if job.get('reviewed') is True and (job.get('collected') is not True or not _text(job.get('review_ref'))):errors.append('reviewed job needs collected result and review_ref')
    for role in roles:
        if not isinstance(role,dict):errors.append('role must be an object');continue
        if not _text(role.get('id')):errors.append('role id required')
        else:role_ids.append(role['id'])
        if not isinstance(role.get('status'),str) or role['status'] not in ROLE_STATES:errors.append('invalid role status')
        if role.get('provider_id') not in provider_ids:errors.append('role provider not registered')
        for key in ('input_revision','current_input_revision'):
            if not _text(role.get(key)):errors.append('role '+key+' required')
        for key in ('dependencies','job_ids'):
            values=role.get(key,[])
            if not isinstance(values,list) or any(not _text(x) for x in values) or len(set(values))!=len(values):errors.append('invalid role '+key)
        if 'committed' in role and type(role['committed']) is not bool:errors.append('role committed must be boolean')
        if role.get('status') in ('running','unknown','partial') and not _text(role.get('request_id')):errors.append('unresolved role request_id required')
    if len(set(role_ids))!=len(role_ids):errors.append('duplicate role id')
    if len(set(job_ids))!=len(job_ids):errors.append('duplicate job id')
    if errors:return errors
    graph={role['id']:role.get('dependencies',[]) for role in roles}
    known_jobs=set(job_ids)
    for role in roles:
        if not set(role.get('dependencies',[]))<=graph.keys():errors.append('missing role dependency: '+role['id'])
        if not set(role.get('job_ids',[]))<=known_jobs:errors.append('missing role job: '+role['id'])
    if errors:return errors
    try:TopologicalSorter(graph).prepare()
    except CycleError:errors.append('role dependency cycle')
    return errors


def _fresh(timestamp,now,max_age):return -60<=(now-_date(timestamp)).total_seconds()<=max_age


def evaluate(policy,snapshot,now=None):
    """Gate the requested providers; never assume that elapsed cooldown restores quota."""
    def result(decision,reason,**extra):
        return dict(decision=decision,reasons=[reason],retry_at=None,execution_started=False,**extra)
    errors=validate_policy(policy)
    if errors:return result('blocked','invalid_model_policy',errors=errors)
    if not policy['enabled']:return result('ready','model_availability_gate_disabled')
    errors=validate_snapshot(snapshot)
    if errors:return result('blocked','invalid_model_snapshot',errors=errors)
    try:now=_time(now)
    except ValueError as exc:return result('blocked',str(exc))
    if not _fresh(snapshot['observed_at'],now,policy['snapshot_max_age_seconds']):return result('reconcile','stale_model_snapshot')
    required=set(snapshot['required_provider_ids'])
    providers=snapshot['providers']
    scopes={p['quota_scope'] for p in providers if p['id'] in required}
    selected=[p for p in providers if p['quota_scope'] in scopes]
    if any(not _fresh(p['observed_at'],now,policy['snapshot_max_age_seconds']) for p in selected):return result('reconcile','stale_provider_observation')
    selected_ids={p['id'] for p in selected}
    unresolved=[r['id'] for r in snapshot.get('role_tasks',[]) if r['provider_id'] in selected_ids and r['status'] in ('running','unknown','partial')]
    if unresolved:return result('reconcile','unresolved_model_request_may_be_billed',role_ids=unresolved)
    if any(p['state']=='unknown' for p in selected):return result('reconcile','provider_availability_unknown')
    unavailable=[p for p in selected if p['state']!='available']
    if not unavailable:return result('ready','required_provider_observations_available')
    affected={p['quota_scope'] for p in unavailable}
    out=result('wait_model','model_unavailable',affected_provider_ids=[p['id'] for p in selected if p['quota_scope'] in affected],
               quota_scopes=sorted(affected),states={p['id']:p['state'] for p in unavailable},
               automatic_retry=False,automatic_fallback=False)
    terminal=any(p['state'] in ('quota_exhausted','auth_error') or p['retry_attempts']>=policy['retry']['max_attempts'] for p in unavailable)
    if terminal:
        out['reasons']=['quota_or_auth_interruption_or_retry_limit'];return out
    times=[]
    for provider in unavailable:
        delay=min(policy['retry']['max_delay_seconds'],policy['retry']['base_delay_seconds']*2**min(provider['retry_attempts'],20))
        # Polling the same checkpoint must not move the recheck indefinitely into the future.
        observed=_date(provider['observed_at'])
        when=observed+timedelta(seconds=delay)
        if provider.get('retry_after'):
            retry_after=_date(provider['retry_after'])
            if retry_after>observed+timedelta(seconds=policy['retry']['max_delay_seconds']):
                out['reasons']=['provider_retry_after_exceeds_bounded_recheck_window'];return out
            when=max(when,retry_after)
        times.append(when)
    out['retry_at']=max(times).isoformat()
    out['recheck_due']=now>=max(times)
    out['reasons']=['bounded_recheck_suggested_new_observation_required']
    return out


def _reusable(role):
    return role['status']=='completed' and role.get('committed') is True and _text(role.get('output_ref')) and role['input_revision']==role['current_input_revision']


def reusable_receipts(snapshot):
    """Only validated snapshots may supply dependencies for role recovery or reuse."""
    roles={r['id']:r for r in snapshot.get('role_tasks',[])}
    collected={j['id'] for j in snapshot.get('training_jobs',[])
               if j['status'] in ('finished','failed') and j.get('collected') is True}
    graph={ident:role.get('dependencies',[]) for ident,role in roles.items()}
    reusable=set()
    for ident in TopologicalSorter(graph).static_order():
        if (_reusable(roles[ident]) and reusable.issuperset(graph[ident])
                and collected.issuperset(roles[ident].get('job_ids',[]))):
            reusable.add(ident)
    return reusable,collected


def plan_resume(policy,snapshot,now=None):
    """Return a read-only plan for ALL recorded unfinished project tasks, not a queue."""
    gate=evaluate(policy,snapshot,now)
    report=dict(**gate,actions=[],requires_global_stop_check=True,budget_reset=False,deadline_reset=False,
                new_dispatch_allowed=False,requires_explicit_resume=isinstance(snapshot,dict)
                and snapshot.get('dispatch_state') in ('paused_model','paused_user'))
    # Invalid ledger identity/shape cannot safely name jobs to operate on.
    errors=validate_snapshot(snapshot)
    if errors:
        report.update(decision='blocked',reasons=['invalid_model_snapshot'],errors=errors);return report
    actions=report['actions']
    def add(action,kind,ident,**extra):actions.append(dict(action=action,kind=kind,id=ident,**extra))
    try:current=_time(now)
    except ValueError:return report
    stale=not _fresh(snapshot['observed_at'],current,policy.get('snapshot_max_age_seconds',300)) if not validate_policy(policy) else True
    if stale:
        add('refresh_checkpoint','project',snapshot['project_id'],checkpoint_ref=snapshot['checkpoint_ref'])
        return report
    halted=snapshot.get('dispatch_state') in ('stopped','finished')
    if report['requires_explicit_resume'] and gate['decision']=='ready':
        report.update(decision='reconcile',reasons=['reconcile_paused_project_before_resume'])
    jobs={j['id']:j for j in snapshot.get('training_jobs',[])}
    for job in jobs.values():
        status=job['status'];ident=job['id']
        if status in ('registered','submitting','unknown'):add('reconcile_job','training_job',ident,identity=job.get('identity'))
        elif status in ('queued','running'):add('poll_existing_job','training_job',ident,identity=job['identity'])
        elif status in ('finished','failed'):
            if job.get('collected') is not True:add('collect_result','training_job',ident,result_ref=job.get('result_ref'))
            if job.get('reviewed') is not True:add('queue_result_review','training_job',ident,after_collection=job.get('collected') is not True,result_ref=job.get('result_ref'))
            else:add('reuse_result_review','training_job',ident,review_ref=job['review_ref'])
        else:add('preserve_terminal_job','training_job',ident,status=status)
    roles={r['id']:r for r in snapshot.get('role_tasks',[])}
    # A current-looking child receipt cannot release its dependants while an
    # upstream role or collected result is still missing. Preserve display order.
    reusable,collected=reusable_receipts(snapshot)
    provider_gates={}
    for role in roles.values():
        ident=role['id'];status=role['status']
        if status in ('cancelled','stopped'):add('preserve_terminal_role','role',ident,status=status);continue
        if ident in reusable:add('reuse_completed_role','role',ident,output_ref=role['output_ref']);continue
        if status in ('running','unknown','partial'):
            add('reconcile_role_request','role',ident,request_id=role['request_id'],provider_id=role['provider_id']);continue
        if halted:add('hold_role','role',ident,reason='project_dispatch_terminal');continue
        if status=='paused_user':
            add('hold_role','role',ident,reason='preserve_explicit_role_stop')
            continue
        if report['requires_explicit_resume']:
            add('hold_role','role',ident,reason='resume_original_checkpoint_before_dispatch')
            continue
        deps=[d for d in role.get('dependencies',[]) if d not in reusable]
        job_deps=[j for j in role.get('job_ids',[]) if j not in collected]
        if deps or job_deps:add('wait_dependencies','role',ident,role_ids=deps,job_ids=job_deps);continue
        provider=role['provider_id']
        if provider not in provider_gates:
            provider_gates[provider]=evaluate(policy,dict(snapshot,required_provider_ids=[provider]),current)
        local_gate=provider_gates[provider]
        if local_gate['decision']!='ready':
            add('wait_for_model' if local_gate['decision']=='wait_model' else 'verify_model_state','role',ident,
                provider_id=role['provider_id'],gate=local_gate);continue
        add('resume_role','role',ident,provider_id=role['provider_id'],input_revision=role['current_input_revision'],
            reuse_partial_output=False,revalidate_output=True,
            reason='inputs_changed_or_output_uncommitted' if status=='completed' else 'resume_unfinished_role')
    if halted:
        report['decision']='blocked';report['reasons']=['project_dispatch_terminal_only_reconcile_collect']
    return report
