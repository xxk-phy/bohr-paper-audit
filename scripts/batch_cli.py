"""batch_cli.py — 三案例批量审查与评分表。

题面要求“至少 3 个案例”“原始输出、运行日志和评分表”。本脚本一次跑完
examples/ 下的全部案例（或指定目录），为每个案例生成独立输出目录，
并汇总 run_log.jsonl（逐阶段日志）与 scorecard.csv（评分表）。

用法：
  python scripts/batch_cli.py run --cases examples --out out_batch --mode all
  python scripts/batch_cli.py validate --out out_batch

输出：
  cases/<case>/            每个案例的 7 件输出（audit_findings.csv 等）
  run_log.jsonl            每案例每阶段一行：case/stage/status/ms/exit/detail
  scorecard.csv            每案例一行：规模、问题数、严重度分布、待复核、台账、自检
  batch_summary.json       汇总：案例数、总问题数、全部自检是否通过
  validation_batch.json    批量自检结果
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "audit_cli.py")

SCORE_COLS = ["case", "chars", "sections", "refs", "cites", "findings", "high", "medium", "low",
              "manual_review", "ledger_total", "ledger_supported", "claims_total",
              "validation_passed", "failed_checks", "duration_ms", "output_dir"]


def log_line(fh, case, stage, status, ms=None, exit_code=None, detail=""):
    rec = {"case": case, "stage": stage, "status": status, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if ms is not None:
        rec["ms"] = int(ms)
    if exit_code is not None:
        rec["exit"] = exit_code
    if detail:
        rec["detail"] = detail[:300]
    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    fh.flush()


def run_case(case_path, out_root, mode, logfh):
    name = os.path.splitext(os.path.basename(case_path))[0]
    out_dir = os.path.join(out_root, "cases", name)
    start = time.time()
    log_line(logfh, name, "start", "ok", detail="mode=%s" % mode)
    proc = subprocess.run([sys.executable, CLI, "run", "--input", case_path, "--out", out_dir, "--mode", mode],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    dur = (time.time() - start) * 1000
    log_line(logfh, name, "run", "ok" if proc.returncode == 0 else "failed", dur, proc.returncode,
             (proc.stdout or "")[-200:] or (proc.stderr or "")[-200:])
    result_path = os.path.join(out_dir, "result.json")
    val_path = os.path.join(out_dir, "validation.json")
    if not (os.path.exists(result_path) and os.path.exists(val_path)):
        return {"case": name, "validation_passed": "no_output", "duration_ms": int(dur), "output_dir": out_dir}
    result = json.load(open(result_path, encoding="utf-8"))
    val = json.load(open(val_path, encoding="utf-8"))
    meta, stats = result["meta"], result["stats"]
    ledge = result.get("citation_ledger") or []
    claims = result.get("claim_map") or []
    row = {
        "case": name,
        "chars": meta["n_chars"],
        "sections": meta["n_sections"],
        "refs": meta["n_refs"],
        "cites": meta["n_cites"],
        "findings": stats["total"],
        "high": stats["by_severity"]["high"],
        "medium": stats["by_severity"]["medium"],
        "low": stats["by_severity"]["low"],
        "manual_review": stats["by_confidence"]["待复核"],
        "ledger_total": len(ledge),
        "ledger_supported": sum(1 for x in ledge if x.get("support") == "supported"),
        "claims_total": len(claims),
        "validation_passed": "yes" if val["passed"] else "no",
        "failed_checks": ";".join(val.get("failed") or []),
        "duration_ms": int(dur),
        "output_dir": os.path.relpath(out_dir, out_root),
    }
    log_line(logfh, name, "validate", "ok" if val["passed"] else "failed", detail=";".join(val.get("failed") or []) or "all passed")
    return row


def do_run(args):
    cases = []
    if os.path.isdir(args.cases):
        cases = sorted(os.path.join(args.cases, f) for f in os.listdir(args.cases) if f.lower().endswith(".json"))
    else:
        cases = [args.cases]
    if len(cases) < 3:
        print(json.dumps({"error": "至少需要 3 个案例，当前 %d 个" % len(cases)}, ensure_ascii=False))
        return 2
    os.makedirs(args.out, exist_ok=True)
    rows = []
    with open(os.path.join(args.out, "run_log.jsonl"), "w", encoding="utf-8") as logfh:
        for c in cases:
            rows.append(run_case(c, args.out, args.mode, logfh))
    with open(os.path.join(args.out, "scorecard.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SCORE_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in SCORE_COLS})
    summary = {
        "mode": args.mode,
        "n_cases": len(cases),
        "total_findings": sum(int(r.get("findings") or 0) for r in rows),
        "all_validation_passed": all(r.get("validation_passed") == "yes" for r in rows),
        "cases": rows,
    }
    json.dump(summary, open(os.path.join(args.out, "batch_summary.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"out": args.out, "n_cases": len(cases), "all_passed": summary["all_validation_passed"],
                      "total_findings": summary["total_findings"]}, ensure_ascii=False, indent=2))
    return 0 if summary["all_validation_passed"] else 1


def do_validate(args):
    score_path = os.path.join(args.out, "scorecard.csv")
    checks = []
    ok = True
    if not os.path.exists(score_path):
        checks.append({"name": "评分表存在", "passed": False, "detail": "缺 scorecard.csv"})
        ok = False
    else:
        rows = list(csv.DictReader(open(score_path, encoding="utf-8-sig")))
        checks.append({"name": "案例数不少于 3", "passed": len(rows) >= 3, "detail": "%d 个" % len(rows)})
        checks.append({"name": "每案自检通过", "passed": all(r["validation_passed"] == "yes" for r in rows),
                       "detail": ",".join(r["case"] for r in rows if r["validation_passed"] != "yes") or "all passed"})
        checks.append({"name": "每案输出完整",
                       "passed": all(os.path.exists(os.path.join(args.out, r["output_dir"], "audit_report.md")) for r in rows),
                       "detail": "audit_report.md"})
        checks.append({"name": "运行日志存在", "passed": os.path.exists(os.path.join(args.out, "run_log.jsonl")), "detail": "run_log.jsonl"})
        ok = all(c["passed"] for c in checks)
    rep = {"passed": ok, "checks": checks}
    json.dump(rep, open(os.path.join(args.out, "validation_batch.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cases", default=os.path.join(os.path.dirname(HERE), "examples"))
    r.add_argument("--out", required=True)
    r.add_argument("--mode", default="all", choices=("all", "citation", "method", "logic"))
    v = sub.add_parser("validate")
    v.add_argument("--out", required=True)
    a = ap.parse_args()
    return do_run(a) if a.cmd == "run" else do_validate(a)


if __name__ == "__main__":
    sys.exit(main())
