"""core_parse.py — 论文文本解析：章节 / 段落 / 句子 / 定位符 / 引文 / 参考文献。

设计目标：任何一步都不靠模型猜测，所有定位符都能回到原文的确切字符区间，
后续 audit 里每条结论都能用 quote 在原文里逐字命中（validation 会验）。
"""
import re
import json
import os

CJK = r"\u4e00-\u9fff"

SECTION_ALIASES = [
    ("abstract", ["摘要", "abstract", "概要"]),
    ("intro", ["引言", "前言", "introduction", "背景", "background"]),
    ("related", ["相关工作", "文献综述", "related work", "研究现状"]),
    ("method", ["方法", "材料与方法", "method", "methods", "实验设计", "研究方法"]),
    ("result", ["结果", "results", "实验结果", "findings"]),
    ("discussion", ["讨论", "discussion"]),
    ("conclusion", ["结论", "conclusion", "总结", "结论与展望"]),
    ("reference", ["参考文献", "references", "reference", "文献列表"]),
]

HEAD_PATTERNS = [
    re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$"),
    re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,2})[\.、]\s*(\S.{0,40})$"),
    re.compile(r"^\s*([一二三四五六七八九十]{1,3})[、\.]\s*(\S.{0,40})$"),
    re.compile(r"^\s*第[一二三四五六七八九十\d]{1,3}[章节部分]\s*[:：]?\s*(\S.{0,40})$"),
]


def read_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        data = json.load(open(path, encoding="utf-8"))
        for key in ("paper_text", "text", "content", "manuscript", "paper"):
            if isinstance(data.get(key), str):
                return data[key]
        raise ValueError("JSON 输入里找不到 paper_text/text/content 字段")
    if ext == ".docx":
        try:
            import docx  # python-docx
        except ImportError:
            raise RuntimeError("读取 .docx 需要 python-docx：pip install python-docx")
        d = docx.Document(path)
        return "\n".join(p.text for p in d.paragraphs)
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def classify_heading(text):
    low = text.strip().lower()
    for key, aliases in SECTION_ALIASES:
        for a in aliases:
            if low == a or low.startswith(a + "：") or low.startswith(a + ":"):
                return key
        if re.match(rf"^{re.escape(a)}\s*[（(]", low):
            return key
    for key, aliases in SECTION_ALIASES:
        for a in aliases:
            if len(a) >= 4 and a in low:
                return key
    return None


def split_sections(text):
    """返回 [{key,title,start,end,raw}]，key 取 SECTION_ALIASES 的英文键或 sec{n}。"""
    lines = text.split("\n")
    marks = []  # (line_index, key, title)
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or len(s) > 60:
            continue
        title = None
        for pat in HEAD_PATTERNS:
            m = pat.match(s)
            if m:
                title = (m.group(m.lastindex) if m.lastindex else m.group(1)).strip()
                break
        key = classify_heading(title if title else s)
        if key or (title and re.match(r"^(图|表|figure|table)\s*\d", title.strip(), re.I) is False and len(s) <= 28 and not s.endswith("。")):
            if key is None and title is None:
                continue
            if key is None:
                key = "sec%d" % (len(marks) + 1)
            marks.append((i, key, (title or s)))
    if not marks:
        return [{"key": "sec1", "title": "", "start": 0, "end": len(text), "raw": text}]
    out = []
    for idx, (li, key, title) in enumerate(marks):
        start = sum(len(x) + 1 for x in lines[:li])
        end = sum(len(x) + 1 for x in lines[:marks[idx + 1][0]]) if idx + 1 < len(marks) else len(text)
        out.append({"key": key, "title": title, "start": start, "end": end, "raw": text[start:end]})
    return out


SENT_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+(?=[A-Z\u4e00-\u9fff])")


def split_paragraphs(raw):
    parts = re.split(r"\n\s*\n", raw)
    paras, cursor = [], 0
    for p in parts:
        idx = raw.find(p, cursor)
        if idx < 0:
            idx = cursor
        paras.append({"start": idx, "end": idx + len(p), "raw": p})
        cursor = idx + len(p)
    return paras


def split_sentences(para_raw):
    out, pos = [], 0
    for m in SENT_SPLIT.finditer(para_raw):
        seg = para_raw[pos:m.start()]
        if seg.strip():
            out.append({"start": pos, "end": m.start(), "raw": seg})
        pos = m.end()
    tail = para_raw[pos:]
    if tail.strip():
        out.append({"start": pos, "end": len(para_raw), "raw": tail})
    return out


def build_doc(text):
    secs = split_sections(text)
    doc = {"text": text, "sections": []}
    for si, s in enumerate(secs):
        sec = {"index": si + 1, "key": s["key"], "title": s["title"], "start": s["start"], "end": s["end"], "paragraphs": []}
        for pi, p in enumerate(split_paragraphs(s["raw"])):
            p_abs_start = s["start"] + p["start"]
            para = {"index": pi + 1, "start": p_abs_start, "end": s["start"] + p["end"], "raw": p["raw"], "sentences": []}
            for qi, q in enumerate(split_sentences(p["raw"])):
                sent = {"index": qi + 1, "start": p_abs_start + q["start"], "end": p_abs_start + q["end"], "raw": q["raw"]}
                sent["locator"] = "S%d/P%d/Q%d#%d-%d" % (si + 1, pi + 1, qi + 1, sent["start"], sent["end"])
                para["sentences"].append(sent)
            sec["paragraphs"].append(para)
        doc["sections"].append(sec)
    return doc


def iter_sentences(doc, keys=None):
    for sec in doc["sections"]:
        if keys and sec["key"] not in keys:
            continue
        for para in sec["paragraphs"]:
            for sent in para["sentences"]:
                yield sec, para, sent


REF_HEAD = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[\.、\)])\s*(.+)$")
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def parse_references(text):
    """解析参考文献表：支持 [1] / 1. / 作者-年份 三种条目形态。"""
    secs = split_sections(text)
    ref_raw = None
    for s in secs:
        if s["key"] == "reference":
            ref_raw = s["raw"]
            break
    if not ref_raw:
        m = re.search(r"(参考文献|References)\s*\n", text, re.I)
        if m:
            ref_raw = text[m.end():]
    if not ref_raw:
        return []
    refs, cur = [], None
    for line in ref_raw.split("\n"):
        s = line.strip()
        if not s or classify_heading(s) == "reference":
            continue
        m = REF_HEAD.match(s)
        if m and (m.group(1) or m.group(2)):
            if cur:
                refs.append(cur)
            cur = {"num": m.group(1) or m.group(2), "raw": m.group(3).strip(), "start_line": s}
        elif cur is not None and len(s) > 12 and not re.match(r"^\[?\d{1,3}\]?$", s):
            cur["raw"] += " " + s
        elif cur is None and len(s) > 20:
            cur = {"num": None, "raw": s, "start_line": s}
    if cur:
        refs.append(cur)
    for r in refs:
        raw = r["raw"]
        dm = DOI_RE.search(raw)
        r["doi"] = dm.group(0).rstrip(".").lower() if dm else None
        ym = YEAR_RE.search(raw)
        r["year"] = ym.group(0) if ym else None
        qm = re.search(r"[\"“](.{6,120}?)[\"”]", raw)
        if qm:
            r["title"] = qm.group(1).strip()
        else:
            seg = re.split(r"[.。]\s*", raw)
            cand = [x for x in seg if len(x) > 12 and not YEAR_RE.fullmatch(x.strip())]
            r["title"] = cand[0].strip() if cand else raw[:80]
        r["bare"] = bool(r["num"] is None and r["year"] is None)
    return refs


CITE_NUM = re.compile(r"\[(\d{1,3}(?:\s*[-,，–]\s*\d{1,3})*)\]")
CITE_AUTHOR = re.compile(r"([A-Z][A-Za-z\-']{2,20}(?:\s+et\s+al\.?)?)[,，]?\s*[（(]?(19|20)\d{2}[）)]?")


def expand_nums(spec):
    nums = set()
    for part in re.split(r"[,，]", spec):
        part = part.strip()
        m = re.match(r"^(\d{1,3})\s*[-–]\s*(\d{1,3})$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < a <= b <= a + 50:
                nums.update(range(a, b + 1))
        elif part.isdigit():
            nums.add(int(part))
    return sorted(nums)


def parse_citations(doc):
    """返回引文列表：数值型 [n] 与 作者-年份 型。参考文献段自身不计。"""
    cites = []
    for sec, para, sent in iter_sentences(doc):
        if sec["key"] == "reference":
            continue
        for m in CITE_NUM.finditer(sent["raw"]):
            cites.append({"kind": "num", "nums": expand_nums(m.group(1)), "raw": m.group(0),
                          "locator": sent["locator"], "quote": sent["raw"].strip()[:160],
                          "section": sec["key"], "offset": sent["start"] + m.start()})
        for m in CITE_AUTHOR.finditer(sent["raw"]):
            cites.append({"kind": "author", "author": m.group(1), "year": m.group(2),
                          "raw": m.group(0), "locator": sent["locator"], "quote": sent["raw"].strip()[:160],
                          "section": sec["key"], "offset": sent["start"] + m.start()})
    return cites


def load_case(path):
    """案例输入：目录 / JSON / 纯文本。返回 {text, refs, sources, meta}"""
    if os.path.isdir(path):
        text, refs, sources = None, None, []
        for name in sorted(os.listdir(path)):
            low = name.lower()
            p = os.path.join(path, name)
            if low.endswith((".md", ".txt")) and text is None:
                text = read_text(p)
            elif low.endswith(".json") and refs is None:
                data = json.load(open(p, encoding="utf-8"))
                if isinstance(data, dict):
                    refs = data.get("references") or data.get("refs")
                    sources.extend(data.get("source_snippets") or data.get("sources") or [])
                    if text is None and isinstance(data.get("paper_text"), str):
                        text = data["paper_text"]
        if text is None:
            raise ValueError("目录里没有可读的 .md/.txt 论文文本")
        return {"text": text, "refs": refs or [], "sources": sources, "meta": {"input_dir": path}}
    if path.lower().endswith(".json"):
        data = json.load(open(path, encoding="utf-8"))
        text = data.get("paper_text") or data.get("text") or data.get("content")
        if not text:
            raise ValueError("JSON 案例缺少 paper_text")
        return {"text": text, "refs": data.get("references") or [], "sources": data.get("source_snippets") or [],
                "meta": {k: v for k, v in data.items() if k not in ("paper_text", "text", "content", "references", "source_snippets")}}
    text = read_text(path)
    return {"text": text, "refs": [], "sources": [], "meta": {}}
