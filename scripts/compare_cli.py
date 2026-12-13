"""compare_cli.py — 对照两次运行（基础 Agent vs 加载 Skill），输出可复核差异。

用法：
  python scripts/compare_cli.py --base base/result.json --skill skill/result.json --out compare

输出：
  comparison.md   人读：条数、严重度、类别覆盖、重合/新增/遗漏
  comparison.json 机器可读：同上，含每个新增/遗漏条目的定位符与引文

用途：平台若提供同案例的 baseline 结果，用本脚本生成“使用增益”的可验证记录；
没有 baseline 时也可比较两次自跑，检查稳定性。不伪造分数。
"""
import argparse
import json
import os
import re


def load(path):
    d = json.load(open(path, encoding="utf-8"))
    if isinstance(d, dict) and isinstance(d.get("findings"), list):
        return d["findings"]
    if isinstance(d, list):
        return d
    raise ValueError("找不到 findings 数组：%s" % path)


def span(f):
    m = re.search(r"#(\d+)-(\d+)$", f.get("locator", ""))
    if m:
        return int(m.group(1)), int(m.group(2))
    q = f.get("quote", "")
    return (0, len(q)) if q else (0, 0)


def overlap(a, b):
    s1, e1 = span(a)
    s2, e2 = span(b)
    inter = max(0, min(e1, e2) - max(s1, s2))
    return inter / max(1, min(e1 - s1, e2 - s2))


def idx(findings, other, th=0.6):
    hit = set()
    for i, f in enumerate(findings):
        if any(overlap(f, g) >= th for g in other):
            hit.add(i)
    return hit


def stats(fs):
    sev = {k: sum(1 for f in fs if f.get("severity") == k) for k in ("high", "medium", "low")}
    cats = {}
    for f in fs:
        cats[f.get("category", "?")] = cats.get(f.get("category", "?"), 0) + 1
    return {"total": len(fs), "by_severity": sev, "by_category": cats,
            "pending_review": sum(1 for f in fs if f.get("confidence") == "待复核")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out", default="compare")
    ap.add_argument("--threshold", type=float, default=0.6)
    args = ap.parse_args()
    base, skill = load(args.base), load(args.skill)
    sb, ss = stats(base), stats(skill)
    b_hit = idx(base, skill, args.threshold)
    s_hit = idx(skill, base, args.threshold)
    only_base = [base[i] for i in range(len(base)) if i not in b_hit]
    only_skill = [skill[i] for i in range(len(skill)) if i not in s_hit]
    delta = {
        "base": sb, "skill": ss,
        "delta_total": ss["total"] - sb["total"],
        "delta_high": ss["by_severity"]["high"] - sb["by_severity"]["high"],
        "overlap": len(base) - len(only_base),
        "only_base": len(only_base), "only_skill": len(only_skill),
        "only_base_items": only_base, "only_skill_items": only_skill,
        "note": "按定位符字符区间重合 ≥%.0f%% 视为同一条；未比较语义正确性，正确性需人工复核。" % (args.threshold * 100),
    }
    os.makedirs(args.out, exist_ok=True)
    json.dump(delta, open(os.path.join(args.out, "comparison.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    lines = ["# 对照结果（基础 vs Skill）", "",
             "| 指标 | 基础 | Skill | 差值 |", "| --- | --- | --- | --- |",
             "| 问题总数 | %d | %d | %+d |" % (sb["total"], ss["total"], ss["total"] - sb["total"]),
             "| 高严重度 | %d | %d | %+d |" % (sb["by_severity"]["high"], ss["by_severity"]["high"],
                                           ss["by_severity"]["high"] - sb["by_severity"]["high"]),
             "| 待复核 | %d | %d | %+d |" % (sb["pending_review"], ss["pending_review"],
                                          ss["pending_review"] - sb["pending_review"]),
             "| 重合条目 | — | %d | — |" % (len(base) - len(only_base)),
             "| 仅基础有 | %d | — | — |" % len(only_base),
             "| 仅 Skill 有 | — | %d | — |" % len(only_skill), "",
             "说明：按定位符字符区间重合判定同一条；本表只比较覆盖与差异，语义正确性需人工复核。", ""]
    if only_skill:
        lines.append("## Skill 新增条目")
        for f in only_skill[:20]:
            lines.append("- `%s` %s（%s）%s" % (f.get("locator"), f.get("category"), f.get("severity"), f.get("quote", "")[:80]))
    if only_base:
        lines.append("## 基础有、Skill 遗漏")
        for f in only_base[:20]:
            lines.append("- `%s` %s（%s）%s" % (f.get("locator"), f.get("category"), f.get("severity"), f.get("quote", "")[:80]))
    open(os.path.join(args.out, "comparison.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(json.dumps({k: delta[k] for k in ("base", "skill", "delta_total", "overlap", "only_base", "only_skill")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
