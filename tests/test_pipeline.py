import json
import re
import numpy as np
import pytest
from fastapi.testclient import TestClient
from backend.corpus import balanced_sample, digest, load_corpus, prepare
from backend.experiments import evidence_ranking, retrieval_metrics
from backend.generation import LocalGenerator, validate_citations, source_quote
from backend.retrieval import SearchIndex, chunk_papers, rrf
from backend.store import History

class Tokenizer:
    def __call__(self, text, **kwargs):
        return {"offset_mapping": [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]}
    def apply_chat_template(self, messages, **kwargs):
        return list(range(sum(len(m["content"].split()) for m in messages)))

class Embedder:
    tokenizer = Tokenizer()
    def encode(self, texts):
        vectors = np.array([[text.lower().count(w) + .1 for w in ("cats", "dogs", "fish")] for text in texts], dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

@pytest.fixture
def corpus(tmp_path):
    papers = [{"id": str(i), "title": word, "abstract": "", "split": "train", "url": "",
               "paragraphs": [{"id": f"{i}:p{j}", "section": "Methods", "text": (f"{word} are studied scientifically. " * 8) + f"Finding {j}."} for j in range(3)]}
              for i, word in enumerate(("cats", "dogs", "fish"))]
    value = {"papers": papers, "sha256": digest(papers)}
    (tmp_path / "corpus.json").write_text(json.dumps(value), encoding="utf-8")
    return tmp_path, value

def test_chunks_preserve_provenance_and_overlap(corpus):
    _, data = corpus
    chunks = chunk_papers(data["papers"], Tokenizer(), size=90, overlap=20)
    assert len(chunks) > 3
    for chunk in chunks:
        paper = next(p for p in data["papers"] if p["id"] == chunk["paper_id"])
        text = "\n\n".join(p["text"] for p in paper["paragraphs"])
        assert chunk["text"] in text
        assert chunk["token_count"] <= 90
        assert set(chunk["paragraph_ids"]) <= {p["id"] for p in paper["paragraphs"]}
    assert len({c["id"] for c in chunks}) == len(chunks)
    assert chunks == chunk_papers(data["papers"], Tokenizer(), size=90, overlap=20)

def test_search_methods_filter_and_index_identity(corpus):
    path, _ = corpus
    index = SearchIndex(path, Embedder())
    try:
        assert index.identity(256) != index.identity(512)
        for method in ("bm25", "dense", "hybrid"):
            assert index.search("cats", method)["hits"][0]["paper_id"] == "0"
            assert {h["paper_id"] for h in index.search("cats", method, paper_ids=["1"])["hits"]} == {"1"}
            assert index.search("cats", method, paper_ids=["missing"])["hits"] == []
        index.build(256)
        previous_identity = index.identity(512)
        index.corpus["sha256"] = "changed"
        assert index.identity(512) != previous_identity
    finally:
        index.close()

def test_rrf_and_metrics_do_not_count_overlap_twice():
    assert rrf([[0, 1, 2], [1, 0, 3]], 2) == [0, 1]
    hits = [{"paragraph_ids": ["a", "b"]}, {"paragraph_ids": ["b", "c"]}]
    assert evidence_ranking(hits) == ["a", "b", "c"]
    values = retrieval_metrics(hits, [["b", "c"]], 3)
    assert values["recall"] == 1
    assert values["mrr"] == .5
    assert 0 < values["ndcg"] < 1
    assert retrieval_metrics(hits, [[]], 3) is None

def test_citation_validation_rejects_invented_ids_and_quotes():
    contexts = {"S1": {"id": "chunk", "paper_id": "p", "title": "Paper", "section": "Results", "paragraph_ids": ["p1", "p2"],
                       "paragraph_texts": {"p1": "Cats are studied scientifically.", "p2": "This is the exact evidence."},
                       "text": "Cats are studied scientifically. This is the exact evidence."}}
    sources, rejected = validate_citations({"citations": [{"id": "S1", "quote": "Cats are studied scientifically."}, {"id": "S9", "quote": "Cats are studied scientifically."}, {"id": "S1", "quote": "A completely fabricated statement."}]}, contexts)
    assert len(sources) == 1
    assert sources[0]["paragraph_ids"] == ["p1"]
    assert len(rejected) == 2

def test_missing_local_model_is_explicit():
    generator = LocalGenerator("http://127.0.0.1:1")
    generator.tokenizer = Tokenizer()
    hit = {"id": "chunk", "paper_id": "p", "title": "Paper", "section": "Results", "paragraph_ids": ["p1"], "text": "The result is precisely forty two."}
    assert not generator.status()["available"]
    with pytest.raises(RuntimeError, match="LLM"):
        generator.answer("What is the result?", [hit])

def test_malformed_unicode_is_recorded_without_crashing(monkeypatch):
    import httpx
    generator = LocalGenerator()
    generator.tokenizer = Tokenizer()
    hit = {"id": "chunk", "paper_id": "p", "title": "Paper", "section": "Results", "paragraph_ids": ["p1"], "text": "The result is precisely forty two."}
    broken = json.dumps({"answer": "Result", "unanswerable": False, "citations": [{"id": "S1", "quote": "Broken symbol \ud835"}]}, ensure_ascii=True)
    def respond(*args, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", "http://localhost/api/chat"), json={"message": {"content": broken}, "prompt_eval_count": 25, "eval_count": 10})
    monkeypatch.setattr(httpx, "post", respond)
    result = generator.answer("What is the result?", [hit])
    assert result["generation_error"] == "invalid_unicode"
    assert not result["unanswerable"] and result["sources"] == []
    assert result["usage"]["completion_tokens"] == 10
    json.dumps(result, ensure_ascii=False).encode("utf-8")

def test_quote_normalization_does_not_change_words_or_numbers():
    text = "The neural model uses a standard encoder-decoder architecture with attention over words and worlds."
    matched, reason = source_quote(text[:-1] + " [", text)
    assert matched == text[:-1] and reason == "trailing_punctuation"
    assert matched in text
    assert source_quote("'" + text + "'", text) == (text, "outer_quotation_marks")
    assert source_quote(text.replace("neural", "linear"), text)[0] == ""
    assert source_quote("The dataset contains exactly 96 items.", "The dataset contains exactly 95 items.")[0] == ""
    assert source_quote("short wrong [", "short wrong")[0] == ""

def test_history_persists_sources_and_rejects_unknown_dialog(tmp_path):
    history = History(tmp_path / "history.sqlite3")
    reply = {"answer": "Answer", "sources": [{"paper_id": "p", "quote": "exact"}]}
    identifier = history.save("Question", reply)
    assert History(tmp_path / "history.sqlite3").messages(identifier)[1]["payload"]["sources"] == reply["sources"]
    with pytest.raises(ValueError):
        history.save("Q", reply, 999)

def test_api_validation_chat_history_and_missing_model(corpus, monkeypatch, tmp_path):
    from backend import app as module
    path, _ = corpus
    index = SearchIndex(path, Embedder())
    class Generator:
        def status(self): return {"available": True}
        def answer(self, question, hits): return {"answer": "Cats are studied.", "sources": [], "seconds": .01, "unanswerable": False}
    monkeypatch.setattr(module, "index", index)
    monkeypatch.setattr(module, "generator", Generator())
    monkeypatch.setattr(module, "history", History(tmp_path / "api-history.sqlite3"))
    with TestClient(module.app) as client:
        assert client.get("/health").json()["papers"] == 3
        assert client.post("/api/chat", json={"message": ""}).status_code == 422
        assert client.post("/api/chat", json={"message": "cats", "method": "fake"}).status_code == 422
        assert client.post("/api/search", json={"message": "cats", "paper_ids": ["missing"]}).status_code == 404
        response = client.post("/api/chat", json={"message": "cats"})
        assert response.status_code == 200
        conversation = response.json()["conversation_id"]
        assert len(client.get(f"/api/conversations/{conversation}").json()) == 2
        def fail(*args): raise RuntimeError("Local LLM unavailable")
        monkeypatch.setattr(module.generator, "answer", fail)
        assert client.post("/api/chat", json={"message": "cats"}).status_code == 503
        index.corpus["papers"] = []
        assert client.post("/api/chat", json={"message": "cats"}).status_code == 409

def test_real_qasper_selection_is_reproducible_and_has_no_answer_leak(tmp_path):
    from backend.config import DATA
    import shutil
    import pytest
    required = ("qasper-train-dev-v0.3.tgz", "qasper-test-and-evaluator-v0.3.tgz")
    if any(not (DATA / "raw" / name).is_file() for name in required):
        pytest.skip("Download QASPER with scripts/download_resources.py --data-only to run this integration test")
    (tmp_path / "raw").mkdir()
    for name in required:
        shutil.copyfile(DATA / "raw" / name, tmp_path / "raw" / name)
    first = prepare(tmp_path)
    second = prepare(tmp_path)
    assert first == second
    assert first["papers"] == 200
    data = load_corpus(tmp_path)
    assert {p["split"] for p in data["papers"]} == {"train", "dev", "test"}
    assert all(set(p) == {"id", "title", "abstract", "split", "url", "paragraphs"} for p in data["papers"])
    assert len({p["id"] for p in data["papers"]}) == 200
