# 可复算的两轮人工实验


对含相关代理特征的合成分类器，第一轮只用模型分数比较边际扰动和条件扰动。两者回答的科学问题不同。第二轮固定「估计条件重要性」这个目标，在独立样本上检验选择采样器的策略，并单独检查改变预测规则的准确率。方法定义参照 2026 年的原始论文。[xplainfi 论文，第 2.2 节](https://journal.r-project.org/articles/RJ-2026-054/)

```sh
python3 SKILL/examples/xai_trial/trial.py r1 --output-dir ./synthetic-xai-results
python3 SKILL/examples/xai_trial/trial.py r2 --output-dir ./synthetic-xai-results
```

每个确认环境包含 32 次独立重复，每次 256 个评价单位。强正相关环境中，按校准数据选择采样方式，使估计值与模拟真值之间的平均绝对误差下降约 0.180。中和代理输入却使同一环境的准确率下降 7.81 个百分点。该试验支持限定范围采用新的解释策略，并保留原预测模型。[可复算代码](trial.py) · [第二轮冻结方案](r2_plan.json)
