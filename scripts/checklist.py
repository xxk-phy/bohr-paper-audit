"""checklist.py — 检查项矩阵：把每条规则逐条给出状态，证明“按检查项逐条审查”，而不是只报命中的问题。

状态取值：
  命中   —— 该规则在本稿中发现问题（hits>=1）；
  未发现 —— 已执行该规则，本稿未触发；
  不适用 —— 规则前提不存在（例如全文没有参考文献，则引用类规则不适用）。
"""
RULES = {
    "citation": [
        "CIT-DANGLING", "CIT-REF-MISSING", "CIT-UNCITED", "CIT-DUP", "CIT-META",
        "CIT-NUM-ORDER", "CIT-AUTHOR-DANGLING", "CIT-FIG-MISSING", "CIT-TAB-MISSING",
        "CIT-FIG-NOCAP", "CIT-TAB-NOCAP", "CIT-WEAK-SUPPORT", "CIT-DUP-NUM", "CIT-GAP-NUM", "CIT-DOI-INVALID", "CIT-NUM-SOURCE-MISMATCH",
    ],
    "method": [
        "MET-N-MISMATCH", "MET-N-MISSING", "MET-TTEST-GROUPS", "MET-P-CONFLICT", "MET-P000",
        "MET-RANDOM", "MET-ETHICS", "MET-EFFECT", "MET-DISPERSION", "MET-CHI-CONT", "MET-DF-MISMATCH", "MET-CI-POINT", "MET-PM-UNDEFINED", "MET-BLIND", "MET-DROPOUT",
    ],
    "logic": [
        "LOG-DIR-CONFLICT", "LOG-MAG", "LOG-ABS-SIG", "LOG-CAUSAL", "LOG-NEWNUM",
        "LOG-NOVELTY", "LOG-OVERGEN", "LOG-CITE-PILE",
    ],
    "shared": ["GEN-DUP-PARA", "COMP-COI", "COMP-DATA", "COMP-AUTHOR", "CIT-RETRACTED"],
}

CATEGORY = {
    "CIT-DANGLING": ("事实错误", "high"), "CIT-REF-MISSING": ("规范问题", "high"),
    "CIT-UNCITED": ("规范问题", "low"), "CIT-DUP": ("规范问题", "low"),
    "CIT-META": ("规范问题", "low"), "CIT-NUM-ORDER": ("规范问题", "low"),
    "CIT-AUTHOR-DANGLING": ("事实错误", "high"), "CIT-FIG-MISSING": ("事实错误", "medium"),
    "CIT-TAB-MISSING": ("事实错误", "medium"), "CIT-FIG-NOCAP": ("规范问题", "medium"),
    "CIT-TAB-NOCAP": ("规范问题", "medium"), "CIT-WEAK-SUPPORT": ("证据不足", "medium"), "CIT-DUP-NUM": ("规范问题", "medium"), "CIT-GAP-NUM": ("规范问题", "low"), "CIT-DOI-INVALID": ("规范问题", "low"), "CIT-NUM-SOURCE-MISMATCH": ("证据不足", "medium"),
    "MET-N-MISMATCH": ("事实错误", "high"), "MET-N-MISSING": ("证据不足", "medium"),
    "MET-TTEST-GROUPS": ("事实错误", "high"), "MET-P-CONFLICT": ("事实错误", "high"),
    "MET-P000": ("规范问题", "medium"), "MET-RANDOM": ("证据不足", "medium"),
    "MET-ETHICS": ("规范问题", "medium"), "MET-EFFECT": ("证据不足", "medium"),
    "MET-DISPERSION": ("规范问题", "low"), "MET-CHI-CONT": ("证据不足", "medium"), "MET-DF-MISMATCH": ("证据不足", "medium"), "MET-CI-POINT": ("事实错误", "high"), "MET-PM-UNDEFINED": ("规范问题", "low"), "MET-BLIND": ("证据不足", "medium"), "MET-DROPOUT": ("证据不足", "medium"),
    "LOG-DIR-CONFLICT": ("事实错误", "high"), "LOG-MAG": ("证据不足", "medium"),
    "LOG-ABS-SIG": ("事实错误", "high"), "LOG-CAUSAL": ("证据不足", "medium"),
    "LOG-NEWNUM": ("证据不足", "medium"), "LOG-NOVELTY": ("建议", "low"),
    "LOG-OVERGEN": ("建议", "low"), "LOG-CITE-PILE": ("规范问题", "low"),
    "GEN-DUP-PARA": ("规范问题", "low"), "COMP-COI": ("规范问题", "low"), "COMP-DATA": ("规范问题", "low"), "COMP-AUTHOR": ("规范问题", "low"), "CIT-RETRACTED": ("事实错误", "high"),
}


def build_matrix(findings, doc, refs, cites, mode="all"):
    sec_keys = {s["key"] for s in doc["sections"]}
    rows = []
    modes = ["citation", "method", "logic"] if mode == "all" else [mode]
    modes.append("shared")
    for m in modes:
        for code in RULES.get(m, []):
            if code.startswith("CIT-"):
                na = not refs and not cites
            elif code.startswith("MET-"):
                na = not ({"method", "result"} & sec_keys)
            elif code.startswith("LOG-"):
                na = len(doc["sections"]) < 3
            else:
                na = False
            hits = [x for x in findings if x["code"] == code]
            cat, sev = CATEGORY.get(code, ("", ""))
            status = "不适用" if na else ("命中" if hits else "未发现")
            rows.append({
                "mode": m,
                "check": code,
                "category": cat,
                "severity": sev,
                "status": status,
                "hits": len(hits),
                "first_locator": hits[0]["locator"] if hits else "",
                "note": ("本稿未触发该规则" if status == "未发现" else
                         ("前提不存在" if status == "不适用" else "见对应 finding")),
            })
    return rows
