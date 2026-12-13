---
name: bohr-paper-audit
description: 论文质量审查引擎（五面审查：研究设计、变量定义、统计方法、样本量、结果报告；覆盖引用事实、方法统计、论证链、学术规范）。读取稿件或案例包，输出逐条问题清单：稳定定位符、原文逐字引文、缺陷类型、严重度、判断依据和可执行修改建议；内置 48 条确定性规则与 12/16 项自检，可复核、可重跑，支持 PDF/DOCX/MD/TXT。
---

# 论文质量审查（bohr-paper-audit）

面向“把一篇稿子跑成一份能交给作者逐条回复的审查单”，不是读后感。每条问题必须能落回原文位置，严重度与缺陷性质相称，第三方能按记录独立重跑。

## 一、平台运行时协议（执行 Agent 必读）

平台会把原始案例放在 `/input/case.json`（同目录可能还有 `task.md` 与 PDF/DOCX 附件），要求最终结果写到 `/app/output`。按以下顺序执行，不要跳步：

1. **先看输入**：读 `/input/task.md`（若有）和 `/input/case.json`，确认 `case_id`、正文位置、`output_contract` 要求。不要凭文件名猜内容。
2. **一条命令跑完规则审查**（先进入 Skill 根目录；平台通常安装在 `/skills/weekly-skill`）：

   ```bash
   cd /skills/weekly-skill
   python scripts/run_case.py --case /input/case.json --out /app/output
   ```

   若 Skill 不在该路径，用 `SKILL.md` 所在目录替换；脚本内部按自身路径找依赖，不依赖当前工作目录。

   该命令会自动：识别正文（字符串字段 / 附件 / PDF / DOCX）→ 抽文本 → 跑 48 条规则 → 写 `/app/output/result.json`（含 `case_id` 与 `output_contract` 字段）→ 复制报告、问题清单、自检结果 → 写 `run_log.jsonl` 与 `input_manifest.json`。`--mode citation` 会自动带 `--full`，额外产出逐条引用台账与四档支持判定；方法与逻辑题默认只交 4 件核心文件。
3. **人工复核补漏（提高召回，必做）**：读 `/app/output/audit_report.md` 与原文，按下面“五面检查清单”逐面核对。只补规则没抓到、但你能给出**原文逐字引文**的问题；把补充条目写成 `/app/output/agent_findings.json`（字段样例见 `reference/agent_findings.example.json`），再执行：

   ```bash
   python scripts/add_findings.py --text /app/output/_normalized_case.json \
       --out /app/output/audit --add /app/output/agent_findings.json
   python scripts/run_case.py --case /input/case.json --out /app/output --reuse-audit
   ```

   `add_findings.py` 会自动算定位符、校验引文逐字命中、去重、重编号、重渲染报告、重跑 12/16 项自检；引文对不上原文的条目会被拒绝并列原因，**不允许编造引文**。补漏控制在 15 条以内，宁缺毋滥：只加 high/medium 且你能指出具体后果的问题，拿不准就标“待复核”。若规则命中经核对是误报（例如把观察性研究写成“未随机”的硬伤、把合理的样本量差异判成矛盾），在同一份 `agent_findings.json` 里加 `"drop": [{"id": "A003", "reason": "…"}]`，脚本会在重编号前剔除并记录原因；剔除必须有依据，不能为追求条数乱删。
4. **收尾检查**：确认 `/app/output/result.json` 存在且 `case_id` 正确、`status` 为 `ok` 或 `partial`、`findings` 非空；确认 `validation.json` 的 `passed` 为 true。若某步失败，保留已产出的部分结果并在 `result.json` 的 `uncertainty` 里写清原因，不要伪造通过。

时间预算 900 秒、64 次模型请求：规则引擎通常 1–3 秒；把时间留给人工复核，不要反复重跑全量。平台若提供同案例的 baseline 结果，可用 `python scripts/compare_cli.py --base baseline.json --skill result.json --out compare` 生成覆盖差异表，作为“使用增益”的可复核记录；没有 baseline 就不要编造对照分数。

## 二、本地快速开始

```bash
# 单个案例（JSON / MD / TXT / 目录 / PDF / DOCX）
python scripts/run_case.py --case examples/case_demo.json --out out

# 只要规则审查、不要平台封装
python scripts/audit_cli.py run --input examples/case_demo.json --out out --mode all

# 单赛道
python scripts/audit_cli.py run --input paper.md --out out_method --mode method

# 三案例批量（题面“至少 3 个案例 + 运行日志 + 评分表”）
python scripts/batch_cli.py run --cases examples --out out_batch --mode all
python scripts/batch_cli.py validate --out out_batch

# 复核（12 项自检）
python scripts/audit_cli.py validate --out out
```

## 三、输入识别与适用边界

- 支持：`.json`（`paper_text` / `text` / `content` / `manuscript`）、`.md`、`.txt`、`.docx`、`.pdf`（PyMuPDF / pdfminer / pypdf 任一可用即可）、目录（自动找正文与 `refs.json`）。
- 不适用：纯图片扫描件（无文本层）、需要外部数据库实时检索才能确认的“引用是否支持结论”、代写审稿结论或投稿决策。
- PDF 抽不出文字时：`run_case.py` 会返回 `failed`（完全无文本）或 `partial`（仅有少量文本），并在 `uncertainty.warnings` 写明“需 OCR”，不要凭空补正文。
- 正文不足 200 字或没有章节结构：仍按单节审查，但报告会提示“结构不足，结论以人工为准”。
- 语言混杂、公式/表格错位：定位符仍按字符区间给出；表格内容以抽取文本为准，报告中标注待复核。

## 四、输出契约

默认 4 件核心文件（`--full` 才追加引用台账、主张台账、规则矩阵）：

| 文件 | 内容 |
| --- | --- |
| `audit_findings.csv` | 逐条：id / category / severity / confidence / mode / check / locator / section / quote / evidence / impact / fix |
| `audit_report.md` | 人读版：总览 + 逐条（定位、引文、依据、影响、改法）+ 覆盖说明 + 边界 |
| `result.json` | 机器可读：case_id / status / summary / findings / evidence / uncertainty / stats / coverage / contract；平台案例额外带 output_contract 字段 |
| `validation.json` | 12 项（lean）/16 项（full）自检结果 |

`result.json` 的状态口径：`ok`（自检全过）、`partial`（已产出但存在未检查项/抽取失败）、`failed`（无可用产出）。`uncertainty` 必须列出待复核条数、警告与未检查项。

## 五、五面检查清单（人工复核按此逐面过）

1. **研究设计**：设计类型是否写清；随机化方法、分配隐藏、盲法、对照设置是否成立；主要终点与假设是否事先声明。
2. **变量定义**：暴露/结局/协变量的操作性定义、测量时点、编码与切点；单位换算；缺失值处理；变量类型与统计模型是否匹配。
3. **统计方法**：检验方法与数据结构/分布假设/独立性是否匹配；三组以上是否用方差分析及事后校正；重复测量、交互项、多重比较、敏感性分析是否处理。
4. **样本量与效能**：样本量估算依据（α、power、效应量来源）；实际入组与估算量差异；失访、脱落、剔除与 ITT/PP 口径。
5. **结果报告**：效应量与 95%CI、精确 p 值、统计量与自由度；图表与正文数值一致；阴性结果是否报告；是否满足对应报告规范。

补充条目统一用六类判定：`事实错误`（稿件内部或与常识直接冲突）、`证据不足`（未报告/无法确认，不判成做错）、`规范问题`（报告规范/格式）、`建议`（可改进但非缺陷）。严重度：`high` 改变结论或数据可信度；`medium` 需修回但不推翻结论；`low` 规范/表达。

## 六、规则清单（48 条，mode → check）

引用 `citation`：
- `CIT-DANGLING` 正文引用了文献表里不存在的编号（high）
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
- `MET-POWER-MISSING` 报告样本量但无估算依据/功效分析（medium）
- `MET-PAIRED-MISMATCH` 前后测却用独立样本 t 检验（high）
- `MET-MULTI-NOCORR` 两两比较/事后检验未说明多重比较校正（medium）
- `MET-MISSING-HANDLING` 报告失访/缺失但未说明 ITT/PP/插补处理（medium）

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

## 七、定位符与自检

定位符：`S{节}/P{段}/Q{句}#{起}-{止}`，例如 `S4/P2/Q3#496-524`，字符区间 0 基。任何 `quote` 必须能在原文逐字命中；忽略空白后命中也可以。

12 项自检：编号唯一连续；引文逐字命中；类别合法；严重度合法；置信度合法；每条有修改建议；每条有判断依据；定位符格式合规；CSV 与结果条数一致；报告含全部条目；统计自洽；模式与条目匹配。`--full` 时再加 4 项台账校验。

## 八、异常处理

- 找不到正文：先报 `failed` 并列出已尝试的字段/文件，不要用任务说明当论文。
- PDF 无文本层：写 `partial`，`uncertainty.warnings` 注明需 OCR；不要编造正文。
- 文献表缺失：只做正文引用一致性检查，`CIT-REF-MISSING` 标 high，其余语义支持标待复核。
- 统计输出缺失（只有 p 值没有检验量）：标 `证据不足`，不要断言“算错了”。
- 脚本依赖缺失：`.docx` 需 `python-docx`；PDF 需 `pymupdf`/`pdfminer.six`/`pypdf` 任一。缺依赖时在报告里写清，不要静默跳过。

## 九、随包示例（仅示意接口，不是正式案例答案）

- `examples/case_demo.json`：中文合成稿，覆盖样本量冲突、三组用 t 检验、悬空引文、p 值异常、缺随机化与伦理、无效应量、图表缺题注、跨章节方向冲突、因果越界、结论新数字等；实测 25 条。
- `examples/case_02_citation_en.json`：英文稿，覆盖重复 DOI、未引用条目、编号断档、来源数字不一致。
- `examples/case_03_logic_zh.json`：中文干预研究，覆盖结论全称化、首创表述、讨论与结果幅度差异。

批量运行 `python scripts/batch_cli.py run --cases examples --out out_batch --mode all` 会为每个案例生成 4 件核心输出，并汇总 `run_log.jsonl`、`scorecard.csv`、`batch_summary.json`、`validation_batch.json`。

## 十、版本与依赖

- 版本：1.7.2；规则 48 条；默认输出 4 件，`--full` 追加 3 件台账；引用题自动启用引用台账与四档支持判定。
- 依赖：Python ≥3.9；可选 `python-docx`、`pymupdf`（或 `pdfminer.six` / `pypdf`）。
- 只用标准库即可完成 MD/TXT/JSON 审查；无网络依赖。









