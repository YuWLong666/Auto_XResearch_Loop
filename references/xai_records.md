# 可解释性 Agent 的项目记录与交接

普通研究任务由宿主通过默认事件编排选用本接口。明确关闭可解释性 Agent 的设置优先。

宿主运行脚本时将 `ENTRY` 换成已安装 skill 的 `scripts/project_system.py`，将 `PROJECT` 换成项目根目录。首次接入项目后即可请求 brief。旧 4.0 项目用原来的结果、问题和计划，不需要重新初始化。独立角色参见[调用协议](xai_director.md)。

```sh
python3 ENTRY xai-brief --project-root PROJECT
python3 ENTRY xai-brief --project-root PROJECT --question '两个解释方法为什么在失效组给出相反的结果？'
python3 ENTRY xai-record --project-root PROJECT --review review.json
python3 ENTRY xai-record --project-root PROJECT --review review.json --apply
python3 ENTRY xai-handoff --project-root PROJECT --review-id xai001 --recipient director
python3 ENTRY xai-handoff --project-root PROJECT --review-id xai001 > planning-draft.json
python3 ENTRY receive --project-root PROJECT --draft planning-draft.json
python3 ENTRY render --project-root PROJECT
```

## 从新结果到正式记录

普通 brief 比较当前输入与上次审阅的快照。`review_due` 表示有待审阅的输入，`no_new_evidence` 可以复用上次结果，`disabled` 沿用项目对该角色的设置。相同问题和冻结证据会返回已完成审阅的 completed_review_id。新问题、证据变化或复访到期时再调用模型。changed_support_refs 列出已变动的审阅来源。角色用实际检索工具查新，保存查询日期、原文链接、阅读深度、候选为何适配或被淘汰。结果录入现有文献或实验记录后，再取 brief 核对新证据，使用最新的 snapshot_id 和 current_revision 提交。

摘要和诊断的采样时间仍显示在简报中。仅刷新采样或生成时间、运行从排队转为进行中、问题从开放转为调查中、负责人轮换、计划从已批准转为进行中，不单独要求新审阅。指标、协议、失败状态、问题观测、对照设计、文献结论和审阅依据内容有实质变化时仍触发审阅。试行时冻结的原始文件另留精确签名，晋级时按原始内容复核。

先核对 `is_example`、`diagnostic_coverage` 和 `evidence_limits`。最后一项列出所检查本地来源中的示例、缺失、空文件、无效 JSON 或未检查项。它只覆盖已登记且在读取范围内的小型来源，空列表不能证明真实性或独立性。遇到长分析，按 `omitted`、`totals`、`details_ref` 回看原始汇总。计数和关键组的解释见[诊断与配对口径](interpretability.md)。

下例表示首轮设计。文件名、对象和指标仅用于说明格式。由宿主填入真实调用身份、快照、原始调用回执和证据。输入过期需根据最新来源复核，已有审阅 ID 的内容冻结。

```json
{
  "schema_version": 1,
  "project_id": "my_project",
  "id": "xai001",
  "snapshot_id": "<本次 brief 的 snapshot_id>",
  "previous_revision": 0,
  "actor": "<实际独立调用身份>",
  "receipt_ref": "ops/records/xai001_call.json",
  "evidence_refs": ["results/summaries/pilot.json"],
  "literature_request_ids": ["lit001"],
  "recipients": ["director", "planner", "engineer"],
  "recommendation": "先验证两种采样方式对代理特征重要性估计的影响。",
  "experiment": {
    "action": "冻结模型，用独立校准数据拟合扰动分布，在留出数据上比较两种解释。",
    "hypothesis": "代理相关性影响扰动后产生的输入组合。",
    "prediction": "强相关环境中，条件扰动对约定目标的估计误差较低。",
    "control": "同批样本、同一评分器，保留边际扰动，并增加独立代理环境。",
    "falsification": "若强相关时估计误差仍无改善，则重新审视条件采样假设。",
    "acceptance": "分别报告解释误差、关键组预测损失、估计区间与调用成本。",
    "issue_ids": [],
    "dependencies": []
  },
  "strategy_change": {
    "action": "trial",
    "id": "s1",
    "rule": "估计条件重要性前先检查部署域中的特征依赖及可用采样器。",
    "scope": "本项目已测的二值代理特征与评分接口",
    "metric": "absolute_estimation_error",
    "direction": "lower"
  }
}
```

带问题的 brief 需在 review 的 `question` 中原样保留该问题。`run_ids`、`plan_ids`、`analysis_ids`、`literature_request_ids` 可引用已登记对象。仅作决策说明时可以省略 experiment。仅提出新实验时可以省略 strategy_change。

若下次复核取决于时间，可在本次审阅写入有时区的未来 `revisit_at` 和具体的 `revisit_reason`，例如等待作者发布能验证比较结果的实现。现有宿主或控制器再次检查 brief 时，`revisit` 给出到期状态和稳定事件 ID。收件后的新审阅可以另定日期，也可以结束此次跟踪。仅登记日期本身不会启动后台服务。

调用回执是小型项目内 JSON，包含 `project_id, role, actor, review_id, snapshot_id, mode, invocation_ref`。role 填 `xai_director`，mode 根据实际调用填 `independent` 或 `host_self_review`，invocation_ref 指向单独保存的真实调用凭据。记录原始事实时引用来源；模型调用费用、数据可比性与来源真实性由宿主及审阅者核验。

## 选法策略如何改进与回退

- **试行**。登记本次拟改的规则、适用范围、指标和方向。保留原策略并在开发数据上比较，同时预先记录确认数据、实际意义阈值、成本与重要组损失上限。
- **确认采用**。新审阅使用 `strategy_change = {"action":"promote","id":"s1","confirmation_ref":"ops/records/s1_confirmation.json"}`。确认回执含 `project_id, strategy_id, baseline_strategy_id, metric, direction, estimate, baseline_estimate, split_role, development_ref, evaluation_ref, guardrails_passed, reviewer, reviewer_receipt_ref`。初始策略的 baseline_strategy_id 为 null。split_role 取 held_out 或 independent。支持材料包括试行时已冻结内容的开发来源、不同的留出评价和独立复核。开发证据被同名覆写时，或旧记录缺少可核对的签名时，重新登记候选，以旧值和新值分别说明变化。独立复核回执保存项目、策略、评价引用以及 `mode="independent", actor, invocation_ref`。下一轮 brief 会携带已采用规则和适用范围。
- **回退**。新环境效果退化、采样假设失效或超过已约定的成本时，记录实际证据和理由，提交 `strategy_change = {"action":"rollback","id":"s1"}`。系统从历史恢复上一项生效策略。局部解释收益、任务性能收益和用户的研究目标分别复核。

试行时可用 `minimum_gain` 预先登记主指标的最小绝对改善量，单位与主指标一致。晋级时先按 higher 或 lower 转成有利方向的差值，再要求差值为正并达到已登记的下限。未登记时沿用原有的正收益检查。实际意义、估计区间、关键组约束和独立性仍由复核者确认。

调用凭据、开发材料、留出评价和确认回执须可分别追溯。复核人应独立于试行和晋级提议人。直接复制开发材料、把调用凭据用作实测依据、用明确标注为示例的评价确认真实项目策略，都会被拒绝。结构化留出评价可直接提供 `{"metric":"fidelity","estimate":0.86,"baseline_estimate":0.77}`，或分别写在 `metrics`、`baseline_metrics` 的对应指标下。脚本比对可识别的数值和身份字段，发现矛盾时拒绝晋级。旧格式和非结构化材料保留独立复核路径。`active_strategy.evaluation_check` 列明能直接核对的数值和仍需查阅原始复核凭据的字段。文件不同和数值一致均无法单独证明样本独立或原始数据真实。

审阅和策略历史存放在 `Summary_Plan/Interpretability/director.json`。render 会更新诊断页和对应 CURRENT.md。分发建议时，`--recipient` 导出指定角色的决策内容；默认导出可由 receive 收件的中层实验草稿。宿主继续取得实际接收方的意见，并在项目原有权限内登记实验、收回结果。收件、采纳、实际运行三个状态各有自己的回执。
