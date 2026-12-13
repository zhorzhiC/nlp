"""Deterministic dev selection and held-out QASPER evaluation, with checkpoints."""
from collections import Counter
from datetime import datetime, timezone
import csv
import importlib.util
import json
import math
from pathlib import Path
import platform
import shutil
import statistics
import time
from .config import ROOT, REPORTS, BGE_REVISION, MODEL_NAME
from .corpus import balanced_sample, cases_for_split, digest, normalized
from .generation import ANSWER_FORMAT

def evidence_ranking(hits):
    seen, ranking = set(), []
    for hit in hits:
        for pid in hit["paragraph_ids"]:
            if pid not in seen:
                ranking.append(pid)
                seen.add(pid)
    return ranking

def retrieval_metrics(hits, evidence_sets, k):
    # Convert overlapping chunks to unique source paragraphs before the cutoff.
    ranking = evidence_ranking(hits)[:k]
    paragraphs = set(ranking)
    references = [set(ref) for ref in evidence_sets if ref]
    if not references:
        return None
    values = []
    for gold in references:
        gain, reciprocal = 0.0, 0.0
        for rank, pid in enumerate(ranking, 1):
            if pid in gold:
                gain += 1 / math.log2(rank + 1)
                reciprocal = reciprocal or 1.0 / rank
        ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(k, len(gold)) + 1))
        values.append({"recall": len(paragraphs & gold) / len(gold), "mrr": reciprocal, "ndcg": gain / ideal})
    return max(values, key=lambda v: (v["ndcg"], v["recall"]))

def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8")
    temporary.replace(path)

def code_hash():
    return digest({p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "backend").glob("*.py"))})

def archive_results():
    """Keep the previous published report and its analysis before a new run."""
    current = REPORTS / "results.json"
    if not current.exists():
        return None
    previous = json.loads(current.read_text(encoding="utf-8"))
    archive = REPORTS / "history" / previous["fingerprint"][:20]
    archive.mkdir(parents=True, exist_ok=True)
    for source in REPORTS.iterdir():
        if source.is_file() and not (archive / source.name).exists():
            shutil.copy2(source, archive / source.name)
    assert json.loads((archive / "results.json").read_text(encoding="utf-8")) == previous
    return (archive / "results.json").relative_to(ROOT).as_posix()


def validate_answer_format(index, generator, dev, selected, work, evaluator, paragraph_lookup, progress):
    """Freeze and check the answer contract on dev before generating test answers."""
    cases = [case for case in dev if case["kind"] == "yes_no"]
    if not cases:
        raise ValueError("No eligible boolean dev questions for answer-format validation")
    references = json.loads((index.data / "references/dev.json").read_text(encoding="utf-8"))
    all_gold = evaluator.get_answers_and_evidence(references, text_evidence_only=True)
    gold = {case["id"]: all_gold[case["id"]] for case in cases}
    summary, records = [], []
    for method, size in selected.items():
        group = []
        for position, case in enumerate(cases):
            path = work / f'dev-format-{method}-{digest(case["id"])[:16]}.json'
            progress({"stage": "dev_answer_format", "method": method, "completed": position, "total": len(cases)})
            if path.exists():
                record = json.loads(path.read_text(encoding="utf-8"))
            else:
                retrieval = index.search(case["query"], method, size, 5, use_query_cache=False)
                generation = generator.answer(case["query"], retrieval["hits"])
                evidence = list(dict.fromkeys(paragraph_lookup[pid] for source in generation["sources"] for pid in source["paragraph_ids"]))
                prediction = {"answer": "" if generation.get("generation_error") else ("Unanswerable" if generation["unanswerable"] else generation["answer"]), "evidence": evidence}
                record = {"id": case["id"], "method": method, "question": case["query"], "retrieval": retrieval,
                          "generation": generation, "prediction": prediction,
                          "scores": evaluator.evaluate({case["id"]: gold[case["id"]]}, {case["id"]: prediction})}
                write_json(path, record)
            group.append(record)
        answered = [r for r in group if not r["generation"]["unanswerable"] and not r["generation"].get("generation_error")]
        summary.append({"method": method, "questions": len(group), "answered": len(answered),
                        "refusals": sum(r["generation"]["unanswerable"] for r in group),
                        "format_failures": sum(bool(r["generation"].get("generation_error")) for r in group),
                        "format_violations": sum(r["prediction"]["answer"] not in ANSWER_FORMAT["boolean_answers"] for r in answered),
                        "normalized_answers": sum(bool(r["generation"].get("answer_normalization")) for r in group),
                        **evaluator.evaluate(gold, {r["id"]: r["prediction"] for r in group})})
        records.extend(group)
    passed = all(not r["format_violations"] and not r["format_failures"] for r in summary) and any(r["answered"] for r in summary)
    validation = {"status": "passed" if passed else "failed", "split": "dev", "policy": ANSWER_FORMAT,
                  "source_sha256": code_hash(), "question_ids": [c["id"] for c in cases], "generation": summary,
                  "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                  "selection": "All eligible text-evidence boolean dev cases; all three methods; no test labels used.",
                  "gate": "Zero final answer-format violations and generation-format failures, with at least one supported answer. F1 is descriptive, not a tuning target."}
    write_json(work / "dev_format_predictions.json", records)
    write_json(work / "answer_format_validation.json", validation)
    if not passed:
        raise ValueError("Answer format failed dev validation; held-out generation was not started")
    return validation


def run_experiments(index, generator, progress, test_count=60):
    REPORTS.mkdir(exist_ok=True)
    corpus = index.corpus
    dev = [c for c in cases_for_split("dev", corpus, index.data) if c["answerable"] and any(c["evidence_sets"]) and not c["non_text_evidence"]]
    test = balanced_sample(cases_for_split("test", corpus, index.data), test_count)
    if len(test) != test_count:
        raise ValueError("Not enough text-evidence test questions")
    paragraph_lookup = {}
    for split in ("train", "dev", "test"):
        originals = json.loads((index.data / f"references/{split}.json").read_text(encoding="utf-8"))
        for paper_id, paper in originals.items():
            sections = [{"paragraphs": [paper.get("abstract", "")]}] + paper["full_text"]
            for section_index, section in enumerate(sections):
                for paragraph_index, text in enumerate(section["paragraphs"]):
                    paragraph_lookup[f"{paper_id}:s{section_index}:p{paragraph_index}"] = text
    evaluator_path = ROOT / "vendor/qasper_evaluator.py"
    spec = importlib.util.spec_from_file_location("official_qasper_evaluator", evaluator_path)
    evaluator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evaluator)
    references = json.loads((index.data / "references/test.json").read_text(encoding="utf-8"))
    gold_all = evaluator.get_answers_and_evidence(references, text_evidence_only=True)
    gold = {c["id"]: gold_all[c["id"]] for c in test}
    fingerprint = digest([corpus["sha256"], BGE_REVISION, MODEL_NAME, code_hash(), [c["id"] for c in test], generator.status().get("digest")])
    work = REPORTS / "runs" / fingerprint[:20]
    work.mkdir(parents=True, exist_ok=True)
    previous_report = archive_results()
    write_json(work / "backend_source.json", {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "backend").glob("*.py"))})
    write_json(work / "test_cases.json", test)
    rows = []
    for size in (256, 512, 1024):
        progress({"stage": "index", "size": size})
        index.build(size, progress)
        index.embedder.encode(["Warm up scientific document retrieval."])
        for method in ("bm25", "dense", "hybrid"):
            path = work / f"dev-{method}-{size}.json"
            if path.exists():
                records = json.loads(path.read_text(encoding="utf-8"))
            else:
                records = []
                for position, case in enumerate(dev):
                    result = index.search(case["query"], method, size, 10, use_query_cache=False)
                    metrics = {str(k): retrieval_metrics(result["hits"], case["evidence_sets"], k) for k in (3, 5, 10)}
                    records.append({"id": case["id"], "seconds": result["seconds"], "metrics": metrics,
                                    "retrieved_chunk_ids": [h["id"] for h in result["hits"]]})
                    progress({"stage": "dev", "size": size, "method": method, "completed": position + 1, "total": len(dev)})
                write_json(path, records)
            for k in (3, 5, 10):
                rows.append({"method": method, "chunk_size": size, "k": k, "questions": len(records),
                             **{name: statistics.mean(r["metrics"][str(k)][name] for r in records) for name in ("recall", "mrr", "ndcg")},
                             "seconds": statistics.mean(r["seconds"] for r in records)})
    selected = {}
    for method in ("bm25", "dense", "hybrid"):
        best = sorted([r for r in rows if r["method"] == method and r["k"] == 5], key=lambda r: (-r["ndcg"], r["seconds"], r["chunk_size"]))[0]
        selected[method] = best["chunk_size"]
    write_json(work / "selected_configs.json", selected)
    # Warm the same local generator on a dev question, outside held-out metrics.
    warm_context = index.search(dev[0]["query"], "hybrid", selected["hybrid"], 5, paper_ids=[dev[0]["paper_id"]])
    progress({"stage": "llm_warmup", "case_id": dev[0]["id"]})
    warm_answer = generator.answer(dev[0]["query"], warm_context["hits"])
    write_json(work / "dev_llm_warmup.json", {"case_id": dev[0]["id"], "generation": warm_answer})
    format_validation = validate_answer_format(index, generator, dev, selected, work, evaluator, paragraph_lookup, progress)
    test_started_at = datetime.now(timezone.utc).isoformat()
    summary, all_records, errors = [], [], []
    for method, size in selected.items():
        records = []
        for position, case in enumerate(test):
            path = work / f'test-{method}-{digest(case["id"])[:16]}.json'
            progress({"stage": "test_generation", "method": method, "completed": position, "total": len(test)})
            if path.exists():
                record = json.loads(path.read_text(encoding="utf-8"))
            else:
                retrieval = index.search(case["query"], method, size, 5, use_query_cache=False)
                generation = generator.answer(case["query"], retrieval["hits"])
                # Official Evidence F1 compares original paragraph strings, not chunk text.
                evidence = list(dict.fromkeys(paragraph_lookup[pid] for source in generation["sources"] for pid in source["paragraph_ids"]))
                prediction = {"answer": "" if generation.get("generation_error") else ("Unanswerable" if generation["unanswerable"] else generation["answer"]), "evidence": evidence}
                scores = evaluator.evaluate({case["id"]: gold[case["id"]]}, {case["id"]: prediction})
                record = {"id": case["id"], "method": method, "chunk_size": size, "question": case["query"], "kind": case["kind"],
                          "answerable": case["answerable"], "ambiguous_answerability": case["ambiguous_answerability"],
                          "retrieval": retrieval, "generation": generation, "prediction": prediction, "scores": scores}
                write_json(path, record)
            records.append(record)
        predicted = {r["id"]: r["prediction"] for r in records}
        metrics = evaluator.evaluate(gold, predicted)
        unambiguous = [r for r in records if not r["ambiguous_answerability"]]
        tp = sum(not r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous)
        fp = sum(r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous)
        fn = sum(not r["answerable"] and not r["generation"]["unanswerable"] for r in unambiguous)
        summary.append({"method": method, "chunk_size": size, "questions": len(records), **metrics,
                        "refusal_precision": tp / (tp + fp) if tp + fp else 0.0, "refusal_recall": tp / (tp + fn) if tp + fn else 0.0,
                        "seconds": statistics.mean(r["retrieval"]["seconds"] + r["generation"]["seconds"] for r in records),
                        "prompt_tokens": sum(r["generation"].get("usage", {}).get("prompt_tokens", 0) for r in records),
                        "format_failures": sum(bool(r["generation"].get("generation_error")) for r in records),
                        "normalized_answers": sum(bool(r["generation"].get("answer_normalization")) for r in records),
                        "normalized_citations": sum(bool(s.get("quote_normalization")) for r in records for s in r["generation"]["sources"]),
                        "rejected_citations": sum(len(r["generation"].get("rejected_citations", [])) for r in records)})
        all_records.extend(records)
        for record in records:
            if record["scores"]["Answer F1"] < 0.5 or record["scores"]["Evidence F1"] < 0.5:
                errors.append({"id": record["id"], "method": method, "question": record["question"], "answer": record["prediction"]["answer"],
                               "answer_f1": record["scores"]["Answer F1"], "evidence_f1": record["scores"]["Evidence F1"],
                               "refusal": record["generation"]["unanswerable"], "rejected_citations": record["generation"].get("rejected_citations", [])})
    excluded = Counter(c["kind"] for c in cases_for_split("test", corpus, index.data) if c["non_text_evidence"])
    report = {"status": "completed", "fingerprint": fingerprint, "source_sha256": code_hash(), "corpus_sha256": corpus["sha256"],
              "model": generator.status(), "embedding_revision": BGE_REVISION, "python": platform.python_version(),
              "test_count": len(test), "test_types": dict(Counter(c["kind"] for c in test)), "dev_questions": len(dev),
              "answer_format": ANSWER_FORMAT, "answer_format_validation": format_validation,
              "test_started_at_utc": test_started_at, "previous_report": previous_report,
              "non_text_test_questions_excluded_by_type": dict(excluded), "selected_configs": selected,
              "retrieval": rows, "generation": summary, "error_count": len(errors), "records_path": str(work / "test_predictions.json"),
              "notes": ["Collection-wide retrieval with paper title prepended to original QASPER question.",
                        "Dev-only chunk-size selection by nDCG@5; identical LLM settings for all methods.",
                        "Test subset is balanced by answer type, not the original QASPER distribution.",
                        "Query-vector caching disabled during benchmarks; dense and hybrid include fresh CPU query encoding after warmup.",
                        "Local generator warmed on a dev question immediately before held-out generation timings.",
                        "Yes/no answer contract frozen and validated on all eligible boolean dev questions before held-out generation; official evaluator unchanged.",
                        "Malformed JSON/Unicode model outputs receive an empty predicted answer, are retained escaped, and are counted separately as format failures.",
                        "Retrieval metrics use k unique source paragraphs, derived from ranked chunks, with standard binary nDCG.",
                        "Exact quote validation checks provenance, not semantic entailment; token F1 is not a factuality guarantee."]}
    write_json(work / "test_predictions.json", all_records)
    write_json(work / "errors.json", errors)
    for name, records in (("retrieval", rows), ("generation", summary)):
        with (REPORTS / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    write_json(REPORTS / "results.json", report)
    write_json(REPORTS / "errors.json", errors)
    write_json(REPORTS / "answer_format_validation.json", format_validation)
    make_plots(report)
    progress({"stage": "completed", "results": str(REPORTS / "results.json")})
    return report

def make_plots(report):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
    colors = {"bm25": "#e69f00", "dense": "#0072b2", "hybrid": "#009e73"}
    for method in colors:
        rows = [r for r in report["retrieval"] if r["method"] == method and r["k"] == 5]
        axes[0].plot([r["chunk_size"] for r in rows], [r["ndcg"] for r in rows], "o-", label=method, color=colors[method])
    axes[0].set(xlabel="Chunk size (BGE tokens)", ylabel="nDCG@5", title="Development retrieval")
    axes[0].legend()
    rows = report["generation"]
    x = list(range(len(rows)))
    axes[1].bar([i - .18 for i in x], [r["Answer F1"] for r in rows], width=.36, label="Answer F1", color="#0072b2")
    axes[1].bar([i + .18 for i in x], [r["Evidence F1"] for r in rows], width=.36, label="Evidence F1", color="#009e73")
    axes[1].set(xticks=x, xticklabels=[r["method"] for r in rows], ylabel="F1", title=f'Held-out test ({report["test_count"]} questions)', ylim=(0, 1))
    axes[1].legend()
    fig.savefig(REPORTS / "comparison.png", dpi=180)
    plt.close(fig)
