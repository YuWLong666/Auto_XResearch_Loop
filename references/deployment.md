# 开放环境适配与能力验收

首次部署、迁移宿主、换模型/任务或新增诊断工具时读取。目标是把通用证据规则映射到当前环境；已有配置、命令和账本优先，不为接入重新建设整套平台。

## 读取与覆盖

先读项目AGENTS、配置、runner、结果格式、数据访问与已有授权。参考实现新增可选`configs/deployment.json`；旧项目没有它仍能render。`init --apply`仅补缺失文件，不覆盖已有值、不改变项目采用版本。已有等价配置可用映射文档引用，不强制迁移。

有效配置按：参考缺省（仅用于新文件/缺失整份文件）→ 项目deployment.json → research_system.json的`local_overrides.deployment`递归覆盖。字典按键合并；列表整体替换；null明确清空；未知扩展保留。运行级覆盖只能缩小诊断范围或使用已授权选择，不得自行改数据划分、主指标、授权或预算。实际运行保存展开后的配置及来源。

`python3 SKILL/scripts/project_system.py adapter-check --project-root PROJECT`只读输出有效配置及声明能力；不运行配置中的命令、不联网、不验证凭据。4.0用`declared_validated`列出声明了入口及回执的adapter，`ready`始终为空。Agent仍需实际验收；controller模式通过[campaign probe](runtime.md)核验当前配置与真实回执，不能把静态检查退出0解释成可以自动训练。

## 可替换的项目接口

| 配置区域 | 应从当前项目获取 |
|---|---|
| task | 分类/分割/检测/生成/时序等任务；评价与独立统计单位；正类、划分、阈值策略与指标实现引用 |
| environment | 本地/SSH/容器/调度集群、CPU/GPU、依赖环境、数据访问说明；配置只放凭据引用 |
| adapters | prepare/submit/status/collect/reconcile/stop_dispatch；error_analysis/feature_activation/concept_activation/attribution/intervention；summary_import/feedback_register |
| diagnostics | 常规筛查频率、深度诊断触发策略、样本与算力上限、存储和预览输出约定 |
| interaction | offline_files或项目服务；收件通道、刷新方式、反馈注册适配器；实时对话未接通时明示离线 |
| roles | light/full/custom；实际可用模型、并发和成本继续引用项目原配置，不设第二份预算 |
| extensions | 领域特有指标、激活类型、概念字典、样本分组和工具协议；保留命名与版本 |

adapter登记status=not_configured/available/validated/unavailable/not_applicable，entrypoint_ref与validation_ref；后两种状态写reason和替代动作。可用不等于验收：先在当前设备与小样本检查输入输出、重复调用、预算与终点。执行层尤其验收unknown提交和中断恢复；诊断层验收坐标/样本ID/梯度路径/统计分母；结果导入核对原始指标与摘要一致。

以下按项目决定，不应成为全局强制：具体CAM算法、概念定义、模型层、聚类算法、固定阈值、GPU数量、随机种子、训练终点、最低增益、独立重复数、实时刷新周期。不能因为这些可配置就放弃来源、可比性、真实回执、负结果与测试集隔离。

## 能力缺口的降级

- 无梯度：采用可用的黑盒扰动/遮挡或输出错误分析；注明成本及其证据边界。
- 无概念模块：concept_activation可not_applicable；不能把任意特征通道自动命名成语义概念。
- 无逐样本预测：先用聚合指标定位缺口，在原授权内补导出；不从精选截图估算全体召回。
- 无GPU：可先分析已有预测与缓存激活；依赖新训练的计划保持待执行。
- 无独立Agent：执行自检并注明独立审计未完成；不伪造角色回执。
- 无后台：文件导出→receive→真实审阅→respond→render完成离线协作；其余执行交给现有runner。

light模式适合冻结方法族内的小波次：总控/分析可合并职责，底层用程序运行；关键方向或最终结论按宿主条件使用独立审计。full模式在高成本方向变化、解释冲突或确认阶段拆分分析/工程/文献与审计。逻辑权限保持不变，人数由项目选择；先前独立router规则在使用文献决策时仍适用，不强迫每次筛查调用全部角色。

## 部署完成的具体交付

保存路径映射、有效配置、能力表、未接通项和下一步适配动作。做一轮最小真实垂直验收：基线结果→错误筛查→失败模式与竞争解释→最小诊断/干预→可执行计划→实际结果回链；允许结果为负或证据不足。再测试一次中断恢复。报告软件检查、独立决策审阅、浏览器和真实执行分别是否完成。

生产adapter负责多文件一致发布：同一revision/manifest引用输入与产物，临时目录完整校验后切换快照；失败保留上一版。当前本包render仍是单文件替换；3.2增加report_manifest标记writing/complete并检查输入/输出一致性，可检测未完成发布和混版，不是多文件事务。引用存在也不保证支持主张，正式总结需核读原始来源；以当前指标实现复算关键结果，不只检查JSON字段。

存储根、采集上限和产物目录按[存储契约](storage_contract.md)接入；配置只含根位置/凭据引用，不保存密钥。大结果默认不下传，配置完整性检查不证明远端可达。

选择解释器时可在现有部署配置的 adapters 下登记项目自定义名称，例如 rule_fidelity、representation_spectrum 或 gradient_alignment。填写该工具实际支持的模型输入、层、目标、产物和小样本验收回执。多个 probe 可以共用一个已经验收的采集器。只回收配对计数、统计摘要、配置与少量代表性预览。[按研究问题选择方法](interpretability_methods.md)
