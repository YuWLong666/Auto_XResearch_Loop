# 5.5　从解释问题到下一次实测

## 1　先明确希望改变哪项决定

把“模型为什么进步”拆成可分别推翻的问题。优先取能在同批样本上区分两种原因的廉价探针。怀疑标签泄漏、基线不一致或预测重算错位时，先修测量。若只要查看进度，复用已有回执。

|问题|先做什么|追加的反证|结果影响的决定|
|---|---|---|---|
|性能是否有用|同模型、同划分、同种子配对，报告原数值与差|按来源重采样，留一组，查相反样本|先修评测、扩大覆盖或冻结候选|
|看向何处|梯度图、激活图与真实区域相交|相同尺度的置换图、中心先验、平坦图、低响应区|选层，区分边缘、背景和目标|
|概念是否说对|盲评或分级标签、组内置换和同类干扰|比较预测区域与真值区域，标出无法映射的病例|改命名、补采概念对或限制展示|
|哪一部分有作用|逐通道、成组、随机等幅替换；固定目标重算|高低分和随机位置，保留整体强度，报告符号|约束响应、去掉冗余或补背景支路|
|换种说法是否稳定|原词改写同图配对、名次与幅度变化|固定头换词与重新训练分列，做等几何随机对照|测试共享校准、同义约束或降低依赖|
|泛化风险在哪|类内与跨来源的收益、受损、拒答、缺失|留设备、批次或产品，一次只改一项|冻结负对照和关键组代价，再进入独立确认|

每项给出成功与否证判据、任务主指标、实际最小改善、可容忍伤害、反向案例、资源和停止条件。阈值由项目或获准实验设计给出。探索后再订的门槛标为后验。概率机制允许个体反例，保留反例数和效果分布。

## 2　生成本轮方法清单

技能根记为 SKILL。可直接运行 `scripts/xai_lab.py` 或经主入口 `scripts/project_system.py xai-lab`。前者仅用标准库，适合需要自定义本地适配的项目。用以下虚构例子自检。

```sh
cd SKILL
python3 -B scripts/xai_lab.py methods --method tcav
python3 -B scripts/project_system.py xai-lab plan --study examples/xai_v5/study.json
python3 -B scripts/xai_lab.py review --study examples/xai_v5/study.json --results examples/xai_v5/evidence.json
```

由宿主填写[研究输入](../examples/xai_v5/study.json)。冻结 project、study、protocol、model、target、unit、scope 和 seed 八元身份。一个 study 对应一个模型比较和一个主目标，关联探针的不同读出另记 metric。更换模型、预测任务或协议时新建研究身份。只有已核实 source_only 的 train、development、source_validation 进入探索。simulation 只接受同类示例。独立确认遵循原账本，禁止把外测或确认结果用于选法。本工具对声明做一致性校验，执行方仍须核实实际路径、数据角色、运行身份与访问边界。

**目标**可组合 localization、semantic、mechanism、stability、performance、shortcut、optimization。**能力**只选真实可用的 predictions、scores、masks、gradients、activations、attention、concepts、attributes、train_split、intervene、groups、paired、checkpoints、inputs、sae、weights、cost、annotators。模型无法求梯度时用配对、遮蔽或错误切片。只有检测框时只计算框级重合。没有独立属性标注时保留“代理证据”标记。

[方法库](../assets/xai_methods.json)每张卡给出问题、能力、步骤、指标、对照、失败、后续实验和限制。显式 methods 列表按优先次序选取。未指定时，在能力和成本约束内先最大化目标覆盖，再最小化总成本、方法数，最后按方法名稳定决胜。历史方案请冻结 methods 与版本，避免自动选法变化。cost_limit 是相对工作量，1 为廉价聚合、5 为较大验证工作。报告缺能力、超过工作量、未覆盖目标。必须再检查真实 GPU、CPU、存储、截止和调用预算。方法缺少对照就增加负对照或降级，不强行凑满工作量。

## 3　项目接线和执行

1. 总控给出允许的数据、输出、假设、对照、模型标识和资源边界。中层的解释负责人选方法，工程角色在本地接入模型并保存展开配置。执行层按已登记命令操作，独立审计核验原始根据。维持原三层权限和停止策略。
2. 先跑一例阴性、一例阳性和一个边界例。核对 checkpoint、预处理、真实输出、特征形状、单位、目标层、父子样本关系、掩码方向、评价脚本以及冻结基线。随机打乱或置零后输出毫无变化时检查目标、钩子与通路。重放不符先定位数值和实现问题。稀疏 Top-k 需保留该次前向的支持集，遇到并列要说明所选导数。
3. 训练侧挑通道、拟合探针和定阈值，评价侧只应用。优先按产品、病例、时间、来源分组，交叉检查文件顺序和细分类分布。记录抽样种子、异常与正常、排除理由、可用分母。多切片、多词、多训练轮次共享独立样本。检验族较大时预注册主比较并校正多重检验，探索性次比较单列。
4. 原运行器登记实际命令、设备、限定时长、状态和产物。按样本或任务原子落盘，恢复前核对协议、层、头、变换、样本 ID 和版本。检查失败只重做受影响步骤。不得把局部结果当完整。大型激活、原图、病例表和图册留在执行端，按白名单只取聚合到本地。
5. 关键图示含原图、真值、原始预测、校正、归因、负对照、正负图例与失败例。热图注明预处理、目标、色阶、插值。平坦图、空掩码和并列单列。把定位、命名、输出依赖、干预后任务收益做成四列，禁止相互代替。

### PyTorch 可选计算内核

在执行端把 [xai_torch.py](../scripts/xai_torch.py) 纳入原源码清单。读 docstring 明确形状。下例中的变量由项目真实前向产生，宿主需要给 score_fn 实现固定读出和合法替换。batch 有跨样本依赖时单样本计算。

```python
from xai_torch import cam_maps, attention_rollout, region_deletion, tcav_derivatives
g, = torch.autograd.grad(scores.sum(), features)  # [B,N,C]
maps = cam_maps(features, g)
flow = attention_rollout(attentions, readout="patch")
effect = region_deletion(score_fn, features, maps["gradcam"], fraction=.05, draws=16, seed=111)
d = tcav_derivatives(g, cavs, pooling="sum")
positive = (d > 0).float().mean(0)
```

- [Grad-CAM](https://arxiv.org/abs/1610.02391) 对空间梯度取均值作为通道权重。[HiResCAM](https://arxiv.org/abs/2011.08891) 逐位置结合激活与梯度。在投影 token 上使用时记录具体改法，不能把特定网络的保证迁移到任意头。参考[显著性检查](https://arxiv.org/abs/1810.03292)增加独立参数或标签随机化。空间打乱只检查空间对齐。
- [注意力传播](https://aclanthology.org/2020.acl-main.385/) 按真实层序做残差归一化和连乘。区分 CLS 与 patch 平均读出。报告没有纳入的旁路、投影和非线性。高注意力需独立干预。
- [TCAV](https://proceedings.mlr.press/v80/kim18d.html) 从训练侧阳性和匹配对照拟合线性方向，先检查留出可分性、随机标签参照与重复拟合，再统计梯度内积的大小和符号。对单位向量说明是否投影到切空间。负例是弱标注时保留未知。单像素、区域、全图广播和分类输出分别命名。
- [神经元选择性](https://arxiv.org/abs/1704.05796)和 [PatchSAE](https://arxiv.org/abs/2412.05276) 提供分析思路。区分原网络单元与学习的稀疏潜变量。按不同图像取最大激活，另测低响应、重构误差、发放率、留出选择性和加权贡献。分别检验背景抑制与缺陷激励，最大激活样本不自动给出语义。
- [盲评计算](../scripts/xai_blind.py)在执行端运行 `python3 -B xai_blind.py A.csv B.csv --model predictions.csv`。case 为去身份键，属性列 1、0 或空白，uncertain=1 为整行拒答。默认忽略 other 与 notes。先冻结词表与模型阈值，随机打乱、隐藏模型输出和原始标签，两人分别独立填写。先报告覆盖、分歧和 κ，再解释在一致标签子集上的精确率与召回率。空白返回 awaiting_pairs，不计作阴性。该脚本不会认证人员身份或独立性。

## 4　证据回收

从[样例](../examples/xai_v5/evidence.json)复制结构并填入真实 identity 与 kind=observed。每种方法在同一次 review 只给一个预指定的主读出，其余指标保存在 ref 指向的报告。blocked、partial、failed 只给 reason、ref 和状态，待对账。缺少输入的排除项保留在 excluded，未来能力变化后重新规划。完整实测行含方法、运行编号、来源、指标、单位、比较对象、可比性、关键组损害与独立分母。control_kind 取 negative、matched、reference 或 none。TCAV、单元与探针要核对 fit_disjoint。人工评价要有独立评者和盲法。n 与 eligible 均以独立单位计，另外保留图片、异常图片、区域和缺测数量。

- 输入 pairs 时每行一个独立单位及 candidate、control。同组先按冻结规则聚合。direction=lower 时自动反向。按单位有放回重采样 3000 次，报告百分位区间、胜负平、去最好组后的均值。单单位无区间。也可用 `xai-lab pair --results pairs.json` 单独传入 pairs、seed 和 direction。对 AUROC、AP 等非线性全局指标，如目标为总体而非组宏平均，按簇重算原指标，在执行端给出聚合。
- 输入 effect 与 ci 时两者都已按有利方向定向，不能再反转，ci 允许 null。最低实用改善 minimum 与指标同单位，若未设则只判断方向。区间类型、抽样单位、覆盖、配对、参考版本和来源写入 ref。置换零分布的区间与效应估计区间分开。相关抽样、少簇、同词复用或数据复用要注明。harm 为真实超出关键组容忍范围的判断，阈值未知时先补核验，不能把缺失填成通过。
- 复核按损害、异常、缺对照、缺覆盖、反向、歧义与复核候选分流。replicate 仅表示值得复验。结果之间若冲突，优先检查同样本配对与数据泄漏，再用可区分竞争原因的最小实验。例，定位高而命名接近置换，固定预测头，比较真实词、组内乱名和等几何旋转，测正确词相对错误词的选择性及定位代价。若只有分数改善，限制为性能主张。若有命名改善但损害任务，先比较只展示和仅高置信纠错。

## 5　交接与停止

保存 study、plan、evidence、review、实际命令回执与简明 RESULTS。交接字段含 issue、竞争假设、拟改变的一项变量、冻结条件、最低改善、关键组容忍、反例、预算和停止规则。优先复用现有实验，新增候选先按原权限和预算审批。用[既有审阅记录](xai_records.md)交总控和规划者，再触发 results。用户关闭 XAI 或达到停止条件时保留收件，不新增派发。用原研究协议独立确认，方法选择器自身的变更也需要跨轮留出检验。只有实际回执才更新运行状态。

### 与配对诊断互通

已有逐样本预测或激活表时，优先在执行端用 [xai_compare 与 xai_probe](xai_compare.md) 复算来源内配对、阈值和列检验。按原协议导入合规的单项诊断。xai-lab 接收各项独立汇总并形成后续计划，不能把整份 review 当成单项诊断导入。项目对内容指纹有额外规定时使用既有适配器。

## 6　代理指标与正式指标冲突时

通道删减、阈值变更、特征筛选和损失调整都可能改善局部代理指标，同时损害正式终点。用同一项改动、同一单位、同一模型配方的完整输出重算两个指标。保持改后减改前的方向。多措辞、设备或来源分别作为 conditions，保留随条件变化的反例。比较排序时先统一方向，不能把“完整减删除”和“删除减完整”混用。

运行 `python3 -B scripts/xai_lab.py reconcile --study study.json --results conflicts.json`。研究应已选 paired_effect。输入包保留上述 identity 和 kind，另有 conditions 字符串数组、primary 和 proxy 两个指标名、按主指标单位给出的组损失容忍值 harm_limit，以及 contrasts 数组。每个元素含 change、condition、ref、primary、proxy。后两者都是每个独立单位一行的 unit、candidate、control 三列数组。按有利方向提供数值，越低越好的指标在输入前对两列取负。没有读出时传 null。要求相同单位集合，聚合时不能把不同对照混到同一组。

检查缺项、两指标反向、同一真实终点跨条件反向、关键组损害、独立单位太少、去掉最有利单位后优势消失。反向时停止以代理选优，优先核查分母与权重，再分开比较同一分辨率下的样本内排序、合并阳性样本排序、全量排序。必要时测试校准、背景代价与条件交互。多改动筛选保留完整检验族和多重比较限制。无冲突也只建议独立复验。

## 7　复算与边界

- 实验室每份 JSON 输入上限 2 MiB。各对照共享 1,000 万次单位抽取的计算上限。默认 3,000 次重采样，对分位数做线性插值。超限时在执行端按预先选定的统计单位汇总。不要静默截断或拆分检验族。
- 自动模式给出 selection、excluded、uncovered 和剩余相对工作量。显式方法仍按顺序。代理冲突另列 missing_proxy。review 的区间、风险与建议不代替独立复验。
- 区域删除可传入稳定唯一的 sample_ids，保持分批或重排时随机对照一致。盲评可提供同表一致的 is_example。scored_fraction_of_all_cells 标出实际评分覆盖，completion_bounds 描述缺失预测对精确率和召回率的影响。

## 8　把研究汇总交给规划者

在技能根目录操作。示例只适用于新建的同名模拟项目。实际使用时让研究、证据包、项目、运行与开发划分一致。`export` 先复核方法结果，再输出一项聚合诊断。重定向到新文件，避免覆盖既有结果。

```sh
WORK=$(mktemp -d)
python3 scripts/project_system.py init --project-root "$WORK/project" --project-id demo_research --example --apply
python3 scripts/project_system.py xai-lab export --study examples/xai_v5/study.json --results examples/xai_v5/evidence.json --analysis-id dia004 --run-id r002 > "$WORK/diag.json"
python3 scripts/project_system.py xai-import --project-root "$WORK/project" --analysis "$WORK/diag.json" --apply
python3 scripts/project_system.py render --project-root "$WORK/project"
```

查看方法、覆盖、对照和限制，按[阶段评审](adaptive_planning.md)接续。研究包的单位标识和原始激活值留在来源端。摘要指纹用于识别变更，仍需核对来源与实际计算。
