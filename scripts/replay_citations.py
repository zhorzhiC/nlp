"""Re-evaluate citation handling on identical stored outputs; no model requests."""
import copy
import csv
import importlib.util
import json
from pathlib import Path
import statistics
import shutil
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import ROOT, REPORTS, DATA
from backend.corpus import digest
from backend.experiments import code_hash, write_json, make_plots
from backend.generation import interpret_answer

current = json.loads((REPORTS / "results.json").read_text(encoding="utf-8"))
if current.get("postprocessing_replay"):
    origin = current["postprocessing_replay"]
    baseline = json.loads((ROOT / origin["input_report"]).read_text(encoding="utf-8"))
    originals = json.loads((ROOT / origin["input_records"]).read_text(encoding="utf-8"))
    cases = json.loads((ROOT / origin["input_cases"]).read_text(encoding="utf-8"))
else:
    baseline = current
    folder = REPORTS / "runs" / baseline["fingerprint"][:20]
    originals = json.loads((folder / "test_predictions.json").read_text(encoding="utf-8"))
    cases = json.loads((folder / "test_cases.json").read_text(encoding="utf-8"))
assert len(originals) == 180
source_hash = code_hash()
fingerprint = digest([baseline["fingerprint"], source_hash, "exact-quote-punctuation-v1"])
work = REPORTS / "runs" / fingerprint[:20]
work.mkdir(parents=True, exist_ok=True)
write_json(work / "strict_results.json", baseline)
write_json(work / "strict_predictions.json", originals)
write_json(work / "test_cases.json", cases)
baseline_traces = (ROOT / current["postprocessing_replay"]["input_report"]).parent if current.get("postprocessing_replay") else folder
for trace in baseline_traces.glob("dev-*.json"):
    if trace.resolve() != (work / trace.name).resolve():
        shutil.copyfile(trace, work / trace.name)
paragraphs = {}
for split in ("train", "dev", "test"):
    raw = json.loads((DATA / f"references/{split}.json").read_text(encoding="utf-8"))
    for pid, paper in raw.items():
        sections = [{"paragraphs": [paper.get("abstract", "")]}] + paper["full_text"]
        for section_no, section in enumerate(sections):
            for paragraph_no, text in enumerate(section["paragraphs"]):
                paragraphs[f"{pid}:s{section_no}:p{paragraph_no}"] = text
spec = importlib.util.spec_from_file_location("qasper_official", ROOT / "vendor/qasper_evaluator.py")
evaluator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluator)
raw_test = json.loads((DATA / "references/test.json").read_text(encoding="utf-8"))
all_gold = evaluator.get_answers_and_evidence(raw_test, text_evidence_only=True)
gold = {case["id"]: all_gold[case["id"]] for case in cases}
records = copy.deepcopy(originals)
for record in records:
    started = time.perf_counter()
    generation = record["generation"]
    if not generation.get("generation_error"):
        hits = {h["id"]: h for h in record["retrieval"]["hits"]}
        contexts = {f"S{i}": hits[key] for i, key in enumerate(generation["context_ids"], 1)}
        generation.update(interpret_answer(generation["raw_generation"], contexts, record["question"]))
    elapsed = time.perf_counter() - started
    generation["seconds"] += elapsed
    record.update(postprocessing_seconds=elapsed, inference_source_sha256=baseline["source_sha256"], postprocessing_source_sha256=source_hash)
    evidence = list(dict.fromkeys(paragraphs[pid] for source in generation["sources"] for pid in source["paragraph_ids"]))
    record["prediction"] = {"answer": "" if generation.get("generation_error") else ("Unanswerable" if generation["unanswerable"] else generation["answer"]), "evidence": evidence}
    record["scores"] = evaluator.evaluate({record["id"]: gold[record["id"]]}, {record["id"]: record["prediction"]})
    write_json(work / f'test-{record["method"]}-{digest(record["id"])[:16]}.json', record)
summary = []
for method in ("bm25", "dense", "hybrid"):
    group = [r for r in records if r["method"] == method]
    metrics = evaluator.evaluate(gold, {r["id"]: r["prediction"] for r in group})
    unambiguous = [r for r in group if not r["ambiguous_answerability"]]
    tp = sum(not r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous)
    fp = sum(r["answerable"] and r["generation"]["unanswerable"] for r in unambiguous)
    fn = sum(not r["answerable"] and not r["generation"]["unanswerable"] for r in unambiguous)
    summary.append({"method": method, "chunk_size": baseline["selected_configs"][method], "questions": len(group), **metrics,
        "refusal_precision": tp / (tp + fp) if tp + fp else 0.0, "refusal_recall": tp / (tp + fn) if tp + fn else 0.0,
        "seconds": statistics.mean(r["retrieval"]["seconds"] + r["generation"]["seconds"] for r in group),
        "prompt_tokens": sum(r["generation"].get("usage", {}).get("prompt_tokens", 0) for r in group),
        "format_failures": sum(bool(r["generation"].get("generation_error")) for r in group),
        "normalized_citations": sum(bool(s.get("quote_normalization")) for r in group for s in r["generation"]["sources"]),
        "rejected_citations": sum(len(r["generation"].get("rejected_citations", [])) for r in group)})
report = copy.deepcopy(baseline)
report.update(fingerprint=fingerprint, source_sha256=source_hash, inference_source_sha256=baseline["source_sha256"], records_path=str(work / "test_predictions.json"), generation=summary)
report["postprocessing_replay"] = {"strategy": "exact quote after matching outer quotation marks or <=3 trailing punctuation characters; prefix >=40 chars",
    "input_records": (work / "strict_predictions.json").relative_to(ROOT).as_posix(), "input_report": (work / "strict_results.json").relative_to(ROOT).as_posix(),
    "input_cases": (work / "test_cases.json").relative_to(ROOT).as_posix(), "input_records_sha256": digest(originals),
    "inference_reused_unchanged": True, "strict_baseline_generation": baseline["generation"],
    "latency_note": "Original measured inference/retrieval durations plus measured replay processing; no model rerun."}
report["notes"].append("Citation adapter replayed on the SAME 180 raw LLM outputs and contexts. Words, numbers and internal punctuation are never changed. Both strict baseline and final outputs retained. This adapter check is not a new independent test set.")
errors = [{"id": r["id"], "method": r["method"], "question": r["question"], "answer": r["prediction"]["answer"], "answer_f1": r["scores"]["Answer F1"],
           "evidence_f1": r["scores"]["Evidence F1"], "refusal": r["generation"]["unanswerable"], "rejected_citations": r["generation"]["rejected_citations"]}
          for r in records if r["scores"]["Answer F1"] < .5 or r["scores"]["Evidence F1"] < .5]
report["error_count"] = len(errors)
write_json(work / "test_predictions.json", records)
write_json(work / "errors.json", errors)
write_json(work / "selected_configs.json", report["selected_configs"])
write_json(REPORTS / "results.json", report)
write_json(REPORTS / "results_strict_baseline.json", baseline)
write_json(REPORTS / "errors.json", errors)
with (REPORTS / "generation.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
    writer.writeheader()
    writer.writerows(summary)
make_plots(report)
print(json.dumps({"records": len(records), "normalized_citations": sum(r["normalized_citations"] for r in summary),
    "metrics": [{k: r[k] for k in ("method", "Answer F1", "Evidence F1")} for r in summary]}, indent=2))
