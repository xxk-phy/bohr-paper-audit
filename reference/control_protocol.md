# 对照与增益记录协议（不伪造分数）

平台会用同一批固定案例分别跑“基础 Agent”和“加载本 Skill 的 Agent”。本文件只约定如何记录可复核差异，不预设分数。

## 公平对照条件

- 同一案例版本、同一输入文件、同一模型与同一时间预算。
- 基础组不加载本 Skill；实验组加载本 Skill，并按 `SKILL.md` 完成规则审查与人工复核。
- 两组输出都保存为 `result.json`；不要手工改写 findings 来“对齐”结果。

## 记录字段

| 字段 | 含义 |
| --- | --- |
| `case_id` | 平台案例标识，必须与输入一致 |
| `n_findings` | 问题总数 |
| `by_severity` | high / medium / low |
| `by_category` | 事实错误 / 证据不足 / 规范问题 / 建议 |
| `pending_review` | 标为待复核的条数 |
| `quote_verified` | 引文逐字命中的比例（由 `validation.json` 给出） |
| `locator_coverage` | 有定位符的条目占比 |
| `runtime_s` | 单案例耗时 |

## 差异计算

```bash
python scripts/compare_cli.py --base baseline/result.json --skill skill/result.json --out compare
```

脚本按定位符字符区间重合 ≥60% 判为同一条，输出：

- 重合条数、仅基础有、仅 Skill 有；
- 总数与 high/medium/low 的差值；
- 新增/遗漏条目的定位符与引文。

## 解释边界

- 条数多不等于质量高；必须同时看正确性（引文是否真实、判断是否成立）与严重度是否相称。
- 没有 baseline 时只报告单组结果，不写“提升 X%”之类无依据结论。
- 平台正式分数以平台记录为准；本文件与 `comparison.md` 只作为过程证据。
