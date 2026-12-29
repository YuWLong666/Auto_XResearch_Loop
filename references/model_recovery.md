# 模型额度中断与“继续”恢复

用于科研活动中的模型额度耗尽、限流、调用中断，以及用户说“继续 / 继续所有任务 / 接着做 / 恢复”。用户已有科研范围与授权持续有效；恢复所有未完成工作，无需逐个询问是否继续。这里的“所有”限于当前项目、当前研究活动已登记的任务；不扩展到别的项目或恢复已取消、已拒绝的候选。

## 区分三类状态

1. **模型服务**：available、quota_exhausted、rate_limited、auth_error、transient_error、unknown。按实际provider回执分类，不能仅凭HTTP 429就认定没余额；余额/恢复时间不可查询时记unknown，不猜额度何时重置。
2. **实验执行**：queued、running、finished、failed、unknown，依旧由唯一controller账本核验。模型无法回答时，GPU任务可能仍然运行。
3. **结果与角色**：已采集待分析、分析中断、已完成待审计、可复用、输入已变待重算。未回答不能当负结果，部分JSON/文字不能提交成正式决策。

项目的model_calls上限与供应商余额是不同限制。还应按实际接口登记token/费用上限、已用/预留/unknown、结算窗口和共享quota_scope；不能用请求次数推算真实余额。同一账户/项目额度池上的Agent共用预算预留和熔断状态，避免各自重试耗尽剩余额度。一个角色故障不要求重跑已完成的其他角色。

## 在中断之前就保存

突然耗尽时可能连最后一次总结调用都发不出去，所以不要依靠模型在退出前才写CURRENT。由实际controller/宿主工具在每个角色调用前、外部动作前后及结果导入后提交小型断点：

- project/campaign、当前采用版本、唯一账本位置及revision、原授权/协议/deadline/预算引用。
- role/task ID、父依赖、provider/model/quota_scope、冻结输入版本、request/intent ID、已用/预留/待核实用量。
- 已完成输出回执、未完成角色、在途/unknown作业身份、待分析结果、最后可信观测时间及下一条允许动作。

先登记意图和资源预留，再调用外部服务，最后核账提交结果。输出中断先留作partial；只有完整结构、身份和证据通过校验才成为completed。只保存可核验事实、输出和简短理由，不索取隐藏思维链，不保存凭据。断点采用临时文件+原子替换、单写者/锁与revision核对；它是原账本的引用快照，不能独立派发任务或充值预算。

项目可把小快照放在`ops/records/model_runtime/checkpoint.json`，由`Summary_Plan/CURRENT.md`引用。真实角色输出和调用回执留原角色库；大预测/激活/权重仍留执行端。控制器不可用时，依靠最近一个已提交断点恢复；不得承诺skill能在宿主完全停止后自行写文件、监控或唤醒。

## 无额度时如何处理

- **暂停依赖模型的新决策与派发**，标记waiting_model及原因，科研活动未完成。不要用结束研究的stop_dispatch代替可恢复的模型等待；后者是锁存的停止新派发动作。
- 独立于LLM的已验证控制程序继续查询在途任务、保存小结果和用量，按原资源/磁盘边界处理积压。已启动计算默认按既有任务契约继续，不因模型没额度随意杀掉或重跑；如需在安全点停训，必须采用项目预先约定策略。
- 没有独立控制程序时，明确记录“当前无法持续监控，最后采样于…”，恢复后先查询。不要把对话中的承诺当成后台服务。
- 限流/短暂故障采用有上限的退避，尊重实际Retry-After和原deadline；额度耗尽、认证故障不密集重试。回执不确定的请求先对账，保留可能已经发生的费用和外部动作。
- 默认不切换账户、购买额度或扩大预算。已有授权的备用provider/model可在数据访问范围、角色能力、上下文/工具协议和费用都适配后使用，记录新attempt和模型来源；不能把同一模型的自检改标独立审计。
- 提前为结果复盘、必要确认和收尾预留模型调用/token/费用。可复用同冻结输入的完整角色回执，合并例行事件，例行监控不依赖昂贵模型。各项实际阈值在项目部署时确定。

## 用户说“继续”后的执行顺序

1. 读取CURRENT、项目图、原账本、最近完整断点及未完成任务图；沿用原目录、版本、预算与deadline，不重新init。新会话先定位这些文件；只在无法确定项目时询问位置。
2. 重新查询实际controller/GPU任务、模型服务状态、用量与可读结果。旧断点是恢复线索，不是当前可用性证明。若恢复时间已到，先做有界状态核查，不能直接假设额度恢复。
3. 按request/intent/run/attempt对账：已完成的核验复用，运行中的继续跟踪，结束未采集的收件，unknown先查清；禁止因对话中断重复start或submit。
4. 按依赖顺序恢复**所有**未完成角色、结果复盘、失败模式/可解释性分析、优化规划、已授权实验和报告；优先消化积压结果。输入有变的旧角色输出保留历史但不继续作为当前决策依据。

   xai_director 按回执定位该轮已核读的文献、已登记的诊断、结果复盘与待交付建议。复用同一冻结输入的完成记录，重新核对当前策略版及研究计划，然后将新增结果送回专职角色。[角色恢复与交接](xai_director.md)
5. 对账、额度和停止状态明确后，从同一事件入口继续分工，复用已完成的科研审阅和已处理的告警。host_agent模式由当前Agent实际执行下一步；controller模式先reconcile再向同一运行身份发幂等resume意图。`resume-check`只给恢复计划，不能以计划已生成作为恢复完成；要拿到实际动作回执并更新CURRENT。
6. 额度仍不可用时继续允许的独立收集/对账，保留blocked/waiting任务及原因；用户不用重复填写服务器和目标。只问真正阻塞的缺项。原预算/截止已达、授权范围变化或明确终止锁存需按具体边界处理，“继续”不隐含加钱或增加实验上限。

“继续”是对当前未完成工作的续接指令，不是绕过资源上限。明确取消/已拒绝不重新开启；用户明确重启已终止活动时，先核清旧在途任务，再按实际授权登记新campaign，保留旧历史。

## 可执行工具与部署验收

`configs/model_runtime.json`保存可调整策略，`model-check`检查服务状态，`resume-check`读取有界小快照并给恢复动作。两者只判断，不自行连接/提交/充值。`stop-check`在资源规则后检查模型门：wait_model表示等待模型，diagnose表示先核实，不等于研究失败。

生产adapter需验证：共享额度耗尽时不再提交新模型请求；正在跑的实验可对账；模拟模型断流后partial不提交；恢复只补缺失角色；多次“继续”不重复实验；截止到期时保持停止；恢复检查不要求下载大产物。测试可以模拟限额错误，但必须明确没有真正耗尽付费账户或证明生产provider可用。

项目处于 `paused_user` 或 `paused_model` 时，即使提供商已恢复也要核对原断点。普通派发保持暂停。用户明确要求继续后，宿主核实原范围、资源和依赖，在原账本恢复同一活动并刷新快照。控制器按下文的显式恢复入口操作。单独标记 `paused_user` 的角色保留 `hold_role`，只在继续指令覆盖该角色并且原账本记录解除后恢复。终止和取消项不重开。

## 小快照接口

策略初值：观测有效期300秒，暂时性错误最多3次重试建议，退避30至300秒，fallbacks为空。都是项目可调值；等待不会自动发起网络调用。每个备用模型需实际authorization/capability/data_scope/cost引用，列表存在不等于已切换或有额度。

| 快照字段 | 含义 |
|---|---|
| schema_version / project_id / revision | schema=1；现有项目身份；保存时初次1、修改递增1 |
| observed_at / checkpoint_ref / controller_state_ref | 含时区采样时间、小断点位置、唯一权威账本引用 |
| dispatch_state | active / paused_model / paused_user / stopped / finished；继续可续接同范围暂停，不能解除终止 |
| providers | 每项id、quota_scope、state、observed_at、retry_attempts；可选retry_after绝对时间 |
| required_provider_ids | 当前下一动作依赖哪些provider，不能为跳过检查而漏填 |
| role_tasks | id/status/provider_id、input_revision与current_input_revision、dependencies角色ID、job_ids；已提交输出committed/output_ref，未决调用request_id |
| training_jobs | id/status/实际identity、result_ref/collected/reviewed/review_ref；不要混入大结果正文 |

role status支持pending、paused_model、paused_user、running、unknown、partial、completed、cancelled、stopped。job status支持registered、submitting、queued、running、unknown、finished、failed、cancelled、stopped。input_revision是冻结输入身份，必须在输入/协议/代码或应消费结果变化时更新；不能只刷新采样时间来掩盖旧输入。

恢复计划会沿依赖链核对每一层已提交的同版本回执及所需作业结果。上游版本失效或结果还未收齐时，下游即使写着 completed 也先等依赖。配额不足的影响范围按共享池列出，独立额度池的任务沿用自己的状态检查和原资源上限。

```sh
python3 ENTRY checkpoint-save --project-root PROJECT --state snapshot.json
python3 ENTRY checkpoint-save --project-root PROJECT --state snapshot.json --apply
python3 ENTRY model-check --project-root PROJECT
python3 ENTRY resume-check --project-root PROJECT
```

不指定state时后两个命令读取默认checkpoint.json。checkpoint-save仅保存结构已校验的小快照，默认预览；apply原子写入，重复同内容幂等、过期修订/项目/权威账本冲突拒绝；1MiB上限，不能带凭据。快照内容仍须来自真实查询，这些命令不会认证科学结论或provider真实可用性。恢复计划中的动作须依原预算及依赖逐项执行，不能当作第二份派发队列。

## controller的恢复协议

启用model_runtime策略后，probe须声明并验收model_quota_suspend/model_resume能力。verification额外提供model_recovery_ref小JSON，回显project/campaign/config_revision/protocol_ref/request_id；checks中的checkpoint_before_call、existing_jobs_preserved、unknown_reconciled、resume_without_duplicate、shared_quota_respected为真实验收结果，并以interruption_ref/resume_ref引用小证据。布尔字段不替代实际故障注入验收。

`campaign --campaign-action resume`用于已启动且未终止的原controller；用户说继续时由Agent先执行reconcile，再执行resume，不能再次start。reconcile回执提供resume_checkpoint、usage_snapshot_ref、model_snapshot_ref；60秒内有效。usage快照需绑定project_id/campaign_id/identity/resume_checkpoint/observed_at及原stop-check用量和下一步成本。model快照也须匹配project_id/campaign_id/identity/resume_checkpoint并引用同一个权威账本。恢复前重新检查原合同、deadline、用量、模型状态，等待期间查询与采集仍可继续。

当前接入配置或停止策略与冻结版本不一致时，先核清变更和授权，按原合同重新对账后再恢复。原控制器的查询、对账和停止入口仍可用。模型断点已经 stopped 或 finished 时不发送 resume。若用量快照也提供 `controller_state_ref`，必须与模型断点和冻结合同中的账本一致。

桥接按 checkpoint 持久化稳定的 `resume_intent_id`。回执丢失先对账，任何未决恢复意图都不能通过换 checkpoint 绕过。对账回执须同时匹配原 `resume_checkpoint` 和 `resume_intent_id`，并明确 `resume_resolution=applied`，或 `not_applied` 且 `definitively_not_applied=true`。只有后者可重发同一意图。adapter 必须去重角色调用与实验派发。原 task/run ID 不因继续而重编号，失败重试使用新 attempt 并保留来源。
