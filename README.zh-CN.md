# Auto_XResearch_Loop 5.5

**这是一个增强了可解释性分析的自动化科研流程，可作为 Codex 技能使用。** 给出目标、基线、执行环境和预算，它会结合配对错误、激活差异和文献中的相反结论，提出下一轮最值得做的实验。

[English](README.md) · **简体中文**　|　[版本变更](CHANGELOG.md) · [MIT 许可证](LICENSE) · [技术报告 · 中英双语](REPORT.md#中文报告) · [BibTeX](CITATION.bib) · [引用信息](CITATION.cff)

**作者**　WenlongYu　·　Singapore Management University

[看演示](#交互演示) · [安装](#安装说明) · [调用](#在-codex-中调用) · [30 种可解释性方法](#如何选择可解释性方法) · [复算](#从零复算示例) · [HTML 报告](#查看项目报告) · [自动化边界](#自动化到什么程度) · [引用](#引用)

## 分批调整实验

> 使用 $auto-research-loop。按批次或阶段评审已核验的开发集结果，遇到关键组损害提前复核。自动查找与当前解释相反的证据，提出能改变决策的最低成本对照，列出未提交实验中应保留、替换和撤下的项目及理由。

1. **定位失败模式。** 固定阈值，分别检查精确率和召回率，区分修复与新增错误，再看关键组和匹配对照。以提高获益概率为目标，允许个体反例，保留受损比例、缺失配对和不确定性。
2. **选择解释实验。** 默认启用可解释性分析负责人，优先检查受损组、对照缺口和覆盖不足。根据可访问的输入和工作量上限，可组合多种方法。激活差异用于提出假设，匹配干预用于检验假设，独立确认集留到最后。
3. **自动提出会影响决策的调研问题。** 优先处理指标冲突、反复失败和高成本决策。例如，解释忠实度提高但召回率下降，哪些研究在相近阈值下也发现这种现象？什么负对照能区分模型走了捷径和概率校准偏移？宿主可以复用已有精读记录，或检索原始研究，整理反证并提出本地验证。缺少访问条件时保留待查问题。

[证据评审](references/evidence_review.md) · [自动化调研](references/literature_decision.md) · [评审节奏](references/adaptive_planning.md) · [角色与交接](references/role_workflow.md)

**默认按批次和阶段评审。** `batch` 模式下，累计 5 个核实的开发集结果、5 项新增或修订的分析、指定批次收齐或阶段结束，任一条件满足即评审。结果和分析分别计数。`planning.mode` 可选 `stage` 只等批次或阶段边界，或 `live` 在有效证据变化时评审。风险可触发提前复核。宿主应用预览前核对权限和账本，保护在途任务、人工固定项和确认试验，新增实验先过审批和预算检查。

### 调节解释深度和调研节奏

在项目 `configs/research_system.json` 的 `local_overrides` 下添加下面的字段，或在现有用量快照顶层按本轮覆盖。示例假设执行端已核实有逐例预测、配对和组别。保留其他字段。

```json
{"evidence_review":{"profile":"deep","capabilities":["predictions","paired","groups"],"priority":"auto","literature_mode":"adaptive"}}
```

`flow-next` 返回的 `evidence_review` 列出优先顺序、方法、负对照、缺失输入、调研问题和反向检索建议。解释深度可选 `light / balanced / deep`，默认相对成本上限为 2 / 5 / 9。调研可选主动发现、阶段集中或人工登记（`adaptive / stage / manual`）。已有阶段记录后，批次模式也响应已核读证据的变化和撤稿。`replan` 会等待新问题或未完成的调研得到处理。查新和模型调用由已获授权的宿主执行。详见[完整交接流程](references/evidence_review.md)。

## 交互演示

**修复了 4 个错误，又新增了 2 个错误，应该采用新模型吗？** 这组虚构数据里，两次新增错误都发生在关键组，而该组的解释忠实度反而提高了。

[![点击查看中英文离线 HTML 文件，图中对比了整体与关键组的表现和不确定性](docs/review-zh.png)](docs/index.html)

[查看双语 HTML 文件](docs/index.html) · [配对预测表](examples/xai_compare/pairs.csv) · [激活表](examples/xai_probe/activations.csv)

GitHub 文件页显示 HTML 源码。点击 **Download raw file**，在浏览器打开保存的 `index.html`。已经下载源码时，直接双击 `docs/index.html`。数据、脚本和样式都在这一个文件中，离线可用，无需服务器、模型、GPU 或 GitHub Pages。

1. 切换到中文，点选 **critical**。4 个样本中有 2 个从正确变成错误。它们来自同一位模拟受试者，关键组总共只有两位受试者。
2. 切换到解释质量，观察关键组忠实度上升 0.15。总体少一对忠实度数据，因此两项指标的分母不同。
3. 切换到激活分析，对比背景特征、神经元和对照概念。这个示例来自另一份独立合成表，不能用它为第一份数据中的错误归因。

| 评价范围 | 基线答对 → 候选答对 | 修复 / 新增错误 | 准确率变化 | 忠实度均值变化 |
|---|---:|---:|---:|---:|
| 总体 | 8/12 → 10/12 | 4 / 2 | +16.67 个百分点 | +0.0727（11 对） |
| standard | 4/8 → 8/8 | 4 / 0 | +50 个百分点 | +0.0286（7 对） |
| critical | 4/4 → 2/4 | 0 / 2 | −50 个百分点 | +0.1500（4 对） |

**这轮先保留候选，暂缓采纳。** 按 6 位受试者成组重采样，总体准确率变化的 95% 区间约为 −33.33 至 +66.67 个百分点。先冻结关键组定义、阈值和可接受损失，再用新受试者复验。科研目标可以是提高总体或特定群体获益的概率，允许个体反例，同时必须报告受损比例和不确定性。

## 安装说明

需要 Linux 或 macOS、Python 3.10 及以上版本、`fcntl` 和时区数据库。两项分析工具使用 Python 标准库。如果 Codex 扫描 `~/.agents/skills` 且目标目录为空或不存在，可以执行下列命令。自定义宿主以实际扫描路径为准，参见 [Codex 技能目录说明](https://developers.openai.com/codex/skills/)。私有仓库需要相应的 GitHub 访问权限。

```sh
SKILLS_DIR="$HOME/.agents/skills"
mkdir -p "$SKILLS_DIR"
git clone https://github.com/YuWLong666/Auto_XResearch_Loop.git "$SKILLS_DIR/auto-research-loop"
cd "$SKILLS_DIR/auto-research-loop"
python3 -c 'import sys, fcntl, zoneinfo; print(sys.version)'
python3 scripts/xai_demo.py
```

也可从 **Code → Download ZIP** 下载。解压后将直接包含 [SKILL.md](SKILL.md) 的文件夹改名为 `auto-research-loop`，放入宿主扫描的技能目录。分发安装包可能已经有同名外层目录。保留 [scripts](scripts/)、[assets](assets/) 和 [references](references/) 的相对位置，重新加载宿主，确认能看到 `$auto-research-loop`。已安装时先核对在途活动和[更新规则](references/maintenance.md)。仅查看演示无需安装。

## 在 Codex 中调用

进入目标项目会话，复制下方提示词。目标和预算数值仅用于说明，按实际研究协议修改。提供连接别名和授权范围，凭据保留在已有凭据管理工具中。

```text
$auto-research-loop
先阅读当前项目、历史实验和已有账本。把还缺少的服务器别名、允许操作的工作目录、
基线和评估入口一次问清。主指标为验证集召回率，要求精确率至少 0.90，
关键组召回率下降不超过 2 个百分点。留出独立确认集。
本轮上限为 3 次试验、2 GPU 小时，预留 1 次确认。先给我预演。
权重、完整激活和逐样本预测全部保留在执行端。
```

已经有结果时可以直接提出研究问题。

```text
$auto-research-loop
按冻结的验证阈值比较 r002 和 r001，分开统计修复与新增错误。
用同一独立单位里的 FP 和 TN 检查背景激活差异。
给出能推翻当前解释的最小对照、成本和本地 HTML 审阅页。这轮不派发任务。
```

## 如何选择可解释性方法

[项目选法](scripts/xai_focus.py)从未解决问题和已核验的开发集证据出发。例如，整体准确率提高但关键组召回率下降，先查同组错误并复算配对损害。若神经元响应也有差异，再比较定向消融和等幅随机消融。只有聚合摘要时，先列需要补查的输入，保留与当前解释不符的样本。

[研究设计工具](references/xai_v5.md)可组合定位、语义、机制、稳定性、性能、捷径和优化七类目标。在[研究配置](examples/xai_v5/study.json)中声明可访问的输入和相对工作量上限。省略 `methods` 后，会优先覆盖更多目标，再降低总工作量和方法数。提供列表则按指定顺序选择。以下命令分别查看方法卡、生成方案和复核已有的[模拟记录](examples/xai_v5/evidence.json)。`plan` 不启动实验，`review` 不补造缺失结果。

```sh
python3 scripts/project_system.py xai-lab methods --method tcav
python3 scripts/project_system.py xai-lab plan --study examples/xai_v5/study.json
python3 scripts/project_system.py xai-lab review --study examples/xai_v5/study.json --results examples/xai_v5/evidence.json
```

### 30 种方法与关键对照

下面按任务表现、概念、可视化、干预、表征和优化排列。[方法库](assets/xai_methods.json)列出每项的输入、指标、步骤与适用限制。执行条件一栏说明仓库已经实现的部分。

- **表格**　[配对比较](scripts/xai_compare.py)可直接复算二分类错误转移、分组指标和准确率区间，另行配对已有忠实度分数。[盲评统计](scripts/xai_blind.py)汇总两份真实评分。盲法、人工判断和额外对照仍需项目提供。
- **PyTorch**　[可选函数](scripts/xai_torch.py)计算两种定位图、注意力传播、单一比例区域删除和概念方向导数。项目需提供张量、读出接口或概念向量，并自行实现完整曲线或重复拟合。
- **设计**　提供实验方案与结果复核，实际测量由项目评价器完成。另见[扩展方法](references/interpretability_methods.md)中的主成分分析、矩阵分解和因果假设检验。

| 方法 ID | 分析内容 | 执行条件 | 关键对照或检查 |
|---|---|---|---|
| `paired_effect` | 同样本配对收益 | 表格 | 同方案复现，按独立单位重采样 |
| `threshold_audit` | 阈值与错误代价 | 设计 | 原阈值与同约束基线 |
| `calibration` | 概率校准与置信度分解 | 设计 | 原始概率与固定阳性率模型 |
| `slice_audit` | 关键子组和反例审计 | 表格 | 组内基线与等规模随机组 |
| `rule_slice` | 浅规则与局部决策复核 | 设计 | 单特征阈值与等覆盖随机切片 |
| `label_alignment` | 概念与已有属性标签对齐 | 设计 | 组内置换，缺失标签保留为未知 |
| `human_review` | 属性盲评与决策效用 | 表格 | 无解释条件，核对真实独立盲评 |
| `paraphrase` | 概念改写稳定性 | 设计 | 重复原词与无关改写 |
| `matched_random` | 语义与匹配随机方向对照 | 设计 | 匹配容量、步数和初始化 |
| `concept_map` | 空间概念激活图 | 设计 | 同图平移对照与中心先验 |
| `gradcam` | Grad-CAM 梯度加权定位 | PyTorch | 打乱梯度通道或切换目标 |
| `hirescam` | 逐位置激活乘梯度 | PyTorch | 同目标梯度加权图与位置打乱 |
| `rollout` | 注意力逐层传播 | PyTorch | 打乱有效位置并保留掩码 |
| `integrated_gradients` | [积分梯度](https://proceedings.mlr.press/v70/sundararajan17a.html) | 设计 | 更换参考输入并比较输入乘梯度 |
| `saliency_sanity` | 解释图模型依赖检验 | 设计 | 参数随机化与未经修改的重复推理 |
| `deletion` | 删除与插入曲线 | PyTorch | 低响应、等面积随机区域和原值写回 |
| `permutation` | 条件置换重要性 | 设计 | 恒等置换与无关特征组 |
| `channel_ablation` | 单通道和成组消融 | 设计 | 匹配层、数量与尺度的随机通道 |
| `concept_correction` | 概念纠正和传播 | 设计 | 等幅随机编辑和反向编辑 |
| `activation_patch` | 配对激活替换 | 设计 | 自身写回与等强度随机替换 |
| `tcav` | [概念向量方向敏感性](https://proceedings.mlr.press/v80/kim18d.html) | PyTorch | 训练侧拟合，留出验证与随机标签 |
| `activation_atlas` | 最大激活单元图册 | 设计 | 匹配来源的低响应案例与随机单元 |
| `sae_audit` | 稀疏自编码器单元审计 | 设计 | 原路径、完整重构与同频随机删除 |
| `linear_probe` | 冻结表征的线性探针 | 设计 | 打乱训练标签与仅来源变量探针 |
| `cka` | 配对表征的线性 CKA | 设计 | 打乱样本配对与同层重复 |
| `loss_conflict` | 多目标梯度冲突诊断 | 设计 | 使用相同批次和训练步数重跑主目标 |
| `checkpoint_drift` | 检查点漂移与训练阶段回放 | 设计 | 重复固定检查点并匹配训练步数 |
| `low_rank` | 权重更新谱与低秩替代 | 设计 | 完整更新、零更新与同秩随机子空间 |
| `robustness` | 语义保持扰动与反事实配对 | 设计 | 恒等、无关和任务相关变换 |
| `cost_frontier` | 性能与资源开销的联合审计 | 设计 | 同硬件比较原模型、仅采集和完整分析 |

**直接分析已导出的激活** [激活探针](scripts/xai_probe.py)读取特征、神经元或概念的标量列，先算独立单位内的均差，再做双侧符号翻转检验与多列 Holm 校正。它不需要加载模型。相关性、定位准确性、解释忠实度和干预收益应分别报告。

**激活分析示例** 9 个符合条件的单位中，8 个同时出现 FP 和 TN。按单位等权计算，背景特征平均高 0.50，`neuron_07` 平均低 0.25，对照概念均差为 0。前两列的校正后 p 值均为 0.0234375。符号翻转要求单位独立且零假设下差值符号可交换。未匹配单位、选择偏差和混杂都会影响解释。要查漏报，换一个分析 ID，传入 `--contrast FN` 比较 FN 与 TP。[探针假设和对照](examples/xai_probe/README.md)

## 从零复算示例

`examples/demo_project` 保留 4.0 历史快照。如需刷新已有演示，请在副本上执行 `render`。也可以在技能根目录运行以下命令，创建隔离临时项目，复制两张**合成表**，逐条预览和导入分析，读取审阅建议，生成并检查看板。最后一行打印可打开的 HTML 路径。整段不提交科研任务。

```sh
(
set -e
DEMO=$(mktemp -d)
python3 scripts/project_system.py init --project-root "$DEMO" \
  --project-id demo_research --example --apply
cp examples/xai_compare/pairs.csv examples/xai_probe/activations.csv "$DEMO/results/summaries/"

python3 scripts/xai_compare.py --input "$DEMO/results/summaries/pairs.csv" \
  --project-id demo_research --example --run-id r002 --baseline-run-id r001 \
  --analysis-id dia002 --source-ref results/summaries/pairs.csv \
  --split-role development --threshold 0.5 --threshold-selected-on demo_protocol \
  --unit image --independent-unit subject > "$DEMO/dia002.json"

python3 scripts/xai_probe.py --input "$DEMO/results/summaries/activations.csv" \
  --project-id demo_research --example --run-id r002 --analysis-id dia003 \
  --source-ref results/summaries/activations.csv \
  --split-role development --contrast FP > "$DEMO/dia003.json"

for id in dia002 dia003; do
  python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/$id.json"
  python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/$id.json" --apply
done
python3 scripts/project_system.py xai-brief --project-root "$DEMO"
python3 scripts/project_system.py flow-next --project-root "$DEMO" --event results
python3 scripts/project_system.py render --project-root "$DEMO"
python3 scripts/project_system.py doctor --project-root "$DEMO"
echo "$DEMO/htmls/research_system/interpretability.html"
)
```

<details>
<summary><strong>展开查看真实数据的输入格式与核验规则</strong></summary>

- 先登记真实运行。替换项目、运行、划分、评价单位与协议参数。真实数据去掉 `--example`，证据改变后使用新分析 ID。比较前固定阈值。
- [配对 CSV](examples/xai_compare/pairs.csv) 需要唯一的 `sample_id`、可重复的 `independent_id`、二元 `label`、范围为 [0,1] 的 `baseline_score` 和 `score`。可增加 `group`，以及成对的 `baseline_fidelity` 和 `fidelity`。缺失分数留空。内置工具最多处理 2 MiB、10,000 行样本、16 个组，另有重采样计算上限。复杂设计或更大输入用项目评价器。[完整规范](references/xai_compare.md)
- [激活 CSV](examples/xai_probe/activations.csv) 需要 `sample_id`、`independent_id`、`outcome`、`is_example`，另加 1 至 16 个以 `feature_`、`neuron_` 或 `concept_` 开头的有限数值列。单表固定运行、阈值和划分。其他任务需另行定义评价单位和对照。
- 在有权处理原始观测的执行端计算，仅导入小型 JSON。`matched_local_csv` 表示第一条引用的本地 CSV 与记录的 SHA-256 一致。`reference_only` 表示仍需复核来源。两者均不能证明统计设计正确。小组名和少量聚合值也可能泄露身份。
- `xai-import` 默认预览单条记录，`--apply` 才写入。重复导入相同记录不会新增副本。遇到 ID 冲突、计数矛盾或本地摘要不符，先查清原因。写入后重新生成报告。

</details>

## 查看项目报告

| 科研项目内的路径 | 用途 |
|---|---|
| `htmls/research_system/index.html` | 进入实验、文献、复现、反馈和规划页面。 |
| `htmls/research_system/interpretability.html` | 选择分析，查看覆盖、组别变化、区间和激活列，把证据带入草稿。 |
| `results/summaries/interpretability.json` | 读取诊断记录及来源。 |
| `Summary_Plan/CATALOG.md` | 查找结果、待解决问题、下一步和历史。 |
| `registry/artifacts.json` | 通过引用定位远端产物，避免复制大文件。 |

完整项目看板目前以中文为主，需保留同目录的脚本等文件。独立演示支持中英文切换。在项目页点选具体组别或激活列，带入下一步对照，补充意见后导出 JSON。`receive --draft FILE` 负责收件，`respond --response FILE` 记录实际审阅。页面点击不会授予运行权限。[反馈与采纳流程](references/planning_interface.md)

## 自动化到什么程度

1. **项目接入。** 宿主核对已有配置、项目目标、允许路径、执行器和预算，验证小任务能否回收。任务身份和成本由原项目账本管理。
2. **结果回传。** `flow-next --event results` 返回下一步动作，由宿主实际处理。默认启用 [xai_director](references/xai_director.md)，向研究总控提出取舍，向规划和工程角色提供实验规格。尊重项目关闭配置，单轮可用 `--skip-xai`。`xai-brief` 的 `diagnostic_triage` 优先提示受损组和证据缺口，决策前仍要阅读完整记录。
3. **动态调整。** 证据未变就复用上轮判断。新方法可能改变决策时，宿主可在允许联网的环境查阅原文，与廉价基线比较。选法策略先试行，再用留出材料决定采纳或回退。
4. **独立检查。** [运行检测角色](references/assurance.md)复核告警，科学审计角色审查重大转向和最终主张。无法独立委派时标明自检。命令行只返回动作和记录，不会自行启动模型、训练任务或常驻调度。
5. **停止与续接。** 遵守用户停止、截止时间、资源上限、预设停滞和候选耗尽条件。首次达标按协议独立确认。模型额度用尽时保留未决事项，核对已有回执。输入 `$auto-research-loop 继续` 后，在原授权和预算内恢复可继续的任务。跨会话无人值守依赖已接入的持续控制器与模型服务。

大型权重、原始激活和逐样本结果默认留在执行端。遵守[下载限额与存储契约](references/storage_contract.md)和[目录与命名规则](references/naming.md)。真实项目的报告、凭据和运行记录保存在原项目中。

## 验证和深入阅读

在仓库根目录执行。涉及浏览器脚本的测试另需 Node.js。第一条命令从合成数据重建并核对演示。维护者可用 `python3 scripts/xai_demo.py --write` 更新演示文件。

```sh
python3 scripts/xai_demo.py
python3 -B -m unittest discover -s scripts -p 'test_*.py' -q
```

[快速开始](QUICK_START.md) · [完整指南](GUIDE.md) · [角色交接](references/role_workflow.md) · [停止条件](references/runtime.md) · [额度恢复](references/model_recovery.md) · [看板说明](references/dashboard.md) · [验证记录](VALIDATION.md) · [版本变更](CHANGELOG.md)

## 引用

如在研究中使用本项目，请引用[技术报告](REPORT.md#中文报告)。[下载 BibTeX](CITATION.bib) · [GitHub 引用设置](CITATION.cff)。为便于复现，请在实验记录中另存所用代码的提交哈希。

> WenlongYu (2026). *[Using Explainability to Design Controlled Experiments in Auto XResearch Loop](REPORT.md).* Technical report, Singapore Management University.

```bibtex
@techreport{WenlongYu2026AutoXResearchLoop,
  author      = {{WenlongYu}},
  title       = {Using Explainability to Design Controlled Experiments in {Auto XResearch Loop}},
  institution = {Singapore Management University},
  type        = {Technical Report},
  year        = {2026},
  month       = dec,
  url         = {https://github.com/YuWLong666/Auto_XResearch_Loop/blob/main/REPORT.md}
}
```

本项目采用 [MIT 许可证](LICENSE)。
