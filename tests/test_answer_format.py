import copy
import importlib.util
import json

import pytest
from pydantic import ValidationError

from backend.config import ROOT
from backend.generation import GeneratedAnswer, canonical_answer, interpret_answer
from backend import experiments


@pytest.mark.parametrize("answer,expected", [
    ("true", "Yes"), ("FALSE", "No"), (" Yes ", "Yes"), ("no.", "No"),
    ('"True"', "Yes"), ("Да!", "Yes"), ("нет", "No"), ("‘false’", "No"),
])
def test_isolated_boolean_labels_use_qasper_strings(answer, expected):
    assert canonical_answer(answer) == expected


@pytest.mark.parametrize("answer", [
    "The result is true.", "Yes, because the model improved.", "Not true",
    "true/false", "0", "1", "Unanswerable", "False positive rate", "Yes [S1]",
])
def test_normalization_never_extracts_a_label_from_a_statement(answer):
    assert canonical_answer(answer) == answer


def test_json_boolean_is_still_a_schema_failure():
    with pytest.raises(ValidationError):
        GeneratedAnswer.model_validate({"answer": True, "unanswerable": False, "citations": []}, strict=True)


def test_normalization_keeps_raw_data_and_requires_valid_evidence():
    quote = "The experiment includes a supervised baseline."
    contexts = {"S1": {"id": "c", "paper_id": "p", "title": "Paper", "section": "Results",
                       "paragraph_ids": ["p1"], "text": quote}}
    value = {"answer": "true", "unanswerable": False, "citations": [{"id": "S1", "quote": quote}]}
    original = copy.deepcopy(value)
    result = interpret_answer(value, contexts, "Is there a supervised baseline?")
    assert result["answer"] == "Yes" and not result["unanswerable"]
    assert result["answer_normalization"] == "yes-no-v1"
    assert value == original
    assert result["sources"][0]["quote"] == quote
    assert interpret_answer(value, {}, "Is there a baseline?")["answer"] == "Unanswerable"
    value["unanswerable"] = True
    assert interpret_answer(value, contexts, "Is there a baseline?")["answer"] == "Unanswerable"


def test_official_evaluator_remains_strict_but_canonical_labels_match():
    spec = importlib.util.spec_from_file_location("qasper_format_test", ROOT / "vendor/qasper_evaluator.py")
    evaluator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evaluator)
    assert evaluator.token_f1_score("true", "Yes") == 0
    assert evaluator.token_f1_score(canonical_answer("true"), "Yes") == 1
    assert evaluator.token_f1_score(canonical_answer("false"), "No") == 1
    assert evaluator.token_f1_score(canonical_answer("false"), "Yes") == 0


def test_dev_gate_blocks_noncanonical_answer_before_test(tmp_path):
    references = tmp_path / "references"
    references.mkdir()
    (references / "dev.json").write_text("{}", encoding="utf-8")

    class Index:
        data = tmp_path

        def search(self, *args, **kwargs):
            return {"hits": []}

    class Generator:
        def answer(self, *args):
            return {"answer": "Yes, because it does.", "unanswerable": False, "sources": []}

    class Evaluator:
        def get_answers_and_evidence(self, *args, **kwargs):
            return {"dev-only": []}

        def evaluate(self, *args):
            return {"Answer F1": 0}

    cases = [{"id": "dev-only", "kind": "yes_no", "query": "Does it work?"}]
    with pytest.raises(ValueError, match="failed dev validation"):
        experiments.validate_answer_format(Index(), Generator(), cases, {"bm25": 256}, tmp_path,
                                           Evaluator(), {}, lambda _: None)
    report = json.loads((tmp_path / "answer_format_validation.json").read_text())
    assert report["status"] == "failed"
    assert report["question_ids"] == ["dev-only"]
    assert report["generation"][0]["format_violations"] == 1


def test_previous_results_are_archived_before_replacement(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "REPORTS", tmp_path)
    monkeypatch.setattr(experiments, "ROOT", tmp_path)
    original = {"fingerprint": "abc123", "generation": [{"Answer F1": 0}]}
    (tmp_path / "results.json").write_text(json.dumps(original), encoding="utf-8")
    (tmp_path / "analysis.md").write_text("Previous analysis", encoding="utf-8")
    archived = experiments.archive_results()
    assert json.loads((tmp_path / archived).read_text()) == original
    (tmp_path / "results.json").write_text('{"fingerprint":"new"}', encoding="utf-8")
    assert json.loads((tmp_path / archived).read_text()) == original
    assert (tmp_path / "history/abc123/analysis.md").read_text() == "Previous analysis"
