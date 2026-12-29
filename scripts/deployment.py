"""Inspect declared project capabilities; never execute configured adapter commands."""
import copy

CAPABILITIES = ('prepare', 'submit', 'status', 'collect', 'reconcile', 'stop_dispatch',
                'error_analysis', 'feature_activation', 'concept_activation', 'attribution',
                'intervention', 'summary_import', 'feedback_register')

def initial(project_id):
    return dict(schema_version=1, project_id=project_id, status='not_connected',
        task=dict(kind=None, evaluation_unit=None, positive_label=None, split_ref=None,
                  threshold_policy_ref=None, metric_adapter_ref=None),
        environment=dict(runtime=None, device=None, scheduler=None, data_access_ref=None),
        adapters={k:dict(status='not_configured', entrypoint_ref=None, validation_ref=None,
                        reason=None) for k in CAPABILITIES},
        diagnostics=dict(screening='per_completed_evaluation', deep_analysis='event_driven',
                         max_samples=None, gpu_hours=None, storage_ref=None, trigger_policy_ref=None),
        interaction=dict(mode='offline_files', channel_ref=None, refresh_ref=None),
        roles=dict(preset='light', independent_review_required_for=['major_direction', 'final_claim']),
        extensions={})

def merge(base, override):
    """Recursive maps; lists/scalars replace. Null explicitly clears a value."""
    out=copy.deepcopy(base)
    for k,v in override.items():
        out[k]=merge(out[k],v) if isinstance(v,dict) and isinstance(out.get(k),dict) else copy.deepcopy(v)
    return out

def inspect(config, project_id):
    errors=[]; ready=[]; missing=[]; declared=[]
    if config.get('schema_version')!=1: errors.append('unsupported deployment schema')
    if config.get('project_id')!=project_id: errors.append('deployment project mismatch')
    adapters=config.get('adapters',{})
    if not isinstance(adapters,dict): return dict(errors=errors+['adapters must be an object'], ready=[],missing=list(CAPABILITIES),declared=[],declared_validated=[])
    for name in dict.fromkeys((*CAPABILITIES,*adapters)):
        a=adapters.get(name,{})
        if not isinstance(a,dict):errors.append(name+': adapter must be an object');continue
        status=a.get('status','not_configured')
        if status not in ('not_configured','available','validated','unavailable','not_applicable'):
            errors.append(name+': invalid status');continue
        if status in ('available','validated'):
            if not isinstance(a.get('entrypoint_ref'),str) or not a['entrypoint_ref'].strip():errors.append(name+': missing entrypoint_ref')
            if status=='validated':
                if not isinstance(a.get('validation_ref'),str) or not a['validation_ref'].strip():errors.append(name+': missing validation_ref')
                elif a.get('entrypoint_ref'):ready.append(name)
            else:declared.append(name)
        elif status in ('unavailable','not_applicable') and not a.get('reason'):errors.append(name+': missing reason')
        if status!='validated':missing.append(name)
    return dict(errors=errors,ready=[],declared_validated=ready,declared=declared,missing=missing,
                scope='Declared capability inspection only; receipt contents, actual environment and authorization require verification. No commands executed.')
