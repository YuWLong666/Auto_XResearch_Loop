# 结构化输入输出、产物存储与本地获取

首次接入、跨目录整理、结果收集、生成总结或准备下载时读取。先核项目已有路径与格式，建立映射；下面是缺少既有约定时的参考布局，不是迁移已有大文件的理由。[命名约定](naming.md)负责短编号与目录名称；[Summary_Plan](summary_plan.md)负责认识和计划。

## 存储边界与权威来源

- 源码与配置按项目约定维护；执行端保留数据、权重、checkpoint、完整日志、逐样本预测、完整特征/激活与全量诊断图。本地需要证据引用，不要求拥有原始大文件。
- 本地优先保存展开配置、运行回执、聚合指标、产物清单、简洁分析及选定小预览。先在执行端聚合、筛选或压缩预览，再获取明确清单；不默认下载整个runs、数据集或激活目录。
- 每类数据有一个权威来源和维护者。原始运行状态与预算仍归现有controller；`registry/artifacts.json`只索引产物，不成为第二份任务队列。下载副本不自动变成权威源，删除本地缓存不等于远端产物失效。
- 本地报告应区分“仅在执行端”“已有本地副本”“尚未核实”与“确实缺失”；这些展示含义由来源availability及local_copy状态共同决定。连接失败/无权限是“无法核实”，不能据此填missing；文件大小未知为null，不能当0字节。名为best或final的文件也不能替代真实终点与选择规则。

## 结构化输入与输出契约

以下是接入既有runner和分析器时的字段语义；已有等价字段可映射，不要求重写成熟格式，也不表示本包已实现通用run-spec解析器。

| 记录 | 需要能还原的信息 | 来源与更新责任 |
|---|---|---|
| 输入run_spec | schema/version、project_id、run_id、attempt_id、code/config/protocol引用、展开配置、输入artifact IDs、seed/终点、输出根别名、预算/授权引用 | prepare后冻结；提交intent引用该版本 |
| 输出run_result | 同一project/run/attempt与输入版本、真实作业身份、状态、退出码、终点及样本覆盖、指标值/单位/口径、output artifact IDs、成本与来源 | collect从真实回执与评价产物导入，不靠目录名猜测 |
| 诊断记录 | run/checkpoint、评价单位与阈值、总体/切片/选样、方法/层/概念版本、计数或观测、失败模式、诊断产物与限制 | 诊断adapter产生；摘要保留源记录引用 |
| 审阅/决策记录 | 证据修订与来源、问题/假设/候选、支持与冲突证据、决定及原因、实际责任者、计划与后续run关联 | 实际审阅后写入，不把草稿当执行回执 |

共同约定：机器可读记录使用明确schema_version和project_id，适用时记录run_id/attempt_id、revision、source_time、generated_at和来源引用。source_time描述证据采样；generated_at描述导出/渲染，不能用后者伪装新证据。时间使用含时区的ISO格式；数字保留原始精度，单位明确，未知为null、失败原因独立保存，JSON不使用NaN/Infinity。原日志是附件，不把海量文本塞进JSON或模型上下文。

分开记录submitted/running/finished/failed/unknown与指标是否有效：程序退出成功不等于达到固定终点；前置失败没有科学成绩。协议、配置或输出身份不一致时不能进入正式比较。父checkpoint引用包含父run、artifact版本、选择规则和累计训练成本。

## 路径层级与跨文件夹一致性

```text
PROJECT/
  configs/                         人可编辑配置、部署与存储策略
  registry/artifacts.json          产物位置/版本/状态索引（或现有等价目录）
  ops/                             已有运行器、真实回执与传输回执
  results/
    summaries/                     小规模聚合与输入清单，供摘要工具消费
    analyses/                      详细分析产物或其引用
    figures/                       获准获取/本地生成的小图和预览
    downloads/                     受控获取的副本；只保存已登记、限额内的内容
  Summary_Plan/
    summary.json                   当前方法、配置、结果与结论摘要入口
    Methods/ Experiments/ Results/ 当前分主题摘要，不放checkpoint或全量激活
    Problems/                      问题、竞争解释、反例与解决条件
    Next/                          候选、依赖、优先级、成本与正式决定引用
    History/                       阶段小快照及历史索引（按项目建立）
    CURRENT.md                     续接入口：真实账本、在途任务、未知与下一动作
    PROJECT_CONCLUSIONS.md         当前正向、负向、未知结论与证据边界
    DECISIONS.md                   决策变化、原依据、采用/拒绝理由
  htmls/research_system/            由摘要生成的展示文件
EXECUTION_ROOT/
  runs/exp001/r001/att001/            执行目录示例；已有布局不迁移
    meta/ logs/ ckpt/ pred/ feat/ act/ diag/
```

同一run在registry、results、Summary_Plan和HTML中使用同一ID；重试使用同run的独立attempt，不覆盖旧失败。目录名和短标签用于查找，元数据中的ID、版本和展开配置才是关联依据。不同目录不各自重编一次run或cfg编号。不同项目的r001必须加project_id或分项目索引，不能自动合并。

产物位置由根别名+相对路径表达；根映射只维护一处，适配器解析后核查仍位于允许根内，包括符号链接。移动物理位置应更新根映射/产物位置和迁移记录，保留稳定ID；不能仅改HTML中的链接。报告使用本地相对链接或可打开的预览；未下载的远端大产物显示定位信息与状态，不将远端路径拼成本地file链接。

本参考Summary_Plan/render仍使用既有固定路径；配置根别名不会自动重写所有模块目录。采用其他目录布局的项目通过已有adapter映射、生成参考输入或接入自身页面，先验证引用再发布，不能仅填一个路径就称已完成迁移。

## 产物清单与受控获取

可选`configs/storage.json`声明根映射与本地获取策略，`registry/artifacts.json`保存结构化产物索引；已有权威清单可由adapter导入小快照，避免两处独立维护。每条产物通过目录记录和运行元数据能定位project/run/attempt、种类、唯一artifact ID、来源版本、根与相对路径、大小及可用状态；预览引用其父产物，并注明采样/缩放方式。大型目录由小型manifest文件引用，记录目录/分片信息及计数；产物root+path指向该清单文件，不把目录、通配符或递归同步对象作为轻量传输条目，也不为每张图在当前工作页展开海量条目。

### 参考工具已实现的清单字段

`configs/storage.json`：`schema_version=1`、`project_id`、`roots`及`transfer`，可选`history`控制小型总结归档。roots按别名记录`{kind: local/remote, location}`；新项目默认`local_project.location="."`，由调用参数定位项目根而非进程cwd；此特殊值只适用于local_project，其他本地根必须绝对路径。`execution`的location为null待接入。transfer包含`allowed_kinds`（默认metrics/config/manifest/report/preview）、`max_file_bytes`、`max_total_bytes`、`max_files`、`max_local_bytes`、`min_free_bytes`及`destination`（默认`results/downloads`）。新项目文件/批次/数量/受控目录累计上限为null，不能据此自动下载；min_free_bytes默认0，可按项目提高磁盘保留量。

`registry/artifacts.json`：`schema_version=1`、`project_id`、`revision`、`artifacts`。单项字段为`id`、`run_id`（项目级产物可null）、`kind`、`root`、`path`（相对文件路径）、`version`、`size_bytes`（未知null）、`availability`（available/missing/unknown）、可选`access_status`（accessible/inaccessible/unknown）、`derived_from`（父artifact ID列表）；可选`local_copy={path,status:partial/verified,receipt_ref}`。artifact版本和来源run元数据共同定位具体attempt；不得仅根据文件basename关联重试。verified本地副本需真实receipt_ref，回执记录`artifact_id/version/size_bytes/local_path/source{root,path}`；本工具核查回执身份、文件存在与大小，不把长度一致当作内容完整性证明。

`storage-check`只读检查声明、引用与可核查的本地路径；不会连接远端或把远端不可访问判成missing。`transfer-plan --artifact-id art001 --artifact-id art002`只对显式选择的artifact IDs生成逐项允许/拒绝与总量的预检计划（同时提供`--project-root PROJECT`）；需填写全部获取上限，未知大小不可放行，bulk类别不通过该轻量获取接口。它统计受控destination目录的现有文件占用，以max_local_bytes检查本次拟新增后累计量，并按min_free_bytes检查当前磁盘余量；并非扫描整个project或执行端大目录。受控目录中的partial及尚未入索引的文件也计入占用，符号链接或无法可靠统计时不放行。即便单个checkpoint小，也不能伪报为preview以绕过类别规则；用户明确需要完整模型等大产物时走项目已有适配器的明确传输计划。

两个命令均不下载、不删文件。预检之后的并发传输、磁盘变化、源版本变化、压缩包解压和中断恢复仍由实际传输器处理；执行端需做额度预留并再次检查，不能把一次只读检查当成已获得永久容量。完整传输流程的要求如下。

下载目录及其父目录若经符号链接改指其他位置，预检会在扫描前停止。请在 `destination` 中填写项目内实际受控目录。旧传输回执可沿用原字段，若回执还登记了 `project_id` 或 `run_id`，这些字段必须与项目和产物归属一致。

本地获取按以下顺序处理，项目已有授权可直接复用：

1. 先明确用途、artifact IDs及必要粒度。优先读小汇总；需要失败案例时，只选定样本并登记选样规则。远端只读查询不等于下载。
2. 核对来源版本、状态、大小与预计本地占用。压缩包同时考虑解压后大小；尺寸/数量未知时先查询或在源端生成有上限的小输出，不能按零计入预算。
3. 对照项目单文件、批次总量、文件数、本地累计占用、剩余磁盘保留量及允许种类/目标根。上限未知不表示无限；先配置或缩小到已明确允许的范围。不能拆成很多小批次绕过总限额。
4. 形成明确传输计划，逐项列来源、版本、目标、字节数、用途与跳过理由。不使用递归同步整个实验根、不默认覆盖现有副本；名称碰撞先核对身份。
5. 实际传输由项目adapter执行。先写临时/partial位置，确认来源版本未变化并检查实际长度及项目约定的完整性依据后再发布；中断保留未完成状态和续传身份。若提供checksum可复核，但不强制把内容指纹加入科研命名。
6. 保存真实回执与本地副本状态：计划ID、artifact ID/版本、实际来源/目标、实际字节、时间、完成/失败及核验方式。超限、源改变或身份冲突停止该传输，不自动删除权威数据来腾空间。

规划通过不代表文件已下载；远端可用不等于本地已验证；下载完成也不代表指标/科学解释正确。实际传输器必须再次检查实时磁盘、实际大小、根边界和已有文件，处理计划之后发生的变化。未接入传输器时只交付计划和缺项，不声称完成获取。

## 小结果发布、历史与清理

收集原始结果→验证身份/口径→更新小聚合→实际分析→更新问题/计划/结论→渲染展示。每层保留输入来源和修订，不用新的mtime替代证据版本。多文件输出以同一revision/manifest判定完整性；生产adapter应先校验完整快照再切换入口，失败保留上一完整版本。本包单文件原子替换不构成多文件事务。`results/summaries/report_manifest.json`记录一次派生报告的输入/输出完整性，供检查混合或过期输出；它只针对受维护的小报告文件，不对远端大产物做全量读取或指纹扫描。

当前摘要只保留影响决定的认识；完整run和失败证据在原账本，History保留阶段变化与小快照引用。`archive-summary --project-root PROJECT --snapshot-id rev001`只预览；显式加`--apply`才把summary、issues、plan、结论、续接和决策这6个指定小文件复制到`Summary_Plan/History/rev001/`。snapshot.json保存源路径映射、校验值和report_revision；先要求当前报告完整且未过期，拒绝超限与同ID冲突，相同内容的重复归档幂等。文件名与用法见[Summary_Plan](summary_plan.md)。

`storage.history.max_file_bytes`默认2 MiB，`max_total_bytes`默认8 MiB；这里的storage指`configs/storage.json`中的history对象，或项目等价映射。这些是单次小快照上限，不是全历史容量授权，长期保留量按项目规划。归档不会自动触发，也不会复制全部results、图集或远端大目录；被引用的大产物仍通过原artifact索引定位。清理仅按项目既定保留策略处理可重建缓存，先检查引用与在途任务；仍需保留证据的产物不能为了节省本地空间被误删为“无用”。

最终交付列出：本地已有小结果、仍在执行端的大产物、未核实/缺失项、来源与配置、当前结论、未解问题、下一步及续接入口。“没有下载全量结果”可以是正确完成状态。

报告来源检查额外跟随显式引用的项目内小型JSON/Markdown/文本/CSV/TSV/YAML文件一层，最多200文件、单文件2MiB、合计16MiB；不递归扫数据。缺失或超限未检查会在doctor及页面提示，文件同长度改写也可检测。远端、非文件定位和外部本地根不因此获得内容核验；不为通过检查下载大产物。完整来源核验仍由项目adapter负责。

报告直接输入的结构化记录和发布清单每个最多 2 MiB，接入等入口另有更小上限时沿用各自约定。超限时原数据保留在原处，提供小型汇总及引用。引用本次生成的报告会提示改用原始证据，避免将报告当作自身的独立依据。发布完成前按本次生成内容核对文件，归档前再核对报告对应的摘要、问题、计划和结论。手工续接与决策记录按归档当时的内容保存。
