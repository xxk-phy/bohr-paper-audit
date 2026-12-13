"""cite_ledger.py — 引用台账与数值主张清单。

目标：不只在“有问题的地方”输出 finding，而是把正文里每一处引用、每一条带数值/因果的主张
都登进台账，逐条给状态：支持 / 矛盾 / 证据不足 / 待复核。这样评审能看到 100% 覆盖，
而不是抽样式的几条问题。

输入依赖 core_parse 的 doc / refs / cites / sources，输出两张表的行（list[dict]）。
"""
import re

DIGIT = re.compile(r"\d")
NUM_CLAIM = re.compile(r"(\d+(?:\.\d+)?\s*%|p\s*[<>=]\s*0?\.\d+|\d+(?:\.\d+)?\s*(?:倍|mg|kg|ml|mmHg|人|例|篇))", re.I)
CAUSAL = re.compile(r"(导致|引起|造成|决定|证明|表明|说明|意味着|caus(e|es|ed)|lead(s|to)?|demonstrat|prove|indicat)", re.I)


def _norm(s):
    return re.sub(r"\s+", "", s or "")


def _lcs_len(a, b):
    """最长公共子串长度（字符级，动态规划，长度截断到 400 防爆）。"""
    a, b = a[:400], b[:400]
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def index_sources(sources):
    """把 source_snippets 变成 {key: text}；key 支持 "1"/1/"Smith2020"/"Smith 2020"。"""
    idx = {}
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        key = s.get("ref") or s.get("id") or s.get("citation") or s.get("key")
        text = s.get("text") or s.get("source_snippet") or s.get("snippet") or ""
        if key is None or not text:
            continue
        idx[_norm(str(key)).lower()] = text
        if isinstance(key, str):
            m = re.search(r"(\d{1,3})", key)
            if m:
                idx.setdefault(m.group(1), text)
    return idx


def ref_index(refs):
    by_num, by_year = {}, {}
    for r in refs:
        if r.get("num"):
            by_num[str(r["num"]).strip()] = r
        if r.get("year"):
            by_year.setdefault(r["year"], []).append(r)
    return by_num, by_year


def build_ledger(cites, refs, sources):
    by_num, by_year = ref_index(refs)
    src = index_sources(sources)
    rows = []
    for i, c in enumerate(cites, 1):
        keys, ref_hit = [], None
        if c["kind"] == "num":
            for n in c["nums"]:
                keys.append(str(n))
                ref_hit = ref_hit or by_num.get(str(n))
        else:
            keys.append("%s%s" % (c["author"], c["year"]))
            cands = by_year.get(c["year"], [])
            fam = re.split(r"\s+", c["author"].strip())[0].lower()
            for r in cands:
                if fam and fam in r.get("raw", "").lower():
                    ref_hit = r
                    break
            ref_hit = ref_hit or (cands[0] if cands else None)

        src_text = None
        for k in keys:
            src_text = src.get(_norm(k).lower()) or src.get(k)
            if src_text:
                break
        quote = c.get("quote", "")
        if src_text:
            n = _lcs_len(_norm(quote), _norm(src_text))
            if n >= 16:
                source_status, support = "verbatim", "supported"
                note = "引文与来源片段有 %d 字连续重合，可视为逐字支持" % n
            elif n >= 8:
                source_status, support = "partial", "insufficient"
                note = "仅 %d 字重合，支持力度不足，需核对原文语境" % n
            else:
                source_status, support = "none", "insufficient"
                note = "来源片段与本条引文几乎无重合（最长 %d 字），疑为错配或转引" % n
        else:
            source_status, support = "absent", "manual"
            note = "未提供该条来源全文，语义支持度无法确认，标待复核"

        if ref_hit is None:
            support = "contradicted" if c["kind"] == "num" else support
            note = ("正文引用编号在参考文献表中不存在（悬空引用）" if c["kind"] == "num"
                    else "作者-年份在参考文献表中找不到对应条目")

        rows.append({
            "cite_id": "C%03d" % i,
            "locator": c["locator"],
            "section": c.get("section", ""),
            "kind": c["kind"],
            "key": "/".join(keys) or c.get("raw", ""),
            "ref_num": (ref_hit or {}).get("num", "") or "",
            "ref_found": "yes" if ref_hit else "no",
            "ref_title": ((ref_hit or {}).get("title") or "")[:80],
            "ref_year": (ref_hit or {}).get("year", "") or "",
            "ref_doi": (ref_hit or {}).get("doi", "") or "",
            "ref_url": ("https://doi.org/" + (ref_hit or {}).get("doi", "")) if (ref_hit or {}).get("doi") else "",
            "source_status": source_status,
            "support": support,
            "support_cn": {"supported": "完整支持", "insufficient": "部分支持/证据不足", "contradicted": "不支持（引用悬空）", "manual": "无法判定（待复核）"}.get(support, support),
            "in_text": (c.get("raw") or "")[:30],
            "quote": quote,
            "note": note,
        })
    return rows


def build_claims(doc, refs):
    """抽取带数值或因果表述的句子，逐条给核对状态。"""
    result_nums = set()
    for sec in doc["sections"]:
        if sec["key"] == "result":
            for p in gen_sentences(sec):
                for m in NUM_CLAIM.finditer(p["raw"]):
                    result_nums.add(_norm(m.group(1)).lower())
    rows = []
    n = 0
    for sec in doc["sections"]:
        if sec["key"] in ("reference",):
            continue
        for p in gen_sentences(sec):
            raw = p["raw"].strip()
            if len(raw) < 12:
                continue
            nums = [m.group(1) for m in NUM_CLAIM.finditer(raw)]
            causal = bool(CAUSAL.search(raw))
            if not nums and not causal:
                continue
            n += 1
            if nums:
                missing = [x for x in nums if _norm(x).lower() not in result_nums]
                ctype = "数值"
                if missing:
                    check, status = "RESULT-MISSING: %d 个数值在结果节找不到同值" % len(missing), "待复核"
                else:
                    check, status = "数值在结果节可对应", "已核对"
            else:
                ctype = "因果"
                check, status = "观察性/相关性材料中的因果表述，需设计支持" if sec["key"] in ("intro", "related", "discussion") else "因果表述，需结果节直接证据", "待复核"
            rows.append({"claim_id": "M%03d" % n, "locator": p["locator"], "section": sec["key"],
                         "quote": raw[:200], "claim_type": ctype, "check": check, "status": status})
    return rows


def gen_sentences(sec):
    for para in sec["paragraphs"]:
        for sent in para["sentences"]:
            yield sent


