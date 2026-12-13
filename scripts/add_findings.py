"""add_findings.py — 把执行 Agent 人工复核出的补充问题并入规则结果。

规则引擎负责“稳定召回 + 精确定位”；Agent 负责“读懂论文、补漏、纠错”。
Agent 只需给出 quote（原文逐字）、category、severity、evidence、impact、fix，
本脚本负责：定位符计算、逐字校验、与既有条目去重、重新编号、重算统计、
重渲染报告、重跑 12 项自检。quote 命中不了原文字符串的条目会被拒绝并列出原因，
绝不允许把编造的引文写进审查单。

用法：
  python scripts/add_findings.py --text paper.md --out out --add agent_findings.json
  python scripts/add_findings.py --text paper.md --out out --add agent_findings.json --dry-run

agent_findings.json 结构：
  {"findings": [{"quote": "...", "category": "事实错误|证据不足|规范问题|建议",
                 "severity": "high|medium|low", "confidence": "确定|待复核",
                 "mode": "citation|method|logic|shared", "check": "人工复核",
                 "evidence": "...", "impact": "...", "fix": "..."}]}
也可直接给数组。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from core_parse import build_doc, parse_references, parse_citations, iter_sentences
from core_checks import SEV_ORDER, CATS
from audit_cli import norm, stats_of, coverage_map, render_report, write_csv, dump, validate

MODES = ("citation", "method", "logic", "shared")
DEFAULT = {"category": "规范问题", "severity": "medium", "confidence": "待复核",
           "mode": "shared", "code": "MANUAL-REVIEW", "evidence": "", "impact": "", "fix": ""}


def find_span(text, quote):
    """返回 quote 在原文的字符区间；优先精确匹配，其次忽略空白匹配。"""
    if not quote:
        return None
    idx = text.find(quote)
    if idx >= 0:
        return idx, idx + len(quote)
    nq = norm(quote)
    if not nq:
        return None
    mapping, buf = [], []
    for i, ch in enumerate(text):
        if not ch.isspace():
            buf.append(ch)
            mapping.append(i)
    if nq not in "".join(buf):
        return None
    pos = "".join(buf).find(nq)
    return mapping[pos], mapping[pos + len(nq) - 1] + 1


def locator_for(doc, start, end):
    for sec, para, sent in iter_sentences(doc):
        if sent["start"] <= start < sent["end"] or (start <= sent["start"] and end <= sent["end"]):
            return "S%d/P%d/Q%d#%d-%d" % (sec["index"], para["index"], sent["index"], start, end)
    for sec in doc["sections"]:
        if sec["start"] <= start < sec["end"]:
            return "S%d/P1/Q1#%d-%d" % (sec["index"], start, end)
    return "S1/P1/Q1#%d-%d" % (start, end)


def overlap(a, b):
    s1, e1 = a
    s2, e2 = b
    inter = max(0, min(e1, e2) - max(s1, s2))
    return inter / max(1, min(e1 - s1, e2 - s2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True, help="论文正文文件（.md/.txt）")
    ap.add_argument("--out", required=True, help="audit_cli 的输出目录（含 result.json）")
    ap.add_argument("--add", required=True, help="Agent 补充条目 JSON")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-add", type=int, default=40)
    args = ap.parse_args()

    raw_text = open(args.text, encoding="utf-8", errors="replace").read()
    text = raw_text
    try:
        obj = json.loads(raw_text)
        if isinstance(obj, dict):
            text = obj.get("paper_text") or obj.get("text") or obj.get("content") or raw_text
    except Exception:
        pass
    doc = build_doc(text)
    result_path = os.path.join(args.out, "result.json")
    result = json.load(open(result_path, encoding="utf-8"))
    findings = result.get("findings") or []
    raw = json.load(open(args.add, encoding="utf-8"))
    adds = raw.get("findings") if isinstance(raw, dict) else raw
    drop_spec = raw.get("drop") if isinstance(raw, dict) else None
    if adds is None:
        adds = []
    if not isinstance(adds, list):
        print(json.dumps({"error": "补充文件必须是数组或含 findings 数组"}, ensure_ascii=False))
        return 2
    adds = adds[:args.max_add]

    dropped, drop_reasons = [], {}
    if isinstance(drop_spec, list):
        for d in drop_spec:
            if isinstance(d, str):
                d = {"id": d}
            if isinstance(d, dict) and d.get("id"):
                drop_reasons[str(d["id"])] = d.get("reason") or "人工复核判定为误报"
        if drop_reasons:
            kept = []
            for f in findings:
                if f.get("id") in drop_reasons:
                    dropped.append({"id": f["id"], "code": f.get("code"), "reason": drop_reasons[f["id"]]})
                else:
                    kept.append(f)
            findings = kept

    spans = []
    for f in findings:
        sp = find_span(text, f.get("quote", ""))
        spans.append(sp)

    accepted, rejected = [], []
    for i, item in enumerate(adds):
        item = dict(item or {})
        quote = (item.get("quote") or "").strip()
        if len(quote) < 8:
            rejected.append({"index": i, "reason": "quote 过短（<8 字），无法可靠定位", "quote": quote[:80]})
            continue
        if len((item.get("evidence") or "").strip()) < 6 or len((item.get("fix") or "").strip()) < 6:
            rejected.append({"index": i, "reason": "evidence/fix 少于 6 字，需写清依据与可执行改法", "quote": quote[:80]})
            continue
        sp = find_span(text, quote)
        if not sp:
            rejected.append({"index": i, "reason": "quote 无法在原文逐字命中", "quote": quote[:80]})
            continue
        start, end = sp
        dup = any(s and overlap((start, end), s) >= 0.8 for s in spans)
        if dup:
            rejected.append({"index": i, "reason": "与既有条目定位重叠 ≥80%，视为重复", "quote": quote[:80]})
            continue
        cat = item.get("category") if item.get("category") in CATS else DEFAULT["category"]
        sev = item.get("severity") if item.get("severity") in SEV_ORDER else DEFAULT["severity"]
        conf = item.get("confidence") if item.get("confidence") in ("确定", "待复核") else DEFAULT["confidence"]
        mode = item.get("mode") if item.get("mode") in MODES else DEFAULT["mode"]
        f = {
            "id": "", "category": cat, "severity": sev, "confidence": conf, "mode": mode,
            "code": item.get("check") or item.get("code") or DEFAULT["code"],
            "locator": locator_for(doc, start, end),
            "section": next((s["title"] for s in doc["sections"] if s["start"] <= start < s["end"]), ""),
            "quote": quote,
            "evidence": item.get("evidence") or "人工复核：该表述与稿件其他部分或方法学常识不一致。",
            "impact": item.get("impact") or "影响读者对结论的信任，需作者回应。",
            "fix": item.get("fix") or "在对应位置补充依据或改写表述。",
        }
        accepted.append(f)
        spans.append((start, end))

    merged = findings + accepted
    merged.sort(key=lambda x: (x.get("locator", ""), x.get("code", "")))
    for i, f in enumerate(merged):
        f["id"] = "A%03d" % (i + 1)

    if args.dry_run:
        print(json.dumps({"accepted": len(accepted), "rejected": rejected, "dropped": dropped,
                          "would_total": len(merged)}, ensure_ascii=False, indent=2))
        return 0

    refs = parse_references(text)
    cites = parse_citations(doc)
    meta = result["meta"]
    meta.update({"n_chars": len(text), "n_sections": len(doc["sections"]),
                 "n_refs": len(refs), "n_cites": len(cites)})
    stats = stats_of(merged)
    coverage = coverage_map(doc, refs, cites, merged)
    result["findings"] = merged
    result["stats"] = stats
    result["coverage"] = coverage
    result["meta"] = meta
    result["contract"]["outputs"] = ["audit_findings.csv", "audit_report.md", "result.json", "validation.json"]
    dump(result_path, result)
    write_csv(os.path.join(args.out, "audit_findings.csv"), merged)
    with open(os.path.join(args.out, "audit_report.md"), "w", encoding="utf-8") as fh:
        fh.write(render_report(meta, merged, stats, coverage,
                               result.get("citation_ledger"), result.get("claim_map"), result.get("checklist_matrix")))
    rep = validate(args.out, doc=doc, text=text, lean=True)
    print(json.dumps({"accepted": len(accepted), "rejected": rejected, "dropped": dropped, "total": len(merged),
                      "validation_passed": rep["passed"], "failed": rep["failed"]}, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())




