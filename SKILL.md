---
name: bohr-paper-audit
description: 论文质量审查引擎。把论文拆成章节/段落/句子并给出稳定定位符，按 44 条确定性规则逐条输出问题：引用与事实核验（悬空引文、未引用条目、图表缺失）、研究方法与统计审查（样本量冲突、三组用 t 检验、p 值异常、缺效应量）、论文逻辑与论证审查（跨章节方向冲突、因果越界、结论新数字）。每条带逐字引文、依据、严重度与修改建议，默认只交 4 件核心文件（问题清单 CSV、报告、机器结果、12 项自检），可用 `--full` 追加引用台账与规则矩阵。
---

# 论文质量审查（bohr-paper-audit）

面向“引用与事实核验 / 研究方法与统计审查 / 论文逻辑与论证审查”三类任务的确定性审查引擎：
把一份论文（或科研材料）解析成 章节→段落→句子 的稳定定位体系，按固定规则逐条列出问题，
每条都带 **原文位置 + 逐字引文 + 判断依据 + 严重度 + 修改建议**，并给出可机器复核的自检。

## 何时用

- 需要对一篇稿件做“引用是否支持结论、事实来源是否可靠、证据能否定位”的核查；
- 需要审查研究设计、变量定义、统计方法、样本量与结果报告是否站得住；
- 需要查跨章节的论证断裂：摘要与结果打架、结论超出数据、同一指标前后数字不一致、因果表述越界；
- 需要一份能直接交给作者逐条回复的审查单，而不是读后感。

不负责：论文润色、综述写作、数据分析建模，也不替代作者对研究结论的判断。

## 输入

三种形态都支持，脚本自动识别：

1. 单个 JSON：`{"paper_text": "...", "references": [...], "source_snippets": [{"ref": "1", "text": "..."}]}`
2. 纯文本 / Markdown：`.md` `.txt`，正文里带“参考文献 / References”小节
3. 目录：内含 1 个 `.md/.txt` 正文 + 可选 `refs.json`（字段 `references` / `source_snippets`）

`.docx` 需 `pip install python-docx`。

## 运行

```bash
# 综合审查（三类规则全开）
python scripts/audit_cli.py run --input examples/case_demo.json --out out --mode all

# 单赛道
python scripts/audit_cli.py run --input paper.md --out out_citation --mode citation
python scripts/audit_cli.py run --input paper.md --out out_method   --mode method
python scripts/audit_cli.py run --input paper.md --out out_logic    --mode logic

# 三案例批量（题面要求“至少 3 个案例 + 运行日志 + 评分表”）
python scripts/batch_cli.py run --cases examples --out out_batch --mode all
python scripts/batch_cli.py validate --out out_batch

# 复核（重跑 12 项自检）
python scripts/audit_cli.py validate --out out
```

批量模式为每个案例生成独立目录 `cases/<case>/`（含 7 件输出），并额外产出
`run_log.jsonl`（逐案例逐阶段耗时与退出码）、`scorecard.csv`（每案例问题数、严重度分布、待复核数、台账覆盖、自检结果）、`batch_summary.json` 与 `validation_batch.json`。

`--mode citation|method|logic|all`；`shared` 规则（重复段落等）在任何模式下都执行。

## 定位符

`S{节}/P{段}/Q{句}#{起}-{止}`，例如 `S4/P2/Q3#496-524`：

- `S`：章节序号（按出现顺序，1 起）；
- `P`：段落在该章内的序号；
- `Q`：句子在该段内的序号；
- `#起-止`：该句在全文中的字符区间（0 基，Python 切片口径）。

任何一条 finding 的 `quote` 都必须能在原文里逐字命中——`validation.json` 第 2 项会验，命中不了就判失败。

## 输出契约（默认 4 件；加 `--full` 扩到 7 件）

默认即题面最小契约，只交“问题清单 + 报告 + 机器结果 + 自检”，不加台账：

| 文件 | 内容 |
| --- | --- |
| `audit_findings.csv` | 逐条：id / category / severity / confidence / mode / check / locator / section / quote / evidence / impact / fix |
| `audit_report.md` | 人读版：总览 + 逐条问题（含逐字引文、依据、影响、改法）+ 覆盖说明 + 边界 |
| `result.json` | 机器可读：meta / stats / findings / coverage / contract |
| `validation.json` | 12 项自检结果 |

`--full` 额外产出（用于内部复核，不随默认交付）：`citation_ledger.csv`（正文每处引文入账）、`claim_map.csv`（数值/因果主张台账）、`checklist_matrix.csv`（44 条规则逐条交代命中/未发现/不适用），自检扩到 16 项。

台账口径：`support` 取 supported（来源片段与引文有 ≥16 字连续重合）/ insufficient（重合不足或来源与引文无关）/ contradicted（编号悬空或文献表无对应条目）/ manual（未给来源全文，标待复核）。台账是全覆盖的，不允许只列“有问题的条目”。

## 判定口径

**类别四分**（对应题面要求“区分事实错误、证据不足、规范问题和建议性意见”）：

- `事实错误`：与原文或数据直接冲突（引文编号不存在、p>0.05 却称显著、同一指标方向相反、样本量两处不一致）；
- `证据不足`：结论强度超出材料能支撑的范围（只报显著性无效应量、结论出现结果里没有的数字、观察性设计谈因果）；
- `规范问题`：不合发表规范但不动摇结论（p=0.000、缺伦理说明、缺随机化、文献条目缺年份、图表无题注）；
- `建议`：可改可不改，但改了更好（首创类强表述、全称判断、单句引用堆砌）。

**严重度三分**：`high` 改变结论或数据可信度；`medium` 必须修回但不推翻结论；`low` 规范与表达。

**置信度两分**：`确定`（规则可判定，附逐字引文）；`待复核`（需要看原始数据/来源全文才能定，只给线索不硬判）。

绝不把“作者没有报告”写成“作者做错了”：前者归 `证据不足` 并明确写“未报告”。

## 规则清单（mode → check）

引用 `citation`：
- `CIT-DANGLING` 正文引用了参考文献表里不存在的编号（high）
- `CIT-REF-MISSING` 有编号引文但解析不出文献表（high）
- `CIT-UNCITED` 文献表条目从未被正文引用（low）
- `CIT-DUP` DOI/题名归一化后重复（low）
- `CIT-META` 条目缺年份或题名过短（low）
- `CIT-NUM-ORDER` 编号引文首次出现顺序不递增（low）
- `CIT-AUTHOR-DANGLING` 作者-年份引文在文献表找不到同姓氏同年份条目（high）
- `CIT-DUP-NUM` 两条文献共用同一编号（medium）
- `CIT-GAP-NUM` 文献编号断档（low）
- `CIT-DOI-INVALID` DOI 形式非法（low）
- `CIT-NUM-SOURCE-MISMATCH` 句中数字在所给来源片段里找不到同值（medium，待复核）
- `CIT-FIG-MISSING` / `CIT-TAB-MISSING` 引用了不存在的图表编号（medium）
- `CIT-FIG-NOCAP` / `CIT-TAB-NOCAP` 引用了图表但全文无题注（medium）
- `CIT-WEAK-SUPPORT` 给了来源片段时，引文与来源用词重叠 <12%（medium，待复核）

方法统计 `method`：
- `MET-N-MISMATCH` 摘要与方法样本量不一致（high）
- `MET-N-MISSING` 方法未给样本量（medium）
- `MET-TTEST-GROUPS` 三组及以上却用两样本 t 检验（high）
- `MET-P-CONFLICT` 同句 p>0.05 却称显著（high）
- `MET-P000` 报告 p=0.000（medium）
- `MET-RANDOM` 人体/动物样本未说明随机化（medium）
- `MET-ETHICS` 人体样本缺伦理/知情同意（medium）
- `MET-EFFECT` 只报显著性、无效应量或 CI（medium）
- `MET-DISPERSION` 均值无离散度（low）
- `MET-CHI-CONT` 连续变量用卡方（medium，待复核）
- `MET-DF-MISMATCH` t 检验自由度与样本量对不上（medium，待复核）
- `MET-CI-POINT` 均值落在自己的 95%CI 之外（high）
- `MET-PM-UNDEFINED` 用了“±”但未说明 SD 还是 SEM（low）
- `MET-BLIND` 随机对照但未提盲法（medium）
- `MET-DROPOUT` 干预/随访研究未报失访与脱落（medium）

规范 `shared`（三种模式都执行）：
- `COMP-COI` 未声明利益冲突（low）
- `COMP-DATA` 未声明数据可用性（low）
- `COMP-AUTHOR` 未声明作者贡献（low）
- `CIT-RETRACTED` 所引文献带撤稿/更正/勘误标记（high）
- `GEN-DUP-PARA` 两段词面重合 ≥60%（medium）

论证 `logic`：
- `LOG-DIR-CONFLICT` 同一指标跨章节方向相反（high）
- `LOG-MAG` 同一指标幅度差 ≥5 个百分点（medium，待复核）
- `LOG-ABS-SIG` 摘要“显著” vs 结果“无显著差异”（high）
- `LOG-CAUSAL` 相关性/观察性设计使用因果措辞（medium，待复核）
- `LOG-NEWNUM` 结论出现结果部分没有的数字（medium，待复核）
- `LOG-NOVELTY` 首创/最优类强表述无检索依据（low，待复核）
- `LOG-OVERGEN` 结论全称判断无边界（low，待复核）
- `LOG-CITE-PILE` 单句引用 ≥5 条（low）

## 自检 12 项

1. 编号唯一且连续；2. 引文可在原文逐字命中；3. 类别合法；4. 严重度合法；5. 置信度合法；
6. 每条有可执行修改建议；7. 每条有判断依据；8. 定位符格式合规；9. CSV 与结果条数一致；
10. 报告包含全部条目；11. 统计与条目自洽；12. 模式与条目匹配；
（`--full` 时追加：13. 引用台账覆盖全部正文引文；14. 数值主张台账状态合法；15. 检查项矩阵覆盖全部规则；16. 矩阵状态合法。）

任何一项不过，`audit_cli.py run` 以退出码 1 结束——不允许“报告看着不错但自己都对不上”。

## 随包示例（3 个案例）

- `examples/case_demo.json`：中文合成稿，植入样本量冲突、三组用 t 检验、悬空引文 [4]、p>0.05 称显著、p=0.000、缺随机化与伦理、无效应量、图 3 无题注、焦虑指标摘要升/讨论降、因果越界、结论新数字、首创表述与全称判断等问题；运行得 25 条 finding（含 3 条规范声明类）。
- `examples/case_02_citation_en.json`：英文稿，含重复 DOI、未引用条目、编号断档 [6]、引文与来源数字不一致、来源与结论脱节等引用类问题。
- `examples/case_03_logic_zh.json`：中文干预研究，含结论全称化、首创强表述、讨论与结果幅度差异、来源数字不一致等问题。

批量运行 `python scripts/batch_cli.py run --cases examples --out out_batch --mode all` 实测：3 个案例全部自检通过，合计 49 条 finding；`scorecard.csv` 给出每案问题数、严重度分布、待复核数与台账覆盖。

## 边界与失败处理

- 输入过短（<200 字）或没有章节结构：脚本仍按单节处理，但报告会提示“结构不足，结论以人工为准”。
- PDF/扫描件：先用平台 PDF 工具转文本，再喂给本引擎；不直接 OCR。
- 引用是否“真的支持结论”需要来源全文：没有来源片段时只做编号/条目级核对，语义级一律标待复核。
- 统计结论需要原始数据：引擎只审“报告是否自洽”，不重算检验。

