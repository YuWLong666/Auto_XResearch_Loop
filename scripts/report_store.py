"""Small report publication receipts and navigation. Never collects remote artifacts."""
import hashlib
import json
from pathlib import Path

MANIFEST = 'results/summaries/report_manifest.json'
MAX_INPUT_BYTES = 2 * 1024 * 1024
OWNER = '<!-- auto-research-loop:generated-catalog -->'
CATALOGS = ['Summary_Plan/CATALOG.md','Summary_Plan/Results/CATALOG.md',
            'Summary_Plan/Problems/CATALOG.md','Summary_Plan/Next/CATALOG.md',
            'Summary_Plan/History/CATALOG.md','results/CATALOG.md']


def contained(root, relative):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError('Report path must be project-relative')
    full = root / path
    if not full.resolve().is_relative_to(root.resolve()):
        raise ValueError('Report path escapes project through a symlink: '+str(relative))
    return full


def _read_small(path, limit=MAX_INPUT_BYTES):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f'Expected a small metadata file (at most {limit} bytes): {path}')
    with path.open('rb') as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError('Metadata grew beyond inspection limit: '+str(path))
    return raw


def read_record(path):
    def reject(value):
        raise ValueError(f'Nonfinite JSON value {value} in {path}')
    return json.loads(_read_small(path).decode('utf-8'), parse_constant=reject)


def body_signature(body):
    raw=body.encode('utf-8')
    return dict(size_bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())


def _derived(name):
    """Generated summaries are outputs, never independent source material."""
    name=str(Path(name))
    return (name in CATALOGS or name in (MANIFEST,'results/summaries/research_system.json',
            'Summary_Plan/PROJECT_CONCLUSIONS.md','Summary_Plan/Next/PLAN.md')
            or name in {f'Summary_Plan/{folder}/CURRENT.md' for folder in
                        ('Methods','Experiments','Results','Problems','Feedback','Interpretability','Literature')}
            or (name.startswith('Summary_Plan/Reproduction/') and name.endswith('/REPORT.md')))


def signature(path,expected_bytes=None):
    # Only small owned summaries/reports; never hash model/data/activation artifacts.
    digest=hashlib.sha256()
    size=path.stat().st_size
    if expected_bytes is not None and size!=expected_bytes:
        raise ValueError('File size changed before checking report: '+str(path))
    remaining=size
    with path.open('rb') as stream:
        while remaining:
            block=stream.read(min(65536,remaining))
            if not block:break
            digest.update(block)
            remaining-=len(block)
        if remaining or stream.read(1):raise ValueError('File changed during inspection: '+str(path))
    return dict(size_bytes=size, sha256=digest.hexdigest())


def inputs(root):
    paths=['Summary_Plan/summary.json','Summary_Plan/Problems/issues.json','Summary_Plan/Next/plan.json',
           'Summary_Plan/Literature/literature.json','configs/research_system.json','configs/deployment.json',
           'configs/storage.json','configs/onboarding.json','configs/stop_policy.json','configs/model_runtime.json',
           'registry/artifacts.json','registry/naming.json','results/summaries/interpretability.json',
           'configs/literature.json','Summary_Plan/Interpretability/director.json']
    paths += [str(p.relative_to(root)) for p in contained(root,'Summary_Plan/Reproduction').glob('*/reproduction.json')]
    paths += [str(p.relative_to(root)) for p in contained(root,'Summary_Plan/Feedback').glob('*.json')]
    tracked={}
    # One bounded hop from declared evidence refs, never recursive traversal of data directories.
    refs=set()
    def visit(obj):
        if isinstance(obj,dict):
            for key,value in obj.items():
                if key.endswith(('_ref','_refs')):
                    candidates=value if isinstance(value,list) else [value]
                    for ref in candidates:
                        if isinstance(ref,str) and '://' not in ref and not ref.startswith(('/', 'artifact:')):
                            rel=ref.split('#')[0]
                            if Path(rel).suffix.lower() in ('.json','.md','.txt','.csv','.tsv','.yaml','.yml'):
                                refs.add(rel)
                visit(value)
        elif isinstance(obj,list):
            for value in obj:visit(value)
    for name in sorted(paths):
        path=contained(root,name)
        if path.is_file():
            raw=_read_small(path)
            tracked[name]=dict(size_bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            try:visit(json.loads(raw))
            except (ValueError,UnicodeError):pass
    total=0
    for index,name in enumerate(sorted(refs-set(tracked))):
        if _derived(name):
            tracked[name]={'state':'unchecked','reason':'generated report; reference primary evidence'};continue
        if index>=200:
            tracked[name]={'state':'unchecked','reason':'bounded local-source inspection limit'};continue
        try:p=contained(root,name)
        except ValueError:
            tracked[name]={'state':'unchecked','reason':'outside project or unsupported reference'};continue
        if not p.is_file():tracked[name]={'state':'missing_local_reference'};continue
        size=p.stat().st_size
        if size>MAX_INPUT_BYTES or total+size>16*1024*1024:
            tracked[name]={'state':'unchecked','reason':'bounded local-source inspection limit','size_bytes':size};continue
        tracked[name]=signature(p,size);total+=size
    return tracked


def input_warnings(records):
    return [f"Local evidence source {name}: {record['state']} ({record.get('reason','verify or correct its locator')})"
            for name,record in records.items() if 'state' in record]


def begin(root,project_id,generated_at):
    path=contained(root,MANIFEST)
    prior={}
    if path.exists():
        prior=read_record(path)
        if (not isinstance(prior,dict) or prior.get('owner')!='auto-research-loop'
                or prior.get('project_id')!=project_id or type(prior.get('revision')) is not int):
            raise ValueError('Unowned or mismatched report manifest; map or rename explicitly')
    for name in CATALOGS:
        p=contained(root,name)
        if p.exists():
            if not p.is_file():raise ValueError('Expected a catalog file: '+name)
            with p.open('rb') as stream:
                if stream.read(len(OWNER))!=OWNER.encode():
                    raise ValueError('Preserve hand-written catalog: '+name)
    revision=prior.get('revision',0)+1
    return dict(schema_version=1,owner='auto-research-loop',project_id=project_id,revision=revision,
                state='writing',generated_at=generated_at,inputs=inputs(root),outputs={})


def finish(root,manifest,outputs):
    if inputs(root)!=manifest['inputs']:raise ValueError('Source files changed during render; repeat from one stable source revision')
    actual={}
    for name in sorted(set(outputs)):
        expected=outputs[name] if isinstance(outputs,dict) else None
        actual[name]=signature(contained(root,name),expected['size_bytes'] if expected else None)
        if expected is not None and expected!=actual[name]:
            raise ValueError('Report output changed during publication: '+name)
    manifest['outputs']=actual
    manifest['state']='complete'
    return manifest


def inspect(root,project_id):
    path=contained(root,MANIFEST)
    if not path.exists():return dict(errors=[],warnings=['No publication receipt: legacy/unrendered project'],state='unrecorded')
    m=read_record(path);errors=[];warnings=[]
    if not isinstance(m,dict) or m.get('owner')!='auto-research-loop' or m.get('project_id')!=project_id:
        return dict(errors=['report manifest identity mismatch'],warnings=[],state='invalid')
    if not isinstance(m.get('outputs'),dict) or not m['outputs']:
        errors.append('report output list empty or invalid')
    if m.get('state')!='complete':errors.append('report publication incomplete; outputs may mix revisions')
    for name,sig in (m['outputs'].items() if isinstance(m.get('outputs'),dict) else []):
        if not (_derived(name) or name=='htmls/index.html' or
                (name.startswith('htmls/research_system/') and Path(name).suffix in ('.html','.js'))):
            errors.append('unexpected report output: '+name);continue
        p=contained(root,name)
        if (not isinstance(sig,dict) or not p.is_file() or p.stat().st_size!=sig.get('size_bytes')
                or signature(p,sig['size_bytes'])!=sig):errors.append('missing/changed report output: '+name)
    current=inputs(root)
    warnings.extend(input_warnings(current))
    if current!=m.get('inputs'):warnings.append('Sources changed since report publication; rerender before treating reports as current')
    return dict(errors=errors,warnings=warnings,state=m.get('state'),revision=m.get('revision'))


def cell(value):
    return str(value if value is not None else '未知').replace('|','\\|').replace('\n',' ')


def table(headers,rows,limit=200):
    selected=rows[:limit]
    text='| '+' | '.join(headers)+' |\n| '+' | '.join(['---']*len(headers))+' |\n'
    text+=''.join('| '+' | '.join(cell(v) for v in row)+' |\n' for row in selected)
    if not rows:text+='\n尚未登记。\n'
    if len(rows)>limit:text+=f'\n共 {len(rows)} 项，此目录仅列前 {limit} 项；完整记录见对应权威JSON。\n'
    return text


def catalogs(data,artifacts,revision,policy=None):
    s=data['summary'];runs=s.get('runs',[]);issues=data['issues'];plans=data['plan']
    intro=OWNER+f"\n\n项目：{s['project_id']}；报告修订：{revision}；事实采样：{s.get('source_time') or '未知'}。\n\n"
    intro+='此目录由render生成；事实、解释和计划分别保存，大产物只列引用。\n\n'
    if s.get('is_example'):intro+='**虚构示例，非研究结果。**\n\n'
    result_rows=[[r['id'],r.get('status'),r.get('protocol_id'),r.get('endpoint'),', '.join(r.get('evidence_refs',[]))] for r in runs]
    result=intro+'# 结果与实验索引\n\n[当前结果解读](CURRENT.md) · [结构化摘要](../summary.json) · [产物目录](../../results/CATALOG.md)\n\n'+table(['run','状态','协议','终点','原始来源'],result_rows)
    problem=intro+'# 问题索引\n\n[问题记录](issues.json) · [当前分析](CURRENT.md) · [下一步](../Next/CATALOG.md)\n\n'+table(['问题','状态','优先级','关联实验','解决条件'],[[i['id'],i.get('status'),i.get('priority'),', '.join(i.get('run_ids',[])),i.get('resolution_criterion')] for i in issues])
    plan=intro+'# 规划索引\n\n[计划记录](plan.json) · [完整计划](PLAN.md) · [问题目录](../Problems/CATALOG.md)\n\n'+table(['计划','状态','动作','问题','依赖','决策依据'],[[p['id'],p.get('status'),p.get('action'),', '.join(p.get('issue_ids',[])),', '.join(p.get('dependencies',[])),p.get('decision_ref')] for p in plans])
    root=intro+'# 科研工作目录\n\n'+table(['类别','入口','权威或用途'],[
        ['续接','[CURRENT](CURRENT.md)','人工维护，指向唯一账本与下一条允许行动'],
        ['总总结','[PROJECT_CONCLUSIONS](PROJECT_CONCLUSIONS.md)','当前正向、反证、未知及下一步'],
        ['方法','[Methods](Methods/CURRENT.md)','方法及配置解读'],
        ['实验与结果','[Results](Results/CATALOG.md)','run、状态、终点与来源'],
        ['问题','[Problems](Problems/CATALOG.md)','观察、竞争解释与解决条件'],
        ['规划','[Next](Next/CATALOG.md)','提议、采纳、执行、完成、拒绝分别列示'],
        ['诊断','[Interpretability](Interpretability/CURRENT.md)','失败模式与探针摘要'],
        ['文献','[Literature](Literature/CURRENT.md)','检索、证据与采用'],
        ['反馈','[Feedback](Feedback/INBOX.md)','用户原意见与真实审阅'],
        ['历史','[History](History/CATALOG.md)','保存历史决策与版本快照的约定'],
        ['产物','[results](../results/CATALOG.md)','只索引，不触发下载']])
    history=intro+'# 历史与决策目录\n\n- [决策记录](../DECISIONS.md)：按实际决定追加，不由render伪造。\n- [反馈当前摘要](../Feedback/CURRENT.md)：旧意见位于Feedback/History。\n- 当前summary/issues/plan会随认识变化；重大阶段可显式运行archive-summary按人工修订编号保存有界小快照并登记来源。\n- archive-summary只复制指定摘要/问题/计划/结论/续接/决策文件，不自动复制历史数据、权重、完整预测、图集或全部报告；没有快照不得声称历史已归档。\n'
    artifact_rows=[]
    for a in artifacts.get('artifacts',[]):
        source={'root':a.get('root'),'path':a.get('path'),'availability':a.get('availability')}
        root_kind=(policy or {}).get('roots',{}).get(a.get('root'),{}).get('kind')
        copy=a.get('local_copy')
        local_status='本地权威源' if root_kind=='local' else (str(copy) if copy else '未登记本地副本')
        artifact_rows.append([a.get('id'),a.get('run_id'),a.get('kind'),str(source),a.get('access_status','unknown'),a.get('size_bytes'),local_status])
    art=intro+'# 结果产物目录\n\n[权威产物清单](../registry/artifacts.json) · [存储策略](../configs/storage.json) · [结果解读](../Summary_Plan/Results/CATALOG.md)\n\n远端存在、本地未下载、访问不可用、缺失是不同状态；清单内容不证明真实可达。\n\n'+table(['产物','run','类型','权威位置','访问状态','字节数','本地状态'],artifact_rows)
    return dict(zip(CATALOGS,[root,result,problem,plan,history,art]))


def archive_summary(root,project_id,snapshot_id,apply=False,limits=None):
    """Explicit bounded local snapshot; no artifact downloads or implicit history copying."""
    import re
    import tempfile
    import shutil
    if not isinstance(snapshot_id,str) or not re.fullmatch(r'[a-z0-9_]{1,64}',snapshot_id):
        raise ValueError('snapshot_id must be a short lowercase identifier')
    limits=limits or {}
    per_file=limits.get('max_file_bytes',2*1024*1024);total_cap=limits.get('max_total_bytes',8*1024*1024)
    if any(type(v) is not int or v<=0 for v in (per_file,total_cap)):raise ValueError('history limits must be positive byte counts')
    check=inspect(root,project_id)
    if check['errors'] or check.get('warnings'):raise ValueError('Render a current complete report before archiving summary')
    publication=read_record(contained(root,MANIFEST))
    if (publication.get('revision')!=check['revision'] or publication.get('project_id')!=project_id
            or publication.get('state')!='complete'):
        raise ValueError('Publication changed before archiving summary')
    mapping={'summary.json':'Summary_Plan/summary.json','issues.json':'Summary_Plan/Problems/issues.json',
             'plan.json':'Summary_Plan/Next/plan.json','conclusions.md':'Summary_Plan/PROJECT_CONCLUSIONS.md',
             'continuation.md':'Summary_Plan/CURRENT.md','decisions.md':'Summary_Plan/DECISIONS.md'}
    selected={};total=0
    for name,source in mapping.items():
        p=contained(root,source)
        if not p.is_file():raise ValueError('Missing snapshot source: '+source)
        size=p.stat().st_size
        if size>per_file:raise ValueError('Summary snapshot file exceeds configured limit: '+source)
        total+=size
        if total>total_cap:raise ValueError('Summary snapshot exceeds total limit')
        sig=signature(p,size)
        if name not in ('continuation.md','decisions.md'):
            group='outputs' if name=='conclusions.md' else 'inputs'
            if publication[group].get(source)!=sig:
                raise ValueError('Snapshot source changed since publication: '+source)
        selected[name]=dict(source=source,**sig)
    dest=contained(root,'Summary_Plan/History/'+snapshot_id)
    record=dict(schema_version=1,project_id=project_id,snapshot_id=snapshot_id,
                report_revision=check['revision'],files=selected,total_bytes=total)
    if dest.exists():
        receipt=contained(root,str((dest/'snapshot.json').relative_to(root)))
        if not receipt.is_file() or read_record(receipt)!=record:
            raise ValueError('Snapshot identifier already contains different content')
        for name,entry in selected.items():
            p=contained(root,str((dest/name).relative_to(root)))
            if not p.is_file() or signature(p,entry['size_bytes'])!={k:entry[k] for k in ['size_bytes','sha256']}:
                raise ValueError('Existing snapshot content changed')
        return dict(status='already_archived',snapshot_id=snapshot_id,total_bytes=total)
    if not apply:return dict(status='preview',snapshot_id=snapshot_id,total_bytes=total,files=selected)
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.summary_',dir=dest.parent))
    try:
        for name,entry in selected.items():
            raw=_read_small(contained(root,entry['source']),entry['size_bytes'])
            if hashlib.sha256(raw).hexdigest()!=entry['sha256']:raise ValueError('Summary changed while archiving')
            (temp/name).write_bytes(raw)
        (temp/'snapshot.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
        if dest.exists():raise ValueError('Snapshot destination appeared; reconcile before retry')
        temp.rename(dest)
    finally:
        if temp.exists():shutil.rmtree(temp)
    return dict(status='archived',snapshot_id=snapshot_id,total_bytes=total,path=str(dest))


def history_index(root,project_id=None):
    rows=[]
    if project_id is None:
        project_id=read_record(contained(root,'Summary_Plan/summary.json'))['project_id']
    for p in sorted(contained(root,'Summary_Plan/History').glob('*/snapshot.json')):
        try:
            record=json.loads(_read_small(contained(root,p.relative_to(root)),131072))
            if not isinstance(record,dict) or record.get('project_id')!=project_id or record.get('snapshot_id')!=p.parent.name:
                raise ValueError('Snapshot identity does not match the project and directory')
            rows.append([record['snapshot_id'],record['report_revision'],record['total_bytes'],f'[{p.parent.name}]({p.parent.name}/snapshot.json)'])
        except (ValueError,KeyError,OSError):rows.append([p.parent.name,'待核对','未知','快照回执无法读取'])
    return '\n## 实际已登记的小快照\n\n'+table(['快照','报告修订','字节数','清单'],rows)
