# 运行入口与自动化边界

`campaign.py` 是已有科研控制器的有界 JSON 接口，不是新的训练调度器，也不会凭空创建后台 LLM。项目可以采用两种执行方式：

- `host_agent`：当前 Agent 在已有授权范围内调用工具，持续完成理解项目、实验、精度/召回与失败模式分析、可解释性分析、复盘和下一轮设计。没有独立持续运行的控制器时，不声称关闭会话后还能自动研究。
- `controller`：项目已有常驻控制器，且经过下面的真实探测后，由入口提交一次稳定的 campaign 意图。控制器承担持续的“结果导入 → 科学复盘 → 新决策/规格 → 登记 → 执行 → 收集”循环。静态实验队列不满足此能力。

首次部署先阅读项目代码、数据划分、评价脚本、现有实验总账和资源约束，确定可自动执行的范围。交互采集后应先补齐适配器与真实小规模探测；服务器地址和目标本身不足以证明可无人值守运行。不得编造适配器、SSH 命令、科研完成状态或授权记录。

项目默认接入独立可解释性工作流。宿主或控制器将接入、结果导入、计划变更、用户问题、复查到期与恢复送入 `flow-next`。根据项目开关和返回的动作读取 `xai-brief`，在宿主子 Agent 或控制器模型运行时实际调用 `xai_director`。独立运行检测的输入和告警回路见[监测协议](assurance.md)。宿主负责把产出的建议交给接收角色、将采纳的设计登记到唯一账本，并在收到结果后恢复该角色。无人值守部署应实际走通一次独立调用、一次收件、一次结果回调及断点续接，并保留各自回执。沿用原有额度、停止规则和数据收集权限。[角色协议](xai_director.md) · [记录接口](xai_records.md)

## 操作入口

以下命令的 `ENTRY` 代表本 skill 的 `scripts/project_system.py`，`PROJECT` 代表本地项目根目录。先通过现有项目配置和会话填充答案，只询问尚缺的信息。

```sh
python3 ENTRY onboard --project-root PROJECT --answers answers.json --apply
python3 ENTRY onboard-wizard --project-root PROJECT --apply
python3 ENTRY onboarding-check --project-root PROJECT
python3 ENTRY campaign --project-root PROJECT --campaign-action probe --campaign-id exp001 --timeout 30
python3 ENTRY campaign --project-root PROJECT --campaign-action start --campaign-id exp001 --timeout 30
python3 ENTRY campaign --project-root PROJECT --campaign-action status --campaign-id exp001
python3 ENTRY campaign --project-root PROJECT --campaign-action reconcile --campaign-id exp001
python3 ENTRY campaign --project-root PROJECT --campaign-action resume --campaign-id exp001
python3 ENTRY campaign --project-root PROJECT --campaign-action stop_dispatch --campaign-id exp001
python3 ENTRY stop-check --project-root PROJECT --state state_snapshot.json
```

`onboarding-check` 仅检查配置完整性，绝不把“填过服务器地址”视为连接成功。`start` 是明确执行动作：读取已经存在的 `authorization_ref`、`scope_ref`、`protocol_ref` 和 `goal.acceptance_ref`，无需每轮重复确认。Agent 必须先读懂这些记录，保证它们来自真实用户指示，不能通过创建一个 `approved=true` 文件自授权限。缺少信息时只阻止依赖它的动作。

`stop_dispatch` 停止该 campaign 的新增派发意图，并在本地锁存；即使远端回执丢失，也不会再执行 `start`。它不杀死训练进程，不等于已取消远端任务。恢复派发需在用户明确恢复范围后使用新的 campaign。日常状态查询、诊断和既有结果收集可以继续。

## 适配器协议

`execution.adapter_argv` 是调用者登记的字符串数组，例如 `["python3", "ops/controller_adapter.py"]`。不通过 shell 拼接执行，不猜测 SSH/Slurm/Kubernetes 的操作。解释器必须指向一个明确的小型本地入口文件；不接受 `python -m` 或内联脚本作为可冻结入口。项目适配器自己对接已批准的远端控制器。

每次动作以 JSON 从 stdin 输入；stdout 必须只返回一个 JSON 对象。stderr 可以有短诊断，不得输出凭据。输入上限 64 KiB，stdout 与 stderr 合计上限 256 KiB，单次等待必须在 0–45 秒内。长任务应返回实际控制器 identity，由该控制器持续运行。超时只清理本地适配器进程，不据此取消远端任务或推断“从未开始”。

公共请求字段：

```json
{
  "schema_version": 1,
  "project_id": "demo",
  "campaign_id": "exp001",
  "action": "probe",
  "request_id": "probe_唯一请求标识",
  "config_revision": 1,
  "protocol_ref": "configs/protocol.json",
  "intent_id": null,
  "identity": null,
  "config": {},
  "stop_policy": {},
  "contract_snapshot": {}
}
```

`config` 是完整 onboarding 快照；`stop_policy.resources` 来自该快照的资源上限。`contract_snapshot` 由入口生成，包含四份授权/范围/协议/验收小文件的 SHA-256，以及适配器入口绝对路径、解释器路径和入口内容摘要。摘要仅用于完整性验证，不进入人类阅读的文件夹命名。依赖包、远端代码和运行环境由探测及项目环境锁文件另行验证；入口摘要不是整个环境的完整性证明。

所有响应必须原样回显 `project_id,campaign_id,action,request_id,config_revision,protocol_ref`。`start/status/reconcile` 返回 `status` 和实际控制器 `identity`；已确认的 identity 不可悄悄切换。允许的状态如下：

| 动作 | 响应状态 |
|---|---|
| start | running / finished |
| status | running / finished / failed / unknown / dispatch_stopped |
| reconcile | 上述状态，或有明确证据的 not_started |
| resume | running / finished；须同identity、新鲜reconcile及稳定resume意图 |
| stop_dispatch | dispatch_stopped |

`status`、`reconcile` 和 `resume` 只跟踪本活动已经登记的启动意图。回执若带有 `intent_id`，必须与原意图一致。运行中查询失败或身份冲突时，保留原身份并标记 unknown，重新对账前不恢复。已经确认 finished 或 failed 的活动不能由后来的 running 回执重开。

`reconcile` 的 `not_started` 还要求 `definitively_not_started:true`，只能用于没有任何已确认 identity 的不确定提交。控制器必须查询其幂等键和作业总账证明从未派发。若此时探测凭据已过期，允许按原配置、合同、策略与适配器重新 probe，成功后重试原启动意图。

## 真实探测与冻结

`probe` 响应必须提供 `verification_ref`（项目内的小型 JSON 文件）以及全部 capabilities：`continuous_loop,stop_policy,budget,reconcile,small_results,adaptive_review,result_import`。verification 文件必须包含：

- 与请求相同的 `project_id,campaign_id,config_revision,protocol_ref,request_id`，和含时区的 `checked_at`。
- 与请求完全相同的 `stop_policy`、`contract_snapshot`、`environment=config.connection`、`controller_state_ref=config.execution.controller_state_ref`。
- `checks` 中的 `connection,environment,smoke,stop_policy,budget,reconcile,small_results,adaptive_review,result_import` 均为真实探测通过的布尔值。
- 2–4 个不同的 `roundtrip_refs`。每个小型 JSON 回执包含对应 project/campaign，以及可读的 `input_result_ref,decision_ref,registered_run_ref,collected_result_ref`。这些证明至少两轮“读结果—变更下一规格—登记—回收”接口走通；不能只写能力声明。

项目适配器应在 tiny/smoke 配额内真实执行上述检查，保留命令、环境版本、退出状态和小结果证据。协议测试可用合成样例，但必须明确其范围，不把测试夹具等同于生产模型、数据或科学结论已经验证。服务端也须核对完整请求和幂等意图。

probe 有效期固定 1 小时，允许最多 60 秒时钟偏差。start 前同时核对当前配置、四份引用内容、适配器入口内容、探测回执和有效期。改变内容或超时需重新 probe。失败的再次 probe 会使此前成功凭据失效。运行开始后，status/reconcile/stop_dispatch 使用原始冻结配置，避免交互修改误操作另一个控制器。若原适配器文件或解释器路径有变，入口拒绝执行变更后的程序。stop_dispatch 仍先在本地锁存，远端停派状态须通过原控制器核实。

## 持久化与恢复

桥接状态保存在 `ops/records/research_entry/<campaign_id>/state.json`；每次调用保存 `receipts/<request_id>.json`。它们只是运输意图和回执，不建立第二套实验总账。`execution.controller_state_ref` 指向项目已有的权威总账；计划、run_spec、预算预留、结果登记及生命周期转换均由同一控制器写入该总账。

start 调用之前，入口先持久化 `start_pending` 和稳定的 `<campaign_id>_start` 幂等意图。丢失响应、输出过大、错误退出或格式不匹配都会记为 `unknown`；重复 start 不再次调用适配器，必须先 reconcile。仅在明确证明从未提交后才能用同一意图重试。文件锁避免同一 campaign 的本地并发提交；多主机总账锁和原子资源预留仍是项目控制器的职责。

大 checkpoint、特征/概念激活张量、原始数据和完整预测明细留在远端。这里只读取有大小上限的小回执/引用；不递归同步，不自动下载大文件。摘要、失败案例索引、图像预览和可重建可视化规格遵守 storage contract，下载由统一配额与 manifest 管理。

## 可执行终止判断

`evaluate_stop(policy,state,now=None)` 和 `stop-check` 执行确定性的判断；控制器必须在**每次派发前**读取权威总账的最新快照并调用，再在同一事务中预留预算，不能只在启动时检查一次。`configs/stop_policy.json` 可提供：

```json
{
  "schema_version": 1,
  "targets": [
    {"metric": "precision", "op": ">=", "value": 0.95},
    {"metric": "recall", "op": ">=", "value": 0.90}
  ],
  "stagnation_rounds": 5
}
```

CLI快照必须含与当前项目一致的 `project_id`，并由权威账本导出；纯函数只判定快照内容，不查询远端或认证其新鲜度。

必须提供的 state 数值：`spent_gpu_hours,reserved_gpu_hours,unknown_gpu_hours,model_calls_used,reserved_model_calls,unknown_model_calls,completed_runs,active_runs,unknown_runs`，以及 `measurement_valid`、`metrics`、下一动作的 `next_cost={gpu_hours,model_calls,runs}`。计数必须为整数，资源必须是有限非负数。预留和不确定用量都计入消耗；未知不能当零。设置 stagnation 时需 `no_improvement_rounds`。纯 CPU 项目可以将 GPU 上限与消耗设为 0。

默认启用模型检查。准备发起动作时，`stop-check --state` 需要在同一份用量 JSON 内嵌 `model_runtime` 对象。把当前账本的模型快照原样放到这个字段，字段表见[中断恢复](model_recovery.md)。`checkpoint-save` 只保存断点，不能替代该字段。控制器项目还要提供与原桥接一致的 `campaign_id`、`identity` 和 `controller_state_ref`。不要用虚构的额度填补缺失的回执。

纯 CPU 表示 GPU 时数可以为零。接入中的 `max_runs`、`model_calls` 上限沿用正整数或未配置，下一步不调用模型时 `next_cost.model_calls` 可以为零。没有接入提供商时，程序仍可做本地核算、报告和只读检查，不能把没有快照推断成有模型可用。`flow-next` 的 `usage` 只估算本轮路由涉及的增量。`model=null` 表示尚无模型观测，`continue` 也不代替执行前的完整 `stop-check`。

按下一步实际新增用量填 `next_cost`。只登记已完成的回执时，三项增量可为零，恰好用完模型调用上限仍可核账。GPU 小时按所报十进制数相加。提供模型断点时，双方共有的项目、活动、控制器身份、账本和恢复断点应一致。断点可以只列部分作业，但 queued 与 running 的合计不能超过 `active_runs`。出现 submitting 或 unknown 先对账。终止的断点不放行新增派发。

| 判断 | 含义 |
|---|---|
| continue | 范围和预算允许下一动作；仍需原子预留 |
| confirm | 候选达到全部目标，且下一确认动作成本已知、余额足够；进入确认阶段 |
| diagnose | 运行归属、用量或测量有效性不确定；先对账/诊断，不能盲目继续 |
| blocked | 必需输入或成本不完整；补齐后再判断 |
| stop / success | 全部目标达标，`scope_verified:true`，且独立确认 `confirmation.status:passed` 和非空 `evidence_refs` |
| stop / not_confirmed | 截止时间、资源上限、预声明停滞阈值或候选耗尽；不代表科学目标已达成 |
| stop / user_stopped | 用户明确停止 |

探索时为 `confirmation_gpu_hours` 保留预算。确认阶段 `stage:"confirm"` 可使用这部分余额。候选达标时 `next_cost` 必须描述接下来的确认动作。预算不够则停止并标记未确认，成本未知则 blocked。单次最高指标、失败日志或 `finished` 作业状态均不能直接成为 success。没有数值 targets 时，`acceptance_verified:true` 表示候选达到验收条件，进入同样的确认判断。取得独立确认证据并核对范围后才可标记成功。证据引用的科学真实性、数据泄漏、统计把握、全体实验综合分析和失败范式分析由 Agent/项目控制器审查，此纯函数不会凭字符串验证科学结论。

`scripts/test_campaign.py` 使用隔离临时目录中的真实本地子进程验证两轮回调、持久化幂等、超时恢复、输入/输出上限、停止锁存、合同冻结和预算终止。它不连接服务器、不训练模型，也不把本地协议测试宣传为生产部署通过。

## 模型额度中断与恢复

模型额度耗尽时暂停依赖模型的工作，保留在途任务和已用/预留/unknown用量。依[额度与恢复](model_recovery.md)预先提交断点；用户说“继续”后自动对账并续接当前项目全部未完成任务。实际模型可用性与GPU作业状态分别核验，不能把恢复指令当预算重置或把断点文件当后台服务。
