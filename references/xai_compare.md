# 固定阈值下比较两版分类结果

[xai_compare.py](../scripts/xai_compare.py) 使用 Python 标准库读取本地 CSV，向标准输出写出一个 `analysis` JSON 对象。可单独复制到有权处理逐样本数据的执行端运行。工具不联网、不修改项目、不训练模型。解释忠实度由项目按同一方法、目标和尺度事先计算。

## 在临时项目复算虚构示例

从技能根目录执行。下列步骤只复制随包提供的[合成数据](../examples/xai_compare/pairs.csv)。输出文件与已有项目隔离。

```sh
DEMO=$(mktemp -d)
python3 scripts/project_system.py init --project-root "$DEMO" \
  --project-id demo_research --example --apply
cp examples/xai_compare/pairs.csv "$DEMO/results/summaries/pairs.csv"
python3 scripts/xai_compare.py --input "$DEMO/results/summaries/pairs.csv" \
  --project-id demo_research --example --run-id r002 --baseline-run-id r001 \
  --analysis-id dia002 --source-ref results/summaries/pairs.csv \
  --split-role development --threshold 0.5 --threshold-selected-on demo_protocol \
  --unit image --independent-unit subject > "$DEMO/analysis.json"
python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/analysis.json"
```

最后一步预览导入。核对项目、示例标志、运行身份和[预期结果](../examples/xai_compare/README.md)后，可在同一终端执行以下命令。

```sh
python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/analysis.json" --apply
python3 scripts/project_system.py render --project-root "$DEMO"
python3 scripts/project_system.py doctor --project-root "$DEMO"
```

## 准备自己的数据

固定评价范围、切片、划分和阈值。逐样本对齐输入与标签，保留所有符合条件的记录。使用带表头的 UTF-8 逗号分隔文件，列顺序不限。

| 列 | 含义 |
|---|---|
| `sample_id` | 唯一评价单位，重复或空值将报错。 |
| `independent_id` | 独立重采样单位，不能为空。同一受试者的图像共用一个编号。 |
| `label` | 真值 0 或 1，1 表示正类。 |
| `baseline_score`, `score` | 基线和候选的正类分数。两版均按分数大于等于同一阈值判阳性。 |
| `group`（可选） | 每行一个预先定义、可公开的组名。提供该列时每行必填。 |
| `baseline_fidelity`, `fidelity`（可选） | 两列一起提供。分数越高越好，完全相等记持平。 |
| `is_example`（可选） | 提供时每行须与命令一致，传 `--example` 时为 `true`，其他情况为 `false`。 |

所有分数与阈值采用 [0,1] 的有限值。缺失分数留空，禁止用零代填。整张表至少需要一对完整分类预测。其他列、重复列、重复样本、格式不符或资源超限会导致非零退出，标准输出不含分析对象。

真实比较时去掉 `--example`，替换项目、分析、运行、来源与评价协议参数。候选与基线须为两个不同的运行。阈值选择来源未提供时标作未知。用 `--issue-id` 关联问题，可重复指定。评价单位为 `image`、`pixel`、`instance` 之外的类型时，用 `--unit-definition-ref` 指向单位定义。

`--input` 是执行端读取的文件。`--source-ref` 是报告中保留的项目相对引用，可指向获准共享的证据清单。输出包含输入字节的 `input_sha256` 供复核，比较工具不检查引用与实际输入的对应关系。逐样本文件按[存储契约](storage_contract.md)留在执行端。工具不输出样本或独立单位编号。组名、引用和小组聚合仍可能透露身份，分享前按项目规则检查。

## 如何读数与复算

- `paired_evidence` 的 `scope_kind` 标为 `overall` 或 `group`。每个范围分别记录准确率和可选的忠实度。各指标独立配对，单侧缺失仍计入 `eligible`。改善、持平、退化之和即已配对数。有缺测则整条分析标为 `partial`。
- `paired_counts.baseline` 与 `paired_counts.candidate` 基于同一批已配对预测。顶层 `counts` 取总体候选计数。准确率差为（修复数 − 新增错误数）除以配对数。报告另按基线错误数计算修复率、按基线正确数计算新增错误率。分母为零时相关比率未知。
- `effect.estimate` 是逐样本候选减基线的均值。准确率以比例计，乘 100 得百分点。忠实度保留分数差。无配对时效应与区间均为 `null`。两个指标可以背离，详见[解释性与失败模式](interpretability.md)。
- 每个范围、每个指标按已配对的 `independent_id` 排序后重新使用相同种子。每次有放回地等概率抽取 `n_independent` 个独立单位，连同该单位的全部配对观测，按抽中样本总数重算均值差。95% 区间取重复结果的 2.5% 和 97.5% 分位数，在从零开始的排序位置 `(次数 − 1) × 分位概率` 处线性插值。
- 不足两个独立单位时不报区间。少于十个单位或区间端点重合时显示局限提示。区间只描述当前范围内的抽样不确定性，未校正多次比较、事后挑选切片或选择性缺失。判断能否推广仍需核对抽样与独立性假设。

默认 `--seed 42 --resamples 1000`。种子限无符号 32 位整数，重复次数 200–5000。输入上限为 2 MiB、10,000 行样本、每个物理行 4,096 字符、16 个组。各范围和指标合计最多抽取 1,000 万个独立单位，超限可调低重复次数。更大规模或复杂抽样设计请使用项目评价器。
