"""Paper reproduction manifests and evidence-backed comparisons. Never executes commands."""
from decimal import Decimal
import math
from feedback import valid_id
from report_store import contained, read_record

MODES=('weights_eval','train_reproduction','independent_implementation')
FIELDS=('data_version','split','preprocessing','model','initial_weights','metric_definition','evaluation_code','checkpoint_rule','seed_policy','environment','train_budget','optimizer','learning_rate','batch_size','precision')

def initial(project_id,paper_id,paper,mode):
    return dict(schema_version=1,project_id=project_id,paper_id=paper_id,mode=mode,status='planning',
                paper=dict(locator=paper,title=None,version=None,material='unreviewed',source_refs=[]),
                code=dict(url=None,origin='unknown',release=None,local_path=None,source_ref=None),
                protocol={k:dict(value=None,status='unknown',source_ref=None,note='') for k in FIELDS},
                claims=[],comparisons=[],command_refs=[],deviations=[],next_action='核读论文及补充材料，确认要复现的表/图与对应官方代码。')

def collect(root,project_id=None):
    rows=[]
    for path in sorted(contained(root,'Summary_Plan/Reproduction').glob('*/reproduction.json')):
        item=read_record(contained(root,path.relative_to(root)))
        if project_id is None:project_id=read_record(contained(root,'Summary_Plan/summary.json'))['project_id']
        if not isinstance(item,dict) or item.get('project_id')!=project_id:raise ValueError('Reproduction project mismatch: '+str(path))
        if item.get('paper_id')!=path.parent.name:raise ValueError('Paper ID differs from directory: '+str(path))
        rows.append(item)
    return rows

def number(v):return type(v) in (int,float) and math.isfinite(v)

def text(v):return isinstance(v,str) and bool(v.strip())

def references(values):
    return isinstance(values,list) and bool(values) and all(text(v) for v in values)

def _scope_gaps(scope,metric):
    if not isinstance(scope,dict) or not scope:return ['目标比较条件未展开']
    missing=[]
    for key in (metric or {}).get('comparison_keys') or []:
        if key not in scope:missing.append('论文目标未登记项目要求的条件 '+key)
    for key,value in scope.items():
        if not text(key) or not (number(value) or text(value) or type(value) is bool):
            missing.append('目标比较条件未知 '+str(key))
    return missing

def inspect(p,summary):
    errors=[];gaps=[]
    if p.get('schema_version')!=1 or p.get('project_id')!=summary['project_id'] or not valid_id(p.get('paper_id')):errors.append('论文任务标识/项目不匹配')
    if p.get('mode') not in MODES:errors.append('未知复现模式')
    if p.get('status') not in ('planning','ready','running','evaluated','blocked'):errors.append('未知复现状态')
    paper=p.get('paper',{})
    if not isinstance(paper,dict):return dict(errors=errors+['paper必须为对象'],gaps=gaps,rows=[],protocol_ready=False)
    if not paper.get('locator'):errors.append('缺论文入口')
    if not references(paper.get('source_refs')):gaps.append('缺少已核读材料的来源记录')
    if paper.get('material') not in ('full_text','partial','abstract_only','unreviewed'):errors.append('未知材料核读状态')
    if paper.get('material')!='full_text':gaps.append('尚未核读足以确认方法与实验的全文/补充材料')
    code=p.get('code',{})
    if not isinstance(code,dict):return dict(errors=errors+['code必须为对象'],gaps=gaps,rows=[],protocol_ready=False)
    if code.get('origin') not in ('official','third_party','independent','unknown'):errors.append('未知代码来源类型')
    if code.get('origin')=='unknown' or not text(code.get('source_ref')):gaps.append('代码来源及版本依据尚未确认')
    protocol=p.get('protocol',{})
    if not isinstance(protocol,dict):return dict(errors=errors+['protocol必须为对象'],gaps=gaps,rows=[],protocol_ready=False)
    required=FIELDS if p.get('mode')!='weights_eval' else FIELDS[:10]+('precision',)
    for key in FIELDS:
        record=protocol.get(key,{})
        if not isinstance(record,dict):errors.append('协议字段格式错误 '+key);continue
        status=record.get('status','unknown')
        if status not in ('verified','unknown','assumed','not_applicable'):errors.append('协议状态错误 '+key)
        if status=='verified' and (record.get('value') is None or not text(record.get('source_ref'))):errors.append('已核验字段缺少值或来源 '+key)
        if status=='not_applicable' and not text(record.get('note')):errors.append('不适用字段需说明 '+key)
        if key in required and status not in ('verified','not_applicable'):gaps.append('待核实 '+key)
    claims=p.get('claims',[]);comparisons=p.get('comparisons',[])
    if not isinstance(claims,list) or not isinstance(comparisons,list):return dict(errors=errors+['claims/comparisons必须为列表'],gaps=gaps,rows=[],protocol_ready=False)
    if not claims:gaps.append('尚未登记论文目标表/图和指标')
    protocol_gaps=bool(gaps)
    claim_gaps={}
    by_claim={};by_run={r['id']:r for r in summary.get('runs',[])};definitions={m['key']:m for m in summary.get('metric_definitions',[])}
    for c in claims:
        if not isinstance(c,dict) or not valid_id(c.get('id')) or c['id'] in by_claim:errors.append('目标ID缺失或重复');continue
        by_claim[c['id']]=c
        if not text(c.get('metric_key')):errors.append('目标缺少项目指标映射 '+c['id'])
        if not text(c.get('source_ref')) or not text(c.get('label')):errors.append('论文目标缺少表/图位置或标签 '+c['id'])
        if c.get('unit') not in ('fraction','seconds','mib','number') or c.get('direction') not in ('maximize','minimize'):errors.append('目标单位/方向错误 '+c['id'])
        value=c.get('paper_value');tolerance=c.get('tolerance')
        if not number(value) or c.get('unit')=='fraction' and not 0<=value<=1:errors.append('论文指标值无效/单位未归一 '+c['id'])
        if tolerance is not None and (not number(tolerance) or tolerance<0 or not text(c.get('tolerance_ref'))):errors.append('容差须为非负有限值且有事先登记依据 '+c['id'])
        metric=definitions.get(c['metric_key']) if text(c.get('metric_key')) else None
        missing=_scope_gaps(c.get('expected_scope'),metric)
        if metric is None or any(metric.get(k)!=c.get(k) for k in ('unit','direction')):missing.append('指标定义未匹配')
        claim_gaps[c['id']]=missing
        gaps.extend(msg+' '+c['id'] for msg in missing)
    rows=[]
    for pair in comparisons:
        if not isinstance(pair,dict):errors.append('比较条目必须为对象');continue
        c=by_claim.get(pair.get('claim_id'));r=by_run.get(pair.get('run_id'))
        if c is None or r is None:errors.append('比较引用未知claim/run');continue
        row=dict(claim_id=c['id'],run_id=r['id'],label=c.get('label'),paper_value=c.get('paper_value'),actual_value=None,unit=c.get('unit'),raw_difference=None,delta_points=None,relative_improvement=None,verdict='not_comparable',reasons=[])
        why=row['reasons'];why.extend(claim_gaps[c['id']])
        value=r.get('metrics',{}).get(c['metric_key']) if text(c.get('metric_key')) else None
        if (r.get('status')!='finished' or r.get('endpoint_verified') is not True
                or not references(r.get('evidence_refs')) or any(r.get(k) is None for k in ('protocol_id','seed','endpoint'))):
            why.append('实测尚无完整终点与来源')
        if number(value) and (c.get('unit')!='fraction' or 0<=value<=1):row['actual_value']=value
        else:why.append('实测指标缺失或单位无效')
        if pair.get('assessment')!='matched' or not text(pair.get('assessment_ref')):why.append('协议未证据核实匹配')
        if pair.get('deviations') or p.get('deviations'):why.append('存在协议偏差，应作为近似或调整后结果')
        scope=c.get('expected_scope')
        actual_scope=r.get('comparison_scope')
        if isinstance(scope,dict):
            for key,expected in scope.items():
                actual=actual_scope.get(key) if isinstance(actual_scope,dict) else None
                if expected is None or actual!=expected or isinstance(actual,bool)!=isinstance(expected,bool):
                    why.append('不同或缺失的条件 '+key)
        if protocol_gaps:why.append('复现协议仍有未解决项')
        if not why and not errors:
            raw=value-c['paper_value'];row.update(raw_difference=raw,delta_points=raw*100 if c['unit']=='fraction' else None,relative_improvement=None if c['paper_value']==0 else (raw if c['direction']=='maximize' else -raw)/abs(c['paper_value'])*100,verdict='observed_difference')
            if c.get('tolerance') is not None:
                distance=abs(Decimal(str(value))-Decimal(str(c['paper_value'])))
                row['verdict']='within_declared_tolerance' if distance<=Decimal(str(c['tolerance'])) else 'outside_declared_tolerance'
        rows.append(row)
    return dict(errors=errors,gaps=gaps,rows=rows,protocol_ready=not errors and not gaps)

def fmt(value,unit):
    if value is None:return '未知'
    return f'{100*value:.2f}%' if unit=='fraction' else f'{value:.4g}'

def describe(p,result):
    lines=[f"# {p['paper_id']} 论文复现",'',f"模式：{p['mode']}；任务登记状态：{p['status']}。",'',f"论文入口：{p['paper']['locator']}",'',
           '本表来自已登记事实；协议字段齐全不代表训练已经启动，也不自动证明论文复现成功。','',
           '## 目标与协议','',f"协议完整性：{'字段齐全，仍需核对真实执行与授权' if result['protocol_ready'] else '存在待核实项'}。",'']
    lines += ['- '+e for e in result['errors']+result['gaps']]
    lines += ['','## 论文与实测比较','','| 目标 | Run | 论文 | 实测 | 差值 | 判断/限制 |','|---|---|---|---|---|---|']
    for r in result['rows']:
        diff='不可比' if r['raw_difference'] is None else (f"{r['delta_points']:+.2f} 个百分点" if r['unit']=='fraction' else f"{r['raw_difference']:+.4g}")
        reason='；'.join(r['reasons']) or r['verdict']
        cells=[r['label'],r['run_id'],fmt(r['paper_value'],r['unit']),fmt(r['actual_value'],r['unit']),diff,reason]
        lines.append('| '+' | '.join(str(x).replace('|','\\|').replace('\n',' ') for x in cells)+' |')
    if not result['rows']:lines+=['| 尚无实测 | — | — | — | — | 没有完成复现的证据 |']
    lines+=['','## 下一步','',p.get('next_action') or '根据未解决项确定下一条行动。','','## 执行记录入口','']
    lines+=['- '+str(x) for x in p.get('command_refs',[])] or ['尚未登记实际命令。']
    return '\n'.join(lines)+'\n'
