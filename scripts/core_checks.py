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

    # 文献编号重复：两条不同文献共用同一编号
    num_seen = {}
    for r in refs:
        n = str(r.get("num") or "")
        if not n:
            continue
        if n in num_seen:
            out.append(F("CIT-DUP-NUM", "citation", "规范问题", "medium", "确定",
                         "S1/P0/Q0#0-0", "reference", r["raw"][:160],
                         "参考文献编号 [%s] 被两条不同条目共用" % n,
                         "读者按编号找不到唯一来源，引用计数也会虚高",
                         "按出现顺序重排编号，确保一条文献一个号"))
        else:
            num_seen[n] = True

    # 编号断档：[1][2][4] 缺 3，且断档在正文使用范围内
    nums_int = sorted(int(n) for n in num_seen if n.isdigit())
    if len(nums_int) >= 3:
        gaps = [x for x in range(nums_int[0], nums_int[-1] + 1) if x not in set(nums_int)]
        if gaps:
            anchor = next((r for r in refs if str(r.get("num")) == str(nums_int[0])), None)
            out.append(F("CIT-GAP-NUM", "citation", "规范问题", "low", "确定",
                         "S1/P0/Q0#0-0", "reference", (anchor or refs[0])["raw"][:160],
                         "参考文献编号存在断档：缺 %s（现有 %d–%d）" % (
                             ",".join(map(str, gaps)), nums_int[0], nums_int[-1]),
                         "读者按编号顺序查找会落空，通常是删改文献后未重排",
                         "重排编号，或在正文/文献表中补齐缺失条目"))

    # DOI 形式非法
    for r in refs:
        d = (r.get("doi") or "").strip()
        if d and not re.match(r"^10\.\d{4,9}/\S+$", d):
            out.append(F("CIT-DOI-INVALID", "citation", "规范问题", "low", "确定",
                         "S1/P0/Q0#0-0", "reference", r["raw"][:160],
                         "DOI 形式不合法：%s" % d,
                         "读者无法用该 DOI 定位原文",
                         "核对 DOI 前缀（10.xxxx/…）与后缀，或改用期刊页码/URL"))

    # 数字与来源片段不一致：句中数字在来源片段里找不到同值
    if num_cites:
        src_map2 = {}
        for s in getattr(check_citations, "_sources", []) or []:
            key = str(s.get("ref") or s.get("ref_num") or s.get("citation") or "")
            if key.isdigit():
                src_map2[int(key)] = s.get("text") or s.get("snippet") or ""
        num_pat = re.compile(r"(\d+(?:\.\d+)?\s*%|p\s*[<>=]\s*0?\.\d+|\d{2,}(?:\.\d+)?)")
        for c in num_cites:
            srcs = [src_map2.get(n) for n in c["nums"] if src_map2.get(n)]
            if not srcs:
                continue
            blob = " ".join(srcs)
            found = [m.group(1) for m in num_pat.finditer(c["quote"])]
            miss = [x for x in found if re.sub(r"\s+", "", x) not in re.sub(r"\s+", "", blob)]
            if miss:
                out.append(F("CIT-NUM-SOURCE-MISMATCH", "citation", "证据不足", "medium", "待复核",
                             c["locator"], c["section"], c["quote"],
                             "句中数字 %s 在所给来源片段里找不到同值" % "、".join(miss[:4]),
                             "数字可能来自别处或转引，属于事实核验风险点",
                             "回来源原文核对数字；确认后再决定保留或改引"))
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

    # 自由度与样本量对不上（t(df) 与 N）
    total_n = max(meth_n) if meth_n else (max(abs_n) if abs_n else None)
    if total_n:
        for sec, para, sent in res_sents + meth_sents:
            m = re.search(r"t\s*[（(]\s*(\d{1,3})\s*[）)]", sent["raw"])
            if not m:
                continue
            df = int(m.group(1))
            if df not in (total_n - 1, total_n - 2):
                out.append(F("MET-DF-MISMATCH", "method", "证据不足", "medium", "待复核",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "报告 t(%d)，但样本量 N=%d 对应自由度应为 %d 或 %d" % (df, total_n, total_n - 1, total_n - 2),
                             "自由度与样本量不一致，可能是分组 n 或检验类型写错",
                             "核对每组 n、检验类型（独立/配对）与自由度，按实际重算并统一"))
                break

    # 均值落在自己的 95%CI 之外
    for sec, para, sent in res_sents:
        m = re.search(r"(?:均值|mean|M)\s*(?:为|是|[:：=＝])?\s*(-?\d+(?:\.\d+)?).{0,40}?95%\s*CI\s*[\[（(]?\s*(-?\d+(?:\.\d+)?)\s*[,，\-–]\s*(-?\d+(?:\.\d+)?)", sent["raw"], re.I)
        if m:
            mean, lo, hi = float(m.group(1)), float(m.group(2)), float(m.group(3))
            if not (lo <= mean <= hi):
                out.append(F("MET-CI-POINT", "method", "事实错误", "high", "确定",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             "均值 %.2f 不在报告的 95%%CI [%.2f, %.2f] 内" % (mean, lo, hi),
                             "点估计与区间自相矛盾，数据或转录有误",
                             "核对原始输出；确认均值、下限、上限三者对应同一组与同一指标"))
                break

    # ± 未说明是 SD 还是 SEM
    pm_sents = [s for s in (res_sents + meth_sents) if "±" in s[2]["raw"]]
    if pm_sents and not any(re.search(r"\bSD\b|标准差|standard deviation|\bSEM\b|标准误|standard error", s[2]["raw"], re.I)
                            for s in res_sents + meth_sents):
        sec, para, sent = pm_sents[0]
        out.append(F("MET-PM-UNDEFINED", "method", "规范问题", "low", "确定",
                     sent["locator"], sec["key"], sent["raw"].strip()[:160],
                     "使用“±”报告离散度，但全文未说明是 SD 还是 SEM",
                     "SD 与 SEM 相差 √n 倍，读者会误读变异大小",
                     "在图注或方法中统一写明 mean±SD 或 mean±SEM"))

    # 随机对照但未提盲法
    mtext2 = " ".join(s[2]["raw"] for s in meth_sents)
    if re.search(r"随机对照|randomi[sz]ed controlled|RCT", mtext2, re.I) and not re.search(r"盲|blind|mask", mtext2, re.I):
        sec, para, sent = meth_sents[0]
        out.append(F("MET-BLIND", "method", "证据不足", "medium", "确定",
                     sent["locator"], "method", sent["raw"].strip()[:160],
                     "称随机对照但未说明盲法（单盲/双盲/开放标签）",
                     "缺盲法信息无法判断实施偏倚与测量偏倚",
                     "补盲法层级与揭盲时点；若为开放标签，明确写并讨论偏倚"))

    # 干预/随访研究未报失访与脱落
    if re.search(r"随访|干预|试验|trial|intervention|follow-?up", mtext2, re.I) and not re.search(r"失访|脱落|退出|dropout|attrition|lost to follow", text, re.I):
        sec, para, sent = meth_sents[0]
        out.append(F("MET-DROPOUT", "method", "证据不足", "medium", "确定",
                     sent["locator"], "method", sent["raw"].strip()[:160],
                     "干预/随访类研究未报告失访与脱落情况",
                     "缺失机制不明，意向性分析无法复核",
                     "补各阶段失访人数、原因与处理（ITT/PP），并给流程图"))

    # 样本量有数字但无估算依据/功效分析
    if meth_sents and EXP_MARK.search(mtext2) and (meth_n or abs_n):
        if not re.search(r"功效|power|样本量计算|sample size calculation|G\*Power|\bPASS\b|把握度", text, re.I):
            sec, para, sent = next((s for s in meth_sents if _n_of(s[2]["raw"])), meth_sents[0])
            out.append(F("MET-POWER-MISSING", "method", "证据不足", "medium", "待复核",
                         sent["locator"], "method", sent["raw"].strip()[:160],
                         "报告了样本量，但未见样本量估算依据或功效分析",
                         "无法判断研究是否有足够把握度检出预期效应，阴性结果尤其难解释",
                         "补 α、power、预期效应量来源与计算工具；若为便利样本，明确写并讨论把握度"))

    # 前后测却用独立样本 t 检验
    for sec, para, sent in meth_sents + res_sents:
        raw = sent["raw"]
        if re.search(r"前后测|干预前|干预后|pre-?test|post-?test|pre-?post", raw, re.I) and \
                re.search(r"独立样本\s*t|独立\s*t\s*检验|independent\s*(?:samples?\s*)?t", raw, re.I):
            out.append(F("MET-PAIRED-MISMATCH", "method", "事实错误", "high", "确定",
                         sent["locator"], sec["key"], raw.strip()[:160],
                         "同一批对象的前后测比较却使用独立样本 t 检验",
                         "忽略配对结构会低估标准误、夸大或缩小显著性",
                         "改用配对 t 检验或重复测量模型，并报告配对差值与 CI"))
            break

    # 两两比较/事后检验未提多重比较校正
    if re.search(r"两两比较|事后检验|post-?hoc|pairwise", mtext2, re.I) and \
            not re.search(r"Bonferroni|FDR|Holm|Tukey|Dunnett|Scheffé|Scheffe|多重比较校正|校正.*p", text, re.I):
        sec, para, sent = next((s for s in meth_sents if re.search(r"两两比较|事后检验|post-?hoc|pairwise", s[2]["raw"], re.I)), meth_sents[0])
        out.append(F("MET-MULTI-NOCORR", "method", "证据不足", "medium", "待复核",
                     sent["locator"], "method", sent["raw"].strip()[:160],
                     "做了两两比较/事后检验，但未说明多重比较校正方法",
                     "未校正会抬高 I 类错误率，部分“显著”结果可能不成立",
                     "补校正方法（Bonferroni/Holm/FDR/Tukey 等）或说明为探索性分析"))

    # 提到失访/缺失但未说明处理方式
    if re.search(r"失访|脱落|退出|缺失数据|missing data|dropout|attrition", text, re.I) and \
            not re.search(r"ITT|意向性|intention.to.treat|符合方案|per.protocol|\bPP\b|多重插补|multiple imputation|完整案例分析|删除缺失", text, re.I):
        sec, para, sent = next((s for s in meth_sents + res_sents if re.search(r"失访|脱落|退出|缺失数据|missing data|dropout|attrition", s[2]["raw"], re.I)), meth_sents[0])
        out.append(F("MET-MISSING-HANDLING", "method", "证据不足", "medium", "待复核",
                     sent["locator"], sec["key"], sent["raw"].strip()[:160],
                     "报告了失访/缺失，但未说明采用 ITT、PP 还是插补处理",
                     "不同缺失处理会改变效应估计与结论方向",
                     "补缺失比例、处理策略与敏感性分析；随机试验至少给 ITT 结果"))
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

    # 学术规范声明（利益冲突 / 数据可用性 / 作者贡献）
    body = [(s, p, q) for s, p, q in iter_sentences(doc) if s["key"] != "reference"]
    anchor = body[-1] if body else None
    if anchor:
        sec, para, sent = anchor
        decl = [
            ("COMP-COI", r"利益冲突|conflict of interest|competing interest|COI",
             "未声明利益冲突", "读者无法判断作者是否存在经济利益或立场偏向",
             "补“利益冲突声明：无/有（列明）”"),
            ("COMP-DATA", r"数据可用性|data availability|数据可获取|数据共享",
             "未声明数据可用性", "数据无法复核，复现性存疑",
             "补数据可用性声明（仓库/附件/索取方式）"),
            ("COMP-AUTHOR", r"作者贡献|author contribution|CRediT",
             "未声明作者贡献", "署名与贡献不透明，属期刊常规要求",
             "补作者贡献（构思/实验/分析/写作）"),
        ]
        for code, pat, title, impact, fix in decl:
            if not re.search(pat, text, re.I):
                out.append(F(code, "shared", "规范问题", "low", "确定",
                             sent["locator"], sec["key"], sent["raw"].strip()[:160],
                             title, impact, fix))

    # 引用的文献本身已撤稿/更正
    for r in refs:
        raw = (r.get("raw") or "")
        if re.search(r"撤稿|撤回|retract|withdraw|erratum|corrigendum|更正声明", raw, re.I):
            out.append(F("CIT-RETRACTED", "shared", "事实错误", "high", "确定",
                         "S1/P0/Q0#0-0", "reference", raw[:160],
                         "所引文献带有撤稿/更正/勘误标记",
                         "若仍作为有效证据引用，结论基础不成立",
                         "核对出版状态；撤稿则删除并改引，勘误则按更正后数据重述"))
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

