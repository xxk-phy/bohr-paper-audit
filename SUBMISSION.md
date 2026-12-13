# 提交说明（SUBMISSION）

## 好任务：把“读后感式审稿”变成可逐条回复的审查单

论文方法学审查的真实痛点是：意见落不回原文，严重度一律写“重大缺陷”，作者无法逐条回复，复核人无法重跑。本题要求覆盖研究设计、变量定义、统计方法、样本量、结果报告五个检查面，并区分事实错误、证据不足、规范问题与建议。`bohr-paper-audit` 就是为这个交付形态做的：每条问题都有稳定定位符、原文逐字引文、判断依据、严重度和可执行改法。

## 好作品：规则引擎 + Agent 复核的双层流程

1. **输入适配**：`scripts/run_case.py` 读取 `/input/case.json`（或本地 JSON/MD/TXT/目录/PDF/DOCX），自动识别正文字段与附件，PDF 用 PyMuPDF/pdfminer/pypdf 任一抽取，DOCX 用 python-docx；同时保留 `input_manifest.json`（来源、字数、sha256）。
2. **规则审查**：48 条确定性规则分四组——引用与事实（16 条）、方法与统计（19 条）、论证与逻辑（8 条）、规范与共享（5 条）。每条规则有固定 code、默认严重度与判定口径，输出 `audit_findings.csv`、`audit_report.md`、`result.json`、`validation.json`；引用题额外输出 `citation_ledger.csv`（逐条引用 + DOI/链接 + 四档支持判定）。
3. **Agent 复核补漏**：执行 Agent 按 `SKILL.md` 的五面清单读原文，把规则漏掉、但能给出逐字引文的问题写进 `agent_findings.json`；`scripts/add_findings.py` 自动算定位符、校验引文命中、去重、重编号、重渲染并重跑 12/16 项自检。编造引文会被拒绝并列出原因。
4. **平台结果**：`result.json` 带 `case_id`、`status`（ok/partial/failed）、`summary`、`findings`、`evidence`、`uncertainty`，并合并案例自带的 `output_contract` 字段；材料不足或 PDF 无文本层时写 `failed`/`partial` 与警告，不伪造通过。

## 好效果：可复现的本地对照

同一批 `examples/` 三个合成案例：

- 48 条规则批量：`case_demo` 26 条、`case_02_citation_en` 13 条、`case_03_logic_zh` 13 条，合计 52 条，三案自检全过，`run_log.jsonl` 记录逐案耗时与退出码，`scorecard.csv` 汇总每案问题数与严重度分布。
- 引用题单跑：11 条问题，`citation_ledger.csv` 4 行逐条入账（可对应文献 3、有来源片段 1、四档支持判定齐全），报告 7 节含台账与边界。
- 规则回归：44 条规则版本在同一批案例上合计 49 条，48 条版本 52 条，新增 4 条方法规则多召回 3 条问题；这只是本地规则回归，不是平台正式分数。

与“直接让基础 Agent 读稿写意见”相比，本作品的稳定增益在于：定位符与引文由程序校验，不随模型改写漂移；严重度按规则映射，不一律写成重大缺陷；每条意见都能被第三方按 locator 回查。这里只陈述可本地复现的事实，不冒充平台正式测评分数。

## 适用边界

- 适合：方法学/统计/论证/引用/规范五类问题的文本级审查；中英文稿件；单案例或批量。
- 不适合：纯扫描件无文本层（需先 OCR）；需要外部数据库实时检索才能确认的“引用是否支持结论”；代写审稿结论或投稿决策。
- 已知限制：统计审查基于报告文本，不重算原始数据；图表只核对编号与题注，内容需人工查看；无来源片段时语义支持度一律标待复核。

## 复现命令

```bash
python scripts/run_case.py --case examples/case_demo.json --out out
python scripts/batch_cli.py run --cases examples --out out_batch --mode all
python scripts/batch_cli.py validate --out out_batch
```

GitHub：见 `GITHUB_URL.txt` 第一行。



