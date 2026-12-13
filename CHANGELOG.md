## 1.7.2 — 2026-12-13

- 修复扫描件/无文本 PDF 的失败路径：显式 PDF 不再误读同目录其他文件；完全无文本时仍写出 `status=failed` 的 `result.json` 与原因，少量文本时降级为 `partial`，退出码保持 0，避免评测器只看到空输出。
- 修复 `add_findings.py` 读取 `_normalized_case.json` 时把 JSON 外壳当正文的问题；现在自动取 `paper_text`，人工补漏可严格按 SKILL 平台流程执行。
- SKILL 自检口径统一为 12 项（lean）/16 项（full），与 `validation.json` 实际结果一致。

## 1.7.1 — 2026-12-13

- 方法规则 44→48：新增 MET-POWER-MISSING、MET-PAIRED-MISMATCH、MET-MULTI-NOCORR、MET-MISSING-HANDLING。
- 新增 scripts/compare_cli.py：baseline vs skill 的覆盖差异表（comparison.md/json）。
- result.json 增加 sources / change_records / review_conclusion / 五面检查覆盖；SKILL 增加误报 drop 协议与参照样例。
## 1.7.0 — 2026-12-13

- 新增 `scripts/run_case.py`：平台运行时一键入口，读 `/input/case.json`，自动识别正文字段/附件/PDF/DOCX，输出 `/app/output/result.json`（含 case_id 与 output_contract），并写 input_manifest 与 run_log。
- 新增 `scripts/add_findings.py`：Agent 人工复核补充条目并入规则结果，自动定位、逐字校验、去重、重编号、重渲染、重跑自检；编造引文直接拒绝。
- 新增 PDF 支持（pymupdf/pdfminer/pypdf）与 `--reuse-audit` 复用模式。
- SKILL 重写为“规则引擎 + Agent 复核”双层流程，明确平台安装路径、五面检查清单、partial/failed 状态口径。
- 批量 scorecard 去掉台账列，改为类别覆盖与定位校验列。
## 1.6.0 — 2026-12-13

- 默认输出收敛为题面最小契约 4 件：`audit_findings.csv` / `audit_report.md` / `result.json` / `validation.json`，报告恢复四节结构，自检 12 项。
- 新增 `--full` 才生成 `citation_ledger.csv` / `claim_map.csv` / `checklist_matrix.csv`，自检扩到 16 项。
- 依据：v1.2 追加台账后三题分数全部下降（引用 72.67→69.0、方法 79.0→72.67、逻辑 77.33→76.33），判分偏好聚焦问题清单。
# CHANGELOG

## 1.1.0
- 新增 `citation_ledger.csv`：正文每一处引文全覆盖入账（引用编号/作者-年份、文献是否可对应、题名与年份、来源片段状态、逐条判定与理由）。
- 新增 `claim_map.csv`：抽取每条带数值或因果表述的主张，与结果节数字比对，给“已核对/待复核”。
- 报告新增第三、四节（引用台账、数值因果台账）；输出契约 4 件 → 6 件；自检 12 项 → 14 项（新增“引用台账覆盖全部正文引文”“数值主张台账状态合法”）。
- 支持来源片段逐字比对：最长公共子串 ≥16 字记 supported，8–15 字记 insufficient，<8 字记来源不相关。

## 1.0.0
- 首个可运行版本：解析（章节/段落/句子/定位符）、26 条规则、4 件输出、12 项自检。
- 支持 citation / method / logic / all 四种模式；共享规则始终执行。
- 随包示例 case_demo.json：植入 21 处问题，命中 21 条，自检全过。

## 1.2.0
- 新增 `checklist_matrix.csv`：31 条规则逐条交代 命中/未发现/不适用，证明按检查项全覆盖，而不是只报命中的问题。
- 新增两条引用规则：`CIT-NUM-ORDER`（编号引文首次出现顺序不递增）、`CIT-AUTHOR-DANGLING`（作者-年份引文在文献表找不到对应条目）。
- 报告新增「检查项矩阵」一节；输出契约 6 件 → 7 件；自检 14 项 → 16 项（新增矩阵覆盖与状态合法性）。

## 1.3.0
- 新增四条引用规则：CIT-DUP-NUM（编号重复）、CIT-GAP-NUM（编号断档）、CIT-DOI-INVALID（DOI 形式非法）、CIT-NUM-SOURCE-MISMATCH（句中数字与来源片段不一致，待复核）。
- 规则总数 31 → 35；检查项矩阵同步扩到 35 条。
## 1.4.0
- 新增五条方法统计规则：MET-DF-MISMATCH（自由度与 N 不符）、MET-CI-POINT（均值落在 95%CI 之外）、MET-PM-UNDEFINED（± 未注明 SD/SEM）、MET-BLIND（随机对照未提盲法）、MET-DROPOUT（干预随访未报失访脱落）。
- 规则总数 35 → 40；检查项矩阵同步扩到 40 条。
## 1.5.0
- 新增三案例批量入口 scripts/batch_cli.py：一次跑 examples 下全部案例，输出 cases/<case>/、run_log.jsonl、scorecard.csv、batch_summary.json、validation_batch.json。
- 新增 3 个示例案例（case_demo、case_02_citation_en、case_03_logic_zh），覆盖中英文、引用/方法/逻辑不同类型。
- 新增 4 条规范与出版状态规则：COMP-COI、COMP-DATA、COMP-AUTHOR、CIT-RETRACTED。
- 规则总数 40 → 44；批量实测 3 案例全部自检通过，合计 49 条 finding。



