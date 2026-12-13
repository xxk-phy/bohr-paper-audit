# bohr-paper-audit — 论文质量审查引擎

把一篇稿件解析成 章节→段落→句子 的定位体系，按固定规则输出可复核的审查单：
每条问题都有原文位置、逐字引文、判断依据、严重度与修改建议。

三个赛道共用一套引擎，用 `--mode` 切换：

- `citation`：引用与事实核验（悬空引文、未引用条目、重复条目、图表缺失、引文支撑度）
- `method`：研究方法与统计审查（样本量冲突、三组用 t 检验、p 值异常、缺效应量、缺伦理/随机化）
- `logic`：论文逻辑与论证审查（跨章节方向冲突、摘要与结果打架、因果越界、结论新数字、首创/全称表述）
- `all`：三类全开（默认）

## 快速开始

```bash
# 平台/单案例一键入口（自动识别 JSON/MD/TXT/目录/PDF/DOCX）
python scripts/run_case.py --case examples/case_demo.json --out out

# 只要规则审查
python scripts/audit_cli.py run --input examples/case_demo.json --out out --mode all
python scripts/audit_cli.py validate --out out

# 三案例批量 + 评分表
python scripts/batch_cli.py run --cases examples --out out_batch --mode all
python scripts/batch_cli.py validate --out out_batch
```

默认输出 4 件：`audit_findings.csv`、`audit_report.md`、`result.json`、`validation.json`；`--full` 追加引用台账、主张台账、规则矩阵。`run_case.py` 还会写 `input_manifest.json`、`run_log.jsonl`，并把 `case_id` 与案例的 `output_contract` 合并进 `result.json`。

## 随包示例结果

`examples/case_demo.json` 实测命中 26 条：高 5 / 中 11 / 低 10；待复核 7 条；12 项自检全过。
其中最硬的三条：

- 摘要 n=32，方法 n=24（`MET-N-MISMATCH`，high）
- 摘要“焦虑得分提高 37%”，讨论“焦虑得分下降 12%”（`LOG-DIR-CONFLICT`，high）
- 正文引用 [3]，文献表只有 [1][2]（`CIT-DANGLING`，high）

三案例批量合计 52 条（26 / 13 / 13），三案自检全过。

## 设计原则

1. 只报能定位的：没有 locator + 逐字引文的问题不进报告。
2. 未报告 ≠ 做错：前者 `证据不足`，后者才 `事实错误`。
3. 拿不准标待复核，不硬判。
4. 每条 fix 必须可执行。
5. 自检不过就标 `partial` 并列出失败项，不伪造通过。

## 边界

不润色、不写综述、不做数据分析；PDF 支持文本层抽取，扫描件需先 OCR；引用语义支持度需要来源全文，否则只做编号级核对。

MIT License。


