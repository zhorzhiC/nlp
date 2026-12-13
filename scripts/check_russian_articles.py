"""Live search and citation checks for the supplemental Russian publications."""
import json
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {
    "ru-bertscore-ru-2025": "Для чего используется метрика BERTScore? Ответь кратко по-русски с короткой дословной цитатой.",
    "ru-sentiment-relations-2021": "Как называется коллекция, полученная с помощью алгоритма автоматической разметки оценочных отношений? Приведи короткую дословную цитату.",
    "ru-multilevel-nlp-2023": "Какие виды анализа понимаются под разноуровневой обработкой естественного языка? Приведи короткую дословную цитату.",
}

with httpx.Client(base_url="http://127.0.0.1:38018", timeout=600, trust_env=False) as client:
    library = client.get("/api/papers").json()
    expected = len(json.loads((ROOT / 'data/corpus.json').read_text(encoding='utf-8'))['papers'])
    assert library["total"] == len(library["papers"]) == expected
    assert set(QUESTIONS) <= {p["id"] for p in library["papers"]}
    assert client.get("/api/experiments").json()["corpus_matches"] is False
    checks = []
    for identifier, question in QUESTIONS.items():
        paper = client.get("/api/papers/" + identifier).json()
        record = {"paper_id": identifier, "title": paper["title"], "question": question, "search": {}}
        for method in ("bm25", "dense", "hybrid"):
            response = client.post("/api/search", json={"message": question, "method": method, "paper_ids": [identifier], "chunk_size": 256})
            response.raise_for_status()
            hits = response.json()["hits"]
            assert hits and all(h["paper_id"] == identifier for h in hits)
            record["search"][method] = {"hits": len(hits), "first_text": hits[0]["text"]}
        response = client.post("/api/chat", json={"message": question, "method": "hybrid", "paper_ids": [identifier], "chunk_size": 256})
        response.raise_for_status()
        answer = response.json()
        record["answer"] = answer
        for source in answer["sources"]:
            assert source["paper_id"] == identifier
            original = " ".join(p["text"] for p in paper["paragraphs"] if p["id"] in source["paragraph_ids"])
            assert source["quote"] in original
        record["attempts"] = [{"question": question, "top_k": 5, "response": answer}]
        record["grounded_answer"] = bool(answer["sources"]) and not answer["unanswerable"]
        if not record["grounded_answer"]:
            focused = question + " Цитируй короткую фразу из основного текста, а не название или номер страницы."
            response = client.post("/api/chat", json={"message": focused, "method": "hybrid", "paper_ids": [identifier], "chunk_size": 512, "top_k": 1})
            response.raise_for_status()
            answer = response.json()
            record["attempts"].append({"question": focused, "top_k": 1, "response": answer})
            record["answer"] = answer
            record["grounded_answer"] = bool(answer["sources"]) and not answer["unanswerable"]
            for source in answer["sources"]:
                original = " ".join(p["text"] for p in paper["paragraphs"] if p["id"] in source["paragraph_ids"])
                assert source["paper_id"] == identifier and source["quote"] in original
        checks.append(record)
        print(identifier, "grounded:", record["grounded_answer"], answer["answer"], flush=True)
        (ROOT / "reports/russian-articles-check.json").write_text(json.dumps({"library_count": expected, "checks": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
    # Refusals are a measured model limitation, not a failed corpus import.
    (ROOT / "reports/russian-articles-check.json").write_text(json.dumps({
        "status": "search_passed", "library_count": expected,
        "citation_valid_answers": sum(c["grounded_answer"] for c in checks),
        "note": "Citation validity checks exact provenance, not semantic correctness; refusals and all attempts are retained.",
        "checks": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Search passed for all three articles and all methods; grounded answers:", sum(c["grounded_answer"] for c in checks), "/", len(checks), flush=True)
