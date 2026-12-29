# 从论文到可核验复现

触发：基于论文/DOI/arXiv/PDF复现方法、重跑官方代码、核对表格结果。先复用本项目配置、已有源码和材料，原始产物均归当前project；不写进全局skill目录。复现是完整任务，不能在写出计划或仅导入模型后结束；有授权与可用工具时继续到实际结果、差值和问题解释。

## 1. 明确复现目标与材料

输入最低只需项目目录和论文入口。优先从论文、项目记录和当前对话获取目标表/图、官方代码、环境、远端目录、GPU和预算；只有影响执行且无法查到的项才问用户。没有具体表/图时，先识别论文主要结果的最小可验证范围，并明确列出覆盖和未覆盖内容。

区分三种模式：

| mode | 要做什么 | 不能据此宣称 |
|---|---|---|
| weights_eval | 使用作者提供的模型/权重执行评价 | 训练过程已复现 |
| train_reproduction | 按论文/对应代码配置重新训练并完整评价 | 只跑冒烟或只换官方checkpoint即算完成 |
| independent_implementation | 无官方代码时，按论文独立实现并评价 | 与作者内部实现完全相同 |

论文内容可用时先核读正文、附录、补充材料、相关图表和公式；记录版本、具体来源位置、代码和权重官方性。摘要足以定位论文，不足以填写训练细节。已有nature-reader来源映射优先复用；需要完整Paper Card时才调用nature-paper-card并遵循其全部约定，普通复现不强制生成16节阅读卡。

## 2. 形成“论文要求—代码实际—本次执行”对照

逐项提取数据版本/划分/样本数量、预处理与增强、骨干及初始化权重、训练阶段、层/宽度/模块位置、目标函数与各项权重、优化器及参数、学习率/调度/预热、batch及累积、epoch/step、精度、主种子/重复次数、checkpoint选择、测试流程、后处理、指标实现与宏/微平均。公式与代码冲突时保留两种来源，查发布说明或issue，再说明采用哪一版及影响。

数值与配置标verified/unknown/assumed/not_applicable，并附来源。未知保留未知；为跑通做的假设不写成作者设定。作者没有交代随机种子、环境或调参细节时，报告复现边界，不承诺逐位相同。不同表可能使用不同数据/配方，分别建任务或明确各claim条件。

原文结果是外部参照，复现基线是本项目实测，自己的方法是另一组run；三者分列。任务中的claims只登记指定原文目标，不将论文数值填进本地run冒充实测。

## 3. 代码、环境与资源接入

优先官方且与论文版本对应的源码/配置/权重，再考虑已验证第三方；无官方代码可以走独立实现。代码本地改、固定小版本同步远端；底层仅执行已登记CLI。兼容性修补与方法改动分别登记，先保持原方法逻辑。

沿用用户环境；确有冲突时评估最小兼容修补或隔离环境，不能无理由重装现有conda。记录Python、框架/CUDA、关键依赖、GPU、精度、实际展开配置与复现命令。人工发布号、获取日期和文件清单足以追踪本项目版本；不新增SHA/MD5要求，不把外部skill的指纹策略强加给用户。

数据、模型和checkpoint按项目配置放执行端；本地只存源码、配置、小图和汇总。检查现有数据/权重再决定下载；访问限制或缺失产物要具体说明。允许的下载/上传、预算及执行范围优先沿用现有授权，不能强制每一步重复确认。

## 4. 分阶段实际执行

在项目唯一runner登记，使用已有prepare/submit/status/collect/reconcile接口或实际可用命令；下列是阶段，不是本包假设存在的CLI：

1. 静态核对：真实入口、参数是否生效、依赖、数据读入与指标定义。
2. 最小真实冒烟：目标设备完成所需前向/反向、保存恢复、评价；速度与显存注明预热及计时范围。
3. 短程核验：小批次有效更新、loss与梯度、样本数、官方权重能否得到合理预测。短程结果不当论文完整结果。
4. 正式复现：按选定模式和完整协议运行，记录精确argv、环境、展开配置、进程/作业身份、原始日志和退出回执。不可用新种子/新阈值追分来替换原配方。
5. 完整评价：核对样本覆盖、宏/微聚合、异常退出，按需独立复算指标。
6. 原文对比与诊断：列指标值、差值、预算、协议差异及证据。差距先查数据/度量/预处理/权重/训练终点，再查训练动态和隐藏实现差异。

三层角色映射：顶层锁目标/资源与结论，中层提取方法、审阅配置和本地适配，底层部署/跑数/收集，审计核验来源与比较。宿主不允许多Agent时标单Agent执行，不伪造角色回执。网络或额度中断先用同一任务身份对账，不重发unknown任务。

## 5. 判断与后续创新

逐claim说明：未运行、冒烟通过、权重评测完成、完整训练完成、协议存在偏差、观察到数值差值、在事先容差内或超出容差。无需一概给“全部成功/全部失败”。容差来自项目预登记和合理随机波动，不能看到结果再放宽，也不能所有论文统一设1%。无独立重复时不称稳定复现。

主种子保留；作者多种子平均与本项目单种子可并列报告，但不能忽略统计口径差异。性能接近不自动证明机制正确；单次低分不等于作者结果不可信。复现结果、差异诊断、下一步分别回写Results、Problems、Next与PROJECT_CONCLUSIONS。

用户要求基于论文创新时，先保留已核验的原生复现记录，再进入现有自动科研矩阵；改进配方另建run，公平训练技巧需返还基线。必要的Grad-CAM/FP/FN分析按需开展。

## 6. 本包可运行接口

```sh
python3 SKILL/scripts/project_system.py paper-init --project-root PROJECT --paper '论文URL/DOI/PDF路径或题名' --paper-id pap001 --apply
python3 SKILL/scripts/project_system.py paper-check --project-root PROJECT --paper-id pap001
python3 SKILL/scripts/project_system.py render --project-root PROJECT
```

默认train_reproduction；可用`--reproduction-mode weights_eval`或`independent_implementation`。不带--apply只预览。paper-init一次创建或复用项目、生成RESEARCH_ENTRY、复现记录/计划和HTML；已有文件保留，重复任务幂等，同ID换论文/模式拒绝。已有项目ID自动读取，新项目默认目录名。此命令不下载、读懂论文或执行训练；这些由使用skill的实际Agent通过当前工具完成，不能停在初始化便声称任务完成。

输入权威：`Summary_Plan/Reproduction/pap001/reproduction.json`。派生：同目录PLAN.md（初始行动模板，后续人工维护）、REPORT.md（render生成），以及`htmls/research_system/reproduction.html`。实际run仍在原账本，摘要从summary.runs关联；本模块不创建第二个队列。

- paper：locator、title、version、material、source_refs；code：url、origin、release、local_path、source_ref。
- protocol：每字段{value,status,source_ref,note}；关键未知或assumed使protocol_ready=false。字段齐全是准备度，不是授权或成功证明。
- claims：id、label、source_ref、metric_key、paper_value、unit、direction、expected_scope、tolerance、tolerance_ref。fraction使用0–1，原文百分数需显式换算；source_ref定位表/图/行。
- comparisons：claim_id、run_id、assessment(matched/approximate/unresolved)、assessment_ref、deviations；匹配需真实复核。expected_scope与run.comparison_scope逐字段一致，指标定义、完整终点及来源齐全，才显示同条件差值。已知偏差仍列两方绝对值，但不称同条件提升。
- 若项目为该指标指定了 `comparison_keys`，论文和实测都需给出这些条件，布尔值不能代替数字。各目标单独判断，某个目标条件不全只影响该目标及任务整体准备度。共用协议仍有待核实项时，所有依赖该协议的目标都暂不比较。容差按登记值判断，零容差要求数值相等。
- command_refs：实际执行记录路径；deviations：本任务偏差；next_action：待推进动作。不要往命令记录放凭据。

paper-check只读；退出0代表所查协议字段齐全，退出1表示有待核实项，均不意味着GPU结果通过。render允许准备阶段缺项，但拒绝非法数值/悬空run等结构错误。

## 参考与取舍（2026-11-29）

- [ReproRun paper-reproduction](https://github.com/WUBING2023/ReproRun/blob/main/paper-reproduction/SKILL.md)：借鉴读论文、定位资源、环境、冒烟、正式运行与数值核对的阶段化流程。不继承固定6个Agent或仅Python完整路径，其测试声明未在本机复验。
- [fcys3258 paper-reproduction](https://github.com/fcys3258/paper-reproduction/blob/main/paper-reproduction/SKILL.md)：参考有代码/无代码分支和结果核验；不继承每阶段要求确认的交互方式。
- [KalarisLabs reproducibility-statement](https://github.com/KalarisLabs/research-agent-skills/blob/main/skills/reproducibility-statement/SKILL.md)：参考精确复现命令、环境/种子/计算成本和可追溯产物。它主要是报告/发布规范，不是通用执行引擎。
- 本机nature-paper-card/nature-reader用于来源与证据，autonomous-research用于已有执行器接入。只在实际调用时加载相关skill，不将文献阅读流程冒充实验复现。
