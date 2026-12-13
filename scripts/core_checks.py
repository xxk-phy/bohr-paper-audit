"""core_checks.py — 确定性审查规则：引用 / 方法统计 / 论证一致性。

原则：
1) 只报能指到原文的条目（定位符 + 逐字引文）；
2) "作者没报告" 与 "作者做错了" 分开（category 不同）；
3) 拿不准就降级为 confidence=待复核，不硬判；
4) 每条都给可执行修改建议。
"""
import re
from core_parse import iter_sentences, parse_citations, expand_nums

SEV_ORDER = {"high": 3, "medium": 2, "low": 1}
CATS = ("事实错误", "证据不足", "规范问题", "建议")


def F(code, mode, category, severity, confidence, locator, section, quote, evidence, impact, fix):
    return {"code": code, "mode": mode, "category": category, "severity": severity,
            "confidence": confidence, "locator": locator, "section": section,
            "quote": quote.strip()[:200], "evidence": evidence, "impact": impact, "fix": fix}


def sentences_by_section(doc):
    out = {}
    for sec, para, sent in iter_sentences(doc):
        out.setdefault(sec["key"], []).append((sec, para, sent))
    return out


def find_numbers(text):
    return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]


# ---------------- 引用类 ----------------
def check_citations(doc, refs, cites, text):
    out = []
    ref_nums = set()
    for r in refs:
        if r.get("num") and str(r["num"]).isdigit():
            ref_nums.add(int(r["num"]))
    num_cites = [c for c in cites if c["kind"] == "num"]
    used = set()
    for c in num_cites:
        used.update(c["nums"])

    if num_cites and not ref_nums:
        out.append(F("CIT-REF-MISSING", "citation", "规范问题", "high", "确定",
                     num_cites[0]["locator"], num_cites[0]["section"], num_cites[0]["quote"],
                     "正文使用编号引文，但未能解析出参考文献列表",
                     "读者无法核对任何一条引文",
                     "补一份与正文编号一一对应的参考文献表，或改用作者-年份制并全文统一"))
    else:
        for c in num_cites:
            missing = [n for n in c["nums"] if n not in ref_nums]
            if missing:
                out.append(F("CIT-DANGLING", "citation", "事实错误", "high", "确定",
                             c["locator"], c["section"], c["quote"],
                             "引文编号 %s 在参考文献表中不存在（现有编号：%s）" % (
                                 ",".join(map(str, missing)),
                                 ",".join(map(str, sorted(ref_nums))) or "无"),
                             "结论所依赖的来源无法定位，属于硬伤",
                             "删除该编号或补齐对应文献；若为笔误，改成正确编号并在回复信里说明"))

    for r in refs:
        if r.get("num") and r["num"].isdigit() and int(r["num"]) not in used:
            out.append(F("CIT-UNCITED", "citation", "规范问题", "low", "确定",
                         "S%d/P0/Q0#0-0" % 1, "reference", r["raw"][:160],
                         "参考文献 [%s] 在正文中未被引用" % r["num"],
                         "参考文献表与正文不对应",
                         "在正文合适位置引用，或从文献表中删除"))

    # 编号引文首次出现顺序（应随正文递增，方便读者按序查找）
    first_order, seen_nums = [], set()
    for c in num_cites:
        for n in c["nums"]:
            if n not in seen_nums:
                seen_nums.add(n)
                first_order.append((n, c))
    order_pairs = [(a, b) for a, b in zip(first_order, first_order[1:]) if b[0] < a[0]]
    if order_pairs:
        a, b = order_pairs[0]
        out.append(F("CIT-NUM-ORDER", "citation", "规范问题", "low", "确定",
                     b[1]["locator"], b[1]["section"], b[1]["quote"],
                     "编号引文首次出现顺序不是递增：先出现 [%d]，后出现 [%d]" % (a[0], b[0]),
                     "读者按编号顺序找不到对应文献，属编校问题",
                     "按正文首次出现顺序重新编号（或改用作者-年份制）"))

    # 作者-年份引文：文献表里必须有同姓氏同年份的条目
    author_cites = [c for c in cites if c["kind"] == "author"]
    for c in author_cites:
        fam = re.split(r"\s+", c["author"].strip())[0].lower()
        hit = any(fam in (r.get("raw") or "").lower() and c["year"] in (r.get("raw") or "")
                  for r in refs)
        if refs and not hit:
            out.append(F("CIT-AUTHOR-DANGLING", "citation", "事实错误", "high", "确定",
                         c["locator"], c["section"], c["quote"],
                         "作者-年份引文（%s, %s）在参考文献表中找不到同姓氏同年份条目" % (c["author"], c["year"]),
                         "来源无法定位，读者无法核对结论",
                         "补该文献条目；若年份或作者拼写有误，改正并与文献表一致"))

    seen = {}
    for r in refs:
        key = r.get("doi") or re.sub(r"\W+", "", (r.get("title") or "").lower())[:60]
        if not key:
            continue
        if key in seen:
            out.append(F("CIT-DUP", "citation", "规范问题", "low", "确定",
                         "S1/P0/Q0#0-0", "reference", r["raw"][:160],
                         "与另一条参考文献重复（DOI/题名归一化后相同）",
                         "文献表冗余，计数虚高",
                         "合并重复条目，保留信息最全的一条"))
        else:
            seen[key] = True

    short = [r for r in refs if not r.get("year") or len(r.get("title") or "") < 8]
    for r in short[:6]:
        out.append(F("CIT-META", "citation", "规范问题", "low", "确定",
                     "S1/P0/Q0#0-0", "reference", (r["raw"])[:160],
                     "条目缺少年份或题名不完整",
                     "无法据条目定位原文",
                     "补齐 作者/年份/题名/期刊/DOI，按统一格式重排"))

    # 图表引用 vs 图表题注
    fig_caps = set(int(x) for x in re.findall(r"(?:^|\n)\s*(?:图|图\s*|Figure\s*|Fig\.?\s*)(\d{1,2})", text, re.I))
    tab_caps = set(int(x) for x in re.findall(r"(?:^|\n)\s*(?:表|Table\s*)(\d{1,2})", text, re.I))
    cited_figs, cited_tabs = set(), set()
    for sec, para, sent in iter_sentences(doc):
        if sec["key"] == "reference":
            continue
        for m in re.finditer(r"图\s*(\d{1,2})", sent["raw"]):
            n = int(m.group(1))
            cited_figs.add(n)
            if fig_caps and n not in fig_caps:
                out.append(F("CIT-FIG-MISSING", "citation", "事实错误", "medium", "确定",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "正文引用图 %d，但文中只找到图 %s" % (n, sorted(fig_caps)),
                             "读者找不到对应图，结论无法核对",
                             "补图或改成正确编号"))
        for m in re.finditer(r"表\s*(\d{1,2})", sent["raw"]):
            n = int(m.group(1))
            cited_tabs.add(n)
            if tab_caps and n not in tab_caps:
                out.append(F("CIT-TAB-MISSING", "citation", "事实错误", "medium", "确定",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "正文引用表 %d，但文中只找到表 %s" % (n, sorted(tab_caps)),
                             "读者找不到对应表",
                             "补表或改成正确编号"))
    if cited_figs and not fig_caps:
        sec, para, sent = next(((s, p, q) for s, p, q in iter_sentences(doc)
                                if s["key"] != "reference" and re.search(r"图\s*\d", q["raw"])), (None, None, None))
        if sent:
            out.append(F("CIT-FIG-NOCAP", "citation", "规范问题", "medium", "确定",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "正文引用了图 %s，但全文没有图表题注" % sorted(cited_figs),
                         "图缺失或未编号，读者无法核对",
                         "补图并统一“图N 标题”题注；若图在附件，正文需写明位置"))
    if cited_tabs and not tab_caps:
        sec, para, sent = next(((s, p, q) for s, p, q in iter_sentences(doc)
                                if s["key"] != "reference" and re.search(r"表\s*\d", q["raw"])), (None, None, None))
        if sent:
            out.append(F("CIT-TAB-NOCAP", "citation", "规范问题", "medium", "确定",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "正文引用了表 %s，但全文没有表格题注" % sorted(cited_tabs),
                         "表缺失或未编号",
                         "补表并统一“表N 标题”题注"))

    # 引文支撑度：案例给了来源片段才算（词面重叠，低阈值只用来提示待复核）
    if refs and num_cites:
        src_map = {}
        for s in getattr(check_citations, "_sources", []) or []:
            key = str(s.get("ref") or s.get("ref_num") or s.get("citation") or "")
            if key.isdigit():
                src_map[int(key)] = s.get("text") or s.get("snippet") or ""
        for c in num_cites:
            quote = c["quote"]
            for n in c["nums"]:
                src = src_map.get(n)
                if not src:
                    continue
                toks = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{4,}", quote.lower()))
                ss = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{4,}", src.lower()))
                if not toks:
                    continue
                ov = len(toks & ss) / max(1, len(toks))
                if ov < 0.12:
                    out.append(F("CIT-WEAK-SUPPORT", "citation", "证据不足", "medium", "待复核",
                                 c["locator"], c["section"], quote,
                                 "所引来源与这句话的用词重叠仅 %.0f%%，可能不支持该结论" % (ov * 100),
                                 "若来源确实不支持，则属于引用与结论脱节",
                                 "回原文核对；不支持则改引更贴切的文献或削弱表述"))
    return out


# ---------------- 方法/统计类 ----------------
ABS_MARK = re.compile(r"摘要|abstract", re.I)
EXP_MARK = re.compile(r"受试者|被试|患者|小鼠|大鼠|样本|participants|patients|subjects|mice|rats", re.I)


def _n_of(text):
    out = []
    for pat in [r"(?:n\s*=\s*|样本量?[为是]?\s*|共\s*)(\d{1,4})\s*(?:例|名|人|份|个)?",
                r"纳入\s*(\d{1,4})\s*(?:例|名|人|份|个)",
                r"(\d{1,4})\s*(?:名|例|位)\s*(?:受试者|患者|被试|参与者|大学生)"]:
        for m in re.finditer(pat, text):
            out.append(int(m.group(1)))
    return out


def check_methods(doc, refs, cites, text):
    out = []
    by = sentences_by_section(doc)
    abs_sents = by.get("abstract", [])
    meth_sents = by.get("method", [])
    res_sents = by.get("result", [])

    abs_n = set()
    for sec, para, sent in abs_sents:
        abs_n.update(_n_of(sent["raw"]))
    meth_n = set()
    for sec, para, sent in meth_sents:
        meth_n.update(_n_of(sent["raw"]))
    if abs_n and meth_n and max(abs_n) != max(meth_n):
        for sec, para, sent in abs_sents:
            if _n_of(sent["raw"]):
                out.append(F("MET-N-MISMATCH", "method", "事实错误", "high", "确定",
                             sent["locator"], "abstract", sent["raw"].strip()[:160],
                             "摘要样本量 %s 与方法部分 %s 不一致" % (max(abs_n), max(meth_n)),
                             "样本量是复现与统计推断的前提，不一致直接损害可信度",
                             "统一两处样本量，并在方法里写清纳入/排除与缺失"))
                break
    if not meth_n and any(EXP_MARK.search(s[2]["raw"]) for s in by.get("method", [])):
        sec, para, sent = meth_sents[0]
        out.append(F("MET-N-MISSING", "method", "证据不足", "medium", "确定",
                     sent["locator"], "method", sent["raw"].strip()[:160],
                     "方法部分未给出明确样本量",
                     "读者无法判断统计功效与代表性",
                     "补 n=…，并按流程图给出纳入、排除、缺失"))

    if meth_sents:
        mtext = " ".join(s[2]["raw"] for s in meth_sents)
        if EXP_MARK.search(mtext) and not re.search(r"随机|random", mtext, re.I):
            sec, para, sent = meth_sents[0]
            out.append(F("MET-RANDOM", "method", "规范问题", "medium", "确定",
                         sent["locator"], "method", sent["raw"].strip()[:160],
                         "涉及人类/动物样本但未说明随机化",
                         "组间差异可能来自分配偏倚",
                         "补随机化方法与种子/区组；若为观察性设计则明确写“非随机”"))
        if re.search(r"患者|受试者|被试|patients|subjects", mtext, re.I) and not re.search(r"伦理|知情同意|ethic|consent|IRB", mtext, re.I):
            sec, para, sent = meth_sents[0]
            out.append(F("MET-ETHICS", "method", "规范问题", "medium", "确定",
                         sent["locator"], "method", sent["raw"].strip()[:160],
                         "涉及人体样本但未见伦理审批/知情同意说明",
                         "属投稿必查项，缺失会被直接退修",
                         "补伦理批号与知情同意表述"))

    # 三组以上却用 t 检验
    n_groups = None
    for sec, para, sent in iter_sentences(doc, keys={"method", "abstract"}):
        m = re.search(r"(三|四|五|3|4|5)\s*(?:个)?\s*(?:组|groups?)", sent["raw"])
        if m:
            n_groups = {"三": 3, "四": 4, "五": 5}.get(m.group(1)) or int(m.group(1))
            gsent = sent
            break
    if n_groups and n_groups >= 3:
        for sec, para, sent in meth_sents + res_sents:
            if re.search(r"t\s*检验|t-test|Student", sent["raw"]):
                out.append(F("MET-TTEST-GROUPS", "method", "事实错误", "high", "确定",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "%d 组比较却使用两样本 t 检验" % n_groups,
                             "多重比较会抬高 I 类错误率，结论可能不成立",
                             "改用单因素方差分析 + 事后检验，或说明两两比较的校正方法"))
                break

    for sec, para, sent in res_sents + meth_sents:
        if re.search(r"p\s*[=＝]\s*0?\.0{2,}", sent["raw"]):
            out.append(F("MET-P000", "method", "规范问题", "medium", "确定",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "报告 p=0.000；p 值不会恰好为 0",
                         "统计报告不规范，易被审稿人抓住",
                         "改为 p<0.001，并补检验统计量与自由度"))
        if re.search(r"p\s*[>＞]\s*0?\.0?5", sent["raw"]) and re.search(r"显著", sent["raw"]):
            out.append(F("MET-P-CONFLICT", "method", "事实错误", "high", "确定",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "同一句里 p>0.05 却称“显著”",
                         "结论与统计结果方向相反",
                         "改为“差异无统计学意义”，并同步修改摘要与结论"))

    # 均值未给离散度
    for sec, para, sent in res_sents:
        if re.search(r"均值|mean|平均", sent["raw"], re.I) and not re.search(r"±|SD|标准差|SE|置信区间|CI", sent["raw"], re.I):
            out.append(F("MET-DISPERSION", "method", "证据不足", "low", "确定",
                         sent["locator"], "result", sent["raw"].strip()[:160],
                         "报告均值但未给离散度",
                         "读者无法判断变异大小",
                         "补 mean±SD（或 SE/95%CI）并说明 n"))
            break

    # 显著性但无效应量/区间
    if res_sents:
        sig_sents = [s for s in res_sents if re.search(r"显著|significant", s[2]["raw"], re.I)]
        has_effect = any(re.search(r"效应量|effect size|Cohen|OR|HR|RR|95%\s*CI|置信区间", s[2]["raw"], re.I) for s in res_sents)
        if sig_sents and not has_effect:
            sec, para, sent = sig_sents[0]
            out.append(F("MET-EFFECT", "method", "证据不足", "medium", "确定",
                         sent["locator"], "result", sent["raw"].strip()[:160],
                         "只报显著性，未给效应量与置信区间",
                         "显著性不等于重要性，无法判断实际意义",
                         "补效应量（d/η²/OR）与 95%CI"))

    # 卡方用于连续变量
    for sec, para, sent in meth_sents + res_sents:
        if re.search(r"卡方|chi-?square|χ2", sent["raw"], re.I) and re.search(r"年龄|分数|得分|身高|体重|浓度", sent["raw"]):
            out.append(F("MET-CHI-CONT", "method", "事实错误", "medium", "待复核",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "连续变量（年龄/得分等）用卡方检验，通常应分组后比较或改用 t/秩和",
                         "检验方法与数据类型不匹配",
                         "核对变量类型；连续变量改 t 检验/秩和，或说明先离散化的理由"))
    return out


# ---------------- 论证/一致性 ----------------
DIR_POS = r"提高|增加|上升|升高|增强|改善|优于|increase|improve|higher"
DIR_NEG = r"降低|减少|下降|减弱|恶化|低于|decrease|reduce|lower"
CLAIM_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z\s]{1,14}?)\s*(?:"
    + DIR_POS + r"|" + DIR_NEG + r")\s*(?:了|幅度|约)?\s*(\d+(?:\.\d+)?)\s*%", re.I)


def _metric_claims(sents):
    claims = []
    for sec, para, sent in sents:
        raw = sent["raw"]
        for m in CLAIM_RE.finditer(raw):
            seg = m.group(0)
            d = "pos" if re.search(DIR_POS, seg, re.I) else "neg"
            metric = re.sub(r"^(?:与|和|其中|此外|同时|结果|研究|本文)", "", m.group(1).strip())
            metric = re.sub(r"^(?:训练组|对照组|实验组|干预组|研究组|观察组|试验组|各组|两组|三组|四组|组内|组间)", "", metric)
            metric = re.sub(r"(?:显示|表明|发现|可见|提示)$", "", metric.strip())
            mkey = re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", metric)[-4:]
            if len(mkey) < 2:
                continue
            claims.append({"section": sec["key"], "locator": sent["locator"], "quote": raw.strip()[:160],
                           "pct": float(m.group(2)), "dir": d, "metric": mkey})
    return claims


def check_logic(doc, refs, cites, text):
    out = []
    by = sentences_by_section(doc)
    claims = _metric_claims([s for k in ("abstract", "result", "discussion", "conclusion") for s in by.get(k, [])])
    groups = {}
    for c in claims:
        groups.setdefault(c["metric"], []).append(c)
    for metric, cs in groups.items():
        dirs = {c["dir"] for c in cs}
        if len(dirs) > 1:
            a, b = cs[0], cs[-1]
            out.append(F("LOG-DIR-CONFLICT", "logic", "事实错误", "high", "确定",
                         a["locator"], a["section"] + "→" + b["section"],
                         a["quote"],
                         "同一指标（%s）在不同章节方向相反：本处与另一处（%s，引文“%s”）方向不一致" % (metric, b["locator"], b["quote"][:80]),
                         "读者无法判断真实结果，属跨章节硬伤",
                         "统一方向并回查原始数据；若两个指标不同名，改写指标名称避免混淆"))
        else:
            pcts = [c["pct"] for c in cs]
            if len(pcts) > 1 and max(pcts) - min(pcts) >= 5:
                a = cs[0]
                out.append(F("LOG-MAG", "logic", "证据不足", "medium", "待复核",
                             cs[0]["locator"], "/".join(sorted({c["section"] for c in cs})),
                             cs[0]["quote"],
                             "同一指标前后幅度不一致：%s；对比出处 %s" % (
                                 ", ".join("%.1f%%@%s" % (c["pct"], c["locator"]) for c in cs[:4]),
                                 cs[-1]["quote"][:80]),
                             "数字对不上会让复核直接卡住",
                             "统一口径，注明是相对变化还是绝对变化"))

    # 摘要显著 vs 结果不显著
    abs_txt = " ".join(s[2]["raw"] for s in by.get("abstract", []))
    res_txt = " ".join(s[2]["raw"] for s in by.get("result", []))
    if re.search(r"显著", abs_txt) and re.search(r"无(?:统计)?学?显著|不显著|no significant", res_txt, re.I):
        sent = by["abstract"][0][2]
        out.append(F("LOG-ABS-SIG", "logic", "事实错误", "high", "确定",
                     sent["locator"], "abstract", sent["raw"].strip()[:160],
                     "摘要宣称“显著”，结果部分写“无显著差异”",
                     "摘要与结果互相打脸",
                     "按结果改摘要；不能反过来改数据"))

    # 因果措辞 vs 观察性设计
    meth_txt = " ".join(s[2]["raw"] for s in by.get("method", []))
    obs_design = bool(re.search(r"相关|横断面|问卷|观察性|相关性", abs_txt + " " + res_txt, re.I)) and \
        not re.search(r"随机对照|RCT|随机分组|随机分为|随机分配", meth_txt, re.I)
    if obs_design:
        for sec, para, sent in iter_sentences(doc, keys={"discussion", "conclusion", "result"}):
            if re.search(r"导致|引起|造成|决定了|使得|because of|caused|leads to", sent["raw"]):
                out.append(F("LOG-CAUSAL", "logic", "证据不足", "medium", "待复核",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "观察性/相关性设计却使用因果表述（导致/引起/造成）",
                             "因果推论超出设计能支撑的范围",
                             "改为“与…相关/关联”，或补干预实验后再谈因果"))
                break

    # 结论引入结果中没有的数字
    concl = by.get("conclusion", [])
    res_nums = set()
    for s in by.get("result", []):
        res_nums.update(round(x, 2) for x in find_numbers(s[2]["raw"]))
    for sec, para, sent in concl:
        for x in find_numbers(sent["raw"]):
            if round(x, 2) not in res_nums and x > 1:
                out.append(F("LOG-NEWNUM", "logic", "证据不足", "medium", "待复核",
                             sent["locator"], "conclusion", sent["raw"].strip()[:160],
                             "结论出现结果部分没有的数字 %.1f%%" % x,
                             "结论里的新数字缺少出处",
                             "回结果核对；查不到就删除或补分析"))
                break

    # 过度概括 / 首创表述
    for sec, para, sent in iter_sentences(doc):
        if re.search(r"首次|首个|国际领先|最优|填补空白|first ever", sent["raw"], re.I):
            out.append(F("LOG-NOVELTY", "logic", "建议", "low", "待复核",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "使用首创/最优类强表述，但同段未给检索依据",
                         "易被审稿人以“过度声明”驳回",
                         "补检索范围与对照结论，或降级为“据我们所知”"))
        if re.search(r"所有|任何|必然|普遍适用|always|all cases", sent["raw"]) and sec["key"] in ("conclusion", "discussion"):
            out.append(F("LOG-OVERGEN", "logic", "建议", "low", "待复核",
                         sent["locator"], sec["key"], sent["raw"].strip()[:160],
                         "全称判断缺少边界条件",
                         "结论外推过度",
                         "限定人群/材料/条件，写成“在本研究条件下”"))

    # 同一句引用堆砌
    for c in cites:
        if c["kind"] == "num" and len(c["nums"]) >= 5:
            out.append(F("LOG-CITE-PILE", "logic", "建议", "low", "确定",
                         c["locator"], c["section"], c["quote"],
                         "单句堆砌 %d 条引文" % len(c["nums"]),
                         "读者无法判断哪条支撑哪句",
                         "拆句或逐条标注各自支撑的内容"))
    return out


# ---------------- 通用 ----------------
def check_shared(doc, refs, cites, text):
    out = []
    # 重复段落
    paras = []
    for si, sec in enumerate(doc["sections"], 1):
        for p in sec["paragraphs"]:
            if len(p["raw"]) >= 80:
                paras.append((si, sec["key"], p))
    for i in range(len(paras)):
        for j in range(i + 1, len(paras)):
            a, b = paras[i][2]["raw"], paras[j][2]["raw"]
            sa = set(re.findall(r"[\u4e00-\u9fff]{4,}|[A-Za-z]{5,}", a))
            sb = set(re.findall(r"[\u4e00-\u9fff]{4,}|[A-Za-z]{5,}", b))
            if sa and sb and len(sa & sb) / len(sa | sb) >= 0.6:
                si, skey, pb = paras[j]
                out.append(F("GEN-DUP-PARA", "shared", "规范问题", "medium", "确定",
                             "S%d/P%d/Q0#%d-%d" % (si, pb["index"], pb["start"], pb["end"]),
                             skey, b.strip()[:160],
                             "与另一段落高度重复（词面重合≥60%）",
                             "疑似复制粘贴，拉低可信度",
                             "合并或改写其中一段，保留信息量更大的版本"))
                break
        if len(out) > 3:
            break
    return out


ALL_CHECKS = {
    "citation": check_citations,
    "method": check_methods,
    "logic": check_logic,
}


def run_checks(doc, refs, cites, text, mode="all", sources=None):
    if sources:
        check_citations._sources = sources
    findings = []
    for name, fn in ALL_CHECKS.items():
        if mode not in ("all", name):
            continue
        findings.extend(fn(doc, refs, cites, text))
    findings.extend(check_shared(doc, refs, cites, text))
    # 去重（同 code + 同 locator）
    seen, uniq = set(), []
    for f in findings:
        k = (f["code"], f["locator"], f["quote"][:40])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)
    uniq.sort(key=lambda x: (-SEV_ORDER[x["severity"]], x["locator"]))
    for i, f in enumerate(uniq, 1):
        f["id"] = "A%03d" % i
    return uniq
