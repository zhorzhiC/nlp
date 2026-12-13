"""Recompute official scores and verify the dev-before-test answer-format run."""
import copy
from datetime import datetime
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import ROOT, DATA, REPORTS, BGE_REVISION
from backend.corpus import cases_for_split, digest, load_corpus, normalized
from backend.experiments import code_hash, write_json
from backend.generation import ANSWER_FORMAT, canonical_answer


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def same_metrics(expected, measured):
    for key in ("Answer F1", "Evidence F1", "Missing predictions"):
        assert math.isclose(expected[key], measured[key], abs_tol=1e-12), (key, expected, measured)
    for kind, value in measured["Answer F1 by type"].items():
        assert math.isclose(expected["Answer F1 by type"][kind], value, abs_tol=1e-12)


report = read(REPORTS / "results.json")
work = REPORTS / "runs" / report["fingerprint"][:20]
records = read(work / "test_predictions.json")
cases = read(work / "test_cases.json")
corpus = load_corpus()
source = read(work / "backend_source.json")
assert report["status"] == "completed"
assert report["source_sha256"] == digest(source)
changed_backend_files = []
for name, text in source.items():
    if (ROOT / "backend" / name).read_text(encoding="utf-8") != text:
        changed_backend_files.append(name)
# UI analytics can evolve independently; the measured pipeline must match.
evaluated_modules = {"__init__.py", "config.py", "corpus.py", "experiments.py", "generation.py", "retrieval.py"}
assert not evaluated_modules.intersection(changed_backend_files), f"Evaluated source changed: {changed_backend_files}"
extra_backend_files = sorted(p.name for p in (ROOT / "backend").glob("*.py") if p.name not in source)
assert report["corpus_sha256"] == corpus["sha256"]
assert report["answer_format"] == ANSWER_FORMAT
assert len(cases) == report["test_count"] == 60 and len(records) == 180
assert Path(report["records_path"]).resolve() == (work / "test_predictions.json").resolve()

evaluator_path = ROOT / "vendor/qasper_evaluator.py"
evaluator_sha = hashlib.sha256(evaluator_path.read_bytes()).hexdigest()
assert evaluator_sha == read(ROOT / "resources.lock.json")["vendor/qasper_evaluator.py"]["sha256"]
spec = importlib.util.spec_from_file_location("qasper_verification", evaluator_path)
evaluator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluator)
gold = evaluator.get_answers_and_evidence(read(DATA / "references/test.json"), text_evidence_only=True)
gold = {case["id"]: gold[case["id"]] for case in cases}

previous_path = ROOT / report["previous_report"]
previous = read(previous_path)
previous_work = REPORTS / "runs" / previous["fingerprint"][:20]
previous_records = read(previous_work / "test_predictions.json")
previous_by_key = {(r["method"], r["id"]): r for r in previous_records}
assert cases == read(previous_work / "test_cases.json")
assert report["model"]["digest"] == previous["model"]["digest"]
assert report["corpus_sha256"] == previous["corpus_sha256"]
assert report["selected_configs"] == previous["selected_configs"]
assert report["source_sha256"] != previous["source_sha256"]
assert report["fingerprint"] != previous["fingerprint"]
manifest = read(previous_path.parent / "archive_manifest.json")
for name, expected in manifest.items():
    assert hashlib.sha256((previous_path.parent / name).read_bytes()).hexdigest() == expected, name

paragraphs = {}
for split in ("train", "dev", "test"):
    for paper_id, paper in read(DATA / f"references/{split}.json").items():
        for section_no, section in enumerate([{"paragraphs": [paper.get("abstract", "")]}] + paper["full_text"]):
            for paragraph_no, text in enumerate(section["paragraphs"]):
                paragraphs[f"{paper_id}:s{section_no}:p{paragraph_no}"] = text

validation = read(work / "answer_format_validation.json")
assert report["answer_format_validation"] == validation
assert read(REPORTS / "answer_format_validation.json") == validation
assert validation["status"] == "passed" and validation["split"] == "dev"
assert validation["source_sha256"] == report["source_sha256"]
assert validation["policy"] == ANSWER_FORMAT
assert datetime.fromisoformat(validation["completed_at_utc"]) <= datetime.fromisoformat(report["test_started_at_utc"])
dev_cases = [c for c in cases_for_split("dev", corpus) if c["kind"] == "yes_no" and c["answerable"] and any(c["evidence_sets"]) and not c["non_text_evidence"]]
assert validation["question_ids"] == [c["id"] for c in dev_cases]
assert not set(validation["question_ids"]) & gold.keys()
dev_records = read(work / "dev_format_predictions.json")
assert len(dev_records) == len(dev_cases) * 3
dev_gold = evaluator.get_answers_and_evidence(read(DATA / "references/dev.json"), text_evidence_only=True)
dev_gold = {c["id"]: dev_gold[c["id"]] for c in dev_cases}

citations = 0
for record in records + dev_records:
    generation = record["generation"]
    references = gold if record["id"] in gold else dev_gold
    prediction = record["prediction"]
    hits = {h["id"]: h for h in record["retrieval"]["hits"]}
    if record["id"] in gold:
        assert record["retrieval"]["hits"] == previous_by_key[record["method"], record["id"]]["retrieval"]["hits"]
    size = report["selected_configs"][record["method"]]
    assert record["retrieval"]["index_version"] == digest([corpus["sha256"], BGE_REVISION, size, 64, "section-sentences-v1"])
    assert set(generation["context_ids"]) <= hits.keys()
    if generation.get("generation_error"):
        expected_answer = ""
    elif generation["unanswerable"]:
        expected_answer = "Unanswerable"
        assert not generation["sources"]
    else:
        expected_answer = canonical_answer(generation["raw_generation"]["answer"])
        assert generation["answer"] == expected_answer
    assert prediction["answer"] == expected_answer
    assert prediction["evidence"] == list(dict.fromkeys(paragraphs[pid] for s in generation["sources"] for pid in s["paragraph_ids"]))
    same_metrics(record["scores"], evaluator.evaluate({record["id"]: references[record["id"]]}, {record["id"]: prediction}))
    for source in generation["sources"]:
        hit = hits[source["chunk_id"]]
        assert normalized(source["quote"]) in normalized(hit["text"])
        assert set(source["paragraph_ids"]) <= set(hit["paragraph_ids"])
        citations += 1

comparison = []
for method in ("bm25", "dense", "hybrid"):
    group = [r for r in records if r["method"] == method]
    assert len(group) == 60 and {r["id"] for r in group} == gold.keys()
    measured = evaluator.evaluate(gold, {r["id"]: r["prediction"] for r in group})
    summary = next(r for r in report["generation"] if r["method"] == method)
    same_metrics(summary, measured)
    old_group = [r for r in previous_records if r["method"] == method]
    old = next(r for r in previous["generation"] if r["method"] == method)
    same_metrics(old, evaluator.evaluate(gold, {r["id"]: r["prediction"] for r in old_group}))
    diagnostic = {r["id"]: copy.deepcopy(r["prediction"]) for r in old_group}
    for prediction in diagnostic.values():
        prediction["answer"] = canonical_answer(prediction["answer"])
    diagnostic_scores = evaluator.evaluate(gold, diagnostic)
    dev_group = [r for r in dev_records if r["method"] == method]
    assert len(dev_group) == len(dev_cases) and {r["id"] for r in dev_group} == dev_gold.keys()
    dev_summary = next(r for r in validation["generation"] if r["method"] == method)
    same_metrics(dev_summary, evaluator.evaluate(dev_gold, {r["id"]: r["prediction"] for r in dev_group}))
    assert dev_summary["format_violations"] == dev_summary["format_failures"] == 0
    assert all(r["generation"]["unanswerable"] or r["prediction"]["answer"] in ("Yes", "No") for r in dev_group)
    comparison.append({"method": method, "before": {k: old[k] for k in ("Answer F1", "Answer F1 by type", "Evidence F1")},
                       "new_inference": measured, "old_predictions_label_normalization_only": diagnostic_scores,
                       "test_boolean_format_violations": sum(r["kind"] == "yes_no" and not r["generation"]["unanswerable"] and not r["generation"].get("generation_error") and r["prediction"]["answer"] not in ("Yes", "No") for r in group),
                       "new_boolean_predictions": {r["id"]: r["prediction"]["answer"] for r in group if r["kind"] == "yes_no"},
                       "delta_answer_f1": measured["Answer F1"] - old["Answer F1"]})

verification = {"status": "passed", "fingerprint": report["fingerprint"], "corpus_sha256": corpus["sha256"],
                "papers": len(corpus["papers"]), "dev_questions": report["dev_questions"],
                "dev_boolean_questions": len(dev_cases), "dev_format_predictions": len(dev_records),
                "dev_format_gate_before_test": "passed", "dev_test_ids_disjoint": True,
                "frozen_backend_source_verified": True, "test_questions": len(cases), "test_predictions": len(records),
                "evaluated_backend_source_sha256": report["source_sha256"],
                "current_backend_source_sha256": code_hash(), "additional_backend_files": extra_backend_files,
                "auxiliary_backend_files_changed_since_snapshot": changed_backend_files,
                "source_note": "Scores refer to the saved complete source snapshot; all measured pipeline modules still match it. Auxiliary UI analytics changes are not part of the experiment.",
                "test_boolean_format_violations": sum(r["test_boolean_format_violations"] for r in comparison),
                "same_test_questions_as_previous_run": True, "same_model_and_corpus": True,
                "same_retrieved_test_hits_as_previous_run": True,
                "all_retrieval_indexes_match_current_corpus": True, "official_f1_recomputed": "passed",
                "official_evaluator_unchanged_sha256": evaluator_sha, "accepted_dev_and_test_citations_verified": citations,
                "previous_reports_unchanged": "passed", "previous_report": report["previous_report"],
                "scope": "Fresh collection-wide retrieval and inference; same held-out test reused, not a new independent test set."}
write_json(REPORTS / "experiment_verification.json", verification)
write_json(REPORTS / "answer_format_comparison.json", {"previous_report": report["previous_report"],
           "current_fingerprint": report["fingerprint"], "comparison": comparison,
           "diagnostic_note": "Normalization-only scores reuse OLD predictions, not a new inference run. New-inference scores include the prompt change and fresh generation."})
print(json.dumps(verification, indent=2))
for row in comparison:
    print(row["method"], "boolean F1", row["before"]["Answer F1 by type"]["boolean"], "->", row["new_inference"]["Answer F1 by type"]["boolean"])
