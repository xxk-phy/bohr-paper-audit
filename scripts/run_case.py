"""run_case.py — 评测运行时的一键入口（给执行 Agent 用）。

平台约定：原始输入在 /input/case.json（可能伴随 task.md 与 PDF/DOCX 附件），
最终结果写到 /app/output/result.json。本脚本完成：

1. 从 case.json 找出论文正文（字符串字段 / 附件路径 / PDF / DOCX），
   必要时抽取 PDF 文本；保留输入清单与哈希。
2. 调用 audit_cli.py 跑 44 条规则，得到 4 件核心输出。
3. 合并 case.json 里的 case_id / output_contract，写出 /app/output/result.json，
   并复制审查报告、问题清单与自检结果。
4. 全程写 run_log.jsonl；任何一步失败都给出可读原因，仍保留已产出的部分结果。

用法：
  python scripts/run_case.py --case /input/case.json --out /app/output
  python scripts/run_case.py --case case.json --text paper.md --out out
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "audit_cli.py")
TEXT_KEYS = ("paper_text", "text", "content", "manuscript", "paper", "full_text", "document_text")
PATH_KEYS = ("path", "file", "filepath", "filename", "file_path", "source_path", "local_path")
CONTAINER_KEYS = ("material", "materials", "files", "inputs", "attachments", "artifacts", "document",
                  "documents", "paper_file", "manuscript_file", "resources")
SUPPORTED = (".md", ".txt", ".pdf", ".docx")


def log(fh, stage, status, detail="", ms=None):
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "stage": stage, "status": status}
    if ms is not None:
        rec["ms"] = int(ms)
    if detail:
        rec["detail"] = str(detail)[:500]
    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    fh.flush()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_paths(node, base_dir, depth=0):
    """从任意嵌套结构里收集可能是附件的路径字符串。"""
    if depth > 6:
        return
    if isinstance(node, str):
        low = node.lower()
        if low.endswith(SUPPORTED) and len(node) < 500:
            p = node if os.path.isabs(node) else os.path.join(base_dir, node)
            yield p
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if k.lower() in PATH_KEYS and isinstance(v, str):
                p = v if os.path.isabs(v) else os.path.join(base_dir, v)
                yield p
            else:
                yield from iter_paths(v, base_dir, depth + 1)
        return
    if isinstance(node, (list, tuple)):
        for v in node:
            yield from iter_paths(v, base_dir, depth + 1)


def extract_pdf(path):
    errors = []
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        text = "\n".join(page.get_text() for page in doc)
        return text, errors
    except Exception as e:
        errors.append("pymupdf failed: %s" % e)
    try:
        from pdfminer.high_level import extract_text
        return extract_text(path), errors
    except Exception as e:
        errors.append("pdfminer failed: %s" % e)
    try:
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages), errors
    except Exception as e:
        errors.append("pypdf failed: %s" % e)
    raise RuntimeError("无法抽取 PDF 文本（未安装解析库或文件损坏）：" + "; ".join(errors))


def read_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return extract_pdf(path)
    if ext == ".docx":
        try:
            import docx
        except ImportError:
            raise RuntimeError("读取 .docx 需要 python-docx：pip install python-docx")
        d = docx.Document(path)
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append("\t".join(c.text for c in row.cells))
        return "\n".join(parts), []
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read(), []


def find_output_contract(case):
    if isinstance(case.get("output_contract"), (dict, list)):
        return case["output_contract"]
    task = case.get("task")
    if isinstance(task, dict) and isinstance(task.get("output_contract"), (dict, list)):
        return task["output_contract"]
    for v in case.values():
        if isinstance(v, dict) and isinstance(v.get("output_contract"), (dict, list)):
            return v["output_contract"]
    return None


def guess_field(result, key):
    aliases = {
        "case_id": result.get("case_id"), "id": result.get("case_id"),
        "findings": result.get("findings"), "issues": result.get("findings"),
        "problems": result.get("findings"), "review_findings": result.get("findings"),
        "summary": result.get("summary"), "overview": result.get("summary"),
        "status": result.get("status"), "result_status": result.get("status"),
        "evidence": result.get("evidence"), "uncertainty": result.get("uncertainty"),
        "pending_review": result.get("uncertainty"),
        "report": result.get("report_markdown"), "review_report": result.get("report_markdown"),
        "markdown_report": result.get("report_markdown"),
        "validation": result.get("validation"), "self_check": result.get("validation"),
        "stats": result.get("stats"), "coverage": result.get("coverage"),
        "meta": result.get("meta"), "run": result.get("run"),
    }
    return aliases.get(str(key).lower())


def resolve_case(case_path, text_override, fh):
    case = {}
    base_dir = os.path.dirname(os.path.abspath(case_path))
    if case_path and os.path.exists(case_path):
        try:
            case = json.load(open(case_path, encoding="utf-8"))
            if not isinstance(case, dict):
                case = {"case": case}
        except Exception as e:
            log(fh, "read_case", "failed", e)
            case = {}
    text, source, warns = None, None, []
    if text_override:
        text, errs = read_any(text_override)
        source = text_override
        warns.extend(errs)
    for k in TEXT_KEYS:
        if text:
            break
        v = case.get(k)
        if isinstance(v, str) and len(v.strip()) >= 50:
            text, source = v, "case.json:%s" % k
    if not text:
        candidates = []
        for p in iter_paths(case, base_dir):
            if os.path.exists(p) and os.path.isfile(p):
                candidates.append(p)
        if not candidates:
            for name in sorted(os.listdir(base_dir)):
                p = os.path.join(base_dir, name)
                if os.path.isfile(p) and name.lower().endswith(SUPPORTED):
                    candidates.append(p)
        # 优先 PDF/DOCX，其次最大的文本文件
        candidates = sorted(set(candidates), key=lambda p: (os.path.splitext(p)[1].lower() not in (".pdf", ".docx"),
                                                            -os.path.getsize(p)))
        for p in candidates:
            try:
                t, errs = read_any(p)
            except Exception as e:
                warns.append("%s: %s" % (os.path.basename(p), e))
                continue
            if t and len(t.strip()) >= 50:
                text, source = t, p
                warns.extend(errs)
                break
    if not text:
        raise RuntimeError("输入里找不到可读正文：case.json 无文本字段，目录内也无 .md/.txt/.pdf/.docx。警告：" + "; ".join(warns))
    if len(text.strip()) < 200:
        warns.append("正文不足 200 字，结构判断以人工为准")
    refs = case.get("references") or case.get("refs") or []
    sources = case.get("source_snippets") or case.get("sources") or []
    if isinstance(refs, dict):
        sources = sources or refs.get("source_snippets") or []
        refs = refs.get("references") or []
    return case, text, source, refs, sources, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--text", default=None, help="直接指定正文/附件路径（可选）")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--mode", default="all", choices=("all", "citation", "method", "logic"))
    ap.add_argument("--reuse-audit", action="store_true", help="复用已有 audit/ 结果，只重建 result.json")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    log_path = os.path.join(args.out, "run_log.jsonl")
    fh = open(log_path, "w", encoding="utf-8")
    started = time.time()
    log(fh, "start", "ok", "case=%s mode=%s" % (args.case, args.mode))

    case, text, source, refs, sources, warns = resolve_case(args.case, args.text, fh)
    case_id = case.get("case_id") or case.get("id") or os.path.splitext(os.path.basename(args.case))[0]
    norm = os.path.join(args.out, "_normalized_case.json")
    json.dump({"case_id": case_id, "paper_text": text, "references": refs, "source_snippets": sources},
              open(norm, "w", encoding="utf-8"), ensure_ascii=False)
    manifest = {
        "case_id": case_id, "input": os.path.abspath(args.case),
        "resolved_source": source if source and os.path.isabs(str(source)) else source,
        "chars": len(text), "paragraphs": text.count("\n\n") + 1,
        "sha256_text": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "warnings": warns,
    }
    if source and os.path.exists(str(source)):
        manifest["source_bytes"] = os.path.getsize(source)
        manifest["source_sha256"] = sha256(source)
    json.dump(manifest, open(os.path.join(args.out, "input_manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    log(fh, "resolve_input", "ok", "chars=%d source=%s" % (len(text), source))

    audit_dir = os.path.join(args.out, "audit")
    if os.path.isdir(audit_dir) and not args.reuse_audit:
        shutil.rmtree(audit_dir)
    t0 = time.time()
    if args.reuse_audit and os.path.exists(os.path.join(audit_dir, "result.json")):
        proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="reuse audit", stderr="")
    else:
        proc = subprocess.run([sys.executable, CLI, "run", "--input", norm, "--out", audit_dir, "--mode", args.mode],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    log(fh, "audit", "ok" if proc.returncode == 0 else "failed", (proc.stdout or proc.stderr or "")[-400:],
        (time.time() - t0) * 1000)
    result_path = os.path.join(audit_dir, "result.json")
    if not os.path.exists(result_path):
        log(fh, "audit", "failed", "没有生成 result.json")
        print(json.dumps({"status": "failed", "reason": "audit_cli 未产出 result.json",
                          "stdout": proc.stdout[-1000:], "stderr": proc.stderr[-1000:]}, ensure_ascii=False))
        return 1
    audit = json.load(open(result_path, encoding="utf-8"))
    val_path = os.path.join(audit_dir, "validation.json")
    validation = json.load(open(val_path, encoding="utf-8")) if os.path.exists(val_path) else {"passed": False}

    findings = audit.get("findings") or []
    stats = audit.get("stats") or {}
    report_md = open(os.path.join(audit_dir, "audit_report.md"), encoding="utf-8").read()
    for name in ("audit_findings.csv", "audit_report.md", "validation.json"):
        src = os.path.join(audit_dir, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(args.out, name))

    result = {
        "case_id": case_id,
        "status": "ok" if validation.get("passed") else "partial",
        "summary": {
            "total_findings": len(findings),
            "by_severity": stats.get("by_severity", {}),
            "by_category": stats.get("by_category", {}),
            "pending_review": (stats.get("by_confidence") or {}).get("待复核", 0),
            "coverage": audit.get("coverage", {}),
        },
        "findings": findings,
        "evidence": {
            "source": source, "chars": len(text),
            "locator_format": "S{节}/P{段}/Q{句}#{起}-{止}（0 基字符区间）",
            "quotes_verified": validation.get("passed", False),
            "quote_policy": "每条 quote 必须能在原文逐字命中，否则校验失败",
        },
        "uncertainty": {
            "pending_review": (stats.get("by_confidence") or {}).get("待复核", 0),
            "warnings": warns,
            "not_checked": [] if validation.get("passed") else validation.get("failed", []),
        },
        "report_markdown": report_md,
        "validation": validation,
        "stats": stats,
        "meta": audit.get("meta", {}),
        "coverage": audit.get("coverage", {}),
        "contract": audit.get("contract", {}),
        "run": {"mode": args.mode, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "duration_s": round(time.time() - started, 2), "args": vars(args)},
    }
    # 常见 output_contract 字段别名，避免评测器按固定键名取不到值
    result["issues"] = findings
    result["review_findings"] = findings
    result["review_report"] = report_md
    result["report"] = report_md
    result["result_status"] = result["status"]
    result["pending_review"] = result["uncertainty"]["pending_review"]
    oc = find_output_contract(case)
    if oc is not None:
        result["output_contract"] = oc
        keys = oc.keys() if isinstance(oc, dict) else oc
        missing = []
        for k in keys:
            if isinstance(result, dict) and k in result:
                continue
            v = guess_field(result, k)
            result[k] = v
            if v is None:
                missing.append(k)
        result["uncertainty"]["missing_contract_fields"] = missing
    json.dump(result, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    log(fh, "write_result", "ok", "findings=%d validation=%s" % (len(findings), validation.get("passed")))
    fh.close()
    print(json.dumps({"status": result["status"], "case_id": case_id, "findings": len(findings),
                      "validation_passed": validation.get("passed"),
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0 if validation.get("passed") else 2


if __name__ == "__main__":
    sys.exit(main())




