# 可解释性与自动化调研如何改变实验计划

[中文首页](../README.zh-CN.md) · [English README](../README.md) · [方法库](../assets/xai_methods.json) · [文献决策](literature_decision.md) · [阶段评审](adaptive_planning.md)

假设一个候选模型修复了四个错误，又在关键组新增两个错误。同组的解释忠实度平均提高了 0.15。此时先问两个问题。关键组是否真的受损，还是阈值或匹配范围改变了？哪项研究提供了能区分两种解释的对照？在这两个问题有了处理记录之后，再决定下一批预算是用于扩大训练、做匹配复验，还是改换方法。[离线示例](../docs/index.html)使用虚构数据。

## 直接调用

> 使用 $auto-research-loop。读当前目标、预算、历史实验和未决问题。先看关键组和配对错误，检查现有解释是否经得起负对照。查可比的原始研究和反例，提议一项最能区分竞争机制的实验。普通结果按阶段集中处理。如果发现关键组退化，提前复核。告诉我哪些计划应保留或撤下，以及还缺什么证据。

宿主在 `intake`、`results`、`feedback`、`plan` 和允许继续探索的 `resume` 节点读取下一步。将 `ENTRY` 替换为技能目录下的 `scripts/project_system.py`。有活动和资源限制时，沿用 `--campaign-id` 与 `--state` 的权威账本。仅检查时保持只读。

```sh
python3 ENTRY flow-next --project-root PROJECT --event results
python3 ENTRY flow-next --project-root PROJECT --event feedback --question '控制阈值后，错误组是否仍依赖背景？'
```

先看 `gates`、独立告警和已有任务。停止、确认、对账、额度暂停与未决独立检查不会生成新的联合调研提案。例行心跳只做原有的到期检查。换方向和最终主张另交独立科学审计，要求复核反例、撤稿、封存验证和适用边界。能力配置不扩大授权。

## 按科学问题分配精力

权重通过处理次序、相对成本和触发条件体现。默认不预扣固定百分比的 GPU 或模型调用。小额初筛复用原有路由角色，深入判断留给存在分歧的环节。`evidence_review.priority_order` 给出建议顺序。已有调用始终先对账。

| 发现 | 先查什么 | 足以改变计划的结果 |
|---|---|---|
| 接入时缺少基线 | 相同评价单位、数据划分、算力约束下的强基线和公开实现 | 比较条件不一致就先补基线 |
| 召回下降而解释分数升高 | 固定阈值，配对 FN/TP，分开核对修复、新错、独立单位数和缺测 | 确认关键组退化就暂停扩大候选，设计针对性复验 |
| 激活发生差异 | 同标签、同来源匹配，等幅随机替换与目标通道干预 | 负对照也有效就下调机制解释可信度 |
| 文献结论相反 | 追溯原始研究与更正，核对人群、预处理、干预和读出 | 只改变一个分歧条件，提前写出两个方向的预测 |
| 停滞或阶段收尾 | 负结果、近邻方法、可复现性和未解决假设 | 无法改变取舍的重复试验降级，保留独立确认 |

解释分析针对分布。预先确定评价单位、观察范围、最小有用效应和关键组不可接受的损害。报告分母、未匹配原因、效应及区间、反例比例和多次比较处理。允许个体反例。每项结论分别陈述任务表现、解释忠实度与稳定性、干预支持程度。不能用一个总分抵消关键组损害。探索性图像与激活相关性只能提出机制假设。

## 项目配置与本轮覆盖

项目可在 `configs/research_system.json` 的 `local_overrides.evidence_review` 保存偏好。本轮使用既有 `--state` JSON 顶层的同名对象逐字段覆盖。下列片段只展示该字段。保留其他项目状态和预算字段。能力名由宿主核验实际可用的输入后填写。默认空列表，绝不从汇总数据推断能访问权重或原始样本。

```json
{
  "evidence_review": {
    "priority": "auto",
    "profile": "balanced",
    "literature_mode": "adaptive",
    "capabilities": ["paired", "predictions", "groups", "activations", "intervene"]
  }
}
```

| 字段 | 取值和作用 |
|---|---|
| `priority` | `auto` 在无开发结果或证据冲突时优先调研，有诊断证据时优先解释。也可选 `xai` 或 `literature`。损害复核优先。 |
| `profile` · `cost_limit` | `light`、`balanced`、`deep` 的默认选法成本分别为 2、5、9。正整数可以覆盖。数值只比较设计工作量。实际费用和执行另由原账本约束。 |
| `goals` | 不填时从信号推导。可显式选择 `performance`、`stability`、`mechanism`、`shortcut`、`semantic`、`localization`、`optimization` 中一种或多种。深入模式默认加入稳定性、捷径和机制。 |
| `capabilities` | 使用[方法库](../assets/xai_methods.json)的 `requires` 词表，选择已在执行端核过的输入。无需把大文件下载到本地。 |
| `literature_mode` | `adaptive` 主动提出问题。`stage` 在评审到期时集中提问，损害、相关撤稿和明确问题仍可提前处理。`manual` 仅处理已有或人工登记的请求。项目角色关闭时尊重关闭设置。 |
| `refresh` | 在重访条件满足时提供一个稳定短标识，如 `protocol2`。同一标识可以重放。勿用不断变化的时间戳。 |

`--skip-xai` 仅关闭本轮解释建议。`configs/literature.json` 或自定义注册表的 `enabled` 控制调研，`xai_director.enabled` 控制解释角色。保留独立审计和告警。调研的节奏与 `planning.mode` 的实验重排节奏分别配置。

## 宿主怎样自动完成交接

1. **解释检查。** 查看 `xai.signals`、`analysis_ids`、`first_step`。按 `selected` 和 `checks` 核实控制、成本和限制。`gaps`、`pending_checks`、`check_receipts` 是缺口，需实查原任务。若 `needs_inputs`，先核验已有能力，更新后重新取样。方法卡、截图和排队状态不能充当实测。[实测流程](xai_v5.md)
2. **生成问题。** 只在 `literature.status=propose` 且允许写项目摘要时，由宿主按 `preview_argv` 调用本地入口。用参数数组，禁止拼接成 shell 文本。先预览，核实范围后在授权内追加 `--apply` 登记。若 `stdin_from=original_question`，两次均通过标准输入传原提问的确切内容，不附加换行。命令核对摘要，将上下文放在本项目请求的 `local_question` 中。首次 `--question` 只传可在项目内记录的文字，禁用凭据、个人记录和敏感标识。纯预览任务不登记。
3. **重新取样。** 登记只写 `Summary_Plan/Literature/literature.json` 和原有派生报告。重读同一事件，放弃早先尚未消费的动作。重复请求不重复追加，过期快照拒绝新写入。同一诊断自动产生的问题本身不会再唤醒一次已完成的解释评审。`resolve_existing` 时按 ID 找原请求、`routes` 和真实任务状态。未完成时不得重复检索。`respect_decision` 保留原暂缓或无需检索的决定。`recheck_scope` 要求确认旧范围是否仍可比，必要时用稳定的 `refresh` 重访。
4. **执行调研。** search_router 先检查授权、工具、时间窗、查询和精读上限。`query_templates` 是起点。只填已允许公开的通用任务术语，禁止直接发送本地问题、原文、路径、ID 或样本。先确认缓存，再选择 `search`、`reuse`、`defer` 或 `not_needed`。具备条件且决策为检索时，宿主实际调用研究工具，寻找原论文、修订、独立复现和不利结果。记录检索日期、来源、原文位置、读到的章节、适用条件与限制。未接通时登记限制和重访条件。[角色模板](literature_roles.md)
5. **形成可执行的判断。** 比较当前研究与外部研究的共同条件和差异。记录主张、支持程度、最小对照、反向预测、预计成本和放弃条件。用 `literature-check` 核验关联。已精读且有来源的冲突可独立提出实验。部分综合、被否决、已撤稿、跨问题及不可比的材料不能独立成为改案依据。调研结果和本地诊断建议同一个对照时先合并。
6. **按阶段调整。** `replan` 与 `flow-next` 检查相同的待提问题。先处理 `review_pending`。对合规预览核实快照后，沿用[原有规则](adaptive_planning.md)调整未提交草案，保留在途任务、人工锁及独立确认。记录新结论改变了哪项决策，更新报告并把新结果交回下一轮。若只有待核材料，保留缺口，不补造结果。

### 最小调用示例

以下 Python 片段由宿主在已授权的本地工作流中使用。`packet` 为本轮 `flow-next` 的 JSON，`entry` 是技能入口路径。`question` 为本轮原始问题，无提问时为 `None`。这里只做登记预览。

```python
import subprocess
import sys

review = packet.get("evidence_review", {})
plan = review.get("literature", {})
if plan.get("status") == "propose":
    args = [sys.executable, entry, *plan["preview_argv"]]
    context = question if plan.get("stdin_from") else ""
    subprocess.run(args, input=context, text=True, check=True)
```

命令返回 `execution_started=false`、`search_started=false` 时，只说明这一步生成了计划。根据实际搜索、委派和训练回执分别汇报进度。跨会话连续运行仍需已接入的宿主或控制器。
