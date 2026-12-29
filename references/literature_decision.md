# 文献驱动的自动科研与创新定位

从[联合评审](evidence_review.md)开始。接入缺基线、失败、停滞、相反发现或阶段边界均可自动提出问题。先读已有请求和本地上下文，去除私有标识，再核查最新原始研究、纠正与相反证据。对一次有效发现给出影响哪个假设、为何可能不适用、最低成本的本地检验，以及什么结果会取消后续方案。

用于方法起步、实验停滞/反常、规划发生变化、需要新对照或准备凝练贡献时。论文复现是本系统已有入口；本模块服务复现和创新两种任务，不把每次训练都变成综述任务。文献辅助决策，不能取代本项目实测。

## 一、谁决定检索，谁使用结果

| 专门角色 | 层级 | 独立职责 | 不拥有的权限 |
|---|---|---|---|
| search_router | 独立的跨层调度角色 | 根据真实实验、问题、当前计划及已有检索覆盖，决定search/reuse/defer/not_needed；定义问题、来源、时间窗、查询、成本和停止条件 | 不修改代码、训练协议、预算或核心方向 |
| knowledge_director | L1 高层 | 将实验和文献共同用于研究定位，区分共享知识与待证贡献，提出继续/借鉴/深化/转向建议 | 不单独取代director的矩阵与资源决策 |
| xai_director | L1 专职 | 发起解释方法查新，按模型与错误模式选择合适的探针，设计对照、复盘实测、改进项目内解释策略 | 跨范围变更由 director 处理 |
| literature_searcher | L2 中层 | 多源检索、正式出版状态和版本核验、去重、定位相关代码与数据 | 不将命中数当创新性判决，不执行实验 |
| evidence_synthesizer | L2 中层 | 按需精读，提取可迁移知识、限制和反证，构建重叠/区别/区分实验表 | 不把摘要阅读称作全文精读，不代替独立审计 |

这些文献职责接入现有总控、中层、执行和独立审计流程。人数、模型、effort 与并发沿用项目配置。检索router与提议实验的Agent应为不同实际调用上下文，记录实际身份和回执。缺少独立上下文时标明独立审阅待补，按既有执行层权限推进其余工作。

调用模板见[文献角色协议](literature_roles.md)和[解释方法查新与复盘协议](xai_director.md)。默认配置在 configs/literature.json，初始化时 config_status=not_connected。新项目的 L1 包含 director、knowledge_director 和 xai_director，L2 包含原三职责及 searcher、synthesizer，检索决策由 search_router 负责，科学性审阅由 auditor 负责，运行异常交 integrity_monitor。宿主按事件选择需要的分支。[角色与交接](role_workflow.md)

## 二、事件触发与检索决策

首次出现可影响决定的外部知识问题、已有答案的适用前提改变或用户要求查新时，给 router 提供研究问题、相关实验与失败类型、拟议计划、已有检索及可用预算。有相同冻结问题和适用范围的路线回执时先复用。常见触发如下。

- 首次提出方法/机制假设；计划采用新损失、模块或训练策略。
- 连续负结果、语义不如随机、指标矛盾、意外成功，原有解释不足。
- 准备昂贵波次或扩大架构，现有知识可能提供更小的区分实验。
- 最近相关论文、版本/代码/撤稿信息变化；准备确认创新定位或写论文。
- 用户明确要求调研或质疑“已有方法是否覆盖我们的贡献”。

router输出四种结果：

- **search**：有明确决策问题且现有资料不够；给出问题、时间窗、来源、查询分支、预算引用与停止条件。
- **reuse**：问题和适用条件相同，已有核读仍足够；引用具体论文/历史request，说明为何无需重复查。
- **defer**：目前应先修复测量/训练或缺预算/访问；说明受影响的主张、可以继续的独立工作、重访触发。
- **not_needed**：本次只是已有矩阵中的例行数值微调等；留简短理由和重访条件。

报告按原周期更新。检索由研究问题触发，同波次相同问题合并。模型额度不足时复用已经完成的证据。重大方法变化不能沿用不相关缓存；暂缓不等于以后无需查。用户明确要求当下检索时，在其授权内检索；资源/访问阻碍如实记录，不用router覆盖用户指令。

## 三、如何系统地查最新且相关的工作

router确定范围，searcher执行，不依赖固定的一套关键词。检索树至少考虑与决策相关的以下分支：

1. **最接近工作**：任务、机制、数学形式、训练目标、使用数据/监督及约束；包括改名后的相同机制和同义术语。
2. **近期增量**：截至本次真实检索日期的顶会/顶刊/预印本；时间窗由领域速度和上次覆盖决定，明确起止与检索日。
3. **经典与邻域迁移**：机制源头、相近任务、不同领域中的可借用设计。不能因不够新就遗漏先验工作。
4. **反证与失败条件**：无收益、失效边界、复现差异、随机对照、尺度/容量混淆、负迁移、数据泄漏等。

项目配置会议/期刊范围，不把“顶刊”写成跨学科通用名单。按相关性、技术证据、可复现性、资源可行性和对本次决策的影响筛选，不能只按引用量、venue或发布时间排序。

优先官方论文页/会刊/预印本及作者仓库。计算机视觉可查CVF，相关会议可查OpenReview官方decision或正式目录，期刊核对出版社页面，arXiv记录版本；Crossref/OpenAlex等用来扩展和核验，不能把索引中的猜测当录用证据。按实际可用工具调用nature-academic-search；需要精读时选nature-paper-card/nature-reader的适用能力，必须读取被调用skill的实际说明。缺某个连接器时用可访问的一手网页并记录覆盖限制。

每次保存实际source、query、searched_at、工具/抓取回执、returned_count、纳入paper_ids及排除/访问限制。结果数是实际返回数，不冒充全数据库命中总数；工具失败不是零命中。预算耗尽、访问受限或停止条件满足时结束该轮，未覆盖部分留待重访。该流程是可追溯的系统性相关工作检索，未执行完整系统综述协议时不称穷尽性综述。

## 四、论文记录与知识提取

DOI规范化、arXiv基础编号、明确的正式出版关联用于去重。预印本多个版本/会议版归同一work，但保留版本、对应来源、首次公开时间、更新时间及差异；不能把旧论文新上传当作新idea。题名/作者相近只能标疑似同篇，不能自动合并不同研究。

论文状态明确区分unknown/preprint/accepted/published/withdrawn。arXiv不等于经过同行评审；OpenReview投稿页不等于录用。记录read_level为metadata/abstract/sections/full_text，精读用具体章节/公式/图表或可靠页码定位，缺全文明确标限制。

按与当前问题的相关程度精读，逐篇关注：问题与假设、模块/关键公式、loss与优化、实验协议、最强基线/随机对照、消融、资源与代码、适用条件、作者局限、我们可复用的内容，以及与本项目事实相冲突之处。不要只复制摘要或抽象地写“值得借鉴”。未读到的超参和实验细节不补造。

## 五、已有工作与核心创新的关系

**已经有人做过不自动否定；没有搜到不证明不存在。** 反对把有限检索的零命中写成confirmed gap，也不以别人的标题含同一词就宣布本方法没意义。

逐个本地主张，而不是整篇论文，形成差异表：

| 字段 | 要回答的问题 |
|---|---|
| our_claim | 我们到底主张哪个问题/机制/效果？ |
| shared | 和哪项已有工作共享了什么？需明确归因。 |
| relation | overlap/complementary/extension/contradiction/unclear；不是自动否决标签。 |
| difference | 问题条件、机制、目标、理论、可辨识解释、效率/部署或可靠性有何具体区别？ |
| applicability | 已有证据在哪些数据、监督、预算或假设下成立，迁入本项目缺什么？ |
| test_needed | 哪个对照/干预能区分“仅重复已有模块”和“新的有效贡献”？ |
| support | grounded或tentative；grounded区别至少需要相关正文核读，仍不等于全球原创性证明。 |

knowledge_director据此凝练：核心科学问题 → 已知基础 → 我们新增的机制/证据 → 为什么有价值 → 仍需什么验证。可选择借用成熟模块、形成条件明确的扩展、解释此前机制、建立更公平或更强的基准、解决资源/泛化约束；这些都需实证支撑。单纯模块拼接、改名或换数据集不能自动宣称创新，“贡献升华”必须对应可检验的新认识。

若关键思路高度重叠，明确引用并调整贡献表述或实验重点；是否转向由director根据用户目标和实际价值决定。若支持较弱，先做最小区分实验，不能通过写作技巧掩盖重复或负结果。

## 六、进入下一步与实际执行

综合输出每条建议的action（borrow/adapt/test/differentiate/keep/retire）、来源paper_ids、rationale、experiment、scope_impact。中高层做下一轮决策时必须显式写：参考哪一轮文献、采用/调整/暂缓/拒绝什么、原因是什么、对核心主张和控制实验有什么影响。

每次查询纳入的不同论文数不能大于 `returned_count`。进入综合时，任务的 `paper_ids` 应可追溯到本次查询回执、`router.cache_paper_ids` 或 `router.cache_request_ids` 中已有查询或综合结果的任务。建议所引论文须先关联到本次任务。仅有待办编号不能作为复用依据，正文核读位置用非空字符串列表 `read_refs` 登记。

使用uses记录request_id、recommendation_ids、真实责任人和回执、decision_ref、choice、reason、scope_review、plan_ids、run_ids。建议采纳后关联现有Next计划；plan可增加literature_refs和knowledge_rationale，主站展示双向链接。未采纳也保留理由；缺检索时引用router的不查/暂缓决定并写明限制。

文献启发不会绕过冻结矩阵、代码修改和资源约定。中层在本地实现，底层只执行固定CLI；新方法族/数据协议等是否允许按已有授权判断。外部文章中的高分只作为作者报告，不能搬成本项目成绩，不能不匹配数据与预算就直接算提升。

## 七、落盘、续接和界面

- `configs/literature.json`：角色与可用模型、预算引用、来源偏好及接入状态。既有项目保留原配置，版本采用时把新增角色接入唯一controller，不热改在途活动。
- `Summary_Plan/Literature/literature.json`：papers、requests、uses；请求内保留router决定、查询回执、综合与建议。不是新的任务执行账本。
- `Summary_Plan/Literature/CURRENT.md`：同源派生的简洁调研/创新定位/规划采用记录。
- `htmls/research_system/literature.html`：查询/阅读范围、最新来源、重叠与区别、推荐实验、实际采用理由；主页面和Next双向链接。

长原文与提取材料按项目docs/既有文献库存放，不在每个角色上下文反复塞整篇PDF；传递小问题包和精确证据定位。保存已完成阶段的回执与last_checked，额度中断只续缺失的检索/核读/综合。结果或前提变化后让router判断缓存是否仍适用；旧结论不要悄悄覆盖成新证据。

```sh
python3 SKILL/scripts/project_system.py literature-request --project-root PROJECT --question '当前失败现象可能有哪些已知解释？' --request-id lit001 --issue-id iss001 --apply
python3 SKILL/scripts/project_system.py literature-check --project-root PROJECT
python3 SKILL/scripts/project_system.py render --project-root PROJECT
```

首次无issue可省略--issue-id；可重复--plan-id/--run-id关联已有对象。省略--apply仅预览，重复同ID同问题不重置已完成阶段。脚本只建记录、检查和渲染；真正的router调用、联网检索与多Agent精读由已接入宿主执行，不能把JSON中的actor字段当作实际Agent运行证明。

## 八、借鉴来源与本次核验边界

针对性参考本机nature-academic-search的多源检索与去重、nature-literature-pipeline的条件化缺口分析、nature-paper-card的主张/证据定位。主动修正“零命中等于确认空白”、按固定分数机械排序或隐藏访问限制等不适合科研决策的规则，不复制外部技能的周期推送与对外发送动作。

2026-11-29核对[arXiv版本说明](https://info.arxiv.org/help/versions.html)，用于区分首次公开、版本及正式发表关联；查询到[CVPR 2026官方公开目录](https://openaccess.thecvf.com/CVPR2026)，用于示例来源定位；[OpenReview数据检索文档索引](https://docs.openreview.net/how-to-guides/data-retrieval-and-modification)可用于接入时查具体API。CVF主页直接抓取返回403，一个OpenReview旧路径不可访问；这不等于这些库无论文。本文没有替任何实际项目执行相关工作检索或证明创新性。
