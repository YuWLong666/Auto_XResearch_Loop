# 简短编号、配置缩写与目录命名

以可定位、少歧义和不破坏既有记录为目标。先读取项目的编号/缩写登记，再补缺项；旧命名继续可解析，不为了统一风格重命名在途目录、数据或历史产物。

## 稳定ID与展示名分开

- 新短ID建议小写ASCII前缀+顺序号，如`r023`、`cfg008`；位数由项目规模决定，不把三位数当固定上限。ID在项目命名空间内唯一，分配归同一注册者；并发不能各自取“下一个号”。
- 需要可读标签时使用单下划线，时间可置尾，如`r023_cfg008_s111_2611301730`。时间格式与时区在项目登记；只有分钟时间不能保证唯一，同名时依靠稳定ID/attempt区别。
- 完整超参数保存在展开配置，不塞满文件名；只挑能帮助人区分的少数参数。分数、running/failed/best、最新等可变状态留在记录或展示标签，不能靠改名修改科学身份。
- 自动系统读取结构化字段，不反向解析缩写文件名作为真实配置。`lr1e-4`只能作展示，数值仍从cfg读取；同一cfg引用的内容改变须升配置版本，不静默覆盖。

## 建议词表

以下是缺少已有约定时的建议；部署时合并到项目现有registry/配置说明，记录含义、单位和适用位置，不建第二套编号服务。参考初始化提供`registry/naming.json`，使用`abbreviations`字典登记缩写含义，并记录单下划线、可选尾部时间与时区；已有文件不覆盖。它是命名模板，不是通用自动重命名器或完整命名校验器。若旧项目用`run`或`a`表达运行/尝试，可登记到`r`/`att`的别名映射而保留原路径；模板示例不证明这些别名已存在。

| 缩写 | 唯一语义 | 示例 |
|---|---|---|
| exp | 一次有边界的研究活动/实验批次 | exp001 |
| r | 一次科学运行的稳定ID | r023 |
| att | 同一run的一次执行尝试 | att002 |
| c / cfg / mat | 源码 / 展开配方配置 / 实验矩阵版本 | c004、cfg008、mat003 |
| prot / ds | 评价协议 / 数据集或划分版本 | prot002、ds004 |
| art | 产物索引ID | art037 |
| rev | 记录或小快照修订 | rev004 |
| iss / hyp / clm / pln | 问题 / 假设 / 结论 / 下一步计划 | iss003、hyp002、clm006、pln005 |
| dia / pat | 一次诊断 / 失败模式 | dia004、pat002 |
| trn / eval / diag | 训练 / 评价 / 诊断任务或目录 | eval |
| meta / ckpt / pred | 元数据 / checkpoint / 完整预测 | ckpt/ |
| feat / act / con | 特征 / 激活 / 概念记录 | act/ |
| fig / prev | 图表 / 有界预览副本 | prev/ |
| s / bs / lr / ep / wd | seed / batch size / learning rate / epoch / weight decay | s111、bs8 |

避免重复语义：`att`只表示attempt，`act`表示activation；`p`不要同时表示precision、protocol与plan。指标结构字段使用明确名`precision/recall/fpr`，图表可用P/R但必须带定义和评价单位。论文/方法已有缩写保留，不与上述ID前缀混用。

## 文件夹与文件

新项目可采用`runs/exp001/r023/att001/{meta,logs,ckpt,pred,feat,act,diag}`，不必每层重复长标签。执行元数据可用`meta/spec.json`、`meta/config_expanded.json`、`meta/result.json`和输出artifact ID列表；权威产物目录索引仍在既有registry或`registry/artifacts.json`，run内清单是来源/派生清单，不各自形成冲突的权威目录。

本地小聚合和预览可使用`results/summaries/r023/att001/metrics.json`、`results/figures/r023/att001/dia004/`。参考工具已有的`results/summaries/interpretability.json`等汇总入口保留，不因采用run级子目录而换名；adapter将所需小结果聚合到入口。

Summary_Plan现有`Methods/Experiments/Results/Problems/Next/History`及`CURRENT.md`等大小写保持不变。机器路径禁止仅靠大小写区分两个文件；新名称避免空格、冒号、斜杠、反斜杠、控制字符和`..`路径段。人类报告标题可以中文，文件路径保持简短。外部论文、官方权重原名可保留并通过artifact记录引用，不强行改名。

本地与执行端不要求绝对路径一样，但project/run/attempt/config/protocol/artifact引用必须一致。大小不同的缩略图或抽样表使用独立artifact ID并关联父产物；不能与原始全量产物共用身份。重试、配置变化、摘要修订分别登记，不能用一个“v2”混指三种变化。
