#!/usr/bin/env python3
"""Research intake, evidence reports, and explicit project-controller bridge, Python 3.10+."""
import argparse
import json
import math
import os
import secrets
from functools import wraps
from pathlib import Path
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
import interpretability
import xai_director
import xai_review
import feedback
import reproduction
import literature
import deployment
import storage
import report_store
import onboarding
import campaign
import model_runtime
import fcntl
import assurance
import role_flow
import replan
import evidence_review

SKILL = Path(__file__).resolve().parents[1]
VERSION = (SKILL / 'VERSION').read_text().strip()

def stamp():
    return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n'

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.writing_'+secrets.token_hex(12))
    stream = tmp.open('x',encoding='utf-8')
    try:
        with stream:
            stream.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def serialized(operation):
    """Serialize local publishers and inbox revisions without a second project ledger."""
    @wraps(operation)
    def locked(root,*args,**kwargs):
        fd = os.open(root,os.O_RDONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX)
            return operation(root,*args,**kwargs)
        finally:
            os.close(fd)
    return locked


def small_record(value):
    text = dump(value)
    if len(text.encode('utf-8'))>report_store.MAX_INPUT_BYTES:
        raise ValueError('Metadata record exceeds the local read limit. Keep large evidence in place and use references.')
    return text

def initial(project_id, example):
    summary = dict(schema_version=1, skill_version=VERSION, project_id=project_id,
                   is_example=example, source_time=None, generated_at=stamp(), scope='待按当前项目确定数据协议、种子、终点与评价单位',
                   metric_definitions=[dict(key='score', label='主指标（请配置）', unit='fraction', direction='maximize')],
                   methods=[], experiment_summary=[], result_summary=[], conclusions=[], runs=[], source_refs=[])
    issues = []; plan = []
    if example:
        summary.update(source_time=stamp(), scope='虚构协议 demo_dev；主种子7；固定20轮；所有数值仅用于界面演示',
                       metric_definitions=[dict(key='score', label='演示主评分', unit='fraction', direction='maximize'),
                                           dict(key='latency', label='推理时延', unit='seconds', direction='minimize')],
                       methods=['冻结共享底座，比较新增分支与容量匹配对照；本例没有真实训练。'],
                       experiment_summary=['3项完整模拟记录，1项未完成记录；演示问题与方案关联。'],
                       result_summary=['方法改善主评分但速度变慢；负对照更高，机制尚未获支持。'],
                       source_refs=['results/summaries/demo_source.json'])
        for rid, role, score, latency, width in [('r001','baseline',.80,.020,0),('r002','method',.81,.026,16),('r003','control',.82,.025,16)]:
            summary['runs'].append(dict(id=rid, method={'baseline':'原生模型','method':'语义分支','control':'随机对照'}[role],role=role,status='finished',endpoint_verified=True,
                protocol_id='demo_dev',seed=7,endpoint='last_ep20',metrics=dict(score=score,latency=latency),config=dict(width=width,lr=.001,epochs=20),
                baseline_id=None if role=='baseline' else 'r001',evidence_refs=['results/summaries/demo_source.json']))
        summary['runs'].append(dict(id='r004',method='加宽候选',role='method',status='running',endpoint_verified=False,protocol_id='demo_dev',seed=7,endpoint='last_ep20',metrics=dict(score=None,latency=None),config=dict(width=32,lr=.001,epochs=20),baseline_id='r001',evidence_refs=[]))
        summary['conclusions']=[dict(id='clm001',status='supported',text='模拟方法主评分提升1个百分点，但时延增加；不能称全面优于基线。',scope='仅演示完整终点对照',evidence_refs=['results/summaries/demo_source.json'],issue_ids=['iss001']),
            dict(id='clm002',status='negative',text='随机对照得分更高，当前模拟证据未支持收益来自语义机制。',scope='仅此示例配置',evidence_refs=['results/summaries/demo_source.json'],issue_ids=['iss001']),
            dict(id='clm003',status='uncertain',text='加宽候选尚未完成；跨域和跨种子效果未知。',scope='尚未确认',evidence_refs=[],issue_ids=['iss002'])]
        issues=[dict(id='iss001',title='方法为何不如匹配随机对照？',status='investigating',priority='high',observation='模拟 r002=81%，r003=82%。',evidence_refs=['results/summaries/demo_source.json'],alternative_causes=['概念质量不足','响应尺度不匹配','容量收益主导'],focus_next=['响应分布与尺度','相同预算的概念干预'],resolution_criterion='至少区分一项竞争解释，并决定保留、修改或停止。',run_ids=['r002','r003'],owner='analyst'),
            dict(id='iss002',title='提升能否迁移到独立协议？',status='open',priority='medium',observation='当前仅示例开发协议。',evidence_refs=[],alternative_causes=[],focus_next=['先冻结候选再做确认'],resolution_criterion='获得预登记独立确认回执。',run_ids=['r004'],owner='planner')]
        plan=[dict(id='pln001',issue_ids=['iss001'],action='先检查尺度，再设计同预算概念干预；不直接扩大搜索。',hypothesis='分支响应尺度影响收益',prediction='尺度匹配后若差距缩小则支持尺度解释',control='相同父权重、容量、训练预算的随机对照',falsification='尺度匹配后差距不缩小',acceptance='完成诊断并更新iss001，不仅报告最高分',cost='待实际项目预算确认',dependencies=[],status='proposed',decision_ref=None)]
    return summary, issues, plan

def init(root, project_id, apply, example):
    old = report_store.contained(root,'Summary_Plan/summary.json')
    if report_store.contained(root,onboarding.CONFIG).exists():
        onboarding.load(root,project_id)
    if old.exists():
        existing = report_store.read_record(old)
        if existing.get('project_id') != project_id or bool(existing.get('is_example')) != example:
            raise ValueError('Existing project identity/example mode differs; do not mix real and example data')
    summary, issues, plan = initial(project_id, example)
    profile = dict(schema_version=1, project_id=project_id, adopted_skill_version=VERSION, local_root=str(root), remote_root=None,
                   runtime=None, controller_state=None, local_code_root=str(root/'code'), local_results_root=str(root/'results'), local_html_root=str(root/'htmls'), remote_code_root=None, data_root=None, weights_root=None, runs_root=None,
                   primary_seed=None, fixed_endpoint=None, metric_definition=None, authorization_refs=[],
                   resources=dict(gpus=[],gpu_hours=None,deadline=None,model_calls=None),
                   agents=dict(top=1,middle=1,bottom=1,auditor=1,router=1,models={},max_parallel=None,literature_config='configs/literature.json'),
                   report_interval_minutes=120, naming=dict(separator='_',timestamp='yyMMddHHmm',timezone='Asia/Shanghai',versions='manual'),
                   mode='documentation_only', local_overrides={})
    files = {'RESEARCH_ENTRY.md':f'# 科研项目入口\n\n项目：{project_id}；采用skill：auto-research-loop {VERSION}。\n\n在本项目对话中调用 $auto-research-loop。若宿主未发现技能，读取安装目录下的 auto-research-loop/SKILL.md。\n\n先读 configs/research_system.json、Summary_Plan/CURRENT.md、PROJECT_CONCLUSIONS.md 和 Problems/Next。论文复现记录在 Summary_Plan/Reproduction；已有账本与主站继续沿用。数据/权重/ckpt按项目配置存储，不自动放入本地。\n',
             'configs/research_system.json':dump(profile),
             'configs/onboarding.json':dump(onboarding.load(root,project_id)),
             'configs/stop_policy.json':dump(campaign.default_policy()),
             'configs/model_runtime.json':dump(model_runtime.initial_policy()),
             'PROJECT_MAP.md':'# 项目理解与执行映射\n\n状态：待实际阅读项目填写；此文件存在不代表接入完成。\n\n记录每项的源码/配置/账本来源：研究任务与目标；数据与划分；模型与父权重；训练/评估入口；指标定义；设备与环境；唯一controller与权威账本；既有实验与失败模式；允许范围；最小验证命令；未知项与下一步。\n',
             'configs/literature.json':dump(literature.policy()),
             'configs/deployment.json':dump(deployment.initial(project_id)),
             'configs/storage.json':dump(storage.initial_policy(project_id,root)),
             'registry/artifacts.json':dump(storage.empty_catalog(project_id)),
             'registry/naming.json':dump(dict(schema_version=1,project_id=project_id,separator='_',timestamp='yyMMddHHmm',timezone='Asia/Shanghai',timestamp_optional=True,
                 abbreviations=dict(exp='research campaign',r='one immutable execution specification',att='retry attempt',c='source code version',cfg='expanded configuration version',prot='evaluation protocol',ds='dataset/split version',hyp='hypothesis',iss='issue',clm='claim',pln='plan',art='artifact',dia='diagnostic analysis',pat='failure pattern',feat='feature',con='concept',pred='prediction',prev='preview'),
                 filename_examples=['exp003/r023/att002/','cfg007.json','r023_cfg007_2611301730'],legacy_aliases={},note='Mapping template; preserve existing names, never infer full configuration from a filename.')),
             'Summary_Plan/Literature/literature.json':dump(literature.empty(project_id)),
             'results/summaries/interpretability.json':dump(interpretability.empty()),
             'Summary_Plan/summary.json':dump(summary),'Summary_Plan/Problems/issues.json':dump(issues),'Summary_Plan/Next/plan.json':dump(plan),
             'Summary_Plan/INDEX.md':'# Summary_Plan\n\n先读 PROJECT_CONCLUSIONS.md，再读 Problems/CURRENT.md、Next/PLAN.md，续接读 CURRENT.md。完整分类目录见 [CATALOG.md](CATALOG.md)（render生成）。\n\nsummary.json、Problems/issues.json、Next/plan.json 为本参考实现的摘要编辑入口。Methods/Experiments/Results和结论等MD由render生成。真实运行与成本仍以原始账本为准。\n',
             'Summary_Plan/CURRENT.md':'# 续接入口\n\n尚未接入真实执行。请填写：权威账本、最后可信采样、在途任务、采用版本、预算来源、未完成角色、下一条允许行动。额度中断前持续提交小断点 ops/records/model_runtime/checkpoint.json；记录模型状态/共享额度池、冻结输入、调用意图、待分析结果。用户说“继续”后自动先对账再恢复本项目所有未完成任务。不要在这里复制一个可独立派发的预算账本。\n',
             'Summary_Plan/DECISIONS.md':'# 决策记录\n\n按时间追加：证据修订、问题、备选行动、实际决定、理由、成本、授权依据和关联run。\n',
             'Summary_Plan/Feedback/INBOX.md':'# 用户反馈收件\n\n网页导出的文件需实际导入后才算已提交；记录feedback ID、问题/run ID、内容、状态、处理理由和关联决策。没有导入服务时不要显示已写入。\n'}
    if example:
        files['results/summaries/demo_source.json']=dump(dict(is_example=True,statement='虚构界面测试夹具；没有任何实际训练或GPU结果。'))
    for rel, body in files.items():
        p=report_store.contained(root,rel)
        if p.exists():
            print('KEEP',rel)
        elif apply:
            write(p,body); print('CREATE',rel)
        else: print('WOULD_CREATE',rel)
    if apply:
        for name in ['code','ops','registry','docs','tests','results/analyses','results/figures','results/htmls']:
            report_store.contained(root,name).mkdir(parents=True,exist_ok=True)

def metadata(root,ref,default=None):
    path=report_store.contained(root,ref)
    if default is not None and not path.exists():
        return default
    return report_store.read_record(path)


def deployment_config(root, project_id):
    config=metadata(root,'configs/deployment.json',deployment.initial(project_id))
    profile=metadata(root,'configs/research_system.json',{})
    if profile and profile.get('project_id')!=project_id:
        raise ValueError('Project profile identity mismatch')
    return deployment.merge(config,profile.get('local_overrides',{}).get('deployment',{}))


def storage_config(root, project_id):
    policy=metadata(root,'configs/storage.json',storage.initial_policy(project_id,root))
    catalog=metadata(root,'registry/artifacts.json',storage.empty_catalog(project_id))
    return policy,catalog


def load(root):
    summary=metadata(root,'Summary_Plan/summary.json')
    project=summary['project_id']
    return dict(summary=summary,deployment=deployment_config(root,project),
                issues=metadata(root,'Summary_Plan/Problems/issues.json'),
                plan=metadata(root,'Summary_Plan/Next/plan.json'),
                interpretability=metadata(root,'results/summaries/interpretability.json',interpretability.empty()),
                xai_director=xai_director.view(xai_director.read_state(root,project)),
                feedback=feedback.collect(root,project),reproductions=reproduction.collect(root,project),
                literature=literature.load(root,project))

def validate(data):
    s=data['summary']; issues=data['issues']; plans=data['plan']; errors=[]
    if s.get('schema_version')!=1: errors.append('Unsupported summary schema')
    if 'deployment' in data:errors.extend(deployment.inspect(data['deployment'],s['project_id'])['errors'])
    collections={'run':s.get('runs',[]),'issue':issues,'plan':plans,'claim':s.get('conclusions',[]),'hypothesis':s.get('hypotheses',[])}
    ids={}
    for name, rows in collections.items():
        if (not isinstance(rows,list) or
                any(not isinstance(r,dict) or not isinstance(r.get('id'),str) or not r['id'].strip() for r in rows)):
            return [name+': expected records with nonempty text IDs']
        names=[r.get('id') for r in rows];ids[name]=set(names)
        if None in names or len(names)!=len(set(names)):errors.append(name+': missing/duplicate id')
        for row in rows:
            refs=row.get('evidence_refs',[])
            if not isinstance(refs,list) or any(not isinstance(ref,str) or not ref.strip() for ref in refs):
                errors.append('invalid evidence references '+row['id'])
    for hypothesis in s.get('hypotheses',[]):
        if not hypothesis.get('statement') or not hypothesis.get('scope'):errors.append('hypothesis needs statement/scope')
        if hypothesis.get('status') not in ['proposed','supported','refuted','uncertain']:errors.append('invalid hypothesis status')
        if hypothesis.get('status') in ['supported','refuted'] and not hypothesis.get('evidence_refs'):errors.append('hypothesis needs evidence')
    linked=s.get('runs',[])+s.get('conclusions',[])+plans
    diagnostics=data.get('interpretability',interpretability.empty())
    diagnostic_errors=interpretability.validate(diagnostics,ids['run'],ids['issue'])
    errors.extend(diagnostic_errors)
    if not diagnostic_errors:
        errors.extend(xai_review.check_identity(diagnostics,s))
        for analysis in diagnostics.get('analyses',[]):
            errors.extend(xai_review.check_extra(analysis))
            linked+=analysis.get('failure_patterns',[])
    for row in linked:
        refs=row.get('hypothesis_ids',[])
        if not isinstance(refs,list) or any(not isinstance(x,str) for x in refs) or not set(refs)<=ids['hypothesis']:errors.append('unknown hypothesis reference')
    metrics=s.get('metric_definitions',[])
    if not metrics:errors.append('metric_definitions required')
    if not isinstance(metrics,list) or any(not isinstance(m,dict) or not isinstance(m.get('key'),str)
                                           or not m['key'].strip() for m in metrics):
        return errors+['expected metric definitions with nonempty keys']
    if len({m.get('key') for m in metrics})!=len(metrics):errors.append('duplicate metric key')
    for m in metrics:
        keys=m.get('comparison_keys')
        if keys is not None and (not isinstance(keys,list) or any(not isinstance(k,str) or not k for k in keys)):errors.append('invalid comparison_keys')
        if m.get('unit') not in ['fraction','seconds','mib','number'] or m.get('direction') not in ['maximize','minimize']:errors.append('invalid metric unit/direction')
    lineage=[]
    for run in s.get('runs',[]):
        scope=run.get('comparison_scope')
        if scope is not None and (not isinstance(scope,dict) or any(not isinstance(k,str) or type(v) not in (str,int,float,bool) or isinstance(v,float) and not math.isfinite(v) for k,v in scope.items())):errors.append('invalid comparison_scope '+run['id'])
        baseline=run.get('baseline_id')
        if baseline is not None:
            if not isinstance(baseline,str) or baseline not in ids['run']:
                errors.append('missing baseline '+run['id'])
            else:
                lineage.append(dict(id=run['id'],dependencies=[baseline]))
        for m in metrics:
            val=run.get('metrics',{}).get(m['key'])
            if val is not None and (type(val) not in [int,float] or not math.isfinite(val) or (m['unit']=='fraction' and not 0<=val<=1)):errors.append('invalid metric '+run['id']+'/'+m['key'])
        if run.get('status')=='finished' and run.get('endpoint_verified') is True:
            if any(run.get(k) is None or (isinstance(run[k],str) and not run[k].strip())
                   for k in ['protocol_id','seed','endpoint']):errors.append('missing comparison scope '+run['id'])
            if not run.get('evidence_refs'):errors.append('missing completed-run evidence '+run['id'])
    cycle=feedback.cycle_path(lineage)
    if cycle:errors.append('baseline cycle: '+' -> '.join(cycle))
    for issue in issues:
        if not set(issue.get('run_ids',[]))<=ids['run']:errors.append('issue missing run '+issue['id'])
    for c in s.get('conclusions',[]):
        if c.get('status') not in ['supported','negative','uncertain']:errors.append('invalid claim status')
        if c.get('status') in ['supported','negative'] and not c.get('evidence_refs'):errors.append('missing claim evidence '+c['id'])
        if not set(c.get('issue_ids',[]))<=ids['issue']:errors.append('claim missing issue '+c['id'])
    for p in plans:
        if not set(p.get('issue_ids',[]))<=ids['issue']:errors.append('plan missing issue '+p['id'])
        missing_dependencies=set(p.get('dependencies',[]))-ids['plan']
        if missing_dependencies:errors.append('plan missing dependency '+p['id']+': '+', '.join(sorted(missing_dependencies))+'; dependencies must reference plan IDs, not run IDs')
        if p.get('status') in ['accepted','running','done'] and not p.get('decision_ref'):errors.append('accepted plan lacks decision reference '+p['id'])
    cycle=feedback.cycle_path(plans)
    if cycle:errors.append('plan dependency cycle: '+' -> '.join(cycle))
    for paper in data.get('reproductions',[]):errors.extend(reproduction.inspect(paper,s)['errors'])
    lit_ids={q['id'] for q in data.get('literature',{}).get('requests',[]) if isinstance(q,dict) and 'id' in q}
    for plan in plans:
        if not isinstance(plan.get('literature_refs',[]),list) or not set(plan.get('literature_refs',[]))<=lit_ids:errors.append('plan references unknown literature request')
    errors.extend(literature.validate(data.get('literature',literature.empty(s['project_id'])),s,issues,plans)['errors'])
    return errors

@serialized
def import_analysis(root,path,apply,project_id=None):
    """Append one diagnosis under the existing report lock. No launch or report rewrite."""
    data=load(root)
    summary=data['summary']
    if project_id and summary['project_id']!=project_id:
        raise ValueError('Project identity mismatch')
    a=report_store.read_record(path)
    if not isinstance(a,dict) or not isinstance(a.get('id'),str) or not a['id'].strip():
        raise ValueError('Expected a single analysis with a nonempty ID')
    original=data['interpretability']
    if (not isinstance(original,dict) or not isinstance(original.get('analyses',[]),list)
            or any(not isinstance(item,dict) for item in original.get('analyses',[]))):
        raise ValueError('Invalid diagnostic manifest. Check the existing analyses before importing.')
    previous=next((x for x in original.get('analyses',[]) if x.get('id')==a['id']),None)
    if previous is not None and xai_director.digest(previous)!=xai_director.digest(a):
        raise ValueError('Analysis ID already exists with different evidence. Use a new ID.')
    updated=dict(original,analyses=original.get('analyses',[])+([] if previous else [a]))
    if not previous:
        updated['status']='completed' if all(x.get('status')=='completed' for x in updated['analyses']) else 'partial'
        # Import time is not measurement time. Keep unknown time visible on a mixed snapshot.
        updated['source_time']=a.get('source_time') if not original.get('analyses') or (
            original.get('source_time')==a.get('source_time')) else None
    errors=validate(dict(data,interpretability=updated))
    if errors:
        raise ValueError('; '.join(errors))
    check=xai_review.check_import(root,a,summary)
    body=small_record(updated)
    ref=xai_director.DIAGNOSTICS
    if apply and not previous:
        if (metadata(root,ref,interpretability.empty())!=original or
                metadata(root,'Summary_Plan/summary.json')!=summary):
            raise ValueError('Inputs changed during import. Refresh the project before retrying.')
        write(report_store.contained(root,ref),body)
    return dict(status='already_recorded' if previous else 'imported' if apply else 'preview',
                project_id=summary['project_id'],analysis_id=a['id'],evidence_check=check,
                review=xai_review.triage(a),manifest_ref=ref,execution_started=False)


@serialized
def render(root,quiet=False):
    before=report_store.inputs(root)
    data=load(root);errors=validate(data)
    if errors:raise ValueError('; '.join(errors))
    s=data['summary'];generated=stamp()
    policy,catalog=storage_config(root,s['project_id'])
    storage_report=storage.inspect(policy,catalog,s['project_id'],{r['id'] for r in s.get('runs',[])},root)
    if storage_report['errors']:raise ValueError('; '.join(storage_report['errors']))
    publication=report_store.begin(root,s['project_id'],generated)
    if before!=publication['inputs']:
        raise ValueError('Source files changed while loading the report. Retry from a stable snapshot.')
    write(root/report_store.MANIFEST,small_record(publication))
    data['report_revision']=publication['revision']
    data['source_warnings']=report_store.input_warnings(publication['inputs'])
    outputs={}
    def emit(path,body):
        relative=str(path.relative_to(root));report_store.contained(root,relative)
        outputs[relative]=report_store.body_signature(body)
        write(path,body)

    note=f"来源采样：{s.get('source_time') or '未知'}；生成：{generated}；skill {VERSION}；报告修订 {publication['revision']}。\n\n范围：{s.get('scope','未知')}。\n"
    if s.get('is_example'):note='**虚构示例，非研究结果。**\n\n'+note
    for folder,key in [('Methods','methods'),('Experiments','experiment_summary'),('Results','result_summary')]:
        body='\n'.join('- '+str(x) for x in s.get(key,[])) or '尚未填写；不代表已完成。'
        emit(root/f'Summary_Plan/{folder}/CURRENT.md',f'# {folder}\n\n'+note+'\n'+body+'\n')
    conclusions=[]
    for c in s.get('conclusions',[]):
        label={'supported':'支持','negative':'负结果/反证','uncertain':'未证实'}[c['status']]
        refs='、'.join(c.get('evidence_refs',[])) or '证据缺失'
        conclusions.append(f"- **{label} · {c['id']}**：{c['text']} 范围：{c.get('scope','未注明')}。来源：{refs}。")
    body='\n'.join(conclusions) or '尚无可核验结论；这不等于研究成功或失败。'
    active_plans=[p for p in data['plan'] if p.get('status') not in ('cancelled','done','rejected')]
    next_lines='\n'.join('- '+p['id']+'：'+p['action'] for p in active_plans[:3]) or '待形成有证据的下一步。'
    emit(root/'Summary_Plan/PROJECT_CONCLUSIONS.md','# 项目当前结论\n\n'+note+'\n'+body+'\n\n## 下一步重点\n\n'+next_lines+'\n')
    parts=[]
    for i in data['issues']:
        parts.append(f"## {i['id']} · {i['title']}\n\n状态：{i['status']}；优先级：{i['priority']}；负责人：{i.get('owner','待定')}。\n\n观测：{i.get('observation','未知')}\n\n竞争解释：{'；'.join(i.get('alternative_causes',[])) or '待补'}\n\n未来重点：{'；'.join(i.get('focus_next',[])) or '待补'}\n\n解决条件：{i.get('resolution_criterion','待定')}\n\n实验：{', '.join(i.get('run_ids',[])) or '无'}；来源：{', '.join(i.get('evidence_refs',[])) or '缺失'}\n")
    emit(root/'Summary_Plan/Problems/CURRENT.md','# 当前问题与未来关注\n\n'+note+'\n'+'\n'.join(parts or ['尚未登记问题，不等于没有问题。']))
    parts=[]
    for p in data['plan']:
        parts.append(f"## {p['id']} · {p['action']}\n\n关联：{', '.join(p['issue_ids'])}；状态：{p['status']}\n\n假设：{p.get('hypothesis')}\n\n预测：{p.get('prediction')}\n\n对照：{p.get('control')}\n\n否定条件：{p.get('falsification')}\n\n验收：{p.get('acceptance')}\n\n文献依据：{', '.join(p.get('literature_refs',[])) or '未关联'}；知识取舍：{p.get('knowledge_rationale') or '未登记'}\n\n成本：{p.get('cost')}；决策依据：{p.get('decision_ref') or '尚无，仍为草案'}\n")
        if p.get('adaptive_review'):
            update=p['adaptive_review']
            parts.append(f"阶段 {update['stage']} · 第 {update['revision']} 次评审 · {update['action']}。依据 {update['reason']}。证据 {update['evidence']}。\n")
    emit(root/'Summary_Plan/Next/PLAN.md','# 下一步计划\n\n'+note+'\n'+'\n'.join(parts or ['尚未制定下一步。']))
    for paper in data['reproductions']:
        result=reproduction.inspect(paper,s)
        emit(root/f"Summary_Plan/Reproduction/{paper['paper_id']}/REPORT.md",('**虚构示例，非研究复现。**\n\n' if s.get('is_example') else '')+reproduction.describe(paper,result))
    data['reproduction_reports']=[dict(paper_id=paper['paper_id'],title=paper['paper'].get('title') or paper['paper']['locator'],mode=paper['mode'],status=paper['status'],next_action=paper.get('next_action'),**reproduction.inspect(paper,s)) for paper in data['reproductions']]
    data['literature_report']=literature.validate(data['literature'],s,data['issues'],data['plan'])
    emit(root/'Summary_Plan/Literature/CURRENT.md',literature.describe(data['literature'],data['literature_report'],bool(s.get('is_example'))))
    data['xai_triage']=[xai_review.triage(a) for a in data['interpretability']['analyses']]
    data['rendered_at']=generated
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
    template=(SKILL/'assets/dashboard.html').read_text()
    for view,name in [('overview','index'),('experiments','experiments'),('interpretability','interpretability'),('reproduction','reproduction'),('literature','literature')]:
        emit(root/f'htmls/research_system/{name}.html',template.replace('__VIEW__',view).replace('__PAYLOAD__',payload))
    emit(root/'htmls/research_system/onboarding.html',onboarding.render_page(onboarding.load(root,s['project_id'])))
    emit(root/'htmls/research_system/planning.js', (SKILL/'assets/planning.js').read_text())
    emit(root/'htmls/research_system/interpretability.js',(SKILL/'assets/xai_panel.js').read_text()+'\n'+(SKILL/'assets/interpretability.js').read_text())
    emit(root/'Summary_Plan/Interpretability/CURRENT.md',interpretability.describe(data['interpretability'])+xai_director.describe(data['xai_director']))
    emit(root/'Summary_Plan/Feedback/CURRENT.md',feedback.describe(data['feedback'],s.get('source_time')))
    emit(root/'htmls/research_system/feedback.js',(SKILL/'assets/feedback.js').read_text())
    emit(root/'htmls/research_system/reproduction.js',(SKILL/'assets/reproduction.js').read_text())
    emit(root/'htmls/research_system/literature.js',(SKILL/'assets/literature.js').read_text())
    entry=root/'htmls/index.html'
    if not entry.exists():
        emit(entry,'<!doctype html><meta charset="utf-8"><title>科研项目</title><a href="research_system/index.html">打开项目主站</a>')
    emit(root/'results/summaries/research_system.json',dump(data))
    for name,body in report_store.catalogs(data,catalog,publication['revision'],policy).items():
        if name=='Summary_Plan/History/CATALOG.md':body+=report_store.history_index(root,s['project_id'])
        emit(root/name,body)
    write(root/report_store.MANIFEST,small_record(report_store.finish(root,publication,outputs)))
    if not quiet:print('RENDERED',root/'htmls/research_system/index.html')

def note_feedback(inbox,line):
    with inbox.open('a',encoding='utf-8') as stream:
        if stream.tell()==0:
            stream.write('# 用户反馈收件\n')
        stream.write(line)


@serialized
def receive(root, path):
    incoming=report_store.read_record(path)
    context=load(root)
    current=context['summary']
    feedback.validate_draft(incoming,current['project_id'])
    ident=incoming['draft_id'];rev=incoming['revision']
    dest=report_store.contained(root,f'Summary_Plan/Feedback/{ident}.json')
    inbox=report_store.contained(root,'Summary_Plan/Feedback/INBOX.md')
    retired={p['id'] for p in context['plan'] if p.get('status')=='cancelled'}
    if any(p.get('selected',True) and (p['id'] in retired or retired.intersection(p.get('dependencies',[])))
           for p in incoming['items']):
        raise ValueError('Retired plan selected. Refresh before submitting a draft.')
    if dest.exists():
        previous=report_store.read_record(dest)
        if previous['draft']==incoming:
            print('ALREADY_RECEIVED',dest);return
        if rev<=previous['draft']['revision']:raise ValueError('Stale or conflicting draft revision')
        archive_feedback(root,previous)
    write(dest,small_record(dict(status='received',received_at=stamp(),stale_source=incoming.get('source_time')!=current.get('source_time'),draft=incoming,execution_started=False)))
    line=f"\n- {stamp()}：{ident} rev{rev}，received，待审阅；[{ident}.json]({ident}.json)。没有登记或派发实验。\n"
    note_feedback(inbox,line)
    print('RECEIVED_NOT_EXECUTED',dest)

def archive_feedback(root,record):
    d=record['draft'];r=record.get('response',{})
    path=report_store.contained(root,f"Summary_Plan/Feedback/History/{d['draft_id']}_d{d['revision']:03}_r{r.get('revision',0):03}.json")
    if path.exists():
        if report_store.read_record(path)!=record:raise ValueError('Conflicting feedback history; reconcile before replacing')
    else:write(path,small_record(record))

@serialized
def respond(root,path):
    response=report_store.read_record(path)
    if not isinstance(response,dict):raise ValueError('Response must be an object')
    ident=response.get('draft_id')
    if not feedback.valid_id(ident):raise ValueError('Invalid draft id')
    dest=report_store.contained(root,f'Summary_Plan/Feedback/{ident}.json')
    inbox=report_store.contained(root,'Summary_Plan/Feedback/INBOX.md')
    record=report_store.read_record(dest);summary=load(root)['summary']
    feedback.validate_response(response,record,summary)
    old=record.get('response')
    pending=feedback.pending_ids(dict(record,response=response),summary.get('source_time'))
    if old==response:
        print('ALREADY_PARTIALLY_REVIEWED' if pending else 'ALREADY_REVIEWED',dest,*pending)
        return
    if old and response['revision']<=old['revision']:raise ValueError('Stale or conflicting response revision')
    updated=dict(record,status='received' if pending else 'reviewed',response=response,
                 reviewed_at=stamp(),execution_started=False)
    body=small_record(updated)
    archive_feedback(root,record)
    write(dest,body)
    state='待审候选 '+', '.join(pending) if pending else 'reviewed'
    line=f"\n- {stamp()}：{ident}，{state}。建议已记录，未登记或派发。\n"
    note_feedback(inbox,line)
    print('PARTIALLY_REVIEWED_NOT_EXECUTED' if pending else 'REVIEWED_NOT_EXECUTED',dest,*pending)

def paper_init(root,project_id,paper_id,paper,mode,apply):
    if not feedback.valid_id(paper_id) or mode not in reproduction.MODES or not isinstance(paper,str) or not paper.strip():raise ValueError('Valid --paper-id, --paper and --reproduction-mode required')
    existing=report_store.contained(root,'Summary_Plan/summary.json')
    previous=report_store.read_record(existing) if existing.exists() else None
    project_id=project_id or (previous['project_id'] if previous else root.name)
    if previous and project_id!=previous['project_id']:raise ValueError('Existing project identity differs')
    target=report_store.contained(root,f'Summary_Plan/Reproduction/{paper_id}/reproduction.json')
    manifest=reproduction.initial(project_id,paper_id,paper,mode)
    if target.exists():
        old=report_store.read_record(target)
        if old.get('project_id')!=project_id or old.get('paper',{}).get('locator')!=paper or old.get('mode')!=mode:raise ValueError('Paper ID already belongs to another paper/mode; use another ID')
    init(root,project_id,apply,bool(previous and previous.get('is_example')))
    if target.exists():print('KEEP',target)
    elif apply:write(target,small_record(manifest));print('CREATED_PAPER_PLAN',target)
    else:print('WOULD_CREATE_PAPER_PLAN',target)
    plan=report_store.contained(root,f'Summary_Plan/Reproduction/{paper_id}/PLAN.md')
    if apply and not plan.exists():
        write(plan,f"# {paper_id} 复现行动计划\n\n论文：{paper}\n\n模式：{mode}\n\n1. 核读正文与补充材料，登记目标表/图、原数值及来源。\n2. 核对官方代码/权重、数据划分、预处理、全部训练与评价配置；不明项不猜测为作者设定。\n3. 读取现有项目环境、远端目录与授权，生成精确CLI并记录为command_refs。\n4. 最小真实冒烟与速度/显存测量；再执行对应模式的完整任务。\n5. 实测登记到现有summary/原始账本；复算指标并逐目标比较。\n6. 差异回到Problems/Next；复现与后续创新实验分别记录。\n\n执行前核实资源与运行入口；此文件不启动下载或训练。\n")
    if apply:render(root)

@serialized
def _register(root,project_id,ident,question,issue_ids,plan_ids,run_ids,apply,snapshot_id,context):
    if not feedback.valid_id(ident) or not isinstance(question,str) or not question.strip():raise ValueError('Valid --request-id and --question required')
    previous=load(root) if (root/'Summary_Plan/summary.json').exists() else None
    project_id=project_id or (previous['summary']['project_id'] if previous else root.name)
    if previous and project_id!=previous['summary']['project_id']:raise ValueError('Existing project identity differs')
    summary,issues,plans=initial(project_id,False) if previous is None else (previous['summary'],previous['issues'],previous['plan'])
    doc=previous['literature'] if previous else literature.empty(project_id)
    record=literature.request(ident,question,summary.get('source_time'),issue_ids,plan_ids,run_ids)
    if snapshot_id:record['trigger']='evidence_review'
    if context:record['local_question']=context
    old=next((x for x in doc['requests'] if x['id']==ident),None)
    if old:
        if any(old.get(k)!=record.get(k) for k in ('question','issue_ids','plan_ids','run_ids','local_question')):raise ValueError('Request ID already used for different question/context')
    else:
        if snapshot_id:
            bindings=literature.xai_role(root)
            if not previous or not bindings['literature_enabled'] or snapshot_id!=evidence_review.basis(
                    previous,onboarding.load(root),bindings):
                raise ValueError('Stale literature proposal or disabled role. Repeat flow-next.')
        doc['requests'].append(record)
    check=literature.validate(doc,summary,issues,plans)
    if check['errors']:raise ValueError('; '.join(check['errors']))
    if not old:
        if previous:
            errors=validate(previous)
            if errors:raise ValueError('; '.join(errors))
        body=small_record(doc)
        init(root,project_id,apply,bool(summary.get('is_example')))
        if apply:write(report_store.contained(root,'Summary_Plan/Literature/literature.json'),body)

def literature_request(root,project_id,ident,question,issue_ids,plan_ids,run_ids,apply,snapshot_id=None,context_digest=None):
    context=None
    if context_digest:
        context=sys.stdin.read(4097)
        if not snapshot_id or not context.strip() or len(context)>4096 or evidence_review.digest(context)!=context_digest:
            raise ValueError('Missing or changed local question')
    if apply and not snapshot_id:
        root.mkdir(parents=True,exist_ok=True)
    if root.is_dir():
        _register(root,project_id,ident,question,issue_ids,plan_ids,run_ids,apply,snapshot_id,context)
    elif not apply:
        _register.__wrapped__(root,project_id,ident,question,issue_ids,plan_ids,run_ids,apply,snapshot_id,context)
    else:raise ValueError('Project directory does not exist')
    if apply:
        render(root)
        print('LITERATURE_REQUEST_RECORDED_NOT_SEARCHED',ident)
    else:print('WOULD_RECORD_LITERATURE_REQUEST',ident)

def model_policy(root):
    path=report_store.contained(root,'configs/model_runtime.json')
    policy=onboarding.read_json(path) if path.is_file() else model_runtime.initial_policy()
    errors=model_runtime.validate_policy(policy)
    if errors:raise ValueError('; '.join(errors))
    return policy


def save_checkpoint(root,snapshot,apply=False):
    config=onboarding.load(root)
    if not isinstance(snapshot,dict) or snapshot.get('project_id')!=config['project_id']:raise ValueError('Checkpoint project identity mismatch')
    expected_ledger=config.get('execution',{}).get('controller_state_ref')
    if expected_ledger and snapshot.get('controller_state_ref')!=expected_ledger:raise ValueError('Checkpoint must reference the canonical controller ledger')
    if len(dump(snapshot).encode())>1024*1024:raise ValueError('Checkpoint exceeds 1 MiB; keep references to large results')
    errors=model_runtime.validate_snapshot(snapshot)
    if errors:raise ValueError('; '.join(errors))
    if type(snapshot.get('revision')) is not int or snapshot['revision']<1:raise ValueError('Checkpoint revision must be a positive integer')
    target=report_store.contained(root,'ops/records/model_runtime/checkpoint.json')
    def check():
        if target.is_symlink():raise ValueError('Checkpoint must not be a symlink')
        current=onboarding.read_json(target) if target.exists() else None
        if current is not None and current.get('project_id')!=config['project_id']:raise ValueError('Existing checkpoint project identity mismatch')
        if current==snapshot:return False
        expected=current['revision']+1 if current else 1
        if snapshot['revision']!=expected:raise ValueError('Checkpoint revision conflict; reload current checkpoint before writing')
        return True
    if not apply:
        check();return dict(status='preview',path=str(target),execution_started=False)
    target.parent.mkdir(parents=True,exist_ok=True)
    lock=report_store.contained(root,'ops/records/model_runtime/checkpoint.lock')
    if lock.is_symlink():raise ValueError('Checkpoint lock must not be a symlink')
    with lock.open('a+') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        changed=check()
        if changed:campaign._write(target,snapshot)
    return dict(status='saved' if changed else 'already_saved',path=str(target),revision=snapshot['revision'],execution_started=False)


@serialized
def replan_project(root,state_path=None,changes_path=None,snapshot_id=None,apply=False,skip_xai=False,project_id=None,campaign_id=None):
    """One local writer. A pending marker is resolved by the actual plan digest after interruption."""
    def snapshot():
        state=onboarding.read_json(state_path) if state_path else None
        amendments=onboarding.read_json(changes_path) if changes_path else {}
        data=load(root)
        project=data['summary']['project_id']
        if project_id and project!=project_id:
            raise ValueError('Project identity mismatch')
        errors=validate(data)
        if errors: raise ValueError('; '.join(errors))
        result,output=replan.evaluate(root,data,state,amendments,skip_xai,campaign_id)
        if output is not None:
            # Even a direct replan must resolve the same new question as flow-next.
            _,review=evidence_packet(root,data,state,None,skip_xai)
            result['evidence_review']=review
            if review['literature']['status'] in ('propose','resolve_existing'):
                result.update(hold='resolve_flow_first',flow_decision='review_pending',changes=[])
                result.pop('snapshot_id',None)
                output=None
        return data,result,output
    data,report,output=snapshot()
    if output is None:
        if apply and snapshot_id and report['due']:
            raise ValueError('Review held. Resolve existing gates before retrying.')
        return report
    plans,mark=output
    errors=validate(dict(data,plan=plans))
    if errors: raise ValueError('; '.join(errors))
    body=small_record(plans)
    plan_path=report_store.contained(root,replan.PLAN)
    meta_path=report_store.contained(root,replan.MARK)
    if plan_path.is_symlink() or meta_path.is_symlink():
        raise ValueError('Review paths must be ordinary project files')
    before=report_store.read_record(meta_path) if meta_path.exists() else None
    if before and 'pending' in before:
        before=replan.marker(root,report['project_id'])
        if not before['revision']:before=None
    transition=dict(pending=True,before=before,after=mark,previous=replan.digest(data['plan']),
                    proposed=replan.digest(plans))
    log=small_record(transition)
    final=small_record(mark)
    if not apply:return report
    if not snapshot_id or report['snapshot_id']!=snapshot_id or snapshot()[1].get('snapshot_id')!=snapshot_id:
        raise ValueError('Stale review. Preview with current evidence and ledger first.')
    if plans!=data['plan']:
        write(meta_path,log)
        write(plan_path,body)
    write(meta_path,final)
    return dict(report,applied=True,revision=mark['revision'],refresh_reports=plans!=data['plan'])


def evidence_packet(root,data,usage,question,skip_xai):
    bindings=literature.xai_role(root)
    usage=usage or {}
    stage,_,runs,*_=replan.signal(root,data['summary'],data['interpretability'],usage,
                                 data['literature'],skip_xai or not bindings['enabled'],data['issues'])
    stage.update(review_after_handoff=stage['due'],next_action='review_after_handoff' if stage['due'] else stage['trigger'])
    settings=metadata(root,'configs/research_system.json',{}).get('local_overrides',{})
    defaults=settings.get('evidence_review',{})
    overrides=usage.get('evidence_review',{})
    if not isinstance(defaults,dict) or not isinstance(overrides,dict):
        raise ValueError('Expected evidence_review settings')
    packet=evidence_review.agenda(data,onboarding.load(root),bindings,stage,runs,usage,
                                  question,skip_xai,{**defaults,**overrides})
    lit=packet['literature']
    if lit['status']=='propose':
        args=['literature-request','--project-root',str(root.resolve()),'--project-id='+data['summary']['project_id'],
              '--request-id',lit['request_id'],'--question',lit['question'],'--snapshot-id',lit['snapshot_id']]
        args.extend('--issue-id='+i for i in lit['issue_ids'])
        args.extend('--run-id='+r for r in lit['run_ids'])
        if lit.get('local_question_digest'):
            args.extend(['--context-digest',lit['local_question_digest']])
            lit['stdin_from']='original_question'
        lit['preview_argv']=args
    return stage,packet


def enrich_flow(root,report,usage=None,question=None,skip_xai=False):
    # Never mint new reviews while the campaign, monitor or an earlier task owns the next move.
    if (report['event'] not in ('intake','results','resume','feedback','plan')
            or report['decision'] not in ('review_due','review_pending','continue_current_plan')
            or report['assurance']['independent_review_required']
            or any(a['kind']=='wait' or a.get('task_id') for a in report['actions'])):
        return
    report['stage_review'],packet=evidence_packet(root,load(root),usage,question,skip_xai)
    report['evidence_review']=packet
    for a in report['actions']:
        if a['kind']=='delegate' and a['role']=='xai_director':
            # Advisory only. This does not change the underlying frozen evidence or issue a call.
            focus=packet['xai']
            a['delegation']['message']+='\n方法建议仅供审查，须核实实际输入和权限。'+json.dumps(
                {k:focus[k] for k in ('signals','selected','first_step','uncovered','pending_checks')},
                ensure_ascii=False)
    lit=packet['literature']
    if lit['status']=='propose':
        action=role_flow.step('check','search_router','register_evidence_question',
                              request_id=lit['request_id'],command='literature-request',
                              refresh_flow_after_write=True)
        if packet['priority_order'][0]=='literature':
            report['actions'].insert(0,action)
        else:
            report['actions'].append(action)
        if report['decision']=='continue_current_plan':
            report['actions']=[a for a in report['actions'] if a['reason'] not in
                               ('advance_existing_plan','advance_reviewed_plan')]
            report['decision']='review_pending'
    if lit['status']=='resolve_existing' and packet['priority_order'][0]=='xai':
        report['actions'].sort(key=lambda a: a['role'] in ('search_router','evidence_synthesizer'))


def main():
    if sys.argv[1:2]==['xai-lab']:
        import xai_lab
        return xai_lab.main(sys.argv[2:])
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['replan','xai-lab','xai-import','flow-next','assurance-check','xai-brief','xai-record','xai-handoff','init','doctor','render','receive','respond','paper-init','paper-check','literature-request','literature-check','adapter-check','storage-check','transfer-plan','archive-summary','onboard','onboard-wizard','onboarding-check','onboarding-page','campaign','stop-check','model-check','resume-check','checkpoint-save']);p.add_argument('--project-root',type=Path,required=True);p.add_argument('--project-id');p.add_argument('--artifact-id',action='append',default=[]);p.add_argument('--snapshot-id');p.add_argument('--apply',action='store_true');p.add_argument('--example',action='store_true');p.add_argument('--draft',type=Path);p.add_argument('--response',type=Path);p.add_argument('--question');p.add_argument('--request-id',default='lit001');p.add_argument('--issue-id',action='append',default=[]);p.add_argument('--plan-id',action='append',default=[]);p.add_argument('--run-id',action='append',default=[]);p.add_argument('--paper');p.add_argument('--paper-id',default='pap001');p.add_argument('--reproduction-mode',choices=reproduction.MODES,default='train_reproduction');p.add_argument('--answers',type=Path);p.add_argument('--state',type=Path);p.add_argument('--campaign-action',choices=campaign.ACTIONS);p.add_argument('--campaign-id');p.add_argument('--timeout',type=float,default=30);p.add_argument('--review',type=Path);p.add_argument('--review-id');p.add_argument('--recipient')
    p.add_argument('--changes',type=Path,help='Evidence-backed stage proposals for replan')
    p.add_argument('--analysis',type=Path,help='One project-bound JSON diagnosis for xai-import')
    p.add_argument('--context-digest')
    p.add_argument('--event', choices=role_flow.EVENTS, default='results')
    p.add_argument('--skip-xai', action='store_true', help='Skip the XAI role for this event only')
    p.add_argument('--previous', type=Path, help='Previous assurance packet')
    p.add_argument('--actor', help='Actor whose work is under review')
    a=p.parse_args();root=a.project_root.expanduser().resolve()
    if a.command=='replan':
        print(dump(replan_project(root,a.state,a.changes,a.snapshot_id,a.apply,a.skip_xai,a.project_id,a.campaign_id)))
    elif a.command=='flow-next':
        usage=onboarding.read_json(a.state) if a.state else None
        report=role_flow.plan(root,event=a.event,question=a.question,campaign_id=a.campaign_id,
                              usage=usage,skip_xai=a.skip_xai,
                              previous=onboarding.read_json(a.previous) if a.previous else None,actor=a.actor,
                              review=onboarding.read_json(a.review) if a.review else None)
        if a.project_id and report['project_id']!=a.project_id:raise ValueError('Project identity mismatch')
        enrich_flow(root,report,usage,a.question,a.skip_xai)
        print(dump(report))
    elif a.command=='assurance-check':
        report=assurance.inspect(root,previous=onboarding.read_json(a.state) if a.state else None,
                                 campaign_id=a.campaign_id,actor=a.actor)
        if a.project_id and report['project_id']!=a.project_id:raise ValueError('Project identity mismatch')
        if a.review:report=assurance.verify_review(root,report,onboarding.read_json(a.review))
        print(dump(report))
    elif a.command=='init':
        known=onboarding.load(root,a.project_id)['project_id'] if report_store.contained(root,onboarding.CONFIG).is_file() else None
        init(root,a.project_id or known or 'research_project',a.apply,a.example)
    elif a.command=='xai-import':
        if a.analysis is None:raise ValueError('--analysis required')
        print(dump(import_analysis(root,a.analysis,a.apply,a.project_id)))
    elif a.command=='xai-brief':
        print(dump(xai_director.brief(root,a.question)))
    elif a.command=='xai-record':
        if not a.review:raise ValueError('--review required')
        print(dump(xai_director.record(root,onboarding.read_json(a.review),a.apply)))
    elif a.command=='xai-handoff':
        if not a.review_id:raise ValueError('--review-id required')
        print(dump(xai_director.handoff(root,a.review_id,a.recipient)))
    elif a.command in ('onboard','onboard-wizard'):
        if a.command=='onboard':
            if a.answers is None:raise ValueError('--answers required')
            answers=onboarding.read_json(a.answers)
        else:answers=onboarding.wizard(onboarding.load(root,a.project_id))
        if a.project_id and answers.get('project_id')!=a.project_id:raise ValueError('Intake project mismatch')
        report=onboarding.receive(root,answers,a.apply)
        if a.apply and not report['check']['errors']:
            report['next_flow']=dict(command='flow-next',event='intake')
        print(dump(report));return int(bool(report['check']['errors']))
    elif a.command=='onboarding-check':
        report=onboarding.inspect(onboarding.load(root,a.project_id),root);print(dump(report))
        return int(bool(report['errors'] or report['missing']))
    elif a.command=='onboarding-page':
        doc=onboarding.load(root,a.project_id)
        path=report_store.contained(root,'htmls/research_system/onboarding.html')
        if a.apply:
            if (root/report_store.MANIFEST).exists():render(root,quiet=True)
            else:write(path,onboarding.render_page(doc))
        print(dump(dict(status='written' if a.apply else 'preview',path=str(path),execution_started=False)))
    elif a.command in ('model-check','resume-check','checkpoint-save'):
        config=onboarding.load(root,a.project_id)
        path=a.state or report_store.contained(root,'ops/records/model_runtime/checkpoint.json')
        if not path.is_file():
            print(dump(dict(decision='blocked',reasons=['checkpoint_missing_read_existing_ledger'],execution_started=False)));return 1
        snapshot=onboarding.read_json(path)
        if not isinstance(snapshot,dict) or snapshot.get('project_id')!=config['project_id']:raise ValueError('Model snapshot project identity mismatch')
        expected_ledger=config.get('execution',{}).get('controller_state_ref')
        if expected_ledger and snapshot.get('controller_state_ref')!=expected_ledger:raise ValueError('Model snapshot must reference canonical controller ledger')
        if a.command=='checkpoint-save':report=save_checkpoint(root,snapshot,a.apply)
        else:
            policy=model_policy(root)
            report=(model_runtime.evaluate if a.command=='model-check' else model_runtime.plan_resume)(policy,snapshot)
            report['execution_started']=False
            report['requires_authoritative_budget_check']=True
            if a.command=='resume-check':report['next_flow']=dict(command='flow-next',event='resume')
        print(dump(report));return int(report.get('decision')=='blocked')
    elif a.command in ('campaign','stop-check'):
        if a.command=='campaign' and a.campaign_action in ('status','reconcile','stop_dispatch'):
            # campaign.run checks the stored identity and frozen adapter under the bridge lock.
            config={'project_id':role_flow.control_identity(root,a.project_id)}
            policy=None
        else:
            config=onboarding.load(root,a.project_id)
            policy_path=report_store.contained(root,'configs/stop_policy.json')
            policy=onboarding.read_json(policy_path) if policy_path.is_file() else campaign.default_policy()
            policy={**policy,'model_runtime':model_policy(root)}
        if a.command=='campaign':
            if not a.campaign_action or not a.campaign_id:raise ValueError('--campaign-action and --campaign-id required')
            report=campaign.run(root,a.campaign_action,a.campaign_id,config,policy,a.timeout)
            print(dump(report));return int(bool(report.get('error')))
        if a.state is None:raise ValueError('--state required (authoritative usage/evidence snapshot)')
        policy={**policy,'resources':config['resources']}
        state=onboarding.read_json(a.state)
        if not isinstance(state,dict) or state.get('project_id')!=config['project_id']:raise ValueError('Usage snapshot project identity mismatch')
        report=campaign.evaluate_stop(policy,state)
        if report['decision'] in ('continue','confirm'):
            snapshot=state.get('model_runtime') or {}
            ledger=config['execution'].get('controller_state_ref')
            cid=a.campaign_id or state.get('campaign_id') or snapshot.get('campaign_id')
            if ledger and (state.get('controller_state_ref',ledger)!=ledger or
                           snapshot.get('controller_state_ref',ledger)!=ledger):
                report=role_flow.gate('blocked','usage_snapshot_ledger_mismatch')
            elif config['execution']['mode']=='controller':
                _,hold=role_flow.campaign_gate(root,config,cid,[state,snapshot])
                if hold or not cid:
                    report=hold or role_flow.gate('blocked','campaign_identity_required')
        if 'invalid_model_snapshot' in report.get('reasons',[]) and state.get('model_runtime') is None:
            report['missing']=['state.model_runtime']
            report['next_action']='Embed the current model snapshot from this ledger in --state. See references/model_recovery.md.'
        report['execution_started']=False
        print(dump(report));return int(report['decision']=='blocked')
    elif a.command=='literature-request':literature_request(root,a.project_id,a.request_id,a.question,a.issue_id,a.plan_id,a.run_id,a.apply,a.snapshot_id,a.context_digest)
    elif a.command=='literature-check':
        d=load(root);report=literature.validate(d['literature'],d['summary'],d['issues'],d['plan']);print(dump(report));return int(bool(report['errors']))
    elif a.command=='paper-init':paper_init(root,a.project_id,a.paper_id,a.paper,a.reproduction_mode,a.apply)
    elif a.command=='paper-check':
        d=load(root);papers=[x for x in d['reproductions'] if x['paper_id']==a.paper_id]
        if not papers:raise ValueError('Paper task not found')
        report=reproduction.inspect(papers[0],d['summary']);print(dump(report));return int(not report['protocol_ready'])
    elif a.command=='adapter-check':
        profile=metadata(root,'configs/research_system.json')
        config=deployment_config(root,profile['project_id'])
        report=deployment.inspect(config,profile['project_id']); report['effective_config']=config
        print(dump(report));return int(bool(report['errors']))
    elif a.command=='archive-summary':
        data=load(root);sid=data['summary']['project_id'];policy,_=storage_config(root,sid)
        print(dump(report_store.archive_summary(root,sid,a.snapshot_id,a.apply,policy.get('history'))))
    elif a.command in ('storage-check','transfer-plan'):
        data=load(root);sid=data['summary']['project_id'];runs={r['id'] for r in data['summary'].get('runs',[])}
        policy,catalog=storage_config(root,sid)
        if a.command=='storage-check':report=storage.inspect(policy,catalog,sid,runs,root)
        else:report=storage.plan_transfer(policy,catalog,a.artifact_id,root,project_id=sid,run_ids=runs)
        print(dump(report));return int(bool(report.get('errors') or report.get('blocked')))
    elif a.command=='doctor':
        data=load(root);sid=data['summary']['project_id'];errors=validate(data)
        policy,catalog=storage_config(root,sid)
        st=storage.inspect(policy,catalog,sid,{r['id'] for r in data['summary'].get('runs',[])},root)
        publication=report_store.inspect(root,sid)
        errors+=st['errors']+publication['errors']+onboarding.validate(onboarding.load(root,sid))
        print(dump(dict(ok=not errors,errors=errors,warnings=st.get('warnings',[])+publication.get('warnings',[]),scope='摘要/产物引用与报告修订检查；不联网核验远端或执行下载')));return int(bool(errors))
    elif a.command=='receive':
        if a.draft is None:raise ValueError('--draft required')
        receive(root, a.draft)
    elif a.command=='respond':
        if a.response is None:raise ValueError('--response required')
        respond(root,a.response)
    else:render(root)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as e:print('ERROR:',e,file=sys.stderr);sys.exit(2)
