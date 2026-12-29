# 总体改善时，哪些样本受损？

[虚构数据](pairs.csv)包含 6 位模拟受试者，每人两张图。每行给出同一张图的两版预测及预先计算的解释忠实度。在技能根目录运行下面的命令，终端会显示一个分析对象。

```sh
python3 scripts/xai_compare.py --input examples/xai_compare/pairs.csv \
  --project-id demo_research --example --run-id r002 --baseline-run-id r001 \
  --analysis-id dia002 --source-ref results/summaries/pairs.csv \
  --split-role development --threshold 0.5 --unit image --independent-unit subject
```

| 范围 | 基线答对 | 候选答对 | 已修复 | 新增错误 | 忠实度均值差 |
|---|---:|---:|---:|---:|---:|
| 全部 | 8/12 | 10/12 | 4 | 2 | +0.0727（11 对） |
| standard | 4/8 | 8/8 | 4 | 0 | +0.0286（7 对） |
| critical | 4/4 | 2/4 | 0 | 2 | +0.1500（4 对） |

总体准确率增加 16.67 个百分点。按受试者重采样的 95% 区间约为 −33.33 至 +66.67 个百分点。`critical` 组忠实度提高，准确率下降，两次新增错误来自同一位模拟受试者。该组共两位受试者，换一批人能否复现仍待验证。缺一对忠实度，故结果标为 `partial`。

示例中的 `--source-ref` 是演示项目内的相对定位。要在临时示例项目中查看报告，按[配对工具说明](../../references/xai_compare.md)准备文件并预览导入。
