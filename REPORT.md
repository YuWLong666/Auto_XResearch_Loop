# Using Explainability to Design Controlled Experiments in Auto XResearch Loop

**WenlongYu**  
Singapore Management University  
Technical report · 14 December 2026

[English](#english-report) · [中文报告](#中文报告) · [Reproduce the results / 复算](#reproduction) · [BibTeX](#citation) · [Reproduction script](scripts/xai_demo.py)

## English report

### Abstract

A candidate classifier corrects four errors and introduces two. Should a research system spend its next trial tuning that candidate, confirming the improvement, or investigating a regression? This report describes how Auto XResearch Loop turns such a decision into a testable question. It separates task performance from explanation quality, tracks the units behind both estimates, and proposes a comparison that could change the decision.

In a synthetic example, accuracy increases by 16.67 percentage points overall and falls by 50 points in a designated group. Both new errors come from one subject. In a separate synthetic example, two activation differences persist across eight matched units. The first result motivates replication. The second motivates a controlled intervention. Neither example establishes a mechanism or measures gains from deploying the system.

### 1. A decision the next experiment can change

A research loop can improve a headline metric by repeatedly selecting on the same validation data. This makes it difficult to tell whether the method generalizes. The workflow therefore starts by recording the target population, metric, comparison, tolerable subgroup loss, independent unit, budget and confirmation split. A slice discovered during exploration stays exploratory until it is tested on fresh units.

| Stage | Evidence inspected | Decision recorded |
|---|---|---|
| Intake | Existing runs, evaluation protocol, permissions and budget | Which comparisons are admissible? |
| Diagnosis | Matched predictions, missing pairs, costs and affected groups | Is the observed change worth investigating? |
| Explanation | A failure pattern, a competing explanation and adequate controls | What observation would distinguish them? |
| Planning | Prior attempts, remaining resources and a held-out design | Run a control, replicate, narrow the claim or stop |
| Review | Actual receipts, counterexamples and unresolved risks | Retain, revise or reject the claim |

The [event planner](scripts/role_flow.py) returns actions to the host. The default [interpretability director](references/xai_director.md) can use prior evidence, request a focused literature search, and propose tests to the research director, planner and engineer. The host handles delegation. The [campaign controller](scripts/campaign.py) calls approved execution adapters and preserves job identities. A [monitor](references/assurance.md) reviews operational alerts, while scientific review addresses major changes and final claims.

The system can revisit a method when evidence changes. A proposed change in how it selects explanation methods is tried against the previous policy and reviewed on held-out cases before adoption. A quota interruption leaves unresolved jobs to be reconciled before resubmission. Unattended operation requires an available controller and model service. Review suggestions and dashboard drafts carry no permission to launch work.

### 2. Paired predictions and explanation scores

The [first synthetic table](examples/xai_compare/pairs.csv) contains two images for each of six subjects. Both models use a positive-class threshold of 0.5, including equality. For each image with both predictions, score a repair as +1, a newly wrong prediction as −1 and unchanged correctness as 0. The change in accuracy is

$$
\Delta A = \frac{N_{\mathrm{repaired}}-N_{\mathrm{newly\ wrong}}}{N_{\mathrm{paired}}}.
$$

The [comparison tool](scripts/xai_compare.py) independently pairs precomputed fidelity scores. Fidelity here is a synthetic scalar on a common scale where higher is better. The table supplies its values directly. A real study must specify what output is being explained, which reference or intervention defines fidelity and how scores are normalized.

**Table 1. Candidate minus baseline on the same observations.** Accuracy changes are in percentage points (pp). Fidelity differences use the original score scale.

| Slice | Subjects | Correct before → after | Fixed / newly wrong | Δ accuracy [95% interval], pp | Δ fidelity (pairs) |
|---|---:|---:|---:|---:|---:|
| Overall | 6 | 8/12 → 10/12 | 4 / 2 | +16.67 [−33.33, +66.67] | +0.0727 (11/12) |
| standard | 4 | 4/8 → 8/8 | 4 / 0 | +50 [0, +100] | +0.0286 (7/8) |
| critical | 2 | 4/4 → 2/4 | 0 / 2 | −50 [−100, 0] | +0.1500 (4/4) |

Across all images, both precision and recall rise from 4/6 to 5/6. Four of the twelve images improve, six retain the same correctness and two regress. The overall fidelity change has a 95% interval of [−0.0111, +0.1333]. One missing candidate score reduces its denominator. The missing pair contributes no assumed value.

**Uncertainty.** The unit of measurement is an image. The unit of resampling is a subject. Each of 1,000 bootstrap replicates draws subjects with replacement, retains their paired observations, and recomputes the mean over the sampled images. The seed is 42. Intervals use the 2.5th and 97.5th percentiles. This follows the logic of [cluster resampling](https://doi.org/10.1111/j.1467-9868.2007.00593.x). With only six subjects, the intervals are descriptive and sensitive to the sample. They do not adjust for post hoc searches across groups.

**Sensitivity to individual subjects.** We repeated the calculation six times, omitting one subject each time. The overall accuracy change ranges from 0 to +40 pp. In the critical group, omitting the subject with both new errors yields 0 pp. Omitting the other subject yields −100 pp. The two subjects each show a fidelity gain of 0.15, so a bootstrap of those two values has no spread. This says little about variation in a new population.

**Decision.** Defer adoption. Check the labels and preprocessing of the two affected observations, freeze the criterion for acceptable loss, then repeat the comparison on new subjects. If the critical-group evidence remains too sparse, retain an unresolved subgroup risk in the conclusion. The objective is an improvement over a defined population, with individual harms still visible.

### 3. What activation differences can establish

The [second table](examples/xai_probe/activations.csv) is independent of Table 1. Its unit identifiers cannot be joined to the subjects in the first example. The [activation probe](scripts/xai_probe.py) compares false positives (FP) with true negatives (TN) among observations with the same true class. For each unit with both outcomes, compute the mean FP activation minus the mean TN activation. Average the resulting differences with equal weight per matched unit. A unit with multiple false positives still contributes one difference.

**Table 2. Within-unit differences for eight of nine eligible units.**

| Exported activation | Mean FP − TN | Positive / zero / negative | Two-sided p | Holm-adjusted p |
|---|---:|---:|---:|---:|
| `feature_background` | +0.50 | 8 / 0 / 0 | 0.0078125 | 0.0234375 |
| `neuron_07` | −0.25 | 0 / 0 / 8 | 0.0078125 | 0.0234375 |
| `concept_control` | 0 | 4 / 0 / 4 | 1 | 1 |

The test enumerates all 256 sign patterns for the eight nonzero differences in each column. It assumes independent units and [sign symmetry under the null](https://pmc.ncbi.nlm.nih.gov/articles/PMC4010955/). [Holm adjustment](https://www.jstor.org/stable/4615733) covers the three columns in this contrast. It cannot account for searching many layers, checkpoints or contrasts before choosing the table. The unmatched unit remains in the coverage denominator. No activation confidence interval is estimated by this tool.

**Competing explanations.** Background sensitivity could increase false positives. Acquisition conditions could also change both background activation and predictions. Matching by unit reduces some differences between units but leaves variation in conditions within a unit. The activation association justifies a follow-up test. It cannot explain the errors in Table 1.

### 4. A proposed next experiment

The following protocol is a design proposal. It has yet to be run.

1. **Freeze the comparison.** Preselect an unseen set of independent units, the model version, threshold, target region, minimum useful effect, acceptable loss in recall and compute limit. Include eligible negatives regardless of outcome. Selecting only known false positives would prevent estimation of the false-positive rate.
2. **Create matched inputs.** For each observation, compare the original, a background edit that preserves the target label and a sham edit of comparable size and intensity. Check that editing does not alter the semantic label. Predefine how invalid edits will be counted.
3. **Measure the response.** Use the difference in false-positive rate between the targeted and sham edits as the primary contrast. Report recall on positives, group effects, edit failures and any change in activation separately. Preserve alignment across conditions when resampling units.
4. **Specify a falsifier.** If both edits change predictions similarly, or only the activation changes, the result weakens the background-specific account. If uncertainty remains large, report inconclusive evidence. If the targeted effect replicates and guardrails hold, test a background-focused training change against the original training recipe on independent data.

Choice of explanation method depends on model access. Input perturbations can test a black box. Gradient access permits [Integrated Gradients](https://proceedings.mlr.press/v70/sundararajan17a.html), and labeled concepts and internal representations can support [TCAV](https://proceedings.mlr.press/v80/kim18d.html). Apply [randomization checks](https://proceedings.neurips.cc/paper/2018/hash/294a8ed24b1ad22ec2e7efea049b8737-Abstract.html) when interpreting saliency maps. These methods require project-specific adapters. The distributed tools work directly with predictions and exported scalar activations.

### 5. Scope of the evidence

The [validation record](VALIDATION.md) documents 297 passing regression tests for the implementation used here. The tests cover program behavior, including import consistency, routing and recovery. Both examples use synthetic data. The report makes no estimate of accuracy gains, time saved or reduced GPU cost on real research projects. Evaluating those claims would require independent projects, equal budgets, prespecified outcomes and a comparison against an alternative planning procedure.

[Open the bilingual demo](docs/index.html) · [Reproduction instructions](#reproduction) · [Cite this report](#citation)

## 中文报告

### Auto XResearch Loop 中基于可解释性分析的对照实验设计

**WenlongYu**  
Singapore Management University  
技术报告 · 2026 年 12 月 14 日

**摘要**　候选模型修复了四个错误，同时引入两个新错误。如果只剩一次试验机会，应该继续调参、确认总体增益，还是调查局部退化？本文介绍 Auto XResearch Loop 如何把这一取舍转化为可检验的问题。系统分开估计任务性能与解释质量，追踪每项估计背后的独立单位，并为下一轮提出能改变研究判断的对照。

第一组合成数据中，准确率总体提高 16.67 个百分点，关键组却下降 50 个百分点。两次新增错误来自同一位模拟受试者。另一份独立合成表中，两个激活信号在八个匹配单位上呈现一致的变化方向。前者提示需要独立复验，后者提供值得干预的候选因素。两项演示都没有验证真实项目中的性能收益。

### 一、先明确哪种结果会改变决定

反复根据同一批验证样本选择模型，容易高估方法的推广能力。接入项目时需要记录目标群体、评价指标、基线、可容忍的关键组损失、独立单位、资源预算和确认集。在开发集临时发现的切片，需在新单位上确认后再用于支持推广结论。

| 环节 | 审阅材料 | 需要留下的决定 |
|---|---|---|
| 项目接入 | 既有运行、协议、授权与预算 | 哪些实验可以公平比较 |
| 性能诊断 | 配对预测、缺失情况、成本与受损群体 | 观察到的变化是否值得追查 |
| 解释分析 | 失败模式、竞争解释与对照 | 哪一项观察可以区分这些解释 |
| 规划实验 | 历史尝试、剩余资源与独立确认方案 | 补对照、复验、缩小主张或停止 |
| 结果复核 | 实际回执、反例与未决风险 | 保留、修改或放弃当前判断 |

[事件规划器](scripts/role_flow.py)把动作返回宿主。默认启用的[可解释性负责人](references/xai_director.md)可以复用历史证据、提出查新任务，并向研究总控、规划和工程角色提供实验设计。宿主负责实际委派，[活动控制器](scripts/campaign.py)通过获准的适配器执行任务，并保留作业身份。[运行监控](references/assurance.md)负责告警复核，重大方向变化和最终主张另交科学审计。

当证据变化时，可以调整方法选择策略。新策略先与旧策略对照试行，再用留出案例决定采纳或回退。遇到模型额度中断，先核对未决作业和已有回执，再决定是否补交。无人值守运行依赖可用的常驻控制器和模型服务。看板草稿与审阅建议不授予执行权限。

### 二、成对比较模型预测与解释质量

[第一份合成表](examples/xai_compare/pairs.csv)包含六位模拟受试者，每人两张图。两版模型均将正类分数大于等于 0.5 的样本判为阳性。对同时有两版预测的图像，错转对记 +1，对转错记 −1，正确性不变记 0。准确率变化等于修复数减新增错误数，再除以预测配对数。

[配对工具](scripts/xai_compare.py)另行配对预先计算的解释忠实度。这里的忠实度是合成表给定的标量，两版共用尺度，分数越高越好。真实研究要明确被解释的输出、衡量忠实度的参考输入或干预方式，以及分数的归一化规则。

**表 1　相同观测上候选模型与基线的差异。** 准确率差以百分点表示，忠实度差保留原分数尺度。

| 范围 | 受试者数 | 答对数量变化 | 修复 / 新增错误 | 准确率差 [95% 区间] | 忠实度差（配对覆盖） |
|---|---:|---:|---:|---:|---:|
| 总体 | 6 | 8/12 → 10/12 | 4 / 2 | +16.67 [−33.33, +66.67] | +0.0727（11/12） |
| standard | 4 | 4/8 → 8/8 | 4 / 0 | +50 [0, +100] | +0.0286（7/8） |
| critical | 2 | 4/4 → 2/4 | 0 / 2 | −50 [−100, 0] | +0.1500（4/4） |

总体精确率与召回率都从 4/6 提高到 5/6。十二张图中，四张改善、六张正确性不变、两张退化。总体忠实度差的 95% 区间为 [−0.0111, +0.1333]。候选模型有一条忠实度缺失，因而只有十一对参与计算，缺失值未用零代替。

**如何估计不确定性。** 评价单位是图像，重采样单位是受试者。按[整簇重采样](https://doi.org/10.1111/j.1467-9868.2007.00593.x)的思路，每轮有放回地抽取受试者，保留抽中受试者的全部配对观测，按抽中的图像重新计算均差。随机种子为 42，重复 1,000 次，取 2.5% 和 97.5% 分位数。只有六名受试者，区间主要用于描述当前样本的波动，也没有校正事后筛选多个切片的影响。

**逐一留出受试者。** 每次移除一位受试者后重新计算，总体准确率增幅介于 0 至 40 个百分点。关键组只有两人。若移除发生两次新增错误的那位，组内准确率差为 0。若移除另一位，则为 −100 个百分点。两人的忠实度均差恰好都是 +0.15，因此只对这两人重采样不会出现波动，不能据此推断新群体也如此稳定。

**本轮决定。** 暂缓采纳候选。先检查两条受损观测的标签和预处理，冻结允许的损失幅度，再用新受试者复验。如果关键组证据仍然不足，应在结论里保留这项风险。优化目标可以是提高特定群体的获益概率，同时应保留发生退化的个体与条件。

### 三、激活差异能说明什么

[第二份合成表](examples/xai_probe/activations.csv)独立于表 1，两份表的单位编号不能关联。[激活探针](scripts/xai_probe.py)在真实阴性样本中比较误报（FP）与真阴性（TN）。先在同一单位内分别取 FP 和 TN 的平均激活，再把两者相减。对有两种结果的单位等权平均，因此同一个单位出现多条误报也只贡献一个差值。

**表 2　九个符合条件的单位中，八个完成匹配。**

| 激活列 | 平均 FP − TN | 正差 / 零差 / 负差 | 双侧 p 值 | Holm 校正后 p 值 |
|---|---:|---:|---:|---:|
| `feature_background` | +0.50 | 8 / 0 / 0 | 0.0078125 | 0.0234375 |
| `neuron_07` | −0.25 | 0 / 0 / 8 | 0.0078125 | 0.0234375 |
| `concept_control` | 0 | 4 / 0 / 4 | 1 | 1 |

每列有八个非零差值，可穷举全部 256 种符号组合。检验要求单位独立，且零假设下[差值符号可交换](https://pmc.ncbi.nlm.nih.gov/articles/PMC4010955/)。[Holm 校正](https://www.jstor.org/stable/4615733)覆盖本次比较的三列。如果此前筛选过大量层、检查点或对照，该校正并未覆盖这些选择。未匹配单位保留在覆盖率分母中。当前探针未估计激活差异的置信区间。

**竞争解释。** 模型可能依赖背景而发生误报，也可能是采集条件同时改变了背景激活和预测。按单位匹配可以减弱部分单位之间的差异，单位内部的环境差异仍可能存在。由此可以提出待验证的干预假设，不能用这张独立表解释表 1 的两次新增错误。

### 四、下一次实验怎样区分两种解释

以下为待执行的研究设计。

1. **冻结比较方案。** 预先确定新的独立单位、模型版本、阈值、目标区域、最小有用效应、召回率可接受损失与算力上限。纳入所有符合条件的阴性样本。如果只挑已知误报，无法估计误报率。
2. **建立匹配对照。** 对同一观测保留原输入、保持目标标签不变的背景编辑，以及尺寸和强度相近的假编辑。核对编辑前后语义标签，事先规定无效编辑如何计数。
3. **测量主要终点。** 主要比较目标编辑与假编辑的误报率差。同时报告阳性样本召回率、关键组变化、编辑失败率和激活变化。按独立单位重采样时，保持各条件下的同一观测对齐。
4. **写明否证条件。** 如果两种编辑对预测的影响相近，或仅激活改变，背景特异性解释就受到削弱。区间过宽时保留不确定结论。只有在目标效应可复现且满足预设约束时，才安排背景相关的训练改动，与原训练方案在独立数据上对照。

具体方法取决于模型访问能力。黑盒模型可先做输入扰动。开放梯度时可接入[积分梯度](https://proceedings.mlr.press/v70/sundararajan17a.html)，有带标签的概念样本和中间表征时可评估 [TCAV](https://proceedings.mlr.press/v80/kim18d.html)。用显著图支持判断时，应加入[随机化检查](https://proceedings.neurips.cc/paper/2018/hash/294a8ed24b1ad22ec2e7efea049b8737-Abstract.html)。这些方法需要项目适配，随附工具直接处理预测表和已导出的标量激活。

### 五、验证范围与局限

[验证记录](VALIDATION.md)记载了本报告对应实现的 297 项回归测试，覆盖导入一致性、动作安排和中断恢复等程序行为。两项示例均使用合成数据。本文未估计真实科研项目的精度收益、研究时间节约或 GPU 成本降低幅度。要评价这些收益，需要在多个独立项目上固定预算和终点，并与另一种实验规划流程对照。

## Reproduction

**Reproduce Tables 1 and 2 and the leave-one-subject-out check.** Run the block below from the repository root on Linux or macOS with Python 3.10+ and a time zone database. The program reads both synthetic tables, creates temporary projects, imports the diagnostics and checks the rendered report. It does not submit training jobs. The final calculation assumes the complete binary predictions in this fixture.

**复算表 1、表 2 与逐一留出分析。** 在仓库根目录执行下方命令。使用 Linux 或 macOS、Python 3.10 以上版本（含 3.10）及可用的时区数据库。程序只读取两张合成表，在临时项目内导入诊断并核对渲染结果，不提交训练作业。最后一段计算仅适用于本例完整的二分类预测。

```sh
python3 -B scripts/xai_demo.py
python3 -B - <<'PY'
from pathlib import Path
import csv, sys, tempfile

sys.path.insert(0, "scripts")
from xai_demo import generate

with tempfile.TemporaryDirectory() as tmp:
    comparison, probe = generate(Path(tmp))
for row in comparison["paired_evidence"]:
    print(row["population"], row["metric"], row["effect"]["estimate"],
          row["interval"]["lower"], row["interval"]["upper"])
for row in probe["activation_contrasts"]:
    print(row["column"], row["matched"], row["eligible"],
          row["mean_difference"], row["p_adjusted"])

with open("examples/xai_compare/pairs.csv", encoding="utf-8", newline="") as f:
    data = list(csv.DictReader(f))

def correct(row, key):
    return int((float(row[key]) >= 0.5) == bool(int(row["label"])))

for group in ("all", "critical"):
    rows = [r for r in data if group == "all" or r["group"] == group]
    for held_out in sorted({r["independent_id"] for r in rows}):
        keep = [r for r in rows if r["independent_id"] != held_out]
        gain = sum(correct(r, "score") - correct(r, "baseline_score") for r in keep)
        print(group, held_out, round(100 * gain / len(keep), 2), "pp")
PY
```

To inspect individual slices, download [the standalone HTML file](docs/index.html) and open it locally. For the complete project workflow, see the [English instructions](README.md#reproduce-the-example) or [中文说明](README.zh-CN.md#从零复算示例). The [reproduction script](scripts/xai_demo.py) uses the bundled synthetic data. Record the commit you run alongside your results.

## Citation

**Suggested citation / 建议引用**

WenlongYu (2026). *[Using Explainability to Design Controlled Experiments in Auto XResearch Loop](https://github.com/YuWLong666/Auto_XResearch_Loop/blob/main/REPORT.md).* Technical report, Singapore Management University.

[Download BibTeX](CITATION.bib) · [Citation File Format](CITATION.cff)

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
