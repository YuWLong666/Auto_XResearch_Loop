"""Interactive intake and bounded local configuration discovery. Never executes adapters."""
import copy
from datetime import datetime
import json
import math
from pathlib import Path, PurePosixPath
import re
import tempfile
import model_runtime

CONFIG = 'configs/onboarding.json'
MAX_JSON_BYTES = 1024 * 1024
HOST = re.compile(r'(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9][A-Za-z0-9._-]*\Z')
FIELDS = {'schema_version','project_id','revision','local_root','connection','goal','resources',
          'authorization_ref','scope_ref','protocol_ref','execution','source_refs','extensions'}
GROUPS = {'connection':{'transport','host','remote_root','python'},
          'goal':{'text','acceptance_ref'},
          'resources':{'gpu_hours','max_runs','deadline','confirmation_gpu_hours','model_calls'},
          'execution':{'mode','adapter_argv','controller_state_ref','validation_ref'}}
SECRET_KEYS = model_runtime.CREDENTIAL_KEYS


def _text(value):
    return isinstance(value,str) and bool(value.strip()) and not any(c in value for c in '\x00\r')


def _path(root, relative):
    path=Path(root)/relative
    if not path.resolve().is_relative_to(Path(root).resolve()):raise ValueError('Onboarding path escapes project')
    return path


def parse_json(text):
    """Reject ambiguous stop, budget and identity fields, including nested values."""
    def unique_object(pairs):
        record={}
        for name,value in pairs:
            if name in record:raise ValueError('Duplicate JSON field is not allowed')
            record[name]=value
        return record
    def finite_number(raw):
        number=float(raw)
        if not math.isfinite(number):raise ValueError('Nonfinite JSON is not allowed')
        return number
    try:
        return json.loads(text,object_pairs_hook=unique_object,parse_float=finite_number,
                          parse_constant=finite_number)
    except RecursionError as exc:
        raise ValueError('JSON structure exceeds nesting limit') from exc


def read_json(path):
    path=Path(path)
    with path.open('rb') as stream:raw=stream.read(MAX_JSON_BYTES+1)
    if len(raw)>MAX_JSON_BYTES:raise ValueError('Intake metadata exceeds 1 MiB; provide a small structured record')
    return parse_json(raw.decode('utf-8'))


def _merge(left,right):
    result=copy.deepcopy(left)
    for key,value in right.items():
        result[key]=_merge(result[key],value) if isinstance(result.get(key),dict) and isinstance(value,dict) else copy.deepcopy(value)
    return result


def _identity(root,project_id=None):
    """Cross-check independent project records before trusting an intake identity."""
    known=project_id
    profile={}
    for relative in ('configs/research_system.json','Summary_Plan/summary.json'):
        path=_path(root,relative)
        if not path.is_file():continue
        record=read_json(path)
        if not isinstance(record,dict) or not _text(record.get('project_id')):
            raise ValueError('Existing project record lacks a valid identity: '+relative)
        if known is not None and record['project_id']!=known:
            raise ValueError('Existing project identity differs: '+relative)
        known=record['project_id']
        if relative=='configs/research_system.json':profile=record
    return known,profile


def initial(project_id,root):
    """Reuse only known small configuration fields; no remote access or speculative inference."""
    root=Path(root)
    _,profile=_identity(root,project_id)
    doc=dict(schema_version=1,project_id=project_id,revision=1,local_root='.',
             connection=dict(transport=None,host=None,remote_root=None,python=None),
             goal=dict(text=None,acceptance_ref=None),
             resources=dict(gpu_hours=None,max_runs=None,deadline=None,confirmation_gpu_hours=None,model_calls=None),
             authorization_ref=None,scope_ref=None,protocol_ref=None,
             execution=dict(mode='host_agent',adapter_argv=[],controller_state_ref=None,validation_ref=None),
             source_refs=[],extensions={})
    if profile:
        doc['source_refs'].append('configs/research_system.json')
        remote=profile.get('remote_root')
        if _text(remote):doc['connection']['remote_root']=remote
        # A path named remote_root also occurs in local projects; it is not transport evidence.
        explicit=[profile[key] for key in ('transport','runtime') if profile.get(key) in ('local','ssh')]
        if len(set(explicit))>1:raise ValueError('Existing transport/runtime conflict')
        if explicit:doc['connection']['transport']=explicit[0]
        for key in ('host','ssh_host'):
            if _text(profile.get(key)):doc['connection']['host']=profile[key];break
        resource_profile=profile.get('resources') or {}
        if not isinstance(resource_profile,dict):raise ValueError('Existing resources must be an object')
        for key in doc['resources']:
            value=resource_profile.get(key)
            if value is not None:doc['resources'][key]=value
        for key in ('protocol_ref','scope_ref'):
            if _text(profile.get(key)):doc[key]=profile[key]
        refs=profile.get('authorization_refs',[])
        if isinstance(refs,list) and refs and _text(refs[0]):doc['authorization_ref']=refs[0]
        if _text(profile.get('controller_state')):doc['execution']['controller_state_ref']=profile['controller_state']
    return doc


def load(root,project_id=None):
    root=Path(root);path=_path(root,CONFIG)
    known,_=_identity(root,project_id)
    if path.is_file():
        doc=read_json(path)
        errors=validate(doc)
        if not errors and known is not None and doc.get('project_id')!=known:raise ValueError('Intake project mismatch')
        if errors:raise ValueError('; '.join(errors))
        return doc
    return initial(known or root.name,root)


def validate(doc):
    errors=[]
    if not isinstance(doc,dict):return ['intake must be an object']
    if set(doc)-FIELDS:errors.append('unknown intake fields: '+', '.join(sorted(set(doc)-FIELDS)))
    if type(doc.get('schema_version')) is not int or doc.get('schema_version')!=1:errors.append('unsupported intake schema')
    if not _text(doc.get('project_id')):errors.append('project_id required')
    if type(doc.get('revision')) is not int or doc['revision']<1:errors.append('revision must be a positive integer')
    if doc.get('local_root')!='.':errors.append('local_root must be . (actual project root supplied by caller)')
    for group,keys in GROUPS.items():
        value=doc.get(group)
        if not isinstance(value,dict):errors.append(group+' must be an object');continue
        if set(value)-keys:errors.append(group+': unknown fields')
    if any(not isinstance(doc.get(group),dict) for group in GROUPS):return errors
    def secrets(value):
        if isinstance(value,dict):
            for key,child in value.items():
                if model_runtime.is_credential_key(key):errors.append('do not store credentials; use existing SSH/credential references')
                secrets(child)
        elif isinstance(value,list):
            for child in value:secrets(child)
    secrets(doc)
    c=doc['connection'];g=doc['goal'];r=doc['resources'];x=doc['execution']
    if c.get('transport') not in (None,'local','ssh'):errors.append('connection.transport must be local or ssh')
    if c.get('host') is not None and (not isinstance(c['host'],str) or not HOST.fullmatch(c['host'])):errors.append('host must be an SSH alias or user@host, without credentials/flags')
    for key in ('remote_root','python'):
        if c.get(key) is not None and (not _text(c[key]) or '\n' in c[key]):errors.append('invalid connection.'+key)
    if isinstance(c.get('remote_root'),str) and c.get('transport')=='ssh' and not PurePosixPath(c['remote_root']).is_absolute():errors.append('SSH remote_root must be an absolute execution path')
    for key in ('text','acceptance_ref'):
        if g.get(key) is not None and not _text(g[key]):errors.append('invalid goal.'+key)
    for key in ('authorization_ref','scope_ref','protocol_ref'):
        if doc.get(key) is not None and not _text(doc[key]):errors.append('invalid '+key)
    for key in ('gpu_hours','confirmation_gpu_hours'):
        value=r.get(key)
        if value is not None and (type(value) not in (int,float) or
                (type(value) is float and not math.isfinite(value)) or value<0):errors.append(key+' must be nonnegative or unknown')
    for key in ('max_runs','model_calls'):
        value=r.get(key)
        if value is not None and (type(value) is not int or value<1):errors.append(key+' must be a positive integer or unknown')
    if not any(k.startswith(('gpu_hours','confirmation_gpu_hours')) for k in errors):
        if r.get('gpu_hours') is not None and r.get('confirmation_gpu_hours') is not None and r['confirmation_gpu_hours']>r['gpu_hours']:errors.append('confirmation budget exceeds total GPU budget')
    if r.get('deadline') is not None:
        try:
            deadline=datetime.fromisoformat(r['deadline'].replace('Z','+00:00'))
            if deadline.tzinfo is None:raise ValueError('missing timezone')
        except (ValueError,TypeError,AttributeError):errors.append('deadline must be an ISO timestamp with timezone')
    if x.get('mode') not in ('host_agent','controller'):errors.append('execution.mode must be host_agent or controller')
    argv=x.get('adapter_argv')
    if not isinstance(argv,list) or any(not _text(a) or '\n' in a for a in argv):errors.append('adapter_argv must be a string argument array; never a shell command string')
    elif any(a.startswith('-') and model_runtime.is_credential_key(a.split('=')[0].lstrip('-')) for a in argv):
        errors.append('do not put credentials in adapter_argv')
    for key in ('controller_state_ref','validation_ref'):
        if x.get(key) is not None and not _text(x[key]):errors.append('invalid execution.'+key)
    refs=doc.get('source_refs',[])
    if not isinstance(refs,list) or any(not _text(ref) for ref in refs):errors.append('source_refs must be string references')
    if not isinstance(doc.get('extensions',{}),dict):errors.append('extensions must be an object')
    return errors


def inspect(doc,root=None):
    """Configuration completeness only. Live probe/receipts belong to the runtime bridge."""
    errors=validate(doc);missing=[]
    if errors:return dict(errors=errors,missing=[],configured=False,ready=False,stage='invalid',receipt_state='not_checked')
    required=['connection.transport','connection.remote_root','connection.python','goal.text','goal.acceptance_ref',
              'authorization_ref','scope_ref','protocol_ref','resources.gpu_hours','resources.max_runs',
              'resources.deadline','resources.confirmation_gpu_hours','resources.model_calls']
    if doc['connection'].get('transport')=='ssh':required.append('connection.host')
    if doc['execution'].get('mode')=='controller':required+=['execution.adapter_argv','execution.controller_state_ref']
    for dotted in required:
        value=doc
        for key in dotted.split('.'):value=value.get(key) if isinstance(value,dict) else None
        if value is None or value=='' or value==[]:missing.append(dotted)
    receipt_state='not_provided'
    ref=doc['execution'].get('validation_ref')
    if ref:
        receipt_state='reference_only'
        if root is not None:
            try:receipt_state='local_receipt_exists_unverified' if _path(Path(root),ref).is_file() else 'missing_local_receipt'
            except ValueError:receipt_state='external_reference_unverified'
    return dict(errors=[],missing=missing,configured=not missing,ready=False,
                stage='needs_input' if missing else 'configured_needs_live_probe',receipt_state=receipt_state,
                scope='No connection, adapter execution or authorization verification. Runtime probe determines launch readiness.')


def merge(current,answers):
    """Merge one explicit revision; null clears, omitted fields retain previous values."""
    if not isinstance(answers,dict):raise ValueError('answers must be an object')
    if answers.get('schema_version')!=1 or answers.get('project_id')!=current['project_id']:raise ValueError('Intake project/schema mismatch')
    revision=answers.get('revision')
    if type(revision) is not int or revision<1:raise ValueError('Answers need a positive revision')
    result=_merge(current,answers);errors=validate(result)
    if errors:raise ValueError('; '.join(errors))
    if result==current:return result
    if revision<=current['revision']:raise ValueError('Stale or conflicting intake revision; reload current config and increment revision for edits (init creates revision 1)')
    return result


def receive(root,answers,apply=False):
    root=Path(root);path=_path(root,CONFIG)
    if not isinstance(answers,dict):raise ValueError('answers must be an object')
    project_id=answers.get('project_id')
    current=load(root,project_id)
    if path.exists():updated=merge(current,answers)
    else:
        if answers.get('schema_version')!=1 or answers.get('project_id')!=current['project_id']:raise ValueError('Intake project/schema mismatch')
        updated=_merge(current,answers);errors=validate(updated)
        if errors:raise ValueError('; '.join(errors))
    changed=not path.exists() or updated!=current
    report=inspect(updated,root)
    # Merging two admissible records can produce a file that read_json cannot reopen.
    payload=(json.dumps(updated,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
    if len(payload)>MAX_JSON_BYTES:
        raise ValueError('Merged intake exceeds 1 MiB; reference larger material instead')
    if apply and changed:
        path.parent.mkdir(parents=True,exist_ok=True)
        # Reconcile exact prior content immediately before publication; one project writer is required.
        if path.exists() and read_json(path)!=current:raise ValueError('Intake changed during update; reload before merging')
        stream=tempfile.NamedTemporaryFile('wb',dir=path.parent,prefix='.onboarding_',delete=False)
        temp=Path(stream.name)
        try:
            with stream:stream.write(payload)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return dict(status=('received' if changed else 'already_received') if apply else 'preview',
                config=updated,check=report,execution_started=False,path=str(path))


def render_page(doc):
    errors=validate(doc)
    if errors:raise ValueError('; '.join(errors))
    template=(Path(__file__).resolve().parents[1]/'assets/onboarding.html').read_text()
    return template.replace('__INTAKE__',json.dumps(doc,ensure_ascii=False,allow_nan=False).replace('<','\\u003c'))


def wizard(doc,input_fn=input):
    """Ask only unset values in a terminal. Returns a new draft; never writes or launches."""
    result=copy.deepcopy(doc)
    prompts=[('connection.transport','执行位置 local/ssh','text'),('connection.host','SSH别名或user@host（不要密码）','text'),
             ('connection.remote_root','执行端项目目录','text'),('connection.python','Python解释器名称或路径','text'),
             ('goal.text','本轮研究目标','text'),('goal.acceptance_ref','具体验收标准的文件/记录引用','text'),
             ('protocol_ref','数据划分与评价协议引用','text'),('scope_ref','允许修改和执行范围引用','text'),
             ('authorization_ref','已有授权记录引用','text'),('resources.gpu_hours','总GPU小时（CPU任务填0）','float'),
             ('resources.confirmation_gpu_hours','预留确认GPU小时','float'),('resources.max_runs','最多运行数','int'),
             ('resources.model_calls','最多模型调用数','int'),('resources.deadline','截止时间（ISO格式，含时区）','text')]
    for dotted,label,kind in prompts:
        parts=dotted.split('.');parent=result
        for key in parts[:-1]:parent=parent[key]
        if dotted=='connection.host' and result['connection'].get('transport')!='ssh':continue
        if parent.get(parts[-1]) is not None:continue
        answer=input_fn(label+'（回车留待补充）：').strip()
        if answer:parent[parts[-1]]=float(answer) if kind=='float' else int(answer) if kind=='int' else answer
    execution=result['execution']
    if execution['mode']=='controller':
        if not execution.get('adapter_argv'):
            answer=input_fn('已登记的控制器入口参数 JSON 数组，例如 ["python3","ops/adapter.py"]（不填凭据，回车跳过）：').strip()
            if answer:execution['adapter_argv']=parse_json(answer)
        if not execution.get('controller_state_ref'):
            answer=input_fn('控制器权威账本引用（回车跳过）：').strip()
            if answer:execution['controller_state_ref']=answer
    if result!=doc:result['revision']=doc['revision']+1
    errors=validate(result)
    if errors:raise ValueError('; '.join(errors))
    return result
