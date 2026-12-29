# 阶段评审与动态实验规划

直接运行 `replan` 也会检查[联合评审](evidence_review.md)。出现新的待登记问题时返回 `review_pending` 和 `hold`，不生成可写入的阶段快照。先回到 `flow-next`。默认 `batch` 在首次评审后会对同范围精读证据的增量或撤稿返回 `literature_update`。`stage` 仍等边界。重复读同一内容、修改采样时间不会重复触发。新论文可独立提出验证方案，冲突优先。仅使用同项目、同证据时点、绑定未决问题与已核开发运行、有原文位置及已完成综合的记录。撤稿来源不参与换案。

适用于已有实验矩阵、连续产生数据、希望减少重复改计划的项目。默认用 `batch`。每次新结果都检查停止条件、权限、来源、原作业身份和关键组风险。普通结果累计到评审节点再集中调整。无需为每个结果唤醒一套规划角色。

> 使用 $auto-research-loop。沿用现有授权和预算，每 5 个核验结果或阶段结束时统一评审。结合历史负结果、当前实验、相关论文和可解释性证据，取消已无增量价值且确认未提交的候选，补充能区分竞争解释的低成本对照。保护复验、人工固定项和在途作业，更新规划页面并汇报净变化。

## 触发时机

在现有权威用量快照的 `planning` 中选择一种节奏。没有该字段时启用默认节奏，未确认提交状态的计划保持原状。下面只展示这个可选字段，其余用量、活动和停止检查按项目原配置提供。

```json
{
  "planning": {
    "enabled": true,
    "mode": "batch",
    "batch_size": 5,
    "stage_id": "s02",
    "stage_complete": false,
    "batch_run_ids": ["r010", "r011", "r012"],
    "unsubmitted_ids": ["pln_width128"],
    "harm_delta": 0.05
  }
}
```

| 模式 | 常规评审节点 |
|---|---|
| `batch` | 自上次评审以来，5 个新完成或更正的有效实验，或 5 项新增或更新的分析。两类分开计数。可用 `batch_size` 覆盖。 |
| `stage` | 只在指定批次收齐或阶段关闭时评审。末批有失败或取消的实验时，先核实终态，再用 `stage_complete` 收尾。 |
| `live` | 有有效实验、分析或调研综合记录变化就复核。相同内容重复轮询不计。 |

三种模式都响应指定批次收齐、阶段关闭、未处理完的变更和提前风险评审。新阶段更新 `stage_id` 并清除上一批标记。关闭阶段后迟到的诊断仍可触发补评。`enabled=false` 暂停自动调整，原有告警和停止规则继续执行。

- 只统计带证据引用、`finished`、`endpoint_verified=true` 的开发结果。真实项目显式填写 `comparison_scope.split` 或 `split_role`，取 `train`、`development` 或 `source_validation`。模拟范围限示例。密封数据与确认集不参与选型。规划候选也需要明确开发范围才可撤下。
- 配对准确率、精确率或召回率下降达到 `harm_delta`（默认绝对差 0.05，即 5 个百分点），或实验室发出 `investigate_harm` 时，立即安排复核。按项目预先设定容限。此阈值只决定评审时间。保留配对数、缺测、区间、反例与多重比较限制，不能因少数样本直接弃案。项目更严格的停止阈值始终优先。

## 宿主执行顺序

1. 每次收到结果、复工、反馈或计划事件时，在原活动上执行 `flow-next`。先对账、处理用户停止、模型额度、确认预留、独立监测与未决交接。`stage_review.due=false` 时持续执行已授权工作，普通轮询不重写计划。若会提前耗尽当前批次，让控制器显式关闭该阶段。
2. 到期后复用已有调研和解释回执。若外部证据可能改变取舍，按[文献流程](literature_decision.md)补查近期原始研究，阅读方法、实验条件和限制，保留可核查来源及相反证据。检索失败或只有摘要时标记不确定。需要新的 XAI 回执时按[负责人规则](xai_director.md)走独立检查。系统没有联网或分析工具时不得编造证据。
3. planner 按研究问题把历次正、负、未完成及当前结果放到同一协议下比较。对每条后续路线写出什么结果能改变决定，核对覆盖、关键组风险、剩余信息增量、预算、依赖、可逆性和替代路线。优先保住必要基线、消融、独立复验与探索多样性。若只有单次轻微波动，保持原计划。
4. 先预览。程序从配对退化、错误与正确样本、激活差异、解释方法的缺测或对照不足生成候选，关联已精读且有原文依据的同问题调研。planner 可用下述变更包补充新方法和替换建议。director 复核增量价值与授权，重大转向先独立科学审计。无新增价值可以空评审。
5. 授权范围内由宿主自动取最后一次预览的 `snapshot_id` 重新核验并应用。预览请求、冻结事项、需要人决定的取舍均保持只读。处理 `hold` 后再试。只在计划发生变化时刷新 `render` 并运行 `doctor`。将增减项、保留理由和下一触发条件汇报给用户。
6. 下一次派发仅使用已采纳且已登记的规格。每次先核实增量 GPU 时数、运行数、模型额度和 `stop-check`。`replan` 不调用模型、不派发或终止作业，也不回收预算。跨会话运行依赖原控制器监听这些事件。

```sh
python3 ENTRY flow-next --event results --project-root PROJECT --state USAGE
python3 ENTRY replan --project-root PROJECT --state USAGE
python3 ENTRY replan --project-root PROJECT --state USAGE --changes CHANGES
python3 ENTRY replan --project-root PROJECT --state USAGE --changes CHANGES --snapshot-id SNAPSHOT --apply
python3 ENTRY render --project-root PROJECT
python3 ENTRY doctor --project-root PROJECT
```

`ENTRY` 是 `scripts/project_system.py`。控制器模式同时传原 `--campaign-id`。没有额外变更包时省略两处 `--changes CHANGES`。`USAGE` 需要与项目匹配且已核实 `scope_verified` 和 `measurement_valid`，宿主从原账本取值。禁止为了通过检查自行标记核实。`--skip-xai` 只适用于用户指明的单次跳过，不能绕过未完成的交接。预览与应用使用同一配置和账本快照。任一变动时重新预览。

## 变更包由规划者生成

下面是格式示例。`basis` 取本次预览结果，ID 与理由替换为当前真实证据。可只传 `add` 或 `retire`。

```json
{
  "project_id": "demo_research",
  "basis": "PREVIEW_BASIS",
  "add": [{
    "id": "pln_repeat_group", "issue_ids": ["iss001"], "dependencies": [],
    "priority": 5, "action": "补入独立单位复测关键组",
    "hypothesis": "退化由少数单位驱动",
    "prediction": "逐一留出时估计值显著变化",
    "control": "固定预处理、阈值和同来源参照",
    "falsification": "留出后损害稳定，且在新单位中重现",
    "acceptance": "报告单位层差值、区间、覆盖与关键组损失",
    "rationale": "先确认风险是否跨单位重现，避免继续扩大搜索",
    "evidence": {"runs":["r002","r001"],"analyses":["dia002"],"papers":[]}
  }],
  "retire": [{
    "id": "pln_width128", "replacement": "pln_repeat_group",
    "reason": "相邻配置已有同方向结果，扩大宽度无法区分两个解释",
    "evidence": {"runs":["r002","r001"],"analyses":["dia002"],"papers":[]}
  }]
}
```

- 新增项需提供优先级 1–5、完整可否证设计和证据，状态固定为 `proposed`。每条替换需覆盖原问题，并引用核实的运行及至少一项关联诊断或已落地的文献综合。仅有相似名称或低分不足以判重。
- 若冻结规格完全重复，程序可直接撤下。原控制器应在候选和运行中填入相同的 `experiment_key`，取规范化完整规格的 64 位小写 SHA-256 十六进制值，包含代码、配置、数据、划分、终点与训练协议。另核对 `protocol_id`、整数 `seed` 和显式字段冲突。不提供权威指纹时跳过此途径。
- 仅限原账本列入 `unsubmitted_ids` 的可变探索草案。人工固定、既有审批、提交记录、反馈、依赖、文献绑定、复验、确认和在途项受保护。每次最多改 12 项，剩余候选在下次安全节点复核。批量关联替换超限要缩小包后重算，避免半套替换。
- 原 `Summary_Plan/Next/plan.json` 保留 `cancelled`、原设计及 `adaptive_review`。`replan.json` 只保存最近评审水位、摘要和恢复标记。故障后按计划文件指纹恢复相符一侧，存在第三种内容时停写对账。撤下的提案不自动复活。若新证据推翻原判断，以新 ID 提交修订设计并在依据中引用原 ID，沿用正常审批。
- HTML 规划页和 `Summary_Plan/Next/PLAN.md` 保留历史原因与证据。取消项不再进入新草稿、选择或预算预演。大张量与检查点留在原执行端，评审只读取小型汇总。
