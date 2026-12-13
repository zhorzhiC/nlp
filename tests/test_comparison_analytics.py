import json
from copy import deepcopy
import pytest
from fastapi.testclient import TestClient
from backend.analytics import load_analytics, summarize
from backend.generation import interpret_answer
from backend.store import History

HIT = {"id": "c1", "paper_id": "p1", "title": "Paper", "section": "Results",
       "paragraph_ids": ["p1:a"], "text": "The experiment uses BLEU and SARI."}


def test_refusals_distinguish_model_decision_from_provenance_failure():
    contexts = {"S1": HIT}
    value = {"answer": "BLEU", "unanswerable": False, "citations": [{"id": "S1", "quote": HIT["text"]}]}
    accepted = interpret_answer(value, contexts, "Какие метрики?")
    assert not accepted["unanswerable"] and accepted["refusal_reason"] is None
    value["citations"][0]["quote"] = "The paper uses an invented metric."
    rejected = interpret_answer(value, contexts, "Какие метрики?")
    assert rejected["refusal_reason"] == "citation_validation_failed"
    assert rejected["sources"] == [] and "цитатами" in rejected["answer"]
    value["unanswerable"] = True
    insufficient = interpret_answer(value, contexts, "Какие метрики?")
    assert insufficient["refusal_reason"] == "insufficient_evidence"
    assert "недостаточно" in insufficient["answer"]
    assert interpret_answer(value, {}, "Question")["refusal_reason"] == "no_context"
    value.update(answer=" ", unanswerable=False)
    assert interpret_answer(value, contexts, "Question")["refusal_reason"] == "empty_answer"


def test_uncited_source_reference_refuses_even_with_one_valid_quote():
    value = {"answer": "Uses BLEU [S2]", "unanswerable": False,
             "citations": [{"id": "S1", "quote": HIT["text"]}]}
    reply = interpret_answer(value, {"S1": HIT}, "Question")
    assert reply["refusal_reason"] == "citation_validation_failed"
    assert not reply["sources"]


def test_compare_keeps_settings_and_model_and_survives_one_method_failure(monkeypatch, tmp_path):
    from backend import app as module
    calls = []
    class Index:
        corpus = {"papers": [{"id": "p1"}], "sha256": "test"}
        def close(self): pass
        def search(self, question, method, size, depth, papers, **kwargs):
            calls.append((question, method, size, depth, papers, kwargs))
            if method == "dense":
                raise ValueError("Dense index unavailable")
            return {"hits": [HIT], "seconds": .25, "index_version": "test"}
    class Generator:
        def status(self): return {"available": True}
        def answer(self, question, hits):
            return {"answer": "Answer", "unanswerable": False, "sources": [], "seconds": .5,
                    "context_ids": ["c1"], "raw_generation": {"private": "unvalidated text"}}
    monkeypatch.setattr(module, "index", Index())
    monkeypatch.setattr(module, "generator", Generator())
    monkeypatch.setattr(module, "history", History(tmp_path / "history.db"))
    with TestClient(module.app) as client:
        request = {"message": "Question", "chunk_size": 256, "top_k": 10, "paper_ids": ["p1"], "model": "local-qwen"}
        result = client.post("/api/compare", json=request)
        assert result.status_code == 200
        values = result.json()["results"]
        assert [v["method"] for v in values] == ["bm25", "dense", "hybrid"]
        assert values[1]["error"] == "Dense index unavailable"
        assert values[0]["reply"]["retrieved_fragments"][0]["used_in_context"]
        assert values[2]["reply"]["retrieval_seconds"] == .25
        assert values[2]["reply"]["generation_seconds"] == .5
        assert values[2]["reply"]["model_id"] == "local-qwen"
        assert "raw_generation" not in values[0]["reply"]
        assert all(c[2:5] == (256, 10, ["p1"]) and c[5] == {"use_query_cache": False} for c in calls)
        assert client.get("/api/conversations").json() == []
        assert client.post("/api/compare", json={**request, "top_k": 4}).status_code == 422
        assert client.post("/api/compare", json={**request, "model": "unknown"}).status_code == 422
        chat = client.post("/api/chat", json={**request, "method": "bm25"}).json()
        stored = client.get(f'/api/conversations/{chat["conversation_id"]}').json()
        assert stored[1]["payload"]["retrieved_fragments"][0]["text"] == HIT["text"]


def evaluation_records():
    records = []
    for i in range(4):
        generation = {"unanswerable": i < 2, "seconds": i + .75, "sources": [], "rejected_citations": [],
                      "raw_generation": {"answer": "Answer", "unanswerable": i == 0}}
        if i == 1:
            generation["rejected_citations"] = [{"id": "S1", "quote": "invented"}]
        if i == 3:
            generation["generation_error"] = "invalid_json"
        records.append({"id": str(i), "method": "bm25", "kind": "yes_no" if i < 2 else "free_form",
                        "answerable": i in (0, 3), "ambiguous_answerability": False, "generation": generation,
                        "retrieval": {"seconds": .25}, "scores": {"Answer F1": i / 3, "Evidence F1": .5}})
    return records


def test_analytics_counts_failures_separately_and_uses_nearest_rank_p95():
    row = summarize(evaluation_records())["methods"][0]
    assert (row["answered"], row["refusals"], row["format_failures"]) == (1, 2, 1)
    assert row["refusal_reasons"] == {"insufficient_evidence": 1, "citation_validation_failed": 1}
    assert (row["correct_refusals"], row["false_refusals"], row["missed_refusals"]) == (1, 1, 1)
    assert row["excluded_from_refusal_counts"] == 1
    assert row["median_seconds"] == 2.5 and row["p95_seconds"] == 4
    assert row["rejected_citations"] == 1
    assert row["by_kind"][0]["kind"] == "free_form"
    assert row["by_kind"][0]["answer_f1"] == pytest.approx(5 / 6)


def test_saved_analysis_requires_complete_paired_run_inside_reports(tmp_path):
    root = tmp_path / "reports"
    root.mkdir()
    path = root / "test_predictions.json"
    records = evaluation_records()
    records += [{**deepcopy(r), "method": m} for m in ("dense", "hybrid") for r in evaluation_records()]
    path.write_text(json.dumps(records), encoding="utf-8")
    report = {"status": "completed", "test_count": 4, "records_path": str(path)}
    assert load_analytics(report, root)["status"] == "available"
    path.write_text(json.dumps(records[:-1]), encoding="utf-8")
    assert load_analytics(report, root)["status"] == "unavailable"
    assert load_analytics({**report, "records_path": str(tmp_path / "outside.json")}, root)["status"] == "unavailable"
    path.write_text("{", encoding="utf-8")
    assert load_analytics(report, root)["status"] == "unavailable"
