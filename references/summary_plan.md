# Summary_Plan契约

## 三种信息不要混写

- 原始事实：真实run指标、终点、协议、成本与退出回执；来自results/调度账本。
- 人的认识：机制解释、竞争假设、问题优先级、证据边界；有引用地写在Summary_Plan。
- 决策：在何种预算/授权下采取什么行动；记录实际决策者及依据。反馈草稿与正式决策分开。

本包参考实现使用`summary.json`、`Problems/issues.json`、`Next/plan.json`生成派生MD/HTML。JSON是该参考实现的摘要编辑入口，真实指标仍应由适配器从原始聚合导入。不要反向修改实验指标以适配总结。

## 总结性、问题性与规划性目录

`results`保存可核验的事实产物或其小索引；`Summary_Plan`解释这些事实并决定下一步。不要把同一份完整结果复制到两个目录再分别修改。大型产物只通过[存储契约](storage_contract.md)的稳定引用关联，无需下载才能完成总结。

| 入口 | 应包含 | 不应混入 |
|---|---|---|
| results/summaries | 当前协议的聚合、小清单、诊断摘要输入与来源 | 未运行的预期成绩、没有标记的模拟结果 |
| Methods / Experiments | 实际方法、配置差异、已跑/未跑范围及比较条件 | 隐去失败的“最佳配置故事” |
| Results | 关键比较、正负结果、稳定性/组间权衡、证据缺口 | 大权重、完整逐样本输出与激活文件 |
| Problems | 当前问题、失败模式、竞争解释、证据和解决条件 | 只有动作没有问题依据的待办 |
| Next | 候选/正式计划、优先级、依赖、成本、预测与否定条件 | 把建议采纳写成已派发或已完成 |
| History | 已封存阶段的修订、原决定、原证据引用与回看入口 | 每轮重复复制全部输入与大结果 |
| CURRENT / PROJECT_CONCLUSIONS | 续接最小包 / 当前成立、失败、未知和下一步 | 原始日志、历史全量堆积和第二份预算账本 |

参考工具生成`Summary_Plan/CATALOG.md`以及Results、Problems、Next、History中的`CATALOG.md`，并生成`results/CATALOG.md`；目录页列清楚当前入口、事实来源、问题与计划的关联，以及历史/远端产物状态。只更新带本工具所有者标记的目录页，已有人工CATALOG保留，不能因为重渲染覆盖人工索引。既有INDEX.md和CURRENT.md的人工维护责任保持不变。

目录页是导航，不新增权威数据源；链接到源JSON/报告和原账本，不重新抄写一份可执行队列。没有历史快照时明确暂无，不用空目录冒充已归档。History索引真实阶段记录，不因render自动归档。

需要阶段封存时可显式运行：

```sh
python3 SKILL/scripts/project_system.py archive-summary --project-root PROJECT --snapshot-id rev001
python3 SKILL/scripts/project_system.py archive-summary --project-root PROJECT --snapshot-id rev001 --apply
```

第一条仅预览；第二条只在当前render完整且未过期时，将6个指定小文件复制到`Summary_Plan/History/rev001/`：summary.json、issues.json、plan.json、conclusions.md、continuation.md、decisions.md。`snapshot.json`记录原路径→快照文件映射、校验值、report_revision及总量，保留问题/计划与证据引用，不另复制被引用的结果。限额来自`configs/storage.json`的`history.max_file_bytes`（缺省2 MiB）和`history.max_total_bytes`（缺省8 MiB）。

过大文件、过期/不完整报告、冲突快照ID拒绝归档；相同ID和相同内容的重复操作幂等。快照只复制本地的小型总结，不下载远端产物、不复制数据/权重/完整预测/图集，也不声称已有项目已经封存。更正旧判断时新建修订并关联原快照，保留当时的原依据。更广泛的归档或生产级版本管理仍由项目adapter实现。

## 数据结构

summary.json：schema_version、skill_version、project_id、is_example、source_time、generated_at、scope、metric_definitions、methods、experiment_summary、result_summary、conclusions、runs、source_refs。

- metric_definitions：每项包含key、label、unit（fraction/seconds/mib/number）、direction（maximize/minimize）。fraction显示百分比两位小数，其余保留单位。
- runs：id、method、role（baseline/method/control）、status、endpoint_verified、protocol_id、seed、endpoint、metrics、config、baseline_id、evidence_refs。未完成metrics为null，不填零。合法比较至少匹配protocol_id、seed、endpoint和metric定义；项目还应核对共享预算等条件。
- conclusions：id、status（supported/negative/uncertain）、text、scope、evidence_refs、issue_ids。没有真实来源的判断不得标supported；案例明确is_example=true。
- issues.json：id、title、status（open/investigating/resolved/deferred）、priority、observation、evidence_refs、alternative_causes、focus_next、resolution_criterion、run_ids、owner。
- plan.json：id、issue_ids、action、hypothesis、prediction、control、falsification、acceptance、cost、dependencies、status（proposed/accepted/running/done/rejected）、decision_ref。只有proposed的草稿不会驱动执行。

标识关系用已有ID；同一run可以支持多个问题，问题可以没有实验结果但需写证据缺口。已解决问题保留解决条件和证据，延后事项写原因与重访触发条件。

## 最简问题与计划示例（虚构）

iss001：新增分支改善AP但不改善某类召回。观测来自两次同协议完整终点；原因可能是类不平衡、尺度不匹配或概念无效。下一步重点：按类错误与分支响应幅度，而非直接扩大模型。解决条件：区分至少一个竞争解释并决定保留/调整/停止。

pln001：先复算按类指标，再对同一父checkpoint做尺度匹配负对照。预测：若主要是尺度问题，校正后差距应缩小；若不缩小则削弱该解释。成本由项目填写；缺真实授权/预算时状态proposed。

## 精简结论文档

PROJECT_CONCLUSIONS.md目标一页，每条格式：**状态｜一句结论｜适用范围｜来源｜限制**。保留成功、反证、未知三栏，最后列下一步Top3。不能只列最佳分数或删除失败。完成软件工程、方法性能有效、机制获支持、跨域确认通过是四个不同判断。

CURRENT.md给下一会话：读哪个原始账本、哪些任务/角色在途、最后可信采样、剩余预算的权威位置、当前版本、未解疑点、下一条允许行动。不要在摘要中制造另一份预算权威。

## 更新事务与写入责任

一个summary维护者负责将核验事实转换为摘要；方法/计划作者可提交变更，避免同时改同一JSON。先写入临时文件、校验全部引用，再替换当前摘要；多文件集成的生产adapter应使用同一revision和发布manifest，失败保留上一完整快照。本包render用于单写者本地生成，不宣称多用户事务数据库。完成清单`results/summaries/report_manifest.json`用于核对受维护的小报告文件与输入，识别中断后的混合版本或源数据更新；清单存在不证明科学内容已核验。失败时不得把半套更新称为完整发布，生产级整套快照切换仍由adapter实现。

普通完成只更新结果与进度；新结论/矛盾/问题解决时更新问题、计划、结论和DECISIONS；随后渲染主站。若主站由另一会话维护，写固定交接入口，获得用户授权后通知；未发送或未被接入不能称主站已刷新。

按需诊断输入为results/summaries/interpretability.json；派生摘要为Summary_Plan/Interpretability/CURRENT.md。诊断产生问题时关联Problems与Next，不把图集当全体统计。

### 显式比较条件（v2.1可选扩展）

runs可增加comparison_scope对象（值用字符串/数值/布尔）；metric_definitions可增加comparison_keys字符串列表。声明了keys则两边全部存在且一致才展示提升；未声明keys但有scope时比较两边全部scope字段；两者都没有时保留旧比较并提示核验范围有限。建议性能登记train_data、eval_data、split、preprocess、metric_recipe、checkpoint_rule、fidelity、budget_rule；速度另登记hardware、precision、batch和timing_scope，按实际主张选择必需keys。字段值用人工协议版本，不要求内容摘要。

Feedback/CURRENT.md为审阅回执的派生摘要，History保留旧意见；它们不构成新的运行账本。

文献决策的唯一摘要入口为Literature/literature.json，CURRENT.md和literature.html由其派生。Next计划可增加literature_refs（request ID列表）与knowledge_rationale；决策采用记录uses反向关联plan/run。实验结果与文献作者报告分开，不能用文献分数填本地run。


### 诊断—假设—优化的可选扩展

保留现有`plan.hypothesis`文本兼容性。需要长期追踪多假设时，在已有账本映射独立hypothesis对象；没有等价结构时可使用可选的`summary.hypotheses`：`[{id, statement, status, scope, alternative_explanations, evidence_refs}]`。status为`proposed/supported/refuted/uncertain`；supported/refuted需引用真实证据，状态只针对已测范围。部分成立时分清条件，不强行二元判定。

run、conclusion、plan及诊断failure_pattern可增加`hypothesis_ids`，引用已登记假设。结构校验检查ID和证据要求，不核实因果性；仍需审阅实际来源。无这些扩展的旧记录正常读取，不自动提取或虚构假设。

项目需要更丰富生命周期时，可在原账本增加revision、竞争假设ID、具体预测、支持/反对证据与重访触发；计划可扩展诊断引用、失败模式ID与`evaluation_plan`。后者说明怎样复验原失败组、完整总体、新增错误、机制预测与资源代价。此部分由adapter维护与校验，不宣称参考脚本已实现完整研究图。每次结果到来更新支持/反证/未知并说明保留、修改或停止理由，旧假设版本与失败证据保留。

引用应定位到真实记录、采样范围和产物，缺源保留待核实；结构检查不能替代内容核验。跨实验诊断的原始记录继续归唯一账本；`interpretability.json`的可选`coverage`、`probes`和`failure_patterns`只承载摘要，字段见[诊断规范](interpretability.md)。主结论只保留影响决定的模式与反证；完整切片和图集放分报告，避免当前工作页膨胀。

3.2报告完整性还对明确引用的本地小来源做有界检查，缺源/超限显示待核实；远端大来源继续通过产物ID与回执引用。产物目录分别列来源可用性、访问状态与本地权威/副本状态，不能把远端未下载写成缺失。

## 模型额度中断与恢复

模型额度耗尽时暂停依赖模型的工作，保留在途任务和已用/预留/unknown用量。依[额度与恢复](model_recovery.md)预先提交断点；用户说“继续”后自动对账并续接当前项目全部未完成任务。实际模型可用性与GPU作业状态分别核验，不能把恢复指令当预算重置或把断点文件当后台服务。
