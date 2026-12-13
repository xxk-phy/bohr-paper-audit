# 提交说明（SUBMISSION）

## 一句话

`bohr-paper-audit`：把论文拆成可定位的句子，按 44 条确定性规则逐条给“位置 + 引文 + 依据 + 严重度 + 改法”，
一份稿子跑一次即得可交付作者的审查单。同一引擎通过 `--mode` 覆盖三个赛道。

## 为什么是可复核的

| 题面要求 | 本作品做法 | 证据 |
| --- | --- | --- |
| 按检查项逐条审查 | 44 条规则分三类，每条有固定 code | `SKILL.md#规则清单` |
| 每个问题给原文位置与依据 | 定位符 `S/P/Q#起-止` + 逐字 quote + evidence | `audit_findings.csv` |
| 区分事实错误/证据不足/规范/建议 | 四类 category，硬性映射到规则 | `reference/severity_scale.md` |
| 无法确认标待复核 | confidence=待复核，只给线索不硬判 | `result.json#findings` |
| 换个人能复核出同一批结论 | 自检 16 项，引文必须逐字命中 | `validation.json` |
| 不是抽样，每处引用都要交代 | citation_ledger.csv 全覆盖入账（含无问题条目） | `citation_ledger.csv` |

## 示例运行（随包可复现）

```bash
python scripts/audit_cli.py run --input examples/case_demo.json --out out --mode all
```

实测：正文 1,222 字，7 个章节，参考文献 3 条，正文引文 4 处；命中 21 条
（高 5 / 中 10 / 低 6，待复核 6）；引用台账 4 行全部有判定；数值/因果主张 8 条；
16 项自检全部通过。

高严重度样例：

1. `MET-N-MISMATCH` 摘要 32 人 vs 方法 24 人；
2. `LOG-DIR-CONFLICT` 摘要“焦虑得分提高 37%” vs 讨论“焦虑得分下降 12%”；
3. `CIT-DANGLING` 正文 [4] 在文献表不存在；
4. `MET-TTEST-GROUPS` 三组比较用两样本 t 检验；
5. `MET-P-CONFLICT` 同句 p>0.05 却称“显著提升”。

## 三赛道复用

- 引用与事实核验：`--mode citation`，输出只留引用类与通用规则；
- 研究方法与统计审查：`--mode method`；
- 论文逻辑与论证审查：`--mode logic`。

同一份输入在三个模式下产出三份独立报告，互不污染；共享规则（重复段落）保留。

## 已知限制

- 语义级“引文是否支持结论”依赖来源片段，未提供时只做编号级核对并标待复核；
- 统计审查基于报告文本，不重算原始数据；
- 图表内容需人工查看，引擎只核对编号与题注是否存在；
- 英文稿件支持，但缩写与作者-年份引文的边界情况弱于数字编号制。
