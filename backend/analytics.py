"""Read-only analysis of the exact saved evaluation run; never rerun models."""
from collections import Counter
import json
import math
from pathlib import Path
import statistics


def refusal_reason(generation):
    if not generation.get("unanswerable"):
        return None
    if generation.get("refusal_reason"):
        return generation["refusal_reason"]
    # Older runs retain the original model decision, before quote validation.
    raw = generation.get("raw_generation")
    if isinstance(raw, dict):
        if raw.get("unanswerable"):
            return "insufficient_evidence"
        if not str(raw.get("answer", "")).strip():
            return "empty_answer"
        return "citation_validation_failed"
    if generation.get("context_ids") == []:
        return "no_context"
    return "unknown"


def summarize(records):
    rows = []
    for method in ("bm25", "dense", "hybrid"):
        group = [r for r in records if r["method"] == method]
        if not group:
            continue
        times = sorted(r["retrieval"]["seconds"] + r["generation"]["seconds"] for r in group)
        reasons = Counter(filter(None, (refusal_reason(r["generation"]) for r in group)))
        valid = [r for r in group if not r["generation"].get("generation_error")]
        unambiguous = [r for r in valid if not r.get("ambiguous_answerability")]
        kinds = []
        for kind in sorted({r["kind"] for r in group}):
            subset = [r for r in group if r["kind"] == kind]
            kinds.append({"kind": kind, "questions": len(subset),
                          "answer_f1": statistics.mean(r["scores"]["Answer F1"] for r in subset),
                          "evidence_f1": statistics.mean(r["scores"]["Evidence F1"] for r in subset)})
        rows.append({"method": method, "questions": len(group), "refusals": sum(reasons.values()),
                     "answered": sum(not r["generation"]["unanswerable"] for r in valid),
                     "format_failures": len(group) - len(valid), "refusal_reasons": dict(reasons),
                     "rejected_citations": sum(len(r["generation"].get("rejected_citations", [])) for r in group),
                     "median_seconds": statistics.median(times), "p95_seconds": times[math.ceil(.95 * len(times)) - 1],
                     "mean_retrieval_seconds": statistics.mean(r["retrieval"]["seconds"] for r in group),
                     "mean_generation_seconds": statistics.mean(r["generation"]["seconds"] for r in group),
                     "correct_refusals": sum(not r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous),
                     "false_refusals": sum(r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous),
                     "missed_refusals": sum(not r["answerable"] and not r["generation"]["unanswerable"] for r in unambiguous),
                     "excluded_from_refusal_counts": len(group) - len(unambiguous), "by_kind": kinds})
    return {"status": "available", "methods": rows}


def load_analytics(report, reports_dir):
    location = report.get("records_path")
    if report.get("status") != "completed" or not location:
        return {"status": "unavailable", "methods": []}
    root = Path(reports_dir).resolve()
    path = Path(location)
    if not path.is_absolute():
        path = root.parent / path
    path = path.resolve()
    if not path.is_relative_to(root):
        return {"status": "unavailable", "methods": []}
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
        # Do not silently analyze a partial or unrelated saved run.
        expected = report.get("test_count", 0)
        if expected <= 0:
            raise ValueError("Empty evaluation")
        for method in ("bm25", "dense", "hybrid"):
            ids = [r["id"] for r in records if r["method"] == method]
            if len(ids) != expected or len(set(ids)) != expected:
                raise ValueError("Incomplete evaluation")
        if len({r["id"] for r in records}) != expected:
            raise ValueError("Unpaired evaluation")
        return summarize(records)
    except (OSError, ValueError, KeyError, TypeError, statistics.StatisticsError):
        return {"status": "unavailable", "methods": []}
