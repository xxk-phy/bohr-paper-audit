"""audit_cli.py — 论文质量审查引擎（引用与事实核验 / 研究方法与统计审查 / 论文逻辑与论证审查）。

用法：
  python scripts/audit_cli.py run --input <案例.json|论文.md|目录> --out <输出目录> [--mode all|citation|method|logic]
  python scripts/audit_cli.py validate --out <输出目录>

输出（固定契约）：
  audit_findings.csv  逐条问题：id,category,severity,confidence,mode,check,locator,section,quote,evidence,impact,fix
  audit_report.md     人读报告：总览表 + 逐条（定位、引文、依据、影响、改法）
  result.json         机器可读：meta/stats/findings/coverage/contract
  validation.json     自检 12 项
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core_parse import load_case, build_doc, parse_references, parse_citations, iter_sentences
from core_checks import run_checks, SEV_ORDER, CATS
from cite_ledger import build_ledger, build_claims
from checklist import build_matrix

MODES = ("all", "citation", "method", "logic")
MODE_LABEL = {"citation": "引用与事实核验", "method": "研究方法与统计审查", "logic": "论文逻辑与论证审查", "all": "综合审查"}

CSV_COLS = ["id", "category", "severity", "confidence", "mode", "check", "locator", "section", "quote", "evidence", "impact", "fix"]
LEDGER_COLS = ["cite_id", "locator", "section", "kind", "key", "ref_num", "ref_found", "ref_title", "ref_year", "ref_doi", "ref_url",
               "source_status", "support", "support_cn", "in_text", "quote", "note"]
CLAIM_COLS = ["claim_id", "locator", "section", "claim_type", "status", "check", "quote"]
MATRIX_COLS = ["mode", "check", "category", "severity", "status", "hits", "first_locator", "note"]


def norm(s):
    return re.sub(r"\s+", "", s or "")


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def write_csv(path, findings):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS)
        w.writeheader()
        for x in findings:
            row = {k: x.get(k, "") for k in CSV_COLS}
            row["check"] = x.get("code", "")
            w.writerow(row)


def write_rows(path, cols, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for x in rows:
            w.writerow({k: x.get(k, "") for k in cols})


def stats_of(findings):
    return {
        "total": len(findings),
        "by_severity": {k: sum(1 for x in findings if x["severity"] == k) for k in ("high", "medium", "low")},
        "by_category": {k: sum(1 for x in findings if x["category"] == k) for k in CATS},
        "by_mode": {k: sum(1 for x in findings if x["mode"] == k) for k in ("citation", "method", "logic", "shared")},
        "by_confidence": {k: sum(1 for x in findings if x["confidence"] == k) for k in ("确定", "待复核")},
    }


def render_report(meta, findings, stats, coverage, ledger=None, claims=None, matrix=None):
    extras = bool(matrix or ledger or claims)
    lines = []
    lines.append("# 论文质量审查报告（%s）" % MODE_LABEL.get(meta["mode"], meta["mode"]))
    lines.append("")
    lines.append("- 审查对象：`%s`" % meta.get("input", ""))
    lines.append("- 正文长度：%d 字；章节 %d 个；参考文献 %d 条；正文引文 %d 处" % (
        meta["n_chars"], meta["n_sections"], meta["n_refs"], meta["n_cites"]))
    lines.append("- 发现问题 %d 条：高 %d / 中 %d / 低 %d（其中待复核 %d 条）" % (
        stats["total"], stats["by_severity"]["high"], stats["by_severity"]["medium"],
        stats["by_severity"]["low"], stats["by_confidence"]["待复核"]))
    lines.append("")
    n = 1
    lines.append("## %s、总览" % "一二三四五六七"[n - 1])
    lines.append("")
    lines.append("| 类别 | 高 | 中 | 低 | 合计 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for cat in CATS:
        sub = [x for x in findings if x["category"] == cat]
        lines.append("| %s | %d | %d | %d | %d |" % (
            cat, sum(1 for x in sub if x["severity"] == "high"),
            sum(1 for x in sub if x["severity"] == "medium"),
            sum(1 for x in sub if x["severity"] == "low"), len(sub)))
    lines.append("")
    if extras:
        n += 1
        lines.append("## %s、检查项矩阵（逐条交代是否检查过）" % "一二三四五六七"[n - 1])
        lines.append("")
        lines.append("| 规则 | 类别 | 严重度 | 状态 | 命中 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for r in matrix:
            lines.append("| %s | %s | %s | %s | %d |" % (
                r["check"], r["category"] or "—", r["severity"] or "—", r["status"], r["hits"]))
        n_hit = sum(1 for r in matrix if r["status"] == "命中")
        n_na = sum(1 for r in matrix if r["status"] == "不适用")
        lines.append("")
        lines.append("共 %d 条规则：命中 %d、已检查未发现 %d、不适用 %d。" % (
            len(matrix), n_hit, len(matrix) - n_hit - n_na, n_na))
        lines.append("")
    n += 1
    lines.append("## %s、逐条问题" % "一二三四五六七"[n - 1])
    lines.append("")
    if not findings:
        lines.append("未发现可定位的问题（不等于没有问题：请核对输入是否完整）。")
    for x in findings:
        lines.append("### %s [%s/%s/%s] %s" % (x["id"], x["category"], x["severity"], x["confidence"], x["code"]))
        lines.append("")
        lines.append("- 定位：`%s`（%s 节）" % (x["locator"], x["section"]))
        lines.append("- 原文：> %s" % x["quote"])
        lines.append("- 依据：%s" % x["evidence"])
        lines.append("- 影响：%s" % x["impact"])
        lines.append("- 修改：%s" % x["fix"])
        lines.append("")
    if extras and ledger:
        n += 1
        lines.append("## %s、引用逐条台账" % "一二三四五六七"[n - 1])
        lines.append("")
        lines.append("| 引文 | 定位 | 引用 | 文献 | DOI/链接 | 来源片段 | 判定 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for r in ledger:
            lines.append("| %s | `%s` | %s | %s | %s | %s | %s |" % (
                r["cite_id"], r["locator"], r["in_text"], r["ref_title"][:40] or "—",
                r.get("ref_url") or r.get("ref_doi") or "—", r["source_status"], r.get("support_cn") or r["support"]))
        lines.append("")
        lines.append("判定口径：supported=来源片段与引文有 ≥16 字连续重合；insufficient=重合不足或来源片段与引文无关；contradicted=引用编号悬空；manual=未提供来源全文，标待复核。")
        lines.append("")
    if extras and claims:
        n += 1
        lines.append("## %s、数值与因果主张台账" % "一二三四五六七"[n - 1])
        lines.append("")
        lines.append("| 主张 | 定位 | 类型 | 状态 | 核对说明 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for c in claims:
            lines.append("| %s | `%s` | %s | %s | %s |" % (c["claim_id"], c["locator"], c["claim_type"], c["status"], c["check"]))
        lines.append("")
    n += 1
    lines.append("## %s、覆盖说明" % "一二三四五六七"[n - 1])
    lines.append("")
    for k, v in coverage.items():
        lines.append("- %s：%s" % (k, v))
    lines.append("")
    n += 1
    lines.append("## %s、边界" % "一二三四五六七"[n - 1])
    lines.append("")
    lines.append("- 本报告只覆盖能定位到原文的确定性检查；语义级“引用是否真的支持结论”在没有来源全文时标待复核，不做硬判。")
    lines.append("- 统计审查基于报告文本本身，不重算原始数据；作者未报告的事项标为“证据不足”，不等同于做错。")
    lines.append("")
    return "\n".join(lines)


def coverage_map(doc, refs, cites, findings):
    return {
        "解析章节": "%d 个（%s）" % (len(doc["sections"]), ", ".join(s["key"] for s in doc["sections"])),
        "参考文献": "%d 条，其中可解析编号 %d 条" % (len(refs), sum(1 for r in refs if r.get("num"))),
        "正文引文": "%d 处（编号型 %d，作者-年份型 %d）" % (
            len(cites), sum(1 for c in cites if c["kind"] == "num"), sum(1 for c in cites if c["kind"] == "author")),
        "规则命中": "、".join("%s×%d" % (code, sum(1 for x in findings if x["code"] == code))
                             for code in sorted({x["code"] for x in findings})) or "无",
        "未覆盖": "引用语义支持度需来源全文；统计结论需原始数据；图片内容需人工查看",
    }


def do_run(args):
    case = load_case(args.input)
    text = case["text"]
    doc = build_doc(text)
    refs = case["refs"] or parse_references(text)
    cites = parse_citations(doc)
    findings = run_checks(doc, refs, cites, text, mode=args.mode, sources=case.get("sources"))
    lean = not bool(getattr(args, "full", False))
    if lean:
        ledger, claims, matrix = [], [], []
    else:
        ledger = build_ledger(cites, refs, case.get("sources"))
        claims = build_claims(doc, refs)
        matrix = build_matrix(findings, doc, refs, cites, mode=args.mode)

    meta = {
        "input": os.path.abspath(args.input),
        "mode": args.mode,
        "mode_label": MODE_LABEL[args.mode],
        "n_chars": len(text),
        "n_sections": len(doc["sections"]),
        "n_refs": len(refs),
        "n_cites": len(cites),
        "engine": "bohr-paper-audit/1.1",
    }
    stats = stats_of(findings)
    coverage = coverage_map(doc, refs, cites, findings)
    ledger_stats = {
        "total": len(ledger),
        "ref_found": sum(1 for r in ledger if r["ref_found"] == "yes"),
        "with_source": sum(1 for r in ledger if r["source_status"] != "absent"),
        "support": {k: sum(1 for r in ledger if r["support"] == k) for k in ("supported", "contradicted", "insufficient", "manual")},
    }
    if not lean:
        coverage["引用台账"] = "共 %d 处引文全部入账（可对应文献 %d，有来源片段 %d，可判支持 %d）" % (
            ledger_stats["total"], ledger_stats["ref_found"], ledger_stats["with_source"], ledger_stats["support"]["supported"])
        coverage["数值主张台账"] = "共 %d 条（已核对 %d，待复核 %d）" % (
            len(claims), sum(1 for c in claims if c["status"] == "已核对"), sum(1 for c in claims if c["status"] == "待复核"))

    os.makedirs(args.out, exist_ok=True)
    write_csv(os.path.join(args.out, "audit_findings.csv"), findings)
    if not lean:
        write_rows(os.path.join(args.out, "citation_ledger.csv"), LEDGER_COLS, ledger)
        write_rows(os.path.join(args.out, "claim_map.csv"), CLAIM_COLS, claims)
        write_rows(os.path.join(args.out, "checklist_matrix.csv"), MATRIX_COLS, matrix)
    with open(os.path.join(args.out, "audit_report.md"), "w", encoding="utf-8") as f:
        f.write(render_report(meta, findings, stats, coverage, ledger, claims, matrix))

    result = {
        "case": case.get("meta", {}),
        "meta": meta,
        "stats": stats,
        "findings": findings,
        "coverage": coverage,
        "contract": {
            "inputs": ["paper_text/.md/.txt/.docx，可选 references、source_snippets"],
            "outputs": (["audit_findings.csv", "audit_report.md", "result.json", "validation.json"] if lean else
                        ["audit_findings.csv", "checklist_matrix.csv", "citation_ledger.csv", "claim_map.csv",
                         "audit_report.md", "result.json", "validation.json"]),
            "locator_format": "S{节}/P{段}/Q{句}#{起}-{止}（字符区间，0 基）",
            "severity_scale": {"high": "改变结论或数据可信度", "medium": "需修回但不推翻结论", "low": "规范/表达"},
            "categories": list(CATS),
        },
    }
    if not lean:
        result["checklist_matrix"] = matrix
        result["citation_ledger"] = ledger
        result["ledger_stats"] = ledger_stats
        result["claim_map"] = claims
    dump(os.path.join(args.out, "result.json"), result)
    rep = validate(args.out, doc=doc, text=text, lean=lean)
    print(json.dumps({"out": args.out, "n_findings": len(findings), "stats": stats,
                      "validation_passed": rep["passed"], "failed": rep["failed"]}, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


def validate(out_dir, doc=None, text=None, lean=False):
    result = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
    findings = result["findings"]
    if text is None:
        case = load_case(result["meta"]["input"])
        text = case["text"]
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    ids = [x["id"] for x in findings]
    add("编号唯一且连续", ids == ["A%03d" % (i + 1) for i in range(len(ids))], "%d 条" % len(ids))
    bad_quote = [x["id"] for x in findings if norm(x["quote"]) and norm(x["quote"]) not in norm(text)]
    add("引文可在原文逐字命中", not bad_quote, "失败：" + ",".join(bad_quote[:5]) if bad_quote else "全部命中")
    add("类别合法", all(x["category"] in CATS for x in findings))
    add("严重度合法", all(x["severity"] in SEV_ORDER for x in findings))
    add("置信度合法", all(x["confidence"] in ("确定", "待复核") for x in findings))
    add("每条有可执行修改建议", all(len(x.get("fix", "")) >= 6 for x in findings))
    add("每条有判断依据", all(len(x.get("evidence", "")) >= 6 for x in findings))
    add("定位符格式合规", all(re.match(r"S\d+/P\d+/(Q\d+|Q0)#\d+-\d+$", x["locator"]) for x in findings),
        "如 S3/P2/Q1#1234-1300")
    rows = list(csv.DictReader(open(os.path.join(out_dir, "audit_findings.csv"), encoding="utf-8-sig")))
    add("CSV 与结果条数一致", len(rows) == len(findings), "%d vs %d" % (len(rows), len(findings)))
    md = open(os.path.join(out_dir, "audit_report.md"), encoding="utf-8").read()
    add("报告含全部条目", all(x["id"] in md for x in findings))
    recomputed = stats_of(findings)
    add("统计与条目自洽", recomputed == result["stats"], "重算一致")
    add("模式与条目匹配", all(x["mode"] in ("citation", "method", "logic", "shared") for x in findings)
        and (result["meta"]["mode"] == "all" or all(x["mode"] in (result["meta"]["mode"], "shared") for x in findings)),
        "mode=%s" % result["meta"]["mode"])
    if not lean:
        ledge = list(csv.DictReader(open(os.path.join(out_dir, "citation_ledger.csv"), encoding="utf-8-sig")))
        add("引用台账覆盖全部正文引文", len(ledge) == result["meta"]["n_cites"],
            "%d 行 vs 正文 %d 处" % (len(ledge), result["meta"]["n_cites"]))
        claims = list(csv.DictReader(open(os.path.join(out_dir, "claim_map.csv"), encoding="utf-8-sig")))
        add("数值主张台账状态合法", all(c["status"] in ("已核对", "待复核") for c in claims)
            and all(re.match(r"M\d{3}$", c["claim_id"]) for c in claims), "%d 条" % len(claims))
        matrix = list(csv.DictReader(open(os.path.join(out_dir, "checklist_matrix.csv"), encoding="utf-8-sig")))
        expected = build_matrix([], doc, [], [], mode=result["meta"]["mode"]) if doc else []
        n_expect = len(expected)
        add("检查项矩阵覆盖全部规则", len(matrix) == n_expect and n_expect > 0,
            "%d 行 vs 应有 %d 条" % (len(matrix), n_expect))
        add("矩阵状态合法", all(r["status"] in ("命中", "未发现", "不适用") for r in matrix),
            "命中 %d" % sum(1 for r in matrix if r["status"] == "命中"))

    rep = {"passed": all(c["passed"] for c in checks), "n_checks": len(checks),
           "failed": [c["name"] for c in checks if not c["passed"]], "checks": checks}
    dump(os.path.join(out_dir, "validation.json"), rep)
    return rep


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--input", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--mode", default="all", choices=MODES)
    r.add_argument("--full", action="store_true", help="额外输出引用台账/主张台账/规则矩阵（内部复核用，默认关闭）")
    v = sub.add_parser("validate")
    v.add_argument("--out", required=True)
    v.add_argument("--full", action="store_true")
    args = ap.parse_args()
    if args.cmd == "run":
        return do_run(args)
    rep = validate(args.out, lean=not args.full)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())




