# Auto XResearch Loop 5.5 快速开始

默认在接入、结果、反馈与阶段规划时[联合评审可解释性与调研证据](references/evidence_review.md)。5.5 的[解释实测与下一轮设计](references/xai_v5.md)包含 30 种方法、可执行工具和证据回收示例。

首次使用请先按[安装说明](references/installation.md)选择 Git 克隆、GitHub 源码 ZIP 或技能分发包。安装后，宿主调用名为 `$auto-research-loop`。下面的对话在目标研究项目中进行。

需要动态调整实验时可直接使用[分批评审](references/adaptive_planning.md)。

> 使用 $auto-research-loop。按阶段评审，一批收齐或进入下一阶段时再统一调整。比较所有相关结果、文献及解释证据，撤下无增量价值的未提交提案，补充最能区分失败原因的对照。沿用现有授权与预算。

## 选择入口

**首次接入项目**时，可以直接发送这段话。

> 使用 $auto-research-loop，在当前项目开启自动科研。先读已有代码、数据划分、评价协议和运行器。只向我询问还缺的服务器、目录、目标、资源和改动范围。验收连接与最小任务后，在约定的预算内设计实验、改码、执行、分析错误和特征、对比历史结果并复验。大产物保留在执行端，本地只收取限额内的小结果。

**已有活动**时，沿用原项目身份和账本。

> 使用 $auto-research-loop，读取本项目的 Summary_Plan/CURRENT.md 和原账本，先对账再续接。沿用原预算和截止时间，核查状态未知的任务，避免重复派发。

**需要跨会话运行**时，补充说明对持续控制器的要求。

> 请使用 controller 模式，接入并验收控制器和模型调用。启动后给我可查询的运行身份、账本位置、已用和剩余预算。

## 接入过程中会核对什么

1. 从项目代码和配置确认项目位置、服务器连接别名、执行端工作目录与研究目标。
2. 核对环境、设备、数据、权重和训练或评价入口。用最小任务验证实际执行和结果回收。
3. 确认实验与模型调用上限、GPU 时数、截止时间、改动范围、验收标准和独立确认计划。

已有信息和授权可以复用，无需手工填写整份 JSON。请只提供连接别名和凭据引用，勿在对话或表单里填写密码与私钥。当前会话可直接使用项目工具推进。无人值守运行还需要可持续的控制器和模型服务，启动状态以实际回执为准。详见[首次接入](references/onboarding.md)和[运行接口](references/runtime.md)。

## 先用虚构示例熟悉报告

可直接打开[演示项目主页](examples/demo_project/htmls/research_system/index.html)，查看问题、计划和可解释性报告。若想复算样本配对、子组变化和不确定性，按[配对比较示例](references/xai_compare.md)在临时目录运行。演示无需训练模型。

## 使用可选表单

若偏好结构化输入，在目标项目根目录运行下列命令。将 `SKILL` 换成实际安装路径。

```sh
SKILL="$HOME/.agents/skills/auto-research-loop"
python3 "$SKILL/scripts/project_system.py" onboarding-page --project-root "$PWD" --apply
```

打开项目中的 `htmls/research_system/onboarding.html`，把导出的答案交给 Agent。也可用 `onboard-wizard` 在终端输入。表单只收集信息。初始化、收件、报告和存储命令见[命令说明](references/installation.md)。

## 查找结果和续接记录

| 位置 | 内容 |
|---|---|
| `PROJECT_MAP.md`、`configs/` | 项目结构、来源、接入、资源与停止规则 |
| 项目原有账本 | 实际运行、预算、派发意图与回执 |
| `registry/`、`results/` | 产物索引、简短命名、小型聚合、分析和预览 |
| `Summary_Plan/` | 方法、结果、问题、计划、结论、历史与当前断点 |
| `htmls/research_system/` | 交互报告和分类目录 |

已有项目可沿用原目录映射。大数据、权重和激活留在执行端。详见[存储契约](references/storage_contract.md)和[命名约定](references/naming.md)。

额度中断后，在原项目对话中说 **“继续”**。Agent 会读取断点、核对模型与远端任务，恢复允许继续的工作，包括回收结果、分析和更新报告。额度不可用时保留等待状态，原预算和截止时间继续有效。参见[模型额度与恢复](references/model_recovery.md)。
